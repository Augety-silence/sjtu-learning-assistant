"""旧应用配置一次迁移；读取受阻时保留原值，完成后只使用本机文件。"""
from __future__ import annotations

from contextlib import contextmanager
import json

from .unified_keychain import (
    ACCOUNT, SERVICE, LEGACY_SERVICES, MCP_SERVICE, CAMPUS_SESSION_SERVICE,
    SCHOOL_MODEL_SERVICE, GOOGLE_CALENDAR_SERVICE, OUTLOOK_CALENDAR_SERVICE,
    credential_id, decode_document, empty_document,
)

MIGRATION_SERVICE = 'SJTU Learning Assistant - Credential Migration'
MIGRATION_ACCOUNT = 'keychain-to-local-v1'
MIGRATION_KEY = (MIGRATION_SERVICE, MIGRATION_ACCOUNT)
DOCUMENT_KEY = (SERVICE, ACCOUNT)
APPLICATION_SERVICES = (*LEGACY_SERVICES, MCP_SERVICE, CAMPUS_SESSION_SERVICE,
                        SCHOOL_MODEL_SERVICE, GOOGLE_CALENDAR_SERVICE, OUTLOOK_CALENDAR_SERVICE)
AUTHORIZATION_STATUSES = {-25293, -25308, -128}


class MigrationError(RuntimeError):
    def __init__(self, state='source_unavailable', status=None):
        self.state, self.status = state, status
        super().__init__('旧配置迁移未完成；原凭据和现有本机配置均已保留。')


def _validated(raw):
    try:
        document = decode_document(raw)
    except Exception:
        raise MigrationError('invalid_source') from None
    if (any(row['service'] not in APPLICATION_SERVICES for row in document['entries'].values())
            or set(document['entries']) & set(document['deleted'])):
        raise MigrationError('invalid_source')
    return document


def _receipt(raw):
    if raw is None:
        return None
    try:
        value = json.loads(raw)
        if (type(value) is not dict or value.get('version') != 1
                or value.get('state') not in {'complete', 'authorization_required', 'source_unavailable', 'conflict', 'invalid_source'}):
            raise ValueError()
        pending = value.get('pending_entry_count', 0)
        if ((pending is not None and (type(pending) is not int or not 0 <= pending <= 100_000))
                or type(value.get('unified_source_checked', False)) is not bool):
            raise ValueError()
        for name in ('known_pending_entry_count', 'pending_service_count'):
            if name in value and (type(value[name]) is not int or not 0 <= value[name] <= 100_000):
                raise ValueError()
        if ('pending_entry_count_known' in value
                and (type(value['pending_entry_count_known']) is not bool
                     or value['pending_entry_count_known'] != (pending is not None))):
            raise ValueError()
        return value
    except Exception:
        raise MigrationError('invalid_local_state') from None


def migration_status(store=None):
    """只读取本机迁移记录，状态查询不会访问系统钥匙串。"""
    if store is None:
        from .local_credential_store import LocalCredentialStore
        store = LocalCredentialStore()
    try:
        receipt = _receipt(store.get_password(*MIGRATION_KEY))
        if receipt is None:
            return dict(state='not_started', completed=False)
        if receipt['state'] == 'complete':
            raw = store.get_password(*DOCUMENT_KEY)
            if raw is None:
                raise MigrationError('invalid_local_state')
            document = _validated(raw)
            return dict(state='complete', completed=True, stored_entry_count=len(document['entries']))
        raw = store.get_password(*DOCUMENT_KEY)
        if receipt.get('unified_source_checked') and raw is None:
            raise MigrationError('invalid_local_state')
        document = _validated(raw)
        return dict(state=receipt['state'], completed=False, system_status=receipt.get('system_status'),
                    pending_entry_count=receipt.get('pending_entry_count', 0),
                    # 旧版只记录失败请求数，不能据此确认实际待迁移账户数。
                    pending_entry_count_known=receipt.get('pending_entry_count_known', False),
                    known_pending_entry_count=receipt.get('known_pending_entry_count'),
                    pending_service_count=receipt.get('pending_service_count'),
                    stored_entry_count=len(document['entries']))
    except Exception:
        return dict(state='invalid_local_state', completed=False)


