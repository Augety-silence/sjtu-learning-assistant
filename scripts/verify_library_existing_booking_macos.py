"""通过已安装学习助手的真实 AI 核实固定已有预约，保留对话、轨迹和回执。"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from zoneinfo import ZoneInfo

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
PROFILE = Path.home() / 'Library/Application Support/SJTU Learning Assistant/version-profiles/2.1'
EVIDENCE = PROJECT / 'evidence/library-existing-booking-20261220'
TARGET = dict(scenario='library_today_existing', date='2026-12-20', start='21:00', end='22:30',
              booking_id='5048345', seat='LB2-M-001', area='B200-中区（M）', seat_id='3494', area_id='36')
FIELDS = ('date', 'start_time', 'end_time', 'seat', 'area', 'seat_id', 'area_id')
EXACT = dict(date=TARGET['date'], start_time=TARGET['start'], end_time=TARGET['end'],
             **{key: TARGET[key] for key in ('seat', 'area', 'seat_id', 'area_id')})
SOURCE_FILES = ('sjtu_learning_assistant/campus_library_business_execution.py',
                'sjtu_learning_assistant/campus_operation_receipts.py',
                'sjtu_learning_assistant/agent_runtime/facilities_intent.py',
                'sjtu_learning_assistant/agent_runtime/loop.py',
                'sjtu_learning_assistant/agent_runtime/tools.py',
                'sjtu_learning_assistant/campus_library.py',
                'sjtu_learning_assistant/campus_web_automation.py')


def save(name, value, *, exclusive=False):
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(EVIDENCE / name, os.O_WRONLY | os.O_CREAT
                         | (os.O_EXCL if exclusive else os.O_TRUNC)
                         | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(descriptor, 'w') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def verified_existing_record(records):
    """只接受完整官方本人列表中的唯一本轮准确记录。"""
    coverage = records.get('coverage') if type(records) is dict else None
    if (type(records) is not dict or records.get('status') != 'ready'
            or any(records.get(key) is not True for key in ('verified', 'auth_verified', 'complete_verified'))
            or records.get('source') != 'library_platform_api' or records.get('has_more') is not False
            or records.get('date') != TARGET['date'] or type(records.get('items')) is not list
            or type(coverage) is not dict or coverage.get('account_verified') is not True
            or coverage.get('begin_date') != TARGET['date'] or coverage.get('end_date') != TARGET['date']):
        raise RuntimeError('官方本人预约列表尚未完整核实；未提交预约。')
    matches = [row for row in records['items'] if type(row) is dict
               and all(row.get(key) == value for key, value in EXACT.items())]
    if (len(matches) != 1 or matches[0].get('booking_id') != TARGET['booking_id']
            or matches[0].get('business_status') not in {'approved', 'active', 'scheduled'}
            or matches[0].get('ended') is True):
        raise RuntimeError('未核实唯一本人已有预约5048345；未新增或取消预约。')
    return matches[0]


def write_ledger_snapshot():
    """只读计算业务写账摘要，不输出账号、凭据或原始写账。"""
    path = PROFILE / 'library-capabilities/operations.sqlite3'
    if path.is_symlink() or not path.is_file():
        raise RuntimeError('原有业务写账不可读，保留检查点。')
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        result = {}
        for name in ('operations', 'retry_authorizations', 'reserve_retry_attempts',
                     'reserve_rebook_attempts', 'verified_cancel_receipts'):
            if name in tables:
                rows = sorted(json.dumps(list(row), ensure_ascii=False, default=str)
                              for row in db.execute('SELECT * FROM ' + name))
                result[name] = dict(count=len(rows), sha256=hashlib.sha256('\n'.join(rows).encode()).hexdigest())
        return result


def verify_completion(status, before, after, original_ledger):
    verified_existing_record(before)
    verified_existing_record(after)
    local = status.get('local_record') or {}
    if (status.get('status') != 'completed' or status.get('waiting_confirmation') is True
            or local.get('trace_persisted') is not True or local.get('reply_persisted') is not True):
        raise RuntimeError('实际 AI 对话或轨迹尚未完成持久保存。')
    def trusted(row, receipt=False):
        return (type(row) is dict and row.get('existing_booking') is True
                and row.get('status') == 'verified' and row.get('submitted') is False
                and all(row.get(key) is True for key in ('verified', 'reserved', 'auth_verified', 'complete_verified'))
                and row.get('business_status') in {'approved', 'active', 'scheduled'}
                and row.get('source') == ('campus_native' if receipt else 'library_platform_api')
                and row.get('action' if receipt else 'operation') == 'library_reserve'
                and row.get('booking_id') == TARGET['booking_id']
                and all(row.get(key) == value for key, value in EXACT.items() if key != 'area'))
    if (not any(trusted(row) for row in status.get('execution_results', []))
            or not any(trusted(row, True) for row in local.get('receipts', []))):
        raise RuntimeError('未保存可信已有预约回执；不能认定本轮成功。')
    after_ids = {row.get('booking_id'): row for row in after['items'] if type(row) is dict}
    for row in before['items']:
        if type(row) is not dict or not row.get('booking_id'):
            continue
        retained = after_ids.get(row['booking_id'])
        if (retained is None or any(retained.get(key) != row.get(key) for key in FIELDS)
                or (row.get('business_status') != 'cancelled' and retained.get('business_status') == 'cancelled')):
            raise RuntimeError('原有预约列表已变化，保存结果供复核。')
    if write_ledger_snapshot() != original_ledger:
        raise RuntimeError('原有业务写账发生变化，不能通过只读承接验收。')
    return dict(verified=True, existing_booking=True, submitted=False, booking_id=TARGET['booking_id'],
                original_bookings_retained=True, write_ledger_unchanged=True,
                message='已核实已有预约，本轮没有新增预约')


def main():
    from scripts.verify_library_reserve_cancel_macos import verified_application
    from sjtu_learning_assistant.campus_web_automation import CampusWebClient
    from sjtu_learning_assistant.campus_library_business_execution import read_target, MARKER
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'status', 'open', 'cleanup'))
    parser.add_argument('--candidate', type=Path, required=True)
    args = parser.parse_args()
    app = verified_application(args.candidate)
    location = json.loads((args.candidate / 'location.json').read_text())
    manifest = json.loads((Path(location['evidence']) / 'manifest.json').read_text())
    for name in SOURCE_FILES:
        if hashlib.sha256((PROJECT / name).read_bytes()).hexdigest() != manifest['source_sha256'].get(name):
            raise RuntimeError('生产源码与已安装候选不一致。')
    client = CampusWebClient(PROFILE)
    marker = PROFILE / MARKER
    if args.action == 'start':
        if TARGET['date'] != datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat():
            raise RuntimeError('固定已有预约仅限2026-12-20，不替换日期或目标。')
        if marker.exists() or marker.is_symlink() or (EVIDENCE / 'start-intent.json').exists():
            raise RuntimeError('已有持久目标或任务；读取原任务，不重复开始。')
        records = client.call('library_query', dict(action='bookings', date=TARGET['date'], limit=50), 'existing-booking-read')
        verified_existing_record(records)
        ledger = write_ledger_snapshot()
        save('before-bookings.json', records)
        save('before-write-ledger.json', ledger)
        save('start-intent.json', dict(target=TARGET, **app), exclusive=True)
        descriptor = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        with os.fdopen(descriptor, 'w') as stream:
            json.dump(TARGET, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        if read_target(PROFILE) != TARGET:
            raise RuntimeError('固定业务目标无效，未启动AI。')
        result = client.call('test_ai_library_business_start', {}, 'local-ai-acceptance')
        save('start.json', dict(result, target=TARGET, **app), exclusive=True)
        print(json.dumps(result, ensure_ascii=False))
        return
    start = json.loads((EVIDENCE / 'start.json').read_text())
    if (start.get('target') != TARGET or read_target(PROFILE) != TARGET
            or app['installed_gui_pid'] != start['installed_gui_pid']):
        raise RuntimeError('原任务进程或固定目标已变化，保留检查点。')
    action = 'status' if args.action == 'cleanup' else args.action
    params = dict(task_id=start['task_id'])
    if action == 'status':
        params['after_sequence'] = 0
    result = client.call('test_ai_library_business_' + action, params, 'local-ai-acceptance')
    save(action + '.json', result)
    if args.action == 'cleanup':
        if result.get('status') not in ('completed', 'failed', 'cancelled'):
            raise RuntimeError('原任务尚未结束，不移除目标。')
        marker.unlink()
        print('固定目标已清理；全部对话、轨迹、原有预约和操作账仍保留。')
        return
    if action == 'status' and result.get('status') == 'completed':
        after = client.call('library_query', dict(action='bookings', date=TARGET['date'], limit=50), 'existing-booking-read')
        save('after-bookings.json', after)
        verified = verify_completion(result, json.loads((EVIDENCE / 'before-bookings.json').read_text()),
                                     after, json.loads((EVIDENCE / 'before-write-ledger.json').read_text()))
        save('verification.json', verified)
    print(json.dumps({key: result.get(key) for key in ('task_id', 'session_id', 'status', 'waiting_confirmation',
                    'assistant_reply', 'execution_results', 'local_record')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
