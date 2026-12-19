"""固定只读验收：由产品自身 AI 查询，不改变生产网页登录或权限。"""
from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path
import re
import threading

from .campus_web import CampusWebError
from .campus_library_business_execution import OPERATIONS as BUSINESS_OPERATIONS, CampusLibraryBusinessExecution

OPERATIONS = frozenset({'test_ai_library_start', 'test_ai_library_status', 'test_ai_library_open'}) | BUSINESS_OPERATIONS
SCOPE = 'local-ai-acceptance'
FIELDS = frozenset({'scenario', 'date', 'start', 'end', 'seat', 'booking_id'})


def build_prompt(target):
    return (f"请通过学习助手核实我的图书馆预约：{target['date']} {target['start']}–{target['end']}，"
        f"{target['seat']}，编号{target['booking_id']}。本次仅核验取消结果，只查询和回读，"
        '绝不创建、修改或取消任何预约。先核对整体网页登录情况，再使用campus_library_query'
        '查询图书馆座位系统（library_seat）的本人预约接口，核实该编号是否还存在。'
        f"查询必须传action=bookings、date={target['date']}、booking_id={target['booking_id']}，不要省略目标筛选。"
        '禁止网页点击、填写、DOM读取或菜单定位。没有登录时只打开官网恢复登录，之后回到能力接口查询。'
        '必须核实本人身份、日期范围和分页完整性。如果已不存在，明确说明；'
        '如果查询范围不足或未登录，说明实际限制，不能推测取消成功。'
        '请依据本次真实查询结果回答，并保留本地对话和执行记录。'
        '最终答复用两句话说明核验结果及本次没有提交写请求，不列出其他预约。')


def _unique_object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('重复字段')
    return value


def read_target(root):
    path = Path(root) / 'campus-ai-local-verification.json'
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 512:
            return None
        target = json.loads(path.read_text(), object_pairs_hook=_unique_object)
        if (type(target) is not dict or set(target) != FIELDS
                or any(type(value) is not str for value in target.values())
                or target['scenario'] != 'library_cancel_recheck'
                or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', target['date'])
                or any(not re.fullmatch(r'[0-9]{2}:[0-9]{2}', target[key]) for key in ('start', 'end'))
                or not re.fullmatch(r'[A-Za-z][A-Za-z0-9]{0,15}(?:-[A-Za-z0-9]{1,16}){1,5}', target['seat'])
                or len(target['seat']) > 64
                or not re.fullmatch(r'[1-9][0-9]{0,15}', target['booking_id'])):
            return None
        date.fromisoformat(target['date'])
        if time.fromisoformat(target['start']) >= time.fromisoformat(target['end']):
            return None
        return target
    except (OSError, ValueError):
        return None


def enabled(root):
    from .campus_library_business_execution import read_target as read_business_target
    return read_target(root) is not None or read_business_target(root) is not None


def safe_text(value, limit=1600):
    from .agent_runtime.tools import _redact_body
    from .diagnostic_bundle import sanitize_text
    return sanitize_text(_redact_body(str(value or ''), limit)[0], limit=limit)


def tool_summary(row):
    result = row.get('result_summary') or {}
    return dict(name=safe_text(row.get('tool_name') or row.get('name'), 80),
                status=safe_text(row.get('status'), 40),
                **{key: safe_text(row[key], 128) for key in ('call_id', 'started_at', 'created_at', 'finished_at')
                   if type(row.get(key)) is str},
                result={key: safe_text(result[key], 80) if type(result[key]) is str else result[key]
                        for key in ('status', 'business_status', 'category', 'verified', 'count', 'saved', 'published',
                                    'reserved', 'cancelled', 'submitted', 'complete_verified', 'absence_verified', 'booking_id', 'source')
                        if type(result.get(key)) in (str, bool, int)})


