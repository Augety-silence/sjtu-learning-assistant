"""仅本应用钥匙串条目的本机免重复授权策略；不读取凭据正文。"""
from __future__ import annotations

import base64


def application_services():
    from .unified_keychain import (
        SERVICE, LEGACY_SERVICES, MCP_SERVICE, CAMPUS_SESSION_SERVICE, SCHOOL_MODEL_SERVICE,
    )
    return (SERVICE, *LEGACY_SERVICES, MCP_SERVICE, CAMPUS_SESSION_SERVICE, SCHOOL_MODEL_SERVICE)


def is_application_service(service):
    return service in application_services()


class LocalCredentialAccessError(RuntimeError):
    def __init__(self, status=None):
        self.status = status
        super().__init__('本机凭据读取策略未更新；原条目保留，可重试本机连接。')


def _check(status):
    if status:
        raise LocalCredentialAccessError(status)


def _decrypt_acls(security, access):
    status, acls = security.SecAccessCopyACLList(access, None)
    _check(status)
    return [acl for acl in acls if security.kSecACLAuthorizationDecrypt in security.SecACLCopyAuthorizations(acl)]


def snapshot_access(security, item):
    """返回可回退的 ACL 元数据；不请求 kSecReturnData。"""
    status, access = security.SecKeychainItemCopyAccess(item, None)
    _check(status)
    rows = []
    for acl in _decrypt_acls(security, access):
        status, applications, description, selector = security.SecACLCopyContents(acl, None, None, None)
        _check(status)
        encoded = None
        if applications is not None:
            encoded = []
            for application in applications:
                status, data = security.SecTrustedApplicationCopyData(application, None)
                _check(status)
                encoded.append(base64.b64encode(bytes(data)).decode('ascii'))
        rows.append(dict(applications=encoded, description=str(description), selector=int(selector)))
    if not rows:
        raise LocalCredentialAccessError()
    return rows


def _current_application(security):
    status, application = security.SecTrustedApplicationCreateFromPath(None, None)
    _check(status)
    return application


def allow_local_access(security, access):
    """只把当前应用加入 decrypt ACL，保留选择器和其余授权。"""
    changed = False
    rows = _decrypt_acls(security, access)
    if not rows:
        raise LocalCredentialAccessError()
    application = _current_application(security)
    status, current_data = security.SecTrustedApplicationCopyData(application, None)
    _check(status)
    for acl in rows:
        status, applications, description, selector = security.SecACLCopyContents(acl, None, None, None)
        _check(status)
        trusted = list(applications or [])
        already_trusted = False
        for existing in trusted:
            status, data = security.SecTrustedApplicationCopyData(existing, None)
            _check(status)
            if bytes(data) == bytes(current_data):
                already_trusted = True
                break
        if not already_trusted:
            trusted.append(application)
            _check(security.SecACLSetContents(acl, trusted, description, selector))
            changed = True
    return changed


def configure_item_access(security, item):
    status, access = security.SecKeychainItemCopyAccess(item, None)
    _check(status)
    changed = allow_local_access(security, access)
    if changed:
        _check(security.SecKeychainItemSetAccess(item, access))
    return changed


def ensure_application_access(security, service, account):
    if not is_application_service(service):
        return False
    query = {security.kSecClass: security.kSecClassGenericPassword,
             security.kSecAttrService: service, security.kSecAttrAccount: account,
             security.kSecReturnRef: True, security.kSecMatchLimit: security.kSecMatchLimitOne,
             security.kSecUseAuthenticationUI: security.kSecUseAuthenticationUIFail}
    status, item = security.SecItemCopyMatching(query, None)
    if status == -25300:
        return False
    _check(status)
    configure_item_access(security, item)
    return True


def access_for_new_item(security, service):
    if not is_application_service(service):
        return None
    status, access = security.SecAccessCreate(service, [_current_application(security)], None)
    _check(status)
    allow_local_access(security, access)
    return access


def restore_access(security, item, rows):
    status, access = security.SecKeychainItemCopyAccess(item, None)
    _check(status)
    acls = _decrypt_acls(security, access)
    if len(acls) != len(rows):
        raise LocalCredentialAccessError()
    for acl, row in zip(acls, rows):
        applications = None
        if row['applications'] is not None:
            applications = []
            for encoded in row['applications']:
                status, application = security.SecTrustedApplicationCreateFromPath(None, None)
                _check(status)
                _check(security.SecTrustedApplicationSetData(application, base64.b64decode(encoded, validate=True)))
                applications.append(application)
        _check(security.SecACLSetContents(acl, applications, row['description'], row['selector']))
    _check(security.SecKeychainItemSetAccess(item, access))
