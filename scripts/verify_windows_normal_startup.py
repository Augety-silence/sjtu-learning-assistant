"""在隔离 Windows CI 中无参数启动真实安装包，核对界面、桥接和首次资料。"""
from __future__ import annotations

import argparse
import ast
import base64
from contextlib import closing
import ctypes
from ctypes import wintypes
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant import __version__
from sjtu_learning_assistant.frontend_startup import RENDER_PROBE, frontend_url, validate_frontend

MAX_MESSAGE = 256 * 1024
STAGES = frozenset({'environment', 'resources', 'spawn', 'window', 'page', 'render',
                    'bridge', 'close', 'cleanup', 'profile', 'sqlite', 'complete'})
REASONS = frozenset({'unsupported_environment', 'invalid_input', 'resources_changed',
                     'native_failure', 'process_exited', 'timeout', 'wrong_target',
                     'invalid_response', 'render_not_ready', 'bridge_failed',
                     'credentials_present', 'normal_close_failed', 'cleanup_failed',
                     'profile_invalid', 'sqlite_invalid', 'unexpected_failure'})
CLOSE_PHASES = frozenset({'identity', 'message', 'drain', 'exit_wait', 'exit_code', 'complete'})
TARGET_INFO_MISMATCHES = frozenset({'shape', 'identity', 'type', 'url'})
TARGET_INFO_URL_KINDS = frozenset({'expected', 'empty', 'about_blank', 'same_origin_other',
                                 'foreign_origin', 'other_scheme', 'missing', 'invalid'})
LAUNCH_BOOL_FIELDS = frozenset({'argv_no_parameters', 'app_shell', 'bridge_ready', 'real_bridge_readback',
                               'window_and_page_owned', 'normal_closed', 'owned_children_reaped',
                               'client_closed', 'close_process_exit_available', 'target_info_initial_blank'})
LAUNCH_INT_FIELDS = frozenset({'executable_pid', 'close_remaining_ms', 'close_message_return', 'close_message_winerror',
                              'close_active_processes', 'close_wait_result', 'close_wait_winerror',
                              'close_process_exit_winerror', 'close_process_exit_code', 'cleanup_winerror', 'cdp_error_code'})
ERROR_TYPES = frozenset({'PermissionError', 'OSError', 'TimeoutError', 'RuntimeError', 'ValueError',
                        'TypeError', 'KeyError', 'FileNotFoundError', 'GateError', 'Exception'})


def safe_launch_evidence(value):
    """仅保留原调用点产生的固定状态；不保留异常正文或任何路径。"""
    if type(value) is not dict:
        return {}
    result = {key: item for key, item in value.items()
              if key in LAUNCH_BOOL_FIELDS and type(item) is bool
              or key in LAUNCH_INT_FIELDS and type(item) is int}
    for key, allowed in (('close_phase', CLOSE_PHASES), ('cleanup_stage', STAGES),
                         ('cleanup_reason', REASONS), ('cleanup_error_type', ERROR_TYPES),
                         ('target_info_mismatch', TARGET_INFO_MISMATCHES),
                         ('target_info_url_kind', TARGET_INFO_URL_KINDS)):
        if type(value.get(key)) is str and value[key] in allowed:
            result[key] = value[key]
    if value.get('cdp_failure') in {'protocol_error', 'javascript_exception', 'missing_result', 'initial_context'}:
        result['cdp_failure'] = value['cdp_failure']
    return result


def target_info_url_kind(value, expected):
    """仅记录固定 URL 类别；不记录地址、哈希、查询参数或页面正文。"""
    if value is None:
        return 'missing'
    if type(value) is not str:
        return 'invalid'
    if value == '':
        return 'empty'
    normalized = value.split('#', 1)[0]
    if normalized == expected:
        return 'expected'
    if normalized == 'about:blank':
        return 'about_blank'
    try:
        parsed, expected_parts = urlsplit(value), urlsplit(expected)
        if parsed.scheme not in {'http', 'https'}:
            return 'other_scheme'
        default_ports = {'http': 80, 'https': 443}
        origin = (parsed.scheme, parsed.hostname, parsed.port or default_ports[parsed.scheme])
        expected_origin = (expected_parts.scheme, expected_parts.hostname,
                           expected_parts.port or default_ports[expected_parts.scheme])
        return 'same_origin_other' if origin == expected_origin else 'foreign_origin'
    except (ValueError, KeyError):
        return 'invalid'


class GateError(RuntimeError):
    def __init__(self, stage, reason):
        self.stage = stage if stage in STAGES else 'environment'
        self.reason = reason if reason in REASONS else 'unexpected_failure'
        self.normal_gui_invoked = False
        self.evidence = {}
        super().__init__(self.reason)


class InitialContextPending(GateError):
    """同一已绑定页面导航时尚未创建首个JS上下文。"""


def remaining(deadline, stage, cap=3.0):
    value = deadline - time.monotonic()
    if value <= 0:
        raise GateError(stage, 'timeout')
    return min(cap, value)


