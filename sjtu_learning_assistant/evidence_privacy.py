"""本地验收证据：POSIX私有模式；Windows当前用户及系统管理员受保护ACL。"""
from __future__ import annotations

import ctypes
from contextlib import contextmanager
import os
from pathlib import Path
import stat


class EvidencePrivacyError(ValueError):
    def __init__(self):super().__init__('本机证据目录或文件无法确认私有权限，尚未写入证据。')


def _windows_api():
    from ctypes import wintypes as w
    adv=ctypes.WinDLL('advapi32',use_last_error=True)
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    pointer=ctypes.c_void_p;ref=ctypes.POINTER(pointer)
    specs={
        'OpenProcessToken':([w.HANDLE,w.DWORD,ctypes.POINTER(w.HANDLE)],w.BOOL),
        'GetTokenInformation':([w.HANDLE,w.DWORD,pointer,w.DWORD,ctypes.POINTER(w.DWORD)],w.BOOL),
        'ConvertSidToStringSidW':([pointer,ref],w.BOOL),
        'ConvertStringSecurityDescriptorToSecurityDescriptorW':([w.LPCWSTR,w.DWORD,ref,ctypes.POINTER(w.DWORD)],w.BOOL),
        'GetSecurityDescriptorDacl':([pointer,ctypes.POINTER(w.BOOL),ref,ctypes.POINTER(w.BOOL)],w.BOOL),
        'SetNamedSecurityInfoW':([w.LPWSTR,w.DWORD,w.DWORD,pointer,pointer,pointer,pointer],w.DWORD),
        'GetNamedSecurityInfoW':([w.LPWSTR,w.DWORD,w.DWORD,ref,ref,ref,ref,ref],w.DWORD),
        'GetSecurityDescriptorControl':([pointer,ctypes.POINTER(w.WORD),ctypes.POINTER(w.DWORD)],w.BOOL),
        'GetAce':([pointer,w.DWORD,ref],w.BOOL),
    }
    for name,(args,result) in specs.items():
        fn=getattr(adv,name);fn.argtypes=args;fn.restype=result
    kernel.GetCurrentProcess.argtypes=[];kernel.GetCurrentProcess.restype=w.HANDLE
    kernel.CloseHandle.argtypes=[w.HANDLE];kernel.CloseHandle.restype=w.BOOL
    kernel.LocalFree.argtypes=[pointer];kernel.LocalFree.restype=pointer
    return adv,kernel


def _sid_text(adv,kernel,sid):
    value=ctypes.c_void_p()
    if not sid or not adv.ConvertSidToStringSidW(sid,ctypes.byref(value)):raise EvidencePrivacyError()
    try:return ctypes.wstring_at(value)
    finally:kernel.LocalFree(value)


def _current_user_sid(adv,kernel):
    from ctypes import wintypes as w
    token=w.HANDLE();needed=w.DWORD()
    if not adv.OpenProcessToken(kernel.GetCurrentProcess(),0x0008,ctypes.byref(token)):raise EvidencePrivacyError()
    try:
        adv.GetTokenInformation(token,1,None,0,ctypes.byref(needed))
        if not 0<needed.value<65536:raise EvidencePrivacyError()
        buffer=ctypes.create_string_buffer(needed.value)
        if not adv.GetTokenInformation(token,1,buffer,needed.value,ctypes.byref(needed)):raise EvidencePrivacyError()
        # TOKEN_USER以SID指针开头，随后为DWORD属性。
        sid=ctypes.cast(buffer,ctypes.POINTER(ctypes.c_void_p)).contents.value
        return _sid_text(adv,kernel,sid)
    finally:kernel.CloseHandle(token)


def _windows_set_descriptor(path,sddl):
    from ctypes import wintypes as w
    adv,kernel=_windows_api();descriptor=ctypes.c_void_p()
    if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl,1,ctypes.byref(descriptor),None):raise EvidencePrivacyError()
    try:
        present=w.BOOL();defaulted=w.BOOL();acl=ctypes.c_void_p()
        if not adv.GetSecurityDescriptorDacl(descriptor,ctypes.byref(present),ctypes.byref(acl),ctypes.byref(defaulted)) or not present.value or not acl.value:raise EvidencePrivacyError()
        # DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION：禁用祖先的宽泛继承。
        if adv.SetNamedSecurityInfoW(str(path),1,0x80000004,None,None,acl,None):raise EvidencePrivacyError()
    finally:kernel.LocalFree(descriptor)


