"""预授权设施任务的预约适配。写请求只由监测引擎调用，未知结果仅回读。"""
from __future__ import annotations

import hashlib
import json
import re
import threading

from .campus_facilities import validate, fail, FacilityRequestGate
from contextlib import nullcontext
from .campus_web import CampusWebError, validate_profile

TARGETS = {'library_seat', 'library_space', 'meeting'}


def _plan(raw):
    if type(raw) is not dict or raw.get('target') not in TARGETS:
        raise fail('预约目标无效。')
    validate_profile(raw.get('profile', 'default'))
    validate('check', dict(room='scope', date=raw.get('date'), start_time=raw.get('start_time'), end_time=raw.get('end_time')))
    duration = raw.get('duration_minutes', 60)
    if type(duration) is not int or not 1 <= duration <= 720: raise fail('预约时长无效。')
    preferences = raw.get('preferences', {})
    if type(preferences) is not dict or set(preferences) - {'campus', 'area', 'room'}:
        raise fail('预约位置偏好无效。')
    if any(type(value) is not str or len(value) > 100 for value in preferences.values()):
        raise fail('预约位置偏好无效。')
    details = raw.get('booking_details', {})
    if type(details) is not dict or set(details) - {'phone', 'topic', 'participants'}:
        raise fail('预约补充信息无效。')
    for key in ('phone', 'topic'):
        if key in details and (type(details[key]) is not str or len(details[key]) > 200):
            raise fail('预约补充信息无效。')
    people = details.get('participants', [])
    if type(people) is not list or len(people) > 30:
        raise fail('预约参会人信息无效。')
    for person in people:
        if type(person) is not dict or set(person) - {'jaccount', 'name'} or not person.get('jaccount'):
            raise fail('预约参会人信息无效。')
        if any(type(value) is not str or not value or len(value) > 100 for value in person.values()):
            raise fail('预约参会人信息无效。')
    if 'scan_cursor' in raw and (type(raw['scan_cursor']) is not int or not 0<=raw['scan_cursor']<=10000):
        raise fail('监测查询进度无效。')
    return {key: raw[key] for key in ('id', 'target', 'mode', 'profile', 'date', 'start_time', 'end_time',
            'duration_minutes', 'preferences', 'booking_details', 'grant', 'grant_scope','scan_cursor') if key in raw}


def _candidate(plan, candidate):
    if type(candidate) is not dict or candidate.get('verified') is not True or candidate.get('target') != plan['target']:
        raise fail('预约候选尚未核验。')
    if type(candidate.get('id')) is not str or not candidate['id'] or len(candidate['id']) > 100:
        raise fail('预约候选编号无效。')
    validate('check', dict(room=candidate['id'], date=candidate.get('date'),
                          start_time=candidate.get('start_time'), end_time=candidate.get('end_time')))
    if candidate['date'] != plan['date'] or not plan['start_time'] <= candidate['start_time'] < candidate['end_time'] <= plan['end_time']:
        raise fail('预约候选超出授权时间段。')
    minutes = lambda value: int(value[:2]) * 60 + int(value[3:])
    if minutes(candidate['end_time']) - minutes(candidate['start_time']) < plan.get('duration_minutes', 60):
        raise fail('预约候选不足授权时长。')
    for key, value in plan.get('preferences', {}).items():
        if candidate.get(key) != value and candidate.get(key + '_id') != value:
            raise fail('预约候选超出授权位置。')


