"""图书馆参数工作流：宿主核验来源，确定性执行，未知写入只回读。"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import re
import sqlite3

from .campus_library import FIELDS, PREPARED_FIELDS, SOURCE, _arguments
from .campus_web import CampusWebError, validate_profile

TZ = timezone(timedelta(hours=8))
ACTIONS = frozenset({'bookings', 'availability', 'reserve', 'cancel'})
PARAMETERS = frozenset({'date', 'start_time', 'end_time', 'seat', 'area', 'seat_id', 'area_id', 'booking_id', 'booking_state'})


class LibraryParameterError(CampusWebError):
    pass


def error(message, category='needs_input'):
    return LibraryParameterError(message, category=category)


@dataclass(frozen=True)
class LibraryParameterPlan:
    action: str
    profile: str
    parameters: dict
    provenance: dict

    def to_dict(self):
        return dict(action=self.action, profile=self.profile,
                    parameters=dict(self.parameters), provenance=dict(self.provenance))


def resolve_parameters(raw, *, explicit, context=None, verified_receipts=(), preferences=None):
    """explicit/context 必须由宿主从本轮/本会话用户原文抽取；不接收助理猜测。

    raw 是模型候选 JSON，不能自行增加字段或授权。receipt 仅接受真实工具 trace，
    preference 仅接受已核实且仍启用的位置偏好。日期和时段不能从偏好补全。
    """
    if type(raw) is not dict or set(raw) - PARAMETERS - {'action', 'profile'}:
        raise error('图书馆参数包含不支持的字段。', 'invalid_params')
    if type(explicit) is not dict or explicit.get('action') not in ACTIONS:
        raise error('请明确本轮要查询、预约还是取消。')
    action = explicit['action']
    if raw.get('action', action) != action:
        raise error('脚本动作与本轮用户指令不一致。', 'conflict')
    profile = validate_profile(explicit.get('profile', 'default'))
    if raw.get('profile', profile) != profile:
        raise error('脚本账户与当前用户选择不一致。', 'conflict')
    from .agent_runtime.library_followup import receipt_target
    receipts = [target for run in verified_receipts if (target := receipt_target(run))]
    wanted = raw.get('booking_id') or explicit.get('booking_id')
    if wanted:
        receipts = [row for row in receipts if row['booking_id'] == wanted]
    unique = {json.dumps(row, sort_keys=True, ensure_ascii=False): row for row in receipts}
    if len(unique) > 1 and any(key not in explicit and key not in (context or {})
                               for key in ('seat', 'area', 'date')):
        raise error('当前会话有多个真实预约目标，请指定预约号。', 'conflict')
    receipt = next(iter(unique.values()), {}) if len(unique) == 1 else {}
    sources = [('user_explicit', explicit), ('user_context', context or {}),
               ('verified_receipt', receipt), ('verified_preference', preferences or {})]
    resolved, provenance = {}, {}
    for key in PARAMETERS:
        for kind, values in sources:
            if kind == 'verified_preference' and key not in {'seat', 'area'}:
                continue
            if type(values) is dict and values.get(key) not in (None, ''):
                resolved[key], provenance[key] = values[key], kind
                break
        if key in raw and (key not in resolved or raw[key] != resolved[key]):
            raise error(f'参数 {key} 尚未匹配用户原文或真实目标。', 'conflict')
    needed = {'date'} if action == 'bookings' else set() if action == 'cancel' else {
        'date', 'start_time', 'end_time'}
    if action == 'reserve':
        needed |= {'seat', 'area'}
    if needed - set(resolved):
        raise error('请补齐' + '、'.join(sorted(needed - set(resolved))) + '。')
    try:
        if 'booking_state' in resolved and resolved['booking_state'] != 'active':
            raise error('仅支持用户明确给出的生效中预约筛选。', 'invalid_params')
        state_filter = resolved.pop('booking_state', None)
        validated = _arguments('bookings' if action == 'cancel' and not resolved.get('booking_id') else action, resolved)
        if state_filter:
            validated['booking_state'] = state_filter
    except CampusWebError as exc:
        raise error(str(exc), exc.category) from None
    return LibraryParameterPlan(action, profile, validated, provenance)


def _complete_personal(read):
    return (type(read) is dict and read.get('source') == SOURCE
            and read.get('action') == 'bookings'
            and read.get('status') in {'ready', 'verified'}
            and all(read.get(key) is True for key in ('verified', 'auth_verified', 'complete_verified'))
            and read.get('has_more') is False and type(read.get('coverage')) is dict
            and read['coverage'].get('account_verified') is True and type(read.get('items')) is list)


def _cancel_target(plan, read):
    matches = [item for item in read['items'] if type(item) is dict and item.get('ended') is not True
               and item.get('business_status') in {'approved', 'active', 'scheduled'}
               and all(item.get(key) == value for key, value in plan.parameters.items() if key != 'booking_state')
               and (plan.parameters.get('booking_state') != 'active' or item.get('business_status') == 'active')]
    if len(matches) != 1:
        raise error('本人记录没有唯一匹配的预约，请指定预约号；本次未提交。', 'conflict')
    item = matches[0]
    if (not re.fullmatch(r'[0-9]{1,20}', str(item.get('booking_id', '')))
            or any(type(item.get(key)) is not str or not item[key]
                   for key in ('date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id'))):
        raise error('真实预约目标信息不完整，本次未提交。', 'verification')
    if item.get('cancellable') is not True and item.get('endable') is not True:
        raise error('官方未确认该预约可取消或提前结束，本次未提交。', 'conflict')
    return {key: item[key] for key in PARAMETERS - {'booking_state'} if key in item}


def next_step(plan, runs=(), conversation=(), now=None):
    """纯参数脚本规划：只产出现有授权工具调用或短结果，不执行网页请求。"""
    if not isinstance(plan, LibraryParameterPlan):
        raise error('参数须先完成来源解析和校验。', 'invalid_params')
    params = dict(plan.parameters)
    profile = {} if plan.profile == 'default' else {'profile': plan.profile}
    write_name = 'propose_campus_library_' + plan.action
    for run in reversed(runs):
        if type(run) is not dict or run.get('tool_name') != write_name:
            continue
        result = run.get('result_summary') or {}
        if type(result.get('execution')) is dict:
            result = result['execution']
        return dict(phase='completed' if result.get('verified') is True
                    and (result.get('status') or result.get('receipt_status')) == 'verified'
                    and result.get('source') == SOURCE
                    and re.fullmatch(r'[0-9]{1,20}', str(result.get('booking_id', '')))
                    and all(result.get(key) == value for key, value in params.items() if key != 'booking_state')
                    and (result.get('reserved') is True or result.get('cancelled') is True or result.get('ended') is True)
                    else 'awaiting_authorization' if result.get('status') == 'pending' else 'unknown', result=result)
    query_args = dict(action='bookings', **profile,
                      **{key: params[key] for key in ('date', 'booking_id') if key in params})
    queries = []
    full = {message.get('tool_call_id'): message for message in conversation if type(message) is dict
            and message.get('role') == 'tool' and message.get('name') == 'campus_library_query'
            and type(message.get('tool_call_id')) is str}
    requested = {}
    seen_call_ids = set()
    for message in conversation:
        if type(message) is not dict or message.get('role') != 'assistant':
            continue
        for call in message.get('tool_calls') or []:
            if type(call) is not dict or type(call.get('id')) is not str:
                continue
            seen_call_ids.add(call['id'])
            function = call.get('function')
            if type(function) is not dict or function.get('name') != 'campus_library_query':
                continue
            try:
                arguments = json.loads(function['arguments'])
            except (KeyError, TypeError, ValueError):
                continue
            if type(arguments) is dict:
                requested[call['id']] = arguments
    for run in runs:
        if type(run) is not dict or run.get('tool_name') != 'campus_library_query':
            continue
        if type(run.get('call_id')) is not str:
            continue
        arguments = requested.get(run['call_id'])
        if arguments is None:
            if run['call_id'] in seen_call_ids:
                continue
            # 纯脚本调用可提供原始最少参数；Registry 业务摘要不能代替请求。
            minimal = run.get('arguments_summary', {})
            if type(minimal) is not dict or set(minimal) - FIELDS - {'action', 'profile'}:
                continue
            arguments = minimal
        if run.get('status') != 'ok' or run['call_id'] not in full:
            queries.append((arguments, None))
            continue
        try:
            result = json.loads(full[run['call_id']]['content'])
        except (KeyError, TypeError, ValueError):
            queries.append((arguments, None))
            continue
        if type(result) is not dict or result.get('action') != arguments.get('action'):
            queries.append((arguments, None))
            continue
        queries.append((arguments, result))
    def same_arguments(arguments, expected):
        value = dict(arguments)
        if value.get('profile') == 'default' and 'profile' not in expected:
            value.pop('profile')
        return value == expected
    personal = [result for arguments, result in queries if same_arguments(arguments, query_args)]
    if not personal:
        return dict(tool_name='campus_library_query', arguments=query_args, phase='read_personal')
    read = personal[-1]
    if read is None:
        return dict(phase='failed', content='本轮本人预约查询未完成或完整结果不可用，未再次查询或提交。')
    coverage = read.get('coverage') if type(read.get('coverage')) is dict else {}
    if not _complete_personal(read) or 'date' in query_args and (
            read.get('date') != query_args['date']
            or not (type(coverage.get('begin_date')) is str and type(coverage.get('end_date')) is str
                    and coverage['begin_date'] <= query_args['date'] <= coverage['end_date'])):
        return dict(phase='failed', content='本人预约列表尚未完整核验，本次未提交。')
    if plan.action == 'cancel':
        try:
            target = _cancel_target(plan, read)
        except LibraryParameterError as exc:
            return dict(phase='needs_input', category=exc.category, content=str(exc))
        return dict(tool_name=write_name, arguments=dict(target, **profile), phase='submit_once')
    if plan.action == 'bookings':
        return dict(phase='completed', result=read)
    local_now = now or datetime.now(TZ)
    if plan.action == 'reserve' and local_now.astimezone(TZ) >= datetime.fromisoformat(
            params['date'] + 'T' + params['start_time'] + ':00+08:00'):
        return dict(phase='needs_input', content='请求开始时间已到或已过，请明确新时段；未调整原时间。')
    if plan.action == 'reserve':
        active = [item for item in read['items'] if type(item) is dict and item.get('ended') is not True
                  and item.get('date') == params['date']]
        if any(type(item.get(key)) is not str for item in active for key in ('start_time', 'end_time', 'seat')):
            return dict(phase='failed', content='已有预约信息不完整，本次未提交。')
        overlap = [item for item in active if item['start_time'] < params['end_time']
                   and item['end_time'] > params['start_time']]
        covered = [item for item in overlap if item['seat'] == params['seat']
                   and item['start_time'] <= params['start_time'] and item['end_time'] >= params['end_time']
                   and all(item.get(key) == params[key] for key in ('area', 'seat_id', 'area_id') if key in params)]
        if len(overlap) == len(covered) == 1:
            return dict(phase='completed', result=dict(covered[0], existing_booking=True, reserved=True,
                                                       verified=True, status='verified', source=SOURCE))
        if overlap:
            return dict(phase='needs_input', content='已有预约与请求时段重叠，本次未取消或重复预约。')
    availability_args = dict(action='availability', **profile,
                             **{key: value for key, value in params.items() if key in FIELDS})
    available = [result for arguments, result in queries if same_arguments(arguments, availability_args)]
    if not available:
        return dict(tool_name='campus_library_query', arguments=availability_args, phase='read_availability')
    read = available[-1]
    if read is None:
        return dict(phase='failed', content='本轮座位可约性查询未完成或完整结果不可用，未再次查询或提交。')
    if not (type(read) is dict and read.get('source') == SOURCE and read.get('status') == 'ready'
            and read.get('verified') is True and read.get('auth_verified') is True
            and read.get('complete_verified') is True and read.get('has_more') is False):
        return dict(phase='failed', content='座位可约性尚未核验，本次未提交。')
    if plan.action == 'availability':
        return dict(phase='completed', result=read)
    resolution = read.get('area_resolution') or {}
    matches = [item for item in read.get('items', []) if type(item) is dict and item.get('available') is True
               and item.get('seat') == params['seat']
               and all(item.get(key) == params[key] for key in ('seat_id', 'area_id') if key in params)
               and (params.get('area') in (item.get('area'), item.get('area_id'))
                    or type(resolution) is dict and resolution.get('source') == 'official_menu'
                    and resolution.get('verified') is True and resolution.get('requested') == params.get('area')
                    and resolution.get('area') == item.get('area') and resolution.get('area_id') == item.get('area_id'))]
    if len(matches) != 1 or any(type(matches[0].get(key)) is not str or not matches[0][key]
                               for key in ('seat_id', 'area_id', 'area')):
        return dict(phase='needs_input', content='尚未核验唯一可约座位，本次未提交。')
    target = dict(params, **{key: matches[0][key] for key in ('seat', 'seat_id', 'area_id', 'area')})
    return dict(tool_name=write_name, arguments=dict(target, **profile), phase='submit_once')


class LibraryParameterWorkflow:
    """读能力由 LibraryService 提供，写回调必须使用宿主已有授权/提议通道。

    submit(action, profile, prepared, request_id, cancel_check) 返回原能力结果，
    可返回 pending 提议。模型不接收此回调或 authorized 参数。
    """
    def __init__(self, root, library, *, submit=None, now=None):
        directory = Path(root) / 'library-parameter-workflow'
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = directory / 'executions.sqlite3'
        self.library, self.submit = library, submit
        self.now = now or (lambda: datetime.now(TZ))
        with self._db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS executions('
                       'request_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, '
                       'plan TEXT NOT NULL, phase TEXT NOT NULL, prepared TEXT, result TEXT)')
        self.path.chmod(0o600)

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            db.execute('BEGIN IMMEDIATE')
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _identity(session_id, request_id):
        if (type(session_id) is not str or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', session_id)
                or type(request_id) is not str or not re.fullmatch(r'[a-f0-9]{32}', request_id)):
            raise error('工作流会话或请求标识无效。', 'invalid_params')

    def status(self, session_id, request_id):
        self._identity(session_id, request_id)
        with self._db() as db:
            row = db.execute('SELECT session_id,phase,result FROM executions WHERE request_id=?',
                             (request_id,)).fetchone()
        if row is None:
            return dict(phase='not_started', request_id=request_id)
        if row[0] != session_id:
            raise error('该请求属于其他会话。', 'forbidden')
        return dict(phase=row[1], request_id=request_id, result=json.loads(row[2]) if row[2] else None)

    @staticmethod
    def _complete(read):
        return _complete_personal(read)

    @staticmethod
    def _safe_result(result):
        fields = set(PARAMETERS) | {'action', 'status', 'verified', 'source', 'reserved', 'cancelled',
            'ended', 'submitted', 'booking_id', 'business_status', 'existing_booking', 'category',
            'retryable', 'proposal_id', 'message'}
        return {key: value for key, value in result.items() if key in fields
                and (value is None or type(value) in {str, bool, int})}

    def _finish(self, request_id, result):
        with self._db() as db:
            row = db.execute('SELECT plan,prepared FROM executions WHERE request_id=?', (request_id,)).fetchone()
        expected = json.loads(row[1]) if row and row[1] else json.loads(row[0])['parameters'] if row else {}
        if result.get('status') == 'verified' and (
                result.get('source') != SOURCE or result.get('verified') is not True
                or not re.fullmatch(r'[0-9]{1,20}', str(result.get('booking_id', '')))
                or any(result.get(key) != expected[key] for key in PARAMETERS - {'booking_state'} if key in expected)
                or not (result.get('reserved') is True or result.get('cancelled') is True or result.get('ended') is True)):
            result = dict(action=result.get('action'), status='unknown', verified=False)
        result = self._safe_result(result)
        phase = ('completed' if result.get('status') == 'verified' and result.get('verified') is True
                 else 'awaiting_authorization' if result.get('status') == 'pending'
                 else 'failed' if result.get('submitted') is False else 'unknown')
        with self._db() as db:
            db.execute('UPDATE executions SET phase=?,result=? WHERE request_id=?',
                       (phase, json.dumps(result, ensure_ascii=False), request_id))
        action = result.get('action')
        if phase == 'completed' and result.get('reserved') is True:
            content = (f"{'已核实已有预约' if result.get('existing_booking') else '已预约'} "
                       f"{result.get('seat', '')}，{result.get('date', '')} "
                       f"{result.get('start_time', '')}–{result.get('end_time', '')}，"
                       f"预约号 {result.get('booking_id', '')}。")
        elif phase == 'completed' and action == 'cancel' and (result.get('cancelled') or result.get('ended')):
            content = f"预约号 {result.get('booking_id', '')} 已{'提前结束' if result.get('ended') else '取消'}，已回读核实。"
        elif phase == 'awaiting_authorization':
            content = '已准备具体预约提议，请在应用中确认。'
        else:
            content = '结果尚未确认，已保留原目标和请求；下次只读核对，不重复提交。'
        return dict(phase=phase, request_id=request_id, content=content, result=result)

    def execute(self, plan, *, session_id, request_id, authorized=False, cancel_check=None):
        self._identity(session_id, request_id)
        if not isinstance(plan, LibraryParameterPlan):
            raise error('参数须先完成来源解析和校验。', 'invalid_params')
        normalized = plan.to_dict()
        encoded = json.dumps(normalized, sort_keys=True, ensure_ascii=False)
        with self._db() as db:
            row = db.execute('SELECT session_id,plan,phase,prepared,result FROM executions WHERE request_id=?',
                             (request_id,)).fetchone()
        if row and (row[0] != session_id or row[1] != encoded):
            raise error('同一请求不能更换会话、动作或目标。', 'conflict')
        if row and (row[2] in {'sending', 'unknown', 'completed'}
                    or row[2] == 'awaiting_authorization' and authorized is True):
            prepared = json.loads(row[3]) if row[3] else None
            if prepared is None:
                return self._finish(request_id, json.loads(row[4]))
            try:
                result = self.library.reconcile(plan.profile, plan.action, request_id,
                                                cancel_check=cancel_check, **prepared)
            except Exception:
                result = dict(action=plan.action, status='unknown', verified=False)
            return self._finish(request_id, result)
        if row:
            return dict(self.status(session_id, request_id), content='已保留本次提议或失败结果，请核对后发起明确的新请求。')
        params = dict(plan.parameters)
        if cancel_check and cancel_check():
            raise error('本次图书馆操作已取消。', 'cancelled')
        if plan.action in {'bookings', 'availability'}:
            read = self.library.query(plan.profile, plan.action, cancel_check=cancel_check, **params)
            return dict(phase='completed' if read.get('status') == 'ready' and read.get('verified') is True else 'failed',
                        request_id=request_id, result=read)
        if authorized is not True or self.submit is None:
            return dict(phase='awaiting_authorization', request_id=request_id,
                        content='参数已准备，请由应用按本轮授权或具体提议确认继续。')
        if plan.action == 'reserve':
            start = datetime.fromisoformat(params['date'] + 'T' + params['start_time'] + ':00+08:00')
            if self.now().astimezone(TZ) >= start:
                raise error('请求开始时间已到或已过，不调整原时段；请明确新的时间。', 'expired')
        read = self.library.query(plan.profile, 'bookings', cancel_check=cancel_check,
                                  **{key: params[key] for key in ('date', 'booking_id') if key in params})
        if not self._complete(read):
            raise error('本人预约列表尚未完整核验，本次未提交。', 'verification')
        if plan.action == 'reserve':
            active = [item for item in read['items'] if type(item) is dict and item.get('ended') is not True
                      and item.get('date') == params['date']]
            for item in active:
                if any(type(item.get(key)) is not str for key in ('start_time', 'end_time', 'seat')):
                    raise error('已有预约时段或座位信息不完整，本次未提交。', 'verification')
            overlapping = [item for item in active if item['start_time'] < params['end_time']
                           and item['end_time'] > params['start_time']]
            covered = [item for item in overlapping if item['seat'] == params['seat']
                       and item['start_time'] <= params['start_time'] and item['end_time'] >= params['end_time']
                       and all(item.get(key) == params[key] for key in ('area', 'seat_id', 'area_id') if key in params)]
            if len(overlapping) == len(covered) == 1:
                result = dict(covered[0], action='reserve', status='verified', verified=True,
                              source=SOURCE, reserved=True, existing_booking=True, submitted=False)
                with self._db() as db:
                    claimed = db.execute('INSERT OR IGNORE INTO executions VALUES(?,?,?,?,?,?)',
                               (request_id, session_id, encoded, 'completed', None, json.dumps(self._safe_result(result)))).rowcount
                if not claimed:
                    return self.execute(plan, session_id=session_id, request_id=request_id, cancel_check=cancel_check)
                return self._finish(request_id, result)
            if overlapping:
                raise error('已有预约与请求时段重叠，本次未取消、延长或重复预约。', 'conflict')
            prepared = self.library.prepare_reserve(plan.profile, cancel_check=cancel_check, **params)
        else:
            params = _cancel_target(plan, read)
            prepared = self.library.prepare_cancel(plan.profile, cancel_check=cancel_check, **params)
        if cancel_check and cancel_check():
            raise error('本次图书馆操作已取消。', 'cancelled')
        with self._db() as db:
            claimed = db.execute('INSERT OR IGNORE INTO executions VALUES(?,?,?,?,?,?)',
                (request_id, session_id, encoded, 'sending', json.dumps(prepared, ensure_ascii=False), None)).rowcount
        if not claimed:
            return self.execute(plan, session_id=session_id, request_id=request_id, cancel_check=cancel_check)
        try:
            result = self.submit(plan.action, plan.profile, dict(prepared), request_id, cancel_check)
        except Exception:
            result = dict(action=plan.action, status='unknown', verified=False)
        if type(result) is not dict:
            result = dict(action=plan.action, status='unknown', verified=False)
        if type(result.get('execution')) is dict:
            result = result['execution']
        result = dict(result, action=plan.action)
        if result.get('status') != 'pending' and result.get('submitted') is not False:
            try:
                result = self.library.reconcile(plan.profile, plan.action, request_id,
                                                cancel_check=cancel_check, **prepared)
            except Exception:
                result = dict(action=plan.action, status='unknown', verified=False)
        return self._finish(request_id, result)