def file_hash(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def frontend_snapshot(bundle):
    candidates = [bundle / '_internal/dashboard-web/dist/index.html',
                  bundle / 'dashboard-web/dist/index.html']
    indices = [path for path in candidates if path.is_file() and not path.is_symlink()]
    if not indices or len({file_hash(path) for path in indices}) != 1:
        raise GateError('resources', 'invalid_input')
    index = indices[0]
    validate_frontend(index)
    snapshots = {}
    for entry in indices:
        files = sorted(entry.parent.rglob('*'))
        if len(files) > 4096 or any(path.is_symlink() for path in files):
            raise GateError('resources', 'invalid_input')
        for path in files:
            if path.is_file():
                snapshots[str(path.relative_to(bundle))] = file_hash(path)
    return index, snapshots


def isolated_environment(private, root, port):
    # 继承必要的系统启动信息，不继承令牌、代理、用户配置或 WebView2 覆盖项。
    allowed = {'systemroot', 'windir', 'systemdrive', 'comspec', 'path', 'pathext',
               'processor_architecture', 'number_of_processors'}
    env = {key: value for key, value in os.environ.items() if key.casefold() in allowed}
    directories = (('HOME', 'home'), ('USERPROFILE', 'home'),
                   ('APPDATA', 'roaming'), ('LOCALAPPDATA', 'local'),
                   ('TEMP', 'temp'), ('TMP', 'temp'))
    if sys.platform == 'win32':
        # Windows KnownFolder 会按 USERPROFILE 展开 AppData；必须与显式环境一致。
        directories = (('HOME', 'home'), ('USERPROFILE', 'home'),
                       ('APPDATA', 'home/AppData/Roaming'), ('LOCALAPPDATA', 'home/AppData/Local'),
                       ('TEMP', 'home/AppData/Local/Temp'), ('TMP', 'home/AppData/Local/Temp'))
    for key, directory in directories:
        path = private / directory
        path.mkdir(parents=True, exist_ok=True)
        env[key] = str(path)
    archive = private / 'archive'
    archive.mkdir(parents=True, exist_ok=True)
    env.update(SJTU_VERSION_ROOT=str(root), SJTU_APP_SUPPORT_DIR=str(root),
               SJTU_ARCHIVE_ROOT=str(archive),
               PYTHON_KEYRING_BACKEND='keyring.backends.fail.Keyring',
               PYTHONUTF8='1', PYTHONIOENCODING='utf-8',
               WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f'--remote-debugging-port={port}')
    return env


def reserve_port():
    with closing(socket.socket()) as listener:
        listener.bind(('127.0.0.1', 0))
        return listener.getsockname()[1]


class CDPClient:
    """只连接已验证的本机调试端口；标准库实现有界 WebSocket 消息。"""
    def __init__(self, url, port, deadline):
        parts = urlsplit(url)
        if (parts.scheme != 'ws' or parts.hostname not in ('127.0.0.1', 'localhost')
                or parts.port != port or parts.username or parts.password
                or not parts.path.startswith('/devtools/page/') or parts.fragment):
            raise GateError('page', 'wrong_target')
        self.deadline, self.sequence = deadline, 0
        self.sock = socket.create_connection(('127.0.0.1', port), remaining(deadline, 'page'))
        self.buffer = b''
        try:
            key = base64.b64encode(secrets.token_bytes(16)).decode('ascii')
            path = parts.path + ('?' + parts.query if parts.query else '')
            request = (f'GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n'
                       f'Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n'
                       'Sec-WebSocket-Version: 13\r\n\r\n').encode('ascii')
            self.sock.sendall(request)
            while b'\r\n\r\n' not in self.buffer:
                self.sock.settimeout(remaining(deadline, 'page'))
                block = self.sock.recv(4096)
                if not block or len(self.buffer) + len(block) > MAX_MESSAGE:
                    raise GateError('page', 'invalid_response')
                self.buffer += block
            header, self.buffer = self.buffer.split(b'\r\n\r\n', 1)
            lines = header.decode('ascii').split('\r\n')
            headers = dict(line.split(':', 1) for line in lines[1:] if ':' in line)
            headers = {key.casefold(): value.strip() for key, value in headers.items()}
            expected = base64.b64encode(hashlib.sha1(
                (key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode('ascii')).digest()).decode('ascii')
            if (lines[0].split()[1] != '101' or headers.get('sec-websocket-accept') != expected
                    or headers.get('upgrade', '').casefold() != 'websocket'):
                raise GateError('page', 'invalid_response')
        except BaseException:
            self.close()
            raise

    def close(self):
        self.sock.close()

    def _read(self, count, stage):
        while len(self.buffer) < count:
            self.sock.settimeout(remaining(self.deadline, stage))
            block = self.sock.recv(min(65536, count - len(self.buffer)))
            if not block:
                raise GateError(stage, 'invalid_response')
            self.buffer += block
        value, self.buffer = self.buffer[:count], self.buffer[count:]
        return value

    def _send(self, value, opcode=1):
        payload = value if isinstance(value, bytes) else json.dumps(value).encode('utf-8')
        if len(payload) > MAX_MESSAGE:
            raise GateError('page', 'invalid_response')
        size = len(payload)
        header = bytes((0x80 | opcode, 0x80 | (size if size < 126 else 126 if size < 65536 else 127)))
        if size >= 126:
            header += struct.pack('!H' if size < 65536 else '!Q', size)
        mask = secrets.token_bytes(4)
        self.sock.sendall(header + mask + bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload)))

    def _message(self, stage):
        message, started = bytearray(), False
        while True:
            first, second = self._read(2, stage)
            if first & 0x70 or second & 0x80:
                raise GateError(stage, 'invalid_response')
            opcode, size = first & 15, second & 127
            if size == 126:
                size = struct.unpack('!H', self._read(2, stage))[0]
            elif size == 127:
                size = struct.unpack('!Q', self._read(8, stage))[0]
            if size > MAX_MESSAGE or len(message) + size > MAX_MESSAGE:
                raise GateError(stage, 'invalid_response')
            payload = self._read(size, stage)
            if opcode == 8:
                raise GateError(stage, 'invalid_response')
            if opcode in (9, 10):
                if not first & 0x80 or size > 125:
                    raise GateError(stage, 'invalid_response')
                if opcode == 9:
                    self._send(payload, 10)
                continue
            if opcode == 1 and not started:
                started = True
            elif opcode != 0 or not started:
                raise GateError(stage, 'invalid_response')
            message.extend(payload)
            if first & 0x80:
                return json.loads(message.decode('utf-8'))

    def call(self, method, params, stage):
        self.sequence += 1
        identity = self.sequence
        self.sock.settimeout(remaining(self.deadline, stage))
        self._send({'id': identity, 'method': method, 'params': params})
        while True:
            value = self._message(stage)
            if type(value) is not dict:
                raise GateError(stage, 'invalid_response')
            if value.get('id') != identity:
                continue
            if 'error' in value or type(value.get('result')) is not dict:
                raw = value.get('error')
                initial = (method == 'Runtime.evaluate' and stage == 'render' and type(raw) is dict
                    and raw.get('code') == -32000 and raw.get('message') in {
                        'Cannot find context with specified id', 'Execution context was destroyed.',
                        'Cannot find default execution context'})
                error = (InitialContextPending if initial else GateError)(stage, 'invalid_response')
                error.evidence = {'cdp_failure': 'initial_context' if initial else 'protocol_error'}
                if type(raw) is dict and type(raw.get('code')) is int:
                    error.evidence['cdp_error_code'] = raw['code']
                raise error
            return value['result']

    def evaluate(self, expression, stage):
        result = self.call('Runtime.evaluate', {'expression': expression, 'awaitPromise': True,
                                               'returnByValue': True}, stage)
        if 'exceptionDetails' in result or type(result.get('result')) is not dict:
            error = GateError(stage, 'invalid_response')
            error.evidence = {'cdp_failure': 'javascript_exception' if 'exceptionDetails' in result else 'missing_result'}
            raise error
        return result['result'].get('value')


