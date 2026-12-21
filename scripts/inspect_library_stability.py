"""只读检查普通 AI 测试任务及官网预约；原始回执私有保存，不发送业务写操作。"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant.campus_web_automation import CampusWebClient


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def task_summary(value):
    task = value.get('task') or {}
    chat = (task.get('result') or {}).get('chat_result') or {}
    trace = chat.get('trace') or {}
    runs = trace.get('tool_runs') or []
    fields = ('status', 'booking_id', 'verified', 'reserved', 'cancelled', 'submitted',
              'existing_booking', 'business_status', 'ended', 'absence_verified',
              'complete_verified', 'cancellation_mode', 'message', 'category')
    return dict(status=task.get('status'), task_id=task.get('id'),
                trace_id=trace.get('id'), duration_ms=trace.get('duration_ms'),
                steps=trace.get('steps'), reply=(chat.get('assistant_message') or {}).get('content'),
                tools=[dict(name=run.get('tool_name'), status=run.get('status'),
                            result={key: (run.get('result_summary') or {}).get(key)
                                    for key in fields if key in (run.get('result_summary') or {})})
                       for run in runs])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--session-id', required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--stage')
    parser.add_argument('--protected-id', required=True)
    parser.add_argument('--date', required=True)
    parser.add_argument('--seat', required=True)
    parser.add_argument('--start', required=True)
    parser.add_argument('--end', required=True)
    parser.add_argument('--poll', action='store_true')
    parser.add_argument('--query', action='store_true')
    args = parser.parse_args()
    client = CampusWebClient(args.profile)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    report = {}
    if args.stage:
        if '/' in args.stage or args.stage in {'.', '..'}:
            parser.error('stage 必须是单个目录名')
        folder = args.evidence / args.stage
        results = sorted(folder.glob('*-result.json'))
        if not results:
            raise RuntimeError('缺少原请求结果；只读核对原会话，不得重发写请求。')
        value = json.loads(results[-1].read_text())
        task = value.get('task') or {}
        identity = task.get('id') or value.get('task_id')
        if args.poll:
            if not identity:
                raise RuntimeError('原任务编号未知；只读恢复原会话，不发送新请求。')
            value = client.call('assistant_task_status', dict(task_id=identity, after_sequence=0), args.session_id)
            save(folder / (stamp + '-result.json'), value)
        report['task'] = task_summary(value)
    if args.query:
        value = client.call('library_query', dict(action='bookings', date=args.date), args.session_id)
        save(args.evidence / 'independent' / (stamp + '-bookings.json'), value)
        if (value.get('source') != 'library_platform_api' or value.get('has_more') is not False
                or any(value.get(key) is not True for key in ('verified', 'auth_verified', 'complete_verified'))
                or type(value.get('items')) is not list):
            raise RuntimeError('官网身份或完整分页未核实；停止后续写回合。')
        items = value['items']
        protected = [row for row in items if row.get('booking_id') == args.protected_id]
        if len(protected) != 1 or protected[0].get('ended') is not False:
            raise RuntimeError('保护预约缺失、已结束或不唯一；停止后续写回合。')
        preserved = protected[0]
        if (preserved.get('date') != args.date or preserved.get('seat') != args.seat
                or preserved.get('start_time') != '20:44' or preserved.get('end_time') != '23:30'):
            raise RuntimeError('保护预约目标发生变化；停止后续写回合。')
        fields = ('booking_id', 'date', 'start_time', 'end_time', 'seat', 'business_status',
                  'ended', 'actual_end_time', 'cancellable', 'endable')
        report['bookings'] = dict(verified=True, auth_verified=True, complete_verified=True,
            has_more=False, queried_at=value.get('queried_at'),
            preserved={key: preserved.get(key) for key in fields},
            test_records=[{key: row.get(key) for key in fields} for row in items
                          if row.get('seat') == args.seat and row.get('date') == args.date
                          and row.get('start_time') == args.start and row.get('end_time') == args.end],
            other_active=[{key: row.get(key) for key in fields} for row in items
                          if row.get('booking_id') != args.protected_id and row.get('ended') is False
                          and not (row.get('seat') == args.seat and row.get('start_time') == args.start
                                   and row.get('end_time') == args.end)])
    save(args.evidence / 'reports' / (stamp + '-summary.json'), report)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