class CampusLibraryAIVerification:
    def __init__(self, root, bridge):
        self.root, self.bridge = root, bridge
        self.tasks = {}
        self.targets = {}
        self.lock = threading.RLock()
        self.business = CampusLibraryBusinessExecution(root, bridge)

    def __call__(self, operation, arguments, scope):
        if operation in BUSINESS_OPERATIONS:
            return self.business(operation, arguments, scope)
        target = read_target(self.root)
        if target is None or scope != SCOPE or operation not in OPERATIONS:
            raise CampusWebError('本机图书馆 AI 只读验收未启用。')
        if type(arguments) is not dict:
            raise CampusWebError('验收参数无效。')
        with self.lock:
            if operation == 'test_ai_library_start':
                if arguments:
                    raise CampusWebError('固定只读验收不接受正文或其他参数。')
                for identity in self.tasks:
                    status = self.bridge._service.ai_task_status(identity)['task']['status']
                    if status not in {'completed', 'failed', 'cancelled'}:
                        raise CampusWebError('已有图书馆 AI 验收任务正在执行。')
                options = dict(model='auto', thinking_depth='standard', preset_id='general')
                session = self.bridge._ai_chat_new(options)
                value = self.bridge._ai_chat_stream_start(dict(options, session_id=session['id'], content=build_prompt(target)))
                identity = value['task']['id']
                self.tasks[identity] = session['id']
                self.targets[identity] = target
                return dict(task_id=identity, session_id=session['id'], started=True,
                            runtime='project_application_ai', read_only_scenario=True)
            allowed = {'task_id', 'after_sequence'} if operation == 'test_ai_library_status' else {'task_id'}
            identity = arguments.get('task_id')
            if (set(arguments) - allowed or type(identity) is not str or identity not in self.tasks):
                raise CampusWebError('不是本轮图书馆 AI 验收任务。')
            after = arguments.get('after_sequence', 0)
            if type(after) is not int or after < 0:
                raise CampusWebError('验收事件游标无效。')
            if operation == 'test_ai_library_open':
                return self._open(identity)
            return self._status(identity, after)

    def _status(self, identity, after):
        session_id = self.tasks[identity]
        value = self.bridge._service.ai_task_status(identity, after_sequence=after)
        task = value['task']
        session = self.bridge._service.ai_chat_session(session_id)
        if session.get('id') != session_id:
            raise CampusWebError('验收对话已经变化。')
        chat = (task.get('result') or {}).get('chat_result') or {}
        trace_id = (chat.get('trace') or {}).get('id')
        trace = next((row for row in session.get('traces', []) if trace_id and row.get('id') == trace_id), None)
        replies = [row for row in session.get('messages', [])
                   if row.get('role') == 'assistant' and trace_id and row.get('trace_id') == trace_id]
        status = task.get('status')
        if status not in {'pending', 'queued', 'running', 'completed', 'failed', 'cancelled'}:
            status = 'unknown'
        tools = [dict(tool_summary(event.get('payload') or {}), sequence=event.get('sequence'),
                      created_at=safe_text(event.get('created_at'), 80))
                 for event in value.get('events', []) if event.get('kind') == 'tool']
        runs = trace.get('tool_runs', []) if trace else []
        verified_query = any(row.get('tool_name') == 'campus_library_query'
            and row.get('status') == 'ok'
            and row.get('result_summary', {}).get('verified') is True
            and row['result_summary'].get('complete_verified') is True
            and row['result_summary'].get('booking_id') == self.targets[identity]['booking_id']
            for row in runs)
        forbidden = any(row.get('tool_name') in {'campus_web_read', 'campus_web_navigate',
            'propose_campus_web_action', 'propose_campus_library_reserve', 'propose_campus_library_cancel'} for row in runs)
        return dict(task_id=identity, session_id=session_id, status=status,
                    completed=status == 'completed' and bool(trace and trace.get('status') == 'completed'
                        and replies and verified_query and not forbidden),
                    next_sequence=value.get('next_sequence', after), tools=tools,
                    assistant_reply=safe_text(replies[-1].get('content')) if replies else '',
                    model=safe_text(replies[-1].get('model'), 80) if replies else safe_text(task.get('model'), 80),
                    ui=self._ui_status(session_id, session.get('title'), self.targets[identity]['booking_id']),
                    local_record=dict(message_count=len(session.get('messages', [])),
                        trace_persisted=bool(trace), reply_persisted=bool(replies),
                        trace_id=trace_id if trace else None,
                        trace_status=safe_text(trace.get('status'), 40) if trace else None,
                        created_at=safe_text(trace.get('created_at'), 80) if trace else None,
                        operation_receipt_count=len(session.get('operation_receipts', [])),
                        receipts=[{key: row[key] for key in ('action', 'status', 'verified', 'booking_id', 'date',
                            'start_time', 'end_time', 'seat', 'complete_verified', 'absence_verified', 'created_at')
                            if type(row.get(key)) in (str, bool, int)}
                            for row in session.get('operation_receipts', [])],
                        tool_runs=[tool_summary(row) for row in trace.get('tool_runs', [])] if trace else []))

    def _open(self, identity):
        evaluate = getattr(self.bridge, '_campus_ui_evaluate', None)
        if evaluate is None:
            raise CampusWebError('学习助手主界面未就绪。')
        session = json.dumps(self.tasks[identity])
        script = ("(()=>{const id=" + session + ";localStorage.setItem('ai-chat-pending-session',id);"
                  "localStorage.setItem('ai-chat-last-active',id);localStorage.setItem('sjtu.ai.activity-open','true');location.hash='/overview';"
                  "setTimeout(()=>{location.hash='/ai-chat'},150);"
                  "return {dispatched:true}})()")
        result = evaluate(script)
        if type(result) is not dict or result.get('dispatched') is not True:
            raise CampusWebError('未确认学习助手打开验收对话。')
        return dict(task_id=identity, session_id=self.tasks[identity], dispatched=True,
                    ui=self._ui_status(self.tasks[identity],
                        self.bridge._service.ai_chat_session(self.tasks[identity]).get('title'),
                        self.targets[identity]['booking_id']))

    def _ui_status(self, session_id, title, booking_id):
        evaluate = getattr(self.bridge, '_campus_ui_evaluate', None)
        if evaluate is None:
            return {'ready': False}
        result = evaluate("(()=>{const c=document.querySelector('.ai-conversation');"
            "const h=c?.querySelector('.ai-conversation-heading strong');"
            "const p=document.querySelector('#ai-activity-panel');return {conversation:!!c,"
            "activity_visible:!!p&&p.getAttribute('aria-hidden')==='false',"
            "selected_session:!!c&&h?.textContent===" + json.dumps(title or '') +
            "&&c.innerText.includes(" + json.dumps(booking_id) + ")&&localStorage.getItem('ai-chat-last-active')===" +
            json.dumps(session_id) + "}})()")
        return result if type(result) is dict else {'ready': False}