def discover_target(port, url, deadline):
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=remaining(deadline, 'page'))
    try:
        connection.request('GET', '/json/list')
        response = connection.getresponse()
        chunks, size = [], 0
        while True:
            timeout = remaining(deadline, 'page')
            transport = connection.sock or getattr(getattr(response.fp, 'raw', None), '_sock', None)
            if transport is not None:
                transport.settimeout(timeout)
            block = response.read1(min(65536, MAX_MESSAGE + 1 - size))
            if not block:
                break
            chunks.append(block)
            size += len(block)
            if size > MAX_MESSAGE:
                raise GateError('page', 'invalid_response')
        raw = b''.join(chunks)
        if response.status != 200 or len(raw) > MAX_MESSAGE:
            raise GateError('page', 'invalid_response')
        value = json.loads(raw)
        if type(value) is not list or len(value) > 32:
            raise GateError('page', 'invalid_response')
        matches = [row for row in value if type(row) is dict and row.get('type') == 'page'
                   and str(row.get('url', '')).split('#')[0] == url]
        if len(matches) > 1:
            raise GateError('page', 'wrong_target')
        if not matches:
            return None
        row = matches[0]
        if type(row.get('id')) is not str or type(row.get('webSocketDebuggerUrl')) is not str:
            raise GateError('page', 'invalid_response')
        return row
    except socket.timeout:
        if time.monotonic() >= deadline:
            raise GateError('page', 'timeout') from None
        raise
    finally:
        connection.close()


class STARTUPINFO(ctypes.Structure):
    _fields_ = [('cb', wintypes.DWORD), ('reserved', wintypes.LPWSTR), ('desktop', wintypes.LPWSTR),
                ('title', wintypes.LPWSTR), *[(name, wintypes.DWORD) for name in
                    ('x', 'y', 'xsize', 'ysize', 'xcount', 'ycount', 'fill', 'flags')],
                ('show', wintypes.WORD), ('reserved_size', wintypes.WORD), ('reserved2', ctypes.c_void_p),
                ('stdin', wintypes.HANDLE), ('stdout', wintypes.HANDLE), ('stderr', wintypes.HANDLE)]


class PROCESSINFO(ctypes.Structure):
    _fields_ = [('process', wintypes.HANDLE), ('thread', wintypes.HANDLE),
                ('pid', wintypes.DWORD), ('tid', wintypes.DWORD)]


class JOBLIMIT(ctypes.Structure):
    _fields_ = [('user', ctypes.c_int64), ('job_user', ctypes.c_int64), ('flags', wintypes.DWORD),
                ('min_working', ctypes.c_size_t), ('max_working', ctypes.c_size_t),
                ('process_limit', wintypes.DWORD), ('affinity', ctypes.c_size_t),
                ('priority', wintypes.DWORD), ('scheduling', wintypes.DWORD)]


class JOBEXTENDED(ctypes.Structure):
    _fields_ = [('basic', JOBLIMIT), ('io', ctypes.c_uint64 * 6),
                ('process_memory', ctypes.c_size_t), ('job_memory', ctypes.c_size_t),
                ('peak_process_memory', ctypes.c_size_t), ('peak_job_memory', ctypes.c_size_t)]


class JOBACCOUNTING(ctypes.Structure):
    _fields_ = [(name, ctypes.c_int64) for name in ('user', 'kernel', 'period_user', 'period_kernel')] + [
        (name, wintypes.DWORD) for name in ('faults', 'total', 'active', 'terminated')]


