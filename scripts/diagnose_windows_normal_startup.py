"""复用原正常启动门禁，附加不含正文、路径和凭据的有界被动诊断。"""
from __future__ import annotations

import argparse
from collections import deque
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import struct
import sys
import tempfile
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import verify_windows_normal_startup as normal

NORMAL_SHA256 = '506c214beb168958a8efc645ce7e9b9e35642de952d4930104137ca8884115f6'
TRACE_LIMIT = 128
MAX_DIAGNOSTIC_BYTES = 256 * 1024
MAX_WINDOWS = 16
MAX_CHILDREN = 32
MAX_TEXT = 4096
SNAPSHOT_BUDGET_SECONDS = .25
LISTENER_BUDGET_SECONDS = .1
MAX_CATALOG_ROWS = 8
CATALOG_SCHEMES = frozenset({'https', 'http', 'about', 'file', 'other', 'missing', 'invalid'})
CATALOG_TYPES = frozenset({'page', 'iframe', 'webview', 'other', 'missing'})
CATALOG_PATHS = frozenset({'expected', 'index', 'about_blank', 'other', 'missing', 'invalid'})
CATALOG_QUERIES = frozenset({'expected', 'different_build', 'other', 'missing', 'invalid'})
CALLBACK_FILE = 'windows-python-callbacks.ndjson'
CALLBACK_NAMES = frozenset({'winforms', 'edgechromium', 'winforms.on_close', 'winforms.on_closing',
                          'winforms.hide', 'edgechromium.clear_user_data', 'exit.trace', 'exit.snapshot', 'exit.thread_exception'})
CALLBACK_ERROR_TYPES = frozenset({'unknown', 'builtins.RuntimeError', 'builtins.ValueError', 'builtins.TypeError',
    'builtins.KeyError', 'builtins.AttributeError', 'builtins.OSError', 'builtins.SystemExit',
    'builtins.KeyboardInterrupt', 'System.NullReferenceException', 'System.InvalidOperationException',
    'System.ObjectDisposedException', 'System.Reflection.TargetInvocationException',
    'Python.Runtime.PythonException', 'Python.Runtime.FinalizationException', 'Python.Runtime.RuntimeShutdownException',
    'Python.Runtime.InternalPythonnetException', 'System.ComponentModel.InvalidAsynchronousStateException'})
CALLBACK_FRAMES = {'winforms.py': {'on_close', 'on_closing', '_shutdown', 'hide'},
                   'edgechromium.py': {'clear_user_data', 'evaluate_js'}, 'windows_callback_diagnostic.py': {'invoke'},
                   'util.py': {'_call'}, 'window.py': {'evaluate_js'}, '__init__.py': {'start'},
                   'desktop_app.py': {'run_desktop_app', '_close_quietly', 'close'}}
CALLBACK_FRAMES['winforms.py'] |= {'create', 'create_window'}
LISTENER_FIELDS = frozenset({'listeners_on_port', 'owned_webview_listeners', 'loopback_listeners',
                            'wildcard_listeners', 'owned_webview_loopback_listeners'})
MISSING_MODULE = re.compile(
    r"(?m)^\s*ModuleNotFoundError: No module named ['\"]([a-zA-Z0-9_.]{1,128})['\"]\s*$"
)


def dialog_flags(text):
    """只返回白名单异常标识；调用方永不保留或输出原始正文。"""
    return {
        'missing_modules': sorted(set(MISSING_MODULE.findall(text[:MAX_TEXT])))[:8],
        'import_error': bool(re.search(r'(?m)^\s*ImportError(?:\s*:|\s*$)', text[:MAX_TEXT])),
        'bootloader_failed_script': 'failed to execute script' in text[:MAX_TEXT].casefold(),
    }


def title_category(title):
    if title == 'SJTU 学习助手':
        return 'sjtu'
    if title.casefold().startswith(('error', 'unhandled exception', '错误')):
        return 'error'
    return 'other'


def class_category(kind):
    return 'dialog' if kind == '#32770' else 'windows_forms' if kind.startswith('WindowsForms') else 'other'


class Trace:
    def __init__(self, callback_directory=None):
        self.events = deque(maxlen=TRACE_LIMIT)
        self.last = {}
        self.started = time.monotonic()
        self.dropped = 0
        self.failures = 0
        self.sequence = 0
        self.callback_directory = callback_directory

    def callback_evidence(self, case, launch, value):
        if self.callback_directory is None:
            return
        path = self.callback_directory / ('windows-python-callback-evidence-' + case + '-' + str(launch) + '.json')
        evidence = dict(schema_version=1, check='windows_python_callback_evidence', release_proof=False,
                        case=case, launch=launch, data=value)
        payload = json.dumps(evidence, ensure_ascii=True, sort_keys=True).encode('utf-8') + b'\n'
        if len(payload) > 65536 or path.exists() or path.is_symlink():
            raise ValueError('invalid_callback_evidence')
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(payload)

    def record(self, case, launch, event, value, *, force=False):
        key = (case, launch, event)
        if not force and self.last.get(key) == value:
            return
        self.last[key] = value
        if len(self.events) == TRACE_LIMIT:
            self.dropped += 1
        self.sequence += 1
        self.events.append(dict(sequence=self.sequence,
                                elapsed_ms=max(0, int((time.monotonic() - self.started) * 1000)),
                                case=case, launch=launch, event=event, **value))

    def passive(self, action):
        try:
            return action()
        except Exception:
            # 诊断失败不能改变原门禁结果，也不记录异常文本。
            self.failures += 1
            return None


