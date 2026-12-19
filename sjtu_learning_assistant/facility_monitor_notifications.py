"""校园设施监测的本人提醒；事件账本由监测引擎负责。"""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
import re
import sys
import threading
from typing import Callable, Mapping

from .notifications import default_notification_sender, sanitize_notification_text

KINDS = frozenset({
    'available', 'booked', 'awaiting_review', 'needs_login', 'needs_input',
    'unknown', 'expired', 'failed', 'stopped', 'info', 'success', 'error',
})
SITES = frozenset({'library_seat', 'library_space', 'meeting'})
PROFILES = frozenset({'default', 'secondary'})
MAX_SEEN_EVENTS = 128


def _clean(value: object, limit: int) -> str:
    """只展示有限文字，隐藏可能混入业务错误的凭据。"""
    if type(value) is not str:
        return ''
    text = sanitize_notification_text(value, limit=limit)
    text = re.sub(
        r'(?i)\b(?:authorization|bearer|cookie|set-cookie|token|sessionid|ticket|password)'
        r'\s*[:= ]\s*[^\s,;]+', '[已隐藏凭据]', text,
    )
    # 登录网址的参数不得进入系统通知；正文仍保留普通文字。
    text = re.sub(r'(https?://[^\s?#<>]+)[?#][^\s<>]*', r'\1', text)
    return text


def normalize_event(raw: Mapping[str, object]) -> dict[str, object]:
    if not isinstance(raw, Mapping):
        raise ValueError('监测提醒事件格式无效。')
    identity = raw.get('id')
    job_id = raw.get('job_id')
    if (type(identity) is not str or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', identity)
            or type(job_id) is not str or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', job_id)):
        raise ValueError('监测提醒标识无效。')
    kind = raw.get('kind')
    site = raw.get('site')
    profile = raw.get('profile', 'default')
    if (type(kind) is not str or kind not in KINDS or type(site) is not str or site not in SITES
            or type(profile) is not str or profile not in PROFILES):
        raise ValueError('监测提醒类型或目标无效。')
    title = _clean(raw.get('title'), 128) or '图书馆与会议室监测'
    message = _clean(raw.get('message'), 512)
    if not message:
        raise ValueError('监测提醒内容不能为空。')
    return {
        'id': identity, 'job_id': job_id, 'kind': kind, 'title': title,
        'message': message, 'site': site, 'profile': profile,
        'target': 'facilities', 'created_at': _clean(raw.get('created_at'), 80),
    }


class FacilityMonitorNotifier:
    """通知发送失败时仍保留应用账本入口，不声称系统提醒已被看见。"""

    def __init__(self, event_sink: Callable[[dict[str, object]], object] | None = None,
                 sender=None, *, platform: str | None = None) -> None:
        self.event_sink = event_sink
        self.sender = sender or default_notification_sender()
        self.platform = platform or sys.platform
        self._lock = threading.RLock()
        self._seen: OrderedDict[str, dict[str, object]] = OrderedDict()

    def notify(self, event: Mapping[str, object]) -> dict[str, object]:
        normalized = normalize_event(event)
        identity = str(normalized['id'])
        # 一次进程内同一事件只能发送一次。跨重启去重由持久账本负责。
        with self._lock:
            if identity in self._seen:
                return dict(deepcopy(self._seen[identity]), duplicate=True)
            app: dict[str, object] = {'status': 'pending', 'target': 'facilities'}
            if self.event_sink is not None:
                try:
                    self.event_sink(deepcopy(normalized))
                    app['status'] = 'dispatched'
                except Exception:
                    app['error'] = '即时提醒未送达，仍可在应用内查看监测事件。'
            system: dict[str, object]
            if self.platform not in {'darwin', 'win32'}:
                system = {'status': 'unsupported', 'error': '当前系统不支持本机系统通知。'}
            else:
                try:
                    self.sender.send(str(normalized['title']), '交大学习助手 · 设施监测',
                                     str(normalized['message']))
                    # osascript/WinRT 请求被接纳不等于横幅展示或用户已读。
                    system = {'status': 'requested'}
                except Exception:
                    system = {'status': 'failed', 'error': '系统通知未完成，请在应用内查看监测事件。'}
            result = {'event_id': identity, 'system': system, 'app': app, 'duplicate': False}
            self._seen[identity] = deepcopy(result)
            while len(self._seen) > MAX_SEEN_EVENTS:
                self._seen.popitem(last=False)
            return result

    __call__ = notify
