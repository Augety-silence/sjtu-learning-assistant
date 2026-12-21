"""从当前用户日程指令恢复固定执行步骤；日历 ID 与成功结论只来自真实工具回读。"""
from __future__ import annotations

from datetime import date, datetime, timedelta
import json
import re
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo


SHANGHAI = ZoneInfo('Asia/Shanghai')
RETRIES = frozenset({'再试试', '再试一下', '再试一次', '重试', '重试一下', '继续',
                    '给你权限了', '权限给你了', '已经给你权限了', '已授权', '授权好了',
                    '允许了', '确认', '确定'})
FIELDS = ('title', 'start_at', 'end_at', 'all_day', 'timezone', 'location', 'notes', 'alarms')


def calendar_write_arguments(name, arguments, scope_id=''):
    """应用生成写请求标识，模型的缺失或非法 UUID 不影响已明确的目标。"""
    if name not in {'native_calendar_save', 'native_calendar_delete'}:
        return arguments
    result = dict(arguments)
    try:
        result['request_id'] = str(UUID(result.get('request_id')))
    except (ValueError, TypeError, AttributeError):
        command = {key: value for key, value in result.items() if key != 'request_id'}
        result['request_id'] = str(uuid5(NAMESPACE_URL, 'sjtu-calendar-write:' + str(scope_id)
            + ':' + name + ':' + json.dumps(command, sort_keys=True, ensure_ascii=False)))
    return result


def _clean(text):
    return text.strip().rstrip('。！!？? ')


def calendar_followup(messages, user_text):
    """只继承最近真实用户日程创建要求；助手的日历 ID、错误或建议不会产生授权。"""
    if not isinstance(user_text, str) or _clean(user_text) not in RETRIES:
        return user_text
    previous = [row['content'] for row in messages if row.get('role') == 'user'
                and isinstance(row.get('content'), str)]
    if previous and previous[-1].strip() == user_text.strip():
        previous.pop()
    for text in reversed(previous[-32:]):
        if _clean(text) in RETRIES:
            continue
        if calendar_create_plan(text, datetime.now(SHANGHAI)) is not None:
            return text + '\n本轮日程接续：' + user_text
        break
    return user_text