def probe_flags(result, expected_url):
    if type(result) is not dict:
        return {'result_type': 'none' if result is None else 'other', 'frontend_url': 'missing',
                'app_shell': None, 'bridge_ready': None}
    url = result.get('frontend_url')
    category = ('missing' if type(url) is not str or not url else 'expected' if url == expected_url
                else 'bootstrap_about_blank' if url == 'about:blank' else 'other')
    return {'result_type': 'dict', 'frontend_url': category,
            'app_shell': result.get('app_shell') if type(result.get('app_shell')) is bool else None,
            'bridge_ready': result.get('bridge_ready') if type(result.get('bridge_ready')) is bool else None}


def catalog_row_flags(row, expected_url):
    """只保留固定 URL 身份类别，不保留 URL、标题、target id 或调试地址。"""
    row = row if type(row) is dict else {}
    kind, url = row.get('type'), row.get('url')
    value = dict(type=kind if type(kind) is str and kind in CATALOG_TYPES else 'missing' if kind is None else 'other',
                 scheme='missing', same_origin=False, path_identity='missing', query_identity='missing',
                 exact_expected=False)
    if type(url) is not str or not url:
        return value
    expected = urlsplit(expected_url)
    try:
        parts = urlsplit(url)
        default_ports = {'https': 443, 'http': 80}
        value['same_origin'] = (parts.scheme, parts.hostname, parts.port or default_ports.get(parts.scheme)) == (
            expected.scheme, expected.hostname, expected.port or default_ports.get(expected.scheme))
    except ValueError:
        value.update(scheme='invalid', path_identity='invalid', query_identity='invalid')
        return value
    value.update(scheme=parts.scheme if parts.scheme in CATALOG_SCHEMES else 'other',
        path_identity='expected' if parts.path == expected.path else 'about_blank' if url == 'about:blank'
                      else 'index' if parts.path.endswith('/index.html') else 'other' if parts.path else 'missing',
        query_identity='expected' if parts.query == expected.query else 'different_build'
                       if re.fullmatch(r'build=[0-9a-f]{16}', parts.query) else 'other' if parts.query else 'missing',
        exact_expected=url.split('#')[0] == expected_url)
    return value


def target_info_flags(result, expected_url):
    """分类原 TargetInfo 响应，不保留原 URL、target id、查询值或正文。"""
    info = result.get('targetInfo') if type(result) is dict else None
    flags = catalog_row_flags(info, expected_url)
    flags.update(result_type='dict' if type(result) is dict else 'none' if result is None else 'other',
                 target_info_type='dict' if type(info) is dict else 'missing' if info is None else 'other',
                 same_host=False)
    url = info.get('url') if type(info) is dict else None
    if type(url) is str and url:
        try:
            hostname = urlsplit(url).hostname
            flags['same_host'] = hostname is not None and hostname == urlsplit(expected_url).hostname
        except ValueError:
            pass
    return flags


def catalog_flags(payload, status, expected_url):
    rows = json.loads(payload)
    if type(rows) is not list:
        raise ValueError('invalid_catalog')
    if len(rows) > 32:
        # 原门禁会拒绝该目录；不扩大扫描预算，不把未扫描的匹配数说成零。
        return dict(response_status='ok' if status == 200 else 'other', entry_count=len(rows),
                    scanned_count=0, dropped_count=len(rows), omitted_count=len(rows),
                    exact_expected_count=None, truncated=True, entries=[])
    values = [catalog_row_flags(row, expected_url) for row in rows]
    return dict(response_status='ok' if status == 200 else 'other', entry_count=len(values),
                scanned_count=len(values), dropped_count=0, omitted_count=max(0, len(values) - MAX_CATALOG_ROWS),
                exact_expected_count=sum(row['exact_expected'] for row in values),
                truncated=len(values) > MAX_CATALOG_ROWS, entries=values[:MAX_CATALOG_ROWS])


class _ObservedResponse:
    """观察原 HTTP 响应的同一 read1 字节；不新增请求、读取或等待。"""
    def __init__(self, response, observe, trace):
        self.response, self.observe, self.trace = response, observe, trace
        self.payload, self.finished = bytearray(), False

    def __getattr__(self, name):
        return getattr(self.response, name)

    def read1(self, size):
        block = self.response.read1(size)
        self.trace.passive(lambda: self._record(block))
        return block

    def _record(self, block):
        if not self.finished:
            if len(self.payload) + len(block) > normal.MAX_MESSAGE:
                self.finished = True
                self.payload.clear()
                raise ValueError('catalog_too_large')
            elif block:
                self.payload.extend(block)
            else:
                self.finished = True
                try:
                    self.observe(bytes(self.payload), self.response.status)
                finally:
                    self.payload.clear()


