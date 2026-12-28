"""本机非敏感设置：严格校验并以原子 JSON 持久化。"""

from __future__ import annotations

import json
import os
import stat
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlparse

import httpx

from sjtu_learning_assistant.ai_classifier import (
    ALLOWED_AI_MODELS,
    DEFAULT_AI_BASE_URL,
    DEFAULT_AI_MODEL,
)
from sjtu_learning_assistant.archive_service import DEFAULT_ARCHIVE_ROOT
from sjtu_learning_assistant.database import APP_SUPPORT_DIR
from sjtu_learning_assistant.path_safety import is_macos_system_alias

SETTINGS_PATH = APP_SUPPORT_DIR / "settings.json"
# 内部迁移标记不进入桥接设置；缺失表示沿用了旧版自动 AI 分类偏好。
ARCHIVE_LAYOUT_MARKER = "_archive_layout_version"
ARCHIVE_LAYOUT_VERSION = 1
AI_CHAT_SEND_SHORTCUTS = frozenset({"enter", "cmd_enter"})
AI_REPLY_LANGUAGES = frozenset({"auto", "zh", "en"})
AI_ATTACHMENT_CONTEXT_BUDGETS = frozenset({"economy", "balanced", "deep"})
THEME_MODES = frozenset({"light", "dark", "system"})
PRE_PERSONALIZATION_KEYS = frozenset(
    {
        "archive_root",
        "auto_download_current_term",
        "organize_by_category",
        "mail_account",
        "ai_enabled",
        "ai_base_url",
        "ai_model",
        "ai_key_saved",
    }
)
PERSONALIZATION_KEYS = frozenset(
    {
        "ai_chat_send_shortcut",
        "ai_reply_language",
        "ai_attachment_context_budget",
        "ai_auto_open_activity",
        "ai_code_line_numbers",
        "theme_mode",
    }
)
ALLOWED_KEYS = PRE_PERSONALIZATION_KEYS | PERSONALIZATION_KEYS
PRE_THEME_KEYS = ALLOWED_KEYS - {"theme_mode"}
PRE_AI_KEYS = PRE_PERSONALIZATION_KEYS - {
    "ai_enabled", "ai_base_url", "ai_model", "ai_key_saved"
}
LEGACY_KEYS = PRE_AI_KEYS - {"mail_account"}
PRE_COURSE_SYNC_KEYS = ALLOWED_KEYS
COURSE_SYNC_KEYS = frozenset({"course_markdown_enabled", "course_markdown_daily_calls"})
ALLOWED_KEYS = ALLOWED_KEYS | COURSE_SYNC_KEYS
PRE_ASR_KEYS = ALLOWED_KEYS
ASR_KEYS = frozenset({"asr_endpoint", "asr_model", "asr_key_saved"})
ALLOWED_KEYS = ALLOWED_KEYS | ASR_KEYS
PRE_RECORDING_ASR_KEYS = ALLOWED_KEYS
RECORDING_ASR_KEYS = frozenset(("recording_asr_enabled", "recording_asr_paused", "recording_asr_scope"))
ALLOWED_KEYS = ALLOWED_KEYS | RECORDING_ASR_KEYS
CURRENT_TERM_MD_KEYS = frozenset({"current_term_md_enabled", "material_scope", "original_policy"})
ALLOWED_KEYS = ALLOWED_KEYS | CURRENT_TERM_MD_KEYS
CHAT_DISPLAY_KEYS = frozenset({"ai_chat_font_size"})
MAIL_RESOURCE_KEYS = frozenset({"mail_block_external_resources"})
ALLOWED_KEYS = ALLOWED_KEYS | CHAT_DISPLAY_KEYS | MAIL_RESOURCE_KEYS | {"campus_web_access_mode"}
ALLOWED_KEYS = ALLOWED_KEYS | {"canvas_skipped_course_ids", "asr_provider"}
SENSITIVE_KEY_PARTS = ("token", "password", "secret", "credential", "api_key")
# ERROR_ACCESS_DENIED / SHARING_VIOLATION / LOCK_VIOLATION while a reader or
# scanner holds settings.json open without FILE_SHARE_DELETE.
_WINDOWS_REPLACE_RETRY_ERRORS = frozenset({5, 32, 33})
_WINDOWS_REPLACE_RETRY_DELAYS = (0.05, 0.1, 0.2, 0.4)
_UPDATE_LOCK = threading.RLock()


