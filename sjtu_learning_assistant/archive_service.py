"""安全、可恢复的 Canvas 课程文件本地归档服务。"""

from __future__ import annotations

import errno
import hashlib
import itertools
import json
import os
import re
import stat
import tempfile
import time
import unicodedata
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import quote, urljoin, urlparse

import httpx
from sqlalchemy import Engine, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from sjtu_learning_assistant.ai_classifier import (
    AIClassificationError,
    ClassificationInput,
    OpenAIClassificationClient,
    classification_fingerprint,
)
from sjtu_learning_assistant.material_classifier import (
    CATEGORY_LABELS,
    LEGACY_CATEGORY_LABELS,
    archive_folder_names,
    category_label,
    classify_material,
    is_known_category,
    load_module_signals,
    normalize_category,
    safe_folder_chain,
)
from sjtu_learning_assistant.models import Course, CourseFile, CourseFolder
from sjtu_learning_assistant.canvas_sync import ensure_same_origin

DEFAULT_ARCHIVE_ROOT = Path.home() / "Documents" / "SJTU Study"
MAX_DOWNLOAD_BYTES = 500 * 1024 * 1024
DOWNLOAD_ATTEMPTS = 3
MAX_REDIRECTS = 5
RETRY_DELAYS_SECONDS = (0.1, 0.5)
REPLACE_RETRY_DELAYS_SECONDS = (0.05, 0.1, 0.25)
REDIRECT_STATUS_CODES = (301, 302, 303, 307, 308)
TERM_PATTERN = re.compile(r"^(\d{4})-(\d{4})\s+(Fall|Spring)$", re.IGNORECASE)
INVALID_PATH_CHARS = re.compile(r'[\x00-\x1f\x7f/:\\<>"|?*]+')
WINDOWS_RESERVED_NAME = re.compile(
    r"^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(\..*)?$", re.IGNORECASE
)
SPACE_RUN = re.compile(r"\s+")
URL_QUERY = re.compile(r"(https?://[^\s?#'\"<>]+)[?#][^\s'\"<>]*", re.IGNORECASE)
PATH_SEPARATOR_RUN = re.compile(r"[\s\-_—–·•/\\:：.()\[\]（）【】]+")
BRACKETED_TEXT = re.compile(r"[（(\[【].*?[）)\]】]")


class ArchiveError(RuntimeError):
    """可展示给用户的归档错误。"""


class ArchiveSizeExceeded(ArchiveError):
    """来源确实超过单文件安全上限，不是临时空间不足。"""


@dataclass(frozen=True)
class ArchiveFileContext:
    source_id: str
    course_name: str
    term_name: str
    display_name: str
    expected_size: int | None
    source_updated_at: datetime | None
    local_path: str | None
    download_status: str
    download_attempts: int
    downloaded_size: int | None
    downloaded_sha256: str | None
    downloaded_source_updated_at: datetime | None
    folder_names: tuple[str, ...]
    file_id: int = 0
    course_id: int = 0
    category: str = "other"
    course_code: str | None = None
    module_names: tuple[str, ...] = ()
    module_item_names: tuple[str, ...] = ()
    ai_category: str | None = None
    ai_fingerprint: str | None = None
    ai_model: str | None = None
    rule_category: str = "other"
    canvas_folder_names: tuple[str, ...] = ()
    manual_category: str | None = None
    manual_folder_id: int | None = None
    manual_override: bool = False
    course_source_id: str = ""
    cloud_path: str | None = None
    cloud_size: int | None = None
    cloud_backed_up_at: datetime | None = None


@dataclass(frozen=True)
class DownloadResult:
    source_id: str
    status: str
    local_path: str | None = None
    size: int | None = None
    sha256: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class ArchiveSummary:
    term_name: str
    downloaded: int
    unchanged: int
    failed: int
    results: tuple[DownloadResult, ...]
    skipped: bool = False
    message: str | None = None
    classified: int = 0
    reused: int = 0
    fallback: int = 0


@dataclass(frozen=True)
class OrganizeSummary:
    moved: int
    unchanged: int
    failed: int
    results: tuple[DownloadResult, ...]
    classified: int = 0
    reused: int = 0
    fallback: int = 0
    knowledge_migrated: int = 0
    knowledge_issues: tuple[str, ...] = ()


@dataclass(frozen=True)
class ClassificationSummary:
    classified: int = 0
    reused: int = 0
    fallback: int = 0


def derive_current_term(on_date: date | None = None) -> str:
    """按当前日期推导 Canvas 学年学期，例如 2026-09 -> 2026-2027 Fall。"""
    value = on_date or date.today()
    if value.month >= 8:
        return f"{value.year}-{value.year + 1} Fall"
    return f"{value.year - 1}-{value.year} Spring"


def normalize_term(value: str | None) -> str:
    if value is None:
        raise ArchiveError("课程缺少学期名称，无法归档。")
    normalized = SPACE_RUN.sub(" ", value.strip())
    match = TERM_PATTERN.fullmatch(normalized)
    if match is None or int(match.group(2)) != int(match.group(1)) + 1:
        raise ArchiveError(
            "学期格式必须为 YYYY-YYYY Fall 或 YYYY-YYYY Spring。"
        )
    return f"{match.group(1)}-{match.group(2)} {match.group(3).title()}"


def sanitize_component(
    value: str, *, fallback: str, max_length: int = 120, max_bytes: int = 240
) -> str:
    """清洗单个路径组件；绝不允许输入产生目录层级。"""
    cleaned = INVALID_PATH_CHARS.sub("_", str(value))
    cleaned = SPACE_RUN.sub(" ", cleaned).strip(" .")
    if cleaned in {"", ".", ".."}:
        cleaned = fallback
    if WINDOWS_RESERVED_NAME.match(cleaned):
        # Windows 设备名（含扩展名，如 NUL.txt、COM1.pdf）不能作为文件或目录名。
        cleaned = f"_{cleaned}"
    if len(cleaned) > max_length:
        suffix = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:10]
        extension = Path(cleaned).suffix
        if len(extension) > 16 or len(extension) >= max_length - 24:
            extension = ""
        head = cleaned[: max_length - 13 - len(extension)].rstrip(" .")
        cleaned = f"{head} [{suffix}]{extension}"
    if len(cleaned.encode("utf-8")) > max_bytes:
        suffix = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
        suffix = "".join(itertools.islice(suffix, 10))
        extension = Path(cleaned).suffix
        if len(extension.encode("utf-8")) > 24:
            extension = ""
        marker = " " + chr(91) + suffix + chr(93) + extension
        budget = max_bytes - len(marker.encode("utf-8"))
        stem = cleaned.removesuffix(extension) if extension else cleaned
        while len(stem.encode("utf-8")) > budget:
            stem = "".join(itertools.islice(stem, max(0, len(stem) - 1)))
        cleaned = stem.rstrip(" .") + marker
    return cleaned


def normalized_path_key(value: str) -> str:
    """Comparable directory key: Unicode/case/spacing/separator insensitive."""
    normalized = unicodedata.normalize("NFKC", str(value)).strip().casefold()
    return PATH_SEPARATOR_RUN.sub("", normalized)