def calendar_create_plan(text, local_now):
    """有界明确创建要求才授予写动作；当前年份、时间和标题保持用户原始含义。"""
    if not isinstance(text, str) or len(text) > 4000:
        return None
    original = text.split('\n本轮日程接续：', 1)[0].strip()
    if (not re.search(r'(?:会议|日程|日历|这个会).{0,12}(?:记(?:一下|下|下来|到|进)|添加|创建|加入|记录|存(?:下|到)|加到)'
                      r'|(?:记(?:一下|下|下来|到|进)|添加|创建|加入|记录|存(?:下|到)|加到).{0,12}(?:会议|日程|日历|这个会)', original)
            or re.search(r'不要|不用|别记|不必|无需|暂不|先不|禁止|只(?:查询|查看|解释|说明)|'
                         r'能不能|可不可以|能否|如何|怎么(?:创建|添加|记)', original)):
        return None
    # 固定流程只处理信息完整的一次性无提醒日程；其它明确要求交给完整日历能力，
    # 不能为提速而悄悄丢掉提醒、地点、重复或跨日要求。
    if re.search(r'提醒|闹钟|循环|重复|每(?:天|周|星期|月|年)|全天|地点[：:]|次日|第二天', original):
        return None
    if not isinstance(local_now, datetime):
        return None
    now = local_now.astimezone(SHANGHAI) if local_now.tzinfo else local_now.replace(tzinfo=SHANGHAI)
    dates = list(re.finditer(r'(?<!\d)(?:(\d{4})[-年])?(\d{1,2})(?:月|-)(\d{1,2})(?:日|号)?(?!\d)', original))
    relative = [marker for marker in ('今天', '今日', '明天', '后天') if marker in original]
    if len(dates) != 1 and not (not dates and len(relative) == 1):
        return None
    marker = dates[0] if dates else re.search(relative[0], original)
    try:
        day = (date(int(marker[1] or now.year), int(marker[2]), int(marker[3])) if dates else
               now.date() + timedelta(days={'今天': 0, '今日': 0, '明天': 1, '后天': 2}[relative[0]]))
    except ValueError:
        return dict(error='日程日期无效，本次未创建。')
    ranges = list(re.finditer(r'(?<![\d:：])(\d{1,2})[:：](\d{2})\s*[-–—至到]\s*'
                             r'(\d{1,2})[:：](\d{2})(?!\d)', original))
    if len(ranges) != 1:
        return None
    hours = ranges[0]
    try:
        start = datetime.combine(day, datetime.min.time(), SHANGHAI).replace(hour=int(hours[1]), minute=int(hours[2]))
        end = datetime.combine(day, datetime.min.time(), SHANGHAI).replace(hour=int(hours[3]), minute=int(hours[4]))
    except ValueError:
        return dict(error='日程时刻无效，本次未创建。')
    if end <= start:
        return dict(error='结束时间须晚于开始时间；本次未创建。')
    weekdays = set(re.findall(r'(?:周|星期)([一二三四五六日天])', original))
    if len(weekdays) > 1 or weekdays and '一二三四五六日'[day.weekday()] != next(iter(weekdays)).replace('天', '日'):
        return dict(error='日期与星期不一致，请明确使用哪一个日期；本次未创建。')
    zones = set(re.findall(r'(?:GMT|UTC)\s*([+-]\s*\d{1,2}(?::\d{2})?)', original, re.I))
    if zones and zones != {'+8'} and zones != {'+08'} and zones != {'+08:00'}:
        return dict(error='这条日程的时区需要明确，本次未创建。')
    title = original[:marker.start()].strip(' \n，,。:：')
    title = re.sub(r'^(?:请|帮我|给我)?(?:把|将)?(?:记(?:一下|下|下来)|创建|添加|记录)(?:这个|一个)?(?:会议|日程)?\s*[:：]?\s*', '', title).strip()
    if not title or len(title) > 200:
        return None
    return dict(title=title, start_at=start.isoformat(), end_at=end.isoformat(), all_day=False,
                timezone='Asia/Shanghai', location='', notes='', alarms=[])


def _receipt(row, conversation):
    message = next((item for item in reversed(conversation) if item.get('role') == 'tool'
                    and item.get('tool_call_id') == row.get('call_id')
                    and item.get('name') == row.get('tool_name')), None)
    try:
        value = json.loads(message['content']) if message else None
    except (KeyError, TypeError, ValueError):
        value = None
    return value if isinstance(value, dict) else None


def _stamp(value):
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return stamp.astimezone(SHANGHAI) if stamp.tzinfo else None
    except (ValueError, TypeError, AttributeError):
        return None


def _same(row, plan, calendar_id):
    return (isinstance(row, dict) and row.get('title') == plan['title']
            and row.get('calendar_id') == calendar_id and row.get('all_day') is False
            and all(_stamp(row.get(key)) == _stamp(plan[key]) for key in ('start_at', 'end_at')))


