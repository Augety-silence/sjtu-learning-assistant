"""图书馆空间只读指令：真实馆舍菜单、唯一馆舍、空间列表依次回读。"""
from __future__ import annotations

from datetime import datetime
import json
import re
from zoneinfo import ZoneInfo

from .facilities_intent import library_booking_date


TOOL = 'campus_facilities_query'
SHANGHAI = ZoneInfo('Asia/Shanghai')
_ALIASES = (
    ('main', r'主馆|主图(?:书馆)?', r'主馆|主图书馆'),
    ('pao', r'包玉刚(?:图书)?馆|包玉刚', r'包玉刚'),
    ('lee', r'李政道(?:图书)?馆|李政道', r'李政道'),
)


def library_space_query_requested(text):
    """仅当前原句的空间读取；不继承历史预约或个人座位偏好。"""
    if not isinstance(text, str) or not text.strip() or len(text) > 2000:
        return False
    if not re.search(r'(?:图书馆|主馆|主图|包玉刚|李政道).{0,20}(?:空间|研讨)|'
                     r'(?:空间|研讨).{0,20}(?:图书馆|主馆|主图|包玉刚|李政道)|'
                     r'libspace\.sjtu|library_space', text, re.I):
        return False
    if re.search(r'课程|课件|讲义|教材|材料|文档|论文|指南|知识点|数据结构|'
                 r'\.(?:md|pptx?|pdf|docx?)\b|这(?:段|句)|例句|示例|代码|'
                 r'什么是|是什么|什么意思|如何|怎么|为什么|'
                 r'馆藏|借阅|借书|还书|续借|书目|会议室|学生中心|'
                 r'座位|B200|LB\d+-|libseat|library_seat|预约号|预约编号|预约记录|'
                 r'\d+楼|[一二三四五六七八九十]+楼|房间号|空间号|'
                 r'(?<!\d)\d{3}(?:室|房间)|(?<!\d)\d{1,2}[:：]\d{2}', text, re.I):
        return False
    # “只查不预约”“别取消”保留读取含义；正向写动作不进入这个只读流程。
    request = re.sub(r'(?:不要|不用|别|不必|无需|禁止|暂不|先不|不需要|不)'
                     r'(?:进行|帮我|给我)?(?:预约|预订|提交|取消|修改|删除|创建|授权|登录|连接|启用|配置|约|订)', '', text)
    if re.search(r'预约|预订|提交|取消|修改|删除|创建|授权|登录|连接|启用|配置|'
                 r'(?:帮我|给我|我要|我想|请).{0,6}(?:约|订)|'
                 r'(?:空间|研讨室).{0,4}(?:约下|约一个|订下)', request):
        return False
    return bool(re.search(r'查|看|空位|空位置|空闲|有木有|有没有|有没|哪些|有哪些|列表|核实|核验', request))


def _failure(message):
    return 'library_space_failed', {'content': message}


def _paired_receipt(row, conversation):
    """调用与结果必须同 ID、同工具配对；摘要或历史指南不能代替官网回读。"""
    call_id = row.get('call_id')
    if row.get('status') != 'ok' or not isinstance(call_id, str) or not call_id:
        return None
    for index in range(len(conversation) - 1, -1, -1):
        message = conversation[index]
        if (message.get('role') != 'tool' or message.get('tool_call_id') != call_id
                or message.get('name') != TOOL):
            continue
        try:
            result = json.loads(message['content'])
        except (KeyError, TypeError, ValueError):
            return None
        if not isinstance(result, dict):
            return None
        for previous in reversed(conversation[:index]):
            if previous.get('role') != 'assistant':
                continue
            for call in previous.get('tool_calls') or []:
                if not isinstance(call, dict) or call.get('id') != call_id:
                    continue
                function = call.get('function')
                if not isinstance(function, dict) or function.get('name') != TOOL:
                    return None
                try:
                    arguments = json.loads(function.get('arguments', ''))
                except (TypeError, ValueError):
                    return None
                return (arguments, result) if isinstance(arguments, dict) else None
        return None
    return None


def _menu_valid(result, day):
    campuses = result.get('campuses')
    if (result.get('status') != 'ok' or result.get('site') != 'library_space'
            or result.get('date') != day or result.get('items') != []
            or result.get('error') or result.get('category')
            or type(result.get('total')) is not int or result['total'] != 0
            or result.get('selected_campus') or result.get('truncated') is True
            or result.get('has_more') is True or not isinstance(campuses, list)
            or not campuses or len(campuses) >= 30):
        # Transport caps roomMenu at 30: a full-size response has unverified tail.
        return False
    if any(key in result and type(result[key]) is not bool for key in ('truncated', 'has_more')):
        return False
    ids = []
    for campus in campuses:
        if (not isinstance(campus, dict) or not isinstance(campus.get('id'), str)
                or not campus['id'] or not isinstance(campus.get('name'), str) or not campus['name']
                or not isinstance(campus.get('kinds'), list) or not campus['kinds']
                or len(campus['kinds']) >= 30):
            return False
        kind_ids = []
        for kind in campus['kinds']:
            if (not isinstance(kind, dict) or not isinstance(kind.get('id'), str) or not kind['id']
                    or not isinstance(kind.get('name'), str) or not kind['name']):
                return False
            kind_ids.append(kind['id'])
        if len(set(kind_ids)) != len(kind_ids):
            return False
        ids.append(campus['id'])
    return len(set(ids)) == len(ids)


