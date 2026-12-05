"""统一身份内容路由与只读消融对照，不删除旧凭据或覆盖完整邮箱。"""
from __future__ import annotations

from datetime import datetime, timezone
from collections import Counter
import hashlib
import json
import threading

from sqlalchemy import select
from sqlalchemy.orm import Session

from .jaccount import JAccountError
from .jaccount_academics import normalize_examinations, normalize_gpa
from .models import Email, TimetableCourse, TimetableSession
from .timetable import TimetableError, parse_sjtu_lessons, SHANGHAI

LEGACY_CHANNELS = {
    "canvas": "课程、作业与课件继续复用 Canvas 凭据",
    "cloud": "个人云盘继续复用网页登录会话",
    "mail_full": "正文与附件继续复用本机邮箱凭据",
    "model": "模型继续复用学校模型会话",
    "speech": "转写继续复用交大转录会话",
    "calendar": "个人日程继续使用本机日历",
}


def adapt_official_lessons(payload):
    if (not isinstance(payload, dict) or payload.get("errno") != 0
            or not isinstance(payload.get("entities"), list) or payload.get("nextToken")):
        raise TimetableError("官方课表快照不完整，已保留原课表。")
    result = []
    for lesson in payload["entities"]:
        if not isinstance(lesson, dict) or not lesson.get("bsid"):
            raise TimetableError("官方课表缺少教学班标识，已保留原课表。")
        classes = lesson.get("classes")
        if not isinstance(classes, list):
            raise TimetableError("官方课表缺少上课安排，已保留原课表。")
        occurrences = []
        for item in classes:
            if not isinstance(item, dict) or not isinstance(item.get("schedule"), dict):
                raise TimetableError("官方上课安排结构不完整，已保留原课表。")
            schedule = item["schedule"]
            try:
                times = []
                for key in ("start", "finish"):
                    value = schedule.get(key)
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                        raise ValueError()
                    times.append(datetime.fromtimestamp(value, timezone.utc).astimezone(SHANGHAI).isoformat())
                occurrence = {"startAt": times[0], "finishAt": times[1]}
                for name in ("week", "day", "period"):
                    value = schedule.get(name)
                    if value is not None:
                        if isinstance(value, bool) or str(int(value)) != str(value) or int(value) < 0:
                            raise ValueError()
                        occurrence[name] = int(value) + 1
                if "last" in schedule:
                    occurrence["duration"] = schedule["last"]
                classroom = item.get("classroom", {})
                occurrence["classroom"] = classroom.get("name") if isinstance(classroom, dict) else None
                occurrences.append(occurrence)
            except (ValueError, TypeError, OverflowError, OSError):
                raise TimetableError("官方课表缺少完整的具体上课时间，已保留原课表。") from None
        result.append({"id": str(lesson["bsid"]), "course": lesson.get("course"),
                       "term": lesson.get("term"), "schedules": occurrences})
    adapted = {"data": {"lessons": result}}
    parse_sjtu_lessons(adapted)  # 整份快照先验证，再允许提交。
    return adapted


def _fingerprints(values):
    return Counter(hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                   for value in values)


def compare_snapshots(baseline, candidate, *, complete, baseline_available=True):
    left, right = _fingerprints(baseline), _fingerprints(candidate)
    # 空结果或无基线不能成为删除旧授权的证据。
    verified = bool(complete and baseline_available and left and left == right)
    return {"baseline_count": len(baseline), "oauth_count": len(candidate),
            "matched_count": sum((left & right).values()), "missing_count": sum((left - right).values()),
            "extra_count": sum((right - left).values()), "content_complete": complete,
            "baseline_available": baseline_available, "can_merge_manual_authorization": verified,
            "decision": "merge" if verified else "retain"}


