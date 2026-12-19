"""图书馆座位能力：固定同源接口、本人预检、持久写去重与独立回读。"""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading
import time

from .campus_facilities import FacilityRequestGate, fail, validate
from .campus_web import CampusWebError, validate_profile

SOURCE = 'library_platform_api'
TARGET = 'library_seat'
FIELDS = frozenset({'date', 'start_time', 'end_time', 'seat', 'area', 'booking_id', 'page', 'limit'})
PREPARED_FIELDS = frozenset({'date', 'start_time', 'end_time', 'seat', 'area', 'booking_id',
                             'seat_id', 'area_id', 'revision', 'owner_fingerprint', 'topic'})


def _arguments(action, raw):
    if action not in {'bookings', 'availability', 'reserve', 'cancel'} or type(raw) is not dict:
        raise fail('图书馆能力参数无效。')
    allowed = PREPARED_FIELDS if action in {'reserve', 'cancel'} else FIELDS
    if set(raw) - allowed:
        raise fail('图书馆能力包含不支持的字段。')
    value = dict(raw)
    for field in ('date', 'start_time', 'end_time', 'seat', 'area', 'booking_id', 'seat_id', 'area_id', 'topic'):
        if field in value and (type(value[field]) is not str or not value[field] or len(value[field]) > 200
                              or any(ord(c) < 32 for c in value[field])):
            raise fail('图书馆目标或时间参数无效。')
    if 'date' in value:
        validate('rooms', dict(date=value['date']))
    for field in ('start_time', 'end_time'):
        if field in value and not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value[field]):
            raise fail('时间须为有效的 HH:mm。')
    if 'start_time' in value and 'end_time' in value and value['end_time'] <= value['start_time']:
        raise fail('结束时间必须晚于开始时间。')
    for field, maximum in (('page', 100), ('limit', 50)):
        if field in value and (type(value[field]) is not int or not 1 <= value[field] <= maximum):
            raise fail('图书馆查询分页参数无效。')
    if 'booking_id' in value and not re.fullmatch(r'[0-9]{1,20}', value['booking_id']):
        raise fail('请使用本人预约列表返回的数字编号。')
    if action in {'availability', 'reserve'} and any(field not in value for field in ('date', 'start_time', 'end_time')):
        raise fail('查询可约座位需要日期和完整起止时间。')
    if action == 'reserve' and not value.get('seat'):
        raise fail('预约需要已查询到的准确座位。')
    if action == 'cancel' and not value.get('booking_id'):
        raise fail('取消需要准确的本人预约编号。')
    for field, pattern in (('revision', r'[a-f0-9]{24}'), ('owner_fingerprint', r'[a-f0-9]{64}')):
        if field in value and (type(value[field]) is not str or not re.fullmatch(pattern, value[field])):
            raise fail('预约核验信息无效，请重新查询。', 'conflict')
    return value


