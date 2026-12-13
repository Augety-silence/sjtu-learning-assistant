"""Private Canvas API-to-WebKit session bootstrap using an existing saved token.

The official session_url is consumed by the native browser only. Public results
contain fixed business status and a known dashboard address, never tickets.
"""
from __future__ import annotations

import re
import time
from urllib.parse import urlsplit

import httpx

CANVAS_ORIGIN = 'https://oc.sjtu.edu.cn'
CANVAS_SETTINGS = CANVAS_ORIGIN + '/profile/settings'
CANVAS_HOME = CANVAS_ORIGIN + '/'
CONNECTION_STATUSES = frozenset({'opening', 'signed_in', 'busy', 'cancelled',
    'needs_login', 'missing_token', 'invalid_token', 'forbidden', 'server_error',
    'network_error', 'invalid_response', 'credential_unavailable', 'unsupported'})


class CanvasWebAuthError(RuntimeError):
    def __init__(self, status):
        self.status = status if status in CONNECTION_STATUSES else 'invalid_response'
        super().__init__('Canvas 登录连接未完成。')


def connection_result(status, *, reused=None):
    result = {'status': status if status in CONNECTION_STATUSES else 'invalid_response', 'site': 'canvas'}
    if result['status'] == 'signed_in':
        result['url'] = CANVAS_HOME
        if type(reused) is bool: result['reused'] = reused
    return result


def validate_session_url(value):
    # Opaque path components can contain the entire ticket, not only query args.
    try:
        parsed = urlsplit(value) if type(value) is str else None
        valid = (parsed is not None and 0 < len(value) <= 8192
            and parsed.scheme == 'https' and parsed.hostname == 'oc.sjtu.edu.cn'
            and parsed.netloc in {'oc.sjtu.edu.cn', 'oc.sjtu.edu.cn:443'}
            and parsed.port in {None, 443} and parsed.username is None
            and parsed.password is None and not parsed.fragment
            and not any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value)
            and '\\' not in value and parsed.path.startswith('/'))
    except (ValueError, TypeError): valid = False
    if not valid: raise CanvasWebAuthError('invalid_response') from None
    return value


def _known_canvas_path(path):
    return (path in {'/', '/dashboard', '/profile', '/profile/settings', '/calendar'}
        or bool(re.fullmatch(r'/courses/[0-9]+(?:/(?:assignments|quizzes|announcements|modules|grades)(?:/[0-9]+)?)?', path)))


def canvas_address_is_private(value):
    try:
        parts = urlsplit(value)
        return parts.hostname == 'oc.sjtu.edu.cn' and (not _known_canvas_path(parts.path) or bool(parts.query or parts.fragment))
    except (TypeError, ValueError): return True


def safe_canvas_address(value, *, private=False):
    """Allow known Canvas business paths only; reduce all bootstrap paths to origin."""
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname: return ''
        if private or parsed.hostname == 'jaccount.sjtu.edu.cn':
            return parsed.scheme + '://' + parsed.hostname + '/'
        if parsed.hostname != 'oc.sjtu.edu.cn': return value
        return CANVAS_ORIGIN + (parsed.path if _known_canvas_path(parsed.path) else '/')
    except (TypeError, ValueError): return ''