def discover_with_catalog(port, url, deadline, *, trace, case, launch):
    original_http = normal.http
    def observe(payload, status):
        def record():
            flags = catalog_flags(payload, status, url)
            if flags['dropped_count']:
                trace.failures += 1
            trace.record(case, launch, 'target_catalog', flags)
        trace.passive(record)
    class ObservedConnection(original_http.client.HTTPConnection):
        def getresponse(self):
            response = super().getresponse()
            observed = trace.passive(lambda: _ObservedResponse(response, observe, trace))
            return response if observed is None else observed
    # 仅替换此独立诊断进程中 normal 模块的引用；原函数、socket 和截止时间保持。
    normal.http = SimpleNamespace(client=SimpleNamespace(
        HTTPConnection=ObservedConnection, HTTPException=original_http.client.HTTPException))
    try:
        return normal.discover_target(port, url, deadline)
    finally:
        normal.http = original_http


def valid_callback_record(value):
    common = {'schema_version', 'check', 'release_proof', 'instrumented', 'pid', 'sequence', 'callback', 'event'}
    error_fields = {'error_type', 'unknown_error_type', 'frames', 'unknown_frames', 'frames_truncated'}
    if type(value) is dict and 'omitted_before' in value:
        common |= {'omitted_before'}
        if type(value['omitted_before']) is not int or value['omitted_before'] < 0:
            return False
    if (type(value) is not dict or not common <= set(value) or type(value['schema_version']) is not int or value['schema_version'] != 1
            or value['check'] != 'windows_python_callback_diagnostic' or value['release_proof'] is not False
            or value['instrumented'] is not True or type(value['pid']) is not int or not 0 < value['pid'] <= 0xffffffff
            or type(value['sequence']) is not int or not 1 <= value['sequence'] <= 1000000
            or type(value['callback']) is not str or value['callback'] not in CALLBACK_NAMES
            or value['event'] not in ('module_wrapped', 'enter', 'returned', 'exception', 'position', 'snapshot')):
        return False
    if value['event'] == 'position':
        return (set(value) == common | {'phase', 'thread_kind', 'frames'} and value['callback'] == 'exit.trace'
                and value['phase'] in ('before_call', 'returned') and value['thread_kind'] in ('main', 'other')
                and valid_callback_frames(value['frames']) and len(value['frames']) == 1)
    if value['event'] == 'snapshot':
        if (set(value) != common | {'threads', 'omitted_threads', 'trace_active', 'existing_trace_preserved'}
                or value['callback'] != 'exit.snapshot' or type(value['threads']) is not list or len(value['threads']) > 4
                or type(value['omitted_threads']) is not int or value['omitted_threads'] < 0
                or any(type(value[key]) is not bool for key in ('trace_active', 'existing_trace_preserved'))):
            return False
        return all(type(row) is dict and set(row) == {'kind', 'frames'} and row['kind'] in ('main', 'other')
                   and valid_callback_frames(row['frames']) for row in value['threads'])
    if value['event'] != 'exception':
        return set(value) == common
    if (set(value) != common | error_fields or type(value['error_type']) is not str
            or value['error_type'] not in CALLBACK_ERROR_TYPES or type(value['unknown_error_type']) is not bool
            or value['unknown_error_type'] is not (value['error_type'] == 'unknown')
            or type(value['unknown_frames']) is not int or not 0 <= value['unknown_frames'] <= 64
            or type(value['frames_truncated']) is not bool or type(value['frames']) is not list or len(value['frames']) > 8):
        return False
    return valid_callback_frames(value['frames'])


def valid_callback_frames(frames):
    if type(frames) is not list or len(frames) > 8:
        return False
    for frame in frames:
        if (type(frame) is not dict or set(frame) != {'file', 'method', 'line'} or type(frame['file']) is not str
                or frame['file'] not in CALLBACK_FRAMES or type(frame['method']) is not str
                or frame['method'] not in CALLBACK_FRAMES[frame['file']]
                or type(frame['line']) is not int or not 0 < frame['line'] <= 10000000):
            return False
    return True


def callback_context(value):
    result = dict(value)
    rows = value['records']
    snapshots = [row for row in rows if row['event'] == 'snapshot'][-2:]
    nonmain = [row for row in rows if row['event'] == 'exception' or
               row['callback'] == 'exit.trace' and row.get('thread_kind') == 'other'][-6:]
    selected = {row['sequence'] for row in snapshots + nonmain}
    for row in reversed(rows):
        if len(selected) == 8:
            break
        selected.add(row['sequence'])
    result['records'] = [row for row in rows if row['sequence'] in selected]
    result['omitted_records'] += len(rows) - len(result['records'])
    if result['omitted_records']:
        result['collection_status'] = 'partial'
    return result


