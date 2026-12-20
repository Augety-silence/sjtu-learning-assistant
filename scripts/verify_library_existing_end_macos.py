"""以产品 AI 提前结束用户明确指定的本人预约，保留本地断点和其他预约。"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
PROFILE = Path.home() / 'Library/Application Support/SJTU Learning Assistant/version-profiles/2.1'
EVIDENCE = PROJECT / 'evidence/library-existing-end-20261220'


def save(name, value, exclusive=False):
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    p = EVIDENCE / name
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | (os.O_EXCL if exclusive else os.O_TRUNC), 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())


def main():
    from scripts.verify_library_reserve_cancel_macos import verified_application
    from sjtu_learning_assistant.campus_web_automation import CampusWebClient
    from sjtu_learning_assistant.campus_library_business_execution import read_target, MARKER
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'status', 'confirm', 'open', 'cleanup'))
    parser.add_argument('--candidate', type=Path, required=True)
    for name in ('date', 'start-time', 'end-time', 'booking-id', 'seat', 'area', 'seat-id', 'area-id'):
        parser.add_argument('--' + name)
    args = parser.parse_args()
    app = verified_application(args.candidate)
    proof = json.loads((Path(json.loads((args.candidate / 'location.json').read_text())['evidence']) / 'manifest.json').read_text())
    for name in ('sjtu_learning_assistant/campus_library_business_execution.py',
                 'sjtu_learning_assistant/agent_runtime/facilities_intent.py',
                 'sjtu_learning_assistant/agent_runtime/loop.py',
                 'sjtu_learning_assistant/campus_operation_receipts.py'):
        if hashlib.sha256((PROJECT / name).read_bytes()).hexdigest() != proof['source_sha256'][name]:
            raise RuntimeError('生产源码与已安装候选不一致。')
    client = CampusWebClient(PROFILE)
    marker = PROFILE / MARKER
    if args.action == 'start':
        target = dict(scenario='library_today_end', date=args.date, start=args.start_time,
                      end=args.end_time, booking_id=args.booking_id, seat=args.seat,
                      area=args.area, seat_id=args.seat_id, area_id=args.area_id)
        if any(not value for value in target.values()) or args.date != datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat():
            raise RuntimeError('须指定仍有效的当日本人准确预约，不更换目标。')
        if marker.exists() or marker.is_symlink() or (EVIDENCE / 'start-intent.json').exists():
            raise RuntimeError('已有持久目标或任务；读取原任务，不重复开始。')
        records = client.call('library_query', dict(action='bookings', date=args.date, limit=50), 'existing-end-read')
        match = next((r for r in records.get('items', []) if r.get('booking_id') == args.booking_id), None)
        if (records.get('complete_verified') is not True or records.get('auth_verified') is not True
                or not match or match.get('endable') is not True
                or any(match.get(k) != v for k, v in dict(date=args.date, start_time=args.start_time,
                       end_time=args.end_time, seat=args.seat, seat_id=args.seat_id, area_id=args.area_id).items())):
            raise RuntimeError('本人准确预约未通过可提前结束核验；没有提交任何写请求。')
        save('before-bookings.json', records)
        save('start-intent.json', dict(target=target, **app), exclusive=True)
        fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as f:
            json.dump(target, f, ensure_ascii=False)
            f.flush(); os.fsync(f.fileno())
        if read_target(PROFILE) != target:
            raise RuntimeError('固定业务目标无效，未启动 AI。')
        start = client.call('test_ai_library_business_start', dict(), 'local-ai-acceptance')
        save('start.json', dict(start, target=target, **app), exclusive=True)
        print(json.dumps(start, ensure_ascii=False))
        return
    start = json.loads((EVIDENCE / 'start.json').read_text())
    if read_target(PROFILE) != start['target'] or app['installed_gui_pid'] != start['installed_gui_pid']:
        raise RuntimeError('原任务进程或目标已变化，保留检查点不新建写任务。')
    if args.action == 'cleanup':
        status = json.loads((EVIDENCE / 'status.json').read_text())
        if status.get('status') not in ('completed', 'failed', 'cancelled'):
            raise RuntimeError('原任务尚未结束，不移除目标。')
        marker.unlink()
        print('本轮目标已清理；对话、轨迹、操作账与回执均保留。')
        return
    params = dict(task_id=start['task_id'])
    if args.action == 'status':
        params['after_sequence'] = 0
    result = client.call('test_ai_library_business_' + args.action, params, 'local-ai-acceptance')
    save(args.action + '.json', result)
    print(json.dumps({k: result.get(k) for k in ('task_id', 'session_id', 'status', 'waiting_confirmation',
                    'assistant_reply', 'execution_results', 'local_record')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
