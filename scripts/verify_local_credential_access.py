"""本机随机合成条目验证免重复授权、原位更新和 ACL 回退。"""
from pathlib import Path
import json
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def run():
    import Security as native
    from sjtu_learning_assistant.native_asr_keychain import NativeASRKeychain
    from sjtu_learning_assistant.unified_keychain import MCP_SERVICE
    from sjtu_learning_assistant.local_credential_access import configure_item_access, snapshot_access, restore_access
    service = MCP_SERVICE
    account = 'synthetic-local-access-' + uuid.uuid4().hex
    report = dict(ok=False, synthetic_only=True, production_credentials_accessed=False,
                  password_dialogs_allowed=False)
    backend = NativeASRKeychain(native, allow_interaction=False)
    native.SecKeychainSetUserInteractionAllowed(False)
    try:
        if backend.get_password(service, account) is not None:
            raise RuntimeError('unexpected synthetic collision')
        backend.set_password(service, account, 'synthetic-first')
        ref_query = {native.kSecClass: native.kSecClassGenericPassword,
                     native.kSecAttrService: service, native.kSecAttrAccount: account,
                     native.kSecReturnRef: True, native.kSecUseAuthenticationUI: native.kSecUseAuthenticationUIFail}
        status, item = native.SecItemCopyMatching(ref_query, None)
        if status:
            raise RuntimeError('synthetic reference unavailable')
        first = snapshot_access(native, item)
        report['new_item_unrestricted'] = all(row['applications'] is None and row['selector'] == 0 for row in first)
        report['fresh_backend_read'] = NativeASRKeychain(native, allow_interaction=False).get_password(service, account) == 'synthetic-first'
        backend.set_password(service, account, 'synthetic-updated')
        report['update_roundtrip'] = NativeASRKeychain(native, allow_interaction=False).get_password(service, account) == 'synthetic-updated'
        report['update_preserves_acl'] = snapshot_access(native, item) == first
        status, restricted = native.SecAccessCreate('synthetic restricted previous layout', None, None)
        if status or native.SecKeychainItemSetAccess(item, restricted):
            raise RuntimeError('synthetic restricted layout unavailable')
        before = snapshot_access(native, item)
        report['previous_application_restriction_present'] = any(row['applications'] is not None for row in before)
        report['migration_changed_acl'] = configure_item_access(native, item)
        opened = snapshot_access(native, item)
        report['migration_no_signature_dependency'] = all(row['applications'] is None and row['selector'] == 0 for row in opened)
        restore_access(native, item, before)
        report['restore_roundtrip'] = snapshot_access(native, item) == before
        report['migration_keeps_original_value'] = backend.get_password(service, account) == 'synthetic-updated'
        report['ok'] = all(value for key, value in report.items() if key not in ('ok', 'production_credentials_accessed', 'password_dialogs_allowed'))
    except Exception as exc:
        report['error_type'] = type(exc).__name__
        status = getattr(exc, 'status', None)
        if type(status) is int:
            report['status'] = status
    finally:
        try:
            backend.delete_password(service, account)
            report['synthetic_cleanup'] = True
        except Exception:
            report['synthetic_cleanup'] = False
            report['ok'] = False
        native.SecKeychainSetUserInteractionAllowed(True)
    return report


if __name__ == '__main__':
    result = run()
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(0 if result['ok'] else 1)