@contextmanager
def _windows_descriptor(path):
    adv,kernel=_windows_api();owner=ctypes.c_void_p();acl=ctypes.c_void_p();descriptor=ctypes.c_void_p()
    if adv.GetNamedSecurityInfoW(str(path),1,5,ctypes.byref(owner),None,ctypes.byref(acl),None,ctypes.byref(descriptor)):raise EvidencePrivacyError()
    try:yield adv,kernel,owner,acl,descriptor
    finally:kernel.LocalFree(descriptor)


def evidence_privacy(path):
    """返回实际保障机制，不把Windows的st_mode当作ACL；不返回SID。"""
    path=Path(path)
    if path.is_symlink() or getattr(path,'is_junction',lambda:False)():raise EvidencePrivacyError()
    info=path.lstat()
    if not stat.S_ISDIR(info.st_mode) and not stat.S_ISREG(info.st_mode):raise EvidencePrivacyError()
    if os.name!='nt':
        expected=0o700 if stat.S_ISDIR(info.st_mode) else 0o600
        return dict(mechanism='posix_mode',private=info.st_uid==os.getuid() and stat.S_IMODE(info.st_mode)==expected,
                    mode=stat.S_IMODE(info.st_mode))
    from ctypes import wintypes as w
    class ACL(ctypes.Structure):
        _fields_=[('revision',w.BYTE),('reserved',w.BYTE),('size',w.WORD),('count',w.WORD),('reserved2',w.WORD)]
    with _windows_descriptor(path) as (adv,kernel,owner,acl,descriptor):
        user=_current_user_sid(adv,kernel);trusted={user,'S-1-5-18','S-1-5-32-544'}
        control=w.WORD();revision=w.DWORD()
        if not adv.GetSecurityDescriptorControl(descriptor,ctypes.byref(control),ctypes.byref(revision)):raise EvidencePrivacyError()
        protected=bool(control.value&0x1000);private=bool(acl.value) and protected
        trusted_owner=_sid_text(adv,kernel,owner) in trusted;user_access=False
        if acl.value:
            header=ctypes.cast(acl,ctypes.POINTER(ACL)).contents
            if not 0<header.count<=64:private=False
            else:
                for index in range(header.count):
                    ace=ctypes.c_void_p()
                    if not adv.GetAce(acl,index,ctypes.byref(ace)):raise EvidencePrivacyError()
                    kind=ctypes.c_ubyte.from_address(ace.value).value
                    flags=ctypes.c_ubyte.from_address(ace.value+1).value
                    if kind!=0:private=False;continue
                    sid=_sid_text(adv,kernel,ace.value+8)
                    mask=w.DWORD.from_address(ace.value+4).value
                    if sid not in trusted:private=False
                    if sid==user and not flags&0x08 and mask&0x1F01FF==0x1F01FF:user_access=True
        return dict(mechanism='windows_acl',private=private and trusted_owner and user_access,
                    protected_dacl=protected,trusted_owner=trusted_owner,current_user_full_access=user_access)


def _protect(path):
    if os.name=='nt':
        adv,kernel=_windows_api();user=_current_user_sid(adv,kernel)
        _windows_set_descriptor(path,f'D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)')
    else:os.chmod(path,0o700 if path.is_dir() else 0o600)
    if not evidence_privacy(path)['private']:raise EvidencePrivacyError()


def private_evidence_directory(root):
    from .local_credential_store import validated_local_root
    root=validated_local_root(root,error_type=EvidencePrivacyError)
    try:
        root.mkdir(parents=True,exist_ok=True,mode=0o700)
        if not root.is_dir():raise EvidencePrivacyError()
        _protect(root)
    except OSError:raise EvidencePrivacyError() from None
    return root


def private_evidence_file(path):
    path=Path(path)
    try:
        if path.is_symlink() or not path.is_file():raise EvidencePrivacyError()
        _protect(path)
    except OSError:raise EvidencePrivacyError() from None
