"""把已持久化的真实用户重试指令绑定到私有的原座位目标。"""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .agent_runtime.facilities_intent import library_booking_date, library_retry_requested
from .campus_web import CampusWebError, validate_profile
from .models import AIChatMessage, AIChatSession


EXACT_FIELDS = ('date', 'start_time', 'end_time', 'seat', 'area', 'seat_id', 'area_id')
PRIVATE_FIELDS = (*EXACT_FIELDS, 'owner_fingerprint', 'revision')


def _reject(message):
    return CampusWebError(message, category='conflict', retryable=False)


def _eligible(result):
    if (type(result) is not dict or result.get('verified') is True
            or result.get('reserved') is True
            or result.get('status') not in {'unknown', 'failed'}):
        return False
    if result.get('status') == 'failed':
        return result.get('rejection_verified') is True or result.get('submitted') is False
    return True


class CampusLibraryRetryIntent:
    """不接受模型授权参数，不提交预约，也不将 nonce 放进公共消息。"""

    def __init__(self, root, engine, library, binder, *, now_provider=None):
        self.engine, self.library, self.binder = engine, library, binder
        self.now = now_provider or (lambda: datetime.now(ZoneInfo('Asia/Shanghai')))
        directory = Path(root) / 'library-capabilities'
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = directory / 'user-retry-intents.sqlite3'
        with self._db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS targets('
                       'session_id TEXT NOT NULL,profile TEXT NOT NULL,scope TEXT NOT NULL,'
                       'original_identity TEXT NOT NULL,command TEXT NOT NULL,result TEXT NOT NULL,'
                       'message_floor INTEGER NOT NULL,PRIMARY KEY(session_id,profile,scope))')
            db.execute('CREATE TABLE IF NOT EXISTS bindings('
                       'authorization_ref TEXT PRIMARY KEY,session_id TEXT NOT NULL,message_id INTEGER NOT NULL,'
                       'profile TEXT NOT NULL,scope TEXT NOT NULL,original_identity TEXT NOT NULL)')
        self.path.chmod(0o600)

    def _db(self):
        return sqlite3.connect(self.path, timeout=3)

    def _ledger(self, profile, command):
        """scope 由完整私有目标计算；row.command.request_id 不能决定原 identity。"""
        scope = self.library._scope(profile, 'reserve', command)
        with sqlite3.connect(self.library.path.as_uri() + '?mode=ro', uri=True, timeout=3) as db:
            row = db.execute('SELECT identity,scope,result,command FROM operations WHERE scope=?',
                             (scope,)).fetchone()
            if not row or not re.fullmatch(r'[a-f0-9]{32}', row[0]):
                return None
            original = json.loads(row[3]) if row[3] else None
            if (type(original) is not dict
                    or any(original.get(field) != command.get(field)
                           for field in (*EXACT_FIELDS, 'owner_fingerprint'))):
                return None
            # 新尝试已有成功、待审核等核验结果，或者仍在提交中时不能发新授权。
            attempts = db.execute('SELECT state,result FROM reserve_retry_attempts WHERE scope=?', (scope,)).fetchall()
            results = [(state, json.loads(result)) for state, result in attempts]
            blocked = any(state == 'sending' or result.get('reserved') is True
                          or (result.get('submitted') is not False and not _eligible(result))
                          for state, result in results)
        return dict(identity=row[0], scope=row[1], result=json.loads(row[2]), command=original, blocked=blocked)

    def record(self, session_id, profile, command, result):
        """由 broker 记录其私有 command；结果状态以后仍向真实 ledger 复核。"""
        if (type(session_id) is not str or type(command) is not dict or type(result) is not dict
                or command.get('operation') != 'library_reserve' or command.get('topic')
                or any(type(command.get(field)) is not str or not command[field] for field in PRIVATE_FIELDS)):
            return False
        profile = validate_profile(profile)
        with Session(self.engine) as session:
            if session.get(AIChatSession, session_id) is None:
                return False
            floor = int(session.scalar(select(func.max(AIChatMessage.sequence)).where(
                AIChatMessage.session_id == session_id, AIChatMessage.role == 'user')) or 0)
        ledger = self._ledger(profile, command)
        if ledger is None:
            return False
        safe = {field: command[field] for field in PRIVATE_FIELDS}
        flags = {field: result[field] for field in
                 ('status', 'verified', 'reserved', 'submitted', 'rejection_verified', 'category') if field in result}
        with self._db() as db:
            db.execute('INSERT INTO targets VALUES(?,?,?,?,?,?,?) '
                       'ON CONFLICT(session_id,profile,scope) DO UPDATE SET '
                       'original_identity=excluded.original_identity,command=excluded.command,'
                       'result=excluded.result,message_floor=excluded.message_floor',
                       (session_id, profile, ledger['scope'], ledger['identity'],
                        json.dumps(safe, ensure_ascii=False), json.dumps(flags), floor))
        return True

    @staticmethod
    def _is_intent(text):
        # 短再约是普通会话接续，由写账核对原请求；不能隐式领取未知写重试 nonce。
        if type(text) is str and re.fullmatch(r'(?:请|帮我|请帮我)?再(?:预约|预订)(?:一下|下)?',
                                            text.strip().rstrip('。！! ')):
            return False
        return (library_retry_requested(text) and not re.search(
            r'取消|撤销|不重试|不重新|不预约|别|不能|不需要|不用|只(?:查|核)|仅(?:查|核)|查询|查看|解释|说明|描述'
            r'|如何|怎么|为何|为什么|能否|是否|可否|能不能|可以.{0,8}(?:重试|再预约|重新预约)'
            r'|我说过|他说|模型|日志|按钮|提示|显示|[？?]|[“”「」]', text))

    def _matches(self, text, command):
        # 明确改变目标是一次新预约，不借用原请求的重试授权。
        if re.search(r'改|换|另外|其他|其它|另一个|新(?:的)?(?:座位|区域|时间|日期)|提前|推迟', text):
            return False
        date_hint = re.search(r'今天|今日|明天|后天|昨天|昨日|前天|\d{4}[-年/]|\d{1,2}月|\d{1,2}(?:日|号)(?!座)|周|星期', text)
        if date_hint:
            full = re.search(r'(\d{4})/(\d{1,2})/(\d{1,2})', text)
            month_day = re.search(r'(?<!\d)(\d{1,2})月(\d{1,2})(?:日|号)?', text)
            if full:
                try:
                    selected = datetime(*(int(value) for value in full.groups())).date().isoformat()
                except ValueError:
                    return False
            elif month_day and not re.search(r'\d{4}年', text):
                try:
                    selected = datetime(self.now().year, *(int(value) for value in month_day.groups())).date().isoformat()
                except ValueError:
                    return False
            else:
                selected = library_booking_date(text, self.now())
            if selected != command['date']:
                return False
        times = re.findall(r'(?<!\d)(\d{1,2})[:：](\d{2})(?!\d)', text)
        if not times:
            times = [(hour, '30' if half else minute or '00') for hour, half, minute in
                     re.findall(r'(?<!\d)(\d{1,2})点(?:(半)|(\d{1,2})分?)?', text)]
        if not times:
            ranges = re.findall(r'(?<![\d-])(\d{1,2})\s*(?:-|—|~|～|到|至)\s*(\d{1,2})(?![\d-])', text)
            times = [(hour, '00') for pair in ranges for hour in pair]
        if times:
            afternoon = bool(re.search(r'下午|晚上', text))
            normalized = [f'{int(hour) + (12 if afternoon and int(hour) < 12 else 0):02d}:{int(minute):02d}'
                          for hour, minute in times]
            if normalized not in ([command['start_time']], [command['start_time'], command['end_time']]):
                return False
        for marker, lower, upper in (('早上|上午', 0, 12), ('下午', 12, 18), ('晚上', 18, 24), ('中午', 11, 14)):
            if re.search(marker, text) and not lower <= int(command['start_time'][:2]) < upper:
                return False
        for field, label in (('seat_id', r'seat_id|座位ID|座位编号'), ('area_id', r'area_id|区域ID|区域编号'),
                             ('seat', r'(?<!_)\bseat\b|座位号|座号|座位'), ('area', r'(?<!_)\barea\b|区域|馆区')):
            values = re.findall(r'(?:' + label + r')\s*[:：=]?\s*["\']?([\w.-]+)', text, re.I)
            values = [value for value in values if not re.fullmatch(r'预约|重试|重新|一下|同样|不变|再试|的预约', value)]
            if any(value != command[field] for value in values):
                return False
        reverse_seats = re.findall(r'([A-Za-z0-9][A-Za-z0-9_.-]*)\s*(?:号座位|座位)', text)
        if any(value != command['seat'] for value in reverse_seats):
            return False
        codes = re.findall(r'\b[A-Za-z][A-Za-z0-9]*(?:[-_.][A-Za-z0-9]+)+\b', text)
        if any(value not in {'seat_id', 'area_id', 'start_time', 'end_time', command['seat'],
                             command['seat_id'], command['area_id']} for value in codes):
            return False
        locations = re.findall(r'包玉刚(?:馆|图书馆)?|李政道(?:馆|图书馆)?|主馆|徐汇|闵行', text)
        if any(value.replace('图书馆', '').replace('馆', '') not in command['area'] for value in locations):
            return False
        return True

    def authorize(self, session_id, message_id, text):
        """服务在持久 user 行后、执行线程/补充队列前调用。"""
        if type(text) is not str or not self._is_intent(text):
            return None
        if type(session_id) is not str or type(message_id) is not int or message_id <= 0:
            raise _reject('重试授权没有真实用户消息，未发送预约。')
        with Session(self.engine) as session:
            message = session.get(AIChatMessage, message_id)
            if (message is None or message.session_id != session_id or message.role != 'user'
                    or message.content != text or session.get(AIChatSession, session_id) is None):
                raise _reject('重试授权必须来自当前对话已保存的用户消息。')
            sequence = message.sequence
        ref = 'library-user-retry-' + hashlib.sha256(f'{session_id}:{message_id}'.encode()).hexdigest()
        with self._db() as db:
            binding = db.execute('SELECT profile,scope,original_identity FROM bindings WHERE authorization_ref=?', (ref,)).fetchone()
            rows = db.execute('SELECT profile,scope,original_identity,command,result,message_floor FROM targets '
                              'WHERE session_id=?', (session_id,)).fetchall()
        candidates = []
        for profile, scope, identity, encoded, flags, floor in rows:
            command = json.loads(encoded)
            if binding and binding != (profile, scope, identity):
                continue
            ledger = self._ledger(profile, command)
            if ledger is None or ledger['identity'] != identity:
                continue
            if not binding and (sequence <= floor or not _eligible(json.loads(flags))
                                or not _eligible(ledger['result']) or ledger['blocked']):
                continue
            if self._matches(text, command):
                candidates.append((profile, ledger, command))
        if len(candidates) != 1:
            raise _reject('没有唯一可重试的原预约目标，请明确原日期、时段和座位；未发送预约。')
        profile, ledger, original = candidates[0]
        exact = {field: original[field] for field in EXACT_FIELDS}
        # 所有网络等待均在数据库事务/全局锁之外；prepare 只有只读 availability。
        fresh = self.library.prepare_reserve(profile, **exact)
        if (any(fresh.get(field) != original[field] for field in (*EXACT_FIELDS, 'owner_fingerprint'))
                or not fresh.get('revision')):
            raise _reject('当前账户或原预约目标已改变，未登记重试授权。')
        authorization = self.library.register_reserve_retry_authorization(profile,
            authorization_ref=ref, original_request_id=ledger['identity'], trusted_host=True, **fresh)
        self.binder(session_id, profile, exact, authorization['authorization_nonce'], trusted_host=True)
        with self._db() as db:
            db.execute('INSERT OR IGNORE INTO bindings VALUES(?,?,?,?,?,?)',
                       (ref, session_id, message_id, profile, ledger['scope'], ledger['identity']))
        return dict(registered=True, **exact)