class OwnedWindowsProcess:
    """只管理本次创建并加入私有 Job 的进程；从不按名字关闭进程。"""
    def __init__(self, application, env, cwd):
        self.application, self.closed, self.info = application.resolve(), False, PROCESSINFO()
        self.ci_policy = None
        self.job, self.assigned = None, False
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        signatures = {
            'CreateJobObjectW': ([ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
            'SetInformationJobObject': ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD], wintypes.BOOL),
            'QueryInformationJobObject': ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p], wintypes.BOOL),
            'AssignProcessToJobObject': ([wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
            'IsProcessInJob': ([wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)], wintypes.BOOL),
            'OpenProcess': ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
            'QueryFullProcessImageNameW': ([wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
            'CreateProcessW': ([wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
                                wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
                                ctypes.POINTER(STARTUPINFO), ctypes.POINTER(PROCESSINFO)], wintypes.BOOL),
            'ResumeThread': ([wintypes.HANDLE], wintypes.DWORD),
            'TerminateProcess': ([wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
            'TerminateJobObject': ([wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
            'WaitForSingleObject': ([wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
            'GetExitCodeProcess': ([wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
            'CloseHandle': ([wintypes.HANDLE], wintypes.BOOL),
        }
        for name, (arguments, result) in signatures.items():
            function = getattr(self.kernel, name)
            function.argtypes, function.restype = arguments, result
        self.user.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t,
                                                 ctypes.c_ssize_t, wintypes.UINT, wintypes.UINT,
                                                 ctypes.POINTER(ctypes.c_size_t)]
        self.user.SendMessageTimeoutW.restype = ctypes.c_ssize_t
        try:
            self.job = self.kernel.CreateJobObjectW(None, None)
            limits = JOBEXTENDED()
            limits.basic.flags = 0x2000  # 最后一个私有 Job 句柄关闭时回收其成员。
            if not self.job or not self.kernel.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise GateError('spawn', 'native_failure')
            startup = STARTUPINFO()
            startup.cb = ctypes.sizeof(startup)
            command = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(self.application)]))
            environment = ctypes.create_unicode_buffer('\0'.join(
                f'{key}={value}' for key, value in sorted(env.items(), key=lambda item: item[0].casefold())) + '\0\0')
            # WebView2 150+ 在高权限 host 中忽略环境调试参数；仅临时 CI 策略传递。
            from scripts.windows_ci_webview2_policy import install_ci_policy
            self.ci_policy = install_ci_policy(self.application, env)
            if not self.kernel.CreateProcessW(str(self.application), command, None, None, False,
                    0x4 | 0x400, environment, str(cwd), ctypes.byref(startup), ctypes.byref(self.info)):
                raise GateError('spawn', 'native_failure')
            if not self.kernel.AssignProcessToJobObject(self.job, self.info.process):
                raise GateError('spawn', 'native_failure')
            self.assigned = True
            if self.kernel.ResumeThread(self.info.thread) == 0xFFFFFFFF:
                raise GateError('spawn', 'native_failure')
            self.kernel.CloseHandle(self.info.thread)
            self.info.thread = None
        except BaseException:
            if not self.cleanup():
                raise GateError('cleanup', 'cleanup_failed') from None
            raise

    def _process_identity(self, pid):
        handle = self.kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return None
        try:
            member = wintypes.BOOL()
            if not self.kernel.IsProcessInJob(handle, self.job, ctypes.byref(member)) or not member.value:
                return None
            name, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
            if not self.kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)):
                return None
            return Path(name.value)
        finally:
            self.kernel.CloseHandle(handle)

    def active_count(self):
        accounting = JOBACCOUNTING()
        if not self.kernel.QueryInformationJobObject(self.job, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None):
            raise GateError('cleanup', 'native_failure')
        return accounting.active

    def window(self):
        windows, failed = [], []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def inspect(hwnd, _):
            if not self.user.IsWindowVisible(hwnd):
                return True
            title = ctypes.create_unicode_buffer(256)
            self.user.GetWindowTextW(hwnd, title, len(title))
            if title.value != 'SJTU 学习助手':
                return True
            pid = wintypes.DWORD()
            self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            image = self._process_identity(pid.value)
            if image is None or os.path.normcase(str(image)) != os.path.normcase(str(self.application)):
                return True
            kind = ctypes.create_unicode_buffer(256)
            self.user.GetClassNameW(hwnd, kind, len(kind))
            if kind.value == '#32770':
                failed.append(hwnd)
            elif kind.value.startswith('WindowsForms'):
                windows.append(hwnd)
            return True
        callback = callback_type(inspect)
        self.user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        if not self.user.EnumWindows(callback, 0):
            raise GateError('window', 'native_failure')
        if failed:
            raise GateError('window', 'native_failure')
        if len(windows) > 1:
            raise GateError('window', 'wrong_target')
        return windows[0] if windows else None

    def owns_listener(self, port):
        table_api = ctypes.WinDLL('iphlpapi', use_last_error=True).GetExtendedTcpTable
        table_api.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
                              wintypes.ULONG, ctypes.c_int, wintypes.ULONG]
        table_api.restype = wintypes.DWORD
        size = wintypes.DWORD()
        status = table_api(None, ctypes.byref(size), False, socket.AF_INET, 3, 0)
        if status != 122 or not 4 <= size.value <= 4 * 1024 * 1024:
            raise GateError('page', 'native_failure')
        table = ctypes.create_string_buffer(size.value)
        if table_api(table, ctypes.byref(size), False, socket.AF_INET, 3, 0):
            return False
        raw = table.raw[:size.value]
        count = struct.unpack_from('<I', raw)[0]
        if 4 + count * 24 > len(raw):
            raise GateError('page', 'native_failure')
        for index in range(count):
            _, address, local_port, _, _, pid = struct.unpack_from('<6I', raw, 4 + index * 24)
            if socket.ntohs(local_port & 0xffff) != port:
                continue
            if socket.inet_ntoa(struct.pack('<I', address)) != '127.0.0.1':
                raise GateError('page', 'wrong_target')
            image = self._process_identity(pid)
            if image is None or image.name.casefold() != 'msedgewebview2.exe':
                raise GateError('page', 'wrong_target')
            return True
        return False

    def normal_close(self, hwnd, deadline):
        evidence = dict(close_phase='identity')
        try:
            if self.window() != hwnd:
                raise GateError('close', 'wrong_target')
            evidence['close_phase'] = 'message'
            result = ctypes.c_size_t()
            timeout = int(remaining(deadline, 'close', 2) * 1000)
            evidence['close_remaining_ms'] = max(0, int((deadline - time.monotonic()) * 1000))
            sent = self.user.SendMessageTimeoutW(hwnd, 0x10, 0, 0, 0x3, timeout, ctypes.byref(result))
            if not sent:
                # 必须先读取本次失败的 last_error；后续回读或强杀不能替代它。
                evidence['close_message_winerror'] = int(ctypes.get_last_error())
            evidence['close_message_return'] = int(sent)
            if not sent:
                raise GateError('close', 'normal_close_failed')
            close_deadline = min(deadline, time.monotonic() + 8)
            evidence['close_phase'] = 'drain'
            while True:
                active = self.active_count()
                evidence['close_active_processes'] = int(active)
                if not active:
                    break
                remaining(close_deadline, 'close')
                time.sleep(0.1)
            evidence['close_phase'] = 'exit_wait'
            waited = self.kernel.WaitForSingleObject(self.info.process, 0)
            if waited == 0xFFFFFFFF:
                evidence['close_wait_winerror'] = int(ctypes.get_last_error())
            evidence['close_wait_result'] = int(waited)
            if waited != 0:
                raise GateError('close', 'normal_close_failed')
            evidence['close_phase'] = 'exit_code'
            exit_code = wintypes.DWORD()
            available = self.kernel.GetExitCodeProcess(self.info.process, ctypes.byref(exit_code))
            if not available:
                evidence['close_process_exit_winerror'] = int(ctypes.get_last_error())
            evidence['close_process_exit_available'] = bool(available)
            if not available:
                raise GateError('close', 'normal_close_failed')
            evidence['close_process_exit_code'] = int(exit_code.value)
            if exit_code.value != 0:
                raise GateError('close', 'normal_close_failed')
            self.closed = True
        except GateError as error:
            error.evidence.update(safe_launch_evidence(evidence))
            raise

    def cleanup(self):
        reaped = True
        try:
            # AssignJob 失败时，主进程仍暂停且不属于 Job，必须单独确认收回。
            if self.info.process and not self.assigned:
                state = self.kernel.WaitForSingleObject(self.info.process, 0)
                if state == 258:
                    terminated = self.kernel.TerminateProcess(self.info.process, 2)
                    state = self.kernel.WaitForSingleObject(self.info.process, 3000)
                    reaped = bool(terminated) and state == 0
                else:
                    reaped = state == 0
            if self.job:
                if self.active_count():
                    if not self.kernel.TerminateJobObject(self.job, 2):
                        reaped = False
                    deadline = time.monotonic() + 4
                    while self.active_count() and time.monotonic() < deadline:
                        time.sleep(0.05)
                    reaped = reaped and self.active_count() == 0
        except Exception:
            reaped = False
        finally:
            for handle in (self.info.thread, self.info.process, self.job):
                if handle:
                    self.kernel.CloseHandle(handle)
            self.info.thread = self.info.process = self.job = None
            policy = getattr(self, 'ci_policy', None)
            if policy is not None:
                try:
                    policy.close()
                except Exception:
                    reaped = False
                self.ci_policy = None
        return reaped


def bridge_expression(archive):
    return """(async () => {
      const settings = await window.pywebview.api.invoke('settings_status', {});
      const overview = await window.pywebview.api.invoke('overview', {});
      const s = settings?.data, o = overview?.data;
      return {
        settings_ok: settings?.ok === true, overview_ok: overview?.ok === true,
        credentials_absent: !!s && ['canvas_token_saved','mail_password_saved','cloud_token_saved',
          'ai_key_saved','asr_key_saved'].every(k => s[k] === false),
        archive_isolated: s?.archive_root === ARCHIVE,
        ai_disabled: s?.ai_enabled === false,
        recording_disabled: s?.recording_asr_enabled === false && s?.recording_asr_paused === true,
        local_credentials_ready: s?.credential_storage_name === '本机加密配置文件' && !s?.credential_status_error,
        overview_empty: !!o && o.courses === 0 && o.upcoming_deadlines === 0 && o.unread_emails === 0 &&
          Array.isArray(o.deadlines) && o.deadlines.length === 0 && Array.isArray(o.messages) && o.messages.length === 0
      };
    })()""".replace('ARCHIVE', json.dumps(str(archive)))


def verify_profile(root):
    line = '.'.join(__version__.split('.')[:2])
    profile = root / 'version-profiles' / line
    try:
        metadata_path, active_path = profile / 'profile.json', root / 'version-profiles/active.json'
        if profile.is_symlink() or metadata_path.is_symlink() or active_path.is_symlink():
            raise GateError('profile', 'profile_invalid')
        metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
        active = json.loads(active_path.read_text(encoding='utf-8'))
        if (type(metadata) is not dict or type(metadata.get('format')) is not int or metadata.get('format') != 1 or metadata.get('line') != line
                or metadata.get('version') != __version__ or metadata.get('database_seed') != 'empty'
                or metadata.get('original_profile_preserved') is not True
                or type(active) is not dict or type(active.get('format')) is not int or active.get('format') != 1
                or active.get('line') != line or active.get('version') != __version__):
            raise GateError('profile', 'profile_invalid')
    except (OSError, ValueError, RecursionError) as error:
        raise GateError('profile', 'profile_invalid') from error
    database = profile / 'data/app.db'
    try:
        if database.is_symlink() or not database.is_file():
            raise GateError('sqlite', 'sqlite_invalid')
        with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=2)) as connection:
            integrity = connection.execute('PRAGMA integrity_check').fetchall()
            revision = connection.execute('SELECT version_num FROM alembic_version').fetchall()
            counts = [connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
                      for table in ('courses', 'assignments', 'items')]
        # 读取同候选源码的常量；校验器不加载数据库服务或引入额外依赖。
        SCHEMA_VERSION = expected_schema_version()
        if integrity != [('ok',)] or revision != [(SCHEMA_VERSION,)] or counts != [0, 0, 0]:
            raise GateError('sqlite', 'sqlite_invalid')
    except (OSError, sqlite3.Error, ValueError) as error:
        raise GateError('sqlite', 'sqlite_invalid') from error
    return {'version': __version__, 'line': line, 'database_seed': 'empty',
            'sqlite_integrity': 'ok', 'sqlite_revision': SCHEMA_VERSION,
            'empty_learning_tables': True, 'settings_json_present': (profile / 'settings.json').is_file()}


def expected_schema_version():
    source = Path(__file__).resolve().parents[1] / 'sjtu_learning_assistant/desktop_database.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    versions = [node.value.value for node in tree.body if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == 'SCHEMA_VERSION' for target in node.targets)
                and isinstance(node.value, ast.Constant) and type(node.value.value) is str]
    if len(versions) != 1:
        raise GateError('sqlite', 'sqlite_invalid')
    return versions[0]


