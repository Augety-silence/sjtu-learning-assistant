"""App 生命周期内增量同步已下载课件；来源文件和人工笔记永不覆盖。"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

from sjtu_learning_assistant.course_sync_recovery import issue_items, recover_local
from sjtu_learning_assistant.document_text import MAX_DOCUMENT_FILE_SIZE, DocumentTextError, extract_document
from sjtu_learning_assistant.knowledge_compiler import KnowledgeCompilerError, _atomic_write
from sjtu_learning_assistant.knowledge_documents import (
    CONTRACT, MAX_COMPILED_TEXT_CHARS, MAX_MANIFEST_BYTES, MAX_SOURCE_BYTES, VISION_MODEL,
    DocumentCompiler, CompilationDeferred, compilation_fingerprint, digest, safe_destination, target_lock,
    skipped_active_content, retained_source_markdown,
)
from sjtu_learning_assistant.local_settings import LocalSettings, validate_archive_root
from sjtu_learning_assistant.markdown_progress import valid_course_sync_manifest
from sjtu_learning_assistant.course_inventory import AUTO_COURSE_SUFFIXES
from sjtu_learning_assistant.summary_policy import retry_delay_seconds, recovery_delay_seconds, AUTO_RECOVERY_VERSION

OUTPUT_FOLDER = "Knowledge Markdown"
RECOVERY_VERSION = "pdfium-citations-structure-20261123-v1"
AUTO_EXECUTE_RECOVERY_VERSION = "auto-execute-errors-20261231-v2"
AUTO_EXECUTE_MAX_ATTEMPTS = 12
HARD_BLOCK_DIAGNOSIS_CODES = frozenset({
    "account_payment_required",
    "manual_edit",
    "manifest_corrupt",
    "source_unavailable",
    "source_changed",
    "static_source_only",
})
HARD_STOP_CATEGORIES = frozenset({
    "authentication",
    "credential",
    "endpoint_or_model",
    "request_parameters",
    "storage",
})


def _digest_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _clear_stale_completed_recovery(item: dict[str, Any]) -> bool:
    if item.get("status") not in ("completed", "retained") or not item.get("text_ready") or not item.get("mirror_hash"):
        return False
    changed = False
    recovery = item.get("last_recovery")
    if isinstance(recovery, dict) and recovery.get("status") in ("failed", "source_only", "paused"):
        item.pop("last_recovery", None)
        changed = True
    for key in ("error", "auto_paused", "retry_after"):
        if key in item:
            item.pop(key, None)
            changed = True
    return changed


def _is_hard_stop_error(error: object, category: str = "") -> bool:
    if category in HARD_STOP_CATEGORIES:
        return True
    lowered = str(error or "").casefold()
    return any(token in lowered for token in (
        "402", "余额", "insufficient_balance", "人工修改", "人工编辑", "损坏",
        "100 mib", "压缩比", "符号链接", "越界", "未登记文件", "已被删除",
    ))


class CourseMarkdownSync:
    def __init__(self, settings: Callable[[], LocalSettings], paths: Callable[[], list[Path]],
                 runner: Callable, *, interval: float = 60,
                 compiler_factory: Callable = DocumentCompiler,
                 wiki_rebuilder: Callable | None = None, wiki_progress: bool = False,
                 wiki_recover: Callable | None = None, foundation_ready: Callable | None = None,
                 profile_rebuilder: Callable | None = None,
                 max_documents_per_cycle: int = 0, slice_calls: int = 0, workers: int = 1,
                 review_percent: int = 100, parallel_batches: int = 1, auto_recovery: bool = False,
                 static_pptx_policy: bool = False, deterministic_diagnostics: bool = False,
                 auto_execute_errors: bool = False,
                 archive_migrator: Callable | None = None,
                 bootstrap_validator: Callable[[Path, Path], bool] | None = None,
                 today: Callable = lambda: datetime.now().date().isoformat(),
                 now_provider: Callable = lambda: datetime.now(timezone.utc)):
        self.settings, self.paths, self.runner = settings, paths, runner
        self.interval, self.compiler_factory, self.today = interval, compiler_factory, today
        self.wiki_rebuilder = wiki_rebuilder
        self.wiki_recover = wiki_recover
        self.foundation_ready = foundation_ready
        self.profile_rebuilder = profile_rebuilder
        self.wiki_progress = wiki_progress
        self.now_provider = now_provider
        self.max_documents_per_cycle = max(0, int(max_documents_per_cycle))
        self.slice_calls = max(0, int(slice_calls))
        self.workers = max(1, min(10, int(workers)))
        self.review_percent, self.parallel_batches = review_percent, parallel_batches
        self.auto_recovery = auto_recovery
        self.static_pptx_policy = static_pptx_policy
        self.deterministic_diagnostics = deterministic_diagnostics
        self.auto_execute_errors = auto_execute_errors
        self.archive_migrator = archive_migrator
        self.bootstrap_validator = bootstrap_validator
        self._stop, self._wake, self._cancel = threading.Event(), threading.Event(), threading.Event()
        self._thread: threading.Thread | None = None
        self._guard = threading.RLock()
        self._archive_pauses = 0
        self._manual_requests = {}
        self._manual_results = {}
        self._wiki_retry_at: datetime | None = None
        self._wiki_waiting_since: datetime | None = None
        self._status: dict[str, Any] = {"status": "disabled", "total": 0, "completed": 0,
                                      "failed": 0, "pending": 0, "calls_today": 0, "issues": []}

    def start(self) -> None:
        with self._guard:
            if self._stop.is_set() or self._thread is not None:
                return
            self._thread = threading.Thread(target=self._loop, name="sjtu-course-markdown", daemon=True)
            self._thread.start()

    def notify(self, *, settings_changed: bool = False) -> None:
        if settings_changed:
            self._cancel.set()
            self._wiki_retry_at = None
            self._wiki_waiting_since = None
            with self._guard:
                previous = self._status.get("wiki")
                if previous and previous.get("status") == "running":
                    self._status["wiki"] = {**previous, "status": "paused"}
        self._wake.set()

    def close(self) -> None:
        self._stop.set()
        self._cancel.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=2)

    @contextmanager
    def pause_for_archive(self):
        """整理期间停止新增编译；在途响应仍由原 worker 保存检查点。"""
        with self._guard:
            self._archive_pauses += 1
            self._cancel.set()
            self._status["status"] = "paused"
        try:
            yield
        finally:
            with self._guard:
                self._archive_pauses -= 1
                if self._archive_pauses == 0:
                    self._wake.set()

    def status(self) -> dict[str, Any]:
        with self._guard:
            return {**self._status, "issues": list(self._status["issues"])}

    def request_recovery(self, source_id, action, request_id, markdown=None):
        import re
        if (not isinstance(source_id, str) or not re.fullmatch(r'[a-f0-9]{16}', source_id)
                or action not in ('retry', 'local_text', 'import_md')
                or not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9-]{8,80}', request_id)):
            raise DocumentTextError('课件恢复参数不正确。')
        with self._guard:
            if request_id in self._manual_results:
                return dict(self._manual_results[request_id])
            if source_id in self._manual_requests or any(row['source_id'] == source_id and (row.get('last_recovery') or {}).get('status') in ('queued', 'running') for row in self._status.get('issue_items', [])):
                return dict(status='queued', source_id=source_id)
            if not any(row['source_id'] == source_id for row in self._status.get('issue_items', [])):
                raise DocumentTextError('课件不在待处理列表中，请刷新后重试。')
            if action == 'retry' and not self.settings().course_markdown_enabled:
                raise DocumentTextError('请先开启自动同步，再重试指定课件。')
            self._manual_requests[source_id] = dict(action=action, request_id=request_id, markdown=markdown)
            for row in self._status.get('issue_items', []):
                if row['source_id'] == source_id:
                    row['last_recovery'] = dict(request_id=request_id, action=action, status='queued', phase='queued', calls=0, max_calls=10 if action == 'retry' else 0, updated_at=self.now_provider().isoformat())
            self._manual_results[request_id] = dict(status='queued', source_id=source_id)
            while len(self._manual_results) > 200:
                self._manual_results.pop(next(iter(self._manual_results)))
        self._wake.set()
        return dict(status='queued', source_id=source_id)

    def _set(self, **values) -> None:
        with self._guard:
            self._status.update(values)

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            self.run_once()
            self._wake.wait(self._wait_seconds())

    def _wait_seconds(self) -> float:
        status = self.status()
        if (status.get("archive_migration") or {}).get("reason") == "sync_running":
            return min(self.interval, 1)
        if status.get('has_runnable'):
            return 1
        retry = status.get('next_retry_at')
        if retry:
            return max(1, min(self.interval, (datetime.fromisoformat(retry) - self.now_provider()).total_seconds()))
        return self.interval

    def run_once(self) -> None:
        """只由单一 worker 调用；测试可同步调用，不需要启动 UI。"""
        try:
            with self._guard:
                if self._archive_pauses:
                    self._status["status"] = "paused"
                    return
            settings = self.settings()
            if self._stop.is_set():
                self._set(status="disabled")
                return
            # 旧资料目录及已有索引迁移不依赖 AI、自动编译或网络连接。
            # 复用此单一后台 worker，避免启动和每次同步让 UI 等待文件移动。
            if self.archive_migrator is not None:
                try:
                    self._set(archive_migration=self.archive_migrator())
                except Exception:
                    self._set(archive_migration={"status": "pending", "issues": ["旧资料目录尚未整理完成，下一次同步继续；原文件保留。"]})
            source = Path(validate_archive_root(settings.archive_root))
            if not source.is_dir():
                raise KnowledgeCompilerError("课件归档目录不可用。")
            target = safe_destination(source, source / OUTPUT_FOLDER)
            marker = safe_destination(source, target / "99_System" / "Course-Sync.json")
            if target.exists() and not marker.is_file() and any(target.iterdir()):
                system = safe_destination(source, target / "99_System")
                lock = safe_destination(source, system / "Document-Compiler.lock")
                # 首次加锁后、清单落盘前中断只会留下这个确定的脚手架。
                skeleton = set(target.iterdir()) == {system} and system.is_dir() and set(system.iterdir()) == {lock} and lock.is_file() and lock.read_bytes() == b"0"
                foundation = (not skeleton and self.bootstrap_validator is not None
                              and self.bootstrap_validator(source, target) is True)
                if not skeleton and not foundation:
                    raise KnowledgeCompilerError("自动输出目录已有非本功能文件，未写入。")
            if not settings.course_markdown_enabled and not self._manual_requests:
                if marker.is_file() and marker.stat().st_size <= MAX_MANIFEST_BYTES:
                    saved = json.loads(marker.read_text(encoding='utf-8'))
                    if valid_course_sync_manifest(saved, source):
                        self._set(issue_items=issue_items(saved))
                self._set(status='disabled')
                return
            target.mkdir(exist_ok=True)
            with target_lock(target):
                with self._guard:
                    if self._archive_pauses:
                        self._status["status"] = "paused"
                        return
                    self._cancel = threading.Event()
                    if self._stop.is_set():
                        self._cancel.set()
                        return
                self._cycle(source, target, marker, settings)
        except (KnowledgeCompilerError, DocumentTextError) as exc:
            self._set(status="blocked", issues=[str(exc)])
        except Exception:
            self._set(status="blocked", issues=["自动课件同步暂不可用；请检查配置、磁盘或数据库。"])

    def _cycle(self, source: Path, target: Path, marker: Path, settings: LocalSettings) -> None:
        state: dict[str, Any] = {"version": 1, "source_root": str(source), "items": {},
                                "quota": {"day": self.today(), "used": 0}}
        if marker.exists():
            if marker.stat().st_size > MAX_MANIFEST_BYTES:
                raise KnowledgeCompilerError("课件同步清单超过上限，未覆盖。")
            try:
                previous = json.loads(marker.read_text(encoding="utf-8"))
                quota = previous["quota"]
                if not valid_course_sync_manifest(previous, source) or type(quota["used"]) is not int or quota["used"] < 0 or type(quota["day"]) is not str:
                    raise ValueError()
                previous["source_root"] = str(source)
                state = previous
            except (ValueError, KeyError, TypeError, RecursionError):
                raise KnowledgeCompilerError("课件同步清单损坏，未覆盖输出。") from None
        quota = state["quota"]
        state_lock = threading.RLock()
        if quota["day"] != self.today():
            quota.update(day=self.today(), used=0)

        active_ids = None

        def persist():
            with state_lock:
                payload = json.dumps(state, ensure_ascii=False, indent=2) + "\n"
                if len(payload.encode()) > MAX_MANIFEST_BYTES:
                    raise KnowledgeCompilerError("课件同步清单超过上限。")
                _atomic_write(safe_destination(target, marker), payload)
                with self._guard:
                    rows = issue_items(state)
                    if active_ids is not None:
                        rows = [row for row in rows if row["source_id"] in active_ids]
                    for row in rows:
                        if active_ids is None:
                            row['retryable'] = False
                        request = self._manual_requests.get(row['source_id'])
                        if request:
                            row['last_recovery'] = dict(request_id=request['request_id'], action=request['action'], status='queued', phase='queued', calls=0, max_calls=10 if request['action'] == 'retry' else 0)
                    self._set(issue_items=rows)

        def call(model, system, content):
            current = self.settings()
            if self._stop.is_set() or self._cancel.is_set() or not current.course_markdown_enabled or not current.ai_enabled or not current.ai_key_saved or current.archive_root != settings.archive_root or current.ai_base_url != settings.ai_base_url:
                raise DocumentTextError("课件同步已暂停或配置已变更。")
            with state_lock:
                if quota["day"] != self.today():
                    quota.update(day=self.today(), used=0)
                # 仅统计；真正发请求仍受跨任务、跨进程的 10RPM/300kTPM 调度。
                quota["used"] += 1
                persist()
                self._set(calls_today=quota["used"])
            return self.runner(model, system, content)

        def publish(item, mirror, body):
            allowed = {item.get("mirror_hash"), item.get("pending_hash")} - {None}
            payload_hash = digest(body.encode())
            item["pending_hash"] = payload_hash
            persist()
            mirror.parent.mkdir(parents=True, exist_ok=True)
            if mirror.exists() and (not mirror.is_file() or digest(mirror.read_bytes()) not in allowed | {payload_hash}):
                raise DocumentTextError("生成期间对应 MD 已变化，未覆盖。")
            if mirror.is_file() and digest(mirror.read_bytes()) != payload_hash:
                old = mirror.read_bytes()
                backup = safe_destination(target, target / "90_Inbox" / "Previous" / mirror.relative_to(target / "Courses") / (digest(old) + ".md"))
                if backup.exists() and (not backup.is_file() or backup.read_bytes() != old):
                    raise DocumentTextError("历史知识稿副本冲突，未覆盖。")
                if not backup.exists():
                    _atomic_write(backup, old.decode("utf-8"))
            _atomic_write(safe_destination(target, mirror), body)
            item.update(mirror_hash=payload_hash)
            item.pop("pending_hash", None)
            persist()

        wiki_has_more = False
        wiki_next_retry: datetime | None = None

        def update_wiki():
            nonlocal wiki_has_more, wiki_next_retry
            if self.wiki_rebuilder is None:
                return
            cancelled = lambda: self._stop.is_set() or self._cancel.is_set()
            previous = {"built": 0, "cached": 0, "failed": 0, **self.status().get("wiki", {})}
            if cancelled():
                self._set(wiki={**previous, "status": "paused"})
                return
            if self._wiki_retry_at and self._wiki_retry_at > self.now_provider():
                return
            self._set(wiki={**previous, "status": "running", "issues": [], "error": ""})
            fields = (
                "built", "cached", "failed", "total_courses", "published_courses",
                "completed_courses", "partial_courses",
                "total_sources", "covered_sources", "pending_sources",
                "catalog_complete", "issues", "error", "reviewed_sources",
                "completed_batches", "total_batches", "current_course", "current_batch",
                "next_retry_at",
            )
            def on_progress(result):
                if type(result) is not dict:
                    return
                with self._guard:
                    if cancelled():
                        return
                    values = {key: result[key] for key in fields if key in result}
                    self._status["wiki"] = {**self._status.get("wiki", previous),
                                            **values, "status": "running"}
            try:
                result = (self.wiki_rebuilder(call, cancelled, on_progress=on_progress)
                          if self.wiki_progress else self.wiki_rebuilder(call, cancelled))
                if cancelled():
                    self._set(wiki={**self.status().get("wiki", previous), "status": "paused"})
                    return
                values = {key: result[key] for key in fields if key in result}
                values["status"] = result.get("status", "partial")
                self._set(wiki=values)
                self._wiki_waiting_since = self.now_provider()
                self._wiki_retry_at = None
                wiki_has_more = bool(result.get("has_more_batches"))
                wiki_next_retry = None
                if result.get("next_retry_at"):
                    try:
                        parsed = datetime.fromisoformat(result["next_retry_at"])
                        if parsed.tzinfo is None:
                            parsed = parsed.replace(tzinfo=timezone.utc)
                        if parsed > self.now_provider():
                            wiki_next_retry = parsed
                    except (ValueError, TypeError):
                        pass
                issues.extend(result.get("issues", []))
            except Exception:
                if cancelled():
                    self._set(wiki={**self.status().get("wiki", previous), "status": "paused"})
                    return
                error = "课程 Wiki 构建暂未完成；原 MD 保留且仍可阅读。"
                self._wiki_retry_at = self.now_provider() + timedelta(seconds=max(1, self.interval))
                self._set(wiki={**self.status().get("wiki", previous), "status": "unavailable", "error": error})
                issues.append(error)

        persist()
        from .course_path_migration import sync_course_path_changes
        # 归档进程中断后先恢复已登记路径，再加载同一个清单；不调用模型。
        paths = self.paths()
        sync_course_path_changes(source, [p for p in paths if p.is_relative_to(source)], locked=True)
        state = json.loads(marker.read_text(encoding='utf-8'))
        quota = state["quota"]
        candidates = sorted(set(paths), key=lambda path: str(path).casefold())
        candidates = [path for path in candidates if path.suffix.casefold() in AUTO_COURSE_SUFFIXES]
        active_ids = {digest(path.relative_to(source).as_posix().encode())[:16]
                      for path in candidates if path.is_relative_to(source) and path.is_file() and not path.is_symlink()}
        # 已不在磁盘上的陈旧登记项标记为 missing，避免永久显示为失败/待处理；
        # 云盘跨设备恢复或已完成且有有效 Courses/<rel>.md 镜像的条目原样保留。
        for relative, item in list(state['items'].items()):
            try:
                if safe_destination(source, source / relative).is_file():
                    continue
            except (DocumentTextError, KnowledgeCompilerError):
                pass
            status = item.get('status')
            if status in {'completed', 'retained'}:
                try:
                    mirror = safe_destination(target, target / "Courses" / (relative + ".md"))
                    allowed = {item.get('mirror_hash'), item.get('pending_hash')} - {None}
                    if mirror.is_file() and (not allowed or digest(mirror.read_bytes()) in allowed):
                        continue
                except (DocumentTextError, KnowledgeCompilerError, OSError):
                    pass
            if status != 'missing':
                item.update(status='missing')
                for key in ('error', 'retry_after', 'auto_paused', 'last_recovery'):
                    item.pop(key, None)
        for item in state['items'].values():
            _clear_stale_completed_recovery(item)
        persist()  # 路径变化后，即便无需新转换，也要更新活跃来源与可重试项。
        with self._guard:
            requests = self._manual_requests
            self._manual_requests = {}
        manual_retries = set()
        for path in candidates:
            request = item = None
            try:
                relative = path.relative_to(source).as_posix()
                sid = digest(relative.encode())[:16]
                request = requests.pop(sid, None)
                if request is None:
                    continue
                item = state['items'].get(relative)
                if not item or item.get('status') not in ('failed', 'pending', 'source_only'):
                    raise DocumentTextError('课件状态已变化，未执行恢复。')
                if request['action'] == 'retry':
                    if not settings.course_markdown_enabled:
                        raise DocumentTextError('自动同步已暂停，未执行模型重试。')
                    manual_retries.add(relative)
                    item.pop('local_only', None)
                else:
                    recover_local(source, target, path, relative, item, publish,
                                  request.get('markdown') if request['action'] == 'import_md' else None)
                item['last_recovery'] = dict(request_id=request['request_id'], action=request['action'], status='queued' if request['action'] == 'retry' else 'completed', phase='queued' if request['action'] == 'retry' else 'completed', calls=0, max_calls=10 if request['action'] == 'retry' else 0, started_at=self.now_provider().isoformat())
                persist()
                with self._guard:
                    self._manual_results[request['request_id']] = dict(status=item['last_recovery']['status'], source_id=sid)
            except (DocumentTextError, KnowledgeCompilerError, ValueError) as exc:
                if request is not None and item is not None:
                    item['last_recovery'] = dict(request_id=request['request_id'], action=request['action'], status='failed', error=str(exc))
                    persist()
        for sid, request in requests.items():
            with self._guard:
                self._manual_results[request['request_id']] = dict(status='failed', source_id=sid, error='来源已不在同步范围内。')
        if not settings.course_markdown_enabled:
            self._set(status='disabled')
            return
        completed, failed, pending, text_ready = 0, 0, 0, 0
        retained = 0
        issues = []
        self._set(status="running", total=len(candidates), completed=0, failed=0, pending=0,
                  retained=0, progress_known=False, progress_semantics="course_summary_worker",
                  calls_today=quota["used"], output_root=str(target), text_ready=0, issues=[])
        prepared = []
        self._set(phase="local_text", current_file=None)
        # 第一阶段对所有课件先落地本地全文 MD；视觉额度不会使后面的文件完全无 MD。
        for path in candidates:
            if self._stop.is_set() or self._cancel.is_set():
                break
            relative = None
            self._set(current_file=path.name)
            try:
                safe_destination(source, path)
                relative = path.relative_to(source).as_posix()
                if not path.is_file():
                    raise DocumentTextError("来源不存在。")
                if path.is_relative_to(target):
                    raise DocumentTextError("自动输出不能再次作为来源。")
                if path.stat().st_size > MAX_SOURCE_BYTES:
                    if (path.suffix.casefold() == ".pptx" and self.foundation_ready is not None
                            and self.foundation_ready(source, relative)):
                        item = state["items"].setdefault(relative, {})
                        if not item.get("mirror_hash") and not item.get("last_recovery"):
                            # 文本与完整性收据属于本学期队列，视觉队列不虚构第二份镜像。
                            item.update(status="retained", quality_status="source-only",
                                        skipped_parts=["oversize_pptx_foundation"], text_ready=False)
                            item.pop("error", None)
                            retained += 1
                            persist()
                            continue
                    if path.suffix.casefold() == ".pptx" and path.stat().st_size <= MAX_DOCUMENT_FILE_SIZE:
                        existing = state["items"].get(relative)
                        item = existing if isinstance(existing, dict) else {}
                        mirror = safe_destination(target, target / "Courses" / Path(relative + ".md"))
                        allowed = {item.get("mirror_hash"), item.get("pending_hash")} - {None}
                        if mirror.exists() and (not mirror.is_file() or digest(mirror.read_bytes()) not in allowed):
                            raise DocumentTextError("对应 MD 为未登记文件或已被人工修改，未覆盖。")
                        if item.get("mirror_hash") and not mirror.exists():
                            raise DocumentTextError("对应 MD 已被删除，自动更新暂停。")
                        source_hash = _digest_file(path)
                        fingerprint = compilation_fingerprint(source_hash)
                        if (item.get("fingerprint") == fingerprint and item.get("status") == "retained"
                                and item.get("text_ready") and item.get("mirror_hash") and mirror.is_file()):
                            item.update(source_hash=source_hash, source_relative=relative)
                            for key in ("error", "retry_after", "auto_paused", "last_recovery", "auto_execute_attempts", "diagnosis"):
                                item.pop(key, None)
                            text_ready += 1
                            retained += 1
                            persist()
                            continue
                        extracted = None
                        try:
                            from .document_text import _pptx
                            extracted = _pptx(path, MAX_COMPILED_TEXT_CHARS, text_only=True)
                        except (DocumentTextError, OSError, ValueError):
                            extracted = None
                        if (extracted is not None and not extracted.truncated
                                and any('（本页没有可提取文字）' not in u for u in extracted.units)):
                            if _digest_file(path) != source_hash:
                                raise DocumentTextError("提取期间课件已变化，请等待下次同步。")
                            body = ("---\n" + f"type: course-document\nsource: {json.dumps(relative, ensure_ascii=False)}\n"
                                    + f"source_type: pptx\nsource_sha256: {source_hash}\nconverted_by: local-text\n"
                                    + "multimodal_status: unreviewed\n---\n\n"
                                    + f"# {path.stem}\n\n> 原件体积超过 100 MiB，已自动提取全部幻灯片文字供阅读与检索；嵌入媒体及视觉复核跳过。\n\n"
                                    + "\n\n".join(f"## 第 {number} 页\n\n{unit}" for number, unit in enumerate(extracted.units, 1)) + "\n")
                            item = state["items"].setdefault(relative, {})
                            publish(item, mirror, body)
                            item.update(fingerprint=fingerprint, source_hash=source_hash, source_relative=relative,
                                        status="retained", text_ready=True, contract=CONTRACT,
                                        quality_status="source-only", skipped_parts=["oversize_pptx_text_only"],
                                        attempts=0)
                            for key in ("error", "retry_after", "auto_paused", "last_recovery", "auto_execute_attempts", "diagnosis"):
                                item.pop(key, None)
                            text_ready += 1
                            retained += 1
                            persist()
                            continue
                    raise DocumentTextError("原件超过 100 MiB，已停止视觉编译。超大 PPTX 的文字进度请查看本学期本地转换。")
                source_hash = digest(path.read_bytes())
                fingerprint = compilation_fingerprint(source_hash)
                from .course_path_migration import adopt_course_path
                item = adopt_course_path(source, target, relative, source_hash, state, persist)
                item.update(source_hash=source_hash, source_relative=relative)
                if item.get("local_only"):
                    # 仅恢复因重试命中单次额度/超时而被降级为 local_only 的课件；
                    # 用户主动选择 local_text / import_md 以及压缩比异常的原件保持只读隔离。
                    recovery_action = (item.get("last_recovery") or {}).get("action")
                    if (self.auto_execute_errors and item.get("status") == "source_only"
                            and recovery_action == "retry"
                            and not _is_hard_stop_error(item.get("error", ""))):
                        item.pop("local_only", None)
                        item.pop("auto_paused", None)
                        item.pop("retry_after", None)
                        item.update(status="pending", auto_execute_version=AUTO_EXECUTE_RECOVERY_VERSION,
                                    auto_execute_attempts=0)
                        persist()
                    else:
                        text_ready += int(bool(item.get("text_ready")))
                        retained += 1
                        persist()
                        continue
                mirror = safe_destination(target, target / "Courses" / Path(relative + ".md"))
                allowed = {item.get("mirror_hash"), item.get("pending_hash")} - {None}
                stale_deleted_mirror_restored = (
                    "已被删除" in str(item.get("error", ""))
                    and mirror.is_file()
                    and digest(mirror.read_bytes()) in allowed
                )
                if self.auto_execute_errors and stale_deleted_mirror_restored:
                    # 归档恢复后镜像已重新出现且哈希一致：自动撤销由旧竞态留下的暂停。
                    item.update(status="pending", auto_execute_attempts=0,
                                auto_execute_version=AUTO_EXECUTE_RECOVERY_VERSION)
                    item.pop("auto_paused", None)
                    item.pop("retry_after", None)
                    item.pop("error", None)
                    persist()
                if (self.auto_execute_errors
                        and item.get("status") != "retained"
                        and (item.get("status") in ("failed", "pending") or item.get("auto_paused"))
                        and item.get("auto_execute_version") != AUTO_EXECUTE_RECOVERY_VERSION
                        and (not _is_hard_stop_error(item.get("error", "")) or stale_deleted_mirror_restored)):
                    # 保留已有 attempts 与付费检查点，仅唤醒可自动恢复的编译错误一次。
                    item.update(auto_execute_version=AUTO_EXECUTE_RECOVERY_VERSION, auto_execute_attempts=0)
                    item.pop("auto_paused", None)
                    item.pop("retry_after", None)
                    persist()
                if (self.auto_execute_errors
                        and item.get("text_ready")
                        and item.get("mirror_hash")
                        and not item.get("auto_paused")
                        and not _is_hard_stop_error(item.get("error", ""))
                        and (not settings.ai_enabled or not settings.ai_key_saved)
                        and (item.get("status") == "failed"
                             or (item.get("status") == "pending"
                                 and (item.get("diagnosis") or {}).get("code") == "request_outcome_unknown"))):
                    # 基础正文已就绪且仅上次 AI 总结遇到可恢复瞬时错误：关闭 AI 时转为待整理，避免残留陈旧报错与过期诊断。
                    item.update(status="pending")
                    item.pop("error", None)
                    item.pop("retry_after", None)
                    item.pop("diagnosis", None)
                    persist()
                if (not self.deterministic_diagnostics and self.auto_recovery and item.get('status') in ('failed', 'pending')
                        and item.get('auto_recovery_version') != AUTO_RECOVERY_VERSION
                        and any(reason in str(item.get('error', '')) for reason in
                                ('精炼', '主题讲义页码', '请求超时', 'DashboardError', 'PdfiumError'))):
                    # 只唤醒已知可恢复失败一次；付费检查点与其预算绝不重置。
                    item.update(auto_recovery_version=AUTO_RECOVERY_VERSION)
                    item.pop('retry_after', None)
                    item.pop('auto_paused', None)
                    persist()
                # 仅唤醒本次代码已修复的旧失败；不清空证据、已完成稿或网络退避。
                if (not self.deterministic_diagnostics and item.get('status') == 'failed' and item.get('recovery_version') != RECOVERY_VERSION
                        and any(reason in str(item.get('error', '')) for reason in
                                ('PdfiumError', '缺少有效来源引用', '缺少完整主题结构'))):
                    item.update(recovery_version=RECOVERY_VERSION)
                    item.pop('retry_after', None)
                    persist()
                if mirror.exists() and (not mirror.is_file() or digest(mirror.read_bytes()) not in allowed):
                    raise DocumentTextError("对应 MD 为未登记文件或已被人工修改，未覆盖。")
                if item.get("mirror_hash") and not mirror.exists():
                    raise DocumentTextError("对应 MD 已被删除，自动更新暂停。")
                # 新的跳过规则只影响待处理文件；已验收的同来源稿无需打开来源或降级。
                if item.get('fingerprint') == fingerprint and item.get('status') == 'completed' and item.get('text_ready'):
                    text_ready += 1
                    prepared.append((path, relative, fingerprint, item, mirror))
                    continue
                try:
                    skipped = skipped_active_content(path)
                except DocumentTextError as exc:
                    if path.suffix.casefold() != '.pptx' or '压缩比' not in str(exc):
                        raise
                    # 有异常媒体的包绝不交给 Office、图片处理器或模型。仅取逐页 XML 正文。
                    from .document_text import _pptx
                    extracted = _pptx(path, MAX_COMPILED_TEXT_CHARS, text_only=True)
                    if extracted.truncated or not any('（本页没有可提取文字）' not in u for u in extracted.units):
                        raise DocumentTextError('压缩比异常；未取得完整的逐页文字，已保留原件。')
                    if digest(path.read_bytes()) != source_hash:
                        raise DocumentTextError('提取期间课件已变化，请等待下次同步。')
                    body = ('---\ntype: course-document\nsource: ' + json.dumps(relative, ensure_ascii=False)
                            + '\nsource_sha256: ' + source_hash + '\nconverted_by: local-text-fallback'
                            + '\nmultimodal_status: unreviewed\n---\n\n# ' + path.stem
                            + '\n\n原件含压缩比异常的媒体，仅提取逐页文字。图片、附件及公式未经视觉核验。\n\n'
                            + '\n\n'.join(extracted.units) + '\n')
                    publish(item, mirror, body)
                    item.update(fingerprint=fingerprint, status='source_only', text_ready=True,
                                contract=CONTRACT, local_only=True, quality_status='source-only',
                                error='已恢复逐页文字。媒体压缩比异常，未解压，视觉编译暂停。')
                    retained += 1
                    text_ready += 1
                    persist()
                    continue
                if self.static_pptx_policy and path.suffix.casefold() == '.pptx' and skipped and set(skipped) <= set(('external_link', 'embedded_object')):
                    from .pptx_static import extract_static_pptx, STATIC_PPTX_POLICY
                    static_fingerprint = digest((fingerprint + STATIC_PPTX_POLICY).encode())
                    same_source = item.get('fingerprint') in (fingerprint, static_fingerprint)
                    if same_source and (item.get('status') == 'retained' or item.get('static_policy') == STATIC_PPTX_POLICY):
                        retry_ole = (not item.get('static_parser_complete') and not item.get('ole_check_v1')
                                     and item.get('static_reason') in ('Static PPTX contains unsupported graphic data.',
                                                                        'Static PPTX contains unsupported alternate/SmartArt content.',
                                                                        'Static PPTX page text exceeds the extraction budget.'))
                        if item.get('static_policy') != STATIC_PPTX_POLICY or retry_ole:
                            if retry_ole:
                                item['ole_check_v1'] = True
                            try:
                                extracted_static = extract_static_pptx(path)
                                if not extracted_static.complete or digest(path.read_bytes()) != source_hash:
                                    raise DocumentTextError('Static source identity or page coverage is incomplete.')
                                if not item.get('contract'):
                                    body = ('---\ntype: course-document\nsource: ' + json.dumps(relative, ensure_ascii=False)
                                            + '\nsource_sha256: ' + source_hash + '\nconverted_by: local-text'
                                            + '\nmultimodal_status: unreviewed\n---\n\n# ' + path.stem
                                            + '\n\n仅收录静态证据，图表及嵌入对象须对照原件。\n\n'
                                            + '\n\n'.join(page['source_text'] for page in extracted_static.pages) + '\n')
                                    publish(item, mirror, body)
                                    item.update(contract=CONTRACT, text_ready=True)
                                item.pop('static_reason', None)
                                item.update(static_policy=STATIC_PPTX_POLICY, static_parser_complete=True,
                                            fingerprint=static_fingerprint, source_hash=source_hash, status='pending')
                                persist()
                            except DocumentTextError as exc:
                                item.update(static_policy=STATIC_PPTX_POLICY, static_parser_complete=False, static_reason=str(exc))
                                persist()
                        if item.get('static_parser_complete'):
                            fingerprint = static_fingerprint
                            text_ready += 1
                            prepared.append((path, relative, fingerprint, item, mirror))
                            continue
                if skipped:
                    oversize = any(reason.startswith('oversize_reference_') for reason in skipped)
                    if item.get('fingerprint') != fingerprint or item.get('status') != 'retained':
                        if oversize and mirror.is_file():
                            # 过重教材（>50 MiB 或非课件 PDF >200 页）只暂停 AI 编译；
                            # 已有正文镜像与检查点原样保留，不覆盖、不清空。
                            item.update(fingerprint=fingerprint, status='retained', text_ready=True,
                                        skipped_parts=skipped, quality_status='source-only', attempts=0)
                        else:
                            body = retained_source_markdown(source, path, source_hash, skipped)
                            if digest(path.read_bytes()) != source_hash:
                                raise DocumentTextError('提取期间课件已变化，请等待下次同步。')
                            publish(item, mirror, body)
                            item.update(fingerprint=fingerprint, status='retained', text_ready=True,
                                        skipped_parts=skipped, quality_status='source-only', attempts=0)
                        item.pop('retry_after', None)
                        item.pop('error', None)
                        persist()
                    text_ready += 1
                    retained += 1
                    continue
                if item.get("fingerprint") != fingerprint or not item.get("text_ready"):
                    extracted = extract_document(path, path.name, max_chars=MAX_COMPILED_TEXT_CHARS)
                    if extracted.truncated:
                        raise DocumentTextError("正文提取达到上限，未把不完整课件标为完成。")
                    if digest(path.read_bytes()) != source_hash:
                        raise DocumentTextError("提取期间课件已变化，请等待下次同步。")
                    body = ("---\n" + f"type: course-document\nsource: {json.dumps(relative, ensure_ascii=False)}\nsource_type: {path.suffix.casefold()[1:]}\nsource_sha256: {source_hash}\nconverted_by: local-text\nmultimodal_status: pending\n" + "---\n\n"
                            + f"# {path.stem}\n\n> 已提取本地正文；图像、图表与公式的多模态复核待自动续编，不视为视觉编译完成。\n\n"
                            + "\n\n".join(f"## 第 {number} 页\n\n{unit}" for number, unit in enumerate(extracted.units, 1)) + "\n")
                    item.update(fingerprint=fingerprint, attempts=item.get("attempts", 0) if relative in manual_retries else 0, status="pending", contract=CONTRACT)
                    item.pop('retry_after', None)
                    # 升级编译契约时保留旧稿，只有完整新稿验收后才原子替换镜像。
                    if not item.get("text_ready"):
                        publish(item, mirror, body)
                    item["text_ready"] = True
                    persist()
                text_ready += 1
                prepared.append((path, relative, fingerprint, item, mirror))
            except (DocumentTextError, KnowledgeCompilerError) as exc:
                failed += 1
                issues.append((relative + "：" if relative else "") + str(exc))
                from .course_path_migration import CoursePathMigrationError
                if isinstance(exc, CoursePathMigrationError):
                    continue
                if relative is not None:
                    state["items"].setdefault(relative, {}).update(status="failed", error=str(exc))
                    if state['items'][relative].get('last_recovery', {}).get('status') in ('queued', 'running'):
                        state['items'][relative]['last_recovery'].update(status='failed', phase='failed', error=str(exc))
                    persist()
            except Exception:
                failed += 1
                issues.append((relative + "：" if relative else "") + "本地正文提取失败；现有文件保留。")
            self._set(text_ready=text_ready, failed=failed, issues=issues[:20])
        # 本地扫描完成后即刷新通用课程基础信息档案（无须等待 AI 总结或全量 Wiki 完成）。
        if self.profile_rebuilder is not None and not self._stop.is_set() and not self._cancel.is_set():
            try:
                self.profile_rebuilder(cancelled=lambda: self._stop.is_set() or self._cancel.is_set())
            except Exception:
                pass
        # 基础正文转换无需 AI；配置缺失不应挡住所有本地 MD。
        if not settings.ai_enabled or not settings.ai_key_saved:
            for item in state['items'].values():
                if item.get('last_recovery', {}).get('status') == 'queued':
                    item['last_recovery'].update(status='paused', phase='paused', error='等待 AI 连接配置，已保留本次恢复请求和已有稿。')
            persist()
            already_completed = sum(
                1 for _, _, fp, item, _ in prepared
                if item.get("fingerprint") == fp and item.get("status") == "completed"
            )
            self._set(status="needs_ai", phase="waiting_ai", current_file=None,
                      completed=already_completed, pending=len(prepared) - already_completed,
                      retained=retained, issues=issues[:20])
            return
        # 自动模式轮转小批，释放全库锁；手工模式兼容完整一轮。
        if not self.max_documents_per_cycle:
            self._set(phase="wiki", current_file=None)
            update_wiki()
        prepared.sort(key=lambda entry: (entry[1] not in manual_retries, str(entry[3].get("last_dispatched_at") or "")))
        dispatched = 0
        selected = []
        has_runnable = False
        next_retry = None
        for index, (path, relative, fingerprint, item, mirror) in enumerate(prepared):
            self._set(phase="ai_summary", current_file=path.name)
            if self._stop.is_set() or self._cancel.is_set():
                pending += len(prepared) - index
                break
            try:
                if item.get("fingerprint") == fingerprint and item.get("status") == "completed":
                    if not mirror.is_file() or digest(mirror.read_bytes()) != item.get("mirror_hash"):
                        raise DocumentTextError("对应 MD 已被人工修改或删除，已保留；自动更新暂停。")
                    completed += 1
                    continue
                if self.deterministic_diagnostics and relative not in manual_retries:
                    from .compilation_diagnostics import diagnose_source, DIAGNOSTIC_POLICY, _result
                    check_key = digest((fingerprint + str(item.get('attempts', 0)) + str(item.get('error', ''))).encode())
                    checks = item.get('diagnostic_checks', 0)
                    if type(checks) is not int or not 0 <= checks <= 3:
                        raise DocumentTextError('自动排障预算记录损坏；已有计数保留，不重置。')
                    diagnosis = item.get('diagnosis')
                    if type(diagnosis) is not dict:
                        diagnosis = None
                    else:
                        # Saved descriptions/approval flags are not authority.
                        # Re-derive only controlled reason codes from native rules.
                        from .compilation_diagnostics import REASONS
                        code = diagnosis.get('code')
                        diagnosis = _result(code, item) if code in REASONS else None
                    if not self.auto_execute_errors and (item.get('auto_paused') or item.get('attempts', 0) >= 8):
                        diagnosis = _result('requires_authorized_segmented_repair', item)
                    needs_refresh = (item.get('diagnostic_identity') != check_key
                                     or item.get('diagnostic_policy') != DIAGNOSTIC_POLICY
                                     or diagnosis is None
                                     or (self.auto_execute_errors and diagnosis.get('code') == 'requires_authorized_segmented_repair'))
                    if needs_refresh:
                        if not self.auto_execute_errors and item.get('diagnostic_checks', 0) >= 3:
                            diagnosis = _result('requires_authorized_segmented_repair', item)
                        else:
                            diagnosis = diagnose_source(source, path, target, item)
                            item['diagnostic_checks'] = min(3, item.get('diagnostic_checks', 0) + 1)
                        item.update(diagnosis=diagnosis, diagnostic_identity=check_key, diagnostic_policy=DIAGNOSTIC_POLICY)
                        persist()
                    blocked_by_diag = (diagnosis.get('code') in HARD_BLOCK_DIAGNOSIS_CODES
                                       if self.auto_execute_errors else not diagnosis.get('automatic_allowed'))
                    if blocked_by_diag:
                        failed += 1
                        item['auto_paused'] = True
                        item['status'] = 'failed'
                        issues.append(diagnosis['reason'])
                        persist()
                        continue
                # 失败逐步退避，不设每日调用总额，也不因3次失败锁死任务。
                attempts = item.get("attempts", 0) if item.get("fingerprint") == fingerprint or relative in manual_retries else 0
                if self.auto_execute_errors and relative not in manual_retries:
                    auto_attempts = item.get("auto_execute_attempts", 0)
                    if auto_attempts >= AUTO_EXECUTE_MAX_ATTEMPTS:
                        item.update(auto_paused=True, status='failed')
                        persist()
                elif self.auto_recovery and attempts >= 8 and relative not in manual_retries:
                    # 版本唤醒也不能补充失败预算；局部兼容修复可离线复验检查点。
                    item.update(auto_paused=True, status='failed')
                    persist()
                if (self.auto_recovery or self.auto_execute_errors) and item.get('fingerprint') == fingerprint and item.get('auto_paused') and relative not in manual_retries:
                    failed += 1
                    issues.append(relative + '：自动恢复已暂停；已有内容保留。')
                    continue
                if item.get("fingerprint") == fingerprint and item.get("retry_after") and relative not in manual_retries:
                    try:
                        retry_at = datetime.fromisoformat(item['retry_after'])
                        if retry_at.tzinfo is None:
                            retry_at = retry_at.replace(tzinfo=timezone.utc)
                        if retry_at > self.now_provider():
                            next_retry = min(next_retry, retry_at) if next_retry else retry_at
                            failed += 1
                            issues.append(relative + "：冷却后自动续编。")
                            continue
                    except (ValueError, TypeError):
                        pass
                # 已编辑镜像即使源更新也不能调用模型/覆盖。
                allowed_hashes = {item.get("mirror_hash"), item.get("pending_hash")} - {None}
                if mirror.exists() and (not mirror.is_file() or digest(mirror.read_bytes()) not in allowed_hashes):
                    raise DocumentTextError("对应 MD 为未登记文件或已被人工修改，未覆盖。")
                if relative not in manual_retries and self.max_documents_per_cycle and dispatched >= self.max_documents_per_cycle:
                    pending += 1
                    has_runnable = True
                    continue
                dispatched += 1
                item.update(fingerprint=fingerprint, attempts=min(1_000_000, attempts + 1), attempt_day=self.today(), status="pending")
                item["last_dispatched_at"] = self.now_provider().isoformat()
                state["items"][relative] = item
                persist()
                selected.append((path, relative, item, mirror, attempts))
            except (DocumentTextError, KnowledgeCompilerError) as exc:
                failed += 1
                issues.append(relative + '：' + str(exc))
                item.update(status='failed', error=str(exc))
                if item.get('last_recovery', {}).get('status') == 'queued':
                    item['last_recovery'].update(status='failed', phase='failed', error=str(exc))
                persist()

        # 只剩一两份可执行课件时，短切片会让第三页因额度提前退出，
        # 随后只能等待最后的慢页。少量任务扩至最多六次，仍由共享限流预约。
        effective_slice_calls = self.slice_calls
        if (self.auto_recovery and self.workers > 1 and 0 < len(selected) <= 2
                and 0 < self.slice_calls < 6):
            effective_slice_calls = min(6, self.slice_calls * 3)

        def compile_one(entry):
            path = entry[0]
            item = entry[2]
            recovery = item.get('last_recovery')
            tracking = bool(recovery and recovery.get('status') in ('queued', 'running'))
            def progress(values):
                if not tracking:
                    return
                with state_lock:
                    recovery.update(values, status='running', updated_at=self.now_provider().isoformat())
                    events = recovery.setdefault('steps', [])
                    event = dict(phase=recovery.get('phase'), at=recovery['updated_at'], current_page=recovery.get('current_page') if recovery.get('phase') == 'page_saved' else None, calls=recovery.get('calls', 0))
                    if not events or any(events[-1].get(key) != event.get(key) for key in ('phase', 'current_page', 'calls')):
                        events.append(event)
                        del events[:-20]
                    persist()
            def scoped_call(model, system, content):
                if tracking:
                    with state_lock:
                        if recovery.get('calls', 0) >= recovery['max_calls']:
                            raise DocumentTextError('本次模型调用额度已用尽，已保存现有进度。')
                        progress(dict(phase='waiting_model', model=model, calls=recovery.get('calls', 0)+1))
                response = call(model, system, content)
                progress(dict(phase='model_returned'))
                return response
            if self._stop.is_set() or self._cancel.is_set():
                raise CompilationDeferred('同步已取消，检查点保留。')
            progress(dict(phase='checking_source', attempt=item.get('attempts', 0)))
            kwargs = {'max_calls': 0}
            if entry[1] in manual_retries:
                kwargs.update(max_calls=10, text_first=True)
                progress(dict(phase='repairing_content', strategy='正文优先 → 内容/结构修复 → 本地正文兜底（总结上限5000字）'))
            if self.compiler_factory is DocumentCompiler:
                kwargs.update(review_percent=self.review_percent, parallel_batches=self.parallel_batches,
                              auto_recovery=self.auto_recovery or entry[1] in manual_retries,
                              content_recovery=(entry[1] in manual_retries or self.auto_execute_errors),
                              auto_execute_errors=self.auto_execute_errors,
                              static_pptx=self.static_pptx_policy,
                              retry_attempt=int(item.get('attempts', 0) or 0),
                              progress_callback=progress)
            if self.slice_calls and entry[1] not in manual_retries:
                kwargs.update(slice_calls=effective_slice_calls, text_first=True)
            local = self.compiler_factory(scoped_call, self._cancel, **kwargs)
            from .ai_runtime import cancellation_scope
            with cancellation_scope(lambda: self._stop.is_set() or self._cancel.is_set() or not self.settings().ai_enabled):
                options = {"identity_relative": item["compilation_source"]} if item.get("compilation_source") else {}
                return local.compile(source, path, target, **options)

        # 在输出锁内及时重新发布可复用批次。其它模型请求可能持续数分钟。
        def recover_wiki():
            if self.wiki_recover is None or self._stop.is_set() or self._cancel.is_set():
                return
            try:
                result = self.wiki_recover(cancelled=lambda: self._stop.is_set() or self._cancel.is_set())
                issues.extend(result.get("issues", []))
            except Exception:
                issues.append("课程索引暂未刷新，已完成的课件和审校证据保留。")

        # 只有不同文件的编译进入线程池；清单、镜像发布和计数由协调线程串行提交。
        with ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix='course-compile') as pool:
            futures = {pool.submit(compile_one, entry): entry for entry in selected}
            for future in as_completed(futures):
                path, relative, item, mirror, attempts = futures[future]
                previous_hash = item.get("mirror_hash")
                with state_lock:
                    try:
                        note = future.result()
                        if self._stop.is_set() or self._cancel.is_set():
                            raise CompilationDeferred('同步已取消，检查点保留。')
                        if item.get('last_recovery', {}).get('status') == 'running':
                            item['last_recovery'].update(phase='saving_markdown')
                            persist()
                        self._publish_compiled_note(note, mirror, target, item, publish)
                        if not item.get('static_policy'):
                            item['attempts'] = 0
                        item.pop('retry_after', None)
                        item.pop('error', None)
                        item.pop('auto_paused', None)
                        item.pop('auto_execute_attempts', None)
                        if (item.get('last_recovery') or {}).get('status') not in ('queued', 'running'):
                            item.pop('last_recovery', None)
                        persist()
                        completed += 1
                    except CompilationDeferred:
                        item.update(status='pending', attempts=attempts)
                        item.pop('retry_after', None)
                        item.pop('error', None)
                        persist()
                        pending += 1
                        has_runnable = True
                    except (DocumentTextError, KnowledgeCompilerError) as exc:
                        if self._stop.is_set() or self._cancel.is_set():
                            item.update(status='pending', attempts=attempts)
                            if item.get('last_recovery', {}).get('status') in ('queued', 'running'):
                                item['last_recovery'].update(status='paused', phase='paused')
                            persist()
                            pending += 1
                            continue
                        if (self.auto_execute_errors and relative in manual_retries
                                and ('API 调用上限' in str(exc) or '模型调用额度已用尽' in str(exc))):
                            # 大课件单次手选重试耗尽 10 次调用时保留检查点，由自动同步继续续编，不降级为 local_only。
                            item.update(status='pending', attempts=attempts)
                            item.pop('retry_after', None)
                            item.pop('auto_paused', None)
                            if item.get('last_recovery', {}).get('status') in ('queued', 'running'):
                                item['last_recovery'].update(status='paused', phase='paused',
                                                             outcome='已保存最新页面进度，将由自动同步继续完成。')
                            persist()
                            pending += 1
                            has_runnable = True
                            continue
                        failed += 1
                        category = str(getattr(exc, 'category', ''))
                        if self.auto_execute_errors:
                            auto_attempts = item.get('auto_execute_attempts', 0) + 1
                            item['auto_execute_attempts'] = auto_attempts
                            delay = recovery_delay_seconds(auto_attempts, str(exc) + category)
                        else:
                            delay = recovery_delay_seconds(item.get('attempts', 1), str(exc) + category) if self.auto_recovery else retry_delay_seconds(item.get('attempts', 1))
                        retry_at = self.now_provider() + timedelta(seconds=delay)
                        item.update(status='failed', error=str(exc), retry_after=retry_at.isoformat())
                        if self.auto_execute_errors:
                            if _is_hard_stop_error(exc, category) or item.get('auto_execute_attempts', 0) >= AUTO_EXECUTE_MAX_ATTEMPTS:
                                item['auto_paused'] = True
                            else:
                                next_retry = min(next_retry, retry_at) if next_retry else retry_at
                        elif self.auto_recovery and ('自动修复额度已用尽' in str(exc) or item.get('attempts', 0) >= 8
                                or category in ('authentication', 'credential', 'endpoint_or_model', 'request_parameters', 'storage')):
                            item['auto_paused'] = True
                        else:
                            next_retry = min(next_retry, retry_at) if next_retry else retry_at
                        issues.append(relative + '：' + str(exc))
                        persist()
                    except Exception as exc:
                        failed += 1
                        if self.auto_execute_errors:
                            auto_attempts = item.get('auto_execute_attempts', 0) + 1
                            item['auto_execute_attempts'] = auto_attempts
                            delay = recovery_delay_seconds(auto_attempts, type(exc).__name__)
                        else:
                            delay = recovery_delay_seconds(item.get('attempts', 1), type(exc).__name__) if self.auto_recovery else retry_delay_seconds(item.get('attempts', 1))
                        retry_at = self.now_provider() + timedelta(seconds=delay)
                        item.update(status='failed', error='处理失败；已有文件保留。', retry_after=retry_at.isoformat())
                        if self.auto_execute_errors:
                            if item.get('auto_execute_attempts', 0) >= AUTO_EXECUTE_MAX_ATTEMPTS:
                                item['auto_paused'] = True
                            else:
                                next_retry = min(next_retry, retry_at) if next_retry else retry_at
                        elif self.auto_recovery and item.get('attempts', 0) >= 8:
                            item['auto_paused'] = True
                        else:
                            next_retry = min(next_retry, retry_at) if next_retry else retry_at
                        issues.append(relative + '：处理失败；已有文件保留。')
                        persist()
                    if relative in manual_retries and item.get('status') == 'failed' and not (
                            self.auto_execute_errors and not _is_hard_stop_error(item.get('error', ''))):
                        recovery = item['last_recovery']
                        recovery.update(phase='local_text_fallback', fallback_reason=item.get('error'))
                        recovery.setdefault('steps', []).append(dict(phase='local_text_fallback', at=self.now_provider().isoformat()))
                        persist()
                        try:
                            recover_local(source, target, path, relative, item, publish)
                        except (DocumentTextError, KnowledgeCompilerError, OSError) as exc:
                            recovery['fallback_error'] = str(exc)
                        else:
                            item.pop('retry_after', None)
                            item['auto_paused'] = True
                            recovery['outcome'] = '已保留可阅读正文；AI总结及视觉复核未完成。'
                    if item.get('last_recovery', {}).get('status') in ('queued', 'running'):
                        status = 'source_only' if item.get('status') == 'source_only' else 'completed'  if item.get('status') == 'completed' else 'paused' if item.get('status') == 'pending' else 'failed'
                        item['last_recovery'].update(status=status, phase=status, updated_at=self.now_provider().isoformat())
                        item['last_recovery'].setdefault('steps', []).append(dict(phase=status, at=self.now_provider().isoformat()))
                        del item['last_recovery']['steps'][:-20]
                        if item.get('error'):
                            item['last_recovery']['error'] = item['error']
                        persist()
                    self._set(completed=completed, failed=failed, pending=pending, issues=issues[:20])
                if item.get("mirror_hash") != previous_hash:
                    recover_wiki()
        # 先给首批正文时间；持续切片最多等待一个同步间隔，避免 Wiki 永久饥饿。
        if has_runnable and self._wiki_waiting_since is None:
            self._wiki_waiting_since = self.now_provider()
        wiki_due = self._wiki_waiting_since is not None and (self.now_provider() - self._wiki_waiting_since).total_seconds() >= self.interval
        if (not self.max_documents_per_cycle or not has_runnable or wiki_due) and not self._manual_requests:
            self._set(phase="wiki", current_file=None)
            update_wiki()
        if self.auto_execute_errors:
            if wiki_has_more:
                has_runnable = True
            if wiki_next_retry is not None:
                next_retry = min(next_retry, wiki_next_retry) if next_retry else wiki_next_retry
        if self._stop.is_set() or self._cancel.is_set():
            for item in state['items'].values():
                if item.get('last_recovery', {}).get('status') in ('queued', 'running'):
                    item['last_recovery'].update(status='paused', phase='paused')
            persist()
        self._set(status="paused" if self._cancel.is_set() else "running" if has_runnable else "completed_with_warnings" if failed or issues else "completed",
                  phase="idle", current_file=None,
                  progress_known=True,
                  completed=completed, retained=retained, failed=failed, pending=pending, has_runnable=has_runnable,
                  next_retry_at=next_retry.isoformat() if next_retry else None,
                  calls_today=quota["used"], issues=issues[:20])

    @staticmethod
    def _publish_compiled_note(note, mirror, target, item, publish):
        # 同一文件映射保留扩展名，避免 lecture.pdf / lecture.pptx 重名。
        body = note.read_text(encoding="utf-8")
        if item.get("source_relative"):
            import re
            body = re.sub(r"^source: .*$", "source: " + json.dumps(item["source_relative"], ensure_ascii=False), body, count=1, flags=re.M)
        asset_prefix = Path(os.path.relpath(note.parent / "assets", mirror.parent)).as_posix()
        page_prefix = Path(os.path.relpath(note.parent / "pages", mirror.parent)).as_posix()
        study_prefix = Path(os.path.relpath(note.parent / 'study', mirror.parent)).as_posix()
        body = body.replace('(study/', '(' + quote(study_prefix, safe='/') + '/')
        for number in range(1, 501):
            body = body.replace(f"(assets/page-{number:04d}.jpg)", "(" + quote(asset_prefix + f"/page-{number:04d}.jpg", safe="/") + ")")
            body = body.replace(f"(pages/page-{number:04d}.md)", "(" + quote(page_prefix + f"/page-{number:04d}.md", safe="/") + ")")
        for name in ('source-basis.md', 'static-inventory.json'):
            prefix = Path(os.path.relpath(note.parent / name, mirror.parent)).as_posix()
            body = body.replace('(' + name + ')', '(' + quote(prefix, safe='/') + ')')
        publish(item, mirror, body)
        if 'quality_status: static-source-' in body:
            item['quality_status'] = 'static-source-sampled' if 'quality_status: static-source-sampled' in body else 'static-source-reviewed'
        from sjtu_learning_assistant.knowledge_summary import SUMMARY_CONTRACT
        item.update(status="completed", contract=SUMMARY_CONTRACT, document=note.relative_to(target).as_posix())
