"""仅为高权限 Windows GitHub CI 临时启用指定应用的 WebView2 调试端口。"""
from __future__ import annotations

from collections.abc import Mapping
import ctypes
from ctypes import wintypes
import ntpath
import os
import re
import sys

APPLICATION_NAME = 'SJTU Learning Assistant.exe'
POLICY_KEY = r'SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments'
_MISSING = object()


class PolicyError(RuntimeError):
    """只携带固定错误分类，不传播注册表值、路径或令牌信息。"""


class _NoopLease:
    def close(self):
        return None


class _PolicyLease:
    def __init__(self, registry, key, previous):
        self._registry, self._key, self._previous = registry, key, previous
        self._closed, self._failure = False, None

    def close(self):
        if self._closed:
            if self._failure is not None:
                raise PolicyError(self._failure) from None
            return
        self._closed = True
        try:
            if self._previous is _MISSING:
                try:
                    self._registry.DeleteValue(self._key, APPLICATION_NAME)
                except FileNotFoundError:
                    pass
            else:
                value, kind = self._previous
                self._registry.SetValueEx(self._key, APPLICATION_NAME, 0, kind, value)
        except BaseException:
            self._failure = 'ci_webview2_policy_restore_failed'
        finally:
            try:
                self._registry.CloseKey(self._key)
            except BaseException:
                self._failure = 'ci_webview2_policy_close_failed'
            self._key, self._previous = None, _MISSING
        if self._failure is not None:
            raise PolicyError(self._failure) from None


def token_elevated(*, kernel=None, advapi=None):
    """查询当前进程 TokenElevation；无确定结果即阻止策略安装。"""
    token = wintypes.HANDLE()
    try:
        kernel = ctypes.WinDLL('kernel32', use_last_error=True) if kernel is None else kernel
        advapi = ctypes.WinDLL('advapi32', use_last_error=True) if advapi is None else advapi
        kernel.GetCurrentProcess.argtypes, kernel.GetCurrentProcess.restype = [], wintypes.HANDLE
        kernel.CloseHandle.argtypes, kernel.CloseHandle.restype = [wintypes.HANDLE], wintypes.BOOL
        advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
        advapi.OpenProcessToken.restype = wintypes.BOOL
        advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                              wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        advapi.GetTokenInformation.restype = wintypes.BOOL
        if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x8, ctypes.byref(token)):
            raise PolicyError('ci_webview2_elevation_unconfirmed')
        elevated, returned = wintypes.DWORD(), wintypes.DWORD()
        if not advapi.GetTokenInformation(token, 20, ctypes.byref(elevated), ctypes.sizeof(elevated), ctypes.byref(returned)):
            raise PolicyError('ci_webview2_elevation_unconfirmed')
        if returned.value != ctypes.sizeof(elevated) or elevated.value not in (0, 1):
            raise PolicyError('ci_webview2_elevation_unconfirmed')
        return elevated.value == 1
    except BaseException:
        raise PolicyError('ci_webview2_elevation_unconfirmed') from None
    finally:
        if token.value:
            try:
                closed = kernel.CloseHandle(token)
            except BaseException:
                closed = False
            if not closed:
                raise PolicyError('ci_webview2_token_close_failed') from None


def install_ci_policy(application, env, *, winreg=None, elevation_provider=None):
    """返回须在自有 Job 回收后关闭的租约；普通运行环境不写注册表。"""
    if sys.platform != 'win32' or os.environ.get('GITHUB_ACTIONS') != 'true':
        return _NoopLease()
    try:
        if ntpath.basename(os.fspath(application)) != APPLICATION_NAME or not isinstance(env, Mapping):
            raise ValueError()
        arguments = env.get('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS')
        match = re.fullmatch(r'--remote-debugging-port=([1-9][0-9]{0,4})', arguments) if type(arguments) is str else None
        if match is None or int(match.group(1)) > 65535:
            raise ValueError()
    except BaseException:
        raise PolicyError('ci_webview2_policy_invalid_input') from None
    try:
        elevated = (token_elevated if elevation_provider is None else elevation_provider)()
        if type(elevated) is not bool:
            raise ValueError()
    except BaseException:
        raise PolicyError('ci_webview2_elevation_unconfirmed') from None
    if not elevated:
        return _NoopLease()
    key, lease = None, None
    try:
        if winreg is None:
            import winreg
        access = winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY
        key = winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, POLICY_KEY, 0, access)
        try:
            previous = winreg.QueryValueEx(key, APPLICATION_NAME)
        except FileNotFoundError:
            previous = _MISSING
        lease = _PolicyLease(winreg, key, previous)
        winreg.SetValueEx(key, APPLICATION_NAME, 0, winreg.REG_SZ, arguments)
        if winreg.QueryValueEx(key, APPLICATION_NAME) != (arguments, winreg.REG_SZ):
            raise ValueError()
        return lease
    except BaseException:
        if lease is not None:
            try:
                lease.close()
            except BaseException:
                raise PolicyError('ci_webview2_policy_rollback_failed') from None
        elif key is not None:
            try:
                winreg.CloseKey(key)
            except BaseException:
                raise PolicyError('ci_webview2_policy_close_failed') from None
        raise PolicyError('ci_webview2_policy_install_failed') from None