def _selected(text, campuses):
    aliases = [(key, official) for key, user, official in _ALIASES if re.search(user, text)]
    if len(aliases) > 1 or re.search(r'馆.{0,8}(?:和|与|以及|、|或者|或).{0,12}(?:馆|主图)', text):
        return None
    names = [row for row in campuses if row['name'] != '图书馆' and row['name'] in text]
    if aliases:
        names += [row for row in campuses if re.search(aliases[0][1], row['name'])]
    matches = {row['id']: row for row in names}
    return next(iter(matches.values())) if len(matches) == 1 else None


def library_space_workflow_call(text, runs, conversation, local_now, read_start=0):
    """固定一至两次 spaces 读取，未知状态直接保留失败，不触发模型、配置或写入。"""
    if not library_space_query_requested(text):
        return None
    if not isinstance(local_now, datetime):
        return _failure('图书馆空间查询日期尚未核实，本轮查询未完成。')
    now = local_now.astimezone(SHANGHAI) if local_now.tzinfo else local_now.replace(tzinfo=SHANGHAI)
    day = library_booking_date(text, now)
    # library_booking_date accepts an explicit date before relative markers;
    # this read workflow rejects contradictory explicit/relative input as well.
    has_explicit_day = re.search(r'\d{4}[-年]\d{1,2}[-月]\d{1,2}', text)
    relative_text = re.sub(r'\d{4}[-年]\d{1,2}[-月]\d{1,2}(?:日)?', '', text)
    if re.search(r'\d{1,4}/\d{1,2}|(?<!\d)\d{1,2}-\d{1,2}(?!\d)|\d+月|\d+年', relative_text):
        day = None
    if has_explicit_day:
        if re.search(r'今天|今日|明天|后天|昨天|昨日|前天', relative_text):
            relative_day = library_booking_date(relative_text, now)
            if relative_day != day:
                day = None
        weekdays = set(re.findall(r'(?:周|星期)([一二三四五六日天])', relative_text))
        if weekdays and day:
            from datetime import date
            if len(weekdays) != 1 or '一二三四五六日'[date.fromisoformat(day).weekday()] != next(iter(weekdays)).replace('天', '日'):
                day = None
    if day is None:
        return _failure('图书馆空间查询日期不明确或相互冲突，请指定完整日期；本轮查询未完成。')
    expected = dict(action='spaces', date=day, limit=50, page=1)
    rows = [row for row in runs[read_start:] if isinstance(row, dict) and row.get('tool_name') == TOOL]
    if not rows:
        return TOOL, expected
    if len(rows) > 2:
        return _failure('图书馆空间本轮调用顺序无法核实，查询未完成。')
    first = _paired_receipt(rows[0], conversation)
    if first is None:
        return _failure('图书馆空间官网本轮馆舍菜单未取得有效回执，查询未完成。')
    arguments, menu = first
    if menu.get('status') == 'needs_login':
        return _failure('图书馆空间官网本轮返回需要登录，请在应用右侧该官方页面完成登录后重新查询。')
    if arguments != expected or not _menu_valid(menu, day):
        return _failure('图书馆空间官网本轮馆舍菜单未完整核实，查询未完成。')
    selected = _selected(text, menu['campuses'])
    if selected is None:
        names = '、'.join(row['name'].replace('\n', ' ').replace('\r', ' ')[:80] for row in menu['campuses'])
        return _failure('官网已返回馆舍菜单，但未找到你明确指定的唯一馆舍，请指定一个馆舍：' + names + '。')
    target = dict(expected, campus=selected['id'])
    if len(rows) == 1:
        return TOOL, target
    second = _paired_receipt(rows[1], conversation)
    if second is None:
        return _failure('图书馆空间官网本轮列表未取得有效回执，查询未完成。')
    arguments, result = second
    if result.get('status') == 'needs_login':
        return _failure('图书馆空间官网本轮返回需要登录，请在应用右侧该官方页面完成登录后重新查询。')
    actual_campus = result.get('selected_campus')
    items = result.get('items')
    if (arguments != target or result.get('status') != 'ok' or result.get('site') != 'library_space'
            or result.get('error') or result.get('category')
            or result.get('date') != day or type(result.get('page')) is not int or result['page'] != 1
            or not isinstance(actual_campus, dict) or actual_campus.get('id') != selected['id']
            or actual_campus.get('name') != selected['name'] or not isinstance(items, list) or len(items) > expected['limit']
            or type(result.get('total')) is not int or result['total'] < len(items)
            or type(result.get('has_more')) is not bool or type(result.get('truncated')) is not bool):
        return _failure('图书馆空间官网本轮馆舍、日期或列表未核实，查询未完成。')
    identifiers = []
    for item in items:
        if (not isinstance(item, dict) or not isinstance(item.get('id'), str) or not item['id']
                or not isinstance(item.get('name'), str) or not item['name']
                or item.get('campus_id') != selected['id'] or item.get('campus_name') != selected['name']):
            return _failure('图书馆空间官网本轮空间记录未核实，查询未完成。')
        identifiers.append(item['id'])
    if len(set(identifiers)) != len(identifiers):
        return _failure('图书馆空间官网本轮返回重复空间，列表未完整核实。')
    partial = result['has_more'] or result['truncated'] or result['total'] != len(items)
    if not items and partial:
        return _failure('图书馆空间官网本轮未返回空间记录，分页尚未完整核实。')
    label = selected['name'].replace('\n', ' ').replace('\r', ' ')[:100]
    names = '、'.join(item['name'].replace('\n', ' ').replace('\r', ' ')[:100] for item in items)
    content = (f'{day}，{label}官网本轮返回 {len(items)} 个空间：{names}。' if items else
               f'{day}，{label}官网已核实本轮空间列表为空。')
    if partial:
        content += '仅覆盖本轮已返回记录，尚未核实全部分页。'
    content += '空间列表没有明确的空闲座位数量，本轮未核实指定时段是否可约。'
    return 'library_space_completed', {'content': content}
