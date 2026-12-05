"""Safe timetable providers, parsers, preview tokens and local persistence."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import uuid
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from sjtu_learning_assistant.models import (
    CanonicalCourse,
    TimetableCourse,
    TimetableImportAudit,
    TimetableImportRun,
    TimetableSession,
)

SHANGHAI = ZoneInfo("Asia/Shanghai")
MAX_IMPORT_BYTES = 10 * 1024 * 1024
PREVIEW_TTL_SECONDS = 10 * 60
# Outlook / Windows calendars emit Windows zone IDs as TZID (CLDR windowsZones, territory 001).
WINDOWS_TZID_TO_IANA = {
    "China Standard Time": "Asia/Shanghai",
    "Taipei Standard Time": "Asia/Taipei",
    "Tokyo Standard Time": "Asia/Tokyo",
    "Korea Standard Time": "Asia/Seoul",
    "Singapore Standard Time": "Asia/Singapore",
    "UTC": "Etc/UTC",
    "GMT Standard Time": "Europe/London",
    "W. Europe Standard Time": "Europe/Berlin",
    "Romance Standard Time": "Europe/Paris",
    "Eastern Standard Time": "America/New_York",
    "Pacific Standard Time": "America/Los_Angeles",
    "AUS Eastern Standard Time": "Australia/Sydney",
}


class TimetableError(RuntimeError):
    pass


class TimetableProvider(ABC):
    @abstractmethod
    def status(self) -> dict[str, Any]: ...


class SJTUEducationAPIProvider(TimetableProvider):
    """已配置时使用统一授权；未配置时保持本地导入可用。"""

    provider = "sjtu_education_api"

    def __init__(self, jaccount=None):
        self.jaccount = jaccount

    def status(self) -> dict[str, Any]:
        if self.jaccount is not None:
            state = self.jaccount.status()
            if state["configured"]:
                connected = state["authorized"] and bool({"lessons", "classes"}.intersection(state["granted_scopes"]))
                return {"state": "ready" if connected else "awaiting_configuration",
                        "provider": self.provider, "lastSyncedAt": state["last_synced_at"],
                        "message": "统一登录已连接" if connected else "请在账户与连接中完成统一登录",
                        "supportsOAuth": True, "hasLocalData": False}
        return {
            "state": "awaiting_configuration",
            "provider": self.provider,
            "lastSyncedAt": None,
            "message": "等待开放平台配置",
            "supportsOAuth": False,
            "hasLocalData": False,
        }


@dataclass(frozen=True)
class ParsedCourse:
    source_id: str
    code: str | None
    name: str
    term: str | None
    raw: dict[str, Any]


@dataclass(frozen=True)
class ParsedSession:
    course_source_id: str
    source_id: str
    week: int | None
    day: int | None
    period: int | None
    duration: int | None
    start_at: datetime
    finish_at: datetime
    classroom: str | None
    raw: dict[str, Any]


def _text(value: object, limit: int = 512) -> str | None:
    if value is None or isinstance(value, (dict, list, tuple, bool)):
        return None
    result = str(value).strip()
    return result[:limit] if result else None


def _integer(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        return int(value) if value is not None and str(value).strip() else None
    except (TypeError, ValueError):
        return None


def _datetime(value: object, date: object = None) -> datetime:
    text = _text(value, 64)
    if not text:
        raise TimetableError("课表时间字段缺失。")
    if date and re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", text):
        hour, rest = text.split(":", 1)
        text = f"{date}T{hour.zfill(2)}:{rest}"
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        result = datetime.fromisoformat(text)
    except ValueError as exc:
        raise TimetableError("课表时间格式无效。") from exc
    return (
        result.replace(tzinfo=SHANGHAI)
        if result.tzinfo is None
        else result.astimezone(SHANGHAI)
    )


def _lesson_rows(payload: object) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and "entities" in payload:
        from .jaccount_content import adapt_official_lessons
        payload = adapt_official_lessons(dict(payload))
    value = payload.get("data", payload) if isinstance(payload, Mapping) else payload
    value = (
        value.get("lessons", value.get("items"))
        if isinstance(value, Mapping)
        else value
    )
    if not isinstance(value, list) or not all(
        isinstance(item, Mapping) for item in value
    ):
        raise TimetableError("JSON 不是可识别的 SJTU lessons 官方响应结构。")
    return value


def parse_sjtu_lessons(
    payload: object,
) -> tuple[list[ParsedCourse], list[ParsedSession], list[str]]:
    """Validate a complete snapshot and merge only byte-for-byte-equivalent IDs."""
    courses_by_id: dict[str, ParsedCourse] = {}
    sessions_by_id: dict[tuple[str, str], ParsedSession] = {}
    for course_index, lesson in enumerate(_lesson_rows(payload), start=1):
        course_data = (
            lesson.get("course")
            if isinstance(lesson.get("course"), Mapping)
            else lesson
        )
        source_id = _text(
            lesson.get("id") or lesson.get("lessonId") or course_data.get("id"), 255
        )
        name = _text(course_data.get("name") or lesson.get("courseName"))
        code = _text(course_data.get("code") or lesson.get("courseCode"), 128)
        if not source_id or not name:
            raise TimetableError(
                f"第 {course_index} 门课程缺少标识或名称，快照不完整。"
            )
        course = ParsedCourse(
            source_id,
            code,
            name,
            _text(lesson.get("term"), 128),
            dict(lesson),
        )
        previous_course = courses_by_id.get(source_id)
        if previous_course is not None and previous_course != course:
            raise TimetableError(f"课程 source_id={source_id} 在快照中内容冲突。")
        courses_by_id.setdefault(source_id, course)

        if "schedules" in lesson:
            occurrences = lesson["schedules"]
        elif "sessions" in lesson:
            occurrences = lesson["sessions"]
        else:
            raise TimetableError(f"课程 {name} 缺少上课安排，快照不完整。")
        if not isinstance(occurrences, list):
            raise TimetableError(f"课程 {name} 的上课安排不是列表，快照不完整。")
        for session_index, occurrence in enumerate(occurrences, start=1):
            if not isinstance(occurrence, Mapping):
                raise TimetableError(
                    f"课程 {name} 的第 {session_index} 个上课安排不是对象，"
                    "快照不完整。"
                )
            try:
                start_at = _datetime(
                    occurrence.get("startAt") or occurrence.get("start"),
                    occurrence.get("date"),
                )
                finish_at = _datetime(
                    occurrence.get("finishAt")
                    or occurrence.get("endAt")
                    or occurrence.get("end"),
                    occurrence.get("date"),
                )
            except TimetableError as exc:
                raise TimetableError(
                    f"课程 {name} 的第 {session_index} 个上课安排无效：{exc}"
                ) from exc
            if finish_at <= start_at:
                raise TimetableError(
                    f"课程 {name} 的第 {session_index} 个上课安排结束时间"
                    "必须晚于开始时间。"
                )
            week = _integer(occurrence.get("week"))
            day = _integer(occurrence.get("day") or occurrence.get("weekday"))
            period = _integer(occurrence.get("period"))
            duration = _integer(occurrence.get("duration"))
            for label, value, upper in (
                ("周次", week, 9999),
                ("星期（1=周一，7=周日）", day, 7),
                ("节次", period, 9999),
                ("持续时长", duration, 9999),
            ):
                if value is not None and not 1 <= value <= upper:
                    raise TimetableError(
                        f"课程 {name} 的第 {session_index} 个上课安排{label}"
                        f"超出范围（应为 1-{upper}），请检查导出文件。"
                    )
            stable = _text(occurrence.get("id") or occurrence.get("sourceId"), 512)
            if not stable:
                identity = "|".join(
                    (
                        source_id,
                        start_at.isoformat(),
                        finish_at.isoformat(),
                        _text(occurrence.get("classroom") or occurrence.get("location"))
                        or "",
                    )
                )
                stable = hashlib.sha256(identity.encode()).hexdigest()
            parsed_session = ParsedSession(
                source_id,
                stable,
                week,
                day,
                period,
                duration,
                start_at,
                finish_at,
                _text(occurrence.get("classroom") or occurrence.get("location")),
                dict(occurrence),
            )
            session_key = (source_id, stable)
            previous_session = sessions_by_id.get(session_key)
            if previous_session is not None and previous_session != parsed_session:
                raise TimetableError(
                    f"课程 {name} 的 session source_id={stable} 在快照中内容冲突。"
                )
            sessions_by_id.setdefault(session_key, parsed_session)
    if not courses_by_id:
        raise TimetableError("文件中没有可导入的课程。")
    return list(courses_by_id.values()), list(sessions_by_id.values()), []


def _unfold(text: str) -> list[str]:
    lines: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.startswith((" ", "\t")) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    return lines


def _ics_datetime(value: str, tzid: str | None = None) -> datetime:
    utc = value.endswith("Z")
    if utc and tzid:
        raise TimetableError("ICS UTC 时间不能同时声明 TZID。")
    raw = value[:-1] if utc else value
    if tzid:
        tzid = WINDOWS_TZID_TO_IANA.get(tzid, tzid)
    try:
        source_timezone = timezone.utc if utc else ZoneInfo(tzid) if tzid else SHANGHAI
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise TimetableError(f"ICS 包含未知时区 TZID={tzid}。") from exc
    for fmt in ("%Y%m%dT%H%M%S", "%Y%m%dT%H%M", "%Y%m%d"):
        try:
            return (
                datetime.strptime(raw, fmt)
                .replace(tzinfo=source_timezone)
                .astimezone(SHANGHAI)
            )
        except ValueError:
            pass
    raise TimetableError("ICS 日期时间格式无效。")


def parse_ics(text: str) -> tuple[list[ParsedCourse], list[ParsedSession], list[str]]:
    if "BEGIN:VCALENDAR" not in text:
        raise TimetableError("文件不是有效的 ICS 日历。")
    events: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in _unfold(text):
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT" and current is not None:
            events.append(current)
            current = None
        elif current is not None:
            property_name, separator, value = line.partition(":")
            parts = property_name.split(";")
            key = parts[0].upper()
            if separator and key in {
                "UID", "SUMMARY", "DTSTART", "DTEND", "LOCATION", "RRULE", "RECURRENCE-ID"
            }:
                current[key] = (
                    value.replace("\\N", "\n").replace("\\n", "\n").replace("\\,", ",")
                    .replace("\\;", ";").replace("\\\\", "\\")
                )
                if key in {"DTSTART", "DTEND"}:
                    for parameter in parts[1:]:
                        name, equals, parameter_value = parameter.partition("=")
                        if equals and name.upper() == "TZID":
                            normalized_tzid = parameter_value.strip('"')
                            if not normalized_tzid:
                                raise TimetableError("ICS TZID 不能为空。")
                            current[f"{key}_TZID"] = normalized_tzid
                            break
    courses: dict[str, ParsedCourse] = {}
    sessions: list[ParsedSession] = []
    warnings: list[str] = []
    seen_uids: set[str] = set()
    for index, event in enumerate(events):
        uid, summary = _text(event.get("UID"), 512), _text(event.get("SUMMARY"))
        if not uid or not summary or not event.get("DTSTART") or not event.get("DTEND"):
            warnings.append(f"第 {index + 1} 个 VEVENT 缺少字段，已跳过。")
            continue
        if event.get("RECURRENCE-ID") or uid in seen_uids:
            warnings.append(f"第 {index + 1} 个 VEVENT 是重复 UID 或单次改期实例，已跳过。")
            continue
        seen_uids.add(uid)
        if event.get("RRULE"):
            warnings.append(f"第 {index + 1} 个 VEVENT 含重复规则（RRULE），当前仅导入首次上课。")
        course_id = (
            "ics:" + hashlib.sha256(summary.casefold().encode()).hexdigest()[:24]
        )
        courses.setdefault(
            course_id, ParsedCourse(course_id, None, summary, None, dict(event))
        )
        start, finish = (
            _ics_datetime(event["DTSTART"], event.get("DTSTART_TZID")),
            _ics_datetime(event["DTEND"], event.get("DTEND_TZID")),
        )
        if finish <= start:
            raise TimetableError("ICS 结束时间必须晚于开始时间。")
        sessions.append(
            ParsedSession(
                course_id,
                uid,
                None,
                start.isoweekday(),
                None,
                None,
                start,
                finish,
                _text(event.get("LOCATION")),
                dict(event),
            )
        )
    if not courses:
        raise TimetableError("ICS 中没有可导入的 VEVENT。")
    return list(courses.values()), sessions, warnings


def normalize_course_name(value: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", value.casefold())


class TimetableService:
    def __init__(self, engine: Engine, sample_path: Path | None = None, *, jaccount=None) -> None:
        self.engine = engine
        self.sample_path = sample_path
        self.jaccount = jaccount
        self._previews: dict[str, tuple[Any, ...]] = {}
        self._lock = threading.Lock()

    def status(self) -> dict[str, Any]:
        result = SJTUEducationAPIProvider(self.jaccount).status()
        with Session(self.engine) as session:
            result["hasLocalData"] = bool(
                session.scalar(select(func.count(TimetableSession.id)))
            )
            latest = session.scalar(select(func.max(TimetableImportRun.created_at)))
            if latest is not None and latest.tzinfo is None:
                latest = latest.replace(tzinfo=timezone.utc)
            result["lastSyncedAt"] = latest.isoformat() if latest else None
        return result

    def sync_official(self, payload: object) -> dict[str, Any]:
        from .jaccount_content import adapt_official_lessons
        adapted = adapt_official_lessons(payload)
        courses, sessions, warnings = parse_sjtu_lessons(adapted)
        with self._lock:
            return self._commit_snapshot("jaccount-lessons-json",
                hashlib.sha256(json.dumps(adapted, sort_keys=True).encode()).hexdigest(),
                courses, sessions, warnings, source="jaccount")

    def _preview_bytes(self, data: bytes, suffix: str) -> dict[str, Any]:
        if not data or len(data) > MAX_IMPORT_BYTES:
            raise TimetableError("文件为空或超过 10 MiB 限制。")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise TimetableError("导入文件必须是 UTF-8 文本。") from exc
        if suffix == ".json":
            try:
                payload = json.loads(text)
            except json.JSONDecodeError as exc:
                raise TimetableError("JSON 格式无效。") from exc
            courses, sessions, warnings = parse_sjtu_lessons(payload)
            format_name = "sjtu-lessons-json"
        elif suffix == ".ics":
            courses, sessions, warnings = parse_ics(text)
            format_name = "ics"
        else:
            raise TimetableError("仅支持 .json 和 .ics 文件。")
        preview_id = uuid.uuid4().hex
        with self._lock:
            now = monotonic()
            self._previews = {
                key: value for key, value in self._previews.items() if value[0] > now
            }
            self._previews[preview_id] = (
                now + PREVIEW_TTL_SECONDS,
                format_name,
                hashlib.sha256(data).hexdigest(),
                courses,
                sessions,
                warnings,
            )
        return {
            "previewId": preview_id,
            "format": format_name,
            "courses": len(courses),
            "sessions": len(sessions),
            "warnings": warnings,
        }

    def preview_local_file(self, path: str) -> dict[str, Any]:
        data, suffix = self._read_local_file(path)
        return self._preview_bytes(data, suffix)

    def _read_local_file(
        self, path: str, allowed_suffix: str | None = None
    ) -> tuple[bytes, str]:
        if type(path) is not str or not path or len(path) > 4096 or "\x00" in path:
            raise TimetableError("本地文件路径无效。")
        candidate = Path(path)
        if (
            not candidate.is_absolute()
            or candidate.is_symlink()
            or not candidate.is_file()
        ):
            raise TimetableError("请选择普通本地文件。")
        suffix = candidate.suffix.lower()
        if allowed_suffix is not None and suffix != allowed_suffix:
            raise TimetableError(f"仅支持导入 {allowed_suffix} 日历文件。")
        try:
            size = candidate.stat().st_size
            if size <= 0 or size > MAX_IMPORT_BYTES:
                raise TimetableError("文件为空或超过 10 MiB 限制。")
            data = candidate.read_bytes()
        except OSError as exc:
            raise TimetableError("无法读取所选文件，请确认文件未被其他程序占用。") from exc
        if not data or len(data) > MAX_IMPORT_BYTES:
            raise TimetableError("文件为空或超过 10 MiB 限制。")
        return data, suffix

    def import_ics_local_file(self, path: str) -> dict[str, Any]:
        data, _suffix = self._read_local_file(path, allowed_suffix=".ics")
        preview = self._preview_bytes(data, ".ics")
        result = self.commit_preview(preview["previewId"])
        result["format"] = "ics"
        result["warnings"] = preview["warnings"]
        return result

    def load_bundled_sample(self) -> dict[str, Any]:
        if self.sample_path is None:
            raise TimetableError("未提供内置示例。")
        return self._preview_bytes(self.sample_path.read_bytes(), ".json")

    @staticmethod
    def _canonical(session: Session, code: str | None, name: str) -> CanonicalCourse:
        normalized = normalize_course_name(name)
        exact = (
            session.scalar(
                select(CanonicalCourse).where(
                    CanonicalCourse.course_code == code,
                    CanonicalCourse.normalized_name == normalized,
                )
            )
            if code
            else None
        )
        if exact:
            return exact
        record = CanonicalCourse(
            course_code=code,
            normalized_name=normalized,
            display_name=name,
            mapping_status="mapped" if code else "pending",
        )
        session.add(record)
        session.flush()
        return record

    def commit_preview(self, preview_id: str) -> dict[str, Any]:
        if (
            type(preview_id) is not str
            or re.fullmatch(r"[0-9a-f]{32}", preview_id) is None
        ):
            raise TimetableError("预览标识无效。")
        with self._lock:
            preview = self._previews.get(preview_id)
            if preview is None or preview[0] <= monotonic():
                self._previews.pop(preview_id, None)
                raise TimetableError("预览已过期，请重新选择文件。")
            _, format_name, digest, courses, sessions, warnings = preview
            result = self._commit_snapshot(
                format_name, digest, courses, sessions, warnings
            )
            self._previews.pop(preview_id, None)
            return result

    def _commit_snapshot(
        self,
        format_name: str,
        digest: str,
        courses: list[ParsedCourse],
        sessions: list[ParsedSession],
        warnings: list[str],
        *, source: str = "local",
    ) -> dict[str, Any]:
        imported_courses = imported_sessions = updated_sessions = 0
        deleted_courses = deleted_sessions = 0
        with Session(self.engine) as db, db.begin():
            run = TimetableImportRun(
                provider=source,
                source_format=format_name,
                source_digest=digest,
                status="committed",
                warnings=warnings,
            )
            db.add(run)
            db.flush()
            by_source: dict[str, TimetableCourse] = {}
            existing_courses = {
                item.source_id: item
                for item in db.scalars(
                    select(TimetableCourse).where(TimetableCourse.source == source)
                )
            }
            incoming_sessions: dict[str, set[str]] = {}
            for item in sessions:
                incoming_sessions.setdefault(item.course_source_id, set()).add(
                    item.source_id
                )
            for item in courses:
                record = existing_courses.get(item.source_id)
                action = "updated"
                if record is None:
                    canonical = self._canonical(db, item.code, item.name)
                    record = TimetableCourse(
                        source=source,
                        source_id=item.source_id,
                        canonical_course_id=canonical.id
                        if canonical.mapping_status == "mapped"
                        else None,
                        course_code=item.code,
                        course_name=item.name,
                        term=item.term,
                        mapping_status=canonical.mapping_status,
                        raw_data=item.raw,
                    )
                    db.add(record)
                    db.flush()
                    existing_courses[item.source_id] = record
                    imported_courses += 1
                    action = "inserted"
                else:
                    (
                        record.course_code,
                        record.course_name,
                        record.term,
                        record.raw_data,
                    ) = item.code, item.name, item.term, item.raw
                by_source[item.source_id] = record
                db.add(
                    TimetableImportAudit(
                        import_run_id=run.id,
                        entity_type="course",
                        source_id=item.source_id,
                        action=action,
                        details={},
                    )
                )
            for item in sessions:
                course = by_source[item.course_source_id]
                record = db.scalar(
                    select(TimetableSession).where(
                        TimetableSession.timetable_course_id == course.id,
                        TimetableSession.source_id == item.source_id,
                    )
                )
                values = {
                    "week": item.week,
                    "day": item.day,
                    "period": item.period,
                    "duration": item.duration,
                    "start_at": item.start_at,
                    "finish_at": item.finish_at,
                    "classroom": item.classroom,
                    "raw_data": item.raw,
                }
                if record is None:
                    record = TimetableSession(
                        timetable_course_id=course.id,
                        source_id=item.source_id,
                        **values,
                    )
                    db.add(record)
                    imported_sessions += 1
                    action = "inserted"
                else:

                    def differs(
                        key: str, value: Any, current_record: TimetableSession = record
                    ) -> bool:
                        current = getattr(current_record, key)
                        if isinstance(current, datetime) and isinstance(
                            value, datetime
                        ):
                            if current.tzinfo is None:
                                current = current.replace(tzinfo=SHANGHAI)
                            return current.astimezone(timezone.utc) != value.astimezone(
                                timezone.utc
                            )
                        return current != value

                    changed = any(differs(key, value) for key, value in values.items())
                    for key, value in values.items():
                        setattr(record, key, value)
                    updated_sessions += int(changed)
                    action = "updated" if changed else "unchanged"
                db.add(
                    TimetableImportAudit(
                        import_run_id=run.id,
                        entity_type="session",
                        source_id=item.source_id,
                        action=action,
                        details={},
                    )
                )
            incoming_course_ids = set(by_source)
            for source_id, course in existing_courses.items():
                retained_session_ids = incoming_sessions.get(source_id, set())
                stored_sessions = list(
                    db.scalars(
                        select(TimetableSession).where(
                            TimetableSession.timetable_course_id == course.id
                        )
                    )
                )
                for stored in stored_sessions:
                    if (
                        source_id in incoming_course_ids
                        and stored.source_id in retained_session_ids
                    ):
                        continue
                    db.add(
                        TimetableImportAudit(
                            import_run_id=run.id,
                            entity_type="session",
                            source_id=stored.source_id,
                            action="deleted",
                            details={"courseSourceId": source_id},
                        )
                    )
                    db.delete(stored)
                    deleted_sessions += 1
                if source_id not in incoming_course_ids:
                    db.add(
                        TimetableImportAudit(
                            import_run_id=run.id,
                            entity_type="course",
                            source_id=source_id,
                            action="deleted",
                            details={},
                        )
                    )
                    db.delete(course)
                    deleted_courses += 1
            (
                run.imported_courses,
                run.imported_sessions,
                run.updated_sessions,
                run.deleted_courses,
                run.deleted_sessions,
            ) = (
                imported_courses,
                imported_sessions,
                updated_sessions,
                deleted_courses,
                deleted_sessions,
            )
        return {
            "status": "committed",
            "importedCourses": imported_courses,
            "importedSessions": imported_sessions,
            "updatedSessions": updated_sessions,
            "deletedCourses": deleted_courses,
            "deletedSessions": deleted_sessions,
        }

    def schedule(self, start: datetime, end: datetime) -> dict[str, Any]:
        if start.tzinfo is None or end.tzinfo is None or end <= start:
            raise TimetableError("课表时间范围无效。")
        start = start.astimezone(SHANGHAI)
        end = end.astimezone(SHANGHAI)
        with Session(self.engine) as db:
            rows = db.execute(
                select(TimetableSession, TimetableCourse)
                .join(TimetableCourse)
                .where(
                    TimetableSession.start_at < end, TimetableSession.finish_at > start
                )
                .order_by(TimetableSession.start_at)
            ).all()
            def signature(pair):
                item, course = pair
                def utc(value):
                    return (value.replace(tzinfo=SHANGHAI) if value.tzinfo is None else value).astimezone(timezone.utc)
                return (course.course_code or normalize_course_name(course.course_name),
                        utc(item.start_at), utc(item.finish_at), item.classroom)
            # 同一课堂优先显示官方同步，保留旧导入作为可恢复的本机数据。
            official = {signature(pair) for pair in rows if pair[1].source == "jaccount"}
            rows = [pair for pair in rows if pair[1].source != "local" or signature(pair) not in official]
            events = [
                {
                    "id": f"timetable:{item.id}",
                    "title": course.course_name,
                    "courseName": course.course_name,
                    "startAt": (
                        item.start_at.replace(tzinfo=SHANGHAI)
                        if item.start_at.tzinfo is None
                        else item.start_at.astimezone(SHANGHAI)
                    ).isoformat(),
                    "endAt": (
                        item.finish_at.replace(tzinfo=SHANGHAI)
                        if item.finish_at.tzinfo is None
                        else item.finish_at.astimezone(SHANGHAI)
                    ).isoformat(),
                    "location": item.classroom,
                    "periodLabel": f"第{item.period}节" if item.period else None,
                    "eventType": "course",
                    "source": course.source,
                    "canonicalCourseId": course.canonical_course_id,
                }
                for item, course in rows
            ]
        return {"events": events}
