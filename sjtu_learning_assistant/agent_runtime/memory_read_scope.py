"""本人偏好只读问法：只查询当前账户已保存记忆，不借业务现状推断习惯。"""
from __future__ import annotations

import json
import re

from ..user_memory import is_memory_field, SOURCES, UserMemoryError, _value


TOOL = 'recall_user_memory'
_NEGATIVE_WRITE = re.compile(
    r'(?:不要|不用|别|不必|无需|禁止|暂不|先不|不能|不得|不需要|不)'
    r'(?:再|进行|帮我|给我)?(?:预约|预订|新约|重订|提交|取消|删除|移除|清空|'
    r'更新|修改|改|写入|保存|记住|记下|记录|创建|新建|新增|编辑|添加)(?:记忆|偏好)?')
_DOMAIN_PATTERNS = {
    'library': r'图书馆|主馆|主图|座位|常坐|老位置|馆舍|B\d{3}|LB\d+-',
    'study': r'学习|复习|课程|考试|学业|备考',
    'interaction': r'回答|回复|语言|语气|简洁|详细|交互',
    'productivity': r'提醒|工作|任务|效率|日程|安排',
}
_LIBRARY_REALTIME = re.compile(
    r'可约|能约|有空位|有没有空|有没空|有木有空|'
    r'有空(?:吗|么|嘛|没|不|[，。！？?]|$)|空不空|'
    r'空着(?:没|吗|么|嘛|不|[，。！？?]|$)|被占|占用|'
    r'能不能用|(?:现在|当前|此刻).{0,8}(?:空闲|可用|能用)', re.I)
_MEMORY_ONLY = re.compile(r'只(?:看|查|读|查看|查询|读取|检索)(?:一下|下)?'
                          r'(?:我(?:的)?|已保存的|个人|用户)?(?:记忆|偏好)')
_LABELS = {
    'library': {'area': '图书馆区域', 'seat': '图书馆座位', 'campus': '馆舍'},
    'study': {'course': '课程', 'goal': '学习目标', 'review_style': '复习方式'},
    'interaction': {'answer_style': '回答方式', 'language': '回复语言', 'nickname': '称呼'},
    'productivity': {'reminder_style': '提醒方式', 'work_style': '工作方式'},
}


def memory_read_requested(text):
    """仅识别当前原句，不从助手建议或历史任务继承记忆读取/写入意图。"""
    if type(text) is not str or not text.strip() or len(text) > 2000:
        return False
    if re.match(r'^(?:请)?(?:把(?:记忆|偏好)[「“][^」”]+[」”](?:改成|改为|换成)|(?:忘记|忘掉|删除)(?:记忆|偏好)?[「“])', text.strip()):
        return False
    request = _NEGATIVE_WRITE.sub('', text)
    explicit = bool(_MEMORY_ONLY.search(request))
    library_personal = bool(re.search(_DOMAIN_PATTERNS['library'], request, re.I)
        and re.search(r'我|本人|老位置|常坐|老座位', request)
        and re.search(r'老位置|常坐|老座位|偏好|惯用|习惯', request))
    memory_only = explicit or (library_personal
        and bool(re.search(r'(?:别|不要|不用|禁止|无需)联网', request)))
    # 地点偏好加实时空位问法仍是业务查询；无时段时由原流程补齐。
    # 限定图书馆领域，学习偏好的“有空时复习”仍可只读记忆。
    if (re.search(_DOMAIN_PATTERNS['library'], request, re.I)
            and _LIBRARY_REALTIME.search(request) and not memory_only):
        return False
    if re.search(r'这(?:段|句)|例句|示例|代码|讲义|教材|论文|文档|'
                 r'\.(?:md|pptx?|pdf|docx?)\b|'
                 r'(?:记忆|memory|学习机制)(?:的)?(?:模块|管理|机制|原理|算法|是什么|什么意思|怎么实现)|'
                 r'(?:什么是|解释|介绍).{0,8}(?:记忆|memory)|是谁|谁是', request, re.I):
        return False
    if not memory_only and re.search(
            r'日历.{0,16}(?:权限|授权|状态|连接)|'
            r'(?:空间|研讨室).{0,16}(?:空位|空闲|查询|有哪些)|'
            r'(?<!\d)\d{1,2}[:：]\d{2}|(?<!\d)\d{1,2}\s*[-–—]\s*\d{1,2}(?!\d)', request, re.I):
        return False
    # “预约偏好”是名词，其余正向写动作与复合任务交给原业务流程。
    write_request = re.sub(r'预约(?:区域|座位)?偏好', '偏好', request)
    if memory_only:
        # 查看编号或记录并非提交预约；保留同句取消、更新等明确动作。
        write_request = re.sub(r'预约(?:号|编号|记录|状态|详情|信息|结果)', '已存信息', write_request)
    if re.search(r'记住|记下|清空|写入|删除|移除|修改|取消|更新|新约|重订|预订|预约|提交|'
                 r'(?:请|帮我|给我|顺便|然后|再|并|同时|以及|还要).{0,8}'
                 r'(?:保存|记录|改|约|订|创建|新建|新增|编辑|添加)|'
                 r'(?:保存|记录)(?:一下|下|这个|这条|我的)', write_request):
        return False
    memory_question = bool(re.search(r'记忆|已保存(?:的)?偏好|保存了(?:哪些|什么|啥)', request)
                           and re.search(r'查|看|读|检索|列|哪些|什么|啥|哪个|哪|有没有|有没|[？?]', request))
    personal = bool(re.search(r'我(?:的|常|一般|通常|平时|习惯|之前|以前|爱|偏好)|本人|老位置', request))
    preference_question = bool(personal and re.search(r'常坐|常用|老位置|偏好|习惯|惯用', request)
                               and re.search(r'哪个|哪|什么|啥|有哪些|有没有|有没|查|看|[？?]', request))
    return memory_only or memory_question or preference_question