class SettingsError(ValueError):
    """可安全展示的本机设置错误。"""


@dataclass(frozen=True)
class LocalSettings:
    archive_root: str = str(DEFAULT_ARCHIVE_ROOT)
    auto_download_current_term: bool = True
    organize_by_category: bool = False
    mail_account: str = ""
    ai_enabled: bool = False
    ai_base_url: str = DEFAULT_AI_BASE_URL
    ai_model: str = DEFAULT_AI_MODEL
    ai_key_saved: bool = False
    ai_chat_send_shortcut: str = "enter"
    ai_reply_language: str = "auto"
    ai_attachment_context_budget: str = "balanced"
    ai_auto_open_activity: bool = True
    ai_code_line_numbers: bool = False
    theme_mode: str = "system"
    ai_chat_font_size: str = "standard"
    course_markdown_enabled: bool = False
    course_markdown_daily_calls: int = 0  # 兼容旧设置字段；自动同步不再使用每日额度。
    asr_endpoint: str = "https://api.siliconflow.cn/v1/audio/transcriptions"
    asr_model: str = "XingChenAGI/XingChenASR-V3.2-Ultra"
    asr_key_saved: bool = False
    asr_provider: str = "siliconflow"
    recording_asr_enabled: bool = False
    recording_asr_paused: bool = True
    recording_asr_scope: str = "current_term"
    current_term_md_enabled: bool = False
    material_scope: str = "current_term"
    original_policy: str = "knowledge"
    mail_block_external_resources: bool = True
    campus_web_access_mode: str = "full"
    canvas_skipped_course_ids: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_archive_root(value: object) -> str:
    if not isinstance(value, str):
        raise SettingsError("归档目录必须是字符串。")
    if not value.strip() or any(ord(character) < 32 for character in value):
        raise SettingsError("归档目录不能为空且不能包含控制字符。")
    try:
        path = Path(value.strip()).expanduser()
    except RuntimeError as exc:
        # "~unknownuser/x" (or no resolvable home): must stay a SettingsError so
        # load()'s salvage path and the bridge's safe message both apply.
        raise SettingsError("归档目录无法展开用户主目录。") from exc
    if not path.is_absolute():
        raise SettingsError("归档目录必须是绝对路径。")
    path = Path(os.path.abspath(path))
    if path == Path(path.anchor):
        raise SettingsError("不能将文件系统根目录设为归档目录。")

    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        try:
            mode = current.lstat().st_mode
        except FileNotFoundError:
            break
        except OSError:
            # Unplugged card reader (Windows ERROR_NOT_READY -> EACCES), macOS
            # privacy denial, offline share: like a missing component, keep the
            # user's root instead of crashing every load() at startup.
            break
        if stat.S_ISLNK(mode):
            if is_macos_system_alias(current):
                continue
            raise SettingsError("归档目录不能包含符号链接。")
        if not stat.S_ISDIR(mode):
            raise SettingsError("归档目录路径包含非目录对象。")
    return str(path)


def validate_mail_account(value: object) -> str:
    if not isinstance(value, str):
        raise SettingsError("邮箱账号必须是字符串。")
    account = value.strip()
    if len(account) > 320 or any(ord(character) < 32 for character in account):
        raise SettingsError("邮箱账号不能超过 320 个字符或包含控制字符。")
    return account