def calendar_workflow_call(text, runs, conversation, local_now, scope_id='', read_start=0):
    """status→真实默认日历→去重查询→单一 UUID 创建→get 回读；未知写不重发。"""
    plan = calendar_create_plan(text, local_now)
    if plan is None:
        return None
    if 'error' in plan:
        return 'calendar_failed', {'content': plan['error']}
    rows = [row for row in runs[read_start:] if isinstance(row, dict)
            and str(row.get('tool_name', '')).startswith('native_calendar_')]
    def latest(name):
        return next((row for row in reversed(rows) if row.get('tool_name') == name), None)
    def result(name):
        row = latest(name)
        return _receipt(row, conversation) if row and row.get('status') == 'ok' else None
    def failure(message):
        return 'calendar_failed', {'content': message}
    status_row = latest('native_calendar_status')
    if status_row is None:
        return 'native_calendar_status', {}
    status = result('native_calendar_status')
    if not status or status.get('supported') is not True:
        return failure('个人日程连接状态未核实，本次未创建。')
    if status.get('enabled') is not True:
        return failure('个人日程尚未启用，请在应用日程页面启用后继续；本次未创建。')
    access_granted = (status['full_access_granted'] is True if 'full_access_granted' in status
                      else status.get('authorization') == 'full_access')
    if not access_granted:
        return failure('个人日程已启用，但尚未获得系统日历完整访问。请在 macOS 系统设置→隐私与安全性→日历中允许本应用完整访问，再继续；本次未创建，也未自动申请权限。'
                       if status.get('platform') == 'darwin' else
                       '个人日程已启用，但读写授权尚未核实；本次未创建，也未自动重新连接或申请权限。')
    calendar_row = latest('native_calendar_calendars')
    if calendar_row is None:
        return 'native_calendar_calendars', {}
    calendars = result('native_calendar_calendars')
    if not calendars or calendars.get('truncated') is True or not isinstance(calendars.get('items'), list):
        return failure('当前可写日历未完整核实，本次未创建。')
    writable = [row for row in calendars['items'] if isinstance(row, dict) and row.get('writable') is True
                and isinstance(row.get('id'), str) and row['id']]
    default_id = status.get('default_calendar_id') or calendars.get('default_calendar_id')
    selected = [row for row in writable if row['id'] == default_id] if default_id else []
    if not selected and len(writable) == 1:
        selected = writable
    if len(selected) != 1:
        return failure('未找到唯一可写的默认日历，请指定要使用的日历；本次未创建。')
    calendar = selected[0]; calendar_id = calendar['id']
    event_row = latest('native_calendar_events')
    if event_row is None:
        return 'native_calendar_events', dict(start_at=plan['start_at'], end_at=plan['end_at'], calendar_ids=[calendar_id])
    events = result('native_calendar_events')
    if not events or events.get('truncated') is True or not isinstance(events.get('items'), list):
        return failure('现有日程尚未完整核实，本次未重复创建。')
    matches = [row for row in events['items'] if _same(row, plan, calendar_id)]
    if len(matches) > 1:
        return failure('当前有多条相同日程，本次未重复创建。')
    saved_row = latest('native_calendar_save')
    recovered = False
    if matches and saved_row is None:
        saved = matches[0]
    elif saved_row is None:
        request = str(uuid5(NAMESPACE_URL, 'sjtu-calendar-create:' + str(scope_id) + ':' +
                           json.dumps(dict(plan, calendar_id=calendar_id), sort_keys=True, ensure_ascii=False)))
        return 'native_calendar_save', dict(plan, calendar_id=calendar_id, request_id=request)
    else:
        saved = result('native_calendar_save')
        if saved is None or not _same(saved, plan, calendar_id):
            # 写请求结果未知时，在同轮只读核对一次原始日历和时段。
            # 初始去重查询发生在写请求前，不能用它断言写请求未生效。
            if rows.index(event_row) < rows.index(saved_row):
                return 'native_calendar_events', dict(start_at=plan['start_at'], end_at=plan['end_at'], calendar_ids=[calendar_id])
            if len(matches) != 1:
                return failure('日程创建结果尚未确认；已回读当前日历，本次未重复提交。')
            saved, recovered = matches[0], True
    if not isinstance(saved.get('id'), str) or not saved['id']:
        return failure('日程标识未核实，本次未重复创建。')
    read = latest('native_calendar_get')
    if read is None or rows.index(read) < rows.index(saved_row or event_row):
        return 'native_calendar_get', dict(id=saved['id'])
    verified = result('native_calendar_get')
    if (verified is None or verified.get('id') != saved['id'] or not _same(verified, plan, calendar_id)
            or not isinstance(verified.get('revision'), str) or not verified['revision']):
        return failure('日程写入后的回读核验未完成，本次不重复提交。')
    start, end = _stamp(plan['start_at']), _stamp(plan['end_at'])
    verb = '已核实日程' if recovered else '已核实已有日程' if saved_row is None else '已创建日程'
    return 'calendar_completed', dict(content=f'{verb}：{plan["title"]}，{start:%Y-%m-%d %H:%M}–{end:%H:%M}（北京时间），日历「{calendar.get("title", "默认日历")}」。',
                                      event_id=verified['id'], verified=True, existing=saved_row is None,
                                      recovered=recovered)