def run_launch(application, index, root, private, deadline, *, native_factory=OwnedWindowsProcess,
               cdp_factory=CDPClient, discover=discover_target):
    port = reserve_port()
    env = isolated_environment(private, root, port)
    url = frontend_url(file_hash(index)[:16])
    native, client, stage, normal_closed = None, None, 'spawn', False
    failure = None
    progress = dict(argv_no_parameters=False, app_shell=False, bridge_ready=False,
                    real_bridge_readback=False, window_and_page_owned=False, normal_closed=False,
                    owned_children_reaped=False, client_closed=True, target_info_initial_blank=False)

    def cleanup_error(error):
        # 次级清理失败仍使门禁失败，但不能覆盖较早的原生关闭首因。
        if 'cleanup_error_type' not in progress:
            name = type(error).__name__
            progress['cleanup_error_type'] = name if name in ERROR_TYPES else 'Exception'
            progress.update(cleanup_stage='cleanup', cleanup_reason='cleanup_failed')
            if type(getattr(error, 'winerror', None)) is int:
                progress['cleanup_winerror'] = error.winerror

    try:
        remaining(deadline, stage)
        native = native_factory(application, env, private)
        pid = getattr(getattr(native, 'info', None), 'pid', None)
        if type(pid) is int and 0 < pid <= 0xFFFFFFFF:
            progress['executable_pid'] = pid
        progress['argv_no_parameters'] = True
        hwnd, target = None, None
        while target is None:
            stage = 'window'
            remaining(deadline, stage)
            if native.active_count() == 0:
                raise GateError(stage, 'process_exited')
            hwnd = native.window()
            if hwnd is not None:
                stage = 'page'
                if native.owns_listener(port):
                    try:
                        target = discover(port, url, deadline)
                    except (ConnectionError, socket.timeout, http.client.HTTPException):
                        target = None
            if target is None:
                time.sleep(min(0.1, remaining(deadline, stage)))
        client = cdp_factory(target['webSocketDebuggerUrl'], port, deadline)
        progress['client_closed'] = False
        while True:
            remaining(deadline, 'page')
            info = client.call('Target.getTargetInfo', {}, 'page').get('targetInfo')
            mismatch = ('shape' if type(info) is not dict else
                        'identity' if info.get('targetId') != target['id'] else
                        'type' if info.get('type') != 'page' else None)
            if mismatch is not None:
                progress['target_info_mismatch'] = mismatch
                raise GateError('page', 'wrong_target')
            url_kind = target_info_url_kind(info.get('url'), url)
            progress['target_info_url_kind'] = url_kind
            if url_kind == 'expected':
                break
            if url_kind not in {'empty', 'about_blank'}:
                progress['target_info_mismatch'] = 'url'
                raise GateError('page', 'wrong_target')
            # 已由目录绑定精确 URL，且本次响应 ID/type 再次核验。
            # 仅等待空字符串或 about:blank 的初始元数据；最终仍须精确 URL。
            progress['target_info_initial_blank'] = True
            time.sleep(min(.1, remaining(deadline, 'page')))
        progress['window_and_page_owned'] = True
        stage = 'render'
        expected_url_seen = False
        while True:
            try:
                probe = client.evaluate(RENDER_PROBE, stage)
            except InitialContextPending:
                if expected_url_seen: raise
                # 只重试无副作用的首帧探测，不延长原截止时间，不重启应用。
                time.sleep(min(.1, remaining(deadline, stage)))
                continue
            if (not expected_url_seen and type(probe) is dict
                    and probe.get('frontend_url') == 'about:blank' and probe.get('app_shell') is False):
                # TargetInfo 已绑定本页，首帧上下文可能仍是初始空白页。
                # 只在首次预期页面出现前等待，继续使用原截止时间。
                time.sleep(min(0.1, remaining(deadline, stage)))
                continue
            if type(probe) is not dict or probe.get('frontend_url') != url:
                raise GateError(stage, 'wrong_target')
            expected_url_seen = True
            if probe.get('app_shell') is True and probe.get('bridge_ready') is True:
                progress.update(app_shell=True, bridge_ready=True)
                break
            time.sleep(min(0.1, remaining(deadline, stage)))
        stage = 'bridge'
        bridge = client.evaluate(bridge_expression(private / 'archive'), stage)
        required = {'settings_ok', 'overview_ok', 'credentials_absent', 'archive_isolated',
                    'ai_disabled', 'recording_disabled', 'local_credentials_ready', 'overview_empty'}
        if type(bridge) is not dict or set(bridge) != required:
            raise GateError(stage, 'invalid_response')
        if bridge['credentials_absent'] is not True:
            raise GateError(stage, 'credentials_present')
        if any(value is not True for value in bridge.values()):
            raise GateError(stage, 'bridge_failed')
        progress['real_bridge_readback'] = True
        client.close()
        client = None
        progress['client_closed'] = True
        stage = 'close'
        native.normal_close(hwnd, deadline)
        normal_closed = True
        progress['normal_closed'] = True
    except GateError as error:
        progress.update(safe_launch_evidence(error.evidence))
        failure = error
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        failure = GateError(stage, 'invalid_response')
    except Exception:
        failure = GateError(stage, 'unexpected_failure')
    finally:
        if client is not None:
            try:
                client.close()
                progress['client_closed'] = True
            except Exception as error:
                cleanup_error(error)
        if native is not None:
            try:
                progress['owned_children_reaped'] = bool(native.cleanup())
                if not progress['owned_children_reaped']:
                    cleanup_error(GateError('cleanup', 'cleanup_failed'))
            except Exception as error:
                cleanup_error(error)
        if 'cleanup_error_type' in progress and failure is None:
            failure = GateError('cleanup', 'cleanup_failed')
    if failure is not None:
        failure.normal_gui_invoked = native is not None
        failure.evidence = safe_launch_evidence(failure.evidence)
        failure.evidence.update(safe_launch_evidence(progress))
        raise failure from None
    if not normal_closed:
        raise GateError('close', 'normal_close_failed')
    try:
        profile = verify_profile(root)
    except GateError as error:
        error.normal_gui_invoked = True
        error.evidence.update(safe_launch_evidence(progress))
        raise
    return {'ok': True, 'stage': 'complete', 'reason': 'ok', 'normal_gui_invoked': True,
            'argv_no_parameters': True, 'app_shell': True, 'bridge_ready': True,
            'real_bridge_readback': True, 'window_and_page_owned': True,
            'normal_closed': True, 'owned_children_reaped': True, 'profile': profile,
            'target_info_initial_blank': progress['target_info_initial_blank']}


