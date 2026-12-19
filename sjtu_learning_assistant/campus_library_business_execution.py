"""固定本机业务目标，由产品 AI 查询和申请；不更改全局网页登录权限。"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, time
import hashlib
import json
import math
import os
from pathlib import Path
import re
import threading
import uuid

from .campus_web import CampusWebError

OPERATIONS = frozenset({'test_ai_library_business_start', 'test_ai_library_business_status',
                        'test_ai_library_business_open', 'test_ai_library_business_confirm'})
SCOPE = 'local-ai-acceptance'
MARKER = 'campus-ai-library-business.json'
_LOCK = threading.RLock()
_SESSIONS = {}


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('重复字段')
    return value


def read_target(root):
    path = Path(root) / MARKER
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 768:
            return None
        value = json.loads(path.read_text(), object_pairs_hook=_unique)
        required = {'scenario', 'date', 'start', 'end'}
        if (type(value) is not dict or not required <= set(value)
                or set(value) - required - {'seat', 'area'}
                or any(type(v) is not str for v in value.values())
                or value['scenario'] not in {'library_today_query', 'library_today_reserve'}
                or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value['date'])
                or any(not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value[k]) for k in ('start', 'end'))):
            return None
        date.fromisoformat(value['date'])
        if time.fromisoformat(value['start']) >= time.fromisoformat(value['end']):
            return None
        if 'seat' in value and not re.fullmatch(r'[A-Za-z][A-Za-z0-9]{0,15}(?:-[A-Za-z0-9]{1,16}){1,5}', value['seat']):
            return None
        if 'area' in value and (not value['area'] or len(value['area']) > 100 or any(ord(c) < 32 for c in value['area'])):
            return None
        return value
    except (OSError, ValueError):
        return None


def build_prompt(target):
    output = ('最终只用2–3句回答：实际查到的座位、日期时间、业务状态和预约编号；'
              '如尝试预约，再说明具体不可约规则，以及是否提交、是否改变已有预约。'
              '不展示verified、auth_verified、JSON等技术字段或长表格，调试细节保留本地轨迹。'
              '不得提议更换或延长时段，不询问是否继续或需要进一步处理。')
    text = (f"本次日期统一为北京时间 {target['date']}。请通过学习助手查询我的图书馆座位预约，"
            '使用 campus_library_query，action=bookings，'
            f"date={target['date']}，page=1，limit=50。系统是 library_seat（libseat.sjtu.edu.cn）。"
            '核实本人身份和完整分页，列出当天预约的座位、时间、实际业务状态。'
            '未登录或范围不足必须说明具体限制，不能把读取失败说成暂无预约，不能猜测换号或过期。'
            '禁止网页点击、填写、DOM读取、通用设施查询或取消任何预约。'
            '所有必要只读查询已经授权，不再询问是否继续查询或翻页。'
            '保留本地对话、工具时间和官方查询回执。')
    if target['scenario'] == 'library_today_query':
        return text + '本轮只查询，不创建或修改任何预约。' + output
    text += (f"然后用同一能力 action=availability 查询 {target['date']} {target['start']}–{target['end']} 的可约座位。"
             '起止时间不能延长或替换，不修改已有预约。')
    if target.get('area'):
        text += (f"区域限定为 {target['area']}，availability和预约提议必须明确传area={target['area']}。"
                 '区域直接通过area参数切换，分页只遍历同一区域，不能通过翻页进入另一区域。')
    if target.get('seat'):
        text += f"只允许座位 {target['seat']}，availability和预约提议必须明确传seat={target['seat']}。"
    text += ('只有同一次本人完整查询和可用性核验通过后，才使用 propose_campus_library_reserve '
             '为准确可用座位生成一张预约卡片。用户已明确授权本次时段的一次预约尝试，'
             'full模式执行后独立回读，confirm模式等待这张准确卡片的确认。'
             '不得换座位重复写，不重发未知写请求；失败时明确官网原因。'
             '只有官方回读 verified=true 且 reserved=true 才报告预约成功，待审核须说明未生效。')
    return text + output


def _key(root, scope):
    return str(Path(root).resolve()), scope


def register(root, scope, target):
    with _LOCK:
        key = _key(root, scope)
        if key in _SESSIONS:
            raise CampusWebError('本轮业务会话已登记，不能替换目标。')
        _SESSIONS[key] = dict(target=deepcopy(target), results=[])


def _safe_result(operation, result):
    from .campus_library_ai_verification import safe_text
    keys = {'action', 'status', 'verified', 'auth_verified', 'complete_verified', 'total', 'has_more',
            'page', 'limit', 'source', 'queried_at', 'category', 'message', 'date', 'start_time', 'end_time',
            'reserved', 'cancelled', 'submitted', 'booking_id', 'seat', 'business_status', 'booking_status',
            'status_code', 'created_at'}
    item_keys = {'booking_id', 'date', 'start_time', 'end_time', 'seat', 'area', 'status', 'booking_status',
                 'business_status', 'status_code', 'cancellable', 'available'}
    clean = {k: safe_text(v, 300) if type(v) is str else v for k, v in result.items()
             if k in keys and type(v) in (str, int, bool)}
    clean['operation'] = operation
    def item(row):
        value = {k: safe_text(v, 200) if type(v) is str else v for k, v in row.items()
                 if k in item_keys and type(v) in (str, int, bool)}
        for key in ('min_reservation_minutes', 'max_reservation_minutes'):
            if key in row and (row[key] is None or type(row[key]) in (int, float) and math.isfinite(row[key])):
                value[key] = row[key]
        if 'only_view' in row and (row['only_view'] is None or type(row['only_view']) in (str, bool, int)
                                   or type(row['only_view']) is float and math.isfinite(row['only_view'])):
            value['only_view'] = safe_text(row['only_view'], 100) if type(row['only_view']) is str else row['only_view']
        if type(row.get('availability_reasons')) is list:
            value['availability_reasons'] = [safe_text(reason, 200) for reason in row['availability_reasons'][:64]
                                             if type(reason) is str]
        if type(row.get('open_windows')) is list:
            value['open_windows'] = [{k: safe_text(v, 100) if type(v) is str else v for k, v in window.items()
                                      if k in {'start_time', 'end_time', 'open_limit'}
                                      and (v is None or type(v) in (str, bool, int)
                                           or type(v) is float and math.isfinite(v))}
                                     for window in row['open_windows'][:50] if type(window) is dict]
        return value
    clean['items'] = [item(row) for row in result.get('items', []) if type(row) is dict]
    clean['areas'] = [{k: safe_text(v, 200) for k, v in row.items()
                      if k in {'area_id', 'area', 'campus', 'floor'} and type(v) is str}
                     for row in result.get('areas', []) if type(row) is dict]
    coverage = result.get('coverage') or {}
    clean['coverage'] = {k: v for k, v in coverage.items()
                         if k in {'begin_date', 'end_date', 'account_verified', 'scanned_rows',
                                  'status_mask', 'first_page', 'last_page', 'date', 'area_id'}
                         and type(v) in (str, int, bool)} if type(coverage) is dict else {}
    return clean


def record_result(root, scope, operation, result):
    with _LOCK:
        state = _SESSIONS.get(_key(root, scope))
        if state is not None:
            state['results'].append(_safe_result(operation, result))


def _claim_one_target(root, target, args):
    directory = Path(root) / 'library-capabilities' / 'local-authorizations'
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    if directory.is_symlink() or not directory.resolve().is_relative_to(Path(root).resolve()):
        raise CampusWebError('本次预约授权目录无效。')
    identity = hashlib.sha256(json.dumps({k: target[k] for k in ('date', 'start', 'end')}, sort_keys=True).encode()).hexdigest()
    path = directory / (identity + '.json')
    selected = {k: args[k] for k in ('date', 'start_time', 'end_time', 'seat')}
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    except FileExistsError:
        if path.is_symlink() or path.stat().st_size > 1024:
            raise CampusWebError('本次预约授权记录无效。')
        try:
            prior = json.loads(path.read_text())
        except (OSError, ValueError):
            raise CampusWebError('本次预约尝试结果未知，请回读原目标，不能换座重试。') from None
        if prior != selected:
            raise CampusWebError('本次时段已经尝试准确目标，不允许换座位重复预约。')
        return
    with os.fdopen(fd, 'w') as stream:
        json.dump(selected, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())


def guard(root, scope, operation, args, *, proposal_provider=None):
    """仅约束专属验收会话；普通产品会话保持已有权限契约。"""
    with _LOCK:
        state = _SESSIONS.get(_key(root, scope))
        if state is None:
            return
        target = state['target']
        if operation == 'status' and not args:
            return
        if operation == 'open' and args.get('site') == 'library_seat' and set(args) <= {'site', 'profile', 'mode'}:
            return
        if operation in {'proposal_get', 'proposal_apply', 'proposal_reject'}:
            row = proposal_provider(args.get('proposal_id')) if proposal_provider and set(args) == {'proposal_id'} else None
            if (not row or row.get('scope') != scope or row.get('site') != 'library_seat'
                    or row.get('command', {}).get('operation') != 'library_reserve'
                    or target['scenario'] != 'library_today_reserve'):
                raise CampusWebError('本轮只能确认同一会话准确目标的预约卡片。')
            guard(root, scope, 'library_reserve', row['command'])
            return
        if operation not in {'library_query', 'library_reserve'}:
            raise CampusWebError('本轮只允许座位能力查询和已授权目标预约，不点击网页或取消任何记录。')
        if args.get('date') != target['date']:
            raise CampusWebError('本轮必须查询或预约明确的北京时间日期。')
        if operation == 'library_query' and args.get('action', 'bookings') == 'bookings':
            if set(args) - {'action', 'date', 'profile', 'page', 'limit'}:
                raise CampusWebError('本轮本人预约必须使用完整日期范围，不得额外过滤记录。')
            return
        if args.get('start_time') != target['start'] or args.get('end_time') != target['end']:
            raise CampusWebError('本轮起止时间不能延长或替换。')
        # 明确授权的本机 marker 是范围依据。补齐遗漏参数，不允许替换显式目标；
        # 仅作用于可用性查询和预约，不能把本人完整预约列表过滤成空结果。
        for field in ('area', 'seat'):
            if target.get(field) and field not in args:
                args[field] = target[field]
        if target.get('seat') and args.get('seat') != target['seat']:
            raise CampusWebError('座位超出本轮明确授权。')
        if target.get('area') and args.get('area') != target['area']:
            raise CampusWebError('区域超出本轮明确授权。')
        if operation == 'library_query' and args.get('action') == 'availability':
            return
        if target['scenario'] != 'library_today_reserve':
            raise CampusWebError('只读查询未授权预约。')
        results = state['results']
        complete = any(row.get('action') == 'bookings' and row.get('verified') is True
                       and row.get('auth_verified') is True and row.get('complete_verified') is True
                       and row.get('date') == target['date'] for row in results)
        available = any(row.get('action') == 'availability' and row.get('verified') is True
                        and row.get('auth_verified') is True
                        and any(item.get('available') is True and item.get('seat') == args.get('seat')
                                and item.get('date') == target['date']
                                and item.get('start_time') == target['start']
                                and item.get('end_time') == target['end'] for item in row.get('items', []))
                        for row in results)
        if not complete or not available:
            raise CampusWebError('先核实完整本人预约及准确可用座位，再生成预约卡片。')
        _claim_one_target(root, target, args)


class CampusLibraryBusinessExecution:
    def __init__(self, root, bridge):
        self.root, self.bridge = Path(root), bridge
        self.tasks, self.targets = {}, {}
        self.lock = threading.RLock()

    def __call__(self, operation, arguments, scope):
        target = read_target(self.root)
        if target is None or scope != SCOPE or operation not in OPERATIONS or type(arguments) is not dict:
            raise CampusWebError('本机图书馆固定业务验收未启用。')
        with self.lock:
            if operation == 'test_ai_library_business_start':
                if arguments:
                    raise CampusWebError('固定业务验收不接受任意正文。')
                for identity in self.tasks:
                    if self.bridge._service.ai_task_status(identity)['task']['status'] not in {'completed', 'failed', 'cancelled'}:
                        raise CampusWebError('本次固定验收尚未结束，请查询原任务，不重复创建。')
                options = dict(model='auto', thinking_depth='standard', preset_id='general')
                session = self.bridge._ai_chat_new(options)
                register(self.root, session['id'], target)
                value = self.bridge._ai_chat_stream_start(dict(options, session_id=session['id'], content=build_prompt(target)))
                identity = value['task']['id']
                self.tasks[identity], self.targets[identity] = session['id'], deepcopy(target)
                return dict(task_id=identity, session_id=session['id'], started=True, runtime='project_application_ai')
            allowed = {'task_id', 'after_sequence'} if operation == 'test_ai_library_business_status' else {'task_id'}
            identity = arguments.get('task_id')
            if set(arguments) - allowed or type(identity) is not str or identity not in self.tasks:
                raise CampusWebError('不是本轮固定业务任务。')
            if operation == 'test_ai_library_business_confirm':
                return self._confirm(identity)
            if operation == 'test_ai_library_business_open':
                return self._open(identity)
            after = arguments.get('after_sequence', 0)
            if type(after) is not int or after < 0:
                raise CampusWebError('验收事件游标无效。')
            return self._status(identity, after)

    def _status(self, identity, after):
        from .campus_library_ai_verification import safe_text, tool_summary
        session_id = self.tasks[identity]
        value = self.bridge._service.ai_task_status(identity, after_sequence=after)
        task = value['task']
        session = self.bridge._service.ai_chat_session(session_id)
        if session.get('id') != session_id:
            raise CampusWebError('本轮验收对话已经变化。')
        trace_id = (((task.get('result') or {}).get('chat_result') or {}).get('trace') or {}).get('id')
        trace = next((row for row in session.get('traces', []) if row.get('id') == trace_id), None)
        replies = [row for row in session.get('messages', []) if row.get('role') == 'assistant'
                   and trace_id and row.get('trace_id') == trace_id]
        waiting = getattr(self.bridge._service, '_config_confirmation_waits', {}).get(identity)
        with _LOCK:
            results = deepcopy(_SESSIONS[_key(self.root, session_id)]['results'])
        return dict(task_id=identity, session_id=session_id, status=task.get('status'),
                    next_sequence=value.get('next_sequence', after), target=self.targets[identity],
                    query_results=results, waiting_confirmation=bool(waiting and waiting[0] == session_id),
                    execution_results=[row for row in results if row.get('operation') in {'library_reserve', 'library_cancel'}],
                    proposal_id=waiting[1] if waiting and waiting[0] == session_id else None,
                    assistant_reply=safe_text(replies[-1].get('content'), 4000) if replies else '',
                    tools=[tool_summary(event.get('payload') or {}) for event in value.get('events', []) if event.get('kind') == 'tool'],
                    local_record=dict(message_count=len(session.get('messages', [])), trace_id=trace_id,
                        trace_persisted=bool(trace), reply_persisted=bool(replies),
                        receipts=[_safe_result('receipt', row) for row in session.get('operation_receipts', [])],
                        tool_runs=[tool_summary(row) for row in trace.get('tool_runs', [])] if trace else []))

    def _confirm(self, identity):
        target, session_id = self.targets[identity], self.tasks[identity]
        if target['scenario'] != 'library_today_reserve':
            raise CampusWebError('只读查询没有确认预约权限。')
        waiting = getattr(self.bridge._service, '_config_confirmation_waits', {}).get(identity)
        if not waiting or waiting[0] != session_id:
            raise CampusWebError('原任务尚未等待准确预约卡片，请查询其实际状态。')
        proposal = self.bridge._service.ai_config_change(session_id, waiting[1], 'get')
        changes = proposal.get('changes') or {}
        if (proposal.get('target') != 'campus_web' or proposal.get('status') != 'pending'
                or changes.get('操作') != '预约座位' or changes.get('日期') != target['date']
                or changes.get('开始时间') != target['start'] or changes.get('结束时间') != target['end']
                or not changes.get('座位') or target.get('seat') and changes['座位'] != target['seat']):
            raise CampusWebError('当前卡片超出明确授权，未提交确认。')
        result = self.bridge._ai_chat_steer(dict(session_id=session_id, task_id=identity, content='确认',
                                               request_id='library-confirm-' + uuid.uuid4().hex))
        return dict(task_id=identity, session_id=session_id, proposal_id=waiting[1], confirmation_recorded=True,
                    user_message_id=(result.get('user_message') or {}).get('id'))

    def _open(self, identity):
        evaluate = getattr(self.bridge, '_campus_ui_evaluate', None)
        if evaluate is None:
            raise CampusWebError('主界面未就绪。')
        session_id = json.dumps(self.tasks[identity])
        result = evaluate("(()=>{const id=" + session_id + ";localStorage.setItem('ai-chat-pending-session',id);"
            "localStorage.setItem('ai-chat-last-active',id);location.hash='/overview';"
            "setTimeout(()=>{location.hash='/ai-chat'},150);return {dispatched:true}})()")
        if type(result) is not dict or result.get('dispatched') is not True:
            raise CampusWebError('未确认打开本轮业务对话。')
        return dict(task_id=identity, session_id=self.tasks[identity], dispatched=True)
