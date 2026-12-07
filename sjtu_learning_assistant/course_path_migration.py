"""路径变化复用已登记的知识稿和付费检查点；在 target_lock 下调用。"""
import json
import os
import re
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from .document_text import DocumentTextError
from .knowledge_compiler import _atomic_write
from .knowledge_documents import digest, safe_destination, compilation_fingerprint


class CoursePathMigrationError(DocumentTextError):
    pass


def _retire_old(target, old, new_mirror, item):
    old_mirror = safe_destination(target, target / "Courses" / (old + ".md"))
    if old_mirror == new_mirror or not old_mirror.is_file():
        return
    data = old_mirror.read_bytes()
    if digest(data) != item.get("previous_mirror_hash"):
        return
    backup = safe_destination(target, target / "90_Inbox" / "PreviousPaths" / old / (digest(data) + ".md"))
    if backup.exists() and (not backup.is_file() or backup.read_bytes() != data):
        raise CoursePathMigrationError("旧路径知识稿备份冲突，原稿保留。")
    if not backup.exists():
        _atomic_write(backup, data.decode("utf-8"))
    old_mirror.unlink()


def relocated_markdown(body, old_mirror, new_mirror, target, relative):
    body = re.sub(r'^source: .*$', 'source: ' + json.dumps(relative, ensure_ascii=False), body, count=1, flags=re.M)
    def link(match):
        value = urlsplit(match[2])
        if value.scheme or value.netloc or not value.path or value.path.startswith('/'):
            return match[0]
        resolved = Path(os.path.normpath(old_mirror.parent / unquote(value.path)))
        if not resolved.is_relative_to(target):
            return match[0]
        path = quote(Path(os.path.relpath(resolved, new_mirror.parent)).as_posix(), safe='/')
        return match[1] + urlunsplit(('', '', path, value.query, value.fragment)) + match[3]
    return re.sub(r'(\]\()([^\s)]+)(\))', link, body)


def adopt_course_path(source, target, relative, source_hash, state, persist, *, previous_relative=None):
    """仅在同课程旧来源已消失且内容唯一匹配时认领，不以路径变化启动付费编译。"""
    current = state['items'].get(relative)
    if current is not None:
        if current.get("previous_path"):
            _retire_old(target, current["previous_path"], safe_destination(target, target / "Courses" / (relative + ".md")), current)
        return current
    matches = []
    course = Path(relative).parts[:2]
    for old, item in state['items'].items():
        if previous_relative is not None and old != previous_relative:
            continue
        if (previous_relative is None and Path(old).parts[:2] != course) or Path(old).suffix.casefold() != Path(relative).suffix.casefold():
            continue
        old_source = safe_destination(source, source / old)
        if old_source.exists() and not old_source.samefile(source / relative):
            continue
        old_mirror = safe_destination(target, target / 'Courses' / (old + '.md'))
        known_hash = item.get('source_hash')
        if not known_hash and old_mirror.is_file():
            header = old_mirror.read_text(encoding='utf-8')[:4096]
            match = re.search(r'^source_sha256: ([a-f0-9]{64})$', header, re.M)
            known_hash = match[1] if match else None
        if known_hash == source_hash or item.get('fingerprint') == compilation_fingerprint(source_hash):
            matches.append((old, item, old_mirror))
    if not matches:
        return state['items'].setdefault(relative, {})
    pending = [row for row in matches if row[1].get('pending_path') == relative]
    matches = pending or matches
    if len(matches) != 1:
        raise CoursePathMigrationError('路径变化对应多个旧知识稿，已暂停该文件以避免重复付费编译；请核对来源。')
    old, item, old_mirror = matches[0]
    new_mirror = safe_destination(target, target / 'Courses' / (relative + '.md'))
    if item.get('text_ready') or item.get('mirror_hash'):
        if not old_mirror.is_file() or digest(old_mirror.read_bytes()) not in {item.get('mirror_hash'), item.get('pending_hash')}:
            raise CoursePathMigrationError('旧知识稿被人工修改或删除，已保留；路径迁移暂停，不重新付费编译。')
        body = relocated_markdown(old_mirror.read_text(encoding='utf-8'), old_mirror, new_mirror, target, relative)
        if new_mirror.exists() and (not new_mirror.is_file() or new_mirror.read_text(encoding='utf-8') != body):
            raise CoursePathMigrationError('新路径已有未登记或人工知识稿，未覆盖；路径迁移暂停。')
        item['previous_mirror_hash'] = digest(old_mirror.read_bytes())
        item['pending_path'] = relative
        persist()
        new_mirror.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(new_mirror, body)
        item['mirror_hash'] = digest(body.encode())
    item.setdefault('compilation_source', old)
    item.update(source_hash=source_hash, source_relative=relative, previous_path=old)
    item.pop('pending_path', None)
    state['items'][relative] = item
    del state['items'][old]
    persist()
    _retire_old(target, old, new_mirror, item)
    return item


