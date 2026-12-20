"""在已安装软件中用真实 AI 预约、取消固定测试座位，断点恢复只读取原任务。"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import sqlite3
from zoneinfo import ZoneInfo

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
PROFILE = Path.home() / 'Library/Application Support/SJTU Learning Assistant/version-profiles/2.1'
EVIDENCE = PROJECT / 'evidence/library-natural-language-roundtrip-20261220'
TARGET = dict(date='2026-12-20', start_time='21:00', end_time='22:30',
              seat='LB2-M-001', seat_id='3494', area_id='36', area='B200-中区（M）')
ORIGINAL = 'ee3acab5a8e349bbb6fc93dc1e6dcece'
AUTHORIZATION = 'library-user-retry-20261220-1719'


def previous_attempt_finished(db, prior):
    """连续实测仅承接明确失败，或已核验成功并已核验取消的同一目标。"""
    if not prior:
        return False
    result, command = json.loads(prior[0]), json.loads(prior[1])
    keys = ('date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id')
    if not all(command.get(key) == TARGET[key] for key in keys):
        return False
    if result.get('status') == 'failed':
        return result.get('rejection_verified') is True or result.get('submitted') is False
    if (result.get('status') != 'verified' or result.get('verified') is not True
            or result.get('reserved') is not True or not result.get('booking_id')
            or not command.get('owner_fingerprint')):
        return False
    for raw_command, raw_result in db.execute('SELECT command,result FROM operations '
                                             'WHERE command IS NOT NULL AND result IS NOT NULL'):
        try:
            cancelled, target = json.loads(raw_result), json.loads(raw_command)
        except (ValueError, TypeError):
            continue
        if type(cancelled) is not dict or type(target) is not dict:
            continue
        if (cancelled.get('status') == 'verified' and cancelled.get('verified') is True
                and cancelled.get('cancelled') is True
                and cancelled.get('booking_id') == result['booking_id']
                and target.get('booking_id') == result['booking_id']
                and target.get('owner_fingerprint') == command['owner_fingerprint']
                and all(target.get(key) == command[key] for key in keys)):
            return True
    return False


def save(name, value, *, exclusive=False):
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE / name
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | (os.O_EXCL if exclusive else os.O_TRUNC), 0o600)
    with os.fdopen(descriptor, 'w') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def new_booking_from_results(records, executions):
    """只选择本轮实际新建并已独立回读的预约，保留同座位历史记录。"""
    keys = ('date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id')
    if (records.get('source') != 'library_platform_api' or records.get('status') != 'ready'
            or records.get('has_more') is not False
            or any(records.get(key) is not True for key in ('verified', 'auth_verified', 'complete_verified'))):
        raise RuntimeError('本人预约查询尚未完整核实，不能取消。')
    identities = {row.get('booking_id') for row in executions if type(row) is dict
                  and row.get('verified') is True and row.get('reserved') is True
                  and row.get('submitted') is True and row.get('existing_booking') is not True
                  and all(row.get(key) == TARGET[key] for key in keys)}
    identities.discard(None)
    matches = [row for row in records.get('items', []) if type(row) is dict
               and row.get('booking_id') in identities
               and row.get('business_status') in {'approved', 'active', 'scheduled'}
               and all(row.get(key) == TARGET[key] for key in keys)]
    if len(matches) != 1:
        raise RuntimeError('尚未核实本轮新建目标，不能取消其他预约。')
    return matches[0]


def verified_application(candidate):
    location = json.loads((candidate / 'location.json').read_text())
    evidence = Path(location['evidence'])
    manifest = json.loads((evidence / 'manifest.json').read_text())
    installation = json.loads((evidence / 'installation.json').read_text())
    if not all(manifest.get(key) is True for key in ('gates_passed', 'build_passed', 'native_passed')):
        raise RuntimeError('候选尚未完成原生验证。')
    executable = Path('/Applications/SJTU Learning Assistant.app/Contents/MacOS/SJTU Learning Assistant')
    if installation.get('installed') is not True or hashlib.sha256(executable.read_bytes()).hexdigest() != manifest['executable_sha256']:
        raise RuntimeError('已安装软件与本次候选不一致。')
    for name in ('sjtu_learning_assistant/campus_library.py', 'sjtu_learning_assistant/campus_library_transport.js',
                 'sjtu_learning_assistant/campus_web_automation.py', 'sjtu_learning_assistant/campus_library_business_execution.py',
                 'sjtu_learning_assistant/campus_web_macos.py', 'sjtu_learning_assistant/campus_web_windows.py'):
        if hashlib.sha256((PROJECT / name).read_bytes()).hexdigest() != manifest['source_sha256'][name]:
            raise RuntimeError('当前项目与已安装能力不一致。')
    pids = []
    for line in subprocess.check_output(('/bin/ps', '-axo', 'pid=,command='), text=True).splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[1] == str(executable):
            pids.append(int(parts[0]))
    if len(pids) != 1:
        raise RuntimeError('需要唯一正在运行的已安装应用。')
    return dict(installed_gui_pid=pids[0], executable_sha256=manifest['executable_sha256'])


def main():
    global EVIDENCE, TARGET
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('reserve', 'status', 'confirm', 'open', 'cancel', 'cleanup'))
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--stage', choices=('reserve', 'cancel'), default='reserve')
    parser.add_argument('--iteration', type=int, default=1)
    parser.add_argument('--ordinary', action='store_true', help='使用普通预约能力，不登记测试重试授权')
    parser.add_argument('--start-time', choices=('21:00', '21:15', '21:30'), default='21:00',
                        help='本轮普通测试在用户今晚时间范围内的起始时间')
    args = parser.parse_args()
    if args.start_time != '21:00' and not args.ordinary:
        parser.error('原授权重试的目标不能改变，新的时段仅用于普通预约验收。')
    TARGET = dict(TARGET, start_time=args.start_time)
    if args.iteration < 1:
        parser.error('迭代编号须为正整数。')
    if args.iteration > 1:
        EVIDENCE = EVIDENCE / ('iteration-' + str(args.iteration))
    from sjtu_learning_assistant.campus_web_automation import CampusWebClient
    application = verified_application(args.candidate)
    client = CampusWebClient(PROFILE)
    marker = PROFILE / 'campus-ai-library-business.json'
    if args.action in ('reserve', 'cancel'):
        stage = args.action
        if datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat() != TARGET['date']:
            raise RuntimeError('固定测试日期已变化，不替换用户目标。')
        if (EVIDENCE / (stage + '-start-intent.json')).exists():
            raise RuntimeError('本阶段已经开始；仅读取原任务，不再次启动预约或取消。')
        target = dict(scenario='library_today_' + stage, date=TARGET['date'], start=TARGET['start_time'],
                      end=TARGET['end_time'], seat=TARGET['seat'], area=TARGET['area'],
                      seat_id=TARGET['seat_id'], area_id=TARGET['area_id'])
        if stage == 'reserve':
            if marker.exists() or marker.is_symlink():
                raise RuntimeError('已有业务目标，保留原任务不覆盖。')
            if args.iteration > 1 and not args.ordinary:
                ledger = PROFILE / 'library-capabilities/operations.sqlite3'
                with sqlite3.connect(ledger.as_uri() + '?mode=ro', uri=True) as db:
                    prior = db.execute('SELECT result,command FROM reserve_retry_attempts '
                        'WHERE original_identity=? ORDER BY updated_at DESC,rowid DESC LIMIT 1', (ORIGINAL,)).fetchone()
                    finished = previous_attempt_finished(db, prior)
                if not finished:
                    raise RuntimeError('上一尝试未确认失败，或成功预约尚未核验取消；保持只读核对。')
            if not args.ordinary:
                reference = AUTHORIZATION if args.iteration == 1 else AUTHORIZATION + '.iteration-' + str(args.iteration)
                target.update(original_request_id=ORIGINAL, authorization_ref=reference)
        else:
            final = json.loads((EVIDENCE / 'reserve-status.json').read_text())
            local = final.get('local_record', {})
            if final.get('status') not in ('completed', 'failed') or not any(
                    row.get('action') == 'library_reserve' and row.get('verified') is True
                    for row in local.get('receipts', [])):
                raise RuntimeError('先取得本轮真实预约执行回执；模型回复失败不替代业务结果。')
            records = client.call('library_query', dict(action='bookings', date=TARGET['date'], limit=50), final['session_id'])
            selected = new_booking_from_results(records, final.get('execution_results', []))
            target['booking_id'] = selected['booking_id']
            save('before-cancel-bookings.json', records)
            previous = json.loads((EVIDENCE / 'reserve-start-intent.json').read_text())['marker']
            if marker.is_symlink() or not marker.is_file() or json.loads(marker.read_text()) != previous:
                raise RuntimeError('原业务标记已变化，不覆盖其他目标。')
            marker.unlink()
        save(stage + '-start-intent.json', dict(marker=target, **application), exclusive=True)
        descriptor = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'w') as stream:
            json.dump(target, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        result = client.call('test_ai_library_business_start', dict(), 'local-ai-acceptance')
        result.update(application, target=TARGET, browser_clicks=False, execution='installed_application_ai')
        save(stage + '-start.json', result, exclusive=True)
        print(json.dumps(dict(stage=stage, **result), ensure_ascii=False))
        return
    start = json.loads((EVIDENCE / (args.stage + '-start.json')).read_text())
    if start['installed_gui_pid'] != application['installed_gui_pid']:
        raise RuntimeError('原进程已变化；保存了对话和检查点，不创建新写任务。')
    expected = json.loads((EVIDENCE / (args.stage + '-start-intent.json')).read_text())['marker']
    if marker.is_symlink() or not marker.is_file() or json.loads(marker.read_text()) != expected:
        raise RuntimeError('原目标标记已变化。')
    if args.action == 'cleanup':
        final = json.loads((EVIDENCE / (args.stage + '-status.json')).read_text())
        if final.get('status') not in ('completed', 'failed', 'cancelled'):
            raise RuntimeError('原 AI 任务未结束，保留标记。')
        marker.unlink()
        print('已清理本次业务标记，原预约和取消对话、能力检查点与回执保留。')
        return
    arguments = dict(task_id=start['task_id'])
    if args.action == 'status':
        arguments['after_sequence'] = 0
    result = client.call('test_ai_library_business_' + args.action, arguments, 'local-ai-acceptance')
    save(args.stage + '-' + args.action + '.json', result)
    if args.action == 'status':
        print(json.dumps({key: result.get(key) for key in ('task_id', 'session_id', 'status', 'waiting_confirmation',
                         'assistant_reply', 'execution_results', 'local_record')}, ensure_ascii=False))
    else:
        print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