class JAccountContent:
    def __init__(self, oauth, timetable, engine):
        self.oauth, self.timetable, self.engine = oauth, timetable, engine
        self._lock = threading.Lock()

    def _fetch(self):
        status = self.oauth.status()
        if not status["authorized"]:
            raise JAccountError("authorization_required", "还未完成首次统一登录。")
        results, payloads = {}, {}
        for capability, scopes in (("profile", {"basic", "essential", "profile", "privacy"}),
                                   ("lessons", {"lessons", "classes"}), ("mail", {"read_mails"}),
                                   ("examinations", {"exams", "scores"}), ("gpa", {"scores"})):
            if not scopes.intersection(status["granted_scopes"]):
                results[capability] = {"state": "scope_missing", "count": 0}
                continue
            try:
                payload = self.oauth.read_all(capability)
                complete = capability != "mail"
                if capability == "lessons":
                    adapt_official_lessons(payload)
                if capability == "examinations":
                    payload = dict(payload, entities=normalize_examinations(payload, status['granted_scopes']))
                if capability == "gpa":
                    payload = dict(payload, entities=normalize_gpa(payload))
                if capability == "profile" and not any(row.get("account") for row in payload["entities"]):
                    raise JAccountError("invalid_response", "身份接口没有返回用户账号。")
                payloads[capability] = payload
                results[capability] = {"state": "verified" if complete else "metadata_only",
                                       "count": len(payload["entities"]), "content_complete": complete}
            except (JAccountError, TimetableError) as exc:
                results[capability] = {"state": "unavailable" if getattr(exc, 'code', '') == 'api_unavailable' else "failed", "count": 0,
                    "code": getattr(exc, "code", "incomplete_content"), "message": str(exc)}
        return results, payloads

    def sync(self):
        if not self._lock.acquire(blocking=False):
            return {"state": "already_running"}
        try:
            capabilities, payloads = self._fetch()
            if "lessons" in payloads:
                capabilities["lessons"]["import"] = self.timetable.sync_official(payloads["lessons"])
            # 用户身份只保存必要字段；官方邮件 ID 与 IMAP UID 不同，不能相互覆盖。
            profile = {}
            if payloads.get("profile"):
                row = payloads["profile"]["entities"][0]
                profile = {k: row[k] for k in ("account", "name", "code", "email") if k in row}
            updates = {"capabilities": capabilities,
                       "last_synced_at": datetime.now(timezone.utc).isoformat()}
            if profile:
                updates["profile"] = profile
            if "mail" in payloads:
                updates["mail_metadata"] = [
                    {k: row[k] for k in ("id", "name", "sender", "from", "status") if k in row}
                    for row in payloads["mail"]["entities"][:100]]
            if 'examinations' in payloads or 'gpa' in payloads:
                academics = dict(self.oauth._read().get('academic_metadata', {}))
                stamp = updates['last_synced_at']
                for key in ('examinations', 'gpa'):
                    if key in payloads:
                        academics[key] = dict(items=payloads[key]['entities'], fetchedAt=stamp)
                updates['academic_metadata'] = academics
            self.oauth.record_result(**updates)
            return {"state": "synced", "capabilities": capabilities,
                    "legacy_channels": LEGACY_CHANNELS, "status": self.oauth.status()}
        finally:
            self._lock.release()

    def mail_metadata(self):
        # 凭据不会通过此接口返回；metadata 缓存也不与完整邮箱混合。
        d = self.oauth._read()
        return {"items": d.get("mail_metadata", []), "has_full_body": False}

    def academic_records(self):
        d = self.oauth._read()
        if not self.oauth.status()['authorized']:
            raise JAccountError('authorization_required', '请先完成交大官方接口授权。')
        scopes = self.oauth.status()['granted_scopes']
        academics = d.get('academic_metadata', {})
        exams = []
        if {'exams', 'scores'}.intersection(scopes):
            for saved in academics.get('examinations', {}).get('items', []):
                row = {k:v for k,v in saved.items() if k in {'name', 'courseCode', 'term'}}
                if 'exams' in scopes:
                    row.update({k:v for k,v in saved.items() if k in {'startAt', 'finishAt', 'classroom', 'timeAvailable'}})
                if 'scores' in scopes:
                    row['score'] = saved.get('score')
                exams.append(row)
        return dict(source='sjtu_official_api', examinations=exams,
                    gpa=academics.get('gpa', {}).get('items', []) if 'scores' in scopes else [],
                    fetchedAt={k:v.get('fetchedAt') for k,v in academics.items()},
                    capabilities=d.get('capabilities', {}))

    def ablation(self):
        """旧本地快照 vs 实时 OAuth；OAuth 组不读取任何旧服务凭据。"""
        if not self._lock.acquire(blocking=False):
            raise JAccountError("busy", "统一同步正在进行，请稍后运行对照。")
        try:
            capabilities, payloads = self._fetch()
            with Session(self.engine) as db:
                courses = db.execute(select(TimetableSession, TimetableCourse).join(TimetableCourse)
                                     .where(TimetableCourse.source == "local")).all()
                baseline_lessons = []
                for occurrence, course in courses:
                    start = occurrence.start_at
                    end = occurrence.finish_at
                    baseline_lessons.append([course.course_code, course.course_name,
                        (start.replace(tzinfo=SHANGHAI) if start.tzinfo is None else start).astimezone(timezone.utc).isoformat(),
                        (end.replace(tzinfo=SHANGHAI) if end.tzinfo is None else end).astimezone(timezone.utc).isoformat(),
                        occurrence.classroom])
                emails = list(db.scalars(select(Email)))
                baseline_mail = [[row.subject, row.sender_address, bool(row.body_text or row.body_html),
                                  len(row.attachments)] for row in emails]
            candidate_lessons = []
            if "lessons" in payloads:
                c, occurrences, _ = parse_sjtu_lessons(adapt_official_lessons(payloads["lessons"]))
                by_id = {row.source_id: row for row in c}
                candidate_lessons = [[by_id[row.course_source_id].code, by_id[row.course_source_id].name,
                    row.start_at.astimezone(timezone.utc).isoformat(), row.finish_at.astimezone(timezone.utc).isoformat(),
                    row.classroom] for row in occurrences]
            candidate_mail = [[row.get("name"), row.get("from"), False, 0]
                              for row in payloads.get("mail", {}).get("entities", [])]
            report = {"mode": "stored_baseline_vs_live_oauth", "legacy_credentials_read_in_oauth_arm": 0,
                      "manual_interactions_during_reads": 0,
                      "limitations": "旧快照与实时接口的时间范围可能不同；无基线、空结果或内容缺失均保留原入口。",
                      "capabilities": capabilities, "comparisons": {
                          "lessons": compare_snapshots(baseline_lessons, candidate_lessons,
                              complete="lessons" in payloads, baseline_available=bool(baseline_lessons)),
                          "mail": compare_snapshots(baseline_mail, candidate_mail, complete=False,
                              baseline_available=bool(baseline_mail)),
                          **{key: {"decision": "retain", "can_merge_manual_authorization": False,
                                    "reason": reason} for key, reason in LEGACY_CHANNELS.items() if key != "mail_full"}},
                      "created_at": datetime.now(timezone.utc).isoformat()}
            # 仅保留统计，不记录邮件正文、文件名、用户账号或令牌。
            self.oauth.record_result(last_ablation=report)
            return report
        finally:
            self._lock.release()


def sync_jaccount_if_connected(engine):
    """周期同步复用用户授权，未连接时直接跳过，绝不触发交互登录。"""
    from .jaccount import JAccountService
    from .timetable import TimetableService
    oauth = JAccountService()
    try:
        if not oauth.status()["authorized"]:
            return {"state": "not_connected"}
        return JAccountContent(oauth, TimetableService(engine, jaccount=oauth), engine).sync()
    finally:
        oauth.client.close()
