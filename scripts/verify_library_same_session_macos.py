"""通过已安装软件的真实 AI，在同一会话验证预约、取消、再预约和课程问答。"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from zoneinfo import ZoneInfo

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / 'scripts'))
from verify_library_reserve_cancel_macos import PROFILE, verified_application

PARENTS = {'cancel': 'reserve', 'rebook': 'cancel', 'cancel_rebook': 'rebook',
           'knowledge': 'cancel_rebook'}
STAGES = ('reserve', 'cancel', 'rebook', 'cancel_rebook', 'knowledge')


def read_persisted_task(profile: Path, identity: str) -> dict:
    """仅读取完整持久事件，避免截断的界面摘要被误当作从未提交。"""
    path = profile / 'data/app.db'
    if path.is_symlink() or not path.is_file():
        raise RuntimeError('未找到原任务数据库，保留原会话。')
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('BEGIN')
        row = db.execute('SELECT status,finished_at,result FROM ai_tasks WHERE id=?', (identity,)).fetchone()
        if not row:
            raise RuntimeError('原任务不存在，未恢复预约。')
        events = [dict(sequence=sequence, kind=kind, payload=json.loads(payload))
                  for sequence, kind, payload in db.execute(
                      'SELECT sequence,kind,payload FROM ai_task_events WHERE task_id=? ORDER BY sequence', (identity,))]
        bindings = [event['payload'] for event in events if event['kind'] == 'chat_binding']
        user = None
        if len(bindings) == 1:
            user = db.execute('SELECT role,content FROM ai_chat_messages WHERE id=? AND session_id=?',
                              (bindings[0].get('user_message_id'), bindings[0].get('session_id'))).fetchone()
    return dict(task=dict(id=identity, status=row[0], finished_at=row[1], result=json.loads(row[2]) if row[2] else {}),
                events=events, user=dict(role=user[0], content=user[1]) if user else None, events_complete=True)


def verify_failed_rebook(snapshot: dict, previous: dict) -> None:
    """只恢复明确失败且完整事件证明没有发起写工具的短句追问。"""
    task, events = snapshot.get('task') or {}, snapshot.get('events')
    if (snapshot.get('events_complete') is not True or type(events) is not list or not events
            or task.get('id') != previous.get('task_id') or task.get('status') != 'failed'
            or not task.get('finished_at') or [row.get('sequence') for row in events] != list(range(1, len(events) + 1))
            or not any(row.get('kind') == 'failed' for row in events)):
        raise RuntimeError('原再预约未证明完整终态失败，仅读取原任务。')
    bindings = [row.get('payload') or {} for row in events if row.get('kind') == 'chat_binding']
    user = snapshot.get('user') or {}
    if (len(bindings) != 1 or bindings[0].get('session_id') != previous.get('session_id')
            or user.get('role') != 'user' or user.get('content') != '再预约一下'):
        raise RuntimeError('原再预约没有绑定同会话的真实短句指令。')
    def write_evidence(value):
        if type(value) is list:
            return any(write_evidence(row) for row in value)
        if type(value) is not dict:
            return False
        names = (value.get('tool_name'), value.get('name'), value.get('action'), value.get('operation'))
        return (any(type(name) is str and (name.startswith('propose_') or name in {'library_reserve', 'library_cancel'})
                    for name in names) or value.get('submitted') is True or value.get('reserved') is True
                or any(write_evidence(row) for row in value.values()))
    if (any(row.get('kind') == 'campus_action_receipt' for row in events)
            or write_evidence(events) or write_evidence(task.get('result'))):
        raise RuntimeError('原再预约已有写工具或写入证据，禁止再次发起。')


def latest_rebook(root: Path) -> tuple[Path, int]:
    attempts = sorted((int(path.name.removeprefix('rebook-attempt-')), path) for path in root.glob('rebook-attempt-*')
                      if path.is_dir() and path.name.removeprefix('rebook-attempt-').isdigit())
    number, path = attempts[-1] if attempts else (0, root)
    if path.is_symlink() or not (path / 'rebook-start.json').is_file():
        raise RuntimeError('上轮再预约没有确认任务编号，保留待核查记录，不重发。')
    return path, number


def save(root: Path, name: str, value: dict, *, exclusive: bool = False) -> None:
    root.mkdir(parents=True, exist_ok=True)
    fd = os.open(root / name, os.O_WRONLY | os.O_CREAT |
                 (os.O_EXCL if exclusive else os.O_TRUNC), 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'followup', 'resume_rebook', 'status', 'confirm', 'cleanup'))
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--stage', choices=STAGES, default='reserve')
    parser.add_argument('--iteration', type=int, default=1)
    parser.add_argument('--attempt', type=int, default=0)
    parser.add_argument('--date', required=True)
    args = parser.parse_args()
    target_date = date.fromisoformat(args.date)
    today = datetime.now(ZoneInfo('Asia/Shanghai')).date()
    if args.iteration < 1 or args.attempt < 0 or target_date not in (today, today + timedelta(days=1)):
        parser.error('仅验证当天或明天，迭代编号须为正整数。')
    root = PROJECT / 'evidence/library-same-session-20261220' / f'iteration-{args.iteration}'
    application = verified_application(args.candidate)
    location = json.loads((args.candidate / 'location.json').read_text())
    manifest = json.loads((Path(location['evidence']) / 'manifest.json').read_text())
    for name in ('sjtu_learning_assistant/agent_runtime/loop.py',
                 'sjtu_learning_assistant/agent_runtime/knowledge_route.py',
                 'sjtu_learning_assistant/agent_runtime/facilities_intent.py',
                 'sjtu_learning_assistant/campus_library_business_execution.py',
                 'scripts/verify_library_same_session_macos.py'):
        if hashlib.sha256((PROJECT / name).read_bytes()).hexdigest() != manifest['source_sha256'][name]:
            raise RuntimeError('当前项目的会话与检索修正不在已安装候选中。')
    from sjtu_learning_assistant.campus_web_automation import CampusWebClient
    client = CampusWebClient(PROFILE)
    marker = PROFILE / 'campus-ai-library-business.json'
    target = dict(scenario='library_today_reserve', date=args.date, start='10:00', end='11:00',
                  seat='LB2-M-001', seat_id='3494', area_id='36', area='B200-中区（M）')
    if args.action == 'resume_rebook':
        if args.stage != 'rebook' or args.attempt:
            raise RuntimeError('仅自动编号恢复明确失败的再预约阶段。')
        if marker.is_symlink() or not marker.is_file() or json.loads(marker.read_text()) != target:
            raise RuntimeError('原固定目标标记已变化，不恢复其他预约。')
        prior_root, prior_number = latest_rebook(root)
        failed = json.loads((prior_root / 'rebook-start.json').read_text())
        previous = json.loads((root / 'cancel-start.json').read_text())
        if failed.get('session_id') != previous.get('session_id'):
            raise RuntimeError('原取消与失败追问不在同一会话。')
        snapshot = read_persisted_task(PROFILE, failed['task_id'])
        verify_failed_rebook(snapshot, failed)
        attempt_root = root / f'rebook-attempt-{prior_number + 1}'
        attempt_root.mkdir(mode=0o700)
        save(attempt_root, 'failed-parent-proof.json', snapshot, exclusive=True)
        save(attempt_root, 'rebook-intent.json', dict(parent_task_id=previous['task_id'],
             failed_task_id=failed['task_id'], session_id=previous['session_id'], target=target, **application), exclusive=True)
        result = client.call('test_ai_library_business_followup',
                             dict(task_id=previous['task_id'], stage='rebook'), 'local-ai-acceptance')
        if result.get('session_id') != previous['session_id']:
            raise RuntimeError('恢复追问没有复用原会话。')
        save(attempt_root, 'rebook-start.json', dict(result, **application), exclusive=True)
    elif args.action == 'start':
        if args.stage != 'reserve' or marker.exists() or marker.is_symlink():
            raise RuntimeError('已有业务标记，或非首个预约阶段；未启动新任务。')
        save(root, 'reserve-intent.json', dict(target=target, **application), exclusive=True)
        fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(target, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        result = client.call('test_ai_library_business_start', dict(), 'local-ai-acceptance')
        save(root, 'reserve-start.json', dict(result, **application), exclusive=True)
    elif args.action == 'followup':
        if args.stage not in PARENTS:
            raise RuntimeError('首个预约阶段不能作为追问。')
        parent = PARENTS[args.stage]
        parent_root = latest_rebook(root)[0] if parent == 'rebook' else root
        previous = json.loads((parent_root / f'{parent}-start.json').read_text())
        if previous['installed_gui_pid'] != application['installed_gui_pid']:
            raise RuntimeError('应用进程变化；保留原会话，不创建新写任务。')
        state = client.call('test_ai_library_business_status', dict(task_id=previous['task_id']),
                            'local-ai-acceptance')
        save(parent_root, f'{parent}-status.json', state)
        if state.get('status') not in ('completed', 'failed', 'cancelled'):
            raise RuntimeError('上阶段任务尚未终结，仅读取原任务。')
        save(root, f'{args.stage}-intent.json', dict(parent_task_id=previous['task_id'],
             session_id=previous['session_id'], target=target, **application), exclusive=True)
        stage = 'cancel' if args.stage == 'cancel_rebook' else args.stage
        result = client.call('test_ai_library_business_followup',
                            dict(task_id=previous['task_id'], stage=stage), 'local-ai-acceptance')
        if result.get('session_id') != previous['session_id']:
            raise RuntimeError('追问没有复用原会话，不能视为通过。')
        save(root, f'{args.stage}-start.json', dict(result, **application), exclusive=True)
    else:
        stage_root = root / f'rebook-attempt-{args.attempt}' if args.attempt else root
        if args.attempt and args.stage != 'rebook':
            raise RuntimeError('attempt仅用于读取或确认再预约阶段。')
        start = json.loads((stage_root / f'{args.stage}-start.json').read_text())
        if start['installed_gui_pid'] != application['installed_gui_pid']:
            raise RuntimeError('应用进程变化；保留原会话，不重发。')
        if args.action == 'cleanup':
            state = json.loads((root / 'cancel_rebook-status.json').read_text())
            if not any(row.get('cancelled') is True and row.get('verified') is True
                       for row in state.get('execution_results', ())):
                raise RuntimeError('第二次预约尚未核验取消，保留业务标记。')
            if marker.is_symlink() or not marker.is_file() or json.loads(marker.read_text()) != target:
                raise RuntimeError('原标记已变化，不清理其他目标。')
            marker.unlink()
            print('同一会话的两次预约和取消记录保留，已清理本轮标记。')
            return
        result = client.call('test_ai_library_business_' + args.action,
                            dict(task_id=start['task_id']), 'local-ai-acceptance')
        save(stage_root, f'{args.stage}-{args.action}.json', result)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