class NativeCredentialReader:
    """不改 ACL；只有显式迁移允许一个凭据读取请求申请系统授权。"""
    def __init__(self, security=None):
        if security is None:
            import Security
            security = Security
        self.security = security
        self.interactive_query_used = False
        self.failures = []
        self.unified_source_checked = False

    @contextmanager
    def _interaction(self, allowed):
        native = self.security
        getter = getattr(native, 'SecKeychainGetUserInteractionAllowed', None)
        previous = False
        if getter is not None:
            status, previous = getter(None)
            if status:
                raise MigrationError(status=status)
        status = native.SecKeychainSetUserInteractionAllowed(allowed)
        if status:
            raise MigrationError(status=status)
        try:
            yield
        finally:
            native.SecKeychainSetUserInteractionAllowed(previous)

    def _query(self, query, interactive=False):
        native = self.security
        if not interactive:
            query[native.kSecUseAuthenticationUI] = native.kSecUseAuthenticationUIFail
        with self._interaction(interactive):
            status, result = native.SecItemCopyMatching(query, None)
        if status == -25300:
            return None
        if status:
            raise MigrationError('authorization_required' if status in AUTHORIZATION_STATUSES else 'source_unavailable', status)
        return result

    def _read_query(self, query, allow_once):
        # 可直接读取的条目不消耗授权机会；仅真正受阻的请求申请一次授权。
        try:
            return self._query(dict(query))
        except MigrationError as error:
            if (error.state != 'authorization_required' or not allow_once
                    or self.interactive_query_used):
                raise
            self.interactive_query_used = True
            return self._query(dict(query), interactive=True)

    def _read(self, service, account, allow_once):
        native = self.security
        query = {native.kSecClass: native.kSecClassGenericPassword,
                 native.kSecAttrService: service, native.kSecAttrAccount: account,
                 native.kSecReturnData: True, native.kSecMatchLimit: native.kSecMatchLimitOne}
        result = self._read_query(query, allow_once)
        try:
            return None if result is None else bytes(result).decode('utf-8')
        except (ValueError, TypeError):
            raise MigrationError('invalid_source') from None

    def read_source(self, *, allow_one_time_read=False, existing_document=None, resume_unified=False):
        self.failures = []
        self.pending_entry_count = 0
        self.pending_service_count = 0
        existing_document = existing_document or empty_document()
        if resume_unified:
            document = empty_document()
            document['legacy_scanned'] = list(existing_document['legacy_scanned'])
        else:
            raw = self._read(SERVICE, ACCOUNT, allow_one_time_read)
            document = _validated(raw)
        self.unified_source_checked = True
        # 统一条目是已迁移配置的来源；仅补齐尚未扫描的旧服务。
        services = tuple(s for s in APPLICATION_SERVICES if s not in document['legacy_scanned'])
        native = self.security
        for service in services:
            failed = False
            try:
                rows = self._read_query({native.kSecClass: native.kSecClassGenericPassword,
                                        native.kSecAttrService: service, native.kSecReturnAttributes: True,
                                        native.kSecMatchLimit: native.kSecMatchLimitAll}, allow_one_time_read)
            except MigrationError as error:
                self.failures.append(error)
                self.pending_service_count += 1
                continue
            for row in rows or []:
                account = row.get(native.kSecAttrAccount)
                if not isinstance(account, str):
                    raise MigrationError('invalid_source')
                # Security.framework 的 NSString 由 PyObjC 返回为 str 子类。
                # 在原生边界转成普通字符串，保持后续标识和持久化格式一致。
                account = str(account)
                identity = credential_id(service, account)
                if (identity in document['entries'] or identity in document['deleted']
                        or identity in existing_document['entries'] or identity in existing_document['deleted']):
                    continue
                try:
                    value = self._read(service, account, allow_one_time_read)
                    if value is None:
                        raise MigrationError('source_unavailable')
                except MigrationError as error:
                    failed = True
                    self.failures.append(error)
                    self.pending_entry_count += 1
                    continue
                document['entries'][identity] = dict(service=service, account=account, value=value)
            if not failed and service in LEGACY_SERVICES and service not in document['legacy_scanned']:
                document['legacy_scanned'].append(service)
        _validated(json.dumps(document))
        return document


def _merge(source, target):
    merged = empty_document()
    merged['entries'] = dict(target['entries'])
    merged['deleted'] = list(target['deleted'])
    suppressed = 0
    for identity, row in source['entries'].items():
        if identity in target['deleted']:
            suppressed += 1
            continue
        if identity in merged['entries'] and merged['entries'][identity] != row:
            raise MigrationError('conflict')
        merged['entries'][identity] = row
    for identity in source['deleted']:
        if identity in target['entries']:
            raise MigrationError('conflict')
        if identity not in merged['deleted']:
            merged['deleted'].append(identity)
    merged['legacy_scanned'] = list(dict.fromkeys((*target['legacy_scanned'], *source['legacy_scanned'])))
    _validated(json.dumps(merged))
    return merged, suppressed


def _commit(store, expected, updates):
    # 普通 UnifiedKeychain 更新先持有此锁再读文档；迁移遵守同一锁顺序。
    # 仅校验提交期间持锁，系统读取或授权不阻塞普通配置更新。
    from .unified_keychain import UnifiedKeychain
    writer = UnifiedKeychain(store, lock_path=store.directory.parent / 'unified-credentials.lock')
    with writer._write_lock():
        return store.compare_and_set_passwords(expected, updates)