def validate_ai_base_url(value: object) -> str:
    if type(value) is not str:
        raise SettingsError("AI Base URL 必须是字符串。")
    normalized = value.strip().rstrip("/")
    if not normalized or len(normalized) > 2048:
        raise SettingsError("AI Base URL 格式不正确。")
    try:
        # urlparse/hostname raise plain ValueError for e.g. "https://[::1".
        parsed = urlparse(normalized)
        # urlparse 不校验端口；读取 .port 才会对 ":abc"/":99999" 抛 ValueError。
        parsed.port
        hostname = parsed.hostname or ""
        if hostname and not any(character.isspace() for character in hostname):
            # 与实际请求相同的 httpx IDNA 规则：零宽/全角字符抛 InvalidURL，
            # 非法 "xn--" 标签抛 IDNAError（ValueError 子类）。否则坏地址会被
            # 持久化，之后每次构造 AI 客户端都抛出未分类异常并中断同步。
            httpx.URL(normalized).host
        invalid = (
            parsed.scheme != "https"
            or not hostname
            or any(character.isspace() for character in hostname)
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or parsed.params
            or any(ord(character) < 32 or ord(character) == 127 for character in normalized)
        )
    except (ValueError, httpx.InvalidURL) as exc:
        raise SettingsError("AI Base URL 格式不正确。") from exc
    if invalid:
        raise SettingsError("AI Base URL 必须是无账号、查询参数和片段的 HTTPS 地址。")
    return normalized


def validate_ai_model(value: object) -> str:
    if type(value) is not str or value.strip() not in ALLOWED_AI_MODELS:
        raise SettingsError("AI 模型不受支持。")
    return value.strip()


def validate_asr_model(value: object) -> str:
    if type(value) is not str or not value.strip() or len(value) > 200:
        raise SettingsError("语音识别模型名称不正确。")
    if any(character.isspace() or ord(character) < 32 or ord(character) == 127 for character in value.strip()):
        raise SettingsError("语音识别模型名称不正确。")
    return value.strip()


def _validate_choice(value: object, allowed: frozenset[str], label: str) -> str:
    if type(value) is not str or value not in allowed:
        raise SettingsError(f"{label}不受支持。")
    return value


def validate_canvas_skipped_courses(value):
    if type(value) not in (list, tuple) or len(value) > 200:
        raise SettingsError("跳过课程必须是最多200项的课程标识列表。")
    normalized = []
    for identity in value:
        if type(identity) not in (str, int) or not str(identity).isascii() or not str(identity).isdigit() or len(str(identity)) > 20 or int(identity) <= 0:
            raise SettingsError("跳过课程包含无效的课程标识。")
        source = str(int(identity))
        if source not in normalized:
            normalized.append(source)
    return tuple(normalized)


def validate_material_scope(value):
    from .course_scope import validate_scope
    if value in ("current_term", "all_unfinished"):
        return value
    if isinstance(value, str) and value.startswith(("term:", "legacy:")):
        try:
            return validate_scope(value)[0]
        except ValueError:
            pass
    raise SettingsError("学期范围不正确。")