def read_callback_records(root, pid, *, full=False):
    result = dict(collection_status='unavailable', instrumented_records_present=False, pid_known=type(pid) is int and pid > 0,
                  records_examined=0, invalid_records=0, mismatched_pid_records=0, omitted_records=0, records=[])
    path = root / CALLBACK_FILE
    try:
        if not result['pid_known'] or root.is_symlink() or path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
            return result
        with path.open('rb') as stream:
            payload = stream.read(65537)
        if len(payload) > 65536:
            return result
        lines = payload.splitlines()
        result['collection_status'] = 'completed'
        seen = set()
        for raw in lines[:32]:
            result['records_examined'] += 1
            try:
                value = json.loads(raw)
            except (ValueError, UnicodeError):
                result['invalid_records'] += 1
                continue
            if not valid_callback_record(value):
                result['invalid_records'] += 1
            elif value['pid'] != pid:
                result['mismatched_pid_records'] += 1
            elif value['sequence'] in seen:
                result['invalid_records'] += 1
            else:
                seen.add(value['sequence'])
                result['records'].append(value)
        result['instrumented_records_present'] = bool(result['records'])
        result['omitted_records'] = (max(0, len(lines) - 32)
            + max((row.get('omitted_before', 0) for row in result['records']), default=0))
        if result['invalid_records'] or result['omitted_records']:
            result['collection_status'] = 'partial'
    except (OSError, ValueError):
        pass
    return result if full else callback_context(result)


def valid_callback_result(value, limit):
    if (type(value) is not dict or set(value) != {'collection_status', 'instrumented_records_present', 'pid_known',
            'records_examined', 'invalid_records', 'mismatched_pid_records', 'omitted_records', 'records'}
            or value['collection_status'] not in ('unavailable', 'completed', 'partial')
            or any(type(value[key]) is not bool for key in ('instrumented_records_present', 'pid_known'))
            or any(type(value[key]) is not int or value[key] < 0 for key in (
                'records_examined', 'invalid_records', 'mismatched_pid_records', 'omitted_records'))
            or value['records_examined'] > 32 or type(value['records']) is not list or len(value['records']) > limit
            or value['instrumented_records_present'] is not bool(value['records'])):
        return False
    return all(valid_callback_record(record) for record in value['records'])


def valid_callback_evidence(value, case, launch):
    return (type(value) is dict and set(value) == {'schema_version', 'check', 'release_proof', 'case', 'launch', 'data'}
            and type(value['schema_version']) is int and value['schema_version'] == 1
            and value['check'] == 'windows_python_callback_evidence' and value['release_proof'] is False
            and value['case'] == case and type(value['launch']) is int and value['launch'] == launch
            and valid_callback_result(value['data'], 32))


class TracedCDPClient(normal.CDPClient):
    def __init__(self, *args, trace, case, launch, expected_url):
        self.trace, self.case, self.launch, self.expected_url = trace, case, launch, expected_url
        super().__init__(*args)

    def call(self, method, params, stage):
        result = super().call(method, params, stage)
        if type(method) is str and method == 'Target.getTargetInfo':
            self.trace.passive(lambda: self.trace.record(self.case, self.launch, 'target_info',
                target_info_flags(result, self.expected_url)))
        return result

    def evaluate(self, expression, stage):
        result = super().evaluate(expression, stage)
        def observe():
            if type(expression) is str and expression == normal.RENDER_PROBE:
                self.trace.record(self.case, self.launch, 'render_probe', probe_flags(result, self.expected_url))
        self.trace.passive(observe)
        return result