def _arguments(text):
    domains = [domain for domain, pattern in _DOMAIN_PATTERNS.items() if re.search(pattern, text, re.I)]
    arguments = dict(query=text, limit=12)
    if len(domains) == 1:
        arguments['domain'] = domains[0]
    return arguments


def _receipt(row, conversation):
    call_id = row.get('call_id')
    if row.get('status') != 'ok' or type(call_id) is not str or not call_id:
        return None
    calls, results = [], []
    for index, message in enumerate(conversation):
        if type(message) is not dict:
            continue
        if message.get('role') == 'assistant':
            tool_calls = message.get('tool_calls') or []
            if type(tool_calls) is not list:
                return None
            for call in tool_calls:
                if type(call) is dict and call.get('id') == call_id:
                    calls.append((index, call))
        if message.get('role') == 'tool' and message.get('tool_call_id') == call_id:
            results.append((index, message))
    if len(calls) != 1 or len(results) != 1 or calls[0][0] >= results[0][0]:
        return None
    function = calls[0][1].get('function')
    if type(function) is not dict or function.get('name') != TOOL or results[0][1].get('name') != TOOL:
        return None
    try:
        arguments = json.loads(function.get('arguments', ''))
        result = json.loads(results[0][1].get('content', ''))
    except (TypeError, ValueError):
        return None
    if type(arguments) is not dict or type(result) is not dict:
        return None
    return arguments, result


def _failure():
    return 'memory_read_failed', {'content': '本轮个人记忆未取得可核验回执，无法确认已保存的偏好。'}


def memory_read_workflow_call(text, runs, conversation, read_start=0):
    """固定一次 recall 回读；成功与空结果只依赖本轮个人记忆工具回执。"""
    if not memory_read_requested(text):
        return None
    expected = _arguments(text)
    rows = [row for row in runs[read_start:] if type(row) is dict and row.get('tool_name') == TOOL]
    if not rows:
        return TOOL, expected
    if len(rows) != 1:
        return _failure()
    paired = _receipt(rows[0], conversation)
    if paired is None:
        return _failure()
    arguments, result = paired
    items = result.get('items')
    if (arguments != expected or result.get('source') != 'personal_memory'
            or result.get('error') or result.get('category')
            or 'status' in result and result['status'] != 'ok'
            or result.get('current_facts_verified') is not False
            or type(items) is not list or len(items) > 12
            or type(result.get('count')) is not int or result['count'] != len(items)
            or type(result.get('truncated')) is not bool):
        return _failure()
    identities, rendered = set(), []
    for item in items:
        if type(item) is not dict:
            return _failure()
        domain, key = item.get('domain'), item.get('key')
        if (not is_memory_field(domain, key)
                or expected.get('domain', domain) != domain or type(item.get('source')) is not str or item['source'] not in SOURCES
                or 'enabled' in item and item['enabled'] is not True or (domain, key) in identities):
            return _failure()
        try:
            value = _value(domain, key, item.get('value'))
        except UserMemoryError:
            return _failure()
        identities.add((domain, key))
        source = '你明确保存' if item['source'] == 'user_explicit' else '已核验经验'
        rendered.append(f"{_LABELS[domain].get(key, '个人记忆')}：{value.replace(chr(10), ' ').replace(chr(13), ' ')}（{source}）")
    content = ('已保存的个人偏好：\n' + '\n'.join(rendered) if rendered else
               '本轮记忆检索未返回已保存的偏好。' if result['truncated'] else
               '未找到与你询问相关的已保存偏好。')
    if result['truncated']:
        content += '\n本轮记忆结果已截断，尚未覆盖全部已保存偏好。'
    content += '\n这些记忆不能证明当前空位、日历状态、预约状态、考试范围或操作授权。'
    return 'memory_read_completed', {'content': content}