def _canonical_folder_component(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", str(value)).strip().casefold()
    normalized = PATH_SEPARATOR_RUN.sub(" ", normalized).strip()
    return sanitize_component(normalized, fallback="Unnamed Folder")


def _course_alias_keys(course_name: str, course_code: str | None) -> set[str]:
    name_key = normalized_path_key(course_name)
    code_key = normalized_path_key(course_code or "")
    aliases = {key for key in (name_key, code_key) if key}
    without_brackets = normalized_path_key(BRACKETED_TEXT.sub("", course_name))
    if without_brackets:
        aliases.add(without_brackets)
    if code_key and code_key in name_key:
        without_code = name_key.replace(code_key, "")
        if without_code:
            aliases.add(without_code)
    return aliases


def canonical_folder_chain(
    folder_names: Iterable[str],
    *,
    course_name: str,
    course_code: str | None,
    category: str | None,
) -> tuple[str, ...]:
    """Remove pseudo roots/category layers and collapse repeated folder blocks."""
    ignored = _course_alias_keys(course_name, course_code)
    if category:
        ignored.update(
            (normalized_path_key(category), normalized_path_key(category_label(category)))
        )

    reduced: list[tuple[str, str]] = []
    for raw_name in folder_names:
        display = _canonical_folder_component(raw_name)
        key = normalized_path_key(display)
        if not key or key in ignored:
            continue
        if reduced and reduced[-1][1] == key:
            continue
        reduced.append((display, key))
        while True:
            keys = [item[1] for item in reduced]
            duplicate_width = next(
                (
                    width
                    for width in range(1, len(keys) // 2 + 1)
                    if keys[-2 * width : -width] == keys[-width:]
                ),
                None,
            )
            if duplicate_width is None:
                break
            del reduced[-duplicate_width:]
    return tuple(item[0] for item in reduced)


def add_source_id_suffix(filename: str, source_id: str) -> str:
    path = Path(filename)
    safe_id = sanitize_component(source_id, fallback="unknown", max_length=48)
    if path.suffix:
        return f"{path.stem} [{safe_id}]{path.suffix}"
    return f"{filename} [{safe_id}]"


def ensure_within_root(root: Path, candidate: Path) -> Path:
    lexical_root = root.expanduser().absolute()
    lexical_candidate = candidate.expanduser().absolute()
    resolved_root = lexical_root.resolve(strict=False)
    try:
        lexical_candidate.relative_to(lexical_root)
        if lexical_candidate != lexical_root:
            # 只解析父目录：最终文件即使是指向 root 外的 symlink，也应交给
            # lstat/unlink 安全解除，绝不能因 resolve 而读取或写入其指向内容。
            lexical_candidate.parent.resolve(strict=False).relative_to(resolved_root)
    except ValueError as exc:
        raise ArchiveError("归档路径越过了 archive root，已拒绝写入。") from exc
    return lexical_candidate


def _path_mode(path: Path) -> int | None:
    try:
        return path.lstat().st_mode
    except FileNotFoundError:
        return None


def _is_regular_file(path: Path) -> bool:
    mode = _path_mode(path)
    return mode is not None and stat.S_ISREG(mode)


def _same_physical_file(first: Path, second: Path) -> bool:
    """大小写不敏感文件系统上不同写法的路径可能指向同一文件；用 lstat 身份判断。"""
    try:
        first_stat = first.lstat()
        second_stat = second.lstat()
    except OSError:
        return False
    if not first_stat.st_ino or not second_stat.st_ino:
        # FAT/exFAT 等可能不提供稳定文件号：退回大小写无关的路径比较。误判为
        # “同一文件”只会跳过移动/删除（安全方向），绝不误删唯一副本。
        return os.path.normcase(os.path.abspath(first)).casefold() == (
            os.path.normcase(os.path.abspath(second)).casefold()
        )
    return (first_stat.st_dev, first_stat.st_ino) == (
        second_stat.st_dev,
        second_stat.st_ino,
    )


def _ensure_safe_directory(root: Path, directory: Path) -> Path:
    """创建 root 内目录，拒绝任何现存 symlink 或非目录组件。"""
    lexical_root = root.expanduser().absolute()
    lexical_directory = directory.expanduser().absolute()
    try:
        relative = lexical_directory.relative_to(lexical_root)
    except ValueError as exc:
        raise ArchiveError("归档目录越过了 archive root，已拒绝写入。") from exc

    components = list(reversed(relative.parents))
    components.append(relative)
    for component in components:
        candidate = lexical_root if component == Path() else lexical_root / component
        mode = _path_mode(candidate)
        if mode is None:
            try:
                candidate.mkdir()
            except FileExistsError:
                pass  # 并发创建；下方仍按 lstat 结果校验 symlink/目录。
            mode = _path_mode(candidate)
        if mode is not None and stat.S_ISLNK(mode):
            raise ArchiveError("归档目录包含 symlink，已拒绝写入。")
        if mode is None or not stat.S_ISDIR(mode):
            raise ArchiveError("归档目录路径包含非目录对象，已拒绝写入。")
    return ensure_within_root(lexical_root, lexical_directory)


def _remove_target_symlink(path: Path) -> None:
    mode = _path_mode(path)
    if mode is not None and stat.S_ISLNK(mode):
        path.unlink()


def _open_regular_readonly(path: Path):
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ArchiveError("归档对象不是普通文件，已拒绝读取。")
        return os.fdopen(descriptor, "rb")
    except Exception:
        os.close(descriptor)
        raise


def _copy_regular_file(source: Path, destination: Path) -> None:
    """仅通过 no-follow 文件描述符复制普通文件。"""
    if _path_mode(destination) is not None:
        raise ArchiveError("版本归档目标已存在，已拒绝覆盖。")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    with _open_regular_readonly(source) as input_stream:
        source_mode = stat.S_IMODE(os.fstat(input_stream.fileno()).st_mode)
        descriptor = os.open(destination, flags, source_mode or 0o600)
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise ArchiveError("版本归档目标不是普通文件。")
            with os.fdopen(descriptor, "wb") as output_stream:
                descriptor = -1
                while True:
                    chunk = input_stream.read(65536)
                    if not chunk:
                        break
                    output_stream.write(chunk)
                output_stream.flush()
                os.fsync(output_stream.fileno())
        except Exception:
            if descriptor >= 0:
                os.close(descriptor)
            destination.unlink(missing_ok=True)
            raise


def _replace_with_retry(source: Path, target: Path) -> None:
    """os.replace；Windows 上源/目标被杀软、索引或预览短暂占用时有限重试。"""
    for delay in (*REPLACE_RETRY_DELAYS_SECONDS, None):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if os.name != "nt" or delay is None:
                raise
            time.sleep(delay)


def _replace_with_regular_file(root: Path, source: Path, target: Path) -> None:
    """原子替换目标，且不跟随现存目标或父目录 symlink。"""
    _ensure_safe_directory(root, target.parent)
    if not _is_regular_file(source):
        raise ArchiveError("下载临时对象不是普通文件，已拒绝替换。")
    _remove_target_symlink(target)
    if _path_mode(target) is not None and not _is_regular_file(target):
        raise ArchiveError("目标路径已存在且不是普通文件。")
    _replace_with_retry(source, target)
    if not _is_regular_file(target):
        _remove_target_symlink(target)
        raise ArchiveError("原子替换结果不是普通文件，已安全移除。")


def _safe_error(exc: Exception) -> str:
    text = SPACE_RUN.sub(" ", str(exc)).strip()
    # httpx 错误文本含完整 URL；预签名下载地址的 query 是一次性凭据，不能落库/写日志。
    text = URL_QUERY.sub(r"\1?[已隐藏]", text)
    home = str(Path.home())
    if len(home) > 3:
        # OSError 文本含本机绝对路径（含用户名），写入 download_error/展示前脱敏用户目录。
        flags = re.IGNORECASE if os.name == "nt" else 0
        # str(OSError) 用 repr() 展示文件名，Windows 路径中的反斜杠会被转义成双反斜杠
        # （'C:\\Users\\alice\\...'），必须同时匹配该形式。
        variants = {
            home,
            home.replace("\\", "/"),
            home.replace("/", "\\"),
            home.replace("/", "\\").replace("\\", "\\\\"),
        }
        for variant in sorted(variants, key=len, reverse=True):
            text = re.sub(re.escape(variant), "~", text, flags=flags)
    return text[:1000] or exc.__class__.__name__


def _is_https_url(value: str) -> bool:
    parsed = urlparse(value)
    return (
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
    )


class ArchiveService:
    """将数据库中的 Canvas 文件归档到受约束的本地目录。"""

    def __init__(
        self,
        engine: Engine,
        canvas_client: httpx.Client | None = None,
        *,
        archive_root: Path = DEFAULT_ARCHIVE_ROOT,
        current_term: str | None = None,
        organize_by_category: bool = True,
        active_course_source_ids: Iterable[str] | None = None,
        use_recent_active_courses: bool = False,
        download_client_factory: Callable[[], httpx.Client] | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        ai_client: OpenAIClassificationClient | None = None,
        ai_enabled: bool = False,
        now_provider: Callable[[], datetime] | None = None,
        checkpoint: Callable[[], None] | None = None,
    ) -> None:
        self.engine = engine
        self.canvas_client = canvas_client
        self.archive_root = archive_root.expanduser()
        self.current_term = normalize_term(current_term) if current_term is not None else None
        self.requested_term = current_term is not None
        self.organize_by_category = organize_by_category
        self.active_course_source_ids = (
            {str(value) for value in active_course_source_ids}
            if active_course_source_ids is not None
            else None
        )
        self.use_recent_active_courses = use_recent_active_courses
        self.download_client_factory = download_client_factory or self._default_download_client
        self.sleeper = sleeper
        self.ai_client = ai_client
        self.ai_enabled = ai_enabled
        self.now_provider = now_provider or (lambda: datetime.now(timezone.utc))
        self.checkpoint = checkpoint

    @staticmethod
    def _default_download_client() -> httpx.Client:
        # 此 client 故意不含 Canvas Authorization；重定向由本服务逐跳校验。
        return httpx.Client(
            headers={"User-Agent": "SJTU-Learning-Assistant/Phase-4A"},
            timeout=httpx.Timeout(60.0, connect=20.0),
            follow_redirects=False,
        )

    def archive_current_term(self) -> ArchiveSummary:
        """下载本轮 Canvas active 课程；无显式 active 集合时兼容学期匹配。"""
        self._require_canvas_client()
        if self.active_course_source_ids is not None or self.use_recent_active_courses:
            course_ids = self._active_course_ids()
            if not course_ids:
                return ArchiveSummary(
                    term_name=self.current_term or derive_current_term(),
                    downloaded=0,
                    unchanged=0,
                    failed=0,
                    results=(),
                    skipped=True,
                    message="本轮 Canvas 同步没有 active 课程，已安全跳过文件归档。",
                )
            contexts, ai_summary = self._apply_ai_classification(
                self._load_contexts(course_ids=course_ids)
            )
            # IDs come directly from Canvas fetch_active_courses and deliberately
            # take precedence over localised or imprecise term names.
            results = self._download_contexts(contexts)
            terms = sorted({item.term_name for item in contexts})
            label = terms[0] if len(terms) == 1 else "Canvas active courses"
            return ArchiveSummary(
                term_name=label,
                downloaded=sum(item.status == "downloaded" for item in results),
                unchanged=sum(item.status == "unchanged" for item in results),
                failed=sum(item.status == "failed" for item in results),
                results=tuple(results),
                classified=ai_summary.classified,
                reused=ai_summary.reused,
                fallback=ai_summary.fallback,
            )

        expected_term = self.current_term or derive_current_term()
        matches = self._matching_term_names(expected_term)
        if len(matches) != 1:
            if self.requested_term:
                if not matches:
                    raise ArchiveError("指定学期不存在：%s。未下载任何文件。" % expected_term)
                raise ArchiveError("指定学期无法唯一匹配：%s。未下载任何文件。" % expected_term)
            reason = (
                "未找到推导出的当前学期 %s" % expected_term
                if not matches
                else "推导出的当前学期 %s 匹配到多个名称" % expected_term
            )
            return ArchiveSummary(
                term_name=expected_term,
                downloaded=0,
                unchanged=0,
                failed=0,
                results=(),
                skipped=True,
                message="%s，已安全跳过文件归档。" % reason,
            )
        contexts, ai_summary = self._apply_ai_classification(
            self._load_contexts(term_name=matches[0])
        )
        results = self._download_contexts(contexts)
        return ArchiveSummary(
            term_name=expected_term,
            downloaded=sum(item.status == "downloaded" for item in results),
            unchanged=sum(item.status == "unchanged" for item in results),
            failed=sum(item.status == "failed" for item in results),
            results=tuple(results),
            classified=ai_summary.classified,
            reused=ai_summary.reused,
            fallback=ai_summary.fallback,
        )

    def _active_course_ids(self) -> set[int]:
        with Session(self.engine) as session:
            if self.active_course_source_ids is not None:
                return set(
                    session.scalars(
                        select(Course.id).where(
                            Course.source_id.in_(self.active_course_source_ids)
                        )
                    ).all()
                )
            from sjtu_learning_assistant.course_scope import current_course_ids
            return current_course_ids(session) or set()

    def _matching_term_names(self, expected_term: str) -> list[str]:
        with Session(self.engine) as session:
            names = session.scalars(
                select(Course.term_name)
                .where(Course.term_name.is_not(None))
                .distinct()
                .order_by(Course.term_name)
            ).all()
        matches = list()
        for name in names:
            try:
                if normalize_term(name) == expected_term:
                    matches.append(name)
            except ArchiveError:
                continue
        return matches

    def download_file_by_source_id(self, source_id: str) -> DownloadResult:
        """供未来 UI 调用：显式下载任意学期的一项文件。"""
        self._require_canvas_client()
        clean_source_id = str(source_id).strip()
        if not clean_source_id:
            raise ArchiveError("source_id 不能为空。")
        contexts = self._load_contexts(source_id=clean_source_id)
        if not contexts:
            raise ArchiveError(f"未找到 Canvas 文件 source_id={clean_source_id}。")
        # 对同课程同文件夹的文件整体规划名称，确保单文件下载也稳定处理重名。
        target_context = contexts[0]
        peers, _summary = self._apply_ai_classification(
            self._load_contexts(course_ids={target_context.course_id})
        )
        target_context = next(
            item for item in peers if item.source_id == target_context.source_id
        )
        planned = self._planned_paths(peers)
        return self._download_with_terminal_status(
            target_context, planned[target_context.source_id]
        )

    def download_temporary(self, source_id: str, directory: Path,
                           expected_size: int | None, cancelled=lambda: False) -> tuple[Path, int, str]:
        """独立 MD 队列的临时下载；不更改原件路径、下载状态或 AI 队列。"""
        from .streaming_storage import sync_directory_chain

        _ensure_safe_directory(self.archive_root, directory)
        if expected_size is not None and expected_size > MAX_DOWNLOAD_BYTES:
            raise ArchiveSizeExceeded("文件超过 500 MiB 安全上限。")
        path, size, digest = self._stream_to_temporary(
            self._fetch_download_url(source_id), directory,
            checkpoint=lambda: self._temporary_checkpoint(cancelled))
        if expected_size is not None and size != expected_size:
            path.unlink(missing_ok=True)
            raise ArchiveError("临时下载大小与来源记录不一致，等待下次同步。")
        try:
            receipt = directory / 'download.json'
            with receipt.open('x', encoding='utf-8') as output:
                json.dump(dict(source_id=source_id, size=size, sha256=digest), output)
                output.flush()
                os.fsync(output.fileno())
            target = directory / 'source.bin'
            os.link(path, target)  # 不覆盖任何既有对象；收据先落盘，支持中断恢复。
            path.unlink()
            sync_directory_chain(directory, self.archive_root)
            return target, size, digest
        except BaseException:
            path.unlink(missing_ok=True)
            raise

    @staticmethod
    def _temporary_checkpoint(cancelled):
        if cancelled():
            raise InterruptedError()

    def _load_contexts(
        self,
        *,
        term_name: str | None = None,
        source_id: str | None = None,
        course_name: str | None = None,
        course_ids: set[int] | None = None,
    ) -> list[ArchiveFileContext]:
        with Session(self.engine) as session:
            statement = (
                select(CourseFile, Course)
                .join(Course, Course.id == CourseFile.course_id)
                .where(CourseFile.is_active.is_(True))
                .order_by(Course.id, CourseFile.id)
            )
            if term_name is not None:
                statement = statement.where(Course.term_name == term_name)
            if source_id is not None:
                statement = statement.where(CourseFile.source_id == source_id)
            if course_name is not None:
                statement = statement.where(Course.name == course_name)
            if course_ids is not None:
                if not course_ids:
                    return []
                statement = statement.where(Course.id.in_(course_ids))
            rows = session.execute(statement).all()
            course_ids = {file.course_id for file, _course in rows}
            folders = (
                session.scalars(
                    select(CourseFolder).where(
                        CourseFolder.course_id.in_(course_ids),
                        CourseFolder.is_active.is_(True),
                    )
                ).all()
                if course_ids
                else []
            )
            folder_by_id = {folder.id: folder for folder in folders}
            module_signals = load_module_signals(session, course_ids=course_ids)
            contexts: list[ArchiveFileContext] = []
            for file, course in rows:
                canvas_folder_names = self._folder_chain(file.folder_id, folder_by_id)
                module_names, module_item_names = module_signals.get(file.id, ((), ()))
                rule_category = classify_material(
                    module_names=module_names,
                    module_item_names=module_item_names,
                    folder_names=reversed(canvas_folder_names),
                    filename=file.display_name or file.filename or "unnamed-file",
                )
                manual_override = bool(
                    file.manual_override and is_known_category(file.manual_category)
                )
                manual_folder = folder_by_id.get(file.manual_folder_id)
                manual_folder_names = (
                    self._folder_chain(file.manual_folder_id, folder_by_id)
                    if manual_override
                    and file.manual_folder_id is not None
                    and manual_folder is not None
                    and manual_folder.course_id == file.course_id
                    else ()
                )
                automatic_category = (
                    normalize_category(file.ai_category)
                    if self.organize_by_category and is_known_category(file.ai_category)
                    else rule_category
                )
                category = (
                    normalize_category(file.manual_category)
                    if manual_override
                    else automatic_category
                )
                selected_folder_names = (
                    manual_folder_names if manual_override else canvas_folder_names
                )
                contexts.append(
                    ArchiveFileContext(
                        file_id=file.id,
                        course_id=file.course_id,
                        source_id=file.source_id,
                        course_name=course.name,
                        term_name=course.term_name or "Unknown Term",
                        display_name=file.display_name or file.filename or "unnamed-file",
                        expected_size=file.size,
                        source_updated_at=file.source_updated_at,
                        local_path=file.local_path,
                        download_status=file.download_status,
                        download_attempts=file.download_attempts,
                        downloaded_size=file.downloaded_size,
                        downloaded_sha256=file.download_sha256,
                        downloaded_source_updated_at=file.downloaded_source_updated_at,
                        folder_names=archive_folder_names(
                            category, selected_folder_names
                        ),
                        category=category,
                        course_code=course.course_code,
                        module_names=module_names,
                        module_item_names=module_item_names,
                        ai_category=(
                            normalize_category(file.ai_category)
                            if is_known_category(file.ai_category)
                            else file.ai_category
                        ),
                        ai_fingerprint=file.ai_fingerprint,
                        ai_model=file.ai_model,
                        rule_category=rule_category,
                        canvas_folder_names=canvas_folder_names,
                        manual_category=(
                            normalize_category(file.manual_category)
                            if is_known_category(file.manual_category)
                            else file.manual_category
                        ),
                        manual_folder_id=file.manual_folder_id,
                        manual_override=manual_override,
                        course_source_id=course.source_id,
                        cloud_path=file.cloud_path,
                        cloud_size=file.cloud_size,
                        cloud_backed_up_at=file.cloud_backed_up_at,
                    )
                )
            return contexts

    def _apply_ai_classification(
        self, contexts: list[ArchiveFileContext]
    ) -> tuple[list[ArchiveFileContext], ClassificationSummary]:
        if not self.organize_by_category:
            return contexts, ClassificationSummary()
        if not contexts:
            return contexts, ClassificationSummary()
        if self.ai_client is None:
            return contexts, ClassificationSummary(
                fallback=len(contexts) if self.ai_enabled else 0
            )

        prepared: list[tuple[ArchiveFileContext, ClassificationInput, str]] = []
        output: dict[str, ArchiveFileContext] = {}
        pending: list[ClassificationInput] = []
        reused = 0
        for context in contexts:
            if context.manual_override:
                output[context.source_id] = context
                continue
            item = ClassificationInput(
                source_id=context.source_id,
                course_name=context.course_name,
                filename=context.display_name,
                folder_names=context.canvas_folder_names or context.folder_names,
                module_names=context.module_names,
                module_item_names=context.module_item_names,
                source_updated_at=context.source_updated_at,
            )
            fingerprint = classification_fingerprint(item)
            prepared.append((context, item, fingerprint))
            if (
                context.ai_category in CATEGORY_LABELS
                and context.ai_fingerprint == fingerprint
                and context.ai_model == self.ai_client.model
            ):
                output[context.source_id] = replace(
                    context, category=str(context.ai_category)
                )
                reused += 1
            else:
                pending.append(item)

        if not pending:
            return [output[item.source_id] for item in contexts], ClassificationSummary(
                reused=reused
            )
        try:
            from .provider_usage import usage_scope
            with usage_scope("classification"):
                categories = self.ai_client.classify_many(pending)
        except AIClassificationError:
            return [
                output.get(item.source_id, item) for item in contexts
            ], ClassificationSummary(reused=reused, fallback=len(pending))

        classified_at = self.now_provider()
        if classified_at.tzinfo is None:
            classified_at = classified_at.replace(tzinfo=timezone.utc)
        reused_output = dict(output)
        try:
            with Session(self.engine) as session, session.begin():
                for context, item, fingerprint in prepared:
                    if item.source_id not in categories:
                        continue
                    category = categories[item.source_id]
                    # folder_names 由分类派生（只有课程作业保留 Canvas 层级）；必须与
                    # _load_contexts 下一轮按缓存分类重算的结果一致，否则首轮规划路径
                    # 与之后不同，导致文件被重复下载/移动。
                    output[item.source_id] = replace(
                        context,
                        category=category,
                        folder_names=archive_folder_names(
                            category,
                            context.canvas_folder_names or context.folder_names,
                        ),
                    )
                    session.execute(
                        update(CourseFile)
                        .where(CourseFile.id == context.file_id)
                        .values(
                            ai_category=category,
                            ai_fingerprint=fingerprint,
                            ai_model=self.ai_client.model,
                            ai_classified_at=classified_at,
                        )
                    )
        except SQLAlchemyError:
            # AI cache write failures must never break ordinary archive/sync work.
            return [
                reused_output.get(item.source_id, item) for item in contexts
            ], ClassificationSummary(reused=reused, fallback=len(pending))
        return [output.get(item.source_id, item) for item in contexts], ClassificationSummary(
            classified=len(categories), reused=reused
        )

    @staticmethod
    def _folder_chain(
        folder_id: int | None, folder_by_id: dict[int, CourseFolder]
    ) -> tuple[str, ...]:
        return tuple(
            folder.name for folder in safe_folder_chain(folder_id, folder_by_id)
        )

    @staticmethod
    def _find_tree_node(root: dict[str, object], node_id: str) -> dict[str, object] | None:
        if root.get("id") == node_id:
            return root
        children = root.get("children")
        if not isinstance(children, list):
            return None
        for child in children:
            if not isinstance(child, dict):
                continue
            found = ArchiveService._find_tree_node(child, node_id)
            if found is not None:
                return found
        return None

    @staticmethod
    def _validate_source_id(source_id: object) -> str:
        if (
            type(source_id) is not str
            or not source_id.strip()
            or len(source_id) > 255
            or any(ord(character) < 32 or ord(character) == 127 for character in source_id)
        ):
            raise ArchiveError("文件标识不正确。")
        return source_id.strip()

    def _resolve_manual_target(
        self, source_id: str, target_node_id: str
    ) -> tuple[ArchiveFileContext, str, int | None, tuple[str, ...]]:
        source_id = self._validate_source_id(source_id)
        if (
            type(target_node_id) is not str
            or not target_node_id.strip()
            or len(target_node_id) > 512
            or any(ord(character) < 32 or ord(character) == 127 for character in target_node_id)
        ):
            raise ArchiveError("目标目录标识不正确。")
        contexts = self._load_contexts(source_id=source_id)
        if len(contexts) != 1:
            raise ArchiveError("未找到可归档的 Canvas 文件。")
        context = contexts[0]
        target_node_id = target_node_id.strip()
        with Session(self.engine) as session:
            from sjtu_learning_assistant.material_tree import build_material_tree

            target = self._find_tree_node(
                build_material_tree(session)["root"], target_node_id
            )
            if target is None or target.get("kind") not in {"category", "folder"}:
                raise ArchiveError("目标目录无效或已不可用。")
            category = target.get("category")
            if category not in CATEGORY_LABELS:
                raise ArchiveError("目标分类不在允许范围内。")
            if target.get("course_id") != context.course_source_id:
                raise ArchiveError("不能将资料移动到其他课程。")
            folder_id: int | None = None
            folder_names: tuple[str, ...] = ()
            expected_category_id = (
                "category:" + context.course_source_id + ":" + str(category)
            )
            if target.get("kind") == "category":
                if target_node_id != expected_category_id:
                    raise ArchiveError("目标目录标识不正确。")
            else:
                parts = target_node_id.split(":")
                if len(parts) != 4 or parts[0] != "folder":
                    raise ArchiveError("目标目录标识不正确。")
                try:
                    target_course_id = int(parts[1])
                    folder_id = int(parts[3])
                except ValueError as exc:
                    raise ArchiveError("目标目录标识不正确。") from exc
                if (
                    target_course_id != context.course_id
                    or parts[2] != category
                ):
                    raise ArchiveError("不能将资料移动到其他课程。")
                folders = {
                    folder.id: folder
                    for folder in session.scalars(
                        select(CourseFolder).where(
                            CourseFolder.course_id == context.course_id,
                            CourseFolder.is_active.is_(True),
                        )
                    ).all()
                }
                folder = folders.get(folder_id)
                if folder is None:
                    raise ArchiveError("目标 Canvas 文件夹不存在或不属于当前课程。")
                chain = safe_folder_chain(folder_id, folders)
                if not chain or chain[-1].id != folder_id:
                    raise ArchiveError("目标 Canvas 文件夹层级无效。")
                folder_names = tuple(item.name for item in chain)
        return context, str(category), folder_id, folder_names

    def _set_manual_fields(
        self,
        source_id: str,
        *,
        course_id: int,
        manual_override: bool,
        category: str | None,
        folder_id: int | None,
        local_path: Path | None = None,
        update_local_path: bool = False,
        cloud_path: str | None = None,
    ) -> None:
        if manual_override and category not in CATEGORY_LABELS:
            raise ArchiveError("目标分类不在允许范围内。")
        if not manual_override and (category is not None or folder_id is not None):
            raise ArchiveError("自动分类状态参数无效。")
        with Session(self.engine) as session, session.begin():
            record = session.scalar(
                select(CourseFile)
                .where(CourseFile.source_id == source_id)
                .with_for_update()
            )
            if record is None or record.course_id != course_id or not record.is_active:
                raise ArchiveError("文件元数据已变化，请刷新后重试。")
            if folder_id is not None:
                folder = session.scalar(
                    select(CourseFolder).where(
                        CourseFolder.id == folder_id,
                        CourseFolder.course_id == course_id,
                        CourseFolder.is_active.is_(True),
                    )
                )
                if folder is None:
                    raise ArchiveError("目标 Canvas 文件夹不存在或不属于当前课程。")
            record.manual_override = manual_override
            record.manual_category = category
            record.manual_folder_id = folder_id
            if update_local_path:
                record.local_path = str(local_path) if local_path is not None else None
            if cloud_path is not None:
                record.cloud_path = cloud_path

    def _persist_organized_path(
        self,
        context: ArchiveFileContext,
        target: Path,
        manual_state: tuple[bool, str | None, int | None] | None,
        cloud_path: str | None = None,
    ) -> None:
        if manual_state is None:
            self._update_local_path(context.source_id, target)
            return
        override, category, folder_id = manual_state
        self._set_manual_fields(
            context.source_id,
            course_id=context.course_id,
            manual_override=override,
            category=category,
            folder_id=folder_id,
            local_path=target,
            update_local_path=True,
            cloud_path=cloud_path,
        )

    def move_file_by_source_id(
        self,
        source_id: str,
        target_node_id: str,
        *,
        cloud_path: str | None = None,
    ) -> DownloadResult:
        context, category, folder_id, folder_names = self._resolve_manual_target(
            source_id, target_node_id
        )
        contexts, _summary = self._apply_ai_classification(
            self._load_contexts(course_ids={context.course_id})
        )
        current = next(item for item in contexts if item.source_id == context.source_id)
        desired = replace(
            current,
            category=category,
            folder_names=folder_names,
            manual_category=category,
            manual_folder_id=folder_id,
            manual_override=True,
        )
        planned_contexts = [
            desired if item.source_id == desired.source_id else item for item in contexts
        ]
        if current.download_status == "downloaded" and current.local_path:
            target = self._planned_paths(planned_contexts)[current.source_id]
            return self._organize_one(
                desired,
                target,
                manual_state=(True, category, folder_id),
                cloud_path=cloud_path,
            )
        self._set_manual_fields(
            current.source_id,
            course_id=current.course_id,
            manual_override=True,
            category=category,
            folder_id=folder_id,
            cloud_path=cloud_path,
        )
        return DownloadResult(
            source_id=current.source_id,
            status="saved",
            local_path=current.local_path,
        )

    def restore_file_auto(self, source_id: str) -> DownloadResult:
        source_id = self._validate_source_id(source_id)
        contexts = self._load_contexts(source_id=source_id)
        if len(contexts) != 1:
            raise ArchiveError("未找到可归档的 Canvas 文件。")
        original = contexts[0]
        if not original.manual_override:
            return DownloadResult(
                source_id=original.source_id,
                status="unchanged",
                local_path=original.local_path,
            )
        course_contexts = self._load_contexts(course_ids={original.course_id})
        automatic_category = (
            str(original.ai_category)
            if original.ai_category in CATEGORY_LABELS
            else original.rule_category
        )
        automatic_seed = replace(
            original,
            category=automatic_category,
            folder_names=archive_folder_names(
                automatic_category, original.canvas_folder_names
            ),
            manual_category=None,
            manual_folder_id=None,
            manual_override=False,
        )
        seeded = [
            automatic_seed if item.source_id == original.source_id else item
            for item in course_contexts
        ]
        effective, _summary = self._apply_ai_classification(seeded)
        automatic = next(
            item for item in effective if item.source_id == original.source_id
        )
        if original.download_status == "downloaded" and original.local_path:
            target = self._planned_paths(effective)[original.source_id]
            return self._organize_one(
                automatic,
                target,
                manual_state=(False, None, None),
            )
        self._set_manual_fields(
            original.source_id,
            course_id=original.course_id,
            manual_override=False,
            category=None,
            folder_id=None,
        )
        return DownloadResult(
            source_id=original.source_id,
            status="saved",
            local_path=original.local_path,
        )

    def _planned_paths(
        self, contexts: Iterable[ArchiveFileContext]
    ) -> dict[str, Path]:
        values = list(contexts)
        base_paths: dict[str, Path] = {}
        buckets: dict[tuple[tuple[str, ...], str], list[str]] = {}
        root = self.archive_root.expanduser()
        for context in values:
            if context.source_id in base_paths:
                continue
            # A user-selected category is an explicit physical archive target even
            # when automatic category organization is disabled in settings.
            use_category = self.organize_by_category or context.manual_override
            folders = (
                canonical_folder_chain(
                    archive_folder_names(context.category, context.folder_names),
                    course_name=context.course_name, course_code=context.course_code,
                    category=context.category,
                ) if use_category else tuple(
                    sanitize_component(name, fallback="Unnamed Folder")
                    for name in (context.canvas_folder_names or context.folder_names)
                )
            )
            components = [
                sanitize_component(context.term_name, fallback="Unknown Term"),
                sanitize_component(context.course_name, fallback="Unnamed Course"),
                *([sanitize_component(category_label(context.category), fallback="其他")] if use_category else []),
                *folders,
            ]
            filename = sanitize_component(
                context.display_name,
                fallback=f"file-{context.source_id}",
                max_length=180,
            )
            candidate = root.joinpath(*components, filename)
            candidate = ensure_within_root(root, candidate)
            base_paths[context.source_id] = candidate
            directory_key = tuple(
                normalized_path_key(part) for part in candidate.parent.parts
            )
            filename_key = unicodedata.normalize("NFKC", candidate.name).casefold()
            buckets.setdefault((directory_key, filename_key), []).append(
                context.source_id
            )

        planned = dict(base_paths)
        for source_ids in buckets.values():
            unique_source_ids = tuple(dict.fromkeys(source_ids))
            if len(unique_source_ids) < 2:
                continue
            for source_id in unique_source_ids:
                original = base_paths[source_id]
                planned[source_id] = ensure_within_root(
                    root,
                    original.with_name(add_source_id_suffix(original.name, source_id)),
                )
        return planned

    def organize_current_term(self, *, all_courses: bool = False, only_changed_paths: bool = False,
                              lock_wait_seconds: float = 0) -> OrganizeSummary:
        """将最近 active 课程的已下载文件安全、幂等地整理到当前规划路径。"""
        loaded = self._load_contexts(course_ids=None if all_courses else self._active_course_ids())
        all_contexts, ai_summary = self._apply_ai_classification(loaded)
        contexts = [
            item
            for item in all_contexts
            if item.download_status == "downloaded" and item.local_path
        ]
        from contextlib import nullcontext
        from .knowledge_documents import target_lock
        from .course_path_migration import sync_course_path_changes, record_course_moves
        knowledge_root = self.archive_root.expanduser().absolute() / "Knowledge Markdown"
        migration = dict(migrated=0, issues=[])
        with target_lock(knowledge_root, wait_timeout=lock_wait_seconds,
                         checkpoint=self.checkpoint) if knowledge_root.is_dir() else nullcontext():
            planned = self._planned_paths(all_contexts)
            results: list[DownloadResult] = []
            source_root = self.archive_root.expanduser().resolve()
            resolved_paths = {
                c.source_id: self._resolve_context_local_path(c) for c in contexts
            }
            pairs = [
                (resolved_paths[c.source_id].expanduser().absolute(), planned[c.source_id])
                for c in contexts
                if resolved_paths[c.source_id] is not None
                and resolved_paths[c.source_id].expanduser().absolute().is_relative_to(source_root)
            ]
            record_course_moves(source_root, pairs)
            for context in contexts:
                try:
                    if self.checkpoint is not None:
                        self.checkpoint()
                    resolved_local = resolved_paths[context.source_id]
                    if (only_changed_paths and resolved_local is not None
                            and resolved_local.expanduser().absolute() == planned[context.source_id]
                            and resolved_local.is_file() and not resolved_local.is_symlink()):
                        # 启动自动迁移仅核对目录；已在 Canvas 目录的原件无需重复读取正文。
                        # 仍交给下方知识稿路径迁移完成可能中断的索引修复。
                        results.append(DownloadResult(context.source_id, "unchanged", str(planned[context.source_id])))
                        continue
                    working = context
                    if not self.organize_by_category and resolved_local is not None:
                        original = resolved_local
                        if original.exists():
                            original = self._safe_source(original)
                            try:
                                self._verified_content(context, original)
                            except ArchiveError as exc:
                                if str(exc) not in {"已下载文件大小与数据库记录不一致。", "已下载文件 SHA-256 与数据库记录不一致。"}:
                                    raise
                                # 整理只移动目录；本地已编辑原件使用当前快照校验，远端下载校验字段不改。
                                size, current_hash = self._file_digest(original)
                                working = replace(context, expected_size=size, downloaded_size=size, downloaded_sha256=current_hash)
                                migration["issues"].append("已原样保留并整理一份本地编辑的原件；远端下载校验记录保持原值。")
                    result = self._organize_one(working, planned[context.source_id])
                    results.append(result)
                    if result.local_path and Path(result.local_path) != planned[context.source_id] and resolved_local is not None and resolved_local.expanduser().absolute().is_relative_to(source_root):
                        record_course_moves(source_root, [(resolved_local.expanduser().absolute(), Path(result.local_path))])
                except Exception as exc:
                    results.append(
                        DownloadResult(
                            source_id=context.source_id,
                            status="failed",
                            error=_safe_error(exc),
                        )
                    )
            if any(item.local_path for item in results):
                try:
                    updated = sync_course_path_changes(self.archive_root.expanduser().resolve(),
                        [Path(item.local_path) for item in results if item.local_path], locked=True)
                    migration["migrated"] = updated["migrated"]
                    migration["issues"].extend(updated["issues"])
                except Exception:
                    migration["issues"].append("知识库路径迁移未完成；保留原稿，下一次同步继续核对。")
        return OrganizeSummary(
            knowledge_migrated=migration["migrated"], knowledge_issues=tuple(migration["issues"]),
            moved=sum(item.status == "moved" for item in results),
            unchanged=sum(item.status == "unchanged" for item in results),
            failed=sum(item.status == "failed" for item in results),
            results=tuple(results),
            classified=ai_summary.classified,
            reused=ai_summary.reused,
            fallback=ai_summary.fallback,
        )

    @staticmethod
    def _file_digest(path: Path) -> tuple[int, str]:
        digest = hashlib.sha256()
        size = 0
        with _open_regular_readonly(path) as stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                size += len(chunk)
                digest.update(chunk)
        return size, digest.hexdigest()

    @staticmethod
    def _is_allowed_system_alias(path: Path) -> bool:
        aliases = {
            Path("/var"): Path("/private/var"),
            Path("/tmp"): Path("/private/tmp"),
        }
        return path in aliases and path.resolve() == aliases[path]

    def _safe_source(self, path: Path) -> Path:
        source = path.expanduser().absolute()
        current = Path(source.anchor)
        for index, part in enumerate(source.parts[1:]):
            current /= part
            mode = _path_mode(current)
            if mode is None:
                raise ArchiveError("已下载文件不存在。")
            if stat.S_ISLNK(mode) and not self._is_allowed_system_alias(current):
                raise ArchiveError("已下载文件路径包含 symlink，已拒绝迁移。")
            if index < len(source.parts) - 2 and not (
                stat.S_ISDIR(mode) or self._is_allowed_system_alias(current)
            ):
                raise ArchiveError("已下载文件父路径包含非目录对象。")
        if not _is_regular_file(source):
            raise ArchiveError("已下载对象不是普通文件，已拒绝迁移。")
        return source

    def _resolve_context_local_path(self, context: ArchiveFileContext) -> Path | None:
        if not context.local_path:
            return None
        raw = Path(context.local_path)
        if not raw.is_absolute():
            return ensure_within_root(self.archive_root, self.archive_root / raw)
        if _path_mode(raw.expanduser().absolute()) is not None:
            return raw
        configured = self.archive_root.expanduser().absolute()
        parts = raw.parts
        if "学习助手原件" in parts[:-1]:
            idx = len(parts) - 1 - parts[:-1][::-1].index("学习助手原件")
            candidate = ensure_within_root(self.archive_root, self.archive_root.joinpath(*parts[idx:]))
            if _path_mode(candidate) is not None:
                return candidate
        if configured.name and configured.name in raw.parent.parts:
            parent_parts = raw.parent.parts
            idx = len(parent_parts) - 1 - parent_parts[::-1].index(configured.name)
            candidate = ensure_within_root(self.archive_root, self.archive_root.joinpath(*parts[idx + 1 :]))
            if _path_mode(candidate) is not None:
                return candidate
        term = sanitize_component(context.term_name, fallback="Unknown Term")
        course = sanitize_component(context.course_name, fallback="Unnamed Course")
        parent_parts = raw.parent.parts
        for index in range(len(parent_parts) - 1):
            if parent_parts[index : index + 2] != (term, course):
                continue
            candidate = ensure_within_root(self.archive_root, self.archive_root.joinpath(*parts[index:]))
            if _path_mode(candidate) is not None:
                return candidate
        return raw

    def _source_archive_root(
        self, context: ArchiveFileContext, source: Path
    ) -> Path:
        """Infer the app-created old root from the deterministic stored path."""
        configured_root = self.archive_root.expanduser().absolute()
        try:
            source.relative_to(configured_root)
        except ValueError:
            pass
        else:
            return configured_root

        term = sanitize_component(context.term_name, fallback="Unknown Term")
        course = sanitize_component(context.course_name, fallback="Unnamed Course")
        folders = tuple(
            sanitize_component(name, fallback="Unnamed Folder")
            for name in context.folder_names
        )
        layouts = [(term, course, *folders)]
        layouts.extend(
            (term, course, label, *folders)
            for label in (*CATEGORY_LABELS.values(), *LEGACY_CATEGORY_LABELS)
        )
        parent_parts = source.parent.parts
        for layout in layouts:
            if tuple(parent_parts[-len(layout) :]) != layout:
                continue
            root_parts = parent_parts[: -len(layout)]
            root = Path(*root_parts)
            if root != Path(root.anchor):
                return root
        # Older archive versions retained arbitrary Canvas descendants after the
        # term/course pair. Locate that stable prefix so flattening can also
        # migrate files from a previous configured archive root.
        for index in range(len(parent_parts) - 1):
            if parent_parts[index : index + 2] != (term, course):
                continue
            root = Path(*parent_parts[:index])
            if root != Path(root.anchor):
                return root
        raise ArchiveError("已下载文件不符合归档目录结构，已拒绝迁移。")

    def _verified_content(
        self, context: ArchiveFileContext, path: Path
    ) -> tuple[int, str]:
        size, digest = self._file_digest(path)
        expected_size = (
            context.downloaded_size
            if context.downloaded_size is not None
            else context.expected_size
        )
        if expected_size is not None and size != expected_size:
            raise ArchiveError("已下载文件大小与数据库记录不一致。")
        if context.downloaded_sha256 is not None and digest != context.downloaded_sha256:
            raise ArchiveError("已下载文件 SHA-256 与数据库记录不一致。")
        return size, digest

    def _conflict_target(
        self, target: Path, context: ArchiveFileContext, source: Path | None = None
    ) -> Path:
        safe_id = sanitize_component(context.source_id, fallback="unknown", max_length=48)
        marker = f" [{safe_id}]"
        candidate = (
            target
            if target.stem.endswith(marker)
            else target.with_name(add_source_id_suffix(target.name, context.source_id))
        )
        candidate = ensure_within_root(self.archive_root, candidate)
        if _path_mode(candidate) is None:
            return candidate
        if source is not None:
            # 上一轮已因冲突落在本记录的冲突名上：原地保留，避免每次整理都换名。
            if _same_physical_file(source, candidate):
                return candidate
            if (
                source.name.startswith(f"{candidate.stem} (version ")
                and source.suffix == candidate.suffix
                and _same_physical_file(source.parent, candidate.parent)
            ):
                return ensure_within_root(
                    self.archive_root, candidate.parent / source.name
                )
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        return ensure_within_root(
            self.archive_root,
            candidate.with_name(
                f"{candidate.stem} (version {timestamp}){candidate.suffix}"
            ),
        )

    def _recovery_target(
        self, context: ArchiveFileContext, target: Path
    ) -> tuple[Path, int, str] | None:
        """Recover when a previous move completed before its DB transaction."""
        suffixed = target.with_name(add_source_id_suffix(target.name, context.source_id))
        candidates = [target, suffixed]
        if target.parent.is_dir():
            prefix = f"{suffixed.stem} (version "
            candidates.extend(
                child
                for child in target.parent.iterdir()
                if child.name.startswith(prefix) and child.suffix == suffixed.suffix
            )
        seen: set[Path] = set()
        for candidate in candidates:
            candidate = ensure_within_root(self.archive_root, candidate)
            if candidate in seen or not _is_regular_file(candidate):
                continue
            seen.add(candidate)
            try:
                size, digest = self._verified_content(context, candidate)
            except ArchiveError:
                continue
            return candidate, size, digest
        return None

    def _copy_across_volume(self, source: Path, target: Path) -> None:
        fd, name = tempfile.mkstemp(prefix=".sjtu-move-", dir=target.parent)
        os.close(fd)
        temporary = Path(name)
        temporary.unlink()
        try:
            _copy_regular_file(source, temporary)
            _replace_with_retry(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)

    def _update_local_path(self, source_id: str, target: Path) -> None:
        with Session(self.engine) as session, session.begin():
            record = session.scalar(
                select(CourseFile)
                .where(CourseFile.source_id == source_id)
                .with_for_update()
            )
            if record is None:
                raise ArchiveError("文件元数据已不存在。")
            record.local_path = str(target)

    @staticmethod
    def _cleanup_empty_legacy_dirs(directory: Path, root: Path) -> None:
        root = root.expanduser().absolute()
        try:
            directory.absolute().relative_to(root)
        except ValueError:
            return
        current = directory.absolute()
        while current != root:
            try:
                current.rmdir()
            except OSError:
                break
            current = current.parent

    def _organize_one(
        self,
        context: ArchiveFileContext,
        target: Path,
        *,
        manual_state: tuple[bool, str | None, int | None] | None = None,
        cloud_path: str | None = None,
    ) -> DownloadResult:
        source_path = self._resolve_context_local_path(context) or Path("")
        previous_manual_state = (
            context.manual_override,
            context.manual_category,
            context.manual_folder_id,
        )
        _ensure_safe_directory(self.archive_root, target.parent)
        target = ensure_within_root(self.archive_root, target)

        if _path_mode(source_path.expanduser().absolute()) is None:
            recovered = self._recovery_target(context, target)
            if recovered is None:
                raise ArchiveError("已下载文件不存在，且未找到可恢复的目标文件。")
            recovered_path, size, digest = recovered
            self._persist_organized_path(
                context, recovered_path, manual_state, cloud_path
            )
            return DownloadResult(
                context.source_id, "unchanged", str(recovered_path), size, digest
            )

        source = self._safe_source(source_path)
        source_root = self._source_archive_root(context, source)
        size, digest = self._verified_content(context, source)
        if source == target or _same_physical_file(source, target):
            # 旧版未 casefold 的目录（如 "Week 1"）在 NTFS/APFS 上与新目标
            # "week 1" 是同一文件；绝不能走下方“重复文件”分支删除唯一副本。
            self._persist_organized_path(context, target, manual_state, cloud_path)
            return DownloadResult(
                context.source_id, "unchanged", str(target), size, digest
            )

        final_target = target
        while _path_mode(final_target) is not None:
            if not _is_regular_file(final_target):
                raise ArchiveError("目标路径已存在且不是普通文件。")
            if _same_physical_file(source, final_target):
                self._persist_organized_path(
                    context, final_target, manual_state, cloud_path
                )
                return DownloadResult(
                    context.source_id, "unchanged", str(final_target), size, digest
                )
            target_size, target_digest = self._file_digest(final_target)
            if target_size == size and target_digest == digest:
                self._persist_organized_path(
                    context, final_target, manual_state, cloud_path
                )
                try:
                    source.unlink()
                except OSError:
                    # The DB must not claim the duplicate target while the source
                    # could not be removed. Restore the old path when possible.
                    try:
                        self._persist_organized_path(
                            context,
                            source,
                            previous_manual_state if manual_state is not None else None,
                        )
                    except Exception:
                        pass
                    raise
                self._cleanup_empty_legacy_dirs(source.parent, source_root)
                return DownloadResult(
                    context.source_id, "moved", str(final_target), size, digest
                )
            next_target = self._conflict_target(target, context, source)
            if next_target == final_target:
                raise ArchiveError("无法生成安全的冲突文件名。")
            final_target = next_target
            _ensure_safe_directory(self.archive_root, final_target.parent)

        renamed = False
        database_updated = False
        try:
            try:
                _replace_with_retry(source, final_target)
                renamed = True
            except OSError as exc:
                if exc.errno != errno.EXDEV:
                    raise
                self._copy_across_volume(source, final_target)
            try:
                self._persist_organized_path(
                    context, final_target, manual_state, cloud_path
                )
                database_updated = True
            except Exception:
                if renamed:
                    try:
                        os.replace(final_target, source)
                    except OSError:
                        pass
                raise
            if not renamed:
                try:
                    source.unlink()
                except OSError:
                    restored = False
                    try:
                        self._persist_organized_path(
                            context,
                            source,
                            previous_manual_state if manual_state is not None else None,
                        )
                        restored = True
                    except Exception:
                        pass
                    if restored:
                        final_target.unlink(missing_ok=True)
                    raise
            self._cleanup_empty_legacy_dirs(source.parent, source_root)
            return DownloadResult(
                context.source_id, "moved", str(final_target), size, digest
            )
        except Exception:
            if (
                not renamed
                and not database_updated
                and _is_regular_file(source)
                and _is_regular_file(final_target)
            ):
                try:
                    target_size, target_digest = self._file_digest(final_target)
                    if target_size == size and target_digest == digest:
                        final_target.unlink()
                except Exception:
                    pass
            raise

    def _download_contexts(
        self, contexts: Iterable[ArchiveFileContext]
    ) -> list[DownloadResult]:
        values = list(contexts)
        planned = self._planned_paths(values)
        # 只对已验证、来源版本仍匹配的临时转换成果跳过批量重下载。
        # 用户显式下载仍走 download_file_by_source_id。
        from .current_term_markdown import ready_records
        markdown_only = {item["source_id"] for item in ready_records(self.engine, self.archive_root)}
        results: list[DownloadResult] = []
        for context in values:
            if self.checkpoint is not None:
                self.checkpoint()
            if context.download_status == "cloud_only" or context.source_id in markdown_only:
                # 用户已通过云端归档释放本地副本；批量归档不得悄悄重新下载，
                # 仅显式 download_file_by_source_id 才恢复本地文件。
                results.append(DownloadResult(context.source_id, "unchanged"))
                continue
            results.append(
                self._download_with_terminal_status(
                    context, planned[context.source_id]
                )
            )
        return results

    def _download_with_terminal_status(
        self, context: ArchiveFileContext, target: Path
    ) -> DownloadResult:
        try:
            return self._download_one(context, target)
        except Exception as exc:  # 单文件失败必须与其他文件隔离。
            message = _safe_error(exc)
            try:
                self._write_status(
                    context.source_id,
                    status="failed",
                    error=message,
                )
            except Exception as status_exc:
                message = f"{message}；状态写回失败：{_safe_error(status_exc)}"
            return DownloadResult(
                source_id=context.source_id,
                status="failed",
                error=message,
            )

    def _download_one(
        self, context: ArchiveFileContext, target: Path
    ) -> DownloadResult:
        _ensure_safe_directory(self.archive_root, target.parent)
        if self._is_unchanged(context, target):
            if context.local_path != str(target):
                self._write_status(
                    context.source_id,
                    status="downloaded",
                    local_path=str(target),
                    size=context.downloaded_size,
                    sha256=context.downloaded_sha256,
                    source_updated_at=context.source_updated_at,
                )
            return DownloadResult(
                source_id=context.source_id,
                status="unchanged",
                local_path=str(target),
                size=context.downloaded_size,
            )
        if context.expected_size is not None and context.expected_size > MAX_DOWNLOAD_BYTES:
            raise ArchiveError("文件超过 500 MiB 安全上限。")

        _remove_target_symlink(target)
        if _path_mode(target) is not None and not _is_regular_file(target):
            raise ArchiveError("目标路径已存在且不是普通文件。")
        last_error: Exception | None = None
        downloaded: tuple[Path, int, str] | None = None
        try:
            for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
                temporary_path: Path | None = None
                try:
                    self._record_attempt(context.source_id)
                    download_url = self._fetch_download_url(context.source_id)
                    temporary_path, size, digest = self._stream_to_temporary(
                        download_url, target.parent
                    )
                    if context.expected_size is not None and size != context.expected_size:
                        raise ArchiveError(
                            f"下载大小不一致：期望 {context.expected_size}，实际 {size}。"
                        )
                    downloaded = (temporary_path, size, digest)
                    break
                except Exception as exc:
                    last_error = exc
                    if temporary_path is not None:
                        temporary_path.unlink(missing_ok=True)
                    if attempt < DOWNLOAD_ATTEMPTS:
                        self.sleeper(RETRY_DELAYS_SECONDS[attempt - 1])
            if downloaded is None:
                assert last_error is not None
                raise ArchiveError(
                    f"下载重试 {DOWNLOAD_ATTEMPTS} 次后失败：{_safe_error(last_error)}"
                )

            temporary_path, size, digest = downloaded
            try:
                previous_path = target
                resolved_prev = self._resolve_context_local_path(context)
                if resolved_prev is not None:
                    try:
                        previous_path = ensure_within_root(
                            self.archive_root, resolved_prev
                        )
                    except ArchiveError:
                        # 归档根变化时绝不读取、移动或删除旧 root 之外的路径。
                        previous_path = target
                _remove_target_symlink(target)
                if _path_mode(target) is not None and not _is_regular_file(target):
                    raise ArchiveError("目标路径已存在且不是普通文件。")
                # 大小写/Unicode 不敏感文件系统（APFS/NTFS）上旧版目录（如 "Week 1"）
                # 与新目标（"week 1"）可能是同一文件；不能在替换后把它当旧副本删除。
                distinct_previous = previous_path != target and not _same_physical_file(
                    previous_path, target
                )
                # 旧路径可能已被同批中先处理的另一条记录占用（Canvas 上两文件互换/轮换
                # 名称）；此时它是别人的新文件，既不能作为本记录旧版本保留，更不能删除。
                previous_owned = not distinct_previous or self._holds_recorded_copy(
                    context, previous_path
                )
                if distinct_previous and _path_mode(previous_path) is not None:
                    _ensure_safe_directory(self.archive_root, previous_path.parent)
                if (
                    distinct_previous
                    and _is_regular_file(target)
                    and not self._has_content(target, size, digest)
                ):
                    # 目标处已有另一份文件（停用资料的遗留副本、分类变化后的旧文件或
                    # 用户自己的文件）；os.replace 会静默覆盖它，必须先存入 .versions。
                    self._preserve_old_version(target, context.source_id)
                if _is_regular_file(previous_path):
                    # 内容与新下载完全相同（仅路径变化：课程改名、分类/整理开关变化，或
                    # 上一轮替换后状态写回失败）时不再整份复制进 .versions。
                    if previous_owned and not self._has_content(
                        previous_path, size, digest
                    ):
                        self._preserve_old_version(previous_path, context.source_id)
                elif _path_mode(previous_path) is not None:
                    if previous_path.is_symlink():
                        previous_path.unlink()
                    else:
                        raise ArchiveError("旧归档路径不是普通文件，已拒绝处理。")
                _replace_with_regular_file(self.archive_root, temporary_path, target)
                if (
                    distinct_previous
                    and previous_owned
                    and _is_regular_file(previous_path)
                ):
                    try:
                        previous_path.unlink()
                    except OSError:
                        # 新文件已就位、旧内容已存入 .versions；Windows 上旧文件被占用时
                        # 不能让本次下载判失败（否则每轮重复下载并膨胀 .versions）。
                        pass
            except Exception:
                temporary_path.unlink(missing_ok=True)
                raise
        except Exception as exc:
            # 单文件入口（UI 显式下载）没有批量包装器写终态；否则记录会永远停留在
            # pending，前端刷新后仍显示“等待处理”，无法据此重试。
            try:
                self._write_status(
                    context.source_id,
                    status="failed",
                    error=_safe_error(exc),
                )
            except Exception:
                pass
            raise

        self._write_status(
            context.source_id,
            status="downloaded",
            local_path=str(target),
            size=size,
            sha256=digest,
            source_updated_at=context.source_updated_at,
            error=None,
        )
        return DownloadResult(
            source_id=context.source_id,
            status="downloaded",
            local_path=str(target),
            size=size,
            sha256=digest,
        )

    @staticmethod
    def _is_unchanged(context: ArchiveFileContext, target: Path) -> bool:
        if context.download_status != "downloaded" or not _is_regular_file(target):
            return False
        if context.downloaded_size is None or target.lstat().st_size != context.downloaded_size:
            return False
        if context.downloaded_source_updated_at != context.source_updated_at:
            return False
        if context.downloaded_sha256 is None:
            return False
        digest = hashlib.sha256()
        with _open_regular_readonly(target) as stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest() == context.downloaded_sha256

    def _require_canvas_client(self) -> httpx.Client:
        if self.canvas_client is None:
            raise ArchiveError("下载操作需要 Canvas 客户端。")
        return self.canvas_client

    def _fetch_download_url(self, source_id: str) -> str:
        canvas_client = self._require_canvas_client()
        api_path = f"/api/v1/files/{quote(source_id, safe='')}"
        ensure_same_origin(canvas_client, api_path)
        try:
            response = canvas_client.get(api_path)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ArchiveError(f"无法获取 Canvas 文件下载地址：{exc}") from exc
        if not isinstance(payload, dict):
            raise ArchiveError("Canvas 文件详情返回格式无效。")
        download_url = payload.get("url")
        if not isinstance(download_url, str) or not _is_https_url(download_url):
            raise ArchiveError("Canvas 文件详情未提供有效 HTTPS 下载地址。")
        return download_url

    def _stream_to_temporary(
        self, download_url: str, directory: Path, *, checkpoint=None
    ) -> tuple[Path, int, str]:
        from .streaming_storage import remaining, StoragePaused, _StreamMeter
        meter = _StreamMeter(directory, receipt_bytes=4096)
        # Leave room for the durable receipt in the shared temporary area.
        limit = remaining(MAX_DOWNLOAD_BYTES + 4096) - 4096
        if limit <= 0:
            raise StoragePaused("临时空间不足，等待释放。", file_specific=True)

        def check_size(size):
            if size > MAX_DOWNLOAD_BYTES:
                raise ArchiveSizeExceeded("文件超过 500 MiB 安全上限。")
            if size > limit:
                raise StoragePaused("临时空间不足，等待释放。", file_specific=True)
        fd, temporary_name = tempfile.mkstemp(prefix=".sjtu-download-", dir=directory)
        temporary_path = Path(temporary_name)
        digest = hashlib.sha256()
        size = 0
        try:
            try:
                output = os.fdopen(fd, "wb")
            except BaseException:
                try:
                    os.close(fd)
                except OSError:
                    pass
                raise
            with output, self.download_client_factory() as client:
                # 强制移除凭据；每个重定向目标均在发请求之前重新校验。
                client.headers.pop("Authorization", None)
                current_url = download_url
                for redirect_count in range(MAX_REDIRECTS + 1):
                    if not _is_https_url(current_url):
                        raise ArchiveError("下载或重定向目标不是有效 HTTPS URL。")
                    with client.stream(
                        "GET", current_url, follow_redirects=False
                    ) as response:
                        if response.status_code in REDIRECT_STATUS_CODES:
                            location = response.headers.get("location")
                            if not location:
                                raise ArchiveError("下载重定向缺少 Location。")
                            next_url = urljoin(str(response.request.url), location)
                            if not _is_https_url(next_url):
                                raise ArchiveError("下载重定向目标不是有效 HTTPS URL。")
                            if redirect_count >= MAX_REDIRECTS:
                                raise ArchiveError("下载重定向次数超过安全上限。")
                            current_url = next_url
                            continue

                        response.raise_for_status()
                        content_length = response.headers.get("content-length")
                        if content_length:
                            try:
                                announced_size = int(content_length)
                            except ValueError as exc:
                                raise ArchiveError(
                                    "下载响应 Content-Length 无效。"
                                ) from exc
                            check_size(announced_size)
                        for chunk in response.iter_bytes(chunk_size=65536):
                            if checkpoint is not None:
                                checkpoint()
                            check_size(size + len(chunk))
                            meter.write(output, chunk)
                            size = meter.written
                            digest.update(chunk)
                        break
                meter.finish(output)
                output.flush()
                os.fsync(output.fileno())
            return temporary_path, size, digest.hexdigest()
        except Exception:
            temporary_path.unlink(missing_ok=True)
            raise

    def _preserve_old_version(self, target: Path, source_id: str) -> None:
        if not _is_regular_file(target):
            raise ArchiveError("旧归档对象不是普通文件，已拒绝保留版本。")
        versions_dir = ensure_within_root(self.archive_root, target.parent / ".versions")
        _ensure_safe_directory(self.archive_root, versions_dir)
        if self._has_identical_version(target, versions_dir, source_id):
            # 上一轮已保留同一旧内容（如 Windows 上目标被 Word/Acrobat 占用导致
            # 替换失败、每轮同步重试）；不重复复制，避免 .versions 无限膨胀。
            return
        version_stem = sanitize_component(
            target.stem, fallback="version", max_length=80, max_bytes=100
        )
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        version_name = add_source_id_suffix(
            "%s (version %s)%s" % (version_stem, timestamp, target.suffix), source_id
        )
        version_path = ensure_within_root(
            self.archive_root, versions_dir / version_name
        )
        if _path_mode(version_path) is not None:
            raise ArchiveError("版本归档目标已存在，已拒绝覆盖。")
        _copy_regular_file(target, version_path)

    def _has_content(self, path: Path, size: int, digest: str) -> bool:
        """path 的内容是否与 (size, digest) 完全一致；先比大小，读取失败按“不同”处理。"""
        try:
            if path.lstat().st_size != size:
                return False
            return self._file_digest(path) == (size, digest)
        except (OSError, ArchiveError):
            return False

    def _holds_recorded_copy(self, context: ArchiveFileContext, path: Path) -> bool:
        """旧路径是否仍是本记录上次下载的内容；缺少指纹时不能证明归属。"""
        if context.downloaded_sha256 is None or context.downloaded_size is None:
            return False
        return self._has_content(
            path, context.downloaded_size, context.downloaded_sha256
        )

    def _has_identical_version(
        self, target: Path, versions_dir: Path, source_id: str
    ) -> bool:
        safe_id = sanitize_component(source_id, fallback="unknown", max_length=48)
        version_stem = sanitize_component(
            target.stem, fallback="version", max_length=80, max_bytes=100
        )
        prefix = f"{version_stem} (version "
        marker = f" [{safe_id}]{target.suffix}"
        try:
            candidates = [
                child
                for child in versions_dir.iterdir()
                if child.name.startswith(prefix)
                and child.name.endswith(marker)
                and _is_regular_file(child)
            ]
            if not candidates:
                return False
            candidates.sort(key=lambda child: child.name, reverse=True)
            expected = self._file_digest(target)
            for candidate in itertools.islice(candidates, 5):
                if candidate.lstat().st_size != expected[0]:
                    continue
                if self._file_digest(candidate) == expected:
                    return True
        except (OSError, ArchiveError):
            # 判重失败时按原逻辑复制，宁可多保留一份也不丢旧内容。
            return False
        return False

    def _record_attempt(self, source_id: str) -> None:
        """每次实际下载尝试前累计计数；成功后保留历史累计值。"""
        with Session(self.engine) as session, session.begin():
            record = session.scalar(
                select(CourseFile)
                .where(CourseFile.source_id == source_id)
                .with_for_update()
            )
            if record is None:
                raise ArchiveError("文件元数据已不存在：%s" % source_id)
            record.download_attempts += 1
            if not (record.download_status == "cloud_only" and record.cloud_path):
                # 显式下载 cloud_only 文件期间不改状态：进程中断时若停在 pending，
                # 批量归档的 cloud_only 跳过会失效并悄悄重新下载。
                record.download_status = "pending"
            record.download_error = None

    def _write_status(
        self,
        source_id: str,
        *,
        status: str,
        local_path: str | None = None,
        size: int | None = None,
        sha256: str | None = None,
        source_updated_at: datetime | None = None,
        error: str | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        with Session(self.engine) as session, session.begin():
            record = session.scalar(
                select(CourseFile).where(CourseFile.source_id == source_id).with_for_update()
            )
            if record is None:
                raise ArchiveError(f"文件元数据已不存在：{source_id}")
            if status == "failed" and record.download_status == "cloud_only" and record.cloud_path:
                # 用户已释放本地空间、云端副本仍有效：显式下载失败只记录错误，保持
                # cloud_only，避免批量归档跳过失效、前端以“失败”遮住“仅云端”。
                status = "cloud_only"
            record.download_status = status
            record.download_error = error
            if status == "downloaded":
                record.local_path = local_path
                record.downloaded_size = size
                record.download_sha256 = sha256
                record.downloaded_at = now
                record.downloaded_source_updated_at = source_updated_at
