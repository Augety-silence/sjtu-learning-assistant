"""在新安装应用的原会话恢复未发起写工具的取消，保留失败与业务记录。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / 'scripts'))
from verify_library_reserve_cancel_macos import PROFILE, verified_application
from verify_library_same_session_macos import read_persisted_task, save
from sjtu_learning_assistant.campus_web_automation import CampusWebClient


def verify_no_cancel_write(snapshot: dict, previous: dict, target: dict) -> None:
    task = snapshot.get('task') or {}
    events = snapshot.get('events')
    if (snapshot.get('events_complete') is not True or type(events) is not list or not events
            or task.get('id') != previous.get('task_id') or task.get('status') != 'failed'
            or not task.get('finished_at')
            or [row.get('sequence') for row in events] != list(range(1, len(events) + 1))
            or events[-1].get('kind') != 'failed'):
        raise RuntimeError('原取消缺少完整、已结束的失败记录，未重发。')
    bindings = [row.get('payload') or {} for row in events if row.get('kind') == 'chat_binding']
    user = snapshot.get('user') or {}
    if (len(bindings) != 1 or bindings[0].get('session_id') != previous.get('session_id')
            or user.get('role') != 'user' or type(user.get('content')) is not str
            or '请取消' not in user['content']
            or not all(str(target[key]) in user['content']
                       for key in ('date', 'start', 'end', 'seat', 'booking_id'))):
        raise RuntimeError('原取消不属于同会话准确用户指令。')

    def wrote(value):
        if type(value) is list:
            return any(wrote(row) for row in value)
        if type(value) is not dict:
            return False
        names = [value.get(key) for key in ('name', 'tool_name', 'action', 'operation')]
        if any(type(name) is str and (name.startswith('propose_')
                or name in {'library_cancel', 'library_reserve', 'cancel', 'end_early', 'reserve'}) for name in names):
            return True
        return (value.get('submitted') is True or value.get('cancelled') is True
                or value.get('reserved') is True or any(wrote(row) for row in value.values()))

    if wrote(events) or wrote(task.get('result')):
        raise RuntimeError('原取消已有写入或写工具证据，须回读原请求，禁止重发。')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('resume', 'status', 'confirm', 'cleanup'))
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--attempt', type=int, default=1)
    args = parser.parse_args()
    if args.attempt < 1:
        parser.error('恢复尝试编号必须为正整数。')
    root = args.evidence.resolve()
    if not root.is_relative_to((PROJECT / 'evidence').resolve()) or root.is_symlink():
        parser.error('仅接受项目自身证据目录。')
    app = verified_application(args.candidate)
    location = json.loads((args.candidate / 'location.json').read_text())
    manifest = json.loads((Path(location['evidence']) / 'manifest.json').read_text())
    for name in ('sjtu_learning_assistant/agent_runtime/loop.py',
                 'sjtu_learning_assistant/campus_library_business_execution.py'):
        if hashlib.sha256((PROJECT / name).read_bytes()).hexdigest() != manifest['source_sha256'][name]:
            raise RuntimeError('取消修正不在已安装软件中。')
    client = CampusWebClient(PROFILE)
    attempt = root / ('cancel-rebook-attempt-' + str(args.attempt))
    parent = json.loads((root / 'rebook-start.json').read_text())
    parent_state = json.loads((root / 'rebook-status.json').read_text())
    target = dict(parent_state['target'])
    rows = [row for row in parent_state.get('execution_results', [])
            if row.get('reserved') is True and row.get('submitted') is True and row.get('verified') is True
            and row.get('existing_booking') is not True and row.get('source') == 'library_platform_api'
            and all(row.get(key) == target[field] for key, field in
                    (('date', 'date'), ('start_time', 'start'), ('end_time', 'end'), ('seat', 'seat')))]
    if len(rows) != 1 or not re.fullmatch(r'[0-9]{1,20}', rows[0].get('booking_id', '')):
        raise RuntimeError('没有唯一、已核验的本轮新预约回执。')
    target['booking_id'] = rows[0]['booking_id']
    if args.action == 'resume':
        previous_root = root if args.attempt == 1 else root / ('cancel-rebook-attempt-' + str(args.attempt - 1))
        previous = json.loads((previous_root / 'cancel_rebook-start.json').read_text())
        if previous['session_id'] != parent['session_id']:
            raise RuntimeError('原预约与失败取消不是同一会话。')
        snapshot = read_persisted_task(PROFILE, previous['task_id'])
        verify_no_cancel_write(snapshot, previous, target)
        # 独占留痕先于发起请求；进程中断后只能查询，不自动重复创建任务。
        save(attempt, 'failed-parent-proof.json', snapshot, exclusive=True)
        save(attempt, 'cancel-intent.json', dict(target=target, parent_task_id=parent['task_id'],
             failed_task_id=previous['task_id'], session_id=parent['session_id'], **app), exclusive=True)
        result = client.call('test_ai_library_business_followup',
                             dict(task_id=parent['task_id'], stage='cancel'), 'local-ai-acceptance')
        if result.get('session_id') != parent['session_id']:
            raise RuntimeError('恢复任务没有复用原会话。')
        save(attempt, 'cancel_rebook-start.json', dict(result, **app), exclusive=True)
    else:
        previous = json.loads((attempt / 'cancel_rebook-start.json').read_text())
        if previous['installed_gui_pid'] != app['installed_gui_pid']:
            raise RuntimeError('运行进程已变化，保留任务，不重复发送。')
        result = client.call('test_ai_library_business_' + ('status' if args.action == 'cleanup' else args.action),
                             dict(task_id=previous['task_id']), 'local-ai-acceptance')
        save(attempt, 'cancel_rebook-' + args.action + '.json', result)
        if args.action == 'cleanup':
            if result.get('status') != 'completed' or not any(
                row.get('cancelled') is True and row.get('verified') is True
                and row.get('booking_id') == target['booking_id'] for row in result.get('execution_results', [])):
                raise RuntimeError('最后取消尚未核验，不归档标记。')
            marker = PROFILE / 'campus-ai-library-business.json'
            expected = dict(parent_state['target'])
            if marker.is_symlink() or json.loads(marker.read_text()) != expected:
                raise RuntimeError('原业务标记已变化，不改其他任务。')
            marker.rename(root / 'closed-marker.json')
            result['marker_archived'] = True
            save(root, 'final-cancel-status.json', result, exclusive=True)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
