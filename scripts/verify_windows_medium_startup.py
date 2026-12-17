"""CI 专用实验：以原生回读确认的 Medium 非管理员令牌启动真实冻结 EXE。

复用现有无参 GUI、桥接、关窗门禁及其策略逻辑；此实验不代表真实普通账户现场。
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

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
        signatures = {
            'GetCurrentProcess': ([], wintypes.HANDLE),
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
        finally:
            if self.kernel.LocalFree(admin):
                raise MediumError('cleanup', 'sid_free_failed')
        if elevation not in (0, 1):
            raise MediumError('token', 'elevation_invalid')
        return dict(elevated=bool(elevation), integrity_rid=int(integrity), admin_enabled=bool(enabled))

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


def run_medium_worker(bundle, *, bootstrap_only=False):
    api = WindowsAPI()
    worker = require_medium(api.process_state(api.kernel.GetCurrentProcess()))
    before = policy_snapshot()
    if before:
        raise MediumError('policy', 'existing_debug_policy')
    if bootstrap_only:
        after = policy_snapshot()
        return dict(ok=before == after, worker_token=worker,
                    policy_unchanged=before == after, policy_absent=not before and not after)
    observations = []
    failures = []
    launches = []

    class ObservedProcess(normal.OwnedWindowsProcess):
        def __init__(self, application, env, cwd):
            super().__init__(application, env, cwd)
            self.observed_gui, self.launch = False, len(launches)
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
        return normal.run_launch(*args, native_factory=ObservedProcess, **kwargs)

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
                policy_absent=not before and not after, original_policy_noop=True, native_proof=proof)


class OwnedMediumWorker:
    def __init__(self, api, token, command, env, cwd):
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
            startup.desktop = None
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


def worker_command(bundle, output, *, bootstrap_only=False):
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
    return command


def validate_bootstrap_result(value):
    if (type(value) is not dict or value.get('check') != 'windows_medium_bootstrap'
            or value.get('real_user_account') is not False or value.get('ok') is not True
            or value.get('policy_unchanged') is not True or value.get('policy_absent') is not True):
        raise MediumError('bootstrap', 'invalid_bootstrap_result')
    require_medium(value.get('worker_token'))


def controller(bundle, private, *, bootstrap_only=False):
    api, worker, token = WindowsAPI(), None, None
    token_security, parent_before, parent_after = {}, None, None
    parent_unchanged, policy_unchanged = False, False
    private_granted = False
    before = policy_snapshot()
    if before:
        raise MediumError('policy', 'existing_debug_policy')
    try:
        try:
            parent_before = api.process_security(api.kernel.GetCurrentProcess())
            token, method, token_security = api.medium_token()
            report_path = private / 'medium-worker.json'
            api.grant_private_directory(token, private)
            private_granted = True
            # 只为本次自有合成资料目录设置 Medium 完整性标签。
            subprocess.run(['icacls.exe', str(private), '/setintegritylevel', '(OI)(CI)M', '/Q'],
                           check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            env = normal.isolated_environment(private, private / 'unused-profile', normal.reserve_port())
            env.update(GITHUB_ACTIONS='true', PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
            command = worker_command(bundle, report_path, bootstrap_only=bootstrap_only)
            worker = OwnedMediumWorker(api, token, command, env, private)
            controller_worker_token = require_medium(api.process_state(worker.info.process))
            code = worker.wait()
            if report_path.is_symlink() or not report_path.is_file() or not 0 < report_path.stat().st_size <= normal.MAX_MESSAGE:
                raise MediumError('worker', f'report_missing_exit_{code}')
            value = json.loads(report_path.read_text(encoding='utf-8'))
            if code != 0:
                if type(value) is not dict:
                    raise MediumError('worker', 'invalid_worker_result')
                stage, reason = value.get('stage'), value.get('code')
                proof = value.get('native_proof', {})
                if stage is None and type(proof) is dict:
                    stage, reason = proof.get('stage'), proof.get('reason')
                if type(stage) is str and type(reason) is str and len(stage) < 40 and len(reason) < 80 and stage.replace('_', '').isalnum() and reason.replace('_', '').isalnum():
                    raise MediumError(stage, reason)
                raise MediumError('worker', 'worker_failed')
            if bootstrap_only:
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
                        policy_unchanged = before == policy_snapshot()
                        if not policy_unchanged:
                            raise MediumError('policy', 'policy_changed')
    except MediumError as error:
        error.evidence.setdefault('token_security', token_security)
        error.evidence.update(parent_security_before=parent_before, parent_security_after=parent_after,
                              parent_security_unchanged=parent_unchanged,
                              controller_policy_unchanged=policy_unchanged,
                              private_directory_user_modify_granted=private_granted)
        raise
    value.update(controller_policy_unchanged=policy_unchanged, owned_worker_tree_reaped=True,
                 token_security=token_security, parent_security_before=parent_before,
                 parent_security_after=parent_after, parent_security_unchanged=parent_unchanged,
                 private_directory_user_modify_granted=private_granted)
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--bootstrap-only', action='store_true',
                        help='仅诊断 Medium Python worker；结果不能代替 EXE 原生验收')
    args = parser.parse_args(argv)
    bundle, output = args.bundle.resolve(), args.output.resolve()
    if output.exists() or output.is_relative_to(bundle):
        return 2
    try:
        if sys.platform != 'win32' or os.environ.get('GITHUB_ACTIONS') != 'true':
            raise MediumError('environment', 'unsupported_environment')
        if args.worker:
            report = run_medium_worker(bundle, bootstrap_only=args.bootstrap_only)
        else:
            with tempfile.TemporaryDirectory(prefix='sjtu-medium-experiment-') as temporary:
                report = controller(bundle, Path(temporary), bootstrap_only=args.bootstrap_only)
    except MediumError as error:
        report = dict(ok=False, stage=error.stage, code=error.code)
        report.update(error.evidence)
    except Exception:
        report = dict(ok=False, stage='environment', code='unexpected_failure')
    report.update(check='windows_medium_bootstrap' if args.bootstrap_only else 'windows_medium_experiment',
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