def _validate_mapping(payload: object, *, partial: bool) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise SettingsError("设置参数必须是对象。")
    keys = set(payload)
    sensitive = [
        key
        for key in keys
        if isinstance(key, str)
        and any(part in key.casefold() for part in SENSITIVE_KEY_PARTS)
    ]
    if sensitive:
        raise SettingsError("本地设置禁止保存密码、令牌或其他凭据。")
    unknown = keys - ALLOWED_KEYS
    if unknown:
        raise SettingsError("设置包含不支持的字段。")
    if not partial and keys != ALLOWED_KEYS:
        raise SettingsError("本地设置文件字段不完整。")
    if partial and not keys:
        raise SettingsError("没有可更新的设置。")

    result: dict[str, Any] = {}
    if "canvas_skipped_course_ids" in payload:
        result["canvas_skipped_course_ids"] = validate_canvas_skipped_courses(payload["canvas_skipped_course_ids"])
    if "campus_web_access_mode" in payload:
        result["campus_web_access_mode"] = _validate_choice(payload["campus_web_access_mode"], frozenset({"full", "confirm"}), "网页访问权限")
    if "ai_chat_font_size" in payload:
        result["ai_chat_font_size"] = _validate_choice(
            payload["ai_chat_font_size"], frozenset({"small", "standard", "large"}), "对话字号"
        )
    for key in ("recording_asr_scope", "material_scope"):
        if key in payload:
            result[key] = validate_material_scope(payload[key])
    if "original_policy" in payload:
        result["original_policy"] = _validate_choice(payload["original_policy"],
            frozenset(("knowledge", "cloud", "local")), "原件保存方式")
    if "asr_provider" in payload:
        result["asr_provider"] = _validate_choice(payload["asr_provider"], frozenset({"siliconflow", "sjtu"}), "语音输入来源")
    if "asr_endpoint" in payload:
        result["asr_endpoint"] = validate_ai_base_url(payload["asr_endpoint"])
    if "asr_model" in payload:
        result["asr_model"] = validate_asr_model(payload["asr_model"])
    if "course_markdown_daily_calls" in payload:
        value = payload["course_markdown_daily_calls"]
        if type(value) is not int or not 0 <= value <= 1000:
            raise SettingsError("旧每日额度字段必须为 0—1000 的整数；0 表示不限。")
        result["course_markdown_daily_calls"] = value
    if "archive_root" in payload:
        result["archive_root"] = validate_archive_root(payload["archive_root"])
    if "mail_account" in payload:
        result["mail_account"] = validate_mail_account(payload["mail_account"])
    if "ai_base_url" in payload:
        result["ai_base_url"] = validate_ai_base_url(payload["ai_base_url"])
    if "ai_model" in payload:
        result["ai_model"] = validate_ai_model(payload["ai_model"])
    if "theme_mode" in payload:
        result["theme_mode"] = _validate_choice(
            payload["theme_mode"], THEME_MODES, "显示主题"
        )
    if "ai_chat_send_shortcut" in payload:
        result["ai_chat_send_shortcut"] = _validate_choice(
            payload["ai_chat_send_shortcut"], AI_CHAT_SEND_SHORTCUTS, "发送快捷键"
        )
    if "ai_reply_language" in payload:
        result["ai_reply_language"] = _validate_choice(
            payload["ai_reply_language"], AI_REPLY_LANGUAGES, "回复语言"
        )
    if "ai_attachment_context_budget" in payload:
        result["ai_attachment_context_budget"] = _validate_choice(
            payload["ai_attachment_context_budget"],
            AI_ATTACHMENT_CONTEXT_BUDGETS,
            "附件上下文预算",
        )
    for key in (
        "course_markdown_enabled",
        "current_term_md_enabled",
        "recording_asr_enabled",
        "recording_asr_paused",
        "auto_download_current_term",
        "organize_by_category",
        "ai_enabled",
        "ai_key_saved",
        "asr_key_saved",
        "ai_auto_open_activity",
        "ai_code_line_numbers",
        "mail_block_external_resources",
    ):
        if key in payload:
            value = payload[key]
            if type(value) is not bool:
                raise SettingsError(f"{key} 必须是布尔值。")
            result[key] = value
    return result


def _parse_env_bool(name: str, value: str) -> bool:
    normalized = value.strip().casefold()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise SettingsError(f"环境变量 {name} 必须是布尔值。")


def _fsync_parent_directory(path: Path, *, platform: str | None = None) -> None:
    """Persist a directory entry where the operating system supports it."""
    if (platform or os.name) == "nt":
        return
    directory_fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def _replace_with_retry(source: Path, target: Path, *, platform: str | None = None) -> None:
    """os.replace, retrying transient Windows sharing violations."""
    if (platform or os.name) != "nt":
        os.replace(source, target)
        return
    for delay in (*_WINDOWS_REPLACE_RETRY_DELAYS, None):
        try:
            os.replace(source, target)
            return
        except OSError as exc:
            if delay is None or getattr(exc, "winerror", None) not in _WINDOWS_REPLACE_RETRY_ERRORS:
                raise
            time.sleep(delay)


def _salvage_settings(payload: object, mail_account: str) -> dict[str, Any]:
    """Keep each individually valid field instead of bricking startup."""
    values = LocalSettings(mail_account=mail_account).to_dict()
    archive_valid = False
    if isinstance(payload, dict):
        for key in ALLOWED_KEYS & set(payload):
            try:
                values.update(_validate_mapping({key: payload[key]}, partial=True))
            except SettingsError:
                continue
            archive_valid = archive_valid or key == "archive_root"
    # Invalid or incomplete consent never authorizes uploads.
    values.update(recording_asr_enabled=False, recording_asr_paused=True, current_term_md_enabled=False)
    if not archive_valid:
        # Missing or invalid archive_root means the default root was silently
        # substituted: never start bulk downloads into it.
        values["auto_download_current_term"] = False
    return values


