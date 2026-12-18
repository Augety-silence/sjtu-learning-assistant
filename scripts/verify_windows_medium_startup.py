"""CI 专用实验：以原生回读确认的 Medium 非管理员令牌启动真实冻结 EXE。

复用现有无参 GUI、桥接、关窗门禁及其策略逻辑；此实验不代表真实普通账户现场。
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import ntpath
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import verify_windows_normal_startup as normal

APPLICATION = 'SJTU Learning Assistant.exe'
POLICY_KEY = r'SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments'
TOKEN_ACCESS = 0x8B  # assign-primary, duplicate, query, adjust-default
MEDIUM_RID = 0x2000
MAX_WAIT_MS = 125_000


class MediumError(RuntimeError):
    def __init__(self, stage, code):
        self.stage, self.code = stage, code
        self.evidence = {}
        super().__init__(code)


class SID_ATTRIBUTES(ctypes.Structure):
    _fields_ = [('sid', ctypes.c_void_p), ('attributes', wintypes.DWORD)]


class TOKEN_GROUPS(ctypes.Structure):
    _fields_ = [('count', wintypes.DWORD), ('groups', SID_ATTRIBUTES * 1)]


class SID_POINTER(ctypes.Structure):
    _fields_ = [('pointer', ctypes.c_void_p)]


class ACL_HEADER(ctypes.Structure):
    _fields_ = [('revision', ctypes.c_ubyte), ('reserved', ctypes.c_ubyte),
               ('size', ctypes.c_uint16), ('count', ctypes.c_uint16), ('reserved2', ctypes.c_uint16)]


class ACE_HEADER(ctypes.Structure):
    _fields_ = [('kind', ctypes.c_ubyte), ('flags', ctypes.c_ubyte), ('size', ctypes.c_uint16)]


class TRUSTEE(ctypes.Structure):
    _fields_ = [('multiple', ctypes.c_void_p), ('operation', ctypes.c_int),
               ('form', ctypes.c_int), ('kind', ctypes.c_int), ('sid', ctypes.c_void_p)]


class EXPLICIT_ACCESS(ctypes.Structure):
    _fields_ = [('permissions', ctypes.c_uint32), ('mode', ctypes.c_int),
               ('inheritance', ctypes.c_uint32), ('trustee', TRUSTEE)]


def require_medium(state):
    if (type(state) is not dict or state.get('elevated') is not False
            or type(state.get('integrity_rid')) is not int or state['integrity_rid'] != MEDIUM_RID
            or state.get('admin_enabled') is not False):
        raise MediumError('token', 'not_medium_non_admin')
    return state


class WindowsAPI:
    def __init__(self):
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.security = ctypes.WinDLL('advapi32', use_last_error=True)
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        signatures = {
            'GetCurrentProcess': ([], wintypes.HANDLE),
            'GetCurrentThreadId': ([], wintypes.DWORD),
            'CloseHandle': ([wintypes.HANDLE], wintypes.BOOL),
            'LocalFree': ([ctypes.c_void_p], ctypes.c_void_p),
            'CreateJobObjectW': ([ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
            'SetInformationJobObject': ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD], wintypes.BOOL),
            'AssignProcessToJobObject': ([wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
            'ResumeThread': ([wintypes.HANDLE], wintypes.DWORD),
            'WaitForSingleObject': ([wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
            'GetExitCodeProcess': ([wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
            'TerminateJobObject': ([wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
            'TerminateProcess': ([wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
            'QueryInformationJobObject': ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p], wintypes.BOOL),
            'OpenProcess': ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
        }
        for name, (args, result) in signatures.items():
            fn = getattr(self.kernel, name); fn.argtypes, fn.restype = args, result
        signatures = {
            'OpenProcessToken': ([wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)], wintypes.BOOL),
            'GetTokenInformation': ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
            'SetTokenInformation': ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD], wintypes.BOOL),
            'ConvertStringSidToSidW': ([wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)], wintypes.BOOL),
            'ConvertSidToStringSidW': ([ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)], wintypes.BOOL),
            'GetLengthSid': ([ctypes.c_void_p], wintypes.DWORD),
            'IsValidSid': ([ctypes.c_void_p], wintypes.BOOL),
            'EqualSid': ([ctypes.c_void_p, ctypes.c_void_p], wintypes.BOOL),
            'GetSidSubAuthorityCount': ([ctypes.c_void_p], ctypes.POINTER(ctypes.c_ubyte)),
            'GetSidSubAuthority': ([ctypes.c_void_p, wintypes.DWORD], ctypes.POINTER(wintypes.DWORD)),
            'DuplicateTokenEx': ([wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(wintypes.HANDLE)], wintypes.BOOL),
            'CreateRestrictedToken': ([wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.HANDLE)], wintypes.BOOL),
            'SetEntriesInAclW': ([wintypes.ULONG, ctypes.POINTER(EXPLICIT_ACCESS), ctypes.c_void_p,
                                 ctypes.POINTER(ctypes.c_void_p)], wintypes.DWORD),
            'CreateProcessAsUserW': ([wintypes.HANDLE, wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(normal.STARTUPINFO), ctypes.POINTER(normal.PROCESSINFO)], wintypes.BOOL),
        }
        for name, (args, result) in signatures.items():
            fn = getattr(self.security, name); fn.argtypes, fn.restype = args, result
        for name, (args, result) in {
            'GetProcessWindowStation': ([], wintypes.HANDLE),
            'GetThreadDesktop': ([wintypes.DWORD], wintypes.HANDLE),
            'GetUserObjectInformationW': ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                          wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
        }.items():
            fn = getattr(self.user, name); fn.argtypes, fn.restype = args, result

    def desktop_context(self):
        names = []
        for handle in (self.user.GetProcessWindowStation(), self.user.GetThreadDesktop(self.kernel.GetCurrentThreadId())):
            length = wintypes.DWORD()
            self.user.GetUserObjectInformationW(handle, 2, None, 0, ctypes.byref(length))
            if not 0 < length.value <= 4096:
                raise MediumError('window', 'desktop_context_unavailable')
            buffer = ctypes.create_unicode_buffer(length.value // ctypes.sizeof(ctypes.c_wchar) + 1)
            if not self.user.GetUserObjectInformationW(handle, 2, buffer, ctypes.sizeof(buffer), ctypes.byref(length)):
                raise MediumError('window', 'desktop_context_unavailable')
            names.append(buffer.value.casefold())
        # GetProcessWindowStation/GetThreadDesktop 返回借用句柄，不应关闭。
        return dict(interactive_winsta0=names[0] == 'winsta0', default_desktop=names[1] == 'default',
                    station_sha256=hashlib.sha256(names[0].encode('utf-8')).hexdigest(),
                    desktop_sha256=hashlib.sha256(names[1].encode('utf-8')).hexdigest())

    def close(self, handle):
        if handle and not self.kernel.CloseHandle(handle):
            raise MediumError('cleanup', 'handle_close_failed')

    def close_all(self, *handles):
        failure = None
        for handle in handles:
            try:
                self.close(handle)
            except BaseException as error:
                failure = error
        if failure is not None:
            raise failure

    def sid(self, text):
        sid = ctypes.c_void_p()
        if not self.security.ConvertStringSidToSidW(text, ctypes.byref(sid)):
            raise MediumError('token', 'sid_creation_failed')
        return sid

    def info(self, token, kind):
        size = wintypes.DWORD()
        self.security.GetTokenInformation(token, kind, None, 0, ctypes.byref(size))
        if not 0 < size.value <= 64 * 1024:
            raise MediumError('token', 'information_size_invalid')
        buffer = ctypes.create_string_buffer(size.value)
        if not self.security.GetTokenInformation(token, kind, buffer, size, ctypes.byref(size)):
            raise MediumError('token', 'information_unavailable')
        return buffer

    def state(self, token):
        elevation = wintypes.DWORD.from_buffer(self.info(token, 20)).value
        elevation_type = wintypes.DWORD.from_buffer(self.info(token, 18)).value
        session = wintypes.DWORD.from_buffer(self.info(token, 12)).value
        statistics = self.info(token, 10)
        if elevation_type not in (1, 2, 3) or len(statistics) < 16:
            raise MediumError('token', 'information_invalid')
        label = SID_ATTRIBUTES.from_buffer(self.info(token, 25))
        count = self.security.GetSidSubAuthorityCount(label.sid)[0]
        if not 0 < count <= 15:
            raise MediumError('token', 'integrity_invalid')
        integrity = self.security.GetSidSubAuthority(label.sid, count - 1)[0]
        groups = self.info(token, 2)
        count = wintypes.DWORD.from_buffer(groups).value
        if (count > 2048 or TOKEN_GROUPS.groups.offset + count * ctypes.sizeof(SID_ATTRIBUTES) > len(groups)):
            raise MediumError('token', 'groups_invalid')
        admin = self.sid('S-1-5-32-544')
        try:
            entries = ctypes.cast(ctypes.addressof(groups) + TOKEN_GROUPS.groups.offset,
                                  ctypes.POINTER(SID_ATTRIBUTES))
            enabled = any(self.security.EqualSid(entries[i].sid, admin)
                          and bool(entries[i].attributes & 0x4)
                          and not bool(entries[i].attributes & 0x10) for i in range(count))
            logon_enabled = any(entries[i].attributes & 0xC0000000 == 0xC0000000
                                and entries[i].attributes & 0x4 and not entries[i].attributes & 0x10
                                for i in range(count))
        finally:
            if self.kernel.LocalFree(admin):
                raise MediumError('cleanup', 'sid_free_failed')
        if elevation not in (0, 1):
            raise MediumError('token', 'elevation_invalid')
        return dict(elevated=bool(elevation), integrity_rid=int(integrity), admin_enabled=bool(enabled),
                    elevation_type=int(elevation_type), session_id=int(session), logon_sid_enabled=bool(logon_enabled),
                    authentication_sha256=hashlib.sha256(statistics.raw[8:16]).hexdigest())

    def process_state(self, process):
        token = wintypes.HANDLE()
        if not self.security.OpenProcessToken(process, 0x8, ctypes.byref(token)):
            raise MediumError('token', 'process_token_unavailable')
        try:
            return self.state(token)
        finally:
            self.close(token)

    @staticmethod
    def bounded(buffer, pointer, size):
        begin = ctypes.addressof(buffer)
        if (not pointer or size < 0 or pointer < begin or pointer + size > begin + len(buffer)):
            raise MediumError('token', 'security_information_invalid')

    def sid_bytes(self, buffer, pointer):
        self.bounded(buffer, pointer, 8)
        count = ctypes.c_ubyte.from_address(pointer + 1).value
        if count > 15:
            raise MediumError('token', 'security_information_invalid')
        self.bounded(buffer, pointer, 8 + count * 4)
        if not self.security.IsValidSid(pointer):
            raise MediumError('token', 'security_information_invalid')
        size = self.security.GetLengthSid(pointer)
        if size != 8 + count * 4:
            raise MediumError('token', 'security_information_invalid')
        return ctypes.string_at(pointer, size)

    def security_summary(self, token):
        # 所有 SID/ACL 指针只在持有其 GetTokenInformation 缓冲区时读取。
        user_buffer, owner_buffer, dacl_buffer = (self.info(token, kind) for kind in (1, 4, 6))
        if any(len(buffer) < ctypes.sizeof(SID_POINTER) for buffer in (user_buffer, owner_buffer, dacl_buffer)):
            raise MediumError('token', 'security_information_invalid')
        user = SID_POINTER.from_buffer(user_buffer).pointer
        owner = SID_POINTER.from_buffer(owner_buffer).pointer
        dacl = SID_POINTER.from_buffer(dacl_buffer).pointer
        self.sid_bytes(user_buffer, user)
        owner_bytes = self.sid_bytes(owner_buffer, owner)
        user_allow, user_all = False, False
        if dacl:
            self.bounded(dacl_buffer, dacl, ctypes.sizeof(ACL_HEADER))
            header = ACL_HEADER.from_address(dacl)
            if header.size < ctypes.sizeof(ACL_HEADER):
                raise MediumError('token', 'security_information_invalid')
            self.bounded(dacl_buffer, dacl, header.size)
            acl_bytes = ctypes.string_at(dacl, header.size)
            cursor = ctypes.sizeof(ACL_HEADER)
            for _ in range(header.count):
                if cursor + ctypes.sizeof(ACE_HEADER) > header.size:
                    raise MediumError('token', 'security_information_invalid')
                ace = ACE_HEADER.from_address(dacl + cursor)
                if ace.size < ctypes.sizeof(ACE_HEADER) or cursor + ace.size > header.size:
                    raise MediumError('token', 'security_information_invalid')
                if ace.kind == 0:  # ACCESS_ALLOWED_ACE；原 ACL 的其它 ACE 由系统完整保留。
                    if ace.size < 16:
                        raise MediumError('token', 'security_information_invalid')
                    sid = dacl + cursor + 8
                    sid_data = self.sid_bytes(dacl_buffer, sid)
                    if 8 + len(sid_data) > ace.size:
                        raise MediumError('token', 'security_information_invalid')
                    mask = ctypes.c_uint32.from_address(dacl + cursor + 4).value
                    if not ace.flags & 0x08 and self.security.EqualSid(sid, user):
                        user_allow |= bool(mask)
                        user_all |= bool(mask & 0x10000000)
                cursor += ace.size
        else:
            acl_bytes = b'NULL_DACL'
        admin = self.sid('S-1-5-32-544')
        try:
            owner_is_admin = bool(self.security.EqualSid(owner, admin))
        finally:
            if self.kernel.LocalFree(admin):
                raise MediumError('cleanup', 'sid_free_failed')
        return dict(owner_is_user=bool(self.security.EqualSid(owner, user)), owner_is_admin=owner_is_admin,
                    default_dacl_null=dacl is None, default_dacl_user_allow=user_allow,
                    default_dacl_user_generic_all=user_all,
                    owner_sha256=hashlib.sha256(owner_bytes).hexdigest(),
                    default_dacl_sha256=hashlib.sha256(acl_bytes).hexdigest())

    def process_security(self, process):
        token = wintypes.HANDLE()
        if not self.security.OpenProcessToken(process, 0x8, ctypes.byref(token)):
            raise MediumError('token', 'process_token_unavailable')
        try:
            return self.security_summary(token)
        finally:
            self.close(token)

    def normalize_restricted_security(self, token):
        # 只修改新 restricted token；不修改父令牌、文件 ACL 或系统桌面 ACL。
        user_buffer, dacl_buffer = self.info(token, 1), self.info(token, 6)
        if min(len(user_buffer), len(dacl_buffer)) < ctypes.sizeof(SID_POINTER):
            raise MediumError('token', 'security_information_invalid')
        user = SID_POINTER.from_buffer(user_buffer).pointer
        self.sid_bytes(user_buffer, user)
        owner = SID_POINTER(user)
        if not self.security.SetTokenInformation(token, 4, ctypes.byref(owner), ctypes.sizeof(owner)):
            raise MediumError('token', 'owner_normalization_failed')
        dacl = SID_POINTER.from_buffer(dacl_buffer).pointer
        if not dacl:  # NULL DACL 已允许全部访问，必须保持其原语义。
            return
        self.bounded(dacl_buffer, dacl, ctypes.sizeof(ACL_HEADER))
        size = ACL_HEADER.from_address(dacl).size
        if size < ctypes.sizeof(ACL_HEADER):
            raise MediumError('token', 'security_information_invalid')
        self.bounded(dacl_buffer, dacl, size)
        entry = EXPLICIT_ACCESS()
        entry.permissions, entry.mode, entry.inheritance = 0x10000000, 1, 0  # GENERIC_ALL / GRANT_ACCESS / NO_INHERITANCE
        entry.trustee.form, entry.trustee.kind, entry.trustee.sid = 0, 1, user  # TRUSTEE_IS_SID / TRUSTEE_IS_USER
        new_acl = ctypes.c_void_p()
        try:
            if self.security.SetEntriesInAclW(1, ctypes.byref(entry), dacl, ctypes.byref(new_acl)) != 0:
                raise MediumError('token', 'default_dacl_merge_failed')
            if not new_acl.value:
                raise MediumError('token', 'default_dacl_merge_failed')
            default = SID_POINTER(new_acl.value)
            if not self.security.SetTokenInformation(token, 6, ctypes.byref(default), ctypes.sizeof(default)):
                raise MediumError('token', 'default_dacl_normalization_failed')
        finally:
            if new_acl.value and self.kernel.LocalFree(new_acl):
                raise MediumError('cleanup', 'acl_free_failed')

    def grant_private_directory(self, token, private):
        # 调用方只传本次 TemporaryDirectory；不递归修改现有资料或其它目录。
        try:
            attributes = private.lstat()
            if (not private.is_absolute() or getattr(attributes, 'st_file_attributes', 0) & 0x400
                    or private.is_symlink() or not private.is_dir()):
                raise MediumError('environment', 'private_directory_invalid')
        except OSError:
            raise MediumError('environment', 'private_directory_invalid') from None
        user_buffer = self.info(token, 1)
        if len(user_buffer) < ctypes.sizeof(SID_POINTER):
            raise MediumError('token', 'security_information_invalid')
        user = SID_POINTER.from_buffer(user_buffer).pointer
        self.sid_bytes(user_buffer, user)
        text = wintypes.LPWSTR()
        try:
            if not self.security.ConvertSidToStringSidW(user, ctypes.byref(text)):
                raise MediumError('token', 'user_sid_text_unavailable')
            sid_text = text.value
            if type(sid_text) is not str or len(sid_text) > 256 or re.fullmatch(r'S-1-(?:[0-9]+-)*[0-9]+', sid_text) is None:
                raise MediumError('token', 'user_sid_text_invalid')
            try:
                # /grant 合并已有 ACE；(OI)(CI) 让随后创建的合成子目录、文件继承 Modify。
                # 动态 SID 只作为参数，任何输出和原始异常都不会进入报告。
                subprocess.run(['icacls.exe', str(private), '/grant', f'*{sid_text}:(OI)(CI)M', '/Q'],
                               check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                raise MediumError('environment', 'private_directory_grant_failed') from None
        finally:
            if text and self.kernel.LocalFree(ctypes.cast(text, ctypes.c_void_p)):
                raise MediumError('cleanup', 'sid_text_free_failed')

    def medium_token(self):
        source, token, linked = wintypes.HANDLE(), wintypes.HANDLE(), wintypes.HANDLE()
        if not self.security.OpenProcessToken(self.kernel.GetCurrentProcess(), TOKEN_ACCESS, ctypes.byref(source)):
            raise MediumError('token', 'source_token_unavailable')
        evidence = {}
        try:
            evidence['source_before'] = self.security_summary(source)
            evidence['source_token'] = self.state(source)
            returned = wintypes.DWORD()
            available = self.security.GetTokenInformation(source, 19, ctypes.byref(linked), ctypes.sizeof(linked), ctypes.byref(returned))
            method = 'linked'
            if available and linked.value:
                if not self.security.DuplicateTokenEx(linked, TOKEN_ACCESS, None, 2, 1, ctypes.byref(token)):
                    raise MediumError('token', 'linked_duplicate_failed')
            else:
                method = 'restricted'
                admin = self.sid('S-1-5-32-544')
                try:
                    disabled = SID_ATTRIBUTES(admin, 0)
                    if not self.security.CreateRestrictedToken(source, 0x5, 1, ctypes.byref(disabled), 0, None, 0, None, ctypes.byref(token)):
                        raise MediumError('token', 'restricted_token_failed')
                finally:
                    if self.kernel.LocalFree(admin):
                        raise MediumError('cleanup', 'sid_free_failed')
                medium = self.sid('S-1-16-8192')
                try:
                    label = SID_ATTRIBUTES(medium, 0x20)
                    if not self.security.SetTokenInformation(token, 25, ctypes.byref(label), ctypes.sizeof(label) + self.security.GetLengthSid(medium)):
                        raise MediumError('token', 'integrity_lowering_failed')
                finally:
                    if self.kernel.LocalFree(medium):
                        raise MediumError('cleanup', 'sid_free_failed')
            evidence['new_before'] = self.security_summary(token)
            evidence['new_token_before'] = self.state(token)
            if method == 'restricted':
                self.normalize_restricted_security(token)
            evidence['new_after'] = self.security_summary(token)
            evidence['new_token_after'] = self.state(token)
            evidence['source_after'] = self.security_summary(source)
            evidence['source_unchanged'] = evidence['source_before'] == evidence['source_after']
            evidence['normalization_applied'] = method == 'restricted'
            if not evidence['source_unchanged']:
                raise MediumError('token', 'source_security_changed')
            current = evidence['new_after']
            if method == 'restricted' and (current['owner_is_user'] is not True
                    or not (current['default_dacl_null'] or current['default_dacl_user_generic_all'])):
                raise MediumError('token', 'security_normalization_unconfirmed')
            require_medium(evidence['new_token_after'])
        except BaseException as error:
            if isinstance(error, MediumError):
                error.evidence['token_security'] = evidence
            self.close_all(token, linked, source)
            raise
        # 仅在其它句柄全部释放后转移令牌所有权；释放失败仍回收待移交令牌。
        try:
            self.close_all(linked, source)
        except BaseException:
            self.close(token)
            raise
        return token.value, method, evidence


def policy_snapshot():
    import winreg
    state = {}
    for label, hive in (('machine', winreg.HKEY_LOCAL_MACHINE), ('user', winreg.HKEY_CURRENT_USER)):
        try:
            with winreg.OpenKey(hive, POLICY_KEY, 0, winreg.KEY_QUERY_VALUE | winreg.KEY_WOW64_64KEY) as key:
                for name in (APPLICATION, '*'):
                    try:
                        value, kind = winreg.QueryValueEx(key, name)
                    except FileNotFoundError:
                        continue
                    # 只保留带类型的指纹，不输出注册表内容。
                    payload = json.dumps([kind, value], ensure_ascii=True, sort_keys=True).encode('utf-8')
                    state[label + ':' + name] = hashlib.sha256(payload).hexdigest()
        except FileNotFoundError:
            continue
    return state


def owned_window_snapshot(native):
    counts = dict(owned=0, visible=0, expected_title=0, expected_application=0, winforms=0, dialogs=0)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def inspect(hwnd, _):
        pid = wintypes.DWORD()
        native.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        image = native._process_identity(pid.value)
        if image is None:
            return True
        counts['owned'] += 1
        counts['visible'] += bool(native.user.IsWindowVisible(hwnd))
        counts['expected_application'] += os.path.normcase(str(image)) == os.path.normcase(str(native.application))
        title, kind = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
        native.user.GetWindowTextW(hwnd, title, len(title))
        native.user.GetClassNameW(hwnd, kind, len(kind))
        counts['expected_title'] += title.value == 'SJTU 学习助手'
        counts['winforms'] += kind.value.startswith('WindowsForms')
        counts['dialogs'] += kind.value == '#32770'
        return True
    callback = callback_type(inspect)
    native.user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    if not native.user.EnumWindows(callback, 0):
        raise MediumError('window', 'owned_window_snapshot_failed')
    return counts


def fixed_control_flags(text):
    return dict(loading_text=any(word in text for word in ('正在检查', '正在初始化', '正在加载', '加载中')),
                failure_text=any(word in text for word in ('界面启动失败', 'WebView2 初始化失败', 'WebView2 初始化超时')))


def control_snapshot(native, hwnd, deadline):
    flags = dict(children=0, unowned_children=0, chrome_children=0, webview_children=0, text_observed=0,
                 text_timeouts=0, loading_text=False, failure_text=False, complete=False)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    deadline = min(deadline, time.monotonic() + .25)
    def inspect(child, _):
        if flags['children'] >= 32 or time.monotonic() >= deadline:
            return False
        flags['children'] += 1
        kind = ctypes.create_unicode_buffer(256)
        native.user.GetClassNameW(child, kind, len(kind))
        flags['chrome_children'] += kind.value.startswith('Chrome_')
        flags['webview_children'] += 'webview' in kind.value.casefold()
        pid = wintypes.DWORD()
        native.user.GetWindowThreadProcessId(child, ctypes.byref(pid))
        if native._process_identity(pid.value) is None:
            # 只计严格主窗口的后代类别；Job外broker控件不读取正文。
            flags['unowned_children'] += 1
            return True
        text, result = ctypes.create_unicode_buffer(1025), ctypes.c_size_t()
        timeout = max(1, min(25, int((deadline - time.monotonic()) * 1000)))
        if native.user.SendMessageTimeoutW(child, 0xD, len(text), ctypes.addressof(text),
                                          0x3, timeout, ctypes.byref(result)):
            flags['text_observed'] += bool(text.value)
            for key, value in fixed_control_flags(text.value).items():
                flags[key] |= value
        else:
            flags['text_timeouts'] += 1
        return True
    native.user.EnumChildWindows.argtypes = [wintypes.HWND, callback_type, wintypes.LPARAM]
    native.user.EnumChildWindows.restype = wintypes.BOOL
    native.user.EnumChildWindows(hwnd, callback_type(inspect), 0)
    flags['complete'] = flags['children'] < 32 and time.monotonic() < deadline
    return flags


def browser_process_snapshot(native, port, deadline):
    # 只读私有Job的PID列表；不扫描其它进程，不输出映像路径或命令行。
    result = dict(available=False, browser_processes=0, command_lines_readable=0, debug_flag_processes=0,
                  query_failures=0, complete=False)
    buffer = ctypes.create_string_buffer(8 + 512 * ctypes.sizeof(ctypes.c_size_t))
    if not native.kernel.QueryInformationJobObject(native.job, 3, buffer, len(buffer), None):
        return result
    assigned, count = ctypes.c_uint32.from_buffer(buffer).value, ctypes.c_uint32.from_buffer(buffer, 4).value
    if count > 512 or count > assigned:
        return result
    result['available'] = True
    query = ctypes.WinDLL('ntdll', use_last_error=True).NtQueryInformationProcess
    query.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
    query.restype = ctypes.c_int32
    class UnicodeString(ctypes.Structure):
        _fields_ = [('length', ctypes.c_uint16), ('maximum', ctypes.c_uint16), ('buffer', ctypes.c_void_p)]
    for number in range(count):
        if time.monotonic() >= deadline:
            return result
        pid = ctypes.c_size_t.from_buffer(buffer, 8 + number * ctypes.sizeof(ctypes.c_size_t)).value
        image = native._process_identity(pid)
        if image is None or image.name.casefold() != 'msedgewebview2.exe':
            continue
        result['browser_processes'] += 1
        handle = native.kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            result['query_failures'] += 1
            continue
        try:
            member = wintypes.BOOL()
            if not native.kernel.IsProcessInJob(handle, native.job, ctypes.byref(member)) or not member.value:
                result['query_failures'] += 1
                continue
            length = wintypes.ULONG()
            query(handle, 60, None, 0, ctypes.byref(length))
            if not ctypes.sizeof(UnicodeString) < length.value <= 65536:
                result['query_failures'] += 1
                continue
            command = ctypes.create_string_buffer(length.value)
            if query(handle, 60, command, len(command), ctypes.byref(length)) != 0:
                result['query_failures'] += 1
                continue
            value = UnicodeString.from_buffer(command)
            WindowsAPI.bounded(command, value.buffer, value.length)
            if value.length % 2:
                result['query_failures'] += 1
                continue
            text = ctypes.string_at(value.buffer, value.length).decode('utf-16-le', errors='replace')
            result['command_lines_readable'] += 1
            result['debug_flag_processes'] += bool(re.search(r'(?:^|[\s"])--remote-debugging-port=' + str(port) + r'(?:$|[\s"])', text))
        except MediumError:
            result['query_failures'] += 1
        finally:
            if not native.kernel.CloseHandle(handle):
                result['query_failures'] += 1
    result['complete'] = True
    return result


def known_folder_path_flags(path):
    # 仅按 Windows 词法分类；不解析 junction，也不证明物理目标属于隔离目录。
    flags = dict(equals_userprofile_local=False, equals_userprofile_roaming=False,
                 under_isolated_userprofile=False)

    def normalize(value):
        if not isinstance(value, str) or not value:
            return None
        value = ntpath.normcase(value)
        if value.startswith('\\\\?\\unc\\'):
            value = '\\\\' + value[8:]
        elif value.startswith('\\\\?\\'):
            value = value[4:]
        value = ntpath.normpath(value)
        return value if ntpath.splitdrive(value)[0] and ntpath.isabs(value) else None

    profile, candidate = normalize(os.environ.get('USERPROFILE')), normalize(path)
    if profile is None or candidate is None:
        return flags
    flags['equals_userprofile_local'] = candidate == ntpath.join(profile, 'appdata', 'local')
    flags['equals_userprofile_roaming'] = candidate == ntpath.join(profile, 'appdata', 'roaming')
    try:
        flags['under_isolated_userprofile'] = ntpath.commonpath((profile, candidate)) == profile
    except ValueError:  # 不同盘符或 UNC 共享没有共同根。
        pass
    return flags


def native_known_folder_probes():
    # 原生目录可能与隔离env不同；只请求打开权限，不创建或枚举内容。
    shell, ole, kernel = (ctypes.WinDLL(name, use_last_error=True) for name in ('shell32', 'ole32', 'kernel32'))
    shell.SHGetKnownFolderPath.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(wintypes.LPWSTR)]
    shell.SHGetKnownFolderPath.restype = ctypes.c_int32
    ole.CoTaskMemFree.argtypes, ole.CoTaskMemFree.restype = [ctypes.c_void_p], None
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                  wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes, kernel.CloseHandle.restype = [wintypes.HANDLE], wintypes.BOOL
    probes = {}
    for name, guid, env_name in (('profile', '5e6c858f-0e22-4760-9afe-ea3317b67173', 'USERPROFILE'),
                                ('local_appdata', 'f1b32785-6fba-4fcf-9d55-7b8e7f157091', 'LOCALAPPDATA')):
        identifier, path = ctypes.create_string_buffer(uuid.UUID(guid).bytes_le), wintypes.LPWSTR()
        data = dict(resolved=False, matches_isolated_env=False, list_directory_ok=False, add_file_access_ok=False)
        data.update(known_folder_path_flags(''))
        try:
            status = shell.SHGetKnownFolderPath(identifier, 0x4000, None, ctypes.byref(path))  # DONT_VERIFY，不创建目录。
            if status != 0 or not path.value:
                data['resolve_hresult'] = int(status)
                continue
            data['resolved'] = True
            data.update(known_folder_path_flags(path.value))
            data['matches_isolated_env'] = os.path.normcase(path.value) == os.path.normcase(os.environ.get(env_name, ''))
            for field, rights in (('list_directory_ok', 1), ('add_file_access_ok', 2)):
                handle = kernel.CreateFileW(path.value, rights, 7, None, 3, 0x02000000, None)
                if handle is None or handle == ctypes.c_void_p(-1).value:
                    data[field + '_winerror'] = int(ctypes.get_last_error())
                else:
                    data[field] = True
                    if not kernel.CloseHandle(handle):
                        data['handle_close_failed'] = True
        finally:
            probes[name] = data
            if path:
                ole.CoTaskMemFree(ctypes.cast(path, ctypes.c_void_p))
    return probes


def passive_runtime_snapshot(native, hwnd, port, deadline):
    result = {}
    from scripts.diagnose_windows_normal_startup import TracedOwnedWindowsProcess
    for name, action in (
        ('browser', lambda: browser_process_snapshot(native, port, min(deadline, time.monotonic() + .1))),
        ('controls', lambda: control_snapshot(native, hwnd, deadline)),
        ('ipv4', lambda: TracedOwnedWindowsProcess.listener_flags(native, normal.socket.AF_INET, port, min(deadline, time.monotonic() + .1))),
        ('ipv6', lambda: TracedOwnedWindowsProcess.listener_flags(native, normal.socket.AF_INET6, port, min(deadline, time.monotonic() + .1))),
    ):
        try:
            result[name] = action()
        except Exception as error:
            result[name] = dict(available=False, **safe_error_info(error))
    return result


def startup_events(root):
    events = []
    pattern = re.compile(r'frontend-startup stage=(bootstrap|mapping|filtering|navigating|rendering) '
                         r'code=(timeout|mapping_failure|initialization_failure|navigation_failure|native_failure)\s*$')
    for path in (root / 'logs/desktop.log', root / 'version-profiles/2.1/logs/desktop.log'):
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 512 * 1024:
                continue
            lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
        except OSError:
            continue
        for line in lines:
            match = pattern.search(line)
            if match and len(events) < 16:
                events.append(dict(stage=match[1], code=match[2]))
    return events


def safe_failed_worker_evidence(value):
    # 回执仅来自本次 worker；仍只保留固定字段、枚举、布尔、整数和摘要。
    def clean(data, depth=0):
        if depth > 6:
            return None
        if type(data) is bool or type(data) is int:
            return data
        if type(data) is str and (data in normal.STAGES | normal.REASONS | normal.CLOSE_PHASES | normal.TARGET_INFO_MISMATCHES
                or data in {'windows_normal_startup', 'initial', 'gui', 'clean', 'corrupt-cache',
                            'mapping_failure', 'initialization_failure', 'navigation_failure',
                            'PermissionError', 'OSError', 'TimeoutError', 'RuntimeError', 'ValueError',
                            'TypeError', 'KeyError', 'FileNotFoundError', 'GateError', 'MediumError', 'Exception'}
                or re.fullmatch(r'[0-9a-f]{64}|[0-9]+\.[0-9]+\.[0-9]+', data)):
            return data
        allowed = {'schema_version', 'check', 'ok', 'stage', 'reason', 'version', 'cases', 'clean', 'corrupt-cache',
            'executable_sha256', 'executable_pid', 'frontend_sha256', 'normal_gui_invoked', 'synthetic_only', 'scope',
            'real_school_accounts_used', 'paid_operations_requested', 'debug_port_ci_only', 'worker_token',
            'exe_tokens', 'launch', 'role', 'pid', 'token', 'elevated', 'integrity_rid', 'admin_enabled',
            'elevation_type', 'session_id', 'logon_sid_enabled', 'authentication_sha256', 'desktop_context',
            'interactive_winsta0', 'default_desktop', 'station_sha256', 'desktop_sha256', 'window_snapshots',
            'owned', 'visible', 'expected_title', 'expected_application', 'winforms', 'dialogs', 'startup_events',
            'code', 'native_proof', 'original_policy_noop', 'normal_closed', 'owned_children_reaped',
            'argv_no_parameters', 'app_shell', 'bridge_ready', 'real_bridge_readback', 'window_and_page_owned',
            'target_info_initial_blank', 'target_info_mismatch',
            'strict_window_seen', 'listener_owned', 'render_ready', 'binary_version_matches',
            'error_type', 'winerror', 'cleanup_error_type', 'cleanup_winerror', 'secondary_error_type',
            'secondary_winerror', 'temporary_directory_cleaned', 'controller_policy_expected',
            'runtime_snapshots', 'elapsed_ms', 'browser', 'controls', 'ipv4', 'ipv6', 'available', 'complete',
            'browser_processes', 'command_lines_readable', 'debug_flag_processes', 'query_failures',
            'children', 'unowned_children', 'chrome_children', 'webview_children', 'text_observed', 'text_timeouts', 'loading_text',
            'failure_text', 'table_available', 'listeners_on_port', 'owned_webview_listeners', 'loopback_listeners',
            'wildcard_listeners', 'owned_webview_loopback_listeners', 'native_known_folder_probes', 'profile',
            'local_appdata', 'resolved', 'matches_isolated_env', 'list_directory_ok', 'add_file_access_ok',
            'equals_userprofile_local', 'equals_userprofile_roaming', 'under_isolated_userprofile',
            'list_directory_ok_winerror', 'add_file_access_ok_winerror', 'resolve_hresult', 'handle_close_failed',
            'close_stage', 'close_code', 'close_error_type', 'close_winerror', 'close_remaining_ms',
            'close_message_observed', 'close_message_sent', 'close_message_winerror', 'close_active_processes',
            'close_process_exit_available', 'close_process_exit_code', 'bootstrap', 'client_closed',
            'close_phase', 'close_message_return', 'close_wait_result', 'close_wait_winerror',
            'close_process_exit_winerror', 'cleanup_stage', 'cleanup_reason'}
        if type(data) is dict:
            return {key: cleaned for key, item in data.items() if key in allowed
                    and (key != 'target_info_initial_blank' or type(item) is bool)
                    and (key != 'target_info_mismatch' or type(item) is str and item in normal.TARGET_INFO_MISMATCHES)
                    and (cleaned := clean(item, depth + 1)) is not None}
        if type(data) is list:
            return [cleaned for item in data[:32] if (cleaned := clean(item, depth + 1)) is not None]
        return None
    keys = ('worker_token', 'exe_tokens', 'desktop_context', 'window_snapshots', 'startup_events',
            'native_proof', 'original_policy_noop', 'strict_window_seen', 'listener_owned', 'render_ready',
            'binary_version_matches', 'normal_closed', 'owned_children_reaped', 'error_type', 'winerror',
            'cleanup_error_type', 'cleanup_winerror', 'secondary_error_type', 'secondary_winerror',
            'temporary_directory_cleaned', 'controller_policy_expected', 'runtime_snapshots', 'native_known_folder_probes',
            'close_stage', 'close_code', 'close_error_type', 'close_winerror', 'close_remaining_ms',
            'close_message_observed', 'close_message_sent', 'close_message_winerror', 'close_active_processes',
            'close_process_exit_available', 'close_process_exit_code', 'close_phase', 'close_message_return',
            'close_wait_result', 'close_wait_winerror', 'close_process_exit_winerror', 'client_closed',
            'cleanup_stage', 'cleanup_reason')
    result = {key: clean(value[key]) for key in keys if key in value}
    result.update(clean({key: value[key] for key in ('target_info_initial_blank', 'target_info_mismatch') if key in value}))
    return result


def binary_version(application):
    version = ctypes.WinDLL('version', use_last_error=True)
    version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    version.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    version.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    version.GetFileVersionInfoW.restype = wintypes.BOOL
    version.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                     ctypes.POINTER(wintypes.UINT)]
    version.VerQueryValueW.restype = wintypes.BOOL
    ignored = wintypes.DWORD()
    size = version.GetFileVersionInfoSizeW(str(application), ctypes.byref(ignored))
    if not 0 < size <= 1024 * 1024:
        raise MediumError('resources', 'binary_version_unavailable')
    buffer = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(str(application), 0, size, buffer):
        raise MediumError('resources', 'binary_version_unavailable')
    pointer, length = ctypes.c_void_p(), wintypes.UINT()
    if not version.VerQueryValueW(buffer, '\\', ctypes.byref(pointer), ctypes.byref(length)) or length.value < 52:
        raise MediumError('resources', 'binary_version_unavailable')
    WindowsAPI.bounded(buffer, pointer.value, length.value)
    fields = ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32))
    if fields[0] != 0xFEEF04BD:
        raise MediumError('resources', 'binary_version_unavailable')
    return f'{fields[2] >> 16}.{fields[2] & 0xFFFF}.{fields[3] >> 16}'


def safe_error_info(error, prefix=''):
    allowed = {'PermissionError', 'OSError', 'TimeoutError', 'RuntimeError', 'ValueError', 'TypeError',
               'KeyError', 'FileNotFoundError', 'GateError', 'MediumError'}
    name = type(error).__name__
    result = {prefix + 'error_type': name if name in allowed else 'Exception'}
    winerror = getattr(error, 'winerror', None)
    if type(winerror) is int and 0 <= winerror <= 0xFFFFFFFF:
        result[prefix + 'winerror'] = winerror
    return result


def expected_debug_policy(port):
    if type(port) is not int or not 1 <= port <= 65535:
        raise MediumError('environment', 'invalid_diagnostic_input')
    # REG_SZ=1，与 policy_snapshot 的带类型编码完全一致。
    payload = json.dumps([1, f'--remote-debugging-port={port}'], ensure_ascii=True, sort_keys=True).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def check_worker_policy(snapshot, *, enabled=False, port=None, fingerprint=None):
    if enabled:
        expected = expected_debug_policy(port)
        if fingerprint != expected or snapshot != {'machine:' + APPLICATION: expected}:
            raise MediumError('policy', 'unexpected_controller_policy')
    elif snapshot:
        raise MediumError('policy', 'existing_debug_policy')


def run_window_diagnostic(api, bundle, expected_version, *, diagnostic_port=None):
    # 2.1.5 只用于窗口/调试端口诊断；不修改正式版本或尝试绕过 profile 验收。
    application = bundle / APPLICATION
    if expected_version != '2.1.5' or application.is_symlink() or not application.is_file():
        raise MediumError('resources', 'invalid_diagnostic_binary')
    if binary_version(application) != expected_version:
        raise MediumError('resources', 'diagnostic_binary_version_mismatch')
    index, _ = normal.frontend_snapshot(bundle)
    deadline = time.monotonic() + 30
    observation_deadline = deadline - 4  # 同一30秒内给正常关窗预留时间。
    report = dict(ok=False, binary_version_matches=True, version=expected_version,
                  executable_sha256=normal.file_hash(application), strict_window_seen=False,
                  listener_owned=False, render_ready=False, normal_closed=False, owned_children_reaped=False,
                  original_policy_noop=False, exe_tokens=[], window_snapshots=[], runtime_snapshots=[])
    native, client, hwnd = None, None, None
    stage, phase = 'spawn', 'observation'
    try:
        report['native_known_folder_probes'] = native_known_folder_probes()
    except Exception as error:
        report['native_known_folder_probes'] = dict(available=False, **safe_error_info(error))
    last_runtime_snapshot, started = float('-inf'), time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix='sjtu-medium-window-') as temporary:
            private = Path(temporary)
            env = normal.isolated_environment(private, private / '首次 合成资料',
                normal.reserve_port() if diagnostic_port is None else diagnostic_port)
            port = int(env['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'].rsplit('=', 1)[1])
            try:
                native = normal.OwnedWindowsProcess(application, env, private)
                from scripts.windows_ci_webview2_policy import _NoopLease
                if type(native.ci_policy) is not _NoopLease:
                    raise MediumError('policy', 'non_noop_policy_lease')
                report['original_policy_noop'] = True
                state = require_medium(api.process_state(native.info.process))
                report['exe_tokens'].append(dict(launch=0, role='initial', pid=native.info.pid, token=state))
                stage = 'window'
                while hwnd is None:
                    normal.remaining(observation_deadline, stage)
                    if native.active_count() == 0:
                        raise MediumError(stage, 'process_exited')
                    hwnd = native.window()
                    report['window_snapshots'] = [dict(launch=0, **owned_window_snapshot(native))]
                    if hwnd is None:
                        time.sleep(min(.1, normal.remaining(observation_deadline, stage)))
                report['strict_window_seen'] = True
                pid = wintypes.DWORD()
                native.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                process = api.kernel.OpenProcess(0x1000, False, pid.value)
                if not process:
                    raise MediumError('token', 'gui_process_unavailable')
                try:
                    report['exe_tokens'].append(dict(launch=0, role='gui', pid=pid.value,
                        token=require_medium(api.process_state(process))))
                finally:
                    api.close(process)
                stage = 'page'
                url = normal.frontend_url(normal.file_hash(index)[:16])
                target = None
                while target is None:
                    normal.remaining(observation_deadline, stage)
                    if time.monotonic() - last_runtime_snapshot >= 3:
                        last_runtime_snapshot = time.monotonic()
                        report['runtime_snapshots'].append(dict(elapsed_ms=int((time.monotonic() - started) * 1000),
                            **passive_runtime_snapshot(native, hwnd, port, observation_deadline)))
                    report['listener_owned'] = native.owns_listener(port)
                    if report['listener_owned']:
                        try:
                            target = normal.discover_target(port, url, observation_deadline)
                        except (ConnectionError, OSError):
                            pass
                    if target is None:
                        time.sleep(min(.1, normal.remaining(observation_deadline, stage)))
                client = normal.CDPClient(target['webSocketDebuggerUrl'], port, observation_deadline)
                stage = 'render'
                while not report['render_ready']:
                    normal.remaining(observation_deadline, stage)
                    probe = client.evaluate(normal.RENDER_PROBE, stage)
                    report['render_ready'] = (type(probe) is dict and probe.get('frontend_url') == url
                                             and probe.get('app_shell') is True and probe.get('bridge_ready') is True)
                    if not report['render_ready']:
                        time.sleep(min(.1, normal.remaining(observation_deadline, stage)))
                report.update(ok=True, stage='complete', code='ok')
            except (MediumError, normal.GateError) as error:
                report.update(ok=False, stage=error.stage, code=getattr(error, 'code', getattr(error, 'reason', 'unexpected_failure')))
                report.update(safe_error_info(error))
            except Exception as error:
                report.update(ok=False, stage=stage, code='unexpected_failure', **safe_error_info(error))
            finally:
                if client is not None:
                    client.close()
                if native is not None:
                    send = getattr(native.user, 'SendMessageTimeoutW', None)
                    report['close_message_observed'] = False
                    def observed_send(*args):
                        outcome = send(*args)
                        if args[1] == 0x10:
                            report.update(close_message_observed=True, close_message_sent=bool(outcome))
                            if not outcome:
                                report['close_message_winerror'] = int(ctypes.get_last_error())
                        return outcome
                    try:
                        if hwnd is not None:
                            report['close_remaining_ms'] = max(0, int((deadline - time.monotonic()) * 1000))
                            if send is not None:
                                native.user.SendMessageTimeoutW = observed_send
                            native.normal_close(hwnd, deadline)
                            report['normal_closed'] = True
                    except normal.GateError as error:
                        report.update(close_stage=error.stage, close_code=error.reason, **safe_error_info(error, 'close_'))
                        if report.get('ok') is True or 'code' not in report:
                            report.update(stage=error.stage, code=error.reason)
                            report.update(safe_error_info(error))
                        report['ok'] = False
                    finally:
                        if send is not None:
                            native.user.SendMessageTimeoutW = send
                        try:
                            report['close_active_processes'] = native.active_count()
                            exit_code = wintypes.DWORD()
                            report['close_process_exit_available'] = bool(native.kernel.GetExitCodeProcess(native.info.process, ctypes.byref(exit_code)))
                            if report['close_process_exit_available']:
                                report['close_process_exit_code'] = int(exit_code.value)
                        except Exception:
                            report['close_process_exit_available'] = False
                        report['owned_children_reaped'] = native.cleanup()
                        if not report['owned_children_reaped']:
                            report.update(ok=False, stage='cleanup', code='cleanup_failed')
                report['startup_events'] = startup_events(private / '首次 合成资料')
                phase = 'temporary_cleanup'
        report['temporary_directory_cleaned'] = True
    except Exception as error:
        if phase == 'temporary_cleanup':
            report.update(temporary_directory_cleaned=False, **safe_error_info(error, 'cleanup_'))
            if report.get('ok') is True or 'code' not in report:
                report.update(stage='cleanup', code='temporary_cleanup_failed')
        elif 'code' not in report:
            report.update(stage=stage, code='unexpected_failure', **safe_error_info(error))
        else:
            report.update(safe_error_info(error, 'secondary_'))
        report['ok'] = False
    return report


def run_medium_worker(bundle, *, bootstrap_only=False, diagnostic_version=None, diagnostic_ci_policy=False,
                      diagnostic_port=None, expected_policy_sha256=None):
    if diagnostic_ci_policy and diagnostic_version != '2.1.5':
        raise MediumError('environment', 'invalid_diagnostic_input')
    api = WindowsAPI()
    worker = require_medium(api.process_state(api.kernel.GetCurrentProcess()))
    before = policy_snapshot()
    check_worker_policy(before, enabled=diagnostic_ci_policy, port=diagnostic_port, fingerprint=expected_policy_sha256)
    context = api.desktop_context()
    if bootstrap_only:
        after = policy_snapshot()
        return dict(ok=before == after, worker_token=worker,
                    policy_unchanged=before == after, policy_absent=not before and not after, desktop_context=context)
    if diagnostic_version is not None:
        report = run_window_diagnostic(api, bundle, diagnostic_version, diagnostic_port=diagnostic_port)
        after = policy_snapshot()
        report.update(worker_token=worker, desktop_context=context, policy_unchanged=before == after,
                      policy_absent=not before and not after, controller_policy_expected=diagnostic_ci_policy)
        if before != after:
            raise MediumError('policy', 'policy_changed')
        return report
    observations = []
    failures = []
    launches = []
    snapshots, events = [], []

    class ObservedProcess(normal.OwnedWindowsProcess):
        def __init__(self, application, env, cwd):
            super().__init__(application, env, cwd)
            self.observed_gui, self.launch = False, len(launches)
            self.snapshot_time = 0
            launches.append(self)
            try:
                # 原策略函数须因真实非提升令牌返回 Noop，不能靠 mock 或写入策略通过。
                from scripts.windows_ci_webview2_policy import _NoopLease
                if type(self.ci_policy) is not _NoopLease:
                    raise MediumError('policy', 'non_noop_policy_lease')
                state = require_medium(api.process_state(self.info.process))
                observations.append(dict(launch=self.launch, role='initial', pid=self.info.pid, token=state))
            except BaseException as error:
                if isinstance(error, MediumError):
                    failures.append(error)
                self.cleanup()
                raise

        def window(self):
            hwnd = super().window()
            if time.monotonic() - self.snapshot_time >= 1:
                self.snapshot_time = time.monotonic()
                try:
                    current = dict(launch=self.launch, **owned_window_snapshot(self))
                    if len(snapshots) < self.launch + 1:
                        snapshots.append(current)
                    else:
                        snapshots[self.launch] = current
                except MediumError:
                    pass
            if hwnd is not None and not self.observed_gui:
                pid = wintypes.DWORD()
                self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                process = api.kernel.OpenProcess(0x1000, False, pid.value)
                if not process:
                    error = MediumError('token', 'gui_process_unavailable')
                    failures.append(error)
                    raise error
                try:
                    state = require_medium(api.process_state(process))
                    observations.append(dict(launch=self.launch, role='gui', pid=pid.value, token=state))
                    self.observed_gui = True
                except MediumError as error:
                    failures.append(error)
                    raise
                finally:
                    api.close(process)
            return hwnd

    def launch(*args, **kwargs):
        try:
            return normal.run_launch(*args, native_factory=ObservedProcess, **kwargs)
        finally:
            events.extend(startup_events(args[2]))

    try:
        proof = normal.run_gate(bundle, launcher=launch)
        if failures:
            raise failures[0]
    finally:
        if before != policy_snapshot():
            raise MediumError('policy', 'policy_changed')
    after = policy_snapshot()
    return dict(ok=proof.get('ok') is True and len(observations) == 6 and before == after,
                worker_token=worker, exe_tokens=observations, policy_unchanged=before == after,
                policy_absent=not before and not after, original_policy_noop=True, native_proof=proof,
                desktop_context=context, window_snapshots=snapshots, startup_events=events[:16])


class OwnedMediumWorker:
    def __init__(self, api, token, command, env, cwd, *, desktop='inherited'):
        self.api, self.job, self.info = api, None, normal.PROCESSINFO()
        self.assigned, self.closed, self.close_failure = False, False, None
        try:
            self.job = api.kernel.CreateJobObjectW(None, None)
            limits = normal.JOBEXTENDED(); limits.basic.flags = 0x2000
            if not self.job or not api.kernel.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise MediumError('spawn', 'job_creation_failed')
            startup = normal.STARTUPINFO(); startup.cb = ctypes.sizeof(startup)
            # NULL 继承父进程的 desktop/window station；它不保证新令牌可访问。
            # 本次实验只修正新令牌的 owner/default DACL，不改系统桌面 ACL。
            if desktop not in ('inherited', 'interactive'):
                raise MediumError('environment', 'invalid_worker_desktop')
            startup.desktop = 'winsta0\\default' if desktop == 'interactive' else None
            arguments = ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
            environment = ctypes.create_unicode_buffer('\0'.join(f'{k}={v}' for k, v in sorted(env.items(), key=lambda pair: pair[0].casefold())) + '\0\0')
            if not api.security.CreateProcessAsUserW(token, command[0], arguments, None, None, False,
                    0x4 | 0x400 | 0x08000000, environment, str(cwd), ctypes.byref(startup), ctypes.byref(self.info)):
                raise MediumError('spawn', 'create_process_as_user_failed')
            if not api.kernel.AssignProcessToJobObject(self.job, self.info.process):
                raise MediumError('spawn', 'job_assignment_failed')
            self.assigned = True
            if api.kernel.ResumeThread(self.info.thread) == 0xFFFFFFFF:
                raise MediumError('spawn', 'resume_failed')
            api.close(self.info.thread); self.info.thread = None
        except BaseException:
            self.close()
            raise

    def wait(self):
        if self.api.kernel.WaitForSingleObject(self.info.process, MAX_WAIT_MS) != 0:
            raise MediumError('worker', 'deadline_or_wait_failure')
        code = wintypes.DWORD()
        if not self.api.kernel.GetExitCodeProcess(self.info.process, ctypes.byref(code)):
            raise MediumError('worker', 'exit_code_unavailable')
        return code.value

    def close(self):
        if self.closed:
            if self.close_failure is not None:
                raise self.close_failure
            return
        self.closed = True
        failure = None
        try:
            if self.info.process and not self.assigned:
                # 尚未进入 Job 的挂起进程必须直接终止，不能仅关闭句柄。
                if not self.api.kernel.TerminateProcess(self.info.process, 1):
                    raise MediumError('cleanup', 'unassigned_worker_terminate_failed')
                if self.api.kernel.WaitForSingleObject(self.info.process, 4000) != 0:
                    raise MediumError('cleanup', 'unassigned_worker_not_reaped')
            if self.job:
                count = normal.JOBACCOUNTING()
                if not self.api.kernel.QueryInformationJobObject(self.job, 1, ctypes.byref(count), ctypes.sizeof(count), None):
                    raise MediumError('cleanup', 'job_query_failed')
                if count.active and not self.api.kernel.TerminateJobObject(self.job, 1):
                    raise MediumError('cleanup', 'job_terminate_failed')
                deadline = time.monotonic() + 4
                while True:
                    count = normal.JOBACCOUNTING()
                    if not self.api.kernel.QueryInformationJobObject(self.job, 1, ctypes.byref(count), ctypes.sizeof(count), None):
                        raise MediumError('cleanup', 'job_query_failed')
                    if count.active == 0:
                        break
                    if time.monotonic() >= deadline:
                        raise MediumError('cleanup', 'owned_children_not_reaped')
                    time.sleep(.05)
        except BaseException as error:
            failure = error
        finally:
            for owner, name in ((self.info, 'thread'), (self.info, 'process'), (self, 'job')):
                handle = getattr(owner, name)
                setattr(owner, name, None)
                try:
                    self.api.close(handle)
                except BaseException as error:
                    failure = error
        if failure is not None:
            self.close_failure = failure
            raise failure


def validate_worker_result(value):
    if (type(value) is not dict or value.get('check') != 'windows_medium_experiment'
            or value.get('real_user_account') is not False
            or value.get('ok') is not True or value.get('policy_unchanged') is not True
            or value.get('policy_absent') is not True or value.get('original_policy_noop') is not True
            or type(value.get('exe_tokens')) is not list or len(value['exe_tokens']) != 6):
        raise MediumError('worker', 'invalid_worker_result')
    require_medium(value.get('worker_token'))
    seen = set()
    for observation in value['exe_tokens']:
        if (type(observation) is not dict or type(observation.get('launch')) is not int
                or observation['launch'] not in range(3) or observation.get('role') not in ('initial', 'gui')
                or type(observation.get('pid')) is not int or observation['pid'] <= 0):
            raise MediumError('worker', 'invalid_exe_observation')
        identity = (observation['launch'], observation['role'])
        if identity in seen:
            raise MediumError('worker', 'duplicate_exe_observation')
        seen.add(identity)
        require_medium(observation.get('token'))
    proof = value.get('native_proof')
    if (type(proof) is not dict or proof.get('schema_version') != 1
            or proof.get('check') != 'windows_normal_startup' or proof.get('ok') is not True
            or proof.get('stage') != 'complete' or proof.get('reason') != 'ok'
            or proof.get('version') != normal.__version__ or type(proof.get('cases')) is not dict
            or set(proof['cases']) != {'clean', 'corrupt-cache'}):
        raise MediumError('worker', 'native_gate_failed')
    scope = proof.get('scope')
    if (type(scope) is not dict or scope.get('synthetic_only') is not True
            or scope.get('real_school_accounts_used') is not False
            or scope.get('paid_operations_requested') is not False or scope.get('debug_port_ci_only') is not True
            or scope.get('bridge_actions') != ['settings_status', 'overview']):
        raise MediumError('worker', 'invalid_native_scope')
    for key in ('executable_sha256', 'frontend_sha256'):
        digest = proof.get(key)
        if type(digest) is not str or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            raise MediumError('worker', 'invalid_native_hash')
    try:
        for case in proof['cases'].values():
            normal.validate_launch_result(case)
            if (case.get('synthetic_only') is not True
                    or any(case.get(key) != proof[key] for key in ('executable_sha256', 'frontend_sha256'))):
                raise MediumError('worker', 'native_hash_mismatch')
        corrupt = proof['cases']['corrupt-cache']
        normal.validate_launch_result(corrupt.get('bootstrap'))
    except normal.GateError as error:
        raise MediumError(error.stage, error.reason) from None
    if proof['cases']['clean'].get('cache_seed') != 'none':
        raise MediumError('worker', 'invalid_cache_proof')
    if corrupt.get('cache_preserved') is not True or corrupt.get('cache_seed') != 'null_after_normal_bootstrap':
        raise MediumError('worker', 'invalid_cache_proof')
    return value


def worker_command(bundle, output, *, bootstrap_only=False, diagnostic_version=None,
                   diagnostic_ci_policy=False, diagnostic_port=None, expected_policy_sha256=None):
    # 在运行本模块前留下固定异常类型；不输出 traceback、路径或原始异常。
    wrapper = '''import json, runpy, sys
script = sys.argv.pop(1)
output = sys.argv[sys.argv.index('--output') + 1]
try:
    runpy.run_path(script, run_name='__main__')
except Exception as error:
    with open(output, 'x', encoding='utf-8') as stream:
        json.dump(dict(ok=False, stage='bootstrap', code=type(error).__name__), stream)
    raise SystemExit(2)
'''
    command = [sys.executable, '-c', wrapper, str(Path(__file__).resolve()),
               '--bundle', str(bundle), '--output', str(output), '--worker']
    if bootstrap_only:
        command.append('--bootstrap-only')
    if diagnostic_version is not None:
        command.extend(['--diagnostic-only', '--diagnostic-version', diagnostic_version])
    if diagnostic_ci_policy:
        command.extend(['--diagnostic-ci-policy', '--diagnostic-port', str(diagnostic_port),
                        '--expected-policy-sha256', expected_policy_sha256])
    return command


def validate_diagnostic_result(value, expected_version, *, ci_policy=False):
    check = 'windows_medium_policy_diagnostic' if ci_policy else 'windows_medium_window_diagnostic'
    if (type(value) is not dict or value.get('check') != check
            or value.get('real_user_account') is not False or value.get('version') != expected_version
            or any(value.get(key) is not True for key in ('ok', 'binary_version_matches', 'strict_window_seen',
                'listener_owned', 'render_ready', 'normal_closed', 'owned_children_reaped', 'original_policy_noop',
                'policy_unchanged')) or type(value.get('exe_tokens')) is not list
            or len(value['exe_tokens']) != 2 or {item.get('role') for item in value['exe_tokens'] if type(item) is dict} != {'initial', 'gui'}):
        raise MediumError('window', 'invalid_diagnostic_result')
    if (value.get('policy_absent') is not (not ci_policy)
            or ci_policy and value.get('controller_policy_expected') is not True):
        raise MediumError('policy', 'invalid_diagnostic_policy_result')
    require_medium(value.get('worker_token'))
    for item in value['exe_tokens']:
        require_medium(item.get('token'))


def validate_bootstrap_result(value):
    if (type(value) is not dict or value.get('check') != 'windows_medium_bootstrap'
            or value.get('real_user_account') is not False or value.get('ok') is not True
            or value.get('policy_unchanged') is not True or value.get('policy_absent') is not True):
        raise MediumError('bootstrap', 'invalid_bootstrap_result')
    require_medium(value.get('worker_token'))


def controller(bundle, private, *, bootstrap_only=False, diagnostic_version=None, worker_desktop='inherited',
               diagnostic_ci_policy=False):
    if diagnostic_ci_policy and diagnostic_version != '2.1.5':
        raise MediumError('environment', 'invalid_diagnostic_input')
    api, worker, token = WindowsAPI(), None, None
    token_security, parent_before, parent_after = {}, None, None
    parent_unchanged, policy_unchanged = False, False
    private_granted = False
    parent_context, failed_evidence = None, {}
    parent_known_folders = None
    lease, leased_policy = None, None
    lease_restored, leased_policy_unchanged = False, False
    before = policy_snapshot()
    if before and not (diagnostic_ci_policy and set(before) == {'machine:' + APPLICATION}):
        raise MediumError('policy', 'existing_debug_policy')
    try:
        try:
            parent_before = api.process_security(api.kernel.GetCurrentProcess())
            parent_context = api.desktop_context()
            if diagnostic_version is not None:
                try:
                    parent_known_folders = native_known_folder_probes()
                except Exception as error:
                    parent_known_folders = dict(available=False, **safe_error_info(error))
            token, method, token_security = api.medium_token()
            report_path = private / 'medium-worker.json'
            api.grant_private_directory(token, private)
            private_granted = True
            # 只为本次自有合成资料目录设置 Medium 完整性标签。
            subprocess.run(['icacls.exe', str(private), '/setintegritylevel', '(OI)(CI)M', '/Q'],
                           check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            port = normal.reserve_port()
            env = normal.isolated_environment(private, private / 'unused-profile', port)
            env.update(GITHUB_ACTIONS='true', PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
            if diagnostic_ci_policy:
                from scripts.windows_ci_webview2_policy import install_ci_policy, _PolicyLease, PolicyError
                try:
                    lease = install_ci_policy(bundle / APPLICATION, env)
                except PolicyError:
                    raise MediumError('policy', 'controller_policy_install_failed') from None
                leased_policy = {'machine:' + APPLICATION: expected_debug_policy(port)}
                if type(lease) is not _PolicyLease or policy_snapshot() != leased_policy:
                    raise MediumError('policy', 'controller_policy_not_installed')
            command = worker_command(bundle, report_path, bootstrap_only=bootstrap_only, diagnostic_version=diagnostic_version,
                diagnostic_ci_policy=diagnostic_ci_policy, diagnostic_port=port if diagnostic_ci_policy else None,
                expected_policy_sha256=leased_policy['machine:' + APPLICATION] if leased_policy is not None else None)
            if worker_desktop == 'inherited':
                worker = OwnedMediumWorker(api, token, command, env, private)
            else:
                if diagnostic_version is None or worker_desktop != 'interactive':
                    raise MediumError('environment', 'invalid_worker_desktop')
                worker = OwnedMediumWorker(api, token, command, env, private, desktop=worker_desktop)
            controller_worker_token = require_medium(api.process_state(worker.info.process))
            code = worker.wait()
            if diagnostic_ci_policy:
                leased_policy_unchanged = policy_snapshot() == leased_policy
                if not leased_policy_unchanged:
                    raise MediumError('policy', 'leased_policy_changed')
            if report_path.is_symlink() or not report_path.is_file() or not 0 < report_path.stat().st_size <= normal.MAX_MESSAGE:
                raise MediumError('worker', f'report_missing_exit_{code}')
            value = json.loads(report_path.read_text(encoding='utf-8'))
            if code != 0:
                if type(value) is not dict:
                    raise MediumError('worker', 'invalid_worker_result')
                failed_evidence = safe_failed_worker_evidence(value)
                stage, reason = value.get('stage'), value.get('code')
                proof = value.get('native_proof', {})
                if stage is None and type(proof) is dict:
                    stage, reason = proof.get('stage'), proof.get('reason')
                if type(stage) is str and type(reason) is str and len(stage) < 40 and len(reason) < 80 and stage.replace('_', '').isalnum() and reason.replace('_', '').isalnum():
                    raise MediumError(stage, reason)
                raise MediumError('worker', 'worker_failed')
            if diagnostic_version is not None:
                validate_diagnostic_result(value, diagnostic_version, ci_policy=diagnostic_ci_policy)
            elif bootstrap_only:
                validate_bootstrap_result(value)
            else:
                validate_worker_result(value)
            if value['worker_token'] != controller_worker_token:
                raise MediumError('token', 'worker_token_readback_mismatch')
            value.update(token_method=method, controller_worker_token=controller_worker_token)
        finally:
            try:
                if worker is not None:
                    worker.close()
            finally:
                try:
                    api.close(token)
                finally:
                    try:
                        if parent_before is not None:
                            parent_after = api.process_security(api.kernel.GetCurrentProcess())
                            parent_unchanged = parent_before == parent_after
                            if not parent_unchanged:
                                raise MediumError('token', 'parent_security_changed')
                    finally:
                        try:
                            if lease is not None:
                                from scripts.windows_ci_webview2_policy import PolicyError
                                try:
                                    lease.close()
                                    lease_restored = True
                                except PolicyError:
                                    raise MediumError('policy', 'controller_policy_lease_close_failed') from None
                        finally:
                            policy_unchanged = before == policy_snapshot()
                            lease_restored = lease_restored and policy_unchanged
                            if not policy_unchanged:
                                raise MediumError('policy', 'policy_changed')
    except MediumError as error:
        error.evidence.update(failed_evidence)
        error.evidence.setdefault('token_security', token_security)
        error.evidence.update(parent_security_before=parent_before, parent_security_after=parent_after,
                              parent_security_unchanged=parent_unchanged,
                              controller_policy_unchanged=policy_unchanged,
                              private_directory_user_modify_granted=private_granted,
                              controller_desktop_context=parent_context, ci_policy_experiment=diagnostic_ci_policy,
                              controller_policy_lease_restored=lease_restored,
                              leased_policy_unchanged=leased_policy_unchanged,
                              controller_known_folder_probes=parent_known_folders)
        raise
    value.update(controller_policy_unchanged=policy_unchanged, owned_worker_tree_reaped=True,
                 token_security=token_security, parent_security_before=parent_before,
                 parent_security_after=parent_after, parent_security_unchanged=parent_unchanged,
                 private_directory_user_modify_granted=private_granted, controller_desktop_context=parent_context)
    value.update(ci_policy_experiment=diagnostic_ci_policy, controller_policy_lease_restored=lease_restored,
                 leased_policy_unchanged=leased_policy_unchanged, controller_known_folder_probes=parent_known_folders)
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--bootstrap-only', action='store_true',
                        help='仅诊断 Medium Python worker；结果不能代替 EXE 原生验收')
    modes.add_argument('--diagnostic-only', action='store_true', help='仅诊断固定旧版本的窗口与调试端口')
    parser.add_argument('--diagnostic-version', choices=['2.1.5'])
    parser.add_argument('--diagnostic-ci-policy', action='store_true', help='仅旧版本诊断借用确切应用的临时CI调试策略')
    parser.add_argument('--diagnostic-port', type=int, help=argparse.SUPPRESS)
    parser.add_argument('--expected-policy-sha256', help=argparse.SUPPRESS)
    parser.add_argument('--worker-desktop', choices=['inherited', 'interactive'], default='inherited',
                        help='显式 interactive 仅允许独立窗口诊断，不改变正式门禁')
    args = parser.parse_args(argv)
    bundle, output = args.bundle.resolve(), args.output.resolve()
    if output.exists() or output.is_relative_to(bundle):
        return 2
    try:
        if sys.platform != 'win32' or os.environ.get('GITHUB_ACTIONS') != 'true':
            raise MediumError('environment', 'unsupported_environment')
        if (args.diagnostic_only != (args.diagnostic_version is not None)
                or args.worker_desktop == 'interactive' and not args.diagnostic_only
                or args.diagnostic_ci_policy and not args.diagnostic_only
                or (args.diagnostic_port is not None or args.expected_policy_sha256 is not None)
                    and not (args.worker and args.diagnostic_ci_policy)):
            raise MediumError('environment', 'invalid_diagnostic_input')
        if args.worker:
            report = run_medium_worker(bundle, bootstrap_only=args.bootstrap_only, diagnostic_version=args.diagnostic_version,
                diagnostic_ci_policy=args.diagnostic_ci_policy, diagnostic_port=args.diagnostic_port,
                expected_policy_sha256=args.expected_policy_sha256)
        else:
            with tempfile.TemporaryDirectory(prefix='sjtu-medium-experiment-') as temporary:
                report = controller(bundle, Path(temporary), bootstrap_only=args.bootstrap_only,
                    diagnostic_version=args.diagnostic_version, worker_desktop=args.worker_desktop,
                    diagnostic_ci_policy=args.diagnostic_ci_policy)
    except MediumError as error:
        report = dict(ok=False, stage=error.stage, code=error.code)
        report.update(error.evidence)
    except Exception as error:
        previous = error.__context__
        if isinstance(previous, MediumError):
            report = dict(ok=False, stage=previous.stage, code=previous.code, **previous.evidence)
            report.update(safe_error_info(error, 'cleanup_'))
        else:
            report = dict(ok=False, stage='environment', code='unexpected_failure', **safe_error_info(error))
    report.update(check='windows_medium_policy_diagnostic' if args.diagnostic_ci_policy else
                  'windows_medium_window_diagnostic' if args.diagnostic_only else
                  'windows_medium_bootstrap' if args.bootstrap_only else 'windows_medium_experiment',
                  real_user_account=False)
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open('x', encoding='utf-8') as stream:
            json.dump(report, stream, ensure_ascii=False, sort_keys=True); stream.write('\n')
    except OSError:
        return 2
    print(json.dumps(dict(ok=report['ok'], check=report['check'])))
    return 0 if report['ok'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