def validate_launch_result(value):
    flags = {'ok', 'normal_gui_invoked', 'argv_no_parameters', 'app_shell', 'bridge_ready',
             'real_bridge_readback', 'window_and_page_owned', 'normal_closed', 'owned_children_reaped'}
    allowed = flags | {'stage', 'reason', 'profile', 'executable_sha256', 'frontend_sha256',
                       'synthetic_only', 'cache_seed', 'bootstrap', 'cache_preserved', 'target_info_initial_blank'}
    if (type(value) is not dict or set(value) - allowed or any(value.get(key) is not True for key in flags)
            or value.get('stage') != 'complete' or value.get('reason') != 'ok'
            or type(value.get('profile')) is not dict
            or 'target_info_initial_blank' in value and type(value['target_info_initial_blank']) is not bool):
        raise GateError('complete', 'invalid_response')
    profile = value['profile']
    if (set(profile) != {'version', 'line', 'database_seed', 'sqlite_integrity', 'sqlite_revision',
                         'empty_learning_tables', 'settings_json_present'}
            or profile.get('version') != __version__
            or profile.get('line') != '.'.join(__version__.split('.')[:2])
            or profile.get('database_seed') != 'empty' or profile.get('sqlite_integrity') != 'ok'
            or profile.get('sqlite_revision') != expected_schema_version()
            or profile.get('empty_learning_tables') is not True
            or type(profile.get('settings_json_present')) is not bool):
        raise GateError('profile', 'profile_invalid')
    return value