def migrate_credentials(*, store=None, reader_factory=None, check_only=False, allow_one_time_read=False):
    if store is None:
        from .local_credential_store import LocalCredentialStore
        store = LocalCredentialStore()
    report = dict(ok=False, state='not_started', check_only=check_only,
                  password_dialogs_allowed=allow_one_time_read,
                  original_keychain_preserved=True, storage='encrypted_local_file')
    raw_local = raw_receipt = None
    can_record_failure = False
    try:
        raw_local = store.get_password(*DOCUMENT_KEY)
        raw_receipt = store.get_password(*MIGRATION_KEY)
        target = _validated(raw_local)
        receipt = _receipt(raw_receipt)
        if receipt and receipt.get('unified_source_checked') and raw_local is None:
            raise MigrationError('invalid_local_state')
        if receipt and receipt['state'] == 'complete':
            if raw_local is None:
                raise MigrationError('invalid_local_state')
            report.update(ok=True, state='complete', stored_entry_count=len(target['entries']),
                          already_migrated=True, system_keychain_accessed=False,
                          verified_original_values=True)
            return report
        can_record_failure = True
        reader = (reader_factory or NativeCredentialReader)()
        source = reader.read_source(allow_one_time_read=allow_one_time_read, existing_document=target,
                                    resume_unified=bool(receipt and receipt.get('unified_source_checked')))
        source = _validated(json.dumps(source))
        merged, suppressed = _merge(source, target)
        failures = getattr(reader, 'failures', [])
        pending_error = next((error for error in failures if error.state == 'authorization_required'),
                             failures[0] if failures else None)
        state = pending_error.state if pending_error else 'complete'
        status = pending_error.status if pending_error else None
        known_pending = getattr(reader, 'pending_entry_count', len(failures))
        pending_services = getattr(reader, 'pending_service_count', 0)
        counts = dict(pending_entry_count=None if pending_services else known_pending,
                      known_pending_entry_count=known_pending, pending_service_count=pending_services,
                      pending_entry_count_known=not bool(pending_services))
        report.update(system_keychain_accessed=True, source_entry_count=len(source['entries']),
                      stored_entry_count=len(merged['entries']), preserved_local_deletions=suppressed,
                      **counts)
        if check_only:
            report.update(ok=not failures, state=state if failures else 'ready_to_migrate')
            if type(status) is int:
                report['system_status'] = status
            return report
        complete = json.dumps(dict(version=1, state=state, source_entry_count=len(source['entries']),
                                   **counts, system_status=status,
                                   unified_source_checked=getattr(reader, 'unified_source_checked', False)))
        expected = {DOCUMENT_KEY: raw_local, MIGRATION_KEY: raw_receipt}
        updates = {DOCUMENT_KEY: json.dumps(merged, ensure_ascii=False), MIGRATION_KEY: complete}
        if not _commit(store, expected, updates):
            raise MigrationError('conflict')
        actual = _validated(store.get_password(*DOCUMENT_KEY))
        if actual != merged:
            raise MigrationError('verification_failed')
        report.update(ok=not failures, state=state, verified_original_values=True, already_migrated=False,
                      partial_migration=bool(failures))
        if failures:
            report['error'] = '可读取的旧配置已保存；其余原凭据保留，可重试迁移或重新配置对应连接。'
            if type(status) is int:
                report['system_status'] = status
    except Exception as error:
        state = error.state if isinstance(error, MigrationError) else 'source_unavailable'
        report.update(state=state, error='旧配置迁移未完成；原凭据和现有本机配置均已保留。')
        status = getattr(error, 'status', None)
        if type(status) is int:
            report['system_status'] = status
        if state == 'conflict':
            report['conflict'] = True
        # 失败状态与完成记录分开，检查模式不写文件；并发成功不会被失败覆盖。
        if can_record_failure and not check_only and state in {'authorization_required', 'source_unavailable', 'conflict', 'invalid_source'}:
            pending = json.dumps(dict(version=1, state=state, system_status=status))
            try:
                _commit(store, {DOCUMENT_KEY: raw_local, MIGRATION_KEY: raw_receipt}, {MIGRATION_KEY: pending})
            except Exception:
                pass
    return report


def main(argv=None):
    """桌面应用与独立脚本共用的迁移入口；输出只有状态和计数。"""
    import argparse
    import os
    from pathlib import Path
    import sys
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='只读检查，不写入配置')
    parser.add_argument('--status', action='store_true', help='只读取本机迁移记录，不访问钥匙串')
    parser.add_argument('--allow-one-time-keychain-read', action='store_true', help='明确允许一次系统读取授权；完成后不再请求')
    parser.add_argument('--output', type=Path, help='写入尚不存在的绝对路径，仅含状态与计数')
    args = parser.parse_args(argv)
    if args.status and (args.check or args.allow_one_time_keychain_read):
        parser.error('--status 不能与迁移或授权参数同时使用')
    if args.output and (not args.output.is_absolute() or not args.output.parent.is_dir() or args.output.exists()):
        parser.error('输出须为尚不存在且父目录存在的绝对路径')
    if getattr(sys, 'frozen', False) and not args.output:
        parser.error('打包应用迁移模式必须指定 --output')
    if args.status:
        report = migration_status()
        report.update(ok=report['state'] != 'invalid_local_state', system_keychain_accessed=False)
    else:
        report = migrate_credentials(check_only=args.check, allow_one_time_read=args.allow_one_time_keychain_read)
    if args.output:
        fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(report, stream, ensure_ascii=False)
    if sys.stdout is not None:
        print(json.dumps(report, ensure_ascii=False))
    return 0 if report['ok'] else 1