class TracedOwnedWindowsProcess(normal.OwnedWindowsProcess):
    def __init__(self, application, env, cwd, *, trace, case, launch, root):
        self.trace, self.case, self.launch, self.root = trace, case, launch, root
        self.first_hwnd = 0
        self.listener_seen = False
        self.target_seen = False
        self.last_snapshot = float('-inf')
        self.expected_port = None
        self.last_listener_snapshot = float('-inf')
        super().__init__(application, env, cwd)

    def record(self, event, value, *, force=False):
        self.trace.passive(lambda: self.trace.record(self.case, self.launch, event, value, force=force))

    def active_count(self):
        result = super().active_count()
        self.record('job', {'active': result})
        return result

    def window(self):
        try:
            result = super().window()
        except Exception as error:
            self.record('window', {'state': 'error', 'reason': safe_reason(error)})
            raise
        else:
            def observe():
                if result is not None and not self.first_hwnd:
                    self.first_hwnd = int(result)
            self.trace.passive(observe)
            self.record('window', {'state': 'matched' if result is not None else 'pending'})
            return result
        finally:
            self.trace.passive(self.periodic_snapshot)

    def owns_listener(self, port):
        self.expected_port = port
        try:
            result = super().owns_listener(port)
        except Exception as error:
            self.record('listener', {'state': 'error', 'reason': safe_reason(error)})
            raise
        else:
            self.listener_seen = self.listener_seen or bool(result)
            self.record('listener', {'state': 'owned' if result else 'pending'})
            return result
        finally:
            self.trace.passive(self.listener_snapshot)

    def listener_flags(self, family, port, deadline, *, table_api=None):
        flags = dict.fromkeys(LISTENER_FIELDS, 0)
        flags.update(table_available=False, complete=False)
        if time.monotonic() >= deadline:
            return flags
        if table_api is None:
            table_api = ctypes.WinDLL('iphlpapi', use_last_error=True).GetExtendedTcpTable
            table_api.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
                                  wintypes.ULONG, ctypes.c_int, wintypes.ULONG]
            table_api.restype = wintypes.DWORD
        size = wintypes.DWORD()
        status = table_api(None, ctypes.byref(size), False, family, 3, 0)
        if status != 122 or not 4 <= size.value <= 4 * 1024 * 1024 or time.monotonic() >= deadline:
            return flags
        table = ctypes.create_string_buffer(size.value)
        if table_api(table, ctypes.byref(size), False, family, 3, 0):
            return flags
        raw = table.raw[:size.value]
        if len(raw) < 4:
            return flags
        count = struct.unpack_from('<I', raw)[0]
        row_size = 24 if family == socket.AF_INET else 56
        if 4 + count * row_size > len(raw):
            return flags
        flags['table_available'] = True
        for index in range(count):
            if time.monotonic() >= deadline:
                return flags
            offset = 4 + index * row_size
            if family == socket.AF_INET:
                state, address, local_port, _, _, pid = struct.unpack_from('<6I', raw, offset)
                address = struct.pack('<I', address)
                loopback, wildcard = address == b'\x7f\0\0\1', address == b'\0' * 4
            else:
                address = raw[offset:offset + 16]
                local_port = struct.unpack_from('<I', raw, offset + 20)[0]
                state, pid = struct.unpack_from('<2I', raw, offset + 48)
                loopback, wildcard = address == b'\0' * 15 + b'\1', address == b'\0' * 16
            if state != 2 or socket.ntohs(local_port & 0xffff) != port:
                continue
            flags['listeners_on_port'] += 1
            flags['loopback_listeners'] += int(loopback)
            flags['wildcard_listeners'] += int(wildcard)
            image = self._process_identity(pid)
            if image is not None and image.name.casefold() == 'msedgewebview2.exe':
                flags['owned_webview_listeners'] += 1
                flags['owned_webview_loopback_listeners'] += int(loopback)
        flags['complete'] = True
        return flags

    def listener_snapshot(self, *, force=False):
        if self.expected_port is None:
            return
        now = time.monotonic()
        if not force and now - self.last_listener_snapshot < 1:
            return
        self.last_listener_snapshot = now
        deadline = now + LISTENER_BUDGET_SECONDS
        unavailable = dict.fromkeys(LISTENER_FIELDS, 0)
        unavailable.update(table_available=False, complete=False)
        result = {}
        for name, family in (('ipv4', socket.AF_INET), ('ipv6', socket.AF_INET6)):
            value = self.trace.passive(lambda: self.listener_flags(family, self.expected_port, deadline))
            result[name] = value if value is not None else unavailable.copy()
        self.record('tcp_listeners', result, force=force)

    def profile_flags(self):
        line = '.'.join(normal.__version__.split('.')[:2])
        profile = self.root / 'version-profiles' / line
        return {'profile_json': (profile / 'profile.json').is_file(),
                'active_json': (self.root / 'version-profiles/active.json').is_file(),
                'app_db': (profile / 'data/app.db').is_file()}

    def dialog(self, hwnd, deadline):
        modules, import_error, bootloader = set(), False, False
        count = 0
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def inspect(child, _):
            nonlocal count, import_error, bootloader
            if count >= MAX_CHILDREN or time.monotonic() >= deadline:
                return False
            count += 1
            def read():
                nonlocal import_error, bootloader
                pid = wintypes.DWORD()
                self.user.GetWindowThreadProcessId(child, ctypes.byref(pid))
                image = self._process_identity(pid.value)
                if image is None or os.path.normcase(str(image)) != os.path.normcase(str(self.application)):
                    return
                text = ctypes.create_unicode_buffer(MAX_TEXT + 1)
                result = ctypes.c_size_t()
                # 跨进程子控件不能依赖 GetWindowTextW；只读 WM_GETTEXT，
                # 挂起控件最多等待25ms，整次快照也有独立250ms预算。
                timeout = max(1, min(25, int((deadline - time.monotonic()) * 1000)))
                if not self.user.SendMessageTimeoutW(child, 0xD, len(text), ctypes.addressof(text),
                                                     0x3, timeout, ctypes.byref(result)):
                    return
                flags = dialog_flags(text.value)
                modules.update(flags['missing_modules'])
                import_error = import_error or flags['import_error']
                bootloader = bootloader or flags['bootloader_failed_script']
            self.trace.passive(read)
            return True
        self.user.EnumChildWindows.argtypes = [wintypes.HWND, callback_type, wintypes.LPARAM]
        self.user.EnumChildWindows.restype = wintypes.BOOL
        self.user.EnumChildWindows(hwnd, callback_type(inspect), 0)
        return {'missing_modules': sorted(modules)[:8], 'import_error': import_error,
                'bootloader_failed_script': bootloader}

    def owned_windows(self):
        result = []
        deadline = time.monotonic() + SNAPSHOT_BUDGET_SECONDS
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def inspect(hwnd, _):
            if len(result) >= MAX_WINDOWS or time.monotonic() >= deadline:
                return False
            def read():
                pid = wintypes.DWORD()
                self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                image = self._process_identity(pid.value)
                if image is None or os.path.normcase(str(image)) != os.path.normcase(str(self.application)):
                    return
                title, kind = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
                self.user.GetWindowTextW(hwnd, title, len(title))
                self.user.GetClassNameW(hwnd, kind, len(kind))
                item = {'visible': bool(self.user.IsWindowVisible(hwnd)),
                        'title': title_category(title.value), 'class': class_category(kind.value)}
                if kind.value == '#32770':
                    item['error'] = self.dialog(hwnd, deadline)
                result.append(item)
            self.trace.passive(read)
            return True
        self.user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        if not self.user.EnumWindows(callback_type(inspect), 0) and len(result) < MAX_WINDOWS and time.monotonic() < deadline:
            raise RuntimeError('window_snapshot_failed')
        return result

    def snapshot(self, event):
        active = self.trace.passive(self.active_count)
        windows = self.trace.passive(self.owned_windows)
        profile = self.trace.passive(self.profile_flags)
        self.record(event, {'active': active, 'windows': windows or [],
                            'profile': profile or dict(profile_json=None, active_json=None, app_db=None),
                            'first_matching_hwnd': self.first_hwnd,
                            'owned_listener_seen': self.listener_seen, 'matching_target_seen': self.target_seen},
                    force=event == 'before_cleanup')

    def periodic_snapshot(self):
        now = time.monotonic()
        if now - self.last_snapshot >= 1:
            self.last_snapshot = now
            self.snapshot('snapshot')

    def cleanup(self):
        # 必须在原清理终止私有 Job 之前取样；原 handles/回收结果不变。
        def callbacks():
            value = read_callback_records(self.root, getattr(getattr(self, 'info', None), 'pid', None), full=True)
            self.trace.passive(lambda: self.trace.callback_evidence(self.case, self.launch, value))
            self.record('callback_diagnostic', callback_context(value), force=True)
        self.trace.passive(callbacks)
        self.trace.passive(lambda: self.listener_snapshot(force=True))
        self.trace.passive(lambda: self.snapshot('before_cleanup'))
        return super().cleanup()


