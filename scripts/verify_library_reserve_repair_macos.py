"""通过已安装软件自身 AI 核对固定续约目标，保留原未知写登记，不重发。"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from zoneinfo import ZoneInfo

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
PROFILE = Path.home() / 'Library/Application Support/SJTU Learning Assistant/version-profiles/2.1'
APP = Path('/Applications/SJTU Learning Assistant.app')
TARGET = dict(date='2026-12-20', start_time='21:00', end_time='22:30',
              seat='LB2-M-001', seat_id='3494', area_id='36')
EVIDENCE = PROJECT / 'evidence/library-reserve-repair-20261220'


def save(name, value):
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE / name
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    path.chmod(0o600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'status', 'reconcile', 'open', 'cleanup'))
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--original-session-id')
    args = parser.parse_args()
    from sjtu_learning_assistant.campus_library import LibraryService
    from sjtu_learning_assistant.campus_web_automation import CampusWebClient
    location = json.loads((args.candidate / 'location.json').read_text())
    proof = json.loads((Path(location['evidence']) / 'manifest.json').read_text())
    installation = json.loads((Path(location['evidence']) / 'installation.json').read_text())
    if not all(proof.get(k) is True for k in ('gates_passed', 'build_passed', 'native_passed')):
        raise RuntimeError('本轮候选必要门禁未全部通过。')
    binary = APP / 'Contents/MacOS/SJTU Learning Assistant'
    if (installation.get('installed') is not True or
            hashlib.sha256(binary.read_bytes()).hexdigest() != proof['executable_sha256']):
        raise RuntimeError('当前安装软件与本轮确切候选不一致。')
    for name in ('sjtu_learning_assistant/campus_library.py',
                 'sjtu_learning_assistant/campus_library_transport.js',
                 'sjtu_learning_assistant/campus_web_automation.py',
                 'sjtu_learning_assistant/agent_runtime/loop.py',
                 'dashboard-web/src/components/AIChatView.tsx',
                 'dashboard-web/src/components/AIChatOperationReceipts.tsx'):
        if hashlib.sha256((PROJECT / name).read_bytes()).hexdigest() != proof['source_sha256'][name]:
            raise RuntimeError('生产源码与验收候选不一致。')
    pids = []
    for line in subprocess.check_output(('/bin/ps', '-axo', 'pid=,command='), text=True).splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[1] == str(binary):
            pids.append(int(parts[0]))
    if len(pids) != 1:
        raise RuntimeError('需要唯一正在运行的已安装 GUI。')
    client = CampusWebClient(PROFILE)
    marker = PROFILE / 'campus-ai-library-business.json'
    target = dict(scenario='library_today_query', date=TARGET['date'], start=TARGET['start_time'],
                  end=TARGET['end_time'], seat=TARGET['seat'], area='B200-中区（M）')
    marker_text = json.dumps(target, ensure_ascii=False)
    start_path = EVIDENCE / 'installed-ai-start.json'
    if args.action == 'start':
        if start_path.exists() or (EVIDENCE / 'installed-ai-start-intent.json').exists():
            raise RuntimeError('本轮已启动，请读取原任务，禁止重复启动模型。')
        if datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat() != TARGET['date']:
            raise RuntimeError('固定真实业务日期已变化，不替换目标。')
        availability = client.call('library_query', dict(action='availability', **TARGET),
                                   'library-repair-precheck-20261220')
        rows = [r for r in availability.get('items', [])
                if all(r.get(k) == TARGET[k] for k in ('seat', 'seat_id', 'area_id'))]
        if availability.get('verified') is not True or len(rows) != 1:
            raise RuntimeError('原账户和准确座位尚未核验。')
        owner = rows[0].get('owner_fingerprint')
        if not isinstance(owner, str) or len(owner) != 64:
            raise RuntimeError('无法核对原写入账户，本次不启动写能力。')
        scope = LibraryService._scope('default', 'reserve', dict(TARGET, owner_fingerprint=owner))
        with sqlite3.connect('file:' + str(PROFILE / 'library-capabilities/operations.sqlite3') + '?mode=ro', uri=True) as db:
            existing = db.execute('SELECT identity,result FROM operations WHERE scope=?', (scope,)).fetchone()
            before_count = db.execute('SELECT COUNT(*) FROM operations').fetchone()[0]
        if not existing:
            raise RuntimeError('没有原目标持久写登记，禁止创建新请求。')
        if marker.exists() or marker.is_symlink():
            raise RuntimeError('已有验收标记，不覆盖其他任务。')
        descriptor = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'w') as stream:
            stream.write(marker_text)
        save('installed-ai-start-intent.json', dict(target=TARGET, installed_gui_pid=pids[0],
             original_request_id=existing[0], original_scope=scope, before_operations=before_count,
             state='starting', browser_clicks=False))
        # 软件自身 AI 只读查询；原未知写通过明确的默认账户能力核对，禁止模型换账户新写。
        value = client.call('test_ai_library_business_start', dict(), 'local-ai-acceptance')
        value.update(execution='installed_application_ai', installed_gui_pid=pids[0],
                     executable_sha256=proof['executable_sha256'], before_operations=before_count,
                     original_request_id=existing[0], original_scope=scope,
                     target=TARGET, browser_clicks=False, original_write_only_reconciles=True)
        save('installed-ai-start.json', value)
        print(json.dumps(dict(started=True, task_id=value.get('task_id'),
                              session_id=value.get('session_id'), execution=value['execution']), ensure_ascii=False))
        return
    start = json.loads(start_path.read_text())
    if pids[0] != start['installed_gui_pid']:
        raise RuntimeError('原执行进程已变化，保留原任务记录。')
    if marker.is_symlink() or not marker.is_file() or marker.read_text() != marker_text:
        raise RuntimeError('原验收标记已变化，不删除或改写。')
    if args.action == 'cleanup':
        final = json.loads((EVIDENCE / 'installed-ai-status.json').read_text())
        if final.get('status') not in ('completed', 'failed', 'cancelled'):
            raise RuntimeError('原任务仍在执行，不清理标记。')
        marker.unlink()
        print('原任务已结束，已移除本轮准确验收标记；对话和原写登记保留。')
        return
    if args.action == 'reconcile':
        final = json.loads((EVIDENCE / 'installed-ai-status.json').read_text())
        if final.get('status') != 'completed' or not final.get('local_record', {}).get('trace_persisted'):
            raise RuntimeError('先完成已安装软件自身 AI 查询并保留轨迹。')
        if not args.original_session_id:
            raise RuntimeError('必须沿用原预约 AI 会话，不创建假对话或替换目标。')
        with sqlite3.connect('file:' + str(PROFILE / 'data/app.db') + '?mode=ro', uri=True) as db:
            original_traces = db.execute('SELECT tool_runs FROM ai_agent_traces WHERE session_id=?',
                                        (args.original_session_id,)).fetchall()
        if not any(any(r.get('tool_name') == 'propose_campus_library_reserve'
                       for r in json.loads(row[0])) for row in original_traces):
            raise RuntimeError('指定会话不是已有的 AI 预约执行记录。')
        # 请求固定 default 和精确目标；上方已验证其 scope 有原持久登记。
        # LibraryService._write 对这个原登记分支只执行 reconcile，不发送 POST。
        value = client.call('library_reserve', dict(TARGET, profile='default', area=target['area']),
                            args.original_session_id)
        changes = value.get('changes') or {}
        if value.get('status') == 'pending':
            if any(changes.get(label) != TARGET[key] for label, key in
                   (('日期', 'date'), ('开始时间', 'start_time'), ('结束时间', 'end_time'), ('座位', 'seat'))):
                raise RuntimeError('原目标提议发生变化，不执行确认。')
            value = client.act(value['proposal_id'], args.original_session_id, 'apply')
        with sqlite3.connect('file:' + str(PROFILE / 'library-capabilities/operations.sqlite3') + '?mode=ro', uri=True) as db:
            original = db.execute('SELECT identity FROM operations WHERE scope=?', (start['original_scope'],)).fetchone()
            after_count = db.execute('SELECT COUNT(*) FROM operations').fetchone()[0]
        report = dict(execution='installed_application_capability', target=TARGET,
            original_identity_preserved=bool(original and original[0] == start['original_request_id']),
            operations_count_unchanged=after_count == start['before_operations'],
            original_session_id=args.original_session_id, browser_clicks=False,
            result=value)
        save('installed-original-reconciliation.json', report)
        if not report['original_identity_preserved'] or not report['operations_count_unchanged']:
            raise RuntimeError('原未知写登记发生意外变化，不宣称核验通过。')
        print(json.dumps(report, ensure_ascii=False))
        return
    arguments = dict(task_id=start['task_id'])
    if args.action == 'status':
        arguments['after_sequence'] = 0
    value = client.call('test_ai_library_business_' + args.action, arguments, 'local-ai-acceptance')
    if args.action == 'status':
        with sqlite3.connect('file:' + str(PROFILE / 'library-capabilities/operations.sqlite3') + '?mode=ro', uri=True) as db:
            after_count = db.execute('SELECT COUNT(*) FROM operations').fetchone()[0]
            original = db.execute('SELECT identity FROM operations WHERE scope=?', (start['original_scope'],)).fetchone()
        value['original_identity_preserved'] = bool(original and original[0] == start['original_request_id'])
        value['operations_count_unchanged'] = after_count == start['before_operations']
        if not value['original_identity_preserved'] or not value['operations_count_unchanged']:
            save('installed-ai-ledger-failure.json', value)
            raise RuntimeError('原未知写登记发生意外变化，不能宣称通过。')
    save('installed-ai-' + args.action + '.json', value)
    print(json.dumps({k: value.get(k) for k in ('status', 'waiting_confirmation', 'dispatched',
          'original_identity_preserved', 'operations_count_unchanged', 'assistant_reply', 'execution_results')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
