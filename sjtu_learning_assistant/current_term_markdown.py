"""可重启的分学期资料基础 MD 队列，与付费课件编译独立。"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import threading
import time
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from .course_scope import latest_term_courses, term_identity, scoped_database_ids
from .streaming_storage import download_window, place_original, StoragePaused, low_power, remaining
from .models import Course, CourseFile, SyncState
from .path_safety import is_macos_system_alias

SOURCE = 'current-term-md'
OUTPUT = 'Knowledge Markdown/Current Term'
MAX_FILE_BYTES = 500 * 1024**2
CONVERSION_REVISION = 'local-text-html-ipynb-20261220-v1'


def safe_path(root: Path, relative: str = '') -> Path:
    root = Path(root)
    parts = PurePosixPath(relative).parts
    if not root.is_absolute() or PurePosixPath(relative).is_absolute() or any(p in {'.', '..'} for p in parts) or '\\' in relative or '\0' in relative:
        raise ValueError('临时转换路径无效。')
    path = root.joinpath(*parts)
    if any(p.is_symlink() and not is_macos_system_alias(p) for p in (path, *path.parents)):
        raise ValueError('临时转换路径包含符号链接，已停止。')
    # 逐层拒绝用户符号链接后，禁止..的相对路径始终在同一root内。
    # 保留Windows junction的解析校验；Unix不用为每张资源重复双resolve。
    if not path.is_relative_to(root) or os.name == 'nt' and not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('临时转换路径越界。')
    return path


def file_fingerprint(path: Path) -> dict:
    from .knowledge_read_cache import current_read_cache
    cache = current_read_cache()
    if cache is not None:
        return cache.fingerprint(path, MAX_FILE_BYTES)
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))
    try:
        stream = os.fdopen(fd, 'rb')
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    with stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
            raise ValueError('转换对象不是普通文件或超过上限。')
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
        final = os.fstat(stream.fileno())
        identity = lambda s: [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]
        if identity(info) != identity(final):
            raise ValueError('校验期间文件发生变化，已保留。')
    return dict(size=info.st_size, sha256=digest.hexdigest(), identity=identity(info))


def version_of(file: CourseFile) -> str:
    stamp = file.source_updated_at
    if stamp is not None:
        stamp = stamp.replace(tzinfo=stamp.tzinfo or timezone.utc).astimezone(timezone.utc).isoformat()
    value = [file.source_id, file.course_id, stamp, file.size, file.display_name, file.filename]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def latest_ids(session) -> set[int]:
    rows = [dict(course.raw_data or {}, id=course.id, term_name=course.term_name)
            for course in session.scalars(select(Course))]
    selected = latest_term_courses(rows)
    # 无可靠学期时绝不把所有历史课程作为后备下载范围。
    return set() if selected is rows else {row['id'] for row in selected}


def selected_ids(session, scope):
    if scope == 'current_term':
        return latest_ids(session)
    if scope == 'all_unfinished':
        return set(session.scalars(select(Course.id)))
    return scoped_database_ids(session, scope) or set()


def _jobs(session, root: Path) -> dict[str, dict]:
    result = {}
    for state in session.scalars(select(SyncState).where(SyncState.source == SOURCE)):
        try:
            job = json.loads(state.cursor or '')
            if type(job) is dict and job.get('schema') == 1 and job.get('root') == str(root) and job.get('key') == state.resource:
                result[state.resource] = job
        except (ValueError, TypeError, RecursionError):
            continue
    return result


def verify_md(root: Path, job: dict, *, full: bool = False) -> Path:
    path = safe_path(root, job['md_path'])
    actual = file_fingerprint(path)
    expected = job['md_fingerprint']
    if actual['sha256'] != expected['sha256'] or actual['size'] != expected['size']:
        raise ValueError('MD 内容发生变化；临时原件已保留。')
    from .compiled_knowledge import _read_bytes, CompiledKnowledgeError
    try:
        readable = actual['size'] <= 24 * 1024**2 and bool(_read_bytes(path, 24 * 1024**2).decode('utf-8').strip())
    except CompiledKnowledgeError as exc:
        raise ValueError('MD 不可读；临时原件已保留。') from exc
    if not readable:
        raise ValueError('MD 为空或不可读；临时原件已保留。')
    for relative, expected_asset in job.get('assets', {}).items():
        asset = safe_path(root, relative)
        if full:
            actual_asset = file_fingerprint(asset)
            if any(actual_asset[k] != expected_asset[k] for k in ('size', 'sha256')):
                raise ValueError('MD 资源校验失败；临时原件已保留。')
        elif not asset.is_file() or asset.stat().st_size != expected_asset['size']:
            raise ValueError('MD 资源不可用。')
    return path


def local_original(root: Path, file: CourseFile) -> Path:
    if file.download_status != 'downloaded' or not file.local_path:
        raise ValueError('已下载原件状态发生变化，保留知识稿。')
    path = Path(file.local_path)
    relative = path.relative_to(root).as_posix() if path.is_absolute() else path.as_posix()
    if PurePosixPath(relative).parts[:1] == ('Knowledge Markdown',):
        raise ValueError('知识输出不能再次作为本地原件。')
    return safe_path(root, relative)


def verify_local_original(root: Path, file: CourseFile, job: dict) -> Path:
    path = local_original(root, file)
    actual = file_fingerprint(path)
    expected = job['original_fingerprint']
    if any(actual[key] != expected[key] for key in ('size', 'sha256')):
        raise ValueError('已下载原件发生变化，保留原件与知识稿。')
    return path


def ready_records(engine, root: Path) -> list[dict]:
    if not callable(getattr(engine, 'connect', None)):
        return []
    root = Path(root)
    with Session(engine) as session:
        files = {f.source_id: (f, c) for f, c in session.execute(
            select(CourseFile, Course).join(Course).where(CourseFile.is_active.is_(True)))}
        jobs = _jobs(session, root)
        result = []
        for job in jobs.values():
            pair = files.get(job.get('source_id'))
            if not pair or job.get('state') not in {'md_ready', 'complete', 'retained'} or job.get('version') != version_of(pair[0]):
                continue
            try:
                verify_md(root, job)
                if job.get('originally_downloaded') is True:
                    verify_local_original(root, pair[0], job)
            except (ValueError, OSError, KeyError, TypeError, UnicodeError):
                continue
            term, label = term_identity(pair[1].raw_data or {}, pair[1].term_name)
            result.append(dict(job, course_id=pair[1].source_id, course_name=pair[1].name,
                term_id=term, term_name=label, course_file_source_id=pair[0].source_id))
        return result


def validate_current_term_bootstrap(engine, archive_root: Path) -> bool:
    """只读验明基础 MD 的目录所有权，供首次课件索引创建前检查。"""
    try:
        root = Path(archive_root)
        target = safe_path(root, 'Knowledge Markdown')
        if not target.is_dir() or target.is_symlink():
            return False
        ready = ready_records(engine, root)
        if not ready:
            return False
        with Session(engine) as session:
            jobs = _jobs(session, root)
        allowed_files, allowed_dirs = {}, {target}

        def register(path, expected):
            path = safe_path(root, path.relative_to(root).as_posix())
            if not path.is_relative_to(target):
                raise ValueError('基础 MD 不属于知识目录。')
            previous = allowed_files.get(path)
            if previous and any(previous[key] != expected[key] for key in ('size', 'sha256')):
                raise ValueError('基础 MD 登记冲突。')
            allowed_files[path] = expected
            allowed_dirs.update(parent for parent in path.parents if parent.is_relative_to(target))

        def read_receipt(path):
            # 收据只含固定来源标识和哈希；拒绝链接、超大对象与非普通文件。
            descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
                                 | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))
            try:
                stream = os.fdopen(descriptor, 'rb')
            except BaseException:
                os.close(descriptor)
                raise
            with stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > 4096:
                    raise ValueError('基础 MD 收据不可读。')
                payload = stream.read(4097)
            if len(payload) > 4096:
                raise ValueError('基础 MD 收据超过上限。')
            value = json.loads(payload)
            register(path, dict(size=len(payload), sha256=hashlib.sha256(payload).hexdigest()))
            return value

        for job in jobs.values():
            if job.get('state') not in {'complete', 'retained'}:
                continue  # 未完成残留不会进入白名单，扫描时保留并拒绝。
            expected_key = hashlib.sha256((str(root)+'\0'+job['source_id']+'\0'+job['version']).encode()).hexdigest()
            if job['key'] != expected_key or type(job.get('originally_downloaded')) is not bool:
                return False
            md = verify_md(root, job, full=True)
            document_root = safe_path(root, f'{OUTPUT}/Documents/{job["key"]}')
            if (md.name != 'document.md' or md.parent.parent != document_root
                    or len(md.parent.name) != 32 or any(char not in '0123456789abcdef' for char in md.parent.name)):
                return False
            register(md, job['md_fingerprint'])
            for relative, fingerprint in job.get('assets', {}).items():
                asset = safe_path(root, relative)
                if not asset.is_relative_to(md.parent / 'assets'):
                    return False
                register(asset, fingerprint)
            if job['originally_downloaded']:
                if not job.get('cache') and not job.get('temporary_path'):
                    continue
                # 转为使用归档原件后，旧缓存仍须通过下方完整的所有权与文件校验。
                if job.get('local_resume_revision') != 1:
                    return False
                if any(job['original_fingerprint'][key] != job['temporary_fingerprint'][key]
                       for key in ('size', 'sha256')):
                    return False
            token = job['token']
            if (type(token) is not str or len(token) != 32
                    or any(char not in '0123456789abcdef' for char in token)):
                return False
            cache_relative = f'{OUTPUT}/.cache/{job["key"]}/{token}'
            if job.get('cache') != cache_relative or job.get('temporary_path') != cache_relative+'/source.bin':
                return False
            cache = safe_path(root, cache_relative)
            if read_receipt(safe_path(cache, 'owner.json')) != dict(key=job['key'], token=token):
                return False
            receipt = read_receipt(safe_path(cache, 'download.json'))
            fingerprint = job['temporary_fingerprint']
            if (receipt.get('source_id') != job['source_id']
                    or any(receipt.get(key) != fingerprint[key] for key in ('size', 'sha256'))):
                return False
            original = safe_path(root, job['temporary_path'])
            if original.exists():
                register(original, fingerprint)
            elif job['state'] == 'retained':
                return False

        # 跨进程锁是已知脚手架；不接受其它系统目录内容。
        lock = safe_path(root, 'Knowledge Markdown/99_System/Document-Compiler.lock')
        if lock.exists():
            register(lock, dict(size=1, sha256=hashlib.sha256(b'0').hexdigest()))
        scanned, seen = 0, set()
        def scan_error(error):
            raise error
        for folder, directories, files in os.walk(target, followlinks=False, onerror=scan_error):
            scanned += 1 + len(directories) + len(files)
            if scanned > 50000:
                return False
            for name in directories:
                directory = Path(folder) / name
                if directory.is_symlink() or directory not in allowed_dirs:
                    return False
            for name in files:
                path = Path(folder) / name
                if path.is_symlink() or path not in allowed_files:
                    return False
                actual = file_fingerprint(path)
                if any(actual[key] != allowed_files[path][key] for key in ('size', 'sha256')):
                    return False
                seen.add(path)
        return seen == set(allowed_files)
    except Exception:
        # 不删残留，不把不完整/损坏的登记视为目录所有权证明。
        return False


class CurrentTermMarkdown:
    def __init__(self, engine, settings, downloader, *, converter=None, interval=300, sync_lock=None,
                 recording_root=None, cloud=None, on_ready=None):
        self.recording_root, self.cloud, self.on_ready = recording_root, cloud, on_ready
        self._active_options = None
        self.engine, self.settings, self.downloader = engine, settings, downloader

        self.converter, self.interval, self.sync_lock = converter, interval, sync_lock
        self._stop, self._wake = threading.Event(), threading.Event()
        self._lock, self._thread = threading.Lock(), None
        self._active_root = None
        self._status = dict(status='idle', total=0, existing=0, completed=0, pending=0, failed=0, unsupported=0, issues=[])

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name='current-term-md', daemon=True)
            self._thread.start()

    def notify(self):
        self._wake.set()

    def close(self):
        self._stop.set()
        self._wake.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join()

    def status(self):
        settings = self.settings()
        return dict(self._status, enabled=settings.current_term_md_enabled,
                    scope=getattr(settings, 'material_scope', 'current_term'),
                    original_policy=getattr(settings, 'original_policy', 'knowledge'))

    def _options(self):
        settings = self.settings()
        return (getattr(settings, 'material_scope', 'current_term'), getattr(settings, 'original_policy', 'knowledge'),
                tuple(getattr(settings, 'canvas_skipped_course_ids', ())))

    def _cancelled(self):
        settings = self.settings()
        return self._stop.is_set() or not settings.current_term_md_enabled or (
            self._active_options is not None and self._options() != self._active_options) or (
            self._active_root is not None and str(self._active_root) != settings.archive_root)

    def _run(self):
        while not self._stop.is_set():
            self._wake.clear()
            try:
                self.run_once()
            except Exception:
                self._status = dict(self._status, status='blocked', issues=['后台队列暂不可用，等待下次扫描。'])
            # No periodic full scans while idle. Only deferred work has a deadline.
            delay = self.interval if self._status['status'] == 'blocked' else None
            if self._status.get('next_retry'):
                deadline = max(1, self._status['next_retry'] - time.time())
                delay = min(delay, deadline) if delay else deadline
            self._wake.wait(delay)

    def _save(self, root, job):
        now = datetime.now(timezone.utc)
        with Session(self.engine) as session, session.begin():
            state = session.scalar(select(SyncState).where(SyncState.source == SOURCE, SyncState.resource == job['key']))
            if state is None:
                state = SyncState(source=SOURCE, resource=job['key'])
                session.add(state)
            elif state.cursor:
                previous = json.loads(state.cursor)
                if previous.get('schema') != 1 or previous.get('key') != job['key']:
                    raise ValueError('既有队列记录异常，保留并停止。')
            state.cursor = json.dumps(job, ensure_ascii=False)
            state.status = 'success' if job['state'] == 'complete' else 'idle'
            state.last_sync_at = now
            state.last_error = job.get('error')
            if job['state'] == 'complete' and job.get('original_archive'):
                receipt = job['original_archive']
                row = session.scalar(select(CourseFile).where(CourseFile.source_id == job['source_id']))
                if row and version_of(row) == job['version'] and not self._existing(row, root):
                    size = job['temporary_fingerprint']['size']
                    if receipt.get('cloud_path'):
                        row.cloud_path, row.cloud_size, row.cloud_backed_up_at = receipt['cloud_path'], size, now
                    elif receipt.get('local_path'):
                        row.local_path, row.download_status = receipt['local_path'], 'downloaded'
                        row.download_sha256, row.downloaded_size = receipt['sha256'], size
                        row.downloaded_at, row.downloaded_source_updated_at = now, row.source_updated_at
        if job['state'] == 'complete' and self.on_ready:
            try:
                self.on_ready()
            except Exception:
                pass  # A downstream notification cannot undo a committed publication.

    def _snapshot(self, root):
        with Session(self.engine) as session:
            ids = selected_ids(session, self._options()[0])
            skipped = getattr(self.settings(), 'canvas_skipped_course_ids', ())
            if skipped:
                ids -= set(session.scalars(select(Course.id).where(Course.source_id.in_(skipped))))
            rows = list(session.scalars(select(CourseFile).where(
                CourseFile.is_active.is_(True), CourseFile.hidden.is_(False), CourseFile.course_id.in_(ids)).order_by(CourseFile.id)))
            for row in rows:
                session.expunge(row)
            return rows, _jobs(session, root)

    @staticmethod
    def _existing(file, root):
        # 曾登记下载的一律保留，不自动把缺失/变更原件当成清理候选。
        if file.download_status == 'downloaded':
            return True
        if file.local_path:
            path = Path(file.local_path)
            if not path.is_absolute():
                path = root / path
            return path.exists() or path.is_symlink()
        return False

    @staticmethod
    def _local_foundation_candidate(file):
        # PPT/PDF 保留既有强审校队列；仅补齐它没有接收的本地文档与文本。
        from .course_inventory import AUTO_COURSE_SUFFIXES
        from .current_term_md_conversion import DOCUMENT_EXTENSIONS, TEXT_SUFFIXES
        name = file.display_name or file.filename or file.local_path or ''
        suffix = Path(name).suffix.casefold()
        large_slides = suffix == '.pptx' and 100 * 1024**2 < (file.downloaded_size or file.size or 0) <= MAX_FILE_BYTES
        return (file.download_status == 'downloaded' and bool(file.local_path)
                and (large_slides or suffix in (DOCUMENT_EXTENSIONS | TEXT_SUFFIXES) - AUTO_COURSE_SUFFIXES))

    @staticmethod
    def _supported_source(file):
        from .current_term_md_conversion import DOCUMENT_EXTENSIONS, TEXT_SUFFIXES
        name = file.display_name or file.filename or file.local_path or ''
        return Path(name).suffix.casefold() in DOCUMENT_EXTENSIONS | TEXT_SUFFIXES

    @staticmethod
    def _resume_text_conversion(root, file, job):
        """仅唤醒本次新增格式的旧本地转换失败，不重新下载或泛化重试。"""
        suffix = Path(file.display_name or file.filename or '').suffix.casefold()
        error_types = {'.html': 'DocumentTextError', '.htm': 'DocumentTextError', '.ipynb': 'ValueError'}
        if (job.get('state') != 'failed' or job.get('attempts', 0) < 3
                or job.get('originally_downloaded') is not False or job.get('md_path')
                or job.get('conversion_revision') == CONVERSION_REVISION
                or suffix not in error_types or job.get('error_type') != error_types[suffix]
                or not job.get('temporary_path') or not job.get('temporary_fingerprint')):
            return False
        try:
            source = safe_path(root, job['temporary_path'])
            cache = safe_path(root, job['cache'])
            return (source.parent == cache and source.name == 'source.bin'
                    and file_fingerprint(source) == job['temporary_fingerprint'])
        except (ValueError, OSError, KeyError, TypeError):
            return False

    def run_once(self):
        if self._cancelled():
            self._status = dict(self._status, status='disabled', next_retry=None)
            return self.status()
        if not self._lock.acquire(blocking=False):
            return self.status()
        sync_acquired = False
        try:
            if self.sync_lock is not None:
                sync_acquired = self.sync_lock.acquire(blocking=False)
                if not sync_acquired:
                    self._status = dict(self._status, status='blocked', issues=['等待课程同步结束。'])
                    return self.status()
            root = Path(self.settings().archive_root)
            self._active_root = root
            self._active_options = self._options()
            safe_path(root)
            rows, jobs = self._snapshot(root)
            summary = dict(status='running', total=len(rows), existing=0, completed=0, pending=0, failed=0,
                unsupported=0, issues=[], scanned_at=datetime.now(timezone.utc).isoformat())
            for file in rows:
                if self._cancelled():
                    break
                version = version_of(file)
                key = hashlib.sha256((str(root) + '\0' + file.source_id + '\0' + version).encode()).hexdigest()
                job = jobs.get(key)
                local_foundation = self._local_foundation_candidate(file)
                if self._existing(file, root) and not job and not local_foundation:
                    summary['existing'] += 1
                    continue
                if job and job['state'] in {'complete', 'retained'}:
                    try:
                        verify_md(root, job)
                        if job.get('originally_downloaded') is True:
                            self._fresh_local_original(root, file, job)
                        summary['completed'] += 1
                    except Exception:
                        summary['failed'] += 1
                        summary['issues'].append('已有 MD 校验失败，保留记录和原件，请检查。')
                    continue
                if not job:
                    job = dict(schema=1, root=str(root), key=key, version=version,
                        source_id=file.source_id, name=file.display_name or file.filename or (
                            Path(file.local_path).name if local_foundation else '文件'),
                        originally_downloaded=local_foundation, state='pending', attempts=0)
                if not self._supported_source(file):
                    reason = '此格式暂不支持完整转 MD；原件及已下载缓存保留，不再自动下载。'
                    if job.get('state') != 'unsupported' or job.get('unsupported_reason') != reason:
                        job.update(state='unsupported', unsupported_reason=reason)
                        self._save(root, job)
                    summary['unsupported'] += 1
                    if reason not in summary['issues']:
                        summary['issues'].append(reason)
                    continue
                # 旧临时任务失败后，若正式归档已接管同一原件，改走只读本地转换。
                # 要求当时的下载摘要与当前本机原件完全相同，保留旧缓存、次数和所有权记录。
                resume_local = False
                if (local_foundation and job.get('state') == 'failed' and not job.get('md_path')
                        and not job.get('local_resume_revision')
                        and (Path(job['name']).suffix.lower(), job.get('error_type')) in
                        {('.xlsx', 'DocumentTextError'), ('.ipynb', 'ValueError')}):
                    try:
                        actual = file_fingerprint(local_original(root, file))
                        expected = job.get('original_fingerprint') or job.get('temporary_fingerprint') or {}
                        resume_local = all(actual[k] == expected.get(k) for k in ('size', 'sha256'))
                    except (OSError, ValueError, TypeError, AttributeError):
                        pass
                    if resume_local:
                        job.update(originally_downloaded=True, local_resume_revision=1,
                                   original_fingerprint=actual, original_path=local_original(root, file).relative_to(root).as_posix())
                        self._save(root, job)
                resume_text = resume_local or (not local_foundation and self._resume_text_conversion(root, file, job))
                if job.get('state') == 'failed' and not resume_text and (
                        job.get('attempts', 0) >= 3 or time.time() < job.get('retry_after', 0)):
                    summary['failed'] += 1
                    if job.get('attempts', 0) < 3:
                        summary['next_retry'] = min(summary.get('next_retry', float('inf')), job['retry_after'])
                    continue
                if resume_text:
                    # 先登记本次确定性续转，崩溃或失败也不能反复唤醒同一旧任务。
                    job['conversion_revision'] = CONVERSION_REVISION
                    self._save(root, job)
                if low_power():
                    summary.update(status='blocked', issues=['低电量模式下暂停批量拉取。'])
                    break
                self._status = dict(summary, current_file=job['name'])
                try:
                    if job.get('originally_downloaded') is True:
                        self._process_local(root, file, job)
                    else:
                        self._process(root, file, job)
                    summary['completed'] += 1
                except StoragePaused as exc:
                    summary.update(status='blocked', issues=[str(exc)])
                    break
                except InterruptedError:
                    summary['pending'] += 1
                    break
                except Exception as exc:
                    # 不把下载 URL、正文、凭据或异常路径写进状态。
                    job.update(state='failed', error='转换或校验未完成，原件与既有知识稿保留。',
                        error_type=type(exc).__name__, retry_after=time.time()+3600)
                    self._save(root, job)
                    summary['failed'] += 1
                    if job.get('md_path') and self._active_options[1] == 'cloud':
                        summary['issues'] = ['云盘转存或校验未完成，原件已保留。']
                    if job['attempts'] < 3:
                        summary['next_retry'] = min(summary.get('next_retry', float('inf')), job['retry_after'])
            if summary['status'] != 'blocked':
                summary['status'] = 'idle' if not self._cancelled() else 'paused'
            summary['current_file'] = None
            summary['pending'] = max(summary['pending'], summary['total']-summary['existing']-summary['completed']
                -summary['failed']-summary['unsupported'])
            self._status = summary
            with Session(self.engine) as session, session.begin():
                state = session.scalar(select(SyncState).where(SyncState.source == SOURCE, SyncState.resource == 'scan'))
                if state is None:
                    state = SyncState(source=SOURCE, resource='scan')
                    session.add(state)
                state.cursor = json.dumps(dict(summary, root=str(root)), ensure_ascii=False)
                state.status = 'success'
                state.last_sync_at = datetime.now(timezone.utc)
            return self.status()
        finally:
            self._active_root = self._active_options = None
            if sync_acquired:
                self.sync_lock.release()
            self._lock.release()

    def _fresh(self, root, file):
        with Session(self.engine) as session:
            fresh = session.get(CourseFile, file.id)
            if fresh is None or not fresh.is_active or fresh.hidden or fresh.course_id not in selected_ids(session, self._options()[0]) or version_of(fresh) != version_of(file):
                raise ValueError('来源版本或学期变化，临时原件保留。')
            return self._existing(fresh, root)

    def _fresh_local_original(self, root, file, job):
        with Session(self.engine) as session:
            fresh = session.get(CourseFile, file.id)
            if (fresh is None or not fresh.is_active or fresh.hidden or fresh.course_id not in selected_ids(session, self._options()[0])
                    or version_of(fresh) != version_of(file) or not self._local_foundation_candidate(fresh)):
                raise ValueError('本地来源版本或学期变化，保留原件与知识稿。')
            if job.get('original_fingerprint'):
                return verify_local_original(root, fresh, job)
            return local_original(root, fresh)

    def _convert(self, source, job, destination, *, temporary=False):
        if self.converter is not None:
            return self.converter(source, job['name'], destination, self._cancelled)
        from .current_term_md_conversion import convert_local
        compact = temporary and job.get('original_policy') == 'knowledge'
        return convert_local(source, job['name'], destination, self._cancelled, text_only=compact)

    def _process_local(self, root, file, job):
        """已有原件只读转换；不下载、不上传、不进入临时原件清理路径。"""
        job['attempts'] += 1
        self._save(root, job)
        source = self._fresh_local_original(root, file, job)
        if not job.get('original_fingerprint'):
            job.update(original_path=source.relative_to(root).as_posix(),
                       original_fingerprint=file_fingerprint(source), state='source_ready')
            self._save(root, job)
        if not job.get('md_path'):
            if self._cancelled():
                raise InterruptedError()
            output = f'{OUTPUT}/Documents/{job["key"]}/{uuid.uuid4().hex}'
            converted = self._convert(source, job, safe_path(root, output))
            if self._cancelled():
                raise InterruptedError()
            self._fresh_local_original(root, file, job)
            job.update(md_path=output+'/'+converted['md'], md_fingerprint=converted['md_fingerprint'],
                       assets={output+'/'+p: fp for p, fp in converted['assets'].items()},
                       units=converted['units'], state='md_ready')
            verify_md(root, job, full=True)
            self._save(root, job)
        verify_md(root, job, full=True)
        self._fresh_local_original(root, file, job)
        if self._cancelled():
            raise InterruptedError()
        job.update(state='complete', cleaned=False, error=None)
        self._save(root, job)

    def _process(self, root, file, job):
        job['attempts'] += 1
        self._save(root, job)
        if job.get('md_path'):
            verify_md(root, job, full=True)
            self._cleanup(root, file, job)
            return
        if self._fresh(root, file):
            raise ValueError('用户已下载原件，停止临时转换。')
        if not job.get('temporary_path'):
            # 下载器先提交收据和固定名字，再返回；进程中断也不重复下载。
            if job.get('cache'):
                recovered = safe_path(root, job['cache']+'/source.bin')
                receipt_path = safe_path(root, job['cache']+'/download.json')
                if recovered.is_file() and receipt_path.is_file():
                    receipt = json.loads(receipt_path.read_text())
                    fingerprint = file_fingerprint(recovered)
                    if receipt.get('source_id') != file.source_id or any(receipt.get(k) != fingerprint[k] for k in ('size', 'sha256')):
                        raise ValueError('已下载临时原件与收据不一致，停止。')
                    job.update(temporary_path=recovered.relative_to(root).as_posix(), temporary_fingerprint=fingerprint, state='downloaded')
                    self._save(root, job)
        if not job.get('temporary_path'):
            with download_window(root, self.recording_root):
                self._download(root, file, job)
        source = safe_path(root, job['temporary_path'])
        if file_fingerprint(source) != job['temporary_fingerprint']:
            raise ValueError('临时原件发生变化，停止转换。')
        output = f'{OUTPUT}/Documents/{job["key"]}/{uuid.uuid4().hex}'
        converted = self._convert(source, job, safe_path(root, output), temporary=True)
        if self._cancelled():
            raise InterruptedError()
        if file_fingerprint(source) != job['temporary_fingerprint']:
            raise ValueError('转换期间原件变化，停止清理。')
        job.update(md_path=output+'/'+converted['md'], md_fingerprint=converted['md_fingerprint'],
            assets={output+'/'+p: fp for p, fp in converted['assets'].items()}, units=converted['units'], state='md_ready')
        verify_md(root, job, full=True)
        self._fresh(root, file)
        self._save(root, job)  # 正文、资源与来源版本确认后持久化，再执行清理。
        self._cleanup(root, file, job)

    def _download(self, root, file, job):
        if self._cancelled():
            raise InterruptedError()
        if 0 < (file.size or 0) <= MAX_FILE_BYTES and file.size + 4096 > remaining(MAX_FILE_BYTES + 4096):
            raise StoragePaused("临时空间不足，等待释放。")
        token = uuid.uuid4().hex
        relative = f'{OUTPUT}/.cache/{job["key"]}/{token}'
        directory = safe_path(root, relative)
        directory.mkdir(parents=True, exist_ok=False, mode=0o700)
        (directory / 'owner.json').write_text(json.dumps(dict(key=job['key'], token=token)))
        job.update(state='downloading', cache=relative, token=token, original_policy=self._active_options[1])
        self._save(root, job)
        path, size, digest = self.downloader(file.source_id, directory, file.size, self._cancelled)
        path = Path(path)
        if path.parent != directory or path.name != 'source.bin' or path.is_symlink():
            raise ValueError('临时下载路径不属于当前任务。')
        fingerprint = file_fingerprint(path)
        if size != fingerprint['size'] or digest != fingerprint['sha256']:
            raise ValueError('临时下载校验失败。')
        job.update(temporary_path=path.relative_to(root).as_posix(), temporary_fingerprint=fingerprint, state='downloaded')
        self._save(root, job)

    def _cleanup(self, root, file, job):
        if self._cancelled():
            raise InterruptedError()
        verify_md(root, job, full=True)
        if self._fresh(root, file):
            job.update(state='retained', error='用户已下载原件，临时副本保留。')
            self._save(root, job)
            return
        cache = safe_path(root, job['cache'])
        owner = json.loads(safe_path(cache, 'owner.json').read_text())
        if owner != dict(key=job['key'], token=job['token']) or job.get('originally_downloaded') is not False:
            raise ValueError('临时原件所有权不匹配，停止清理。')
        path = safe_path(root, job['temporary_path'])
        if (path.parent != cache or path.name != 'source.bin'
                or job['cache'] != f'{OUTPUT}/.cache/{job["key"]}/{job["token"]}'):
            raise ValueError('临时原件不在任务缓存中。')
        policy = job.get('original_policy', self._active_options[1])
        if policy == 'cloud' and self._active_options[1] != 'cloud':
            # A policy change must neither retroactively authorize an upload nor
            # discard a file whose remote readback failed.
            job.update(state='retained', error='已停用云盘转存，临时副本保留。')
            self._save(root, job)
            return
        if path.exists():
            if path.stat().st_nlink != 1 or file_fingerprint(path) != job['temporary_fingerprint']:
                raise ValueError('临时原件身份或内容变化，停止清理。')
            if self._cancelled():
                raise InterruptedError()
            if policy != 'knowledge':
                receipt = place_original(path, root, job['name'], job['temporary_fingerprint']['sha256'],
                                         policy, self.cloud)
                if receipt.get('cloud_path') and not receipt.get('readback_verified'):
                    raise ValueError('云盘原件尚未回读校验。')
                job.update(original_archive=receipt, original_policy=policy)
                self._save(root, job)
                verify_md(root, job, full=True)
                if (self._cancelled() or self._fresh(root, file)
                        or file_fingerprint(path) != job['temporary_fingerprint']):
                    raise InterruptedError()
            # 只删除私有、逐任务隔离目录中本次下载的单个普通文件。
            final = safe_path(root, job['temporary_path']).lstat()
            if (self._cancelled() or final.st_nlink != 1 or not stat.S_ISREG(final.st_mode)
                    or [final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns]
                    != job['temporary_fingerprint']['identity']):
                raise InterruptedError()
            path.unlink()
        if policy != 'knowledge' and not job.get('original_archive'):
            raise ValueError('缺少原件归档收据。')
        job.update(state='complete', cleaned=True, error=None)
        self._save(root, job)