def safe_reason(error):
    reason = getattr(error, 'reason', None)
    return reason if type(reason) is str and reason in normal.REASONS else 'unexpected_failure'


def diagnostic_report(report, trace):
    return {'schema_version': 1, 'check': 'windows_normal_startup_diagnostic', 'ok': report['ok'],
            'synthetic_only': True, 'normal_script_sha256': NORMAL_SHA256, 'normal_report': report,
            'trace': list(trace.events), 'trace_dropped': trace.dropped, 'trace_failures': trace.failures}


def run_diagnostic(bundle, *, require_windows=True, _run_launch=None, callback_directory=None):
    trace, launches = Trace(callback_directory), {}
    launch_impl = normal.run_launch if _run_launch is None else _run_launch

    def launch(application, index, root, private, deadline):
        case = private.name
        launches[case] = launches.get(case, 0) + 1
        number, holder = launches[case], []
        expected_url = None
        def factory(*args):
            native = TracedOwnedWindowsProcess(*args, trace=trace, case=case, launch=number, root=root)
            holder.append(native)
            return native
        def client_factory(*args):
            return TracedCDPClient(*args, trace=trace, case=case, launch=number, expected_url=expected_url)
        def discover(port, url, original_deadline):
            nonlocal expected_url
            expected_url = url
            try:
                result = discover_with_catalog(port, url, original_deadline, trace=trace, case=case, launch=number)
            except Exception as error:
                trace.passive(lambda: trace.record(case, number, 'target',
                    {'state': 'error', 'reason': safe_reason(error)}))
                raise
            if result is not None:
                holder[0].target_seen = True
            trace.passive(lambda: trace.record(case, number, 'target',
                {'state': 'matched' if result is not None else 'pending'}))
            return result
        return launch_impl(application, index, root, private, deadline,
                           native_factory=factory, cdp_factory=client_factory, discover=discover)

    try:
        if hashlib.sha256(Path(normal.__file__).read_bytes()).hexdigest() != NORMAL_SHA256:
            raise normal.GateError('resources', 'resources_changed')
        report = normal.run_gate(bundle, launcher=launch, require_windows=require_windows)
    except normal.GateError as error:
        report = normal.failure_report(error.stage, error.reason)
    except Exception:
        report = normal.failure_report('environment', 'unexpected_failure')
    return diagnostic_report(report, trace)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True)
        stream.write('\n')


