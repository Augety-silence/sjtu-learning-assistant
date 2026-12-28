"""Validation of untrusted desktop bridge arguments."""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlparse

from .dashboard_service import DashboardError
from .transcript_service import ARTIFACT_FILES


def _require_payload(payload: object) -> Mapping[str, Any]:
    if payload is None:
        return {}
    if type(payload) is not dict or len(payload) > 20:
        raise DashboardError("请求参数格式不正确。")
    if any(type(key) is not str or len(key) > 80 for key in payload):
        raise DashboardError("请求参数格式不正确。")
    return payload


def _empty_payload(payload: Mapping[str, Any]) -> None:
    if payload:
        raise DashboardError("该操作不接受参数。")


def _only_keys(payload: Mapping[str, Any], allowed: set[str]) -> None:
    if set(payload) - allowed:
        raise DashboardError("请求包含不支持的参数。")


def _bounded_id(value: object, *, limit: int, label: str) -> str:
    if (
        type(value) is not str
        or not value.strip()
        or len(value) > limit
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
    ):
        raise DashboardError(f"{label}不正确。")
    return value.strip()


def _validated_local_attachment_path(value: object) -> str:
    if (
        type(value) is not str
        or not value
        or len(value) > 4096
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
        # Windows treats "/" like "\", so "/\server\share" is UNC and "/\.\pipe" a device.
        # On POSIX, however, a path such as "/\lecture-notes.md" is a valid absolute path.
        or (
            sys.platform == "win32"
            and (
                value.startswith("\\")
                or (len(value) > 1 and value[0] in "\\/" and value[1] in "\\/")
            )
        )
        or not Path(value).is_absolute()
    ):
        raise DashboardError("拖入文件路径无效，请改用回形针按钮选择文件。")
    return value


def _preset_id(value: object) -> str:
    result = _bounded_id(value, limit=32, label="Agent preset")
    if re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", result) is None:
        raise DashboardError("Agent preset 不正确。")
    return result


def _source_id(payload: Mapping[str, Any]) -> str:
    _only_keys(payload, {"source_id"})
    return _bounded_id(payload.get("source_id"), limit=255, label="资源标识")


def _target_node_id(payload: Mapping[str, Any]) -> str:
    value = payload.get("target_node_id")
    if (
        type(value) is not str
        or not value.strip()
        or len(value) > 512
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
    ):
        raise DashboardError("目标目录标识不正确。")
    return value.strip()


def _message_kind(payload: Mapping[str, Any], *, allow_all: bool = True) -> str:
    value = payload.get("kind", "all")
    allowed = {"email", "announcement", "assignment"}
    if allow_all:
        allowed.add("all")
    if type(value) is not str or value not in allowed:
        raise DashboardError("消息筛选条件无效。")
    return value


def _source_ids(value: object) -> list[str]:
    if type(value) is not list or not 1 <= len(value) <= 500:
        raise DashboardError("消息标识列表不正确。")
    result: list[str] = []
    for source_id in value:
        if (
            type(source_id) is not str
            or not source_id.strip()
            or len(source_id) > 255
            or any(ord(character) < 32 or ord(character) == 127 for character in source_id)
        ):
            raise DashboardError("消息标识列表不正确。")
        normalized = source_id.strip()
        if normalized not in result:
            result.append(normalized)
    return result


def _transcript_id(value: object, label: str) -> str:
    result = _bounded_id(value, limit=80, label=label)
    if len(result) != 32 or any(character not in "0123456789abcdef" for character in result):
        raise DashboardError(f"{label}不正确。")
    return result


def _artifact_id(value: object) -> str:
    result = _bounded_id(value, limit=110, label="字幕工件标识")
    if re.fullmatch(r"[0-9a-f]{32}:v2:[0-9a-f]{32}", result) is not None:
        return result
    job_id, separator, kind = result.partition(":")
    if (
        not separator
        or len(job_id) != 32
        or any(character not in "0123456789abcdef" for character in job_id)
        or kind not in ARTIFACT_FILES
    ):
        raise DashboardError("字幕工件标识不正确。")
    return result


def _v2_artifact_id(value: object) -> str:
    result = _artifact_id(value)
    if re.fullmatch(r"[0-9a-f]{32}:v2:[0-9a-f]{32}", result) is None:
        raise DashboardError("Phase1 工件标识不正确。")
    return result


def _positive_id(value: object, label: str) -> int:
    if type(value) is not int or value <= 0 or value > 9_007_199_254_740_991:
        raise DashboardError(f"{label}不正确。")
    return value


def _bounded_text(value: object, *, limit: int, label: str, allow_empty: bool = False) -> str:
    if type(value) is not str or len(value) > limit or "\x00" in value:
        raise DashboardError(f"{label}不正确。")
    clean = value.strip()
    if not allow_empty and not clean:
        raise DashboardError(f"{label}不能为空。")
    return clean


def _safe_http_url(value: object) -> str:
    url = _bounded_text(value, limit=4096, label="链接")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise DashboardError("链接必须是有效的 HTTP 或 HTTPS 地址。")
    return url


def _remote_path(value: object, *, allow_root: bool = True) -> str:
    if type(value) is not list or len(value) > 128:
        raise DashboardError("云盘路径必须是分段数组。")
    if not value and not allow_root:
        raise DashboardError("云盘文件路径不能为空。")
    parts: list[str] = []
    for raw_part in value:
        if type(raw_part) is not str:
            raise DashboardError("云盘路径分段不正确。")
        part = raw_part.strip()
        if (
            not part
            or len(part) > 255
            or part in {".", ".."}
            or "/" in part
            or "\\" in part
            or any(ord(character) < 32 or ord(character) == 127 for character in part)
        ):
            raise DashboardError("云盘路径分段不正确。")
        parts.append(part)
    if len("/".join(parts)) > 2048:
        raise DashboardError("云盘路径过长。")
    return "/".join(parts)


def _remote_segments(value: object, *, allow_root: bool = True) -> tuple[str, ...]:
    joined = _remote_path(value, allow_root=allow_root)
    return tuple(joined.split("/")) if joined else ()


def _drive_entries(value: object) -> list[tuple[tuple[str, ...], bool]]:
    if type(value) is not list or not 1 <= len(value) <= 200:
        raise DashboardError("请选择 1 到 200 个云盘项目。")
    result: list[tuple[tuple[str, ...], bool]] = []
    seen: set[tuple[str, ...]] = set()
    for entry in value:
        if type(entry) is not dict or set(entry) - {"path", "is_directory"}:
            raise DashboardError("云盘项目格式不正确。")
        path = _remote_segments(entry.get("path"), allow_root=False)
        is_directory = entry.get("is_directory", False)
        if type(is_directory) is not bool:
            raise DashboardError("云盘项目类型不正确。")
        if path not in seen:
            seen.add(path)
            result.append((path, is_directory))
    return result


def _transfer_id(value: object) -> str | None:
    if value is None:
        return None
    if type(value) is not str or re.fullmatch(r"[A-Za-z0-9_-]{8,64}", value) is None:
        raise DashboardError("传输任务标识不正确。")
    return value