def run_gate(bundle, *, launcher=run_launch, require_windows=True):
    if require_windows and (sys.platform != 'win32' or os.environ.get('GITHUB_ACTIONS') != 'true'):
        raise GateError('environment', 'unsupported_environment')
    application = bundle / 'SJTU Learning Assistant.exe'
    if not bundle.is_dir() or application.is_symlink() or not application.is_file():
        raise GateError('resources', 'invalid_input')
    index, resources = frontend_snapshot(bundle)
    executable_sha = file_hash(application)
    report = {'schema_version': 1, 'check': 'windows_normal_startup', 'ok': False,
              'version': __version__, 'executable_sha256': executable_sha,
              'frontend_sha256': file_hash(index), 'cases': {},
              'scope': {'synthetic_only': True, 'real_school_accounts_used': False,
                        'paid_operations_requested': False, 'bridge_actions': ['settings_status', 'overview'],
                        'debug_port_ci_only': True}}
    deadline = time.monotonic() + 110
    with tempfile.TemporaryDirectory(prefix='sjtu-normal-gui-', ignore_cleanup_errors=True) as directory:
        private = Path(directory)
        for name in ('clean', 'corrupt-cache'):
            case_private = private / name
            case_private.mkdir()
            root = case_private / '首次资料 根'
            bootstrap = None
            try:
                if name == 'corrupt-cache':
                    bootstrap = validate_launch_result(launcher(application, index, root, case_private, deadline))
                    cache = root / 'version-profiles' / '.'.join(__version__.split('.')[:2]) / 'updates/status.json'
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    cache.write_text('null', encoding='utf-8')
                result = validate_launch_result(launcher(application, index, root, case_private, deadline))
                if (file_hash(application) != executable_sha or frontend_snapshot(bundle)[1] != resources):
                    raise GateError('resources', 'resources_changed')
                result.update(executable_sha256=executable_sha, frontend_sha256=report['frontend_sha256'],
                              synthetic_only=True, cache_seed='null_after_normal_bootstrap' if name == 'corrupt-cache' else 'none')
                if name == 'corrupt-cache':
                    result['bootstrap'] = bootstrap
                    if cache.read_bytes() != b'null':
                        raise GateError('profile', 'profile_invalid')
                    result['cache_preserved'] = True
                report['cases'][name] = result
            except GateError as error:
                report['cases'][name] = {'ok': False, 'stage': error.stage, 'reason': error.reason,
                                         'normal_gui_invoked': error.normal_gui_invoked, 'synthetic_only': True,
                                         'executable_sha256': executable_sha,
                                         'frontend_sha256': report['frontend_sha256']}
                report['cases'][name].update(safe_launch_evidence(error.evidence))
                if bootstrap is not None:
                    report['cases'][name]['bootstrap'] = bootstrap
                break
            except Exception:
                report['cases'][name] = {'ok': False, 'stage': 'environment', 'reason': 'unexpected_failure',
                                         'normal_gui_invoked': False, 'synthetic_only': True}
                if bootstrap is not None:
                    report['cases'][name]['bootstrap'] = bootstrap
                break
    report['ok'] = (set(report['cases']) == {'clean', 'corrupt-cache'}
                    and all(case.get('ok') is True for case in report['cases'].values()))
    if report['ok']:
        report.update(stage='complete', reason='ok')
    else:
        failed = next(case for case in report['cases'].values() if case.get('ok') is not True)
        report.update(stage=failed['stage'], reason=failed['reason'])
    return report


