"""通过已安装软件的真实 AI，在同一会话验证预约、取消、再预约和课程问答。"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / 'scripts'))
from verify_library_reserve_cancel_macos import PROFILE, verified_application

PARENTS = {'cancel': 'reserve', 'rebook': 'cancel', 'cancel_rebook': 'rebook',
           'knowledge': 'cancel_rebook'}
STAGES = ('reserve', 'cancel', 'rebook', 'cancel_rebook', 'knowledge')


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
    parser.add_argument('action', choices=('start', 'followup', 'status', 'confirm', 'cleanup'))
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--stage', choices=STAGES, default='reserve')
    parser.add_argument('--iteration', type=int, default=1)
    parser.add_argument('--date', required=True)
    args = parser.parse_args()
    target_date = date.fromisoformat(args.date)
    today = datetime.now(ZoneInfo('Asia/Shanghai')).date()
    if args.iteration < 1 or target_date not in (today, today + timedelta(days=1)):
        parser.error('仅验证当天或明天，迭代编号须为正整数。')
    root = PROJECT / 'evidence/library-same-session-20261220' / f'iteration-{args.iteration}'
    application = verified_application(args.candidate)
    location = json.loads((args.candidate / 'location.json').read_text())
    manifest = json.loads((Path(location['evidence']) / 'manifest.json').read_text())
    for name in ('sjtu_learning_assistant/agent_runtime/loop.py',
                 'sjtu_learning_assistant/agent_runtime/knowledge_route.py',
                 'sjtu_learning_assistant/agent_runtime/facilities_intent.py'):
        if hashlib.sha256((PROJECT / name).read_bytes()).hexdigest() != manifest['source_sha256'][name]:
            raise RuntimeError('当前项目的会话与检索修正不在已安装候选中。')
    from sjtu_learning_assistant.campus_web_automation import CampusWebClient
    client = CampusWebClient(PROFILE)
    marker = PROFILE / 'campus-ai-library-business.json'
    target = dict(scenario='library_today_reserve', date=args.date, start='10:00', end='11:00',
                  seat='LB2-M-001', seat_id='3494', area_id='36', area='B200-中区（M）')
    if args.action == 'start':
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
        previous = json.loads((root / f'{parent}-start.json').read_text())
        if previous['installed_gui_pid'] != application['installed_gui_pid']:
            raise RuntimeError('应用进程变化；保留原会话，不创建新写任务。')
        state = client.call('test_ai_library_business_status', dict(task_id=previous['task_id']),
                            'local-ai-acceptance')
        save(root, f'{parent}-status.json', state)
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
        start = json.loads((root / f'{args.stage}-start.json').read_text())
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
        save(root, f'{args.stage}-{args.action}.json', result)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