def record_course_moves(source, pairs):
    from .knowledge_documents import MAX_MANIFEST_BYTES
    target = safe_destination(source, source / 'Knowledge Markdown')
    if not (target / '99_System/Course-Sync.json').is_file():
        return
    journal = safe_destination(target, target / '99_System/Course-Path-Moves.json')
    data = dict(version=1, moves={})
    if journal.exists():
        if journal.stat().st_size > MAX_MANIFEST_BYTES:
            raise CoursePathMigrationError('课件路径迁移记录超过上限。')
        data = json.loads(journal.read_text(encoding='utf-8'))
        if data.get('version') != 1 or type(data.get('moves')) is not dict:
            raise CoursePathMigrationError('课件路径迁移记录损坏。')
    for old, new in pairs:
        old = safe_destination(source, old).relative_to(source).as_posix()
        new = safe_destination(source, new).relative_to(source).as_posix()
        if old != new:
            data['moves'][new] = old
    payload = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    if len(payload.encode()) > MAX_MANIFEST_BYTES:
        raise CoursePathMigrationError('课件路径迁移记录超过上限。')
    _atomic_write(journal, payload)


def _registered_previous_path(moves, relative, items):
    """连续移动未同步时追溯已有登记；已同步时优先使用最近的登记路径。"""
    previous = moves.get(relative)
    seen = set((relative,))
    while previous is not None:
        if not isinstance(previous, str) or previous in seen:
            raise CoursePathMigrationError('课件路径迁移记录损坏。')
        if previous in items:
            return previous
        seen.add(previous)
        next_previous = moves.get(previous)
        if next_previous is None:
            return previous
        previous = next_previous
    return None


def sync_course_path_changes(source, paths, *, locked=False):
    """只迁移已有知识稿；不提取新正文、不调用模型，关闭自动编译时也可执行。"""
    from contextlib import nullcontext
    from .knowledge_documents import MAX_MANIFEST_BYTES, MAX_SOURCE_BYTES, target_lock
    target = safe_destination(source, source / 'Knowledge Markdown')
    marker = safe_destination(target, target / '99_System' / 'Course-Sync.json')
    if not marker.is_file():
        return dict(migrated=0, issues=[])
    with nullcontext() if locked else target_lock(target):
        if marker.stat().st_size > MAX_MANIFEST_BYTES:
            raise CoursePathMigrationError('课件同步清单超过上限，未迁移。')
        state = json.loads(marker.read_text(encoding='utf-8'))
        if state.get('version') != 1 or state.get('source_root') != str(source) or type(state.get('items')) is not dict or any(type(v) is not dict for v in state['items'].values()):
            raise CoursePathMigrationError('课件同步清单损坏，未迁移。')
        def persist():
            body = json.dumps(state, ensure_ascii=False, indent=2) + '\n'
            if len(body.encode()) > MAX_MANIFEST_BYTES:
                raise CoursePathMigrationError('课件同步清单超过上限。')
            _atomic_write(marker, body)
        journal = safe_destination(target, target / '99_System/Course-Path-Moves.json')
        moves = {}
        if journal.is_file():
            if journal.stat().st_size > MAX_MANIFEST_BYTES:
                raise CoursePathMigrationError('课件路径迁移记录超过上限。')
            moves = json.loads(journal.read_text(encoding='utf-8')).get('moves', {})
            if type(moves) is not dict:
                raise CoursePathMigrationError('课件路径迁移记录损坏。')
        migrated, issues = 0, []
        for path in sorted(set(paths)):
            try:
                path = safe_destination(source, path)
                relative = path.relative_to(source).as_posix()
                if path.suffix.casefold() not in {'.pdf', '.ppt', '.pptx', '.pptm', '.docm', '.xlsm', '.ppsm', '.potm'} or not path.is_file() or path.stat().st_size > MAX_SOURCE_BYTES:
                    continue
                existed = relative in state['items']
                if existed and not state['items'][relative].get('previous_path'):
                    continue
                item = adopt_course_path(source, target, relative, state['items'][relative].get('source_hash', '') if existed else digest(path.read_bytes()), state, persist, previous_relative=_registered_previous_path(moves, relative, state.get('items')))
                if not existed and item.get('previous_path'):
                    migrated += 1
                elif not existed and not item:
                    state['items'].pop(relative, None)
            except DocumentTextError as exc:
                issues.append(path.name + '：' + str(exc))
        return dict(migrated=migrated, issues=issues)