def failure_report(stage, reason):
    return {'schema_version': 1, 'check': 'windows_normal_startup', 'ok': False,
            'stage': stage, 'reason': reason, 'cases': {},
            'scope': {'synthetic_only': True, 'real_school_accounts_used': False,
                      'paid_operations_requested': False, 'debug_port_ci_only': True}}


def supervise_worker(command, report_path, *, timeout=115, popen=subprocess.Popen):
    """硬期限只回收本次 verifier；worker 退出会关闭其非继承 Job 句柄。"""
    process = popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) if sys.platform == 'win32' else 0)
    try:
        returncode = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        except OSError:
            try:
                process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                raise GateError('cleanup', 'cleanup_failed') from None
            return failure_report('environment', 'timeout')
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            raise GateError('cleanup', 'cleanup_failed') from None
        # 即使超时前写过 ok 文件，也不能把超时或强制回收算正常关闭。
        return failure_report('environment', 'timeout')
    except BaseException:
        try:
            process.kill()
            process.wait(timeout=4)
        finally:
            raise
    if report_path.is_symlink() or not report_path.is_file() or not 0 < report_path.stat().st_size <= MAX_MESSAGE:
        raise GateError('environment', 'invalid_response')
    try:
        report = json.loads(report_path.read_text(encoding='utf-8'))
        if (type(report) is not dict or report.get('schema_version') != 1
                or report.get('check') != 'windows_normal_startup' or type(report.get('ok')) is not bool
                or type(report.get('cases')) is not dict):
            raise GateError('environment', 'invalid_response')
        if report['ok']:
            if returncode != 0 or set(report['cases']) != {'clean', 'corrupt-cache'}:
                raise GateError('environment', 'invalid_response')
            if (report.get('version') != __version__ or type(report.get('scope')) is not dict
                    or report['scope'].get('synthetic_only') is not True
                    or report['scope'].get('real_school_accounts_used') is not False
                    or report['scope'].get('paid_operations_requested') is not False
                    or report['scope'].get('debug_port_ci_only') is not True):
                raise GateError('environment', 'invalid_response')
            for key in ('executable_sha256', 'frontend_sha256'):
                digest = report.get(key)
                if type(digest) is not str or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                    raise GateError('resources', 'invalid_response')
            for case in report['cases'].values():
                validate_launch_result(case)
                if (case.get('synthetic_only') is not True
                        or any(case.get(key) != report[key] for key in ('executable_sha256', 'frontend_sha256'))):
                    raise GateError('resources', 'invalid_response')
            corrupt = report['cases']['corrupt-cache']
            validate_launch_result(corrupt.get('bootstrap'))
            if corrupt.get('cache_preserved') is not True or corrupt.get('cache_seed') != 'null_after_normal_bootstrap':
                raise GateError('profile', 'invalid_response')
        elif returncode == 0:
            raise GateError('environment', 'invalid_response')
    except (OSError, ValueError, RecursionError):
        raise GateError('environment', 'invalid_response') from None
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    bundle, output = args.bundle.resolve(), args.output.resolve()
    try:
        if output.exists() or output.is_relative_to(bundle):
            raise GateError('environment', 'invalid_input')
        if args.worker:
            report = run_gate(bundle)
        else:
            if sys.platform != 'win32' or os.environ.get('GITHUB_ACTIONS') != 'true':
                raise GateError('environment', 'unsupported_environment')
            with tempfile.TemporaryDirectory(prefix='sjtu-normal-controller-') as temporary:
                worker_report = Path(temporary) / 'worker.json'
                command = [sys.executable, str(Path(__file__).resolve()), '--bundle', str(bundle),
                           '--output', str(worker_report), '--worker']
                report = supervise_worker(command, worker_report)
    except GateError as error:
        report = failure_report(error.stage, error.reason)
    except Exception:
        report = failure_report('environment', 'unexpected_failure')
    try:
        if output.exists() or output.is_relative_to(bundle):
            return 2
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open('x', encoding='utf-8') as stream:
            json.dump(report, stream, ensure_ascii=False, sort_keys=True)
            stream.write('\n')
    except OSError:
        return 2
    print(json.dumps({'ok': report['ok'], 'check': report['check']}, ensure_ascii=False))
    return 0 if report['ok'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