def supervise(bundle, *, supervisor=None, callback_directory=None):
    # 使用原监管器原样检查 normal 报告、115 秒期限、kill/wait 和返回码。
    supervisor = normal.supervise_worker if supervisor is None else supervisor
    with tempfile.TemporaryDirectory(prefix='sjtu-normal-diagnostic-') as directory:
        private = Path(directory)
        output, normal_output = private / 'diagnostic.json', private / 'normal.json'
        callback_private = private / 'callbacks'
        command = [sys.executable, str(Path(__file__).resolve()), '--bundle', str(bundle),
                   '--output', str(output), '--normal-output', str(normal_output),
                   '--callback-directory', str(callback_private), '--worker']
        report = supervisor(command, normal_output)
        if callback_directory is not None:
            for case, launch in (('clean', 1), ('corrupt-cache', 1), ('corrupt-cache', 2)):
                name = 'windows-python-callback-evidence-' + case + '-' + str(launch) + '.json'
                source = callback_private / name
                try:
                    if source.is_symlink() or not source.is_file() or not 0 < source.stat().st_size <= 65536:
                        continue
                    data = source.read_bytes()
                    evidence = json.loads(data)
                    if valid_callback_evidence(evidence, case, launch):
                        target = callback_directory / name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with target.open('xb') as stream:
                            stream.write(json.dumps(evidence, ensure_ascii=True, sort_keys=True).encode('utf-8') + b'\n')
                except (OSError, ValueError, TypeError):
                    pass
        result = diagnostic_report(report, Trace())
        try:
            if output.is_symlink() or not output.is_file() or not 0 < output.stat().st_size <= MAX_DIAGNOSTIC_BYTES:
                return result
            worker = json.loads(output.read_text(encoding='utf-8'))
            if type(worker) is dict and worker.get('normal_report') == report and valid_trace(worker):
                result = worker
        except (OSError, ValueError, TypeError, RecursionError):
            pass
        return result


def valid_trace(value):
    # 最终诊断只接受本脚本产生的固定 schema，拒绝任意文字字段。
    if type(value) is not dict or set(value) != {'schema_version', 'check', 'ok', 'synthetic_only',
            'normal_script_sha256', 'normal_report', 'trace', 'trace_dropped', 'trace_failures'}:
        return False
    if value['schema_version'] != 1 or value['check'] != 'windows_normal_startup_diagnostic' or value['synthetic_only'] is not True:
        return False
    if value['normal_script_sha256'] != NORMAL_SHA256 or type(value['trace']) is not list or len(value['trace']) > TRACE_LIMIT:
        return False
    if type(value['normal_report']) is not dict:
        return False
    if any(type(value[key]) is not int or value[key] < 0 for key in ('trace_dropped', 'trace_failures')):
        return False
    for event in value['trace']:
        if not valid_event(event):
            return False
    return type(value['ok']) is bool and value['ok'] is value['normal_report'].get('ok')


