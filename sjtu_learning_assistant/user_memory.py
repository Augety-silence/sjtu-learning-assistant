"""个人长期偏好与已核验经验；与课程知识、会话历史和业务授权隔离。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import uuid
import threading
import time
from contextlib import contextmanager


FIELDS = {
    'library': {'area', 'seat', 'campus'},
    'study': {'course', 'goal', 'review_style'},
    'interaction': {'answer_style', 'language', 'nickname'},
    'productivity': {'reminder_style', 'work_style'},
}
SOURCES = {'user_explicit', 'verified_behavior'}
MAX_ENTRIES = 100
EXPLICIT_TTL = 365 * 86400
LEARNED_TTL = 90 * 86400


class UserMemoryError(ValueError):
    pass


def is_memory_field(domain, key):
    return (isinstance(domain, str) and domain in FIELDS and isinstance(key, str)
            and (key in FIELDS[domain] or bool(re.fullmatch(r'note_[a-f0-9]{32}', key))))


def _terms(text):
    """只索引当前查询与保存的偏好，不扫描历史会话。"""
    text = re.sub(r'请记住|我喜欢|我希望|我习惯|我更喜欢|我平时|帮我|我的|学习|课程|复习|以后|记忆|偏好|回答|问题|时候|讲解|解释|喜欢|希望|请用|使用', ' ', text.casefold())
    # 常见课程别名只在本地扩展；原文仍按用户输入显示。
    text = re.sub(r'线代|linear algebra', '线性代数', text)
    text = re.sub(r'高数', '高等数学', text)
    text = re.sub(r'\bsql\b', 'sql 数据库', text)
    words = set(re.findall(r'[a-z0-9]{2,}', text))
    for part in re.findall(r'[\u4e00-\u9fff]{2,}', text):
        words.update(part[i:i + 2] for i in range(len(part) - 1))
    return words


def _field(domain, key=None):
    if not isinstance(domain, str) or domain not in FIELDS or key is not None and not is_memory_field(domain, key):
        raise UserMemoryError('记忆类型不支持。')


def _value(domain, key, value):
    _field(domain, key)
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise UserMemoryError('偏好须为1至256字。')
    value = value.strip()
    if '\x00' in value or re.search(r'(?:https?://\S+|api[_ -]?key|cookie|password|(?:access|refresh)[_ -]?token|bearer\s+|sk-[a-z0-9_-]{12,}|密码|验证码|密钥|身份证号|银行卡号)', value, re.I):
        raise UserMemoryError('此信息不能作为个人偏好保存。')
    if domain == 'library' and key == 'area':
        match = re.fullmatch(r'([A-Za-z]\d{3})\s*[-_]?\s*(中区|东区|西区|南区|北区)(?:\s*[（(][A-Za-z][）)])?', value)
        if not match:
            raise UserMemoryError('请保存准确的图书馆区域名称。')
        value = match[1].upper() + match[2]
    if domain == 'library' and key == 'seat':
        if not re.fullmatch(r'[A-Za-z]+\d+(?:[-_][A-Za-z]+)[-_]\d{1,3}', value):
            raise UserMemoryError('请保存准确座位名称。')
        value = value.upper()
    if domain == 'interaction' and key == 'language' and value not in {'中文', '英文', '跟随提问'}:
        raise UserMemoryError('回复语言须为中文、英文或跟随提问。')
    return value


class UserMemoryStore:
    """每个账户独立的有界SQLite；原子修正、版本冲突保护、删除和过期失效。"""
    def __init__(self, root, *, principal='local-user', profile='default', clock=time.time):
        if not isinstance(principal, str) or not principal or len(principal) > 256:
            raise UserMemoryError('记忆用户标识无效。')
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', profile):
            raise UserMemoryError('记忆账户标识无效。')
        root = Path(root)
        if root.is_symlink():
            raise UserMemoryError('记忆目录不能是符号链接。')
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / 'personal-memory.sqlite3'
        if self.path.is_symlink():
            raise UserMemoryError('记忆文件不能是符号链接。')
        self.scope = hashlib.sha256((principal + '\0' + profile).encode()).hexdigest()
        self.profile = profile
        self.clock = clock
        self.lock = threading.RLock()
        with self._db() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS preferences (
                    scope TEXT NOT NULL, domain TEXT NOT NULL, key TEXT NOT NULL,
                    value TEXT NOT NULL, source TEXT NOT NULL, confidence REAL NOT NULL,
                    version INTEGER NOT NULL, updated_at REAL NOT NULL, expires_at REAL NOT NULL,
                    PRIMARY KEY (scope, domain, key));
                CREATE TABLE IF NOT EXISTS memory_settings (
                    scope TEXT NOT NULL, domain TEXT NOT NULL, enabled INTEGER NOT NULL,
                    PRIMARY KEY (scope, domain));
                CREATE TABLE IF NOT EXISTS observations (
                    scope TEXT NOT NULL, domain TEXT NOT NULL, key TEXT NOT NULL,
                    value TEXT NOT NULL, event_id TEXT NOT NULL, observed_at REAL NOT NULL,
                    PRIMARY KEY (scope, domain, key, event_id));
            ''')
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    @contextmanager
    def _db(self):
        with self.lock:
            db = sqlite3.connect(self.path, timeout=5)
            db.row_factory = sqlite3.Row
            try:
                with db:
                    yield db
            finally:
                db.close()

    def _enabled(self, db, domain=None):
        for group in ('*', domain):
            if group is None:
                continue
            row = db.execute('SELECT enabled FROM memory_settings WHERE scope=? AND domain=?', (self.scope, group)).fetchone()
            if row is not None and not row['enabled']:
                return False
        return True

    def enabled(self, domain=None):
        if domain is not None:
            _field(domain)
        with self._db() as db:
            return self._enabled(db, domain)

    def set_enabled(self, enabled, *, domain=None):
        if type(enabled) is not bool:
            raise UserMemoryError('记忆开关无效。')
        if domain is not None:
            _field(domain)
        with self._db() as db:
            db.execute('INSERT INTO memory_settings VALUES (?, ?, ?) ON CONFLICT(scope,domain) DO UPDATE SET enabled=excluded.enabled',
                       (self.scope, domain or '*', int(enabled)))
        return self.list(domain=domain)

    def list(self, *, domain=None, include_expired=False):
        if domain is not None:
            _field(domain)
        if type(include_expired) is not bool:
            raise UserMemoryError('记忆查询参数无效。')
        with self._db() as db:
            clauses, params = ['scope=?'], [self.scope]
            if domain is not None:
                clauses.append('domain=?'); params.append(domain)
            if not include_expired:
                clauses.append('expires_at>?'); params.append(self.clock())
            rows = db.execute('SELECT domain,key,value,source,confidence,version,updated_at,expires_at FROM preferences WHERE '
                              + ' AND '.join(clauses) + ' ORDER BY domain,key LIMIT ?', params + [MAX_ENTRIES]).fetchall()
            enabled = self._enabled(db, domain)
            domains = {group: self._enabled(db, group) for group in FIELDS}
        items = [dict(row, enabled=domains[row['domain']]) for row in rows]
        return dict(enabled=enabled, domain_enabled=domains, items=items, total=len(items), schema_version=1)

    def update(self, domain, key, value, *, source='user_explicit', expected_version=None, ttl_seconds=None):
        if (domain == 'interaction' and key == 'note' and isinstance(value, str)
                and re.fullmatch(r'(?:以后|今后)?(?:请)?(?:叫我|称呼我)[^，。！？?,!]{1,32}', value.strip())):
            key = 'nickname'
        adding = key == 'note'
        if adding:
            key = 'note_' + uuid.uuid4().hex
        if not isinstance(key, str):
            raise UserMemoryError('记忆字段无效。')
        value = _value(domain, key, value)
        if source not in SOURCES:
            raise UserMemoryError('记忆来源无效。')
        if expected_version is not None and (type(expected_version) is not int or expected_version < 0):
            raise UserMemoryError('记忆版本无效。')
        ttl = EXPLICIT_TTL if source == 'user_explicit' else LEARNED_TTL
        if ttl_seconds is not None:
            if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= EXPLICIT_TTL:
                raise UserMemoryError('记忆有效期无效。')
            ttl = ttl_seconds
        now = self.clock()
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            if not self._enabled(db, domain):
                raise UserMemoryError('此类记忆已关闭。')
            old = db.execute('SELECT * FROM preferences WHERE scope=? AND domain=? AND key=?', (self.scope, domain, key)).fetchone()
            if key.startswith('note_'):
                if source != 'user_explicit' or not adding and old is None:
                    raise UserMemoryError('这条记忆已不存在，请刷新。')
                duplicate = db.execute("SELECT key,version FROM preferences WHERE scope=? AND domain=? "
                                       "AND key GLOB 'note_*' AND value=? AND expires_at>? AND key<>?",
                                       (self.scope, domain, value, now, key)).fetchone()
                if duplicate:
                    raise UserMemoryError('已经保存了相同的记忆，无需重复添加。')
            if old and old['expires_at'] <= now and expected_version == 0:
                db.execute('DELETE FROM preferences WHERE scope=? AND domain=? AND key=?', (self.scope, domain, key))
                old = None
            version = old['version'] if old else 0
            if old is None:
                db.execute('DELETE FROM preferences WHERE scope=? AND expires_at<=?', (self.scope, now))
            if old is None and db.execute('SELECT COUNT(*) FROM preferences WHERE scope=?', (self.scope,)).fetchone()[0] >= MAX_ENTRIES:
                raise UserMemoryError('个人记忆已达到上限，请先整理。')
            if expected_version is not None and expected_version != version:
                raise UserMemoryError('记忆已被其他操作修改，请重新读取。')
            if source == 'verified_behavior' and old and old['source'] == 'user_explicit' and old['expires_at'] > now:
                return dict(old, changed=False, protected_explicit=True)
            db.execute('INSERT INTO preferences VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) '
                       'ON CONFLICT(scope,domain,key) DO UPDATE SET value=excluded.value,source=excluded.source,'
                       'confidence=excluded.confidence,version=excluded.version,updated_at=excluded.updated_at,expires_at=excluded.expires_at',
                       (self.scope, domain, key, value, source, 1.0 if source == 'user_explicit' else .8, version + 1, now, now + ttl))
            row = db.execute('SELECT domain,key,value,source,confidence,version,updated_at,expires_at FROM preferences WHERE scope=? AND domain=? AND key=?',
                             (self.scope, domain, key)).fetchone()
        return dict(row, changed=True)

    def delete(self, domain, key, *, expected_version=None):
        _field(domain, key)
        if expected_version is not None and (type(expected_version) is not int or expected_version < 0):
            raise UserMemoryError('记忆版本无效。')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT version FROM preferences WHERE scope=? AND domain=? AND key=?', (self.scope, domain, key)).fetchone()
            if expected_version is not None and (row is None or row['version'] != expected_version):
                raise UserMemoryError('记忆已变化，请重新读取。')
            changed = db.execute('DELETE FROM preferences WHERE scope=? AND domain=? AND key=?', (self.scope, domain, key)).rowcount
            db.execute('DELETE FROM observations WHERE scope=? AND domain=? AND key=?', (self.scope, domain, key))
        return dict(deleted=bool(changed), domain=domain, key=key)

    def clear(self, *, domain=None):
        if domain is not None:
            _field(domain)
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            clauses, params = 'scope=?', [self.scope]
            if domain is not None:
                clauses += ' AND domain=?'; params.append(domain)
            count = db.execute('DELETE FROM preferences WHERE ' + clauses, params).rowcount
            db.execute('DELETE FROM observations WHERE ' + clauses, params)
        return dict(cleared=True, deleted_count=count, domain=domain)

    def recall(self, query, *, domain=None, limit=6, max_chars=1400, context_only=False):
        if not isinstance(query, str) or len(query) > 6000 or type(limit) is not int or not 1 <= limit <= 12:
            raise UserMemoryError('记忆检索参数无效。')
        if type(max_chars) is not int or not 100 <= max_chars <= 4000:
            raise UserMemoryError('记忆上下文预算无效。')
        if domain is not None:
            _field(domain)
        groups = {domain} if domain else {'interaction'}
        inventory = not context_only and bool(domain or re.search(r'记忆|记住了我|已保存|我的偏好', query))
        if domain is None:
            if inventory:
                groups.update(FIELDS)
            if re.search(r'图书馆|座位|主图|常坐|中区|B200', query, re.I): groups.add('library')
            if re.search(r'课程|学习|复习|知识|考试|课件', query): groups.add('study')
            if re.search(r'提醒|任务|日程|安排', query): groups.add('productivity')
        tokens = _terms(query)
        ranked = []
        for item in self.list()['items']:
            if not item['enabled'] or domain and item['domain'] != domain:
                continue
            overlap = len(tokens & _terms(item['value']))
            if item['key'].startswith('note_'):
                # 只在主题匹配或主动查看时召回自由记忆，避免把整份档案塞进每轮对话。
                general = item['domain'] == 'interaction' and re.match(
                    r'^(?:请|以后|今后|以后请|今后请)?(?:跟我说话|每次回答|所有回答|(?:回答|回复)(?:时|都|先|尽量|简|直接|用|不要|请|详细))', item['value'])
                if not (inventory or overlap or general):
                    continue
            elif item['domain'] not in groups and not (item['domain'] == 'study' and overlap):
                continue
            rank = (domain == 'library' and item['key'].startswith('note_'),
                    item['source'] != 'user_explicit', -overlap,
                    item['domain'] == 'interaction', -item['updated_at'])
            ranked.append((rank, item))
        all_items = [item for _, item in sorted(ranked, key=lambda pair: pair[0])]
        selected = []
        for item in all_items:
            candidate = selected + [item]
            if len(candidate) > limit or len(json.dumps(candidate, ensure_ascii=False, separators=(',', ':'))) > max_chars:
                continue
            selected = candidate
        return dict(items=selected, count=len(selected), budget_chars=max_chars,
                    truncated=len(selected) < len(all_items), source='personal_memory', current_facts_verified=False)

    def observe(self, domain, key, value, *, event_id):
        if key not in FIELDS.get(domain, ()):
            raise UserMemoryError('只能学习已核验的结构化偏好。')
        value = _value(domain, key, value)
        if not isinstance(event_id, str) or not event_id or len(event_id) > 256:
            raise UserMemoryError('经验来源标识无效。')
        now = self.clock()
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            if not self._enabled(db, domain):
                return dict(learned=False, disabled=True)
            # 当前用户纠正是最高优先级，行为学习不能覆盖。
            old = db.execute('SELECT source,expires_at FROM preferences WHERE scope=? AND domain=? AND key=?', (self.scope, domain, key)).fetchone()
            if old and old['source'] == 'user_explicit' and old['expires_at'] > now:
                return dict(learned=False, protected_explicit=True)
            db.execute('DELETE FROM observations WHERE scope=? AND observed_at<?', (self.scope, now - LEARNED_TTL))
            added = db.execute('INSERT OR IGNORE INTO observations VALUES (?, ?, ?, ?, ?, ?)',
                               (self.scope, domain, key, value, event_id, now)).rowcount
            if not added:
                return dict(learned=False, duplicate_event=True)
            db.execute('DELETE FROM observations WHERE scope=? AND rowid NOT IN '
                       '(SELECT rowid FROM observations WHERE scope=? ORDER BY observed_at DESC LIMIT 500)', (self.scope, self.scope))
            rows = db.execute('SELECT value,COUNT(*) AS count FROM observations WHERE scope=? AND domain=? AND key=? GROUP BY value',
                              (self.scope, domain, key)).fetchall()
            same = next((row['count'] for row in rows if row['value'] == value), 0)
            # 不把单次座位选择永久化；存在相同次数的冲突偏好时继续积累。
            ready = same >= 2 and all(row['count'] < same for row in rows if row['value'] != value)
            highest = max((row['count'] for row in rows), default=0)
            if not ready and sum(row['count'] == highest for row in rows) > 1:
                # 原来学到的偏好已出现同等证据的矛盾，暂停使用，保留观察继续学习。
                db.execute('DELETE FROM preferences WHERE scope=? AND domain=? AND key=? AND source=?',
                           (self.scope, domain, key, 'verified_behavior'))
            if ready:
                db.execute('DELETE FROM preferences WHERE scope=? AND expires_at<=?', (self.scope, now))
                if not db.execute('SELECT 1 FROM preferences WHERE scope=? AND domain=? AND key=?',
                                  (self.scope, domain, key)).fetchone() and db.execute(
                        'SELECT COUNT(*) FROM preferences WHERE scope=?', (self.scope,)).fetchone()[0] >= MAX_ENTRIES:
                    return dict(learned=False, full=True)
                previous = db.execute('SELECT version FROM preferences WHERE scope=? AND domain=? AND key=?',
                                      (self.scope, domain, key)).fetchone()
                version = previous['version'] + 1 if previous else 1
                db.execute('INSERT INTO preferences VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) '
                           'ON CONFLICT(scope,domain,key) DO UPDATE SET value=excluded.value,source=excluded.source,'
                           'confidence=excluded.confidence,version=excluded.version,updated_at=excluded.updated_at,expires_at=excluded.expires_at',
                           (self.scope, domain, key, value, 'verified_behavior', .8, version, now, now + LEARNED_TTL))
                return dict(learned=True, support_count=same)
        return dict(learned=False, support_count=same)
