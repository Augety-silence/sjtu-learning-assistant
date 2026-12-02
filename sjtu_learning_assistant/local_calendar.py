"""Windows 应用内个人日程；与授权/幂等账本分库，不依赖 Outlook。"""
from contextlib import contextmanager
from datetime import timezone
import json
import sqlite3
from uuid import uuid4

from .native_calendar import NativeCalendarError, _date, _revision


class LocalCalendarAdapter:
    reminders_supported = False

    def __init__(self, path):
        self.path = path

    @contextmanager
    def _db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=30)
        try:
            db.execute('CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, request_id TEXT UNIQUE, payload TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS metadata (id INTEGER PRIMARY KEY, generation INTEGER NOT NULL)')
            db.execute('INSERT OR IGNORE INTO metadata VALUES (1, 0)')
            db.commit()
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @property
    def generation(self):
        with self._db() as db:
            return db.execute('SELECT generation FROM metadata WHERE id=1').fetchone()[0]

    def authorization(self):
        # 本机存储无需系统权限；用户启用门槛仍由 NativeCalendarService 检查。
        return 'full_access'

    def request_access(self):
        pass

    def calendars(self):
        return [dict(id='sjtu-local-personal', title='个人日程', writable=True, source='本机应用')]

    def events(self, start, end, calendar_ids):
        if calendar_ids and 'sjtu-local-personal' not in calendar_ids:
            return []
        start, end = _date(start), _date(end)
        with self._db() as db:
            rows = [json.loads(row[0]) for row in db.execute('SELECT payload FROM events')]
        return [row for row in rows if _date(row['start_at']) < end and _date(row['end_at']) > start]

    def get(self, event_id, occurrence_start=None):
        with self._db() as db:
            row = db.execute('SELECT payload FROM events WHERE id=?', (event_id,)).fetchone()
        if not row:
            raise NativeCalendarError('日程已删除，请刷新后重试。')
        return json.loads(row[0])

    def find_request(self, data, request_id):
        with self._db() as db:
            row = db.execute('SELECT payload FROM events WHERE request_id=?', (request_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def save(self, data, event_id=None, span='this', occurrence_start=None):
        if data['alarms']:
            raise NativeCalendarError('Windows 本机日程暂不支持系统提醒，请使用 alarms=[]；导出 ICS 后在 Outlook 中设置提醒。')
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            previous = db.execute('SELECT request_id FROM events WHERE id=?', (event_id,)).fetchone() if event_id else None
            if event_id and not previous:
                raise NativeCalendarError('日程已删除，请刷新后重试。')
            request_id = previous[0] if previous else data['request_id']
            recovered = db.execute('SELECT payload FROM events WHERE request_id=?', (request_id,)).fetchone() if not event_id else None
            if recovered:
                return json.loads(recovered[0])
            db.execute('UPDATE metadata SET generation=generation+1 WHERE id=1')
            version = db.execute('SELECT generation FROM metadata WHERE id=1').fetchone()[0]
            row = {key: data[key] for key in ('calendar_id', 'title', 'all_day', 'timezone', 'location', 'notes', 'alarms')}
            row.update(id=event_id or str(uuid4()), calendar_title='个人日程', writable=True, recurring=False, version=version,
                       start_at=_date(data['start_at']).astimezone(timezone.utc).isoformat(),
                       end_at=_date(data['end_at']).astimezone(timezone.utc).isoformat())
            row['revision'] = _revision(row)
            db.execute('INSERT OR REPLACE INTO events VALUES (?,?,?)', (row['id'], request_id, json.dumps(row, ensure_ascii=False)))
            return row

    def delete(self, event_id, span='this', occurrence_start=None):
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            result = db.execute('DELETE FROM events WHERE id=?', (event_id,))
            if result.rowcount:
                db.execute('UPDATE metadata SET generation=generation+1 WHERE id=1')
