"""官方 Education 数据的独立适配；不将成绩混入 Canvas 作业成绩。"""
from datetime import datetime, timezone
import math
from .jaccount import JAccountError


def _text(value, limit=512):
    if value is None:
        return None
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise JAccountError('invalid_response', '官方教务数据字段类型不完整。')
    return str(value)[:limit]


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise JAccountError('invalid_response', '官方绩点或学分数据无效。')
    return value


def _timestamp(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise JAccountError('invalid_response', '官方考试时间无效，原数据已保留。')
    try:
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        raise JAccountError('invalid_response', '官方考试时间无效，原数据已保留。') from None


def normalize_examinations(payload, scopes):
    rows = []
    for item in payload['entities']:
        lesson = item.get('lesson') or {}
        if not isinstance(lesson, dict):
            raise JAccountError('invalid_response', '官方考试课程信息无效。')
        course = lesson.get('course') or {}
        if not isinstance(course, dict):
            raise JAccountError('invalid_response', '官方考试课程信息无效。')
        name = _text(item.get('name') or course.get('name') or lesson.get('name'))
        if not name:
            raise JAccountError('invalid_response', '官方考试缺少课程名称，原数据已保留。')
        row = dict(name=name, courseCode=_text(course.get('code')), term=_text(lesson.get('term')))
        if 'scores' in scopes:
            row['score'] = _text(item.get('score'))
        if 'exams' in scopes:
            schedule = item.get('schedule') or {}
            room = item.get('classroom') or {}
            if not isinstance(schedule, dict) or not isinstance(room, dict):
                raise JAccountError('invalid_response', '官方考试安排数据无效。')
            start, finish = _timestamp(schedule.get('start')), _timestamp(schedule.get('finish'))
            if start and finish and finish <= start:
                raise JAccountError('invalid_response', '官方考试结束时间无效。')
            row.update(startAt=start, finishAt=finish, classroom=_text(room.get('name')))
            row['timeAvailable'] = bool(start and finish)
        rows.append(row)
    return rows


def normalize_gpa(payload):
    rows = []
    for item in payload['entities']:
        rows.append(dict(gpa=_number(item.get('gpa')), credits=_number(item.get('credits')),
                         year=_text(item.get('year')), semester=_text(item.get('semester')),
                         timestamp=_timestamp(item.get('timestamp'))))
    return rows


def read_official_api(oauth, capability, *, term=None):
    payload = oauth.read_all(capability, term=term)
    if capability == 'examinations':
        items = normalize_examinations(payload, oauth.status()['granted_scopes'])
    elif capability == 'gpa':
        items = normalize_gpa(payload)
    else:
        items = payload['entities']
    return dict(source='sjtu_official_api', capability=capability, term=term,
                items=items, count=len(items), complete=True)