class CanvasWebAuth:
    def __init__(self, *, token_loader=None, client_factory=None):
        self.token_loader = token_loader or self._saved_token
        self.client_factory = client_factory or self._client

    @staticmethod
    def _saved_token():
        from .canvas_sync import get_saved_token
        return get_saved_token()

    @staticmethod
    def _client(token):
        return httpx.Client(base_url=CANVAS_ORIGIN,
            headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/json',
                'User-Agent': 'SJTU-Learning-Assistant/Canvas-Web'},
            timeout=12, follow_redirects=False)

    def _token(self):
        try: token = self.token_loader()
        except Exception: raise CanvasWebAuthError('credential_unavailable') from None
        if not token: raise CanvasWebAuthError('missing_token') from None
        if (type(token) is not str or not token.isascii() or not token.isprintable()
                or any(c.isspace() for c in token) or len(token) > 16384):
            raise CanvasWebAuthError('invalid_token') from None
        return token

    def _get(self, path, *, params=None):
        token = self._token()
        try:
            with self.client_factory(token) as client:
                response = client.get(path, params=params)
                if response.status_code == 401: raise CanvasWebAuthError('invalid_token')
                if response.status_code == 403: raise CanvasWebAuthError('forbidden')
                if response.status_code == 429 or response.status_code >= 500: raise CanvasWebAuthError('server_error')
                if response.status_code != 200 or len(response.content) > 65536: raise CanvasWebAuthError('invalid_response')
                value = response.json()
                if type(value) is not dict: raise CanvasWebAuthError('invalid_response')
                return value
        except CanvasWebAuthError: raise
        except httpx.HTTPError: raise CanvasWebAuthError('network_error') from None
        except Exception: raise CanvasWebAuthError('invalid_response') from None

    def session_url(self):
        value = self._get('/login/session_token', params={'return_to': CANVAS_HOME})
        return validate_session_url(value.get('session_url'))

    def token_status(self):
        """Read-only validation; discard all personal profile fields immediately."""
        try:
            value = self._get('/api/v1/users/self/profile')
            valid = type(value.get('id')) is int and value['id'] > 0
            return 'valid' if valid else 'invalid_response'
        except CanvasWebAuthError as error: return error.status


class CanvasWebConnection:
    """Small asynchronous state machine; native adapter owns navigation and probes."""
    def __init__(self, *, auth, probe, navigate, schedule, background, current, publish, clock=time.monotonic):
        self.auth = auth; self.probe = probe; self.navigate = navigate
        self.schedule = schedule; self.background = background; self.current = current
        self.publish = publish; self.clock = clock
        self.active = False; self.finished = False; self.deadline = 0

    def start(self):
        if self.active: return connection_result('busy')
        self.active = True; self.finished = False
        if not self._current(): return connection_result('cancelled')
        try: self.navigate(CANVAS_HOME, False)
        except Exception:
            self._finish('invalid_response')
            return connection_result('invalid_response')
        self.deadline = self.clock() + 10
        self._probe(True)
        return connection_result('opening')

    def _current(self):
        if self.finished: return False
        if not self.current():
            self._finish('cancelled'); return False
        return True

    def _finish(self, status, *, reused=None):
        if self.finished: return
        self.finished = True; self.active = False
        self.publish(connection_result(status, reused=reused))

    def cancel(self):
        if self.active: self._finish('cancelled')

    def _probe(self, reused):
        if not self._current(): return
        def completed(signed_in):
            if not self._current(): return
            if signed_in is True:
                self._finish('signed_in', reused=reused)
            elif (signed_in is None or not reused) and self.clock() < self.deadline:
                self.schedule(.2, lambda: self._probe(reused))
            elif reused: self._exchange()
            else: self._finish('needs_login')
        try: self.probe(completed)
        except Exception: completed(None)

    def _exchange(self):
        if not self._current(): return
        def work():
            try: return self.auth.session_url(), None
            except CanvasWebAuthError as error: return None, error.status
            except Exception: return None, 'invalid_response'
        def completed(outcome):
            if not self._current(): return
            url, error = outcome
            if error: self._finish(error); return
            try:
                # Revalidate at the point of native consumption; never publish this URL.
                self.navigate(validate_session_url(url), True)
            except Exception: self._finish('invalid_response'); return
            self.deadline = self.clock() + 15
            self.schedule(.2, lambda: self._probe(False))
        try: self.background(work, completed)
        except Exception: self._finish('invalid_response')


# A same-origin, read-only request is stronger evidence than a loaded homepage.
# Neither the response body nor the user id leaves the WebKit isolated world.
CANVAS_SESSION_PROBE = r"""if (location.origin !== 'https://oc.sjtu.edu.cn') return false;
try {
  const response = await fetch('/api/v1/users/self/profile', {
    credentials: 'include', redirect: 'error', cache: 'no-store',
    headers: {Accept: 'application/json'}, signal: AbortSignal.timeout(4000)
  });
  if (response.status === 401 || response.status === 403) return false;
  if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) return null;
  const value = await response.json();
  return Number.isInteger(value.id) && value.id > 0;
} catch (_) { return null; }"""
