"""通过已安装应用的真实 AI 验证不重叠时段；保留旧会话与用户其他预约。"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / 'scripts'))
from verify_library_reserve_cancel_macos import PROFILE, verified_application
from verify_library_same_session_macos import save
from sjtu_learning_assistant.campus_web_automation import CampusWebClient

PARENTS = {'cancel': 'reserve', 'rebook': 'cancel', 'cancel_rebook': 'rebook'}
TARGET = dict(scenario='library_today_reserve', date='2026-12-21', start='07:30',
              end='08:30', seat='LB2-M-001', seat_id='3494', area_id='36', area='B200-中区（M）')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'followup', 'status', 'confirm', 'cleanup'))
    parser.add_argument('--stage', choices=('reserve', *PARENTS), default='reserve')
    parser.add_argument('--candidate', type=Path, required=True)
    args = parser.parse_args()
    app = verified_application(args.candidate)
    manifest = json.loads((Path(json.loads((args.candidate / 'location.json').read_text())['evidence']) / 'manifest.json').read_text())
    assert hashlib.sha256((PROJECT / 'sjtu_learning_assistant/agent_runtime/loop.py').read_bytes()).hexdigest() == manifest['source_sha256']['sjtu_learning_assistant/agent_runtime/loop.py']
    root = PROJECT / 'evidence/library-same-session-20261220/iteration-3'
    client = CampusWebClient(PROFILE)
    marker = PROFILE / 'campus-ai-library-business.json'
    if args.action == 'start':
        if marker.is_symlink() or not marker.is_file():
            raise RuntimeError('原标记缺失或不安全，不替换其他任务。')
        old = json.loads(marker.read_text())
        expected = dict(TARGET, start='22:30', end='23:30')
        if old != expected:
            raise RuntimeError('原标记已变化。')
        previous = PROJECT / 'evidence/library-same-session-20261220/iteration-1'
        cancelled = json.loads((previous / 'cancel-status.json').read_text())
        rejected = json.loads((previous / 'rebook-attempt-1/rebook-status.json').read_text())
        knowledge = json.loads((previous / 'knowledge-status.json').read_text())
        if knowledge.get('status') not in ('completed', 'failed', 'cancelled'):
            raise RuntimeError('原会话知识任务尚未终结。')
        if not any(r.get('booking_id') == '5049010' and r.get('cancelled') is True and r.get('verified') is True for r in cancelled.get('execution_results', ())):
            raise RuntimeError('原测试预约尚未核验取消。')
        if rejected.get('status') != 'failed' or not any(r.get('category') == 'rejected' and r.get('submitted') is True for r in rejected.get('execution_results', ())):
            raise RuntimeError('原重约任务尚未明确终结。')
        read = client.call('library_query', dict(action='bookings', date=old['date'], page=1, limit=50), 'local-ai-acceptance')
        if any(read.get(k) is not True for k in ('verified', 'auth_verified', 'complete_verified')) or read.get('has_more') is not False:
            raise RuntimeError('本人查询不完整，不开始新测试。')
        if any(r.get('seat') == old['seat'] and r.get('start_time') == old['start'] and r.get('end_time') == old['end'] for r in read.get('items', ())):
            raise RuntimeError('原目标仍存在，不替换。')
        save(root, 'reserve-intent.json', dict(target=TARGET, **app), exclusive=True)
        save(root, 'before-bookings.json', read, exclusive=True)
        blocked_root = PROJECT / 'evidence/library-same-session-20261220/iteration-2'
        blocked = json.loads((blocked_root / 'reserve-status.json').read_text())
        if blocked.get('status') != 'failed' or blocked.get('execution_results') or any(row.get('name', '').startswith('propose_') for row in blocked.get('tools', ())):
            raise RuntimeError('原时段任务存在写入或未终结，不替换。')
        marker.rename(blocked_root / 'closed-marker.json')
        save(PROFILE, 'campus-ai-library-business.json', TARGET, exclusive=True)
        result = client.call('test_ai_library_business_start', {}, 'local-ai-acceptance')
        save(root, 'reserve-start.json', dict(result, **app), exclusive=True)
    elif args.action == 'followup':
        parent = PARENTS[args.stage]
        prior = json.loads((root / (parent + '-start.json')).read_text())
        if prior['installed_gui_pid'] != app['installed_gui_pid']:
            raise RuntimeError('进程已变化，不重发。')
        state = client.call('test_ai_library_business_status', dict(task_id=prior['task_id']), 'local-ai-acceptance')
        save(root, parent + '-status.json', state)
        if state.get('status') != 'completed':
            raise RuntimeError('原阶段尚未完成。')
        proof = 'cancelled' if parent == 'cancel' else 'reserved'
        if not any(r.get(proof) is True and r.get('verified') is True for r in state.get('execution_results', ())):
            raise RuntimeError('原阶段未取得对应业务回执。')
        save(root, args.stage + '-intent.json', dict(parent_task_id=prior['task_id'], **app), exclusive=True)
        result = client.call('test_ai_library_business_followup', dict(task_id=prior['task_id'], stage='cancel' if args.stage == 'cancel_rebook' else args.stage), 'local-ai-acceptance')
        assert result.get('session_id') == prior['session_id']
        save(root, args.stage + '-start.json', dict(result, **app), exclusive=True)
    else:
        prior = json.loads((root / (args.stage + '-start.json')).read_text())
        if prior['installed_gui_pid'] != app['installed_gui_pid']:
            raise RuntimeError('进程已变化，不重发。')
        if args.action == 'cleanup':
            state = json.loads((root / 'cancel_rebook-status.json').read_text())
            if not any(r.get('cancelled') is True and r.get('verified') is True for r in state.get('execution_results', ())):
                raise RuntimeError('最后一条测试预约尚未核验取消。')
            if marker.is_symlink() or json.loads(marker.read_text()) != TARGET:
                raise RuntimeError('目标标记已变化。')
            marker.rename(root / 'closed-marker.json')
            print('已保存本轮标记，保留全部会话、操作账及用户其他预约。')
            return
        result = client.call('test_ai_library_business_' + args.action, dict(task_id=prior['task_id']), 'local-ai-acceptance')
        save(root, args.stage + '-' + args.action + '.json', result)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