class LibraryService:
    def __init__(self, root, provider):
        self.root, self.provider = Path(root), provider
        self.lock = threading.RLock()
        directory = self.root / 'library-capabilities'
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = directory / 'operations.sqlite3'
        with self._db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS operations(identity TEXT PRIMARY KEY, scope TEXT NOT NULL, result TEXT NOT NULL)')
            db.execute('CREATE UNIQUE INDEX IF NOT EXISTS operations_scope ON operations(scope)')
        self.path.chmod(0o600)

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=3)
        try:
            db.execute('BEGIN IMMEDIATE')
            with db:
                yield db
        finally:
            db.close()

    def _wait_for_read_auth(self, web, profile, cancel_check=None):
        """loaded 不代表自动 SSO 已完成；只等待同一账户的官方认证结果。"""
        deadline = time.monotonic() + 12
        while True:
            if cancel_check and cancel_check():
                raise fail('图书馆查询已取消。', 'cancelled')
            state = next((row for row in web.status().get('states', [])
                          if row.get('profile') == profile), {})
            if (state.get('site') != TARGET
                    or state.get('phase') not in {'opening', 'loaded', 'authenticating'}
                    or state.get('host') not in {None, '', 'libseat.sjtu.edu.cn'}):
                return False
            if state.get('auth') == 'signed_in' and state.get('phase') == 'loaded':
                return True
            # 旧调用适配器未提供认证状态时，保留原有接口核验路径。
            if (state.get('auth') not in {'unknown', 'needs_login', 'signed_in'}
                    and not (state.get('phase') == 'opening' and state.get('auth') is None)):
                return False
            if time.monotonic() >= deadline:
                raise fail('图书馆自动登录衔接尚未完成，请稍后再试。', 'not_ready', True)
            time.sleep(.1)

    def _call(self, profile, action, arguments, *, cancel_check=None):
        profile = validate_profile(profile)
        web = self.provider()
        state = next((row for row in web.status().get('states', []) if row.get('profile') == profile), {})
        if state.get('site') != TARGET or state.get('phase') not in {'loaded', 'opening', 'authenticating'}:
            web.open(TARGET, profile)
        gate = FacilityRequestGate(web.root) if getattr(web, 'root', None) is not None else None
        read_only = action in {'bookings', 'availability', 'reconcile'}
        if read_only:
            self._wait_for_read_auth(web, profile, cancel_check)

        def request():
            # 自动认证等待不持有请求租约；每次只读回读单独协调。
            with gate.enter(profile, TARGET, interval=0, respect_interval=False) if gate else nullcontext():
                value = web.rpc(TARGET, profile, dict(operation='library_request', action=action, **arguments),
                                **({'cancel_check': cancel_check} if cancel_check else {}))
                if type(value) is not dict:
                    raise fail('图书馆接口结果无效。', 'invalid_response')
                if gate and value.get('category') == 'rate_limited':
                    value['retry_after_seconds'] = gate.penalize(profile, TARGET, value.get('retry_after_seconds'))
                elif gate and value.get('status') in {'ready', 'verified'}:
                    gate.succeeded(profile, TARGET)
                return value

        try:
            try:
                result = request()
            except CampusWebError as error:
                if (not read_only or error.category not in {'authentication', 'not_ready'}
                        or not self._wait_for_read_auth(web, profile, cancel_check)):
                    raise
                result = request()
            else:
                if (read_only and result.get('category') in {'authentication', 'not_ready'}
                        and self._wait_for_read_auth(web, profile, cancel_check)):
                    result = request()
        except CampusWebError as exc:
            if action in {'reserve', 'cancel'}:
                return dict(status='unknown', verified=False, action=action,
                            message='请求结果尚未确认，请回读原目标，不重复发送写请求。', category=exc.category)
            raise
        # 固定脚本的输出也做白名单；凭据与原始官网响应不进入模型。
        allowed = {'action', 'status', 'verified', 'reserved', 'cancelled', 'booking_id', 'date', 'start_time', 'end_time',
                   'seat', 'seat_id', 'area', 'area_id', 'revision', 'owner_fingerprint', 'source', 'queried_at', 'items',
                   'areas', 'page', 'limit', 'total', 'has_more', 'complete_verified', 'coverage', 'absence_verified',
                   'booking_status', 'business_status', 'status_code',
                   'category', 'retryable', 'retry_after_seconds', 'message', 'submitted', 'auth_verified'}
        output = {key: value for key, value in result.items() if key in allowed}
        output.update(action=action, source=SOURCE, queried_at=datetime.now(timezone(timedelta(hours=8))).isoformat())
        if output.get('reserved') is True or output.get('cancelled') is True:
            if output.get('verified') is not True or output.get('status') != 'verified':
                output.update(reserved=False, cancelled=False, verified=False, status='unknown')
        return output

    def query(self, profile='default', action='bookings', cancel_check=None, **arguments):
        arguments = _arguments(action, arguments)
        if action not in {'bookings', 'availability'}:
            raise fail('查询只支持本人预约和可约座位。')
        result = self._call(profile, action, arguments, cancel_check=cancel_check)
        # 即使指定记录不存在，也留存本次实际查询的规范目标；原始响应不能替换它。
        return dict(result, **{key: arguments[key] for key in
            ('date', 'start_time', 'end_time', 'seat', 'area', 'booking_id') if key in arguments})

    def prepare_reserve(self, profile='default', cancel_check=None, **arguments):
        normalized = _arguments('reserve', arguments)
        read = self.query(profile, 'availability', cancel_check=cancel_check,
                          **{key: value for key, value in normalized.items() if key in FIELDS})
        if read.get('status') != 'ready' or read.get('verified') is not True:
            raise fail(read.get('message') or '尚未核验可约座位。', read.get('category', 'verification'), read.get('retryable') is True)
        matches = [row for row in read.get('items', []) if row.get('seat') == normalized['seat']
                   and row.get('available') is True]
        if len(matches) != 1:
            raise fail('尚未核验唯一可约座位，请指定区域和准确座位后查询。', 'conflict')
        selected = matches[0]
        result = {key: selected[key] for key in PREPARED_FIELDS if key in selected}
        result.update(date=normalized['date'], start_time=normalized['start_time'], end_time=normalized['end_time'])
        if 'topic' in normalized:
            result['topic'] = normalized['topic']
        if 'revision' in normalized and normalized['revision'] != result.get('revision'):
            raise fail('座位状态已经改变，请使用最新查询结果。', 'conflict')
        return result

    def prepare_cancel(self, profile='default', cancel_check=None, **arguments):
        normalized = _arguments('cancel', arguments)
        read = self.query(profile, 'bookings', cancel_check=cancel_check,
                          **{key: value for key, value in normalized.items() if key in FIELDS})
        if read.get('status') != 'ready' or read.get('verified') is not True:
            raise fail(read.get('message') or '尚未核验本人预约。', read.get('category', 'verification'), read.get('retryable') is True)
        matches = [row for row in read.get('items', []) if row.get('booking_id') == normalized['booking_id']]
        if len(matches) != 1:
            raise fail('本人预约列表中没有唯一对应记录，本次未发送取消请求。', 'conflict')
        selected = matches[0]
        if selected.get('cancellable') is not True:
            raise fail('官网未确认该预约可取消，本次未发送取消请求。', 'conflict')
        for key in ('date', 'start_time', 'end_time', 'seat', 'revision', 'owner_fingerprint'):
            if key in normalized and normalized[key] != selected.get(key):
                raise fail('预约目标或状态已改变，请重新读取。', 'conflict')
        return {key: selected[key] for key in PREPARED_FIELDS if key in selected}

    def _write(self, profile, action, request_id, arguments, cancel_check=None):
        profile = validate_profile(profile)
        normalized = _arguments(action, arguments)
        if type(request_id) is not str or not re.fullmatch(r'[a-f0-9]{32}', request_id):
            raise fail('预约请求标识无效。')
        required = ('revision', 'owner_fingerprint', 'date', 'start_time', 'end_time', 'seat')
        if any(key not in normalized for key in required):
            raise fail('请先核验准确目标与本人的当前预约状态。', 'conflict')
        if action == 'reserve' and any(key not in normalized for key in ('seat_id', 'area_id')):
            raise fail('预约缺少已核验的具体座位和区域编号。', 'conflict')
        # 核验版本变化不能让同一个未知写请求获得新的重试身份。
        identity_fields = ('owner_fingerprint', 'date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id', 'booking_id')
        scope = hashlib.sha256(json.dumps(dict(profile=profile, action=action,
                    **{key: normalized[key] for key in identity_fields if key in normalized}),
                    ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        with self.lock:
            with self._db() as db:
                existing = db.execute('SELECT identity,scope,result FROM operations WHERE identity=? OR scope=?', (request_id, scope)).fetchone()
                if existing:
                    if existing[1] != scope:
                        raise fail('同一请求不能变更预约目标。', 'forbidden')
                    request_id = existing[0]
                    prior = json.loads(existing[2])
                else:
                    prior = None
                    initial = dict(status='unknown', verified=False, action=action,
                                   message='该请求已经登记，等待核对原目标，不重复写入。')
                    db.execute('INSERT INTO operations VALUES(?,?,?)', (request_id, scope, json.dumps(initial)))
            if prior is not None:
                # 未知写只能查询原目标；即使进程重启仍不重新提交。
                result = self._call(profile, 'reconcile', dict(write_action=action, **normalized), cancel_check=cancel_check)
                result['action'] = action
            else:
                result = self._call(profile, action, dict(request_id=request_id, **normalized), cancel_check=cancel_check)
            with self._db() as db:
                if prior is None and result.get('submitted') is False:
                    # 已证明写请求未发出时才释放；未知或缺少submitted字段仍保留。
                    db.execute('DELETE FROM operations WHERE identity=?', (request_id,))
                else:
                    db.execute('UPDATE operations SET result=? WHERE identity=?', (json.dumps(result, ensure_ascii=False), request_id))
            return result

    def reserve(self, profile='default', request_id=None, cancel_check=None, **prepared):
        return self._write(profile, 'reserve', request_id, prepared, cancel_check)

    def cancel(self, profile='default', request_id=None, cancel_check=None, **prepared):
        return self._write(profile, 'cancel', request_id, prepared, cancel_check)