def _quarantine_corrupt_settings(path: Path) -> bool:
    """Best-effort: keep an unreadable file for diagnosis, then use defaults."""
    quarantine_path = path.with_name(f"{path.name}.corrupt")
    try:
        _replace_with_retry(path, quarantine_path)
    except OSError:
        return False
    try:
        # os.replace 保留源文件权限：若损坏文件由外部编辑器原子重写产生（umask 022
        # 下为 0644），隔离副本会比 save() 产出的 0600 更宽松。显式收敛到属主可
        # 读写，与正常 settings.json 的机密性姿态保持一致。
        if hasattr(os, "fchmod") and not quarantine_path.is_symlink():
            descriptor = os.open(quarantine_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            try:
                if stat.S_ISREG(os.fstat(descriptor).st_mode):
                    os.fchmod(descriptor, 0o600)
            finally:
                os.close(descriptor)
    except OSError:
        # 已完成隔离，仍需保存禁止自动下载的 fallback；权限动作不能使其被当作新安装。
        pass
    return True


class SettingsStore:
    def __init__(self, path: Path = SETTINGS_PATH) -> None:
        self.path = Path(path).expanduser()

    def load(self, *, environ: Mapping[str, str] | None = None) -> LocalSettings:
        environment = os.environ if environ is None else environ
        initial_mail_account = validate_mail_account(environment.get("SJTU_EMAIL", ""))
        if not self.path.exists():
            # 隔离已成功但 fallback 无法写入时，下次启动仍不能被当作全新安装自动下载。
            quarantined = self.path.with_name(f"{self.path.name}.corrupt")
            return LocalSettings(
                mail_account=initial_mail_account,
                auto_download_current_term=not os.path.lexists(quarantined),
            )
        try:
            with self.path.open("r", encoding="utf-8-sig") as stream:
                payload = json.load(stream)
        except (UnicodeError, ValueError, RecursionError):
            # JSONDecodeError is a ValueError; json also raises bare ValueError
            # (int > sys.get_int_max_str_digits()) and RecursionError (deep
            # nesting). All mean "unreadable file", never a startup crash.
            # The user's archive_root is unknown now; persist a fallback with
            # auto download off so later loads do not see a "fresh install".
            fallback = LocalSettings(
                mail_account=initial_mail_account, auto_download_current_term=False
            )
            with _UPDATE_LOCK:
                if _quarantine_corrupt_settings(self.path):
                    try:
                        self.save(fallback)
                    except (OSError, SettingsError):
                        pass
            return fallback
        except OSError as exc:
            raise SettingsError("本地设置文件无法读取。") from exc
        original_payload = dict(payload) if isinstance(payload, dict) else None
        legacy_archive_layout = False
        if isinstance(payload, dict):
            layout = payload.pop(ARCHIVE_LAYOUT_MARKER, None)
            legacy_archive_layout = type(layout) is not int or layout < ARCHIVE_LAYOUT_VERSION
        if isinstance(payload, dict) and set(payload) == LEGACY_KEYS:
            payload = {**payload, "mail_account": initial_mail_account}
        if isinstance(payload, dict) and set(payload) == PRE_AI_KEYS:
            payload = {
                **payload,
                "ai_enabled": False,
                "ai_base_url": DEFAULT_AI_BASE_URL,
                "ai_model": DEFAULT_AI_MODEL,
                "ai_key_saved": False,
            }
        if isinstance(payload, dict) and set(payload) == PRE_THEME_KEYS:
            payload = {**payload, "theme_mode": LocalSettings().theme_mode}
        if isinstance(payload, dict) and set(payload) == PRE_PERSONALIZATION_KEYS:
            defaults = LocalSettings()
            payload = {
                **payload,
                **{
                    key: getattr(defaults, key)
                    for key in PERSONALIZATION_KEYS
                },
            }
        if isinstance(payload, dict) and set(payload) == PRE_COURSE_SYNC_KEYS:
            defaults = LocalSettings()
            payload = {**payload, **{key: getattr(defaults, key) for key in COURSE_SYNC_KEYS}}
        if isinstance(payload, dict) and set(payload) == PRE_ASR_KEYS:
            defaults = LocalSettings()
            payload = {**payload, **{key: getattr(defaults, key) for key in ASR_KEYS}}
        if isinstance(payload, dict) and not (set(payload) - ALLOWED_KEYS):
            for key in RECORDING_ASR_KEYS | CURRENT_TERM_MD_KEYS | CHAT_DISPLAY_KEYS | MAIL_RESOURCE_KEYS:
                payload.setdefault(key, getattr(LocalSettings(), key))
        try:
            if isinstance(payload, dict):
                if payload.get("theme_mode") == "aime":
                    payload = {**payload, "theme_mode": "light"}
                payload = {"canvas_skipped_course_ids": [], "asr_provider": "siliconflow", **payload}
            values = _validate_mapping(payload, partial=False)
        except SettingsError:
            values = _salvage_settings(payload, initial_mail_account)
            # 损坏或含未知字段的设置仍只做既有安全修复，不覆盖原文件。
            if legacy_archive_layout:
                values["organize_by_category"] = False
            return LocalSettings(**values)
        if legacy_archive_layout:
            values["organize_by_category"] = False
            migrated = LocalSettings(**values)
            with _UPDATE_LOCK:
                try:
                    # 不覆盖加载期间另一个进程刚保存的配置。
                    current = json.loads(self.path.read_text(encoding="utf-8-sig"))
                    if current == original_payload:
                        self.save(migrated)
                except (OSError, ValueError, RecursionError, SettingsError):
                    pass
            return migrated
        return LocalSettings(**values)

    def save(self, settings: LocalSettings) -> LocalSettings:
        values = _validate_mapping(settings.to_dict(), partial=False)
        validated = LocalSettings(**values)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.path.parent, 0o700)
        fd, temporary_name = tempfile.mkstemp(
            prefix=".settings-", suffix=".json", dir=self.path.parent
        )
        temporary_path = Path(temporary_name)
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(fd, 0o600)
            payload = (
                json.dumps({**validated.to_dict(), ARCHIVE_LAYOUT_MARKER: ARCHIVE_LAYOUT_VERSION},
                           ensure_ascii=False, indent=2, sort_keys=True)
                + "\n"
            ).encode("utf-8")
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            _replace_with_retry(temporary_path, self.path)
            # Windows cannot open directories with os.open(); file fsync above
            # is sufficient there, while POSIX also persists the directory entry.
            _fsync_parent_directory(self.path.parent)
        finally:
            temporary_path.unlink(missing_ok=True)
        return validated

    def update(self, payload: object) -> LocalSettings:
        changes = _validate_mapping(payload, partial=True)
        with _UPDATE_LOCK:
            values = self.load().to_dict()
            values.update(changes)
            return self.save(LocalSettings(**values))

    def resolve(
        self,
        *,
        archive_root: Path | str | None = None,
        auto_download_current_term: bool | None = None,
        organize_by_category: bool | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> LocalSettings:
        environment = os.environ if environ is None else environ
        values = self.load(environ=environment).to_dict()
        if "SJTU_ARCHIVE_ROOT" in environment:
            values["archive_root"] = validate_archive_root(environment["SJTU_ARCHIVE_ROOT"])
        if "SJTU_AUTO_DOWNLOAD_CURRENT_TERM" in environment:
            values["auto_download_current_term"] = _parse_env_bool(
                "SJTU_AUTO_DOWNLOAD_CURRENT_TERM",
                environment["SJTU_AUTO_DOWNLOAD_CURRENT_TERM"],
            )
        if "SJTU_ORGANIZE_BY_CATEGORY" in environment:
            values["organize_by_category"] = _parse_env_bool(
                "SJTU_ORGANIZE_BY_CATEGORY",
                environment["SJTU_ORGANIZE_BY_CATEGORY"],
            )
        if archive_root is not None:
            values["archive_root"] = validate_archive_root(str(archive_root))
        if auto_download_current_term is not None:
            if type(auto_download_current_term) is not bool:
                raise SettingsError("auto_download_current_term 必须是布尔值。")
            values["auto_download_current_term"] = auto_download_current_term
        if organize_by_category is not None:
            if type(organize_by_category) is not bool:
                raise SettingsError("organize_by_category 必须是布尔值。")
            values["organize_by_category"] = organize_by_category
        return LocalSettings(**_validate_mapping(values, partial=False))