def _grant(plan):
    if plan.get('mode') != 'auto_book' or plan.get('grant') is not True:
        raise fail('该任务未授权自动预约。', 'forbidden')
    if plan.get('grant_scope'):
        fields = ('target', 'mode', 'profile', 'date', 'start_time', 'end_time',
                  'duration_minutes', 'preferences', 'booking_details')
        current = hashlib.sha256(json.dumps({key: plan[key] for key in fields},
            ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        if current != plan['grant_scope']: raise fail('任务授权范围已变化。', 'forbidden')


class BookingService:
    def __init__(self, provider):
        self.provider = provider
        self.lock = threading.RLock()
        self.writes = {}

    def _call(self, action, plan, candidate=None, request_id=None, cancel_check=None):
        web=self.provider();target=plan['target'];profile=plan.get('profile','default')
        if callable(getattr(web, 'for_site', None)):
            web = web.for_site(target, profile)
        lease = getattr(web, 'profile_lease', None)
        with lease(profile, cancel_check=cancel_check) if callable(lease) else nullcontext():
            return self._call_in_profile(web, action, plan, candidate, request_id, cancel_check)

    def _call_in_profile(self, web, action, plan, candidate, request_id, cancel_check):
        target=plan['target'];profile=plan.get('profile','default')
        read_only_library = target == 'library_seat' and action in {'find', 'reconcile'}
        if read_only_library:
            from .campus_library import LibraryService
        gate=FacilityRequestGate(web.root) if getattr(web,'root',None) is not None else None
        def request(*, respect_interval=True):
            with gate.enter(profile,target,interval=30 if action=='find' else 0,
                    respect_interval=action=='find' and respect_interval) if gate else nullcontext():
                output=self._perform(action,plan,candidate,request_id,cancel_check,web=web)
                if gate and output.get('category')=='rate_limited':
                    output['retry_after_seconds']=gate.penalize(profile,target,output.get('retry_after_seconds'))
                elif gate and output.get('status') in {'monitoring','available','booked','awaiting_review'}:
                    gate.succeeded(profile,target)
                return output
        try:
            if read_only_library:
                delay = gate.remaining(profile, target) if gate else 0
                if delay:
                    raise fail('官方服务请求频繁，正在冷却，稍后自动重试。',
                               'rate_limited', True, delay)
                LibraryService._wait_for_read_auth(web, profile, cancel_check)
            output = request()
            if read_only_library and (output.get('status') == 'needs_login'
                    or output.get('category') in {'authentication', 'not_ready'}):
                # 官方身份恢复与业务回读共享同一页面租约，最多重读一次；写请求不走此分支。
                if LibraryService._wait_for_read_auth(web, profile, cancel_check):
                    # 首次认证失败未进行业务扫描，不应让读取间隔阻止同轮恢复。
                    output = request(respect_interval=False)
            return output
        except CampusWebError as exc:
            if exc.category not in {'rate_limited','conflict'}: raise
            delay=getattr(exc,'retry_after_seconds',30)
            if gate and exc.category=='rate_limited': delay=gate.penalize(profile,target,delay)
            return dict(status='failed',available=False,category=exc.category,retryable=True,
                retry_after_seconds=delay,message=str(exc),**({'submitted':False} if action!='reconcile' else {}))

    def _perform(self, action, plan, candidate=None, request_id=None, cancel_check=None, *, web=None):
        web = web if web is not None else self.provider(); target = plan['target']; profile = plan.get('profile', 'default')
        if callable(getattr(web, 'for_site', None)): web = web.for_site(target, profile)
        state = next((row for row in web.status().get('states', []) if row.get('profile') == profile), {})
        if state.get('site') != target or state.get('phase') not in {'loaded', 'opening', 'authenticating'}:
            web.open(target, profile)
        args = dict(operation='facilities_booking_request', action=action, plan=plan)
        if candidate is not None: args['candidate'] = candidate
        if request_id is not None: args['request_id'] = request_id
        try:
            output = web.rpc(target, profile, args, **({'cancel_check': cancel_check} if cancel_check else {}))
        except CampusWebError as exc:
            if exc.category == 'authentication': return dict(status='needs_login', needs_login=True, available=False,
                message='请在右侧官方页面完成登录。', **({'submitted': False} if action != 'reconcile' else {}))
            if action == 'book': return {'status': 'unknown', 'message': '预约回执尚未确认；不重复提交，继续只读核对。'}
            if exc.category == 'not_ready':
                return dict(status='failed', available=False, category='not_ready', retryable=True,
                            message='图书馆页面正在恢复，稍后继续检查。')
            raise
        if type(output) is not dict: raise fail('预约接口返回无效。', 'invalid_response')
        if output.get('error'):
            if output.get('category') == 'authentication': return dict(status='needs_login', needs_login=True, available=False,
                message='请在右侧官方页面完成登录。', **({'submitted': False} if action != 'reconcile' else {}))
            if action == 'book': return {'status': 'unknown', 'message': '预约回执尚未确认；不重复提交，继续只读核对。'}
            if output.get('category') == 'not_ready':
                return dict(status='failed', available=False, category='not_ready', retryable=True,
                            message='图书馆页面正在恢复，稍后继续检查。')
            raise fail('预约查询未完成。', output.get('category', 'invalid_response'),output.get('retryable') is True,
                output.get('retry_after_seconds'))
        # 脚本只返回业务事实；通用模型、UI及监测持久层不接收身份凭据。
        fields = {'status', 'available', 'candidate', 'message', 'receipt', 'needs_login', 'needs_input', 'submitted', 'has_more',
            'category','retryable','retry_after_seconds','scanned_areas','total_areas','scan_cursor'}
        return {key: value for key, value in output.items() if key in fields}

    def find_available(self, plan, cancel_check=None):
        plan = _plan(plan)
        output = self._call('find', plan, cancel_check=cancel_check)
        if output.get('available') is True: _candidate(plan, output.get('candidate'))
        return output

    def book(self, plan, candidate, request_id, cancel_check=None):
        plan = _plan(plan); _grant(plan); _candidate(plan, candidate)
        if type(request_id) is not str or not re.fullmatch('[0-9a-f]{32}', request_id):
            raise fail('预约请求标识无效。')
        # 引擎另持久登记这个ID；适配层也阻止同进程重复发出写请求。
        with self.lock:
            if request_id in self.writes: return dict(self.writes[request_id])
            self.writes[request_id] = {'status': 'unknown', 'message': '同一预约请求已经处理，继续只读核对。'}
        output = self._call('book', plan, candidate, request_id, cancel_check)
        if output.get('status') in {'booked', 'awaiting_review'}:
            receipt = output.get('receipt')
            if type(receipt) is not dict or not receipt.get('id') or receipt.get('verified') is not True:
                output = {'status': 'unknown', 'message': '服务器预约标识尚未回读确认。'}
        with self.lock:
            if output.get('submitted') is False: self.writes.pop(request_id, None)
            else: self.writes[request_id] = dict(output)
        return output

    def reconcile(self, plan, request_id, cancel_check=None):
        normalized = _plan(plan)
        candidate = plan.get('candidate')
        if candidate is None: return {'status': 'unknown', 'message': '尚无可核对的预约候选。'}
        _candidate(normalized, candidate)
        return self._call('reconcile', normalized, candidate, request_id, cancel_check)