def valid_event(event):
    common = {'sequence', 'elapsed_ms', 'case', 'launch', 'event'}
    if type(event) is not dict or not common <= set(event):
        return False
    if any(type(event[key]) is not int or event[key] < 0 for key in ('sequence', 'elapsed_ms', 'launch')) or event['case'] not in ('clean', 'corrupt-cache'):
        return False
    fields = set(event) - common
    if event['event'] == 'job':
        return fields == {'active'} and type(event['active']) is int and event['active'] >= 0
    if event['event'] == 'render_probe':
        return (fields == {'result_type', 'frontend_url', 'app_shell', 'bridge_ready'}
                and event['result_type'] in ('dict', 'none', 'other')
                and event['frontend_url'] in ('expected', 'bootstrap_about_blank', 'other', 'missing')
                and all(event[key] is None or type(event[key]) is bool for key in ('app_shell', 'bridge_ready')))
    if event['event'] == 'target_info':
        return (fields == {'result_type', 'target_info_type', 'type', 'scheme', 'same_host', 'same_origin',
                           'path_identity', 'query_identity', 'exact_expected'}
                and all(type(event[key]) is str for key in ('result_type', 'target_info_type', 'type',
                    'scheme', 'path_identity', 'query_identity'))
                and event['result_type'] in ('dict', 'none', 'other')
                and event['target_info_type'] in ('dict', 'missing', 'other')
                and event['type'] in CATALOG_TYPES and event['scheme'] in CATALOG_SCHEMES
                and event['path_identity'] in CATALOG_PATHS and event['query_identity'] in CATALOG_QUERIES
                and all(type(event[key]) is bool for key in ('same_host', 'same_origin', 'exact_expected')))
    if event['event'] == 'target_catalog':
        if (fields != {'response_status', 'entry_count', 'scanned_count', 'dropped_count', 'omitted_count',
                       'exact_expected_count', 'truncated', 'entries'}
                or event['response_status'] not in ('ok', 'other') or type(event['entry_count']) is not int
                or not 0 <= event['entry_count'] <= normal.MAX_MESSAGE
                or any(type(event[key]) is not int or event[key] < 0 for key in ('scanned_count', 'dropped_count', 'omitted_count'))
                or event['scanned_count'] != (event['entry_count'] if event['entry_count'] <= 32 else 0)
                or event['dropped_count'] != event['entry_count'] - event['scanned_count']
                or event['omitted_count'] != event['entry_count'] - min(event['scanned_count'], MAX_CATALOG_ROWS)
                or type(event['truncated']) is not bool or event['truncated'] is not (event['entry_count'] > MAX_CATALOG_ROWS)
                or type(event['entries']) is not list or len(event['entries']) != min(event['scanned_count'], MAX_CATALOG_ROWS)):
            return False
        count = event['exact_expected_count']
        if (event['dropped_count'] and count is not None
                or not event['dropped_count'] and (type(count) is not int or not 0 <= count <= event['scanned_count'])):
            return False
        for row in event['entries']:
            if (type(row) is not dict or set(row) != {'type', 'scheme', 'same_origin', 'path_identity', 'query_identity', 'exact_expected'}
                    or any(type(row[key]) is not str for key in ('type', 'scheme', 'path_identity', 'query_identity'))
                    or row['type'] not in CATALOG_TYPES or row['scheme'] not in CATALOG_SCHEMES
                    or row['path_identity'] not in CATALOG_PATHS or row['query_identity'] not in CATALOG_QUERIES
                    or type(row['same_origin']) is not bool or type(row['exact_expected']) is not bool):
                return False
        return True
    if event['event'] == 'callback_diagnostic':
        return valid_callback_result({key: event[key] for key in fields}, 8)
    if event['event'] in ('window', 'listener', 'target'):
        states = {'window': ('pending', 'matched', 'error'), 'listener': ('pending', 'owned', 'error'),
                  'target': ('pending', 'matched', 'error')}
        return (fields == ({'state', 'reason'} if event.get('state') == 'error' else {'state'})
                and event.get('state') in states[event['event']]
                and ('reason' not in event or event['reason'] in normal.REASONS))
    if event['event'] == 'tcp_listeners':
        if fields != {'ipv4', 'ipv6'}:
            return False
        for family in ('ipv4', 'ipv6'):
            flags = event[family]
            if type(flags) is not dict or set(flags) != LISTENER_FIELDS | {'table_available', 'complete'}:
                return False
            if any(type(flags[key]) is not bool for key in ('table_available', 'complete')):
                return False
            if any(type(flags[key]) is not int or flags[key] < 0 for key in LISTENER_FIELDS):
                return False
            if any(flags[key] > flags['listeners_on_port'] for key in LISTENER_FIELDS):
                return False
        return True
    if event['event'] not in ('snapshot', 'before_cleanup') or fields != {'active', 'windows', 'profile', 'first_matching_hwnd', 'owned_listener_seen', 'matching_target_seen'}:
        return False
    if (event['active'] is not None and (type(event['active']) is not int or event['active'] < 0)) or type(event['first_matching_hwnd']) is not int or event['first_matching_hwnd'] < 0:
        return False
    if any(type(event[key]) is not bool for key in ('owned_listener_seen', 'matching_target_seen')):
        return False
    profile = event['profile']
    if type(profile) is not dict or set(profile) != {'profile_json', 'active_json', 'app_db'} or any(flag is not None and type(flag) is not bool for flag in profile.values()):
        return False
    windows = event['windows']
    if type(windows) is not list or len(windows) > MAX_WINDOWS:
        return False
    for window in windows:
        if type(window) is not dict or set(window) not in ({'visible', 'title', 'class'}, {'visible', 'title', 'class', 'error'}):
            return False
        if type(window['visible']) is not bool or window['title'] not in ('sjtu', 'error', 'other') or window['class'] not in ('dialog', 'windows_forms', 'other'):
            return False
        if 'error' in window:
            flags = window['error']
            if window['class'] != 'dialog' or type(flags) is not dict or set(flags) != {'missing_modules', 'import_error', 'bootloader_failed_script'}:
                return False
            if any(type(flags[key]) is not bool for key in ('import_error', 'bootloader_failed_script')):
                return False
            if type(flags['missing_modules']) is not list or len(flags['missing_modules']) > 8 or any(type(module) is not str or not re.fullmatch(r'[a-zA-Z0-9_.]{1,128}', module) for module in flags['missing_modules']):
                return False
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--normal-output', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--callback-directory', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    bundle, output = args.bundle.resolve(), args.output.resolve()
    try:
        if output.exists() or output.is_relative_to(bundle):
            raise normal.GateError('environment', 'invalid_input')
        if args.worker:
            if args.normal_output is None:
                raise normal.GateError('environment', 'invalid_input')
            normal_output = args.normal_output.resolve()
            if normal_output.exists() or normal_output.is_relative_to(bundle) or normal_output == output:
                raise normal.GateError('environment', 'invalid_input')
            callback_directory = None if args.callback_directory is None else args.callback_directory.resolve()
            if callback_directory is not None and (callback_directory.is_relative_to(bundle) or callback_directory.is_symlink()):
                raise normal.GateError('environment', 'invalid_input')
            result = run_diagnostic(bundle, callback_directory=callback_directory)
            write_json(output, result)
            write_json(normal_output, result['normal_report'])
        else:
            if sys.platform != 'win32' or os.environ.get('GITHUB_ACTIONS') != 'true':
                raise normal.GateError('environment', 'unsupported_environment')
            result = supervise(bundle, callback_directory=output.parent)
            write_json(output, result)
    except normal.GateError as error:
        result = diagnostic_report(normal.failure_report(error.stage, error.reason), Trace())
        if not output.exists() and not output.is_relative_to(bundle):
            write_json(output, result)
    except (OSError, ValueError):
        return 2
    print(json.dumps({'ok': result['ok'], 'check': result['check'], 'stage': result['normal_report'].get('stage'),
                      'reason': result['normal_report'].get('reason'), 'trace_count': len(result['trace'])}))
    return 0 if result['ok'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
