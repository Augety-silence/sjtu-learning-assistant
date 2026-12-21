"""用本会话真实执行回执解析预约指代；历史模型文字不能证明写入。"""
import re

FIELDS = ('booking_id', 'date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id')

def receipt_target(run):
    if not isinstance(run, dict) or run.get('status') != 'ok':
        return None
    name = run.get('tool_name'); result = run.get('result_summary', {})
    if (name not in {'propose_campus_library_reserve', 'propose_campus_library_cancel'}
            or not isinstance(result, dict) or result.get('verified') is not True
            or result.get('source') != 'library_platform_api'
            or not (result.get('reserved') is True or result.get('cancelled') is True
                    or result.get('ended') is True and result.get('cancellation_mode') == 'end_early')):
        return None
    target = {key: result.get(key) for key in FIELDS}
    target['area'] = result.get('area') if isinstance(result.get('area'), str) else ''
    if (any(not isinstance(target[key], str) or not target[key].strip() for key in FIELDS)
            or not re.fullmatch(r'[1-9]\d{0,19}', target['booking_id'])
            or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', target['date'])
            or any(not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', target[key]) for key in ('start_time', 'end_time'))):
        return None
    return target

def attach_receipts(prompt, history, trace_by_id):
    """pack_chat_history 保留连续尾部；仅向对应助手消息附加真实trace元数据。"""
    usable = [row for row in history if row.role in {'user', 'assistant'}
              and isinstance(row.content, str) and row.content.strip()]
    for message, row in zip(prompt, usable[-len(prompt):] if prompt else []):
        trace = trace_by_id.get(row.trace_id)
        if row.role != 'assistant' or trace is None:
            continue
        targets = [target for run in trace.tool_runs or [] if (target := receipt_target(run))]
        if targets:
            message['_library_receipts'] = list({target['booking_id']: target for target in targets}.values())[-4:]
        elif any(run.get('tool_name') in {'propose_campus_library_reserve', 'propose_campus_library_cancel'}
                 for run in trace.tool_runs or [] if isinstance(run, dict)):
            message['_library_operation_unresolved'] = True

def followup(messages, user_text):
    from .facilities_intent import (library_cancel_followup_requested, library_seat_followup_requested,
                                   library_seat_context_requested)
    read = bool(re.fullmatch(r'(?:你)?(?:确定|确认|核实|核验)(?:已经|真的|确实)?取消(?:了)?(?:吗|么)?[。？！!?\s]*', user_text))
    if not (library_cancel_followup_requested(user_text) or read):
        return user_text
    previous = list(messages)
    if previous and previous[-1].get('role') == 'user' and previous[-1].get('content') == user_text:
        previous.pop()
    for message in reversed(previous[-32:]):
        content = message.get('content', '')
        if message.get('role') == 'user' and isinstance(content, str):
            last_line = content.strip().splitlines()[-1] if content.strip() else ''
            if not (library_seat_followup_requested(content) or library_seat_context_requested(content)
                    or re.fullmatch(r'(?:你)?(?:真的)?(?:没有|有)(?:操作|执行|预约|取消)?工具(?:吗|么)?[。？！!?\s]*', last_line)
                    or re.fullmatch(r'(?:那)?为什么(?:之前的|这次的|刚才的)?对话可以(?:预约|取消)[。？！!?\s]*', last_line)
                    or last_line in {'可是我给你配置过呀'}):
                break
        targets = message.get('_library_receipts', [])
        if message.get('_library_operation_unresolved') or isinstance(targets, list) and len(targets) > 1:
            return user_text
        if not isinstance(targets, list) or len(targets) != 1:
            continue
        target = targets[0]
        if not isinstance(target, dict) or any(not isinstance(target.get(key), str) for key in FIELDS):
            continue
        command = ('查询图书馆预约号' + target['booking_id'] + '的当前取消状态，只读核验'
                   if read else '取消图书馆预约号' + target['booking_id'])
        return ('图书馆 ' + target['area'] + ' ' + target['seat'] + ' ' + target['date']
                + ' ' + target['start_time'] + '–' + target['end_time']
                + '\n本轮真实预约回执指代\n当前指令：' + command)
    return user_text
