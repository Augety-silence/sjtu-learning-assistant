"""在原普通 AI 会话分阶段验证030和附图刷新；只读回读，不提交预约。"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import sys
from zoneinfo import ZoneInfo

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
SESSION = '85006a23-b177-4ed2-bb69-09f526e32320'
CONTENT = {'seat': '看看030', 'refresh': '刷新缓存看看，我这边看是没有冲突的'}
TARGET = dict(date='2026-12-21', start_time='19:00', end_time='23:00', seat='LB2-M-030')


def save(root, name, value):
    """每次检查新增文件；保存私有证据，不覆盖此前任务或失败记录。"""
    descriptor = os.open(root / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                         | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def read(root, name):
    path = root / name
    if path.is_symlink() or not path.is_file():
        raise RuntimeError('缺少本阶段原始证据，请保留检查点，不重发消息。')
    return json.loads(path.read_text(encoding='utf-8'))


def original_image_ids(session):
    """只取本真实会话原刷新消息携带的图片，不凭输入猜造附件编号。"""
    if session.get('id') != SESSION or not isinstance(session.get('messages'), list):
        raise RuntimeError('原会话未核实。')
    for message in reversed(session['messages']):
        if message.get('role') != 'user' or '刷新缓存' not in str(message.get('content', '')):
            continue
        identities = []
        for item in message.get('attachments') or []:
            if not isinstance(item, dict):
                continue
            identity = item.get('id')
            filename = str(item.get('filename') or item.get('name') or '')
            kind = str(item.get('content_type') or item.get('mime_type') or '')
            if (type(identity) is int and identity > 0
                    and (kind.startswith('image/') or re.search(r'\.(?:png|jpe?g|webp|heic)$', filename, re.I))):
                identities.append(identity)
        if identities:
            return list(dict.fromkeys(identities))
    raise RuntimeError('原刷新消息的真实图片附件未读取到；未发送无图替代任务。')


def area_matches(value):
    matches = re.findall(r'([A-Za-z]\d{3})[^\n]{0,48}?(中区|东区|西区|南区|北区)', str(value or ''))
    return len(matches) == 1 and matches[0][0].upper() + matches[0][1] == 'B200中区'


def answer_availability(content):
    """明确否定先识别；不能把“不可预约”包含的“可预约”当作true。"""
    if not isinstance(content, str):
        raise RuntimeError('原AI回答缺失。')
    negative = re.search(r'(?:当前)?不可预约|不能预约|无法预约|不可以预约', content)
    positive = re.search(r'(?<!不)(?:当前)?可预约|(?<!不)可以预约', content)
    if bool(negative) == bool(positive):
        raise RuntimeError('AI回答没有唯一、明确的可预约状态。')
    if negative:
        return False
    return True


def persisted_turn(snapshot, session, intent):
    task = snapshot.get('task') or {}
    result = (task.get('result') or {}).get('chat_result') or {}
    if (task.get('id') != intent.get('task_id') or task.get('status') != 'completed'
            or task.get('cancel_requested') or result.get('session', {}).get('id') != SESSION):
        raise RuntimeError('本次普通AI任务尚未真实完成，不能通过验收。')
    trace = result.get('trace') or {}
    user = result.get('user_message') or {}
    assistant = result.get('assistant_message') or {}
    if trace.get('status') != 'completed' or user.get('content') != intent.get('content'):
        raise RuntimeError('本次任务原话或trace终态不匹配。')
    traces = [row for row in session.get('traces', []) if row.get('id') == trace.get('id')]
    messages = session.get('messages', [])
    if (len(traces) != 1 or traces[0].get('status') != 'completed'
            or not any(row.get('id') == user.get('id') and row.get('trace_id') == trace.get('id')
                       and row.get('content') == intent['content'] for row in messages)
            or not any(row.get('id') == assistant.get('id') and row.get('trace_id') == trace.get('id')
                       and row.get('content') == assistant.get('content') for row in messages)):
        raise RuntimeError('本次AI对话和trace尚未核实持久保存。')
    runs = trace.get('tool_runs')
    if (not isinstance(runs, list) or len(runs) != 1
            or runs[0].get('tool_name') != 'campus_library_query'
            or traces[0].get('tool_runs') != runs):
        raise RuntimeError('本轮工具不是唯一图书馆查询，或持久trace不匹配。')
    run = runs[0]
    arguments = run.get('arguments_summary') or {}
    summary = run.get('result_summary') or {}
    coverage = summary.get('coverage') or {}
    area_id = summary.get('area_id')
    official_area = (isinstance(area_id, str) and bool(re.fullmatch(r'[1-9]\d{0,19}', area_id))
                     and isinstance(coverage, dict) and coverage.get('area_id') == area_id
                     and coverage.get('date') == TARGET['date'] and coverage.get('account_verified') is True)
    if (run.get('status') != 'ok' or not run.get('call_id') or not run.get('started_at')
            or arguments.get('action') != 'availability'
            or any(arguments.get(key) != TARGET[key] for key in ('date', 'start_time', 'end_time'))
            or arguments.get('seat') not in (None, TARGET['seat'])
            or not official_area
            or arguments.get('area') is not None and not area_matches(arguments['area'])
            or summary.get('verified') is not True or summary.get('auth_verified') is not True
            or summary.get('source') != 'library_platform_api'):
        raise RuntimeError('本轮查询目标、认证、来源或调用留痕不匹配。')
    content = assistant.get('content')
    if not all(value in str(content) for value in (TARGET['seat'], TARGET['date'], '19:00–23:00')):
        raise RuntimeError('本轮AI回答没有保留准确座位、日期和原时段。')
    if intent.get('attachment_ids'):
        actual = {row.get('id') for row in user.get('attachments', []) if isinstance(row, dict)}
        if not set(intent['attachment_ids']) <= actual:
            raise RuntimeError('本次刷新未核实携带原图片附件。')
    return dict(task_id=task['id'], trace_id=trace['id'], assistant_message_id=assistant['id'],
                reply=content, available=answer_availability(content), query_arguments=arguments,
                verified_area_id=area_id, tool_call_id=run['call_id'], started_at=run['started_at'])


def verify_official(records, turn):
    if (not isinstance(records, dict) or records.get('status') != 'ready'
            or any(records.get(key) is not True for key in ('verified', 'auth_verified'))
            or records.get('source') != 'library_platform_api' or not isinstance(records.get('items'), list)):
        raise RuntimeError('独立只读官网回读未核实。')
    coverage = records.get('coverage') or {}
    if (records.get('area_id') != turn.get('verified_area_id')
            or not isinstance(coverage, dict) or coverage.get('area_id') != turn['verified_area_id']
            or coverage.get('account_verified') is not True or coverage.get('date') != TARGET['date']):
        raise RuntimeError('独立官网区域与原本轮已核实区域编号不匹配。')
    matches = [row for row in records['items'] if isinstance(row, dict)
               and all(row.get(key) == value for key, value in TARGET.items())]
    if (len(matches) != 1 or type(matches[0].get('available')) is not bool
            or not area_matches(matches[0].get('area'))
            or matches[0].get('area_id') != turn['verified_area_id']):
        raise RuntimeError('独立官网回读未返回唯一准确030目标。')
    if matches[0]['available'] != turn['available']:
        raise RuntimeError('AI回答与稍后官网回读不一致；保留两份证据，不能通过验收。')
    return dict(verified=True, session_id=SESSION, **TARGET, area_id=turn['verified_area_id'], available=matches[0]['available'],
                task_id=turn['task_id'], trace_id=turn['trace_id'], tool_call_id=turn['tool_call_id'],
                query_started_at=turn['started_at'], official_queried_at=records.get('queried_at'),
                trace_persisted=True, reply_persisted=True, only_library_query=True,
                independent_read_matches=True, business_write_requested=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'status', 'verify'))
    parser.add_argument('--turn', choices=CONTENT, required=True)
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    root = args.evidence.expanduser().resolve()
    if not root.is_relative_to((PROJECT / 'evidence').resolve()):
        parser.error('证据必须保存在当前本机项目的evidence目录。')
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(root, 0o700)
    from sjtu_learning_assistant.campus_web_automation import CampusWebClient
    client = CampusWebClient(args.profile.expanduser())
    stamp = datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y%m%d_%H%M%S_%f')
    if hasattr(signal, 'SIGALRM'):
        def expired(*_):
            raise TimeoutError('本阶段达到50秒上限；查询原会话和任务，禁止盲目重发。')
        signal.signal(signal.SIGALRM, expired)
        signal.alarm(50)
    if args.action == 'start':
        if datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat() != TARGET['date']:
            raise RuntimeError('固定验收只允许2026-12-21，不替换日期或时段。')
        if (root / (args.turn + '-intent.json')).exists():
            raise RuntimeError('本轮已经登记；请读取status，不重复发送原话。')
        if args.turn == 'refresh' and read(root, 'seat-verification.json').get('verified') is not True:
            raise RuntimeError('030首轮尚未通过验收，不发送第二轮。')
        session = client.call('assistant_chat_session', dict(session_id=SESSION, limit=100), SESSION)
        save(root, stamp + '-' + args.turn + '-session-before.json', session)
        if session.get('id') != SESSION or (session.get('active_task') or {}).get('status') in {'queued', 'running'}:
            raise RuntimeError('原会话未核实或仍有活动任务，未发送消息。')
        attachments = original_image_ids(session) if args.turn == 'refresh' else []
        payload = dict(session_id=SESSION, content=CONTENT[args.turn])
        if attachments:
            payload['attachment_ids'] = attachments
        intent = dict(content=CONTENT[args.turn], attachment_ids=attachments,
                      operation='assistant_chat_stream_start', arguments=payload, created_at=stamp,
                      script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
        save(root, args.turn + '-intent.json', intent)
        result = client.call('assistant_chat_stream_start', payload, SESSION)
        save(root, args.turn + '-start.json', result)
        print(json.dumps(dict(started=True, turn=args.turn, task_id=result.get('task', {}).get('id'),
                              status=result.get('task', {}).get('status')), ensure_ascii=False))
        return
    start = read(root, args.turn + '-start.json')
    intent = read(root, args.turn + '-intent.json')
    identity = start.get('task', {}).get('id')
    if not identity:
        raise RuntimeError('开始响应缺少原任务编号，保留检查点并查询会话，不重发。')
    intent['task_id'] = identity
    snapshot = client.call('assistant_task_status', dict(task_id=identity, after_sequence=0), SESSION)
    save(root, stamp + '-' + args.turn + '-status.json', snapshot)
    if args.action == 'status':
        print(json.dumps(dict(turn=args.turn, task_id=identity, status=snapshot.get('task', {}).get('status'),
                              events=len(snapshot.get('events', []))), ensure_ascii=False))
        return
    session = client.call('assistant_chat_session', dict(session_id=SESSION, limit=40), SESSION)
    save(root, stamp + '-' + args.turn + '-session-after.json', session)
    turn = persisted_turn(snapshot, session, intent)
    # 原任务trace不保留items.available；独立回读明确记录为稍后检查，不重判旧任务。
    query = dict(action='availability', **TARGET, area_id=turn['verified_area_id'], limit=50)
    records = client.call('library_query', query, SESSION)
    save(root, stamp + '-' + args.turn + '-official-read.json', records)
    verification = verify_official(records, turn)
    save(root, args.turn + '-verification.json', verification)
    print(json.dumps(verification, ensure_ascii=False))


if __name__ == '__main__':
    main()
