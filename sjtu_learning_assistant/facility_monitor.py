"""校园设施订阅：持久计划、可取消调度和一次性预授权预约。

查询适配和预约适配由宿主注入，UI、调度器使用同一状态机。
预约请求先持久登记，断线/崩溃后仅核对回执，不重发写请求。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from .campus_facilities import FacilityRequestGate, rate_limited

TZ = dt.timezone(dt.timedelta(hours=8))
TARGETS = frozenset({'library_seat', 'library_space', 'meeting'})
TERMINAL = frozenset({'booked', 'awaiting_review', 'expired'})
WRITING = frozenset({'booking', 'unknown'})
ACTIVE = frozenset({'monitoring', 'available', 'needs_login', 'needs_input', 'failed', 'unknown'})


class MonitorError(ValueError):
    pass


def _time(value):
    if type(value) is not str or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value):
        raise MonitorError('请输入有效的 HH:mm 时间。')
    return dt.time.fromisoformat(value)


def _scope(plan):
    fields = ('target', 'mode', 'profile', 'date', 'start_time', 'end_time',
              'duration_minutes', 'preferences', 'booking_details')
    return hashlib.sha256(json.dumps({k: plan[k] for k in fields},
        ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def validate_plan(raw, now):
    if type(raw) is not dict or set(raw) - {'id', 'target', 'mode', 'profile', 'date',
            'start_time', 'end_time', 'duration_minutes', 'refresh_seconds',
            'preferences', 'booking_details', 'grant'}:
        raise MonitorError('监测任务包含不支持的字段。')
    plan = dict(raw)
    if 'grant' in plan and type(plan['grant']) is not bool:
        raise MonitorError('自动预约授权必须由明确确认提供。')
    if plan.get('target') not in TARGETS or plan.get('mode') not in {'notify', 'auto_book'}:
        raise MonitorError('请选择监测目标和提醒或预约方式。')
    plan.setdefault('profile', 'default')
    if plan['profile'] not in {'default', 'secondary'}:
        raise MonitorError('请选择默认账户或备用账户。')
    try:
        date = dt.date.fromisoformat(plan.get('date', ''))
        if date.isoformat() != plan['date']: raise ValueError()
    except (ValueError, TypeError):
        raise MonitorError('请选择有效日期。') from None
    start = _time(plan.get('start_time')); end = _time(plan.get('end_time'))
    start_at = dt.datetime.combine(date, start, TZ)
    end_at = dt.datetime.combine(date, end, TZ)
    if end_at <= start_at or end_at <= now:
        raise MonitorError('监测时间段必须尚未结束，且结束时间晚于开始时间。')
    plan.setdefault('duration_minutes', 60); plan.setdefault('refresh_seconds', 60)
    duration = plan['duration_minutes']; refresh = plan['refresh_seconds']
    if type(duration) is not int or not 1 <= duration <= 720 or start_at + dt.timedelta(minutes=duration) > end_at:
        raise MonitorError('预约时长必须能完整放入给定时间段。')
    if type(refresh) is not int or not 30 <= refresh <= 600:
        raise MonitorError('监测间隔须为30至600秒。')
    prefs = plan.setdefault('preferences', {})
    if type(prefs) is not dict or set(prefs) - {'campus', 'area', 'room'}:
        raise MonitorError('位置偏好格式不正确。')
    for key, value in prefs.items():
        if type(value) is not str or len(value.strip()) > 100 or any(ord(c) < 32 for c in value):
            raise MonitorError('位置偏好须为简短馆舍、区域或房间名称。')
    plan['preferences'] = {k: v.strip() for k,v in prefs.items() if v.strip()}
    details = plan.setdefault('booking_details', {})
    if type(details) is not dict or set(details) - {'phone', 'topic', 'participants'}:
        raise MonitorError('预约补充信息格式不正确。')
    for key in ('phone', 'topic'):
        if key in details and (type(details[key]) is not str or len(details[key]) > 200 or '\x00' in details[key]):
            raise MonitorError('预约补充信息应使用简短文字。')
    if 'participants' in details:
        people = details['participants']
        if type(people) is not list or len(people) > 30:
            raise MonitorError('参会人列表无效。')
        for person in people:
            if type(person) is not dict or set(person) - {'jaccount', 'name'}:
                raise MonitorError('请填写参会人账号及姓名。')
            if any(type(v) is not str or not v.strip() or len(v) > 100 for v in person.values()) or not person.get('jaccount'):
                raise MonitorError('请填写有效参会人账号及姓名。')
    if plan['mode'] == 'auto_book' and plan.get('grant') is not True:
        raise MonitorError('请先确认仅在本任务时间段与位置范围内自动预约一次。')
    plan['grant'] = plan['mode'] == 'auto_book' and plan.get('grant') is True
    plan['grant_scope'] = _scope(plan) if plan['grant'] else None
    return plan


class FacilityMonitorService:
    def __init__(self, root, availability, booking, *, notifier=None, now=None):
        self.root = Path(root) / 'facility-monitor'
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root / 'tasks.sqlite3'
        self.availability = availability
        self.booking = booking
        self.notifier = notifier
        self.now = now or (lambda: dt.datetime.now(TZ))
        self.gate = FacilityRequestGate(root, clock=lambda:self.now().timestamp())
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.wake = threading.Event()
        self.checking = set()
        self.checking_scopes = set()
        self.thread = None
        with self._db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, body TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, body TEXT NOT NULL, ack INTEGER NOT NULL DEFAULT 0)')
            # 进程曾在写请求期间终止：不能在重启时重复预约。
            for row in db.execute('SELECT id,body FROM tasks').fetchall():
                task = json.loads(row[1])
                if task.get('state') == 'booking':
                    task.update(state='unknown', message='上次提交中断，正在核对预约回执，不重复提交。', next_check_at=self._iso())
                    self._put(db, task)
                elif task.get('state') in {'needs_input','failed'} and task.get('error_category')!='rate_limited' and not task.get('request_id') and rate_limited(
                        {'code':-1,'message':task.get('last_error') or task.get('message')}):
                    delay=self.gate.penalize(task['profile'],task['target'])
                    task.update(state='failed',error_category='rate_limited',retryable=True,retry_after_seconds=delay,
                        message='官方服务请求频繁，已暂停查询，冷却后会自动重试。',
                        next_check_at=(self.now().astimezone(TZ)+dt.timedelta(seconds=delay)).isoformat())
                    self._put(db,task)
            # 历史限流被误记成补资料提醒；保留账本，避免重启再次投递，含已删任务。
            for row in db.execute('SELECT id,body FROM events WHERE ack=0').fetchall():
                event=json.loads(row[1])
                if event.get('kind')=='needs_input' and rate_limited({'code':-1,'message':event.get('message')}):
                    db.execute('UPDATE events SET ack=1 WHERE id=?',(row[0],))
        self.path.chmod(0o600)

    @contextmanager
    def _db(self):
        with self.lock:
            db = sqlite3.connect(self.path, timeout=5)
            try:
                db.execute('PRAGMA journal_mode=WAL')
                db.execute('PRAGMA busy_timeout=5000')
                with db: yield db
            finally: db.close()

    def _iso(self): return self.now().astimezone(TZ).isoformat()

    @staticmethod
    def _put(db, task):
        db.execute('INSERT OR REPLACE INTO tasks(id,body) VALUES(?,?)',
                   (task['id'], json.dumps(task, ensure_ascii=False)))

    @staticmethod
    def _get(db, identity):
        row = db.execute('SELECT body FROM tasks WHERE id=?', (identity,)).fetchone()
        if row is None: raise MonitorError('监测任务不存在或已删除。')
        return json.loads(row[0])

    def list(self):
        with self._db() as db:
            tasks = [json.loads(row[0]) for row in db.execute('SELECT body FROM tasks ORDER BY rowid DESC')]
            events = [json.loads(row[0]) for row in db.execute('SELECT body FROM events WHERE ack=0 ORDER BY rowid LIMIT 100')]
        return {'tasks': [self._public(t) for t in tasks], 'events': events,
                'running': self.thread is not None and self.thread.is_alive(),
                'scope': '应用运行期间持续监测，休眠或退出期间暂停；重启后恢复未结束任务。',
                'checked_at': self._iso()}

    @staticmethod
    def _public(task):
        # 不向通用模型暴露授权内部凭据；UI可回填用户自己填写的补充信息。
        return {k:v for k,v in task.items() if k not in {'grant_scope', 'request_id', 'candidate_key'}}

    def save(self, raw):
        plan = validate_plan(raw, self.now())
        identity = plan.pop('id', None)
        if identity is not None and (type(identity) is not str or not re.fullmatch('[0-9a-f]{32}', identity)):
            raise MonitorError('监测任务编号无效。')
        with self._db() as db:
            if identity:
                old = self._get(db, identity)
                if old['state'] in WRITING | TERMINAL or old.get('request_id'):
                    raise MonitorError('这项任务已发起预约，请先核对回执；修改范围应新建任务。')
            else:
                # 保存回执丢失后的同范围重试复用原任务；避免双击、重连
                # 或两窗口为同一预授权时间段创建两个自动预约作业。
                for row in db.execute('SELECT body FROM tasks').fetchall():
                    existing = json.loads(row[0])
                    if existing['state'] != 'expired' and _scope(existing) == _scope(plan):
                        return self._public(existing)
                if db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0] >= 20:
                    raise MonitorError('最多保留20项监测任务，请删除已结束任务。')
                old = {}; identity = uuid.uuid4().hex
            plan.update(id=identity, state='monitoring', message='已保存，正在按时间段持续查询。',
                        revision=old.get('revision', 0)+1, created_at=old.get('created_at', self._iso()),
                        updated_at=self._iso(), next_check_at=self._iso(), checked_at=None,
                        last_available=False, receipt=None)
            self._put(db, plan)
        self.wake.set()
        return self._public(plan)

    def ack(self, event_ids):
        if type(event_ids) is not list or len(event_ids) > 100 or any(type(x) is not str or not re.fullmatch('[0-9a-f]{32}', x) for x in event_ids):
            raise MonitorError('提醒编号无效。')
        with self._db() as db:
            db.executemany('UPDATE events SET ack=1 WHERE id=?', [(x,) for x in event_ids])
        return {'acknowledged': len(event_ids)}

    def control(self, identity, action):
        if type(identity) is not str or action not in {'pause', 'resume', 'delete'}:
            raise MonitorError('请选择暂停、恢复或删除监测。')
        with self._db() as db:
            task = self._get(db, identity)
            if task['state'] == 'booking':
                raise MonitorError('预约正在提交，先核对结果；不能中途假定已取消。')
            if action == 'delete':
                db.execute('DELETE FROM tasks WHERE id=?', (identity,))
                return {'deleted': True, 'id': identity}
            if action == 'resume':
                if task['state'] in TERMINAL:
                    raise MonitorError('已结束的任务不能再次预约，请新建监测。')
                task['state'] = 'unknown' if task.get('request_id') else 'monitoring'
                task['message'] = '继续核对已有提交。' if task.get('request_id') else '已恢复监测。'
                task['next_check_at'] = self._iso()
            else:
                task.update(state='paused', message='已暂停监测。')
            task.update(revision=task['revision']+1, updated_at=self._iso())
            self._put(db, task)
        self.wake.set()
        return self._public(task)

    def suspend_profile(self, profile):
        """用户清除网页登录后撤销该profile尚未使用的自动预约授权。"""
        if profile not in {'default','secondary'}: raise MonitorError('网页登录账户无效。')
        with self._db() as db:
            for row in db.execute('SELECT body FROM tasks').fetchall():
                task=json.loads(row[0])
                if task['profile'] != profile or task['state'] in TERMINAL: continue
                task.update(grant=False, grant_scope=None, revision=task['revision']+1,
                    state='unknown' if task.get('request_id') else 'paused',
                    message='网页登录已清除；已有提交需核对，重新预约须再次授权。', updated_at=self._iso())
                self._put(db,task)

    def _event(self, db, task, kind, message):
        event = dict(id=uuid.uuid4().hex, task_id=task['id'], job_id=task['id'],
                     kind=kind, state=kind, title='交大学习助手 · 设施跟踪',
                     message=message, site=task['target'], profile=task['profile'],
                     target='facilities', created_at=self._iso())
        db.execute('INSERT INTO events(id,body) VALUES(?,?)', (event['id'], json.dumps(event, ensure_ascii=False)))
        # 已读事件有界保存；未读事件保留，直到UI确认消费。
        db.execute('DELETE FROM events WHERE ack=1 AND rowid NOT IN (SELECT rowid FROM events ORDER BY rowid DESC LIMIT 200)')
        return event

    def _deliver(self, event):
        if event is None or self.notifier is None: return
        try: delivery = self.notifier.notify(event)
        except Exception: delivery = {'system': {'status': 'failed'}, 'app': {'status': 'queued'}}
        with self._db() as db:
            row = db.execute('SELECT body FROM events WHERE id=?', (event['id'],)).fetchone()
            if row:
                body = json.loads(row[0]); body['delivery'] = delivery
                db.execute('UPDATE events SET body=? WHERE id=?', (json.dumps(body, ensure_ascii=False), event['id']))

    def _cancelled(self, identity, revision):
        if self.stop_event.is_set(): return True
        with self._db() as db:
            try: current = self._get(db, identity)
            except MonitorError: return True
        return current['revision'] != revision or current['state'] == 'paused'

    def check(self, identity, *, force=True):
        with self._db() as db:
            task = self._get(db, identity)
            scope=(task['profile'],task['target'])
            if task['state'] == 'paused' or task['state'] in TERMINAL or identity in self.checking or scope in self.checking_scopes:
                return self._public(task)
            if not force and task['next_check_at'] > self._iso(): return self._public(task)
            delay=self.gate.remaining(*scope)
            if not delay:
                self.checking_scopes.add(scope)
            self.checking.add(identity)
        try:
            if delay:
                return self._finish(task,dict(status='unknown' if task.get('request_id') else 'failed',
                    category='rate_limited',retryable=True,retry_after_seconds=delay,
                    message='官方服务请求频繁，已暂停查询，冷却后会自动重试。'),
                    write=bool(task.get('request_id')),checked=False)
            return self._check(task)
        finally:
            with self.lock:
                self.checking.discard(identity)
                if not delay:self.checking_scopes.discard(scope)

    def _check(self, task):
        identity = task['id']; revision = task['revision']; event = None
        now = self.now().astimezone(TZ)
        end = dt.datetime.fromisoformat(task['date']+'T'+task['end_time']+'+08:00')
        if now >= end:
            if task.get('request_id'):
                # 时间段结束也要继续核对已发出的提交；不能把待核验
                # 的预约当作普通监测过期，更不能重发。
                try:
                    reconcile = getattr(self.booking, 'reconcile', None)
                    result = reconcile(task, task['request_id']) if reconcile else {'status':'unknown'}
                except Exception: result = {'status':'unknown'}
                result.setdefault('message','时间段已结束，已有提交仍待核对，未重复提交。')
                return self._finish(task,result,write=True)
            with self._db() as db:
                current = self._get(db, identity)
                if current['revision'] != revision: return self._public(current)
                current.update(state='expired', message='给定时间段已结束。')
                current.update(checked_at=self._iso(), next_check_at=(now+dt.timedelta(days=365)).isoformat())
                self._put(db, current)
                if current['state'] != task['state']:
                    event=self._event(db,current,current['state'],current['message'])
            self._deliver(event); return self._public(current)
        cancel = lambda: self._cancelled(identity, revision)
        try:
            if task.get('request_id'):
                reconcile = getattr(self.booking, 'reconcile', None)
                result = reconcile(task, task['request_id']) if reconcile else {
                    'status': 'unknown', 'message': '请在官方页面核对已有预约，系统不会重发提交。'}
                return self._finish(task, result, write=True)
            observed = self.availability.find_available(task, cancel_check=cancel)
            if cancel():
                with self._db() as db: return self._public(self._get(db, identity))
            if type(observed) is not dict:
                raise MonitorError('本轮查询未返回有效的可用情况。')
            status = observed.get('status')
            if observed.get('category')=='rate_limited' or status in {'needs_input','failed'} and rate_limited(
                    {'code':-1,'message':observed.get('message')}):
                return self._finish(task,dict(observed,status='failed',category='rate_limited',retryable=True))
            if observed.get('needs_login') is True or status == 'needs_login':
                return self._finish(task, dict(status='needs_login', message='请在同一应用右侧官方网页完成登录。'))
            if status == 'needs_input':
                return self._finish(task,dict(observed,status='failed' if task['mode']=='notify' else 'needs_input'))
            if status=='failed' or observed.get('error'):
                return self._finish(task,dict(observed,status='monitoring' if observed.get('category')=='conflict' else 'failed'))
            self.gate.succeeded(task['profile'],task['target'])
            if observed.get('available') is not True:
                return self._finish(task, dict(observed,status='monitoring', available=False,
                    message=observed.get('message') or '时间段内暂未发现符合偏好的空位。'))
            candidate = observed.get('candidate')
            if type(candidate) is not dict:
                raise MonitorError('空位查询缺少可核对的位置和时段。')
            self._validate_candidate(task, candidate)
            if task['mode'] == 'notify':
                return self._finish(task, dict(observed,status='available', available=True, candidate=candidate,
                    message=self._candidate_message(candidate, '发现符合时间段的空位，可前往预约。')))
            if not task['grant'] or task['grant_scope'] != _scope(task):
                raise MonitorError('自动预约授权与当前任务范围不一致。')
            # 在唯一持久claim之后才调用业务写适配；暂停/编辑竞争不能越过此点。
            with self._db() as db:
                current = self._get(db, identity)
                if current['revision'] != revision or current['state'] == 'paused' or self.stop_event.is_set():
                    return self._public(current)
                if current.get('request_id'): return self._public(current)
                request_id = uuid.uuid4().hex
                current.update(state='booking', request_id=request_id, candidate=candidate,
                               message='已发现空位，正在按预先授权预约一次。', checked_at=self._iso())
                self._put(db, current)
            try: result = self.booking.book(current, candidate, request_id)
            except Exception:
                result = {'status':'unknown', 'message':'提交结果尚未确认，正在核对回执，不重复提交。'}
            return self._finish(current, result, write=True)
        except Exception as exc:
            category = getattr(exc, 'category', '')
            status = 'needs_login' if category in {'authentication','needs_login','session_expired'} else 'failed'
            if category=='conflict': status='monitoring'
            return self._finish(task, dict(status=status,category=category,retryable=getattr(exc,'retryable',False),
                retry_after_seconds=getattr(exc,'retry_after_seconds',None),message=('请在官方页面完成登录，监测会继续检查。'
                if status == 'needs_login' else '本轮查询未完成，会在下个周期继续；可查看官方页面。')))

    @staticmethod
    def _validate_candidate(task, candidate):
        if candidate.get('date') != task['date']:
            raise MonitorError('候选日期超出预授权范围。')
        start = _time(candidate.get('start_time')); end = _time(candidate.get('end_time'))
        duration = int((dt.datetime.combine(dt.date.today(), end)-dt.datetime.combine(dt.date.today(),start)).total_seconds()/60)
        if not (task['start_time'] <= candidate['start_time'] < candidate['end_time'] <= task['end_time']) or duration < task['duration_minutes']:
            raise MonitorError('候选时段超出任务范围或不足预约时长。')
        # 适配必须声明实际匹配结果，不能把全馆菜单剩余数当作时间段可预约证据。
        if candidate.get('verified') is not True:
            raise MonitorError('该空位尚未核验具体时间段。')
        for key, value in task['preferences'].items():
            actual = candidate.get(key)
            if actual != value and candidate.get(key+'_id') != value:
                raise MonitorError('候选位置未匹配用户偏好。')

    @staticmethod
    def _candidate_message(candidate, message):
        name = str(candidate.get('name') or candidate.get('room') or candidate.get('area') or '可用位置')[:100]
        return f"{name} · {candidate['date']} {candidate['start_time']}–{candidate['end_time']}：{message}"

    def _finish(self, task, result, *, write=False, checked=True):
        if type(result) is not dict: result={'status':'unknown' if write else 'failed'}
        category=result.get('category')
        delay=task['refresh_seconds']
        if category=='rate_limited':
            delay=self.gate.penalize(task['profile'],task['target'],result.get('retry_after_seconds'))
            result=dict(result,retryable=True,retry_after_seconds=delay,
                message='官方服务请求频繁，已暂停查询，冷却后会自动重试。')
        elif category=='conflict':
            delay=max(2,min(60,result.get('retry_after_seconds') or 5))
            result=dict(result,message='同一官方服务正在处理查询，稍后自动检查。')
        state = result.get('status', 'unknown' if write else 'failed')
        allowed = {'monitoring','available','needs_login','needs_input','failed','booked','awaiting_review','unknown'}
        if state not in allowed: state = 'unknown' if write else 'failed'
        # 成功必须有服务端回读的实际预约标识；只有dispatched不算完成。
        if state in {'booked','awaiting_review'} and (type(result.get('receipt')) is not dict
                or not result['receipt'].get('id') or result['receipt'].get('verified') is not True):
            state='unknown'
        event = None
        with self._db() as db:
            try: current=self._get(db,task['id'])
            except MonitorError: return {'id':task['id'],'state':'deleted'}
            if current['revision'] != task['revision'] or current['state']=='paused': return self._public(current)
            if current.get('request_id') and not write: return self._public(current)
            previous=current['state']
            if write and result.get('submitted') is False and state in {'needs_input','needs_login','failed','monitoring'}:
                # 只有适配明确确认写请求未发出/服务器确定拒绝时才能
                # 释放claim；超时、断线或无法回读的提交绝不走此分支。
                attempts = current.setdefault('attempts', [])
                attempts.append({'request_id':current.get('request_id'),'state':state,'submitted':False,'checked_at':self._iso()})
                current['attempts'] = attempts[-100:]
                current.pop('request_id', None)
            current.update(state=state, message=str(result.get('message') or {
                'booked':'预约已核验成功。','awaiting_review':'预约已提交，等待审核。','unknown':'提交结果待核对，未重复提交。'
            }.get(state,'正在持续跟踪。'))[:500], checked_at=self._iso() if checked else current.get('checked_at'),
                next_check_at=(self.now().astimezone(TZ)+dt.timedelta(seconds=delay)).isoformat(),
                last_available=result.get('available') is True, updated_at=self._iso())
            current.update(error_category=category or None,retryable=result.get('retryable') is True,
                retry_after_seconds=delay if category in {'rate_limited','conflict'} else None)
            for key in ('has_more','scanned_areas','total_areas','scan_cursor'):
                if key in result: current[key]=result[key]
            if type(result.get('candidate')) is dict: current['candidate']=result['candidate']
            if type(result.get('receipt')) is dict: current['receipt']=result['receipt']
            if category not in {'rate_limited','conflict'} and state not in {'monitoring','booking'} and previous != state:
                event=self._event(db,current,state,current['message'])
            self._put(db,current)
        self._deliver(event)
        return self._public(current)

    def tick(self):
        with self._db() as db:
            tasks = [json.loads(row[0]) for row in db.execute('SELECT body FROM tasks')]
        ran = False
        for task in tasks:
            if self.stop_event.is_set(): break
            if task['state'] in ACTIVE and task['next_check_at'] <= self._iso():
                ran = True
                try: self.check(task['id'], force=False)
                except MonitorError: pass
        if ran and not self.stop_event.is_set():
            with self._db() as db:
                tasks = [json.loads(row[0]) for row in db.execute('SELECT body FROM tasks')]
        now = self.now().astimezone(TZ)
        earliest = None
        for task in tasks:
            if task.get('state') not in ACTIVE:
                continue
            try:
                due = dt.datetime.fromisoformat(str(task.get('next_check_at') or ''))
                if due.tzinfo is None:
                    due = due.replace(tzinfo=TZ)
                delay = (due - now).total_seconds()
            except ValueError:
                delay = 1.0
            if earliest is None or delay < earliest:
                earliest = delay
        if earliest is None:
            return 60.0
        return max(1.0, min(60.0, earliest))

    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive(): return
            if self.stop_event.is_set(): return
            self.thread=threading.Thread(target=self._run,name='sjtu-facility-monitor',daemon=True)
            self.thread.start()

    def _run(self):
        while not self.stop_event.is_set():
            self.wake.clear()
            wait_seconds = 60.0
            try: wait_seconds = float(self.tick() or 60.0)
            except Exception: wait_seconds = 5.0  # 任务错误保留状态，下个周期再查；不重发预约。
            self.wake.wait(wait_seconds)

    def close(self):
        self.stop_event.set(); self.wake.set()
        if self.thread and self.thread is not threading.current_thread(): self.thread.join(timeout=20)
