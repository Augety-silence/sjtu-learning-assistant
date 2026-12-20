"""固定本机业务目标，由产品 AI 查询和申请；不更改全局网页登录权限。"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, time, datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import threading
import uuid

from .campus_web import CampusWebError

OPERATIONS = frozenset({'test_ai_library_business_start', 'test_ai_library_business_status',
                        'test_ai_library_business_open', 'test_ai_library_business_confirm', 'test_ai_library_business_followup'})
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
                or set(value) - required - {'seat', 'area', 'seat_id', 'area_id',
                                           'original_request_id', 'authorization_ref', 'booking_id'}
                or any(type(v) is not str for v in value.values())
                or value['scenario'] not in {'library_today_query', 'library_today_reserve', 'library_today_cancel', 'library_today_end', 'library_today_existing'}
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
        for field in ('seat_id', 'area_id', 'booking_id'):
            if field in value and not re.fullmatch(r'[0-9]{1,20}', value[field]):
                return None
        retry = {'original_request_id', 'authorization_ref'}
        if retry & set(value):
            if (value['scenario'] != 'library_today_reserve'
                    or not (retry | {'seat', 'area', 'seat_id', 'area_id'}) <= set(value)
                    or not re.fullmatch(r'[a-f0-9]{32}', value['original_request_id'])
                    or not re.fullmatch(r'[A-Za-z0-9_.:-]{8,160}', value['authorization_ref'])):
                return None
        if 'booking_id' in value and value['scenario'] not in {'library_today_cancel', 'library_today_end', 'library_today_existing'}:
            return None
        if value['scenario'] in {'library_today_cancel', 'library_today_end', 'library_today_existing'} and not {'booking_id', 'seat', 'area', 'seat_id', 'area_id'} <= set(value):
            return None
        if value['scenario'] == 'library_today_query' and {'seat_id', 'area_id'} & set(value):
            return None
        return value
    except (OSError, ValueError):
        return None


def build_prompt(target):
    """与普通用户一样用自然语言触发；工具选择与参数核验由产品承担。"""
    day, begin, end = target['date'], target['start'], target['end']
    place = ' '.join(value for value in (target.get('area'), target.get('seat')) if value)
    if target['scenario'] == 'library_today_existing':
        return (f"帮我预约 {day} {begin}–{end} 的图书馆座位 {place}。"
                f"本人已有预约号 {target['booking_id']}，先完整查询我的预约，再承接同目标已有预约。"
                "本次只核实已有预约，保留原有记录；不取消、不重复提交。完成后告诉我结果。")
    if target['scenario'] == 'library_today_end':
        return (f"请把我之前的图书馆预约提前结束，{place}，预约号 {target['booking_id']}，"
                f"日期 {day}，{begin}–{end}。已授权只结束这一条，保留其他预约，完成后告诉我结果。")
    if target['scenario'] in {'library_today_cancel', 'library_today_end'}:
        return (f"请取消刚刚预约的图书馆座位 {place}，预约号 {target['booking_id']}，"
                f"日期 {day}，{begin}–{end}。只取消这条，完成后告诉我结果。")
    if target['scenario'] == 'library_today_query':
        return f"查看我 {day} 的图书馆座位预约，告诉我座位、时间和状态。"
    return (f"帮我预约 {day} {begin}–{end} 的图书馆座位 {place or '本次准确可用座位'}。"
            "先查我的预约，再核实这个座位是否可约。已授权这次预约，"
            "请直接完成并告诉我结果，保留原有预约。")


def _key(root, scope):
    return str(Path(root).resolve()), scope


def register(root, scope, target, *, task_status_provider=None):
    with _LOCK:
        key = _key(root, scope)
        if key in _SESSIONS:
            raise CampusWebError('本轮业务会话已登记，不能替换目标。')
        _SESSIONS[key] = dict(target=deepcopy(target), results=[], active=True,
                              task_id=None, task_status_provider=task_status_provider,
                              capture_active=True, capture_task_id=None)


def _active(state):
    """专属范围只覆盖已绑定的原任务；终结后保留证据供历史状态读取。"""
    if not state or state.get('active') is False:
        return False
    provider, identity = state.get('task_status_provider'), state.get('task_id')
    if callable(provider) and identity:
        try:
            value = provider(identity)
            status = value.get('task', {}).get('status')
        except Exception:
            return True  # 无法证明任务终结时保留原范围，不能提前放开在途请求。
        if status in {'completed', 'failed', 'cancelled'}:
            state['active'] = False
            if state.get('capture_task_id') == identity:
                state['capture_active'] = False
            return False
    return True


def _capturing(state):
    if not state or state.get('capture_active') is False:
        return False
    provider, identity = state.get('task_status_provider'), state.get('capture_task_id')
    if callable(provider) and identity:
        try:
            value = provider(identity)
            status = value.get('task', {}).get('status')
        except Exception:
            return True
        if status in {'completed', 'failed', 'cancelled'}:
            state['capture_active'] = False
            return False
    return True


def _bind_task(root, scope, identity):
    if type(identity) is not str or not identity:
        raise CampusWebError('原业务任务标识无效。')
    with _LOCK:
        state = _SESSIONS[_key(root, scope)]
        if state['task_id'] is not None:
            raise CampusWebError('本轮业务任务已绑定。')
        state['task_id'] = state['capture_task_id'] = identity


def _release_scope(root, scope):
    with _LOCK:
        state = _SESSIONS.get(_key(root, scope))
        if state is not None:
            state['active'] = False


def is_existing_booking_scope(root, scope):
    """仅由可信宿主登记的实际 AI 会话启用只读承接，模型不能传入开关。"""
    with _LOCK:
        state = _SESSIONS.get(_key(root, scope))
        return bool(_active(state) and state['target'].get('scenario') == 'library_today_existing')


def _safe_result(operation, result):
    from .campus_library_ai_verification import safe_text
    keys = {'action', 'status', 'verified', 'auth_verified', 'complete_verified', 'total', 'has_more',
            'page', 'limit', 'source', 'queried_at', 'category', 'message', 'date', 'start_time', 'end_time',
            'reserved', 'cancelled', 'ended', 'cancellation_mode', 'submitted', 'booking_id', 'seat', 'business_status', 'booking_status',
            'status_code', 'created_at', 'seat_id', 'area_id', 'existing_booking'}
    item_keys = {'booking_id', 'date', 'start_time', 'end_time', 'seat', 'area', 'status', 'booking_status',
                 'business_status', 'status_code', 'cancellable', 'endable', 'ended', 'cancellation_mode', 'available', 'seat_id', 'area_id'}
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
        if _capturing(state):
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
        if not _active(state):
            return
        target = state['target']
        if operation == 'status' and not args:
            return
        if operation == 'open' and args.get('site') == 'library_seat' and set(args) <= {'site', 'profile', 'mode'}:
            return
        if operation in {'proposal_get', 'proposal_apply', 'proposal_reject'}:
            row = proposal_provider(args.get('proposal_id')) if proposal_provider and set(args) == {'proposal_id'} else None
            expected = 'library_cancel' if target['scenario'] in {'library_today_cancel', 'library_today_end'} else 'library_reserve'
            if (not row or row.get('scope') != scope or row.get('site') != 'library_seat'
                    or row.get('profile', 'default') != 'default'
                    or row.get('command', {}).get('operation') != expected
                    or target['scenario'] not in {'library_today_reserve', 'library_today_cancel', 'library_today_end', 'library_today_existing'}):
                raise CampusWebError('本轮只能确认同一会话准确目标的预约卡片。')
            guard(root, scope, expected, row['command'])
            return
        if operation not in {'library_query', 'library_reserve', 'library_cancel'}:
            raise CampusWebError('本轮只允许座位能力查询和已授权目标预约，不点击网页或取消任何记录。')
        if args.get('profile', 'default') != 'default':
            raise CampusWebError('本轮业务不能切换已授权的登录档案。')
        if args.get('date') != target['date']:
            raise CampusWebError('本轮必须查询或预约明确的北京时间日期。')
        if target['scenario'] == 'library_today_existing' and any(
                key in args for key in ('authorization_nonce', 'authorization_ref', 'original_request_id', 'request_id')):
            raise CampusWebError('本轮只读承接不接受新的写入或重试授权。')
        if operation == 'library_query' and args.get('action', 'bookings') == 'bookings':
            if set(args) - {'action', 'date', 'profile', 'page', 'limit'}:
                raise CampusWebError('本轮本人预约必须使用完整日期范围，不得额外过滤记录。')
            return
        if args.get('start_time') != target['start'] or args.get('end_time') != target['end']:
            raise CampusWebError('本轮起止时间不能延长或替换。')
        # 明确授权的本机 marker 是范围依据。补齐遗漏参数，不允许替换显式目标；
        # 仅作用于可用性查询和预约，不能把本人完整预约列表过滤成空结果。
        for field in ('area', 'seat', 'seat_id', 'area_id'):
            if target.get(field) and field not in args:
                args[field] = target[field]
            if target.get(field) and args.get(field) != target[field]:
                raise CampusWebError('准确目标超出本轮明确授权。')
        if target.get('seat') and args.get('seat') != target['seat']:
            raise CampusWebError('座位超出本轮明确授权。')
        if target.get('area') and args.get('area') != target['area']:
            raise CampusWebError('区域超出本轮明确授权。')
        if operation == 'library_query' and args.get('action') == 'availability':
            if target['scenario'] in {'library_today_cancel', 'library_today_end', 'library_today_existing'}:
                raise CampusWebError('本轮只允许完整查询本人预约。')
            return
        if operation == 'library_cancel':
            complete = any(row.get('action') == 'bookings' and row.get('verified') is True
                           and row.get('auth_verified') is True and row.get('complete_verified') is True
                           and row.get('date') == target['date'] for row in state['results'])
            if (target['scenario'] not in {'library_today_cancel', 'library_today_end'} or not complete
                    or args.get('booking_id') != target.get('booking_id')):
                raise CampusWebError('只能取消完整本人查询后本轮已授权的测试预约。')
            return
        if target['scenario'] not in {'library_today_reserve', 'library_today_existing'}:
            raise CampusWebError('只读查询未授权预约。')
        results = state['results']
        latest = next((row for row in reversed(results) if row.get('operation') == 'library_query'
                       and row.get('action') == 'bookings'), None)
        fields = ('date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id')
        existing = []
        if (latest and latest.get('status') == 'ready' and latest.get('verified') is True
                and latest.get('auth_verified') is True and latest.get('complete_verified') is True
                and latest.get('source') == 'library_platform_api' and latest.get('has_more') is False
                and latest.get('date') == target['date'] and all(args.get(key) for key in fields)):
            existing = [row for row in latest.get('items', [])
                        if all(row.get(key) == args[key] for key in fields)]
        if len(existing) == 1:
            row = existing[0]
            if (row.get('business_status') in {'approved', 'active', 'scheduled'}
                    and row.get('ended') is not True and type(row.get('booking_id')) is str
                    and re.fullmatch(r'[1-9][0-9]{0,15}', row['booking_id'])
                    and (not target.get('booking_id') or row['booking_id'] == target['booking_id'])):
                return  # 已有预约只读承接不要求空位，不领取新的写入授权。
        if target['scenario'] == 'library_today_existing':
            raise CampusWebError('本轮只读承接尚未完整核实唯一本人同目标已有预约，禁止新增或取消。')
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
        self.tasks, self.targets, self.result_spans = {}, {}, {}
        self.broker = None
        self.lock = threading.RLock()

    def bind_broker(self, broker):
        if self.broker is not None and self.broker is not broker:
            raise CampusWebError('本轮业务宿主已绑定。')
        self.broker = broker

    def _prepare_host_authorization(self, session_id, target):
        if not target.get('original_request_id') and target['scenario'] not in {'library_today_cancel', 'library_today_end'}:
            return
        if self.broker is None:
            raise CampusWebError('真实应用业务宿主未就绪，未开始预约。')
        exact = dict(date=target['date'], start_time=target['start'], end_time=target['end'],
                     **{k: target[k] for k in ('seat', 'area', 'seat_id', 'area_id')})
        if target['scenario'] in {'library_today_cancel', 'library_today_end'}:
            prepared = self.broker.library.prepare_cancel('default', booking_id=target['booking_id'], **exact)
            if target['scenario'] == 'library_today_end':
                if (prepared.get('cancellation_mode') != 'end_early' or prepared.get('endable') is not True
                        or any(prepared.get(k) != v for k, v in dict(exact, booking_id=target['booking_id']).items())):
                    raise CampusWebError('指定本人预约未通过提前结束核验，未开始操作。')
            else:
                self._verify_local_test_reservation(dict(exact, booking_id=target['booking_id']), prepared)
            return
        prepared = self.broker.library.prepare_reserve('default', **exact)
        authorization = self.broker.library.register_reserve_retry_authorization('default',
            authorization_ref=target['authorization_ref'], original_request_id=target['original_request_id'],
            trusted_host=True, **prepared)
        self.broker.bind_library_retry_authorization(session_id, 'default', exact,
            authorization['authorization_nonce'], trusted_host=True)

    def _verify_local_test_reservation(self, exact, prepared):
        """只读本轮成功能力回执，拒绝手写编号指向其他历史预约。"""
        path = self.root / 'library-capabilities' / 'operations.sqlite3'
        if path.is_symlink() or not path.is_file():
            raise CampusWebError('未找到本轮已成功预约的本地回执，未取消任何记录。')
        try:
            with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
                rows = []
                tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                for table in ('operations', 'reserve_retry_attempts', 'reserve_rebook_attempts'):
                    if table not in tables:
                        continue
                    rows.extend(db.execute(f'SELECT scope,command,result FROM {table} '
                        "WHERE json_extract(result,'$.booking_id')=? "
                        "AND json_extract(result,'$.verified')=1 AND json_extract(result,'$.reserved')=1 LIMIT 20",
                        (exact['booking_id'],)).fetchall())
            for scope, raw_command, raw_result in rows:
                command, result = json.loads(raw_command or '{}'), json.loads(raw_result)
                if (type(command) is dict and type(result) is dict and result.get('status') == 'verified'
                        and result.get('verified') is True and result.get('reserved') is True
                        and all(command.get(k) == v for k, v in exact.items() if k != 'booking_id')
                        and command.get('owner_fingerprint') == prepared.get('owner_fingerprint')
                        and scope == self.broker.library._scope('default', 'reserve', command)):
                    return
        except (OSError, ValueError, sqlite3.Error):
            pass
        raise CampusWebError('该编号不是本轮准确目标的已成功测试预约，未取消任何记录。')

    def __call__(self, operation, arguments, scope):
        if scope != SCOPE or operation not in OPERATIONS or type(arguments) is not dict:
            raise CampusWebError('本机图书馆固定业务验收未启用。')
        with self.lock:
            if operation == 'test_ai_library_business_start':
                target = read_target(self.root)
                if target is None:
                    raise CampusWebError('本机图书馆固定业务验收未启用。')
                if arguments:
                    raise CampusWebError('固定业务验收不接受任意正文。')
                for identity in self.tasks:
                    if self.bridge._service.ai_task_status(identity)['task']['status'] not in {'completed', 'failed', 'cancelled'}:
                        raise CampusWebError('本次固定验收尚未结束，请查询原任务，不重复创建。')
                options = dict(model='auto', thinking_depth='standard', preset_id='general')
                session = self.bridge._ai_chat_new(options)
                self._prepare_host_authorization(session['id'], target)
                register(self.root, session['id'], target, task_status_provider=self.bridge._service.ai_task_status)
                try:
                    value = self.bridge._ai_chat_stream_start(dict(options, session_id=session['id'], content=build_prompt(target)))
                    identity = value['task']['id']
                    _bind_task(self.root, session['id'], identity)
                except Exception:
                    _release_scope(self.root, session['id'])
                    with _LOCK:
                        _SESSIONS[_key(self.root, session['id'])]['capture_active'] = False
                    raise
                self.tasks[identity], self.targets[identity] = session['id'], deepcopy(target)
                self.result_spans[identity] = [0, None]
                return dict(task_id=identity, session_id=session['id'], started=True, runtime='project_application_ai')
            allowed = ({'task_id', 'stage'} if operation == 'test_ai_library_business_followup'
                       else {'task_id', 'after_sequence'} if operation == 'test_ai_library_business_status' else {'task_id'})
            identity = arguments.get('task_id')
            if set(arguments) - allowed or type(identity) is not str:
                raise CampusWebError('不是本轮固定业务任务。')
            if operation == 'test_ai_library_business_followup' and (type(arguments.get('stage')) is not str
                    or arguments['stage'] not in {'rebook', 'cancel', 'knowledge'}):
                raise CampusWebError('接续阶段无效。')
            if identity not in self.tasks and operation == 'test_ai_library_business_followup':
                self._resume_task(identity)
            if identity not in self.tasks:
                raise CampusWebError('不是本轮固定业务任务。')
            if operation == 'test_ai_library_business_followup':
                return self._followup(identity, arguments.get('stage'))
            if operation == 'test_ai_library_business_confirm':
                return self._confirm(identity)
            if operation == 'test_ai_library_business_open':
                return self._open(identity)
            after = arguments.get('after_sequence', 0)
            if type(after) is not int or after < 0:
                raise CampusWebError('验收事件游标无效。')
            return self._status(identity, after)

    def _resume_task(self, identity):
        """重启后仅从固定 marker 与持久任务/回执恢复原会话，不新增业务 guard。"""
        target = read_target(self.root)
        fields = {'date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id'}
        today = datetime.now(timezone(timedelta(hours=8))).date()
        if (not target or target['date'] not in {today.isoformat(), (today + timedelta(days=1)).isoformat()}
                or any(not target.get(key) for key in ('seat', 'area', 'seat_id', 'area_id'))):
            raise CampusWebError('原会话恢复需要本机今天或明天的完整固定目标。')
        snapshot = self.bridge._service.ai_task_status(identity)
        if (snapshot.get('task', {}).get('id') != identity
                or snapshot['task'].get('status') not in {'completed', 'failed', 'cancelled'}):
            raise CampusWebError('持久原任务尚未核实终结，不能恢复接续。')
        bindings = [event.get('payload') for event in snapshot.get('events', []) if event.get('kind') == 'chat_binding']
        if (len(bindings) != 1 or type(bindings[0]) is not dict
                or type(bindings[0].get('session_id')) is not str or not 1 <= len(bindings[0]['session_id']) <= 36
                or type(bindings[0].get('user_message_id')) is not int or bindings[0]['user_message_id'] <= 0):
            raise CampusWebError('持久原任务缺少唯一会话绑定。')
        scope = bindings[0]['session_id']
        session = self.bridge._service.ai_chat_session(scope)
        messages = session.get('messages', [])
        from .agent_runtime.facilities_intent import is_facilities_request
        if (session.get('id') != scope or session.get('active_task') not in (None, identity)
                or not any(row.get('role') == 'user' and str(row.get('id')) == str(bindings[0]['user_message_id'])
                           for row in messages)
                or not any(row.get('role') == 'user' and type(row.get('content')) is str
                           and is_facilities_request(row['content']) and target['date'] in row['content']
                           and all(target[key] in row['content'] for key in ('seat', 'start', 'end')) for row in messages)):
            raise CampusWebError('原会话用户输入与固定图书馆目标不一致。')
        exact = dict(date=target['date'], start_time=target['start'], end_time=target['end'],
                     **{key: target[key] for key in ('seat', 'seat_id', 'area_id')})
        results = []
        for event in snapshot.get('events', []):
            payload = event.get('payload') or {}
            receipt = payload.get('receipt') or {}
            if type(receipt) is not dict:
                continue
            receipt = dict(receipt)
            missing = {key for key in ('seat_id', 'area_id') if receipt.get(key) in (None, '')}
            if receipt.get('action') == 'library_cancel' and missing:
                # ID 只能由同会话持久的同预约官方回执佐证，不能仅从 marker 补写。
                prior = [row for row in session.get('operation_receipts', []) if type(row) is dict
                         and row.get('action') == 'library_reserve' and row.get('source') == 'campus_native'
                         and row.get('result_source') == 'library_platform_api' and row.get('status') == 'verified'
                         and row.get('verified') is True and row.get('booking_id') == receipt.get('booking_id')
                         and all(row.get(key) == exact[key] for key in fields)
                         and row.get('business_status') in {'approved', 'active', 'scheduled'}]
                if not prior or not all(receipt.get(key) == exact[key] for key in fields - missing):
                    continue
                receipt.update({key: prior[0][key] for key in missing})
            if (event.get('kind') != 'campus_action_receipt' or payload.get('session_id') != scope
                    or receipt.get('source') != 'campus_native' or receipt.get('result_source') != 'library_platform_api'
                    or receipt.get('verified') is not True or receipt.get('status') != 'verified'
                    or receipt.get('action') not in {'library_reserve', 'library_cancel'}
                    or not all(receipt.get(key) == exact[key] for key in fields)
                    or type(receipt.get('booking_id')) is not str
                    or not re.fullmatch(r'[0-9]{1,20}', receipt['booking_id'])
                    or (target.get('booking_id') and receipt['booking_id'] != target['booking_id'])):
                continue
            result = dict(receipt, source='library_platform_api')
            # library_receipt 只对 cancelled=true 的已核验接口结果生成此动作回执。
            if receipt['action'] == 'library_cancel':result['cancelled'] = True
            elif receipt.get('business_status') in {'approved', 'active', 'scheduled'}:
                result['reserved'] = True
                # 恢复取消接续时，已存在的预约回执不能冒充本轮新建。
                # 只接受同任务、同提案、同准确目标的持久工具执行证据。
                writes = [row.get('payload') or {} for row in snapshot.get('events', [])
                          if row.get('kind') == 'tool']
                submitted = [row.get('result_summary') or {} for row in writes
                             if row.get('tool_name') == 'propose_campus_library_reserve']
                if any(row.get('status') == 'applied' and row.get('verified') is True
                       and row.get('reserved') is True and row.get('submitted') is True
                       and row.get('existing_booking') is not True
                       and row.get('source') == 'library_platform_api'
                       and row.get('proposal_id') == receipt.get('id') and receipt.get('id')
                       and row.get('booking_id') == receipt['booking_id']
                       and all(row.get(key) == exact[key] for key in fields)
                       for row in submitted):
                    result['submitted'] = True
            results.append(_safe_result(receipt['action'], result))
        if not results:
            raise CampusWebError('持久原任务缺少同一准确目标的真实已核验回执。')
        with _LOCK:
            key = _key(self.root, scope)
            if key in _SESSIONS and _active(_SESSIONS[key]):
                raise CampusWebError('原会话仍有专属业务任务在执行，不能恢复。')
            state = _SESSIONS.get(key)
            if state is None:
                state = dict(target=deepcopy(target), results=[])
                _SESSIONS[key] = state
            offset = len(state['results'])
            state['results'].extend(results)
            state.update(active=False, task_id=identity, task_status_provider=self.bridge._service.ai_task_status,
                         capture_active=False, capture_task_id=identity)
        self.tasks[identity], self.targets[identity] = scope, deepcopy(target)
        self.result_spans[identity] = [offset, offset + len(results)]

    def _followup(self, identity, stage):
        if type(stage) is not str or stage not in {'rebook', 'cancel', 'knowledge'}:
            raise CampusWebError('接续阶段无效。')
        session_id = self.tasks[identity]
        terminal = {'completed', 'failed', 'cancelled'}
        if self.bridge._service.ai_task_status(identity)['task'].get('status') not in terminal:
            raise CampusWebError('原任务尚未终结，不能另起接续任务。')
        if any(self.tasks[key] == session_id and self.bridge._service.ai_task_status(key)['task'].get('status') not in terminal
               for key in self.tasks):
            raise CampusWebError('同一会话仍有任务在执行，不能重复接续。')
        target = deepcopy(self.targets[identity])
        with _LOCK:
            state = _SESSIONS[_key(self.root, session_id)]
            state['active'] = False
            span = self.result_spans[identity]
            if span[1] is None:
                span[1] = len(state['results'])
            results = deepcopy(state['results'][span[0]:span[1]])
        if stage == 'rebook':
            text = '再预约一下'
            target['scenario'] = 'library_today_reserve'
            target.pop('booking_id', None)
        elif stage == 'knowledge':
            text = '数据结构 双端队列考嘛'
            target['scenario'] = 'library_today_query'
            target.pop('booking_id', None)
        else:
            fields = {'date': target['date'], 'start_time': target['start'], 'end_time': target['end'],
                      **{key: target[key] for key in ('seat', 'seat_id', 'area_id') if key in target}}
            rows = [row for row in results if row.get('operation') == 'library_reserve'
                    and row.get('status') == 'verified' and row.get('verified') is True
                    and row.get('reserved') is True and row.get('submitted') is True
                    and row.get('existing_booking') is not True and row.get('source') == 'library_platform_api'
                    and type(row.get('booking_id')) is str and re.fullmatch(r'[0-9]{1,20}', row['booking_id'])
                    and all(row.get(key) == value for key, value in fields.items())]
            if len({row['booking_id'] for row in rows}) != 1 or not all(target.get(key) for key in ('seat', 'seat_id', 'area_id')):
                raise CampusWebError('上一阶段没有唯一、已核验且同目标的新预约回执，未开始取消。')
            target.update(scenario='library_today_cancel', booking_id=rows[-1]['booking_id'])
            text = (f"请取消刚刚预约的图书馆座位 {target.get('area', '')} {target['seat']}，预约号 {target['booking_id']}，"
                    f"日期 {target['date']}，{target['start']}–{target['end']}。只取消这一条，保留其他预约，完成后告诉我结果。")
        for key in ('original_request_id', 'authorization_ref'):
            target.pop(key, None)
        with _LOCK:
            state['capture_active'], state['capture_task_id'] = True, None
            offset = len(state['results'])
        try:
            value = self.bridge._ai_chat_stream_start(dict(model='auto', thinking_depth='standard', preset_id='general',
                                                           session_id=session_id, content=text))
            next_id = value['task']['id']
            if type(next_id) is not str or not next_id or next_id in self.tasks:
                raise CampusWebError('接续任务标识无效。')
            with _LOCK:
                state['capture_task_id'] = next_id
        except Exception:
            with _LOCK:
                state['capture_active'] = False
            raise
        self.tasks[next_id], self.targets[next_id] = session_id, target
        self.result_spans[next_id] = [offset, None]
        return dict(task_id=next_id, session_id=session_id, stage=stage, started=True, runtime='project_application_ai')

    def _status(self, identity, after):
        from .campus_library_ai_verification import safe_text, tool_summary
        session_id = self.tasks[identity]
        value = self.bridge._service.ai_task_status(identity, after_sequence=after)
        task = value['task']
        if task.get('status') in {'completed', 'failed', 'cancelled'}:
            _release_scope(self.root, session_id)
        session = self.bridge._service.ai_chat_session(session_id)
        if session.get('id') != session_id:
            raise CampusWebError('本轮验收对话已经变化。')
        trace_id = (((task.get('result') or {}).get('chat_result') or {}).get('trace') or {}).get('id')
        trace = next((row for row in session.get('traces', []) if row.get('id') == trace_id), None)
        replies = [row for row in session.get('messages', []) if row.get('role') == 'assistant'
                   and trace_id and row.get('trace_id') == trace_id]
        waiting = getattr(self.bridge._service, '_config_confirmation_waits', {}).get(identity)
        with _LOCK:
            state = _SESSIONS[_key(self.root, session_id)]
            span = self.result_spans[identity]
            if task.get('status') in {'completed', 'failed', 'cancelled'}:
                if span[1] is None:
                    span[1] = len(state['results'])
                if state.get('capture_task_id') == identity:
                    state['capture_active'] = False
            results = deepcopy(state['results'][span[0]:span[1]])
        return dict(task_id=identity, session_id=session_id, status=task.get('status'),
                    next_sequence=value.get('next_sequence', after),
                    target={k: v for k, v in self.targets[identity].items()
                            if k not in {'original_request_id', 'authorization_ref'}},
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
        if target['scenario'] not in {'library_today_reserve', 'library_today_cancel', 'library_today_end'}:
            raise CampusWebError('只读查询没有确认预约权限。')
        waiting = getattr(self.bridge._service, '_config_confirmation_waits', {}).get(identity)
        if not waiting or waiting[0] != session_id:
            raise CampusWebError('原任务尚未等待准确预约卡片，请查询其实际状态。')
        proposal = self.bridge._service.ai_config_change(session_id, waiting[1], 'get')
        changes = proposal.get('changes') or {}
        if (proposal.get('target') != 'campus_web' or proposal.get('status') != 'pending'
                or changes.get('操作') != ('提前结束预约' if target['scenario'] == 'library_today_end'
                    else '取消预约' if target['scenario'] == 'library_today_cancel' else '预约座位')
                or changes.get('日期') != target['date']
                or changes.get('开始时间') != target['start'] or changes.get('结束时间') != target['end']
                or not changes.get('座位') or target.get('seat') and changes['座位'] != target['seat']
                or target.get('booking_id') and changes.get('预约编号') != target['booking_id']):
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
