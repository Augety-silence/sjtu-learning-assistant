"""List, validate and open versioned transcript artifacts."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping


_REVEAL_TIMEOUT_SECONDS = 10
V2_JSON_PREVIEW_LIMIT = 2 * 1024 * 1024
V2_TEXT_PREVIEW_LIMIT = 8 * 1024 * 1024
ARTIFACT_FILES = {
    "raw_vtt": "raw.vtt",
    "cues": "cues.json",
    "cleaned": "cleaned.md",
    "summary_json": "summary.json",
    "summary": "summary.md",
    "lesson": "lesson.md",
    "lesson_summary": "lecture-summary.md",
    "original": "original.md",
}
V2_ARTIFACT_FILES = {
    "semantic_chunks": "semantic_chunks.json",
    "corrected_json": "corrected.json",
    "corrected": "corrected.md",
    "correction_diff": "correction_diff.json",
    "uncertain": "uncertain.json",
    "quality": "quality.json",
    "course_memory_version": "course_memory_version.json",
    "pipeline_events": "pipeline_events.json",
    "training_examples": "training_examples.jsonl",
}
V2_ARTIFACT_LABELS = {
    "semantic_chunks": "语义分块",
    "corrected_json": "纠错数据",
    "corrected": "纠错字幕",
    "correction_diff": "纠错差异",
    "uncertain": "待确认片段",
    "quality": "质量报告",
    "course_memory_version": "课程记忆版本",
    "pipeline_events": "流水线事件",
    "training_examples": "合格训练样本",
}
V2_JSON_KINDS = frozenset(set(V2_ARTIFACT_FILES) - {"corrected", "training_examples"})
_ARTIFACT_ID = re.compile(r"^([0-9a-f]{32}):(raw_vtt|cues|cleaned|summary_json|summary|lesson|lesson_summary|original)$")
_V2_ARTIFACT_ID = re.compile(r"^([0-9a-f]{32}):v2:([0-9a-f]{32})$")


class TranscriptError(RuntimeError):
    pass


class TranscriptArtifactError(TranscriptError):
    category = "local_subtitle_corrupt"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class TranscriptArtifactsMixin:
    def _v2_artifact_items(self, job_id: str, video_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        manifest = self._v2_manifest(video_dir)
        records = manifest.get("artifacts") if type(manifest) is dict else {}
        if type(records) is not dict:
            records = {}
        items: list[dict[str, Any]] = []
        for kind, name in V2_ARTIFACT_FILES.items():
            record = records.get(kind)
            available = bool(
                self._safe_v2_record(record, kind)
                and self._hashed_file_valid(
                    self._v2_dir(video_dir) / name,
                    record.get("sha256"),
                    record.get("size"),
                )
            )
            item: dict[str, Any] = {
                "id": f"{job_id}:v2:{record.get('id')}" if available else None,
                "kind": kind,
                "label": V2_ARTIFACT_LABELS[kind],
                "content_type": (
                    "application/x-ndjson"
                    if kind == "training_examples"
                    else "text/markdown"
                    if kind == "corrected"
                    else "application/json"
                ),
                "available": available,
                "version": "v2",
            }
            if available:
                item["size"] = int(record.get("size"))
                item["sha256"] = str(record.get("sha256"))
            items.append(item)
        return items, manifest

    def list_v2_artifacts(self, job_id: str) -> dict[str, Any]:
        _batch, job = self._find_job(job_id)
        video_dir = self._job_video_dir(job)
        items, manifest = self._v2_artifact_items(job_id, video_dir)
        available = bool(manifest is not None and any(item["available"] for item in items))
        return {
            "available": available,
            "status": manifest.get("status") if manifest is not None else None,
            "pipeline_status": manifest.get("status") if manifest is not None else None,
            "quality": manifest.get("quality") if manifest is not None else None,
            "warnings": list(manifest.get("warnings") or []) if manifest is not None else [],
            "items": items,
        }

    def list_artifacts(self, job_id: str) -> dict[str, Any]:
        _batch, job = self._find_job(job_id)
        video_dir = self._job_video_dir(job)
        manifest = self._read_json(video_dir / "manifest.json")
        items = []
        # Sync-conflict copies / hand edits can leave "artifacts" as a list or
        # string; fail soft like _v2_artifact_items instead of raising a raw
        # AttributeError (HTTP 500) on the artifact-list UI endpoint.
        artifacts = manifest.get("artifacts")
        if type(artifacts) is not dict:
            artifacts = {}
        for kind, record in artifacts.items():
            if kind not in ARTIFACT_FILES or type(record) is not dict:
                continue
            path = video_dir / str(record.get("path"))
            if path.is_file() and not path.is_symlink():
                items.append({"id": f"{job_id}:{kind}", "kind": kind, "label": {"raw_vtt": "原始字幕", "cues": "Cue 数据", "cleaned": "规整字幕", "summary_json": "要点数据", "summary": "本节要点", "lesson": "课堂资料", "lesson_summary": "当堂老师讲了什么", "original": "原始字幕"}[kind], "content_type": "application/json" if kind in {"cues", "summary_json"} else "text/vtt" if kind == "raw_vtt" else "text/markdown", "available": True, "version": "v1"})
        v2_items, v2_manifest = self._v2_artifact_items(job_id, video_dir)
        items.extend(v2_items)
        return {
            "items": items,
            "v2": {
                "available": bool(v2_manifest is not None and any(item["available"] for item in v2_items)),
                "status": v2_manifest.get("status") if v2_manifest is not None else None,
                "pipeline_status": v2_manifest.get("status") if v2_manifest is not None else None,
                "quality": v2_manifest.get("quality") if v2_manifest is not None else None,
                "warnings": list(v2_manifest.get("warnings") or []) if v2_manifest is not None else [],
            },
        }

    def _resolve_v2_artifact(self, artifact_id: str) -> tuple[Path, str, Mapping[str, Any]]:
        match = _V2_ARTIFACT_ID.fullmatch(artifact_id)
        if match is None:
            raise TranscriptError("Phase1 工件标识不正确。")
        job_id, opaque_id = match.groups()
        _batch, job = self._find_job(job_id)
        video_dir = self._job_video_dir(job)
        manifest = self._v2_manifest(video_dir)
        if manifest is None:
            raise TranscriptError("Phase1 工件不存在。")
        records = manifest.get("artifacts")
        if type(records) is not dict:
            raise TranscriptError("Phase1 工件不存在。")
        found = [
            (kind, record)
            for kind, record in records.items()
            if kind in V2_ARTIFACT_FILES
            and type(record) is dict
            and record.get("id") == opaque_id
        ]
        if len(found) != 1:
            raise TranscriptError("Phase1 工件不存在。")
        kind, record = found[0]
        if not self._safe_v2_record(record, kind):
            raise TranscriptError("Phase1 工件记录无效。")
        path = self._v2_dir(video_dir) / V2_ARTIFACT_FILES[kind]
        try:
            root = self._v2_dir(video_dir).resolve(strict=True)
            resolved = path.resolve(strict=True)
            resolved.relative_to(root)
            mode = path.lstat().st_mode
        except (OSError, ValueError):
            raise TranscriptError("Phase1 工件路径不安全。") from None
        if stat.S_ISLNK(mode) or not stat.S_ISREG(mode):
            raise TranscriptError("Phase1 工件路径不安全。")
        if not self._hashed_file_valid(path, record.get("sha256"), record.get("size")):
            raise TranscriptError("Phase1 工件完整性校验失败。")
        return path, kind, record

    def learning_document(self, source_id: str) -> dict[str, Any]:
        """直接复用本录像归档讲义；不生成新内容，也不匹配其他录像。"""
        empty = {"status": "empty", "message": "这节录像尚未生成讲义，可先查看字幕。"}
        directory = self._video_dir(source_id)
        manifest_path = directory / "manifest.json"
        if directory.is_symlink() or not manifest_path.is_file() or manifest_path.is_symlink():
            return empty
        try:
            directory.resolve(strict=True).relative_to(self.root.resolve(strict=True))
            manifest = self._read_json(manifest_path)
            if manifest.get("source", {}).get("source_id") != source_id:
                return {"status": "error", "message": "讲义来源绑定不一致，未读取该文件。"}
            artifacts = manifest.get("artifacts", {})
            for kind in ("lesson_summary", "lesson"):
                record = artifacts.get(kind)
                if type(record) is not dict or record.get("path") != ARTIFACT_FILES[kind]:
                    continue
                path = directory / ARTIFACT_FILES[kind]
                if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
                    return {"status": "error", "message": "讲义文件无法安全预览，请检查本地归档。"}
                with path.open("rb") as stream:
                    data = stream.read(2_000_001)
                if len(data) > 2_000_000:
                    return {"status": "error", "message": "讲义超过预览大小限制。"}
                modified = _sha256(data) != record.get("sha256")
                if modified and manifest.get("lesson_notes", {}).get("status") != "user_modified":
                    return {"status": "error", "message": "讲义完整性校验失败，请检查本地归档。"}
                content = data.decode("utf-8-sig")
                return {"status": "ready", "kind": kind, "content": content,
                        "user_modified": modified, "title": "课堂总结" if kind == "lesson_summary" else "课堂讲义"}
            return empty
        except (OSError, ValueError, TypeError, AttributeError, TranscriptError):
            return {"status": "error", "message": "讲义文件读取失败，请检查本地归档。"}

    def _resolve_artifact(self, artifact_id: str) -> tuple[Path, str]:
        if type(artifact_id) is not str:
            raise TranscriptError("工件标识不正确。")
        match = _ARTIFACT_ID.fullmatch(artifact_id)
        if match is None:
            raise TranscriptError("工件标识不正确。")
        job_id, kind = match.groups()
        _batch, job = self._find_job(job_id)
        video_dir = self._job_video_dir(job)
        manifest = self._read_json(video_dir / "manifest.json")
        artifacts = manifest.get("artifacts")
        if type(artifacts) is not dict:
            raise TranscriptError("字幕工件不存在。")
        record = artifacts.get(kind)
        if type(record) is not dict or record.get("path") != ARTIFACT_FILES[kind]:
            raise TranscriptError("字幕工件不存在。")
        path = video_dir / ARTIFACT_FILES[kind]
        try:
            root = self.root.resolve(strict=True)
            resolved = path.resolve(strict=True)
            resolved.relative_to(root)
            mode = path.lstat().st_mode
        except (OSError, ValueError):
            raise TranscriptError("字幕工件路径不安全。") from None
        if stat.S_ISLNK(mode) or not stat.S_ISREG(mode):
            raise TranscriptError("字幕工件路径不安全。")
        return path, kind

    def read_artifact(self, artifact_id: str) -> dict[str, Any]:
        is_v2 = type(artifact_id) is str and _V2_ARTIFACT_ID.fullmatch(artifact_id) is not None
        if is_v2:
            path, kind, record = self._resolve_v2_artifact(artifact_id)
            limit = V2_JSON_PREVIEW_LIMIT if kind in V2_JSON_KINDS or kind == "training_examples" else V2_TEXT_PREVIEW_LIMIT
        else:
            path, kind = self._resolve_artifact(artifact_id)
            record = None
            limit = V2_TEXT_PREVIEW_LIMIT
        try:
            if path.stat().st_size > limit:
                raise TranscriptError("字幕工件超过预览限制。")
            # utf-8-sig tolerates a leading UTF-8 BOM (sync-drive/Windows
            # editors) and behaves exactly like utf-8 without one.
            content = path.read_text(encoding="utf-8-sig")
        except TranscriptError:
            raise
        except (OSError, UnicodeError) as exc:
            raise TranscriptError("字幕工件无法读取。") from exc
        if len(content.encode("utf-8")) > limit:
            raise TranscriptError("字幕工件超过预览限制。")
        parsed: object | None = None
        if is_v2 and kind in V2_JSON_KINDS:
            try:
                parsed = json.loads(content)
            except (json.JSONDecodeError, TypeError):
                raise TranscriptError("Phase1 JSON 工件格式无效。") from None
            if type(parsed) not in (dict, list):
                raise TranscriptError("Phase1 JSON 工件格式无效。")
        elif is_v2 and kind == "training_examples":
            rows: list[dict[str, Any]] = []
            try:
                for line in content.split("\n"):
                    if not line.strip():
                        continue
                    value = json.loads(line)
                    if type(value) is not dict:
                        raise ValueError
                    rows.append(value)
            except (json.JSONDecodeError, ValueError, TypeError):
                raise TranscriptError("Phase1 JSONL 工件格式无效。") from None
            parsed = rows
        result = {"id": artifact_id, "kind": kind, "content": content}
        if is_v2:
            result.update(
                version="v2",
                content_type=(
                    "application/x-ndjson"
                    if kind == "training_examples"
                    else "text/markdown"
                    if kind == "corrected"
                    else "application/json"
                ),
                size=int(record.get("size")) if record is not None else len(content.encode("utf-8")),
                sha256=str(record.get("sha256")) if record is not None else _sha256(content.encode("utf-8")),
            )
            if parsed is not None:
                result["data"] = parsed
        return result

    def reveal_artifact(self, artifact_id: str) -> dict[str, str]:
        path, _kind = self._resolve_artifact(artifact_id)
        self.revealer(path)
        return {"id": artifact_id, "status": "revealed"}

    @staticmethod
    def _default_reveal(path: Path) -> None:
        target = str(path)
        if sys.platform == "win32":
            # explorer parses "/select," itself, so the object must carry its
            # own quotation marks when the path contains spaces or symbols;
            # a sequence argument would be quoted as one token by Windows
            # command-line rules, which explorer rejects. Windows file names
            # cannot contain literal double quotes.
            command: str | tuple[str, ...] = f'explorer.exe /select,"{target}"'
            # explorer.exe returns exit code 1 even on success; ignore it.
            kwargs: dict[str, Any] = {}
        elif sys.platform == "darwin":
            open_command = shutil.which("open") or "/usr/bin/open"
            command = (open_command, "-R", "--", target)
            kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        else:
            opener = shutil.which("xdg-open")
            if not opener:
                raise TranscriptError("当前系统未安装可用的文件管理器打开工具。")
            command = (opener, str(path.parent))
            kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        try:
            subprocess.run(command, check=False, timeout=_REVEAL_TIMEOUT_SECONDS, **kwargs)
        except subprocess.TimeoutExpired:
            raise TranscriptError("打开文件管理器超时，请手动前往数据目录查看。") from None
        except OSError:
            raise TranscriptError("无法启动文件管理器，请手动前往数据目录查看。") from None
