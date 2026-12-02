"""检查、迁移或恢复本应用钥匙串 ACL，不读取或输出密码和令牌。"""
from __future__ import annotations

import argparse
import json
import os
import stat
import tempfile
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant.local_credential_access import (
    LocalCredentialAccessError, application_services, configure_item_access,
    restore_access, snapshot_access,
)


def write_backup(path, data, *, initial=False):
    def write_fd(fd):
        with os.fdopen(fd, 'w') as output:
            json.dump(data, output, ensure_ascii=False, indent=2)
            output.flush()
            os.fsync(output.fileno())
    if initial:
        fd = os.open(path, os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0) | os.O_CREAT | os.O_EXCL, 0o600)
        write_fd(fd)
        return
    previous = path.lstat()
    if not stat.S_ISREG(previous.st_mode):
        raise LocalCredentialAccessError()
    fd, name = tempfile.mkstemp(prefix=path.name + '.tmp-', dir=path.parent)
    temporary = Path(name)
    try:
        write_fd(fd)
        current = path.lstat()
        if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino) != (previous.st_dev, previous.st_ino):
            raise LocalCredentialAccessError()
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def metadata_items(native, service):
    query = {native.kSecClass: native.kSecClassGenericPassword,
             native.kSecAttrService: service, native.kSecReturnAttributes: True,
             native.kSecReturnRef: True, native.kSecMatchLimit: native.kSecMatchLimitAll,
             native.kSecUseAuthenticationUI: native.kSecUseAuthenticationUIFail}
    status, rows = native.SecItemCopyMatching(query, None)
    if status == -25300:
        return []
    if status:
        raise LocalCredentialAccessError(status)
    return rows or []


def run(action, native, backup=None):
    report = dict(ok=False, scope='app-credentials-only', items=0, changed=0,
                  already_open=0, data_read=False, password_dialogs_allowed=False)
    native.SecKeychainSetUserInteractionAllowed(False)
    try:
        if action == 'restore':
            data = json.loads(backup.read_text())
            if data.get('version') != 1 or data.get('scope') != report['scope']:
                raise LocalCredentialAccessError()
            for row in data['items']:
                if row['service'] not in application_services():
                    raise LocalCredentialAccessError()
                if not row.get('applied'):
                    continue
                items = metadata_items(native, row['service'])
                item = next((item for item in items if str(item[native.kSecAttrAccount]) == row['account']), None)
                if item is None:
                    raise LocalCredentialAccessError(-25300)
                restore_access(native, item[native.kSecValueRef], row['acl'])
                report['changed'] += 1
            report['items'] = len(data['items'])
        else:
            planned = []
            for service in application_services():
                for item in metadata_items(native, service):
                    ref = item[native.kSecValueRef]
                    acl = snapshot_access(native, ref)
                    planned.append((ref, dict(service=service, account=str(item[native.kSecAttrAccount]), acl=acl, applied=False)))
            report['items'] = len(planned)
            if action == 'apply':
                data = dict(version=1, scope=report['scope'], items=[row for ref, row in planned])
                write_backup(backup, data, initial=True)
            for ref, row in planned:
                restricted = any(part['applications'] is not None or part['selector'] for part in row['acl'])
                report['already_open'] += not restricted
                if action == 'apply' and restricted:
                    # 先记录可回退意图；即便变更后立即中断，也能恢复原 ACL。
                    row['applied'] = True
                    write_backup(backup, data)
                    report['changed'] += configure_item_access(native, ref)
                else:
                    report['restricted'] = report.get('restricted', 0) + restricted
        report['ok'] = True
    except Exception as exc:
        report['error'] = '本机凭据策略未完成；原凭据保留，未请求密码弹窗。'
        status = getattr(exc, 'status', None)
        if type(status) is int:
            report['status'] = status
    finally:
        native.SecKeychainSetUserInteractionAllowed(True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('inspect', 'apply', 'restore'))
    parser.add_argument('--backup', type=Path, help='本机私有 ACL 备份路径；不含凭据值')
    args = parser.parse_args()
    if sys.platform != 'darwin':
        raise SystemExit('仅用于 macOS；其他平台继续使用原系统凭据存储。')
    if args.action != 'inspect' and (args.backup is None or not args.backup.is_absolute() or not args.backup.parent.is_dir()):
        raise SystemExit('apply/restore 需要现有本机目录中的绝对备份路径。')
    import Security
    report = run(args.action, Security, args.backup)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
