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
from uuid import uuid4

from .campus_facilities import FacilityRequestGate, fail, validate
from .campus_web import CampusWebError, validate_profile

SOURCE = 'library_platform_api'
TARGET = 'library_seat'
FIELDS = frozenset({'date', 'start_time', 'end_time', 'seat', 'area', 'seat_id', 'area_id', 'booking_id', 'page', 'limit'})
PREPARED_FIELDS = frozenset({'date', 'start_time', 'end_time', 'seat', 'area', 'booking_id',
                             'seat_id', 'area_id', 'revision', 'owner_fingerprint', 'topic',
                             'cancellation_mode', 'endable', 'booking_fingerprint'})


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
    for field, pattern in (('revision', r'[a-f0-9]{24}'), ('owner_fingerprint', r'[a-f0-9]{64}'),
                           ('booking_fingerprint', r'[a-f0-9]{64}')):
        if field in value and (type(value[field]) is not str or not re.fullmatch(pattern, value[field])):
            raise fail('预约核验信息无效，请重新查询。', 'conflict')
    if 'cancellation_mode' in value and value['cancellation_mode'] not in {'delete', 'cancel', 'end_early'}:
        raise fail('取消方式无效。')
    if 'endable' in value and type(value['endable']) is not bool:
        raise fail('提前结束状态无效。')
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
            if 'command' not in {row[1] for row in db.execute('PRAGMA table_info(operations)')}:
                db.execute('ALTER TABLE operations ADD COLUMN command TEXT')
            db.execute('CREATE TABLE IF NOT EXISTS retry_authorizations('
                       'nonce TEXT PRIMARY KEY,authorization_ref TEXT NOT NULL UNIQUE,scope TEXT NOT NULL,'
                       'profile TEXT NOT NULL,original_identity TEXT NOT NULL,target TEXT NOT NULL,'
                       'original_result TEXT NOT NULL,state TEXT NOT NULL,created_at REAL NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS reserve_retry_attempts('
                       'identity TEXT PRIMARY KEY,authorization_nonce TEXT NOT NULL UNIQUE,scope TEXT NOT NULL,'
                       'original_identity TEXT NOT NULL,command TEXT NOT NULL,result TEXT NOT NULL,'
                       'state TEXT NOT NULL,created_at REAL NOT NULL,updated_at REAL NOT NULL)')
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS reserve_retry_sending_scope "
                       "ON reserve_retry_attempts(scope) WHERE state='sending'")
            db.execute('CREATE TABLE IF NOT EXISTS reserve_rebook_attempts('
                       'identity TEXT PRIMARY KEY,scope TEXT NOT NULL,predecessor_identity TEXT NOT NULL,'
                       'command TEXT NOT NULL,result TEXT NOT NULL,kind TEXT NOT NULL,state TEXT NOT NULL,'
                       'observed_retry_rowid INTEGER NOT NULL,created_at REAL NOT NULL,updated_at REAL NOT NULL)')
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS reserve_rebook_sending_scope "
                       "ON reserve_rebook_attempts(scope) WHERE kind='write' AND state='sending'")
            db.execute('CREATE TABLE IF NOT EXISTS verified_cancel_receipts('
                       'identity TEXT PRIMARY KEY,command TEXT NOT NULL,result TEXT NOT NULL)')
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

    @staticmethod
    def _wait_for_read_auth(web, profile, cancel_check=None):
        """loaded 不代表自动 SSO 已完成；只等待同一账户的官方认证结果。"""
        # 冷启动可能串行经过身份探测、官方 SSO 和已核验的页面重载。
        # 原生每一步均有 watchdog；这里为一次完整恢复留出有界时间。
        deadline = time.monotonic() + 24
        resumed = False
        awaiting_open = False
        while True:
            if cancel_check and cancel_check():
                raise fail('图书馆查询已取消。', 'cancelled')
            state = next((row for row in web.status().get('states', [])
                          if row.get('profile') == profile), {})
            from .campus_web_session import sanitize_meeting_probe
            probe = sanitize_meeting_probe(state.get('library_probe')) if state.get('site') == TARGET else {}
            if probe.get('result') == 'rate_limited':
                raise fail('图书馆服务请求频繁，请稍后重试。', 'rate_limited', True,
                           probe.get('retry_after_seconds', 60))
            if (not resumed and (state.get('site') != TARGET
                    or state.get('phase') not in {'opening', 'loaded', 'authenticating'})):
                # 初次打开由同一次读取管理；原生 closed/缺事件仍是启动过程。
                resumed = True
                awaiting_open = True
                web.open(TARGET, profile)
                continue
            if (not resumed and state.get('site') == TARGET
                    and state.get('phase') in {'opening', 'loaded', 'authenticating'}
                    and state.get('host') == 'jaccount.sjtu.edu.cn'):
                # 同账户的官方 SSO 已在进行；等待回到业务页，不重新打开认证。
                resumed = True
            opening = (resumed and (not state
                or state.get('site') == TARGET and state.get('phase') in {None, 'closed'}
                or awaiting_open and state.get('site') != TARGET))
            if not opening:
                awaiting_open = False
                if (state.get('site') != TARGET
                        or state.get('phase') not in {'opening', 'loaded', 'authenticating'}
                        or state.get('host') not in ({None, '', 'libseat.sjtu.edu.cn', 'jaccount.sjtu.edu.cn'}
                                                    if resumed else {None, '', 'libseat.sjtu.edu.cn'})):
                    return False
                if state.get('auth') == 'signed_in' and state.get('phase') == 'loaded':
                    return True
                if (not resumed and state.get('phase') == 'loaded'
                        and state.get('auth') in {'unknown', 'needs_login'}
                        and state.get('host') == 'libseat.sjtu.edu.cn'):
                    # 显式恢复一次现成 SSO 能力；不点击、不无限重启认证。
                    resumed = True
                    web.open(TARGET, profile)
                    continue
                # 旧调用适配器未提供认证状态时，保留原有接口核验路径。
                if (state.get('auth') not in {'unknown', 'needs_login', 'signed_in'}
                        and not (state.get('phase') == 'opening' and state.get('auth') is None)):
                    return False
            if time.monotonic() >= deadline:
                if (state.get('auth')=='needs_login' and state.get('host')=='libseat.sjtu.edu.cn'
                        and probe.get('stage')=='needs_login' and probe.get('callback_received') is True):
                    error = fail('图书馆登录已失效，请在应用中重新登录校园账户。', 'authentication')
                else:error = fail('图书馆自动登录衔接尚未完成，请稍后再试。', 'not_ready', True)
                if probe:error.library_probe = probe
                raise error
            time.sleep(.1)

    def _call(self, profile, action, arguments, *, cancel_check=None):
        profile = validate_profile(profile)
        web = self.provider()
        if callable(getattr(web, 'for_site', None)):
            web = web.for_site(TARGET, profile)
        lease = getattr(web, 'profile_lease', None)
        with lease(profile, cancel_check=cancel_check) if callable(lease) else nullcontext():
            return self._call_in_profile(web, profile, action, arguments, cancel_check=cancel_check)

    def _call_in_profile(self, web, profile, action, arguments, *, cancel_check=None):
        read_only = action in {'bookings', 'availability', 'reconcile'}
        if not read_only:
            state = next((row for row in web.status().get('states', []) if row.get('profile') == profile), {})
            if state.get('site') != TARGET or state.get('phase') not in {'loaded', 'opening', 'authenticating'}:
                web.open(TARGET, profile)
        gate = FacilityRequestGate(web.root) if getattr(web, 'root', None) is not None else None
        if read_only:
            self._wait_for_read_auth(web, profile, cancel_check)

        def request():
            # 认证等待与RPC持有同一账户导航租约；限流请求租约仍只覆盖实际传输。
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
                   'category', 'retryable', 'retry_after_seconds', 'message', 'submitted', 'auth_verified',
                   'rejection_verified', 'official_code', 'reason_code', 'reason_source',
                   'area_resolution', 'personal_booking_check'}
        allowed.update({'endable', 'cancellation_mode', 'ended', 'actual_end_time', 'actual_end_date', 'booking_fingerprint'})
        output = {key: value for key, value in result.items() if key in allowed}
        if output.get('reason_source') not in {'official_response', 'application_precheck'}:
            output.pop('reason_source', None)
        if output.get('reason_code') not in {'official_business_reason', 'official_reason_unavailable', 'personal_booking_check_incomplete'}:
            output.pop('reason_code', None)
        resolution = output.get('area_resolution')
        if type(resolution) is dict:
            output['area_resolution'] = {key: value for key, value in resolution.items()
                if key in {'requested', 'area', 'area_id', 'source', 'verified', 'matched_by'}
                and type(value) in (str, bool) and (type(value) is not str or len(value) <= 200)}
        elif resolution is not None:
            output.pop('area_resolution', None)
        check = output.get('personal_booking_check')
        if type(check) is dict:
            keys = {'source', 'records_verified', 'official_rule_verified', 'decision', 'state', 'message'}
            clean = {key: value for key, value in check.items() if key in keys and type(value) in (str, bool)
                     and (type(value) is not str or len(value) <= 300)}
            overlaps = check.get('overlapping_bookings') if type(check.get('overlapping_bookings')) is list else []
            clean['overlapping_bookings'] = [{key: value for key, value in row.items()
                if key in {'booking_id', 'date', 'start_time', 'end_time', 'seat', 'area', 'business_status'}
                and type(value) is str and len(value) <= 200} for row in overlaps[:500] if type(row) is dict]
            output['personal_booking_check'] = clean
        elif check is not None:
            output.pop('personal_booking_check', None)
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
            ('date', 'start_time', 'end_time', 'seat', 'area', 'seat_id', 'area_id', 'booking_id') if key in arguments})

    def inspect_reserve_target(self, profile='default', cancel_check=None, **arguments):
        """固定完整本人目标回读；用于重订预检，保留原预约 operations 不变。"""
        target = _arguments('reserve', arguments)
        return self._call(profile, 'reconcile', dict(write_action='reserve', **target), cancel_check=cancel_check)

    def inspect_existing_reserve(self, profile='default', cancel_check=None, **arguments):
        """只读承接完整本人列表中唯一、准确且有效的已有预约，不改变写账。"""
        target = _arguments('reserve', arguments)
        if not target.get('area') and not target.get('area_id'):
            return None
        read = self._call(profile, 'reconcile', dict(write_action='reserve', **target), cancel_check=cancel_check)
        coverage = read.get('coverage')
        if (read.get('status') != 'verified' or read.get('verified') is not True
                or read.get('reserved') is not True or read.get('auth_verified') is not True
                or read.get('complete_verified') is not True or read.get('has_more') is not False
                or type(coverage) is not dict or coverage.get('account_verified') is not True
                or coverage.get('begin_date') != target['date'] or coverage.get('end_date') != target['date']
                or type(read.get('items')) is not list):
            return None
        fields = ('date', 'start_time', 'end_time', 'seat', 'area', 'seat_id', 'area_id')
        matches = [row for row in read['items'] if type(row) is dict
                   and row.get('ended') is not True
                   and all(row.get(key) == target[key] for key in fields if key in target)]
        if len(matches) != 1:
            return None
        row = matches[0]
        if (row.get('business_status') not in {'approved', 'active', 'scheduled'}
                or read.get('business_status') != row['business_status']
                or row.get('ended') is True
                or type(row.get('booking_id')) is not str
                or not re.fullmatch(r'[0-9]{1,20}', row['booking_id'])
                or type(row.get('owner_fingerprint')) is not str
                or not re.fullmatch(r'[a-f0-9]{64}', row['owner_fingerprint'])
                or any(type(row.get(key)) is not str or not row[key] for key in fields)
                or any(read.get(key) != row.get(key) for key in (*fields, 'booking_id', 'owner_fingerprint'))
                or ('owner_fingerprint' in target and target['owner_fingerprint'] != row['owner_fingerprint'])):
            return None
        return dict(read, action='reserve', submitted=False, existing_booking=True,
                    message='已核实已有预约，不重复提交')

    def prepare_reserve(self, profile='default', cancel_check=None, **arguments):
        normalized = _arguments('reserve', arguments)
        read = self.query(profile, 'availability', cancel_check=cancel_check,
                          **{key: value for key, value in normalized.items() if key in FIELDS})
        if read.get('status') != 'ready' or read.get('verified') is not True:
            raise fail(read.get('message') or '尚未核验可约座位。', read.get('category', 'verification'), read.get('retryable') is True)
        resolution = read.get('area_resolution') or {}
        menu = read.get('areas') if type(read.get('areas')) is list else []
        resolved = (type(resolution) is dict and resolution.get('source') == 'official_menu'
                    and resolution.get('verified') is True and resolution.get('requested') == normalized.get('area')
                    and len([row for row in menu if type(row) is dict and row.get('area_id') == resolution.get('area_id')
                             and row.get('area') == resolution.get('area')]) == 1)
        matches = [row for row in read.get('items', []) if type(row) is dict
                   and row.get('seat') == normalized['seat']
                   and all(row.get(key) == normalized[key] for key in ('seat_id', 'area_id') if key in normalized)
                   and (not normalized.get('area') or normalized['area'] in (row.get('area'), row.get('area_id'))
                        or resolved and row.get('area') == resolution.get('area') and row.get('area_id') == resolution.get('area_id'))]
        if len(matches) != 1:
            raise fail('尚未核验唯一可约座位，请指定区域和准确座位后查询。', 'conflict')
        selected = matches[0]
        if selected.get('available') is not True:
            reasons = selected.get('availability_reasons') or []
            known = {'官网未返回可核验的预约规则', '官网 onlyView 字段当前限制预约',
                     '官网最短预约时长无法核验', '所选时长低于官网最短预约时长',
                     '所选时长超过官网最长预约时长', '官网未返回开放时段',
                     '所选时间不在已核验的可预约开放时段内', '官网占用时段无法核验',
                     '所选时间与已有占用冲突'}
            message = '；'.join(reason for reason in reasons if type(reason) is str and reason in known)
            raise fail(message or '当前座位未通过可约性核验，本次未发送预约。', 'conflict')
        if any(type(selected.get(key)) is not str or not selected[key]
               for key in ('seat_id', 'area_id', 'area', 'revision', 'owner_fingerprint')):
            raise fail('官网未返回完整的座位核验信息，本次未发送预约。', 'verification')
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
        if selected.get('cancellable') is not True and selected.get('endable') is not True:
            raise fail('官网未确认该预约可取消，本次未发送取消请求。', 'conflict')
        for key in ('date', 'start_time', 'end_time', 'seat', 'revision', 'owner_fingerprint', 'booking_fingerprint'):
            if key in normalized and normalized[key] != selected.get(key):
                raise fail('预约目标或状态已改变，请重新读取。', 'conflict')
        result = {key: selected[key] for key in PREPARED_FIELDS if key in selected}
        if selected.get('endable') is True and selected.get('cancellable') is not True:
            result.update(cancellation_mode='end_early', endable=True)
        return result

    @staticmethod
    def _scope(profile, action, normalized):
        identity_fields = ('owner_fingerprint', 'date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id', 'booking_id')
        return hashlib.sha256(json.dumps(dict(profile=profile, action=action,
                    **{key: normalized[key] for key in identity_fields if key in normalized}),
                    ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

    def _reconcile(self, profile, action, normalized, cancel_check=None, prior=None):
        try:
            result = self._call(profile, 'reconcile', dict(write_action=action, **normalized), cancel_check=cancel_check)
        except CampusWebError as exc:
            result = dict(status='unknown', verified=False, category=exc.category,
                          message='本次只读核对尚未完成，已保留原请求，不重复预约。')
        result['action'] = action
        if result.get('verified') is not True or result.get('status') != 'verified':
            result.update(status='unknown', verified=False, reserved=False, cancelled=False)
            result.pop('submitted', None)  # A GET failure cannot prove the original POST was unsent.
            if prior and prior.get('submitted') is True:
                result['submitted'] = True
            if prior and prior.get('category') and prior['category'] != 'rejected':
                result.setdefault('category', prior['category'])
            if result.get('category') == 'rejected' and not (result.get('rejection_verified') is True
                    and type(result.get('official_code')) is int):
                result['category'] = 'verification'
            result.setdefault('category', 'verification')
            result['message'] = '软件尚未确认历史预约结果，本次只读核对，没有重新提交预约。'
        return result

    def reconcile(self, profile='default', action='reserve', request_id=None, cancel_check=None, **prepared):
        """只读核对原目标；已有未知登记不会因查不到记录而释放。"""
        profile = validate_profile(profile)
        if action not in {'reserve', 'cancel'}:
            raise fail('核对只支持预约和取消原目标。')
        normalized = _arguments(action, prepared)
        if request_id is not None and (type(request_id) is not str or not re.fullmatch(r'[a-f0-9]{32}', request_id)):
            raise fail('预约请求标识无效。')
        required = ('owner_fingerprint', 'date', 'start_time', 'end_time', 'seat')
        if any(key not in normalized for key in required):
            raise fail('请使用原请求的准确目标和账户核验信息。', 'conflict')
        if action == 'reserve' and any(key not in normalized for key in ('seat_id', 'area_id')):
            raise fail('核对预约需要原请求的座位和区域编号。', 'conflict')
        scope = self._scope(profile, action, normalized)
        with self.lock:
            with self._db() as db:
                row = db.execute('SELECT identity,scope,result,command FROM operations WHERE identity=? OR scope=?',
                                 (request_id, scope)).fetchone()
                if row and row[1] != scope:
                    raise fail('同一请求不能变更预约目标。', 'forbidden')
            original = json.loads(row[3]) if row and row[3] else normalized
            result = self._reconcile(profile, action, original, cancel_check, json.loads(row[2]) if row else None)
            if row:
                with self._db() as db:
                    descendants = action == 'reserve' and db.execute(
                        "SELECT 1 FROM reserve_retry_attempts WHERE scope=? UNION ALL SELECT 1 FROM reserve_rebook_attempts WHERE scope=? AND kind='write' LIMIT 1",
                        (scope, scope)).fetchone()
                    if result.get('verified') is True and not descendants:
                        db.execute('UPDATE operations SET result=? WHERE identity=?',
                                   (json.dumps(result, ensure_ascii=False), row[0]))
                    if action == 'cancel':
                        self._record_cancel_receipt(db, row[0], original, result)
            return result

    @staticmethod
    def _record_cancel_receipt(db, identity, command, result):
        if (result.get('status') == 'verified' and result.get('verified') is True
                and result.get('cancelled') is True and result.get('booking_id') == command.get('booking_id')):
            db.execute('INSERT OR IGNORE INTO verified_cancel_receipts VALUES(?,?,?)',
                       (identity, json.dumps(command, ensure_ascii=False), json.dumps(result, ensure_ascii=False)))

    def _rebook_snapshot(self, db, scope, base):
        retry = db.execute('SELECT rowid,identity,command,result,state FROM reserve_retry_attempts '
                           'WHERE scope=? ORDER BY rowid DESC LIMIT 1', (scope,)).fetchone()
        rebook = db.execute("SELECT rowid,identity,command,result,state,observed_retry_rowid FROM reserve_rebook_attempts "
                            "WHERE scope=? AND kind='write' ORDER BY rowid DESC LIMIT 1", (scope,)).fetchone()
        retry_rowid, rebook_rowid = retry[0] if retry else 0, rebook[0] if rebook else 0
        if rebook and (not retry or retry_rowid <= rebook[5]):
            latest = rebook[1:5]
        elif retry:
            latest = retry[1:5]
        else:
            latest = (base[0], base[3], base[2], 'original')
        return latest, retry_rowid, rebook_rowid

    def _rebook_cancelled(self, db, profile, scope, latest):
        command = json.loads(latest[1]) if latest[1] else None
        result = json.loads(latest[2])
        if (type(command) is not dict or result.get('status') != 'verified'
                or result.get('verified') is not True or result.get('reserved') is not True
                or type(result.get('booking_id')) is not str
                or not re.fullmatch(r'[0-9]{1,20}', result['booking_id'])):
            return False
        booking = result['booking_id']
        proofs = db.execute('SELECT command,result FROM verified_cancel_receipts').fetchall()
        proofs += db.execute('SELECT command,result FROM operations WHERE command IS NOT NULL').fetchall()
        for encoded, payload in proofs:
            target, proof = json.loads(encoded), json.loads(payload)
            if (type(target) is not dict or target.get('booking_id') != booking
                    or proof.get('booking_id') != booking or proof.get('status') != 'verified'
                    or proof.get('verified') is not True or proof.get('cancelled') is not True):
                continue
            has_original = 'booking_fingerprint' in result
            has_command = 'booking_fingerprint' in target
            has_receipt = 'booking_fingerprint' in proof
            if has_original or has_command or has_receipt:
                fingerprint = result['booking_fingerprint'] if has_original else target.get('booking_fingerprint')
                if (type(fingerprint) is not str or not re.fullmatch(r'[a-f0-9]{64}', fingerprint)
                        or not has_command or not has_receipt
                        or target['booking_fingerprint'] != fingerprint or proof['booking_fingerprint'] != fingerprint):
                    continue
            reserve_target = {key: value for key, value in target.items() if key != 'booking_id'}
            if (self._scope(profile, 'reserve', reserve_target) == scope
                    and all(target.get(key) == command.get(key) for key in
                            ('owner_fingerprint', 'date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id'))):
                return True
        return False

    def _save_rebook_result(self, identity, result, *, read_only=False):
        with self._db() as db:
            db.execute("UPDATE reserve_rebook_attempts SET result=?,state=CASE WHEN kind='readonly' THEN 'readonly' WHEN ? AND state='sending' THEN state ELSE ? END,updated_at=? WHERE identity=?",
                       (json.dumps(result, ensure_ascii=False), read_only, result.get('status', 'unknown'), time.time(), identity))

    def _read_rebook_attempt(self, profile, attempt, cancel_check):
        command = json.loads(attempt[1])
        result = self._reconcile(profile, 'reserve', command, cancel_check, json.loads(attempt[2]))
        self._save_rebook_result(attempt[0], result, read_only=True)
        return result

    def _new_rebook(self, profile, scope, request_id, normalized, base, latest, observed_retry, observed_rebook, cancel_check):
        read = self._call(profile, 'reconcile', dict(write_action='reserve', **normalized), cancel_check=cancel_check)
        if not self._retry_absence_verified(read, normalized, allow_ended_history=True):
            raise fail('完整本人查询尚未确认已取消目标为空，本次没有重新预约。', 'conflict')
        fresh = self.prepare_reserve(profile, cancel_check=cancel_check,
            **{key: value for key, value in normalized.items() if key in FIELDS or key == 'topic'})
        if (self._scope(profile, 'reserve', fresh) != scope or any(fresh.get(key) != normalized.get(key)
                for key in ('owner_fingerprint', 'date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id'))):
            raise fail('重新预约的账户或准确座位已改变，本次没有提交。', 'conflict')
        if cancel_check and cancel_check():
            raise fail('重新预约已取消，本次没有提交。', 'cancelled')
        initial = dict(status='unknown', verified=False, action='reserve', message='新的预约请求已登记，等待核验，不重复提交。')
        with self._db() as db:
            attempt = db.execute('SELECT identity,command,result FROM reserve_rebook_attempts WHERE identity=?', (request_id,)).fetchone()
            if not attempt:
                current, retry_rowid, rebook_rowid = self._rebook_snapshot(db, scope, base)
                if (retry_rowid != observed_retry or rebook_rowid != observed_rebook or current[0] != latest[0]
                        or not self._rebook_cancelled(db, profile, scope, current)
                        or db.execute('SELECT 1 FROM operations WHERE identity=?', (request_id,)).fetchone()
                        or db.execute("SELECT 1 FROM reserve_retry_attempts WHERE identity=? OR (scope=? AND state='sending')", (request_id, scope)).fetchone()
                        or db.execute("SELECT 1 FROM reserve_rebook_attempts WHERE scope=? AND state='sending'", (scope,)).fetchone()):
                    raise fail('同一目标已有新的预约请求正在核验，本次不重复提交。', 'conflict')
                now = time.time()
                db.execute('INSERT INTO reserve_rebook_attempts VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (request_id, scope, latest[0], json.dumps(fresh, ensure_ascii=False), json.dumps(initial),
                     'write', 'sending', observed_retry, now, now))
        if attempt:
            return self._read_rebook_attempt(profile, attempt, cancel_check)
        result = self._call(profile, 'reserve', dict(request_id=request_id, **fresh), cancel_check=cancel_check)
        self._save_rebook_result(request_id, result)
        if result.get('status') == 'unknown' and result.get('submitted') is not False:
            result = self._reconcile(profile, 'reserve', fresh, cancel_check, result)
            self._save_rebook_result(request_id, result)
        return result

    def register_reserve_retry_authorization(self, profile='default', *, authorization_ref,
                                             original_request_id, trusted_host=False, **prepared):
        """仅可信宿主根据新增用户明确授权登记；此入口不提供给模型。"""
        if trusted_host is not True:
            raise fail('再次预约需要本轮用户明确授权，由可信宿主登记。', 'forbidden')
        profile = validate_profile(profile)
        if (type(authorization_ref) is not str or not re.fullmatch(r'[A-Za-z0-9_.:-]{8,160}', authorization_ref)
                or type(original_request_id) is not str or not re.fullmatch(r'[a-f0-9]{32}', original_request_id)):
            raise fail('再次预约的授权或原请求标识无效。')
        target = _arguments('reserve', prepared)
        if any(not target.get(key) for key in ('owner_fingerprint', 'seat_id', 'area_id', 'revision')):
            raise fail('再次预约需要原请求的完整准确目标。', 'conflict')
        scope = self._scope(profile, 'reserve', target)
        with self.lock, self._db() as db:
            original = db.execute('SELECT scope,result FROM operations WHERE identity=?', (original_request_id,)).fetchone()
            if not original or original[0] != scope:
                raise fail('再次预约必须绑定已登记的同一账户和准确目标。', 'forbidden')
            row = db.execute('SELECT nonce,scope,profile,original_identity,target,state FROM retry_authorizations '
                             'WHERE authorization_ref=?', (authorization_ref,)).fetchone()
            if row:
                saved = json.loads(row[4])
                if (row[1] != scope or row[2] != profile or row[3] != original_request_id
                        or saved.get('topic') != target.get('topic')):
                    raise fail('同一用户授权不能更换预约目标或用途。', 'forbidden')
                return dict(authorization_nonce=row[0], authorization_ref=authorization_ref, status=row[5])
            prior = json.loads(original[1])
            if prior.get('status') not in {'unknown', 'failed'} or prior.get('verified') is True:
                raise fail('原请求已有核验结果，不能登记未知预约重试。', 'conflict')
            nonce = uuid4().hex
            db.execute('INSERT INTO retry_authorizations VALUES(?,?,?,?,?,?,?,?,?)',
                       (nonce, authorization_ref, scope, profile, original_request_id,
                        json.dumps(target, ensure_ascii=False), original[1], 'authorized', time.time()))
            return dict(authorization_nonce=nonce, authorization_ref=authorization_ref, status='authorized')

    @staticmethod
    def _official_ended_history(row):
        # 仅接受固定官网协议明确返回的结束位与一致业务状态，不能从描述猜测。
        return (type(row) is dict and row.get('ended') is True
                and row.get('business_status') == 'ended'
                and type(row.get('status_code')) is int and row['status_code'] >= 0
                and bool(row['status_code'] & 128)
                and type(row.get('booking_id')) is str
                and re.fullmatch(r'[0-9]{1,20}', row['booking_id']) is not None
                and type(row.get('booking_fingerprint')) is str
                and re.fullmatch(r'[a-f0-9]{64}', row['booking_fingerprint']) is not None)

    @staticmethod
    def _retry_absence_verified(read, target, *, allow_ended_history=False):
        coverage = read.get('coverage')
        if (read.get('auth_verified') is not True or read.get('complete_verified') is not True
                or read.get('has_more') is not False
                or read.get('status') not in ({'ready', 'unknown', 'verified'} if allow_ended_history else {'ready', 'unknown'})
                or (allow_ended_history and read.get('reserved') is True)
                or type(coverage) is not dict or coverage.get('account_verified') is not True
                or coverage.get('begin_date') != target['date'] or coverage.get('end_date') != target['date']
                or type(read.get('items')) is not list):
            return False
        for row in read['items']:
            if (type(row) is not dict or any(type(row.get(key)) is not str or not row[key]
                    for key in ('date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id', 'owner_fingerprint'))
                    or row['owner_fingerprint'] != target['owner_fingerprint']):
                return False
            same_slot = all(row[key] == target[key] for key in ('date', 'start_time', 'end_time'))
            same_device = row['seat_id'] == target['seat_id'] and row['area_id'] == target['area_id']
            same_label = row['seat'] == target['seat'] and row['area_id'] == target['area_id']
            if same_slot and (same_device or same_label):
                if allow_ended_history and LibraryService._official_ended_history(row):
                    continue
                return False
        return True

    def _save_retry_result(self, attempt_id, result, *, read_only=False):
        with self._db() as db:
            db.execute("UPDATE reserve_retry_attempts SET result=?,state=CASE WHEN ? AND state='sending' THEN state ELSE ? END,updated_at=? WHERE identity=?",
                       (json.dumps(result, ensure_ascii=False), read_only, result.get('status', 'unknown'), time.time(), attempt_id))

    def _read_retry_attempt(self, profile, attempt, cancel_check):
        original = json.loads(attempt[1])
        result = self._reconcile(profile, 'reserve', original, cancel_check, json.loads(attempt[2]))
        self._save_retry_result(attempt[0], result, read_only=True)
        return dict(result, attempt_id=attempt[0], retry_authorized=True)

    def retry_reserve(self, profile='default', *, authorization_nonce, request_id,
                      cancel_check=None, **prepared):
        """新增明确授权只允许一次新写；消费后的 nonce 永远只读恢复。"""
        profile = validate_profile(profile)
        if (type(authorization_nonce) is not str or not re.fullmatch(r'[a-f0-9]{32}', authorization_nonce)
                or type(request_id) is not str or not re.fullmatch(r'[a-f0-9]{32}', request_id)):
            raise fail('再次预约需要已登记的授权和尝试标识。', 'forbidden')
        normalized = _arguments('reserve', prepared)
        scope = self._scope(profile, 'reserve', normalized)
        with self.lock:
            with self._db() as db:
                auth = db.execute('SELECT scope,profile,original_identity,target,state FROM retry_authorizations WHERE nonce=?',
                                  (authorization_nonce,)).fetchone()
                if not auth or auth[0] != scope or auth[1] != profile:
                    raise fail('再次预约授权与当前账户或准确目标不一致。', 'forbidden')
                target = json.loads(auth[3])
                if target.get('topic') != normalized.get('topic'):
                    raise fail('再次预约不能更换已授权的用途。', 'forbidden')
                attempt = db.execute('SELECT identity,command,result FROM reserve_retry_attempts WHERE authorization_nonce=?',
                                     (authorization_nonce,)).fetchone()
                observed_attempt = db.execute('SELECT COALESCE(MAX(rowid),0) FROM reserve_retry_attempts WHERE scope=?',
                                              (scope,)).fetchone()[0]
                observed_rebook = db.execute("SELECT COALESCE(MAX(rowid),0) FROM reserve_rebook_attempts WHERE scope=? AND kind='write'",
                                             (scope,)).fetchone()[0]
                if auth[4] == 'consumed' and not attempt:
                    raise fail('授权消费检查点无法核验，本次不发送预约。', 'conflict')
            if attempt:
                return self._read_retry_attempt(profile, attempt, cancel_check)
            read = self._call(profile, 'reconcile', dict(write_action='reserve', **target), cancel_check=cancel_check)
            if not self._retry_absence_verified(read, target):
                raise fail('完整本人查询尚未确认原目标不存在，本次不发送再次预约。', 'conflict')
            fresh = self.prepare_reserve(profile, cancel_check=cancel_check,
                **{key: value for key, value in target.items() if key in FIELDS or key == 'topic'})
            if self._scope(profile, 'reserve', fresh) != scope:
                raise fail('再次预约预检的账户或座位已变化，本次不发送预约。', 'conflict')
            if cancel_check and cancel_check():
                raise fail('再次预约已取消，本次不发送预约。', 'cancelled')
            initial = dict(status='unknown', verified=False, action='reserve',
                           message='本次再次预约已登记，等待核对原目标，不重复发送。')
            with self._db() as db:
                # Another process can consume the same nonce while this one
                # performs GET prechecks; the durable reservation decides.
                attempt = db.execute('SELECT identity,command,result FROM reserve_retry_attempts WHERE authorization_nonce=?',
                                     (authorization_nonce,)).fetchone()
                if not attempt:
                    if (db.execute('SELECT 1 FROM operations WHERE identity=?', (request_id,)).fetchone()
                            or db.execute("SELECT 1 FROM reserve_rebook_attempts WHERE identity=? OR (scope=? AND kind='write' AND (state='sending' OR rowid>?))",
                                          (request_id, scope, observed_rebook)).fetchone()
                            or db.execute('SELECT 1 FROM reserve_retry_attempts WHERE identity=? OR '
                                          '(scope=? AND (state=? OR rowid>?))',
                                          (request_id, scope, 'sending', observed_attempt)).fetchone()):
                        raise fail('已有同目标尝试正在核对或尝试标识已使用，本次不重复预约。', 'conflict')
                    now = time.time()
                    db.execute('INSERT INTO reserve_retry_attempts VALUES(?,?,?,?,?,?,?,?,?)',
                               (request_id, authorization_nonce, scope, auth[2], json.dumps(fresh, ensure_ascii=False),
                                json.dumps(initial, ensure_ascii=False), 'sending', now, now))
                    db.execute("UPDATE retry_authorizations SET state='consumed' WHERE nonce=?", (authorization_nonce,))
            if attempt:
                return self._read_retry_attempt(profile, attempt, cancel_check)
            try:
                result = self._call(profile, 'reserve', dict(request_id=request_id, **fresh), cancel_check=cancel_check)
            except Exception:
                result = dict(status='unknown', verified=False, action='reserve', category='operation_error',
                              message='本次尝试结果尚未确认，已保留检查点，不重复发送。')
            self._save_retry_result(request_id, result)
            if result.get('status') == 'unknown':
                result = self._reconcile(profile, 'reserve', fresh, cancel_check, result)
                self._save_retry_result(request_id, result)
            return dict(result, attempt_id=request_id, retry_authorized=True)

    def _cancel_state_transition(self, profile, request_id, original, prior, cancel_check=None):
        """官网明确拒绝删除后，仅对同一原目标切换一次提前结束；先持久化再发送。"""
        if (prior.get('status') != 'failed' or prior.get('category') != 'rejected'
                or prior.get('rejection_verified') is not True
                or type(prior.get('official_code')) is not int
                or prior.get('submitted') is not True
                or original.get('cancellation_mode') not in {'cancel', 'delete'}):
            return None
        read = self.query(profile=profile, action='bookings', date=original['date'],
                          booking_id=original['booking_id'], cancel_check=cancel_check)
        if (read.get('status') != 'ready' or read.get('source') != SOURCE or read.get('has_more') is not False
                or any(read.get(key) is not True for key in ('verified', 'auth_verified', 'complete_verified'))):
            return None
        matches = [row for row in read.get('items', []) if row.get('booking_id') == original['booking_id']]
        if len(matches) != 1:
            return None
        target = matches[0]
        if (target.get('endable') is not True or target.get('cancellable') is not False
                or target.get('ended') is not False or target.get('cancellation_mode') != 'end_early'
                or not re.fullmatch(r'[a-f0-9]{24}', str(target.get('revision', '')))
                or not re.fullmatch(r'[a-f0-9]{64}', str(original.get('booking_fingerprint', '')))
                or any(target.get(key) != original.get(key) for key in
                       ('booking_id', 'date', 'start_time', 'end_time', 'seat', 'seat_id', 'area_id',
                        'owner_fingerprint', 'booking_fingerprint'))):
            return None
        fresh = {key: target[key] for key in PREPARED_FIELDS if key in target}
        if self._scope(profile, 'cancel', fresh) != self._scope(profile, 'cancel', original):
            return None
        if cancel_check and cancel_check():
            return None
        initial = dict(status='unknown', verified=False, action='cancel', cancel_state_transition=True,
                       message='原目标已切换提前结束，等待核验；不重复发送。')
        with self._db() as db:
            row = db.execute('SELECT result,command FROM operations WHERE identity=?', (request_id,)).fetchone()
            if not row or json.loads(row[0]) != prior or json.loads(row[1]) != original:
                return None
            changed = db.execute('UPDATE operations SET command=?,result=? WHERE identity=? AND result=? AND command=?',
                (json.dumps(fresh, ensure_ascii=False), json.dumps(initial), request_id, row[0], row[1])).rowcount
            if changed != 1:
                return None
        try:
            result = self._call(profile, 'cancel', dict(request_id=request_id, **fresh), cancel_check=cancel_check)
        except Exception:
            result = dict(initial, category='operation_error')
        return fresh, dict(result, cancel_state_transition=True)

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
        scope = self._scope(profile, action, normalized)
        with self.lock:
            replay = retry_replay = rebook_plan = None
            with self._db() as db:
                known = db.execute('SELECT identity,scope,command,result FROM reserve_rebook_attempts WHERE identity=?', (request_id,)).fetchone()
                retry = db.execute('SELECT identity,scope,command,result FROM reserve_retry_attempts WHERE identity=?', (request_id,)).fetchone()
                if known or retry:
                    if action != 'reserve' or (known or retry)[1] != scope:
                        raise fail('同一请求不能变更预约目标。', 'forbidden')
                    if known:
                        replay = (known[0], known[2], known[3])
                    else:
                        retry_replay = (retry[0], retry[2], retry[3])
                existing = db.execute('SELECT identity,scope,result,command FROM operations WHERE identity=? OR scope=?', (request_id, scope)).fetchone()
                if existing and existing[1] != scope:
                    raise fail('同一请求不能变更预约目标。', 'forbidden')
                if not replay and not retry_replay and action == 'reserve' and existing and existing[0] != request_id:
                    latest, observed_retry, observed_rebook = self._rebook_snapshot(db, scope, existing)
                    if self._rebook_cancelled(db, profile, scope, latest):
                        rebook_plan = (existing, latest, observed_retry, observed_rebook)
                    else:
                        command = json.loads(latest[1]) if latest[1] else normalized
                        now = time.time()
                        db.execute('INSERT INTO reserve_rebook_attempts VALUES(?,?,?,?,?,?,?,?,?,?)',
                            (request_id, scope, latest[0], json.dumps(command, ensure_ascii=False), latest[2],
                             'readonly', 'readonly', observed_retry, now, now))
                        replay = (request_id, json.dumps(command, ensure_ascii=False), latest[2])
                if replay or retry_replay or rebook_plan:
                    prior = None
                elif existing:
                    if existing[1] != scope:
                        raise fail('同一请求不能变更预约目标。', 'forbidden')
                    request_id = existing[0]
                    prior = json.loads(existing[2])
                    original = json.loads(existing[3]) if existing[3] else normalized
                else:
                    prior = None
                    initial = dict(status='unknown', verified=False, action=action,
                                   message='该请求已经登记，等待核对原目标，不重复写入。')
                    db.execute('INSERT INTO operations(identity,scope,result,command) VALUES(?,?,?,?)',
                               (request_id, scope, json.dumps(initial), json.dumps(normalized, ensure_ascii=False)))
            if replay:
                return self._read_rebook_attempt(profile, replay, cancel_check)
            if retry_replay:
                return self._read_retry_attempt(profile, retry_replay, cancel_check)
            if rebook_plan:
                return self._new_rebook(profile, scope, request_id, normalized, *rebook_plan, cancel_check)
            if prior is not None:
                # 未知写只能查询原目标；即使进程重启仍不重新提交。
                transition = self._cancel_state_transition(profile, request_id, original, prior, cancel_check) if action == 'cancel' else None
                if transition:
                    original, result = transition
                    if result.get('status') == 'unknown':
                        result = self._reconcile(profile, action, original, cancel_check, result)
                else:
                    result = self._reconcile(profile, action, original, cancel_check, prior)
            else:
                result = self._call(profile, action, dict(request_id=request_id, **normalized), cancel_check=cancel_check)
                if action == 'cancel' and result.get('rejection_verified') is True:
                    with self._db() as db:
                        db.execute('UPDATE operations SET result=? WHERE identity=?', (json.dumps(result, ensure_ascii=False), request_id))
                    transition = self._cancel_state_transition(profile, request_id, normalized, result, cancel_check)
                    if transition:
                        normalized, result = transition
                not_sent = result.get('submitted') is False
                if result.get('status') == 'unknown' and not not_sent:
                    # Preserve the write result before a separate GET; a crash
                    # during reconciliation must never permit another POST.
                    with self._db() as db:
                        db.execute('UPDATE operations SET result=? WHERE identity=?',
                                   (json.dumps(result, ensure_ascii=False), request_id))
                    result = self._reconcile(profile, action, normalized, cancel_check, result)
            with self._db() as db:
                if prior is None and not_sent:
                    # 已证明写请求未发出时才释放；未知或缺少submitted字段仍保留。
                    db.execute('DELETE FROM operations WHERE identity=?', (request_id,))
                elif prior is None or result.get('verified') is True:
                    descendants = action == 'reserve' and prior is not None and db.execute(
                        "SELECT 1 FROM reserve_retry_attempts WHERE scope=? UNION ALL SELECT 1 FROM reserve_rebook_attempts WHERE scope=? AND kind='write' LIMIT 1",
                        (scope, scope)).fetchone()
                    if not descendants:
                        db.execute('UPDATE operations SET result=? WHERE identity=?', (json.dumps(result, ensure_ascii=False), request_id))
                if action == 'cancel':
                    self._record_cancel_receipt(db, request_id, original if prior is not None else normalized, result)
            return result

    def reserve(self, profile='default', request_id=None, cancel_check=None, **prepared):
        return self._write(profile, 'reserve', request_id, prepared, cancel_check)

    def cancel(self, profile='default', request_id=None, cancel_check=None, **prepared):
        return self._write(profile, 'cancel', request_id, prepared, cancel_check)
