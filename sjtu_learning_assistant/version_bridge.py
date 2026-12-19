"""给获授权历史源码提供同一凭据入口与独立版本配置，避免系统凭据授权。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

from keyring.backend import KeyringBackend
import keyring

from .local_credential_store import LocalCredentialStore, validated_local_root
from .unified_keychain import UnifiedKeychain
from .version_profiles import prepare_profile, version_line, write_json


class SharedLocalKeyring(KeyringBackend):
    priority = 1
    uses_local_store = True
    backend_kind = 'encrypted_local_file'

    def __init__(self, backend):
        self.backend = backend

    def get_password(self, service, username):
        return self.backend.get_password(service, username)

    def set_password(self, service, username, password):
        self.backend.set_password(service, username, password)

    def delete_password(self, service, username):
        self.backend.delete_password(service, username)

    def initialize(self, **kwargs):
        return self.backend.initialize(**kwargs)

    def status(self):
        return self.backend.status()


def project_local_settings(payload):
    from . import local_settings as settings
    result = settings.LocalSettings().to_dict()
    for name in settings.ALLOWED_KEYS & payload.keys():
        try:
            result.update(settings._validate_mapping({name: payload[name]}, partial=True))
        except settings.SettingsError:
            pass
    marker = payload.get(settings.ARCHIVE_LAYOUT_MARKER)
    if type(marker) is int and marker >= settings.ARCHIVE_LAYOUT_VERSION:
        result[settings.ARCHIVE_LAYOUT_MARKER] = marker
    return result


def bootstrap(version, root=None, *, migrate_legacy=True):
    import importlib
    from . import unified_keychain
    line = version_line(version)
    if root is None:
        from platformdirs import user_data_path
        root = os.environ.get('SJTU_VERSION_ROOT') or os.environ.get('SJTU_APP_SUPPORT_DIR')
        if root is None:
            root = user_data_path('SJTU Learning Assistant', appauthor=False) if sys.platform == 'win32' else Path.home() / 'Library/Application Support/SJTU Learning Assistant'
    root = validated_local_root(root)
    store = LocalCredentialStore(root)
    if migrate_legacy and sys.platform == 'darwin':
        from .credential_migration import migration_status, migrate_credentials
        if migration_status(store)['state'] == 'not_started':
            migrate_credentials(store=store, allow_one_time_read=False)
    backend = UnifiedKeychain(store, lock_path=root / 'unified-credentials.lock')
    backend.initialize(interactive=False)
    unified_keychain._default = backend
    keyring.set_keyring(SharedLocalKeyring(backend))
    # 老版本的状态探测也必须按本机实际可读配置判断。
    credentials = importlib.import_module('sjtu_learning_assistant.credential_store')
    credentials.keychain_item_exists = lambda service, account: backend.get_password(service, account) is not None
    credentials.credential_storage_name = lambda: '本机加密配置文件'
    database = importlib.import_module('sjtu_learning_assistant.database')
    profile_path = root / 'version-profiles' / line
    database.APP_SUPPORT_DIR = profile_path
    database.DEFAULT_SQLITE_PATH = profile_path / 'data/app.db'
    database.DEFAULT_DATABASE_URL = database.default_sqlite_url(database.DEFAULT_SQLITE_PATH)
    os.environ['SJTU_APP_SUPPORT_DIR'] = str(profile_path)
    os.environ['SJTU_VERSION_ROOT'] = str(root)
    os.environ['SJTU_DATABASE_URL'] = database.DEFAULT_DATABASE_URL
    importlib.import_module('sjtu_learning_assistant.local_settings')
    # 最早 1.0 使用 0016；其后开放 Alembic 的分支逐项识别本版本自带修订。
    migration_root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1])) / 'migrations/versions'
    revisions = {'0016'}
    if migration_root.exists():
        revisions.update(p.name.split('_', 1)[0] for p in migration_root.iterdir() if p.suffix == '.py')
    result = prepare_profile(root, version, supported_revisions=revisions, settings_projector=project_local_settings)
    result.update(backend=backend)
    return result


def runtime_entry():
    from . import __version__
    if getattr(sys, 'frozen', False) and sys.argv[1:2] == ['--background-sync']:
        root = os.environ.get('SJTU_VERSION_ROOT')
        if not root:
            active = os.environ.get('SJTU_APP_SUPPORT_DIR')
            if active:
                profile = Path(active)
                if profile.parent.name == 'version-profiles' and profile.name == version_line(__version__):
                    root = profile.parent.parent
        # 同步子进程没有继承主进程的 keyring 对象，须在导入应用前重新安装。
        # 沿用共享根；后台不触发旧系统凭据迁移或交互授权。
        bootstrap(__version__, root, migrate_legacy=False)
        return
    if sys.argv[1:2] == ['--credential-storage-check']:
        import argparse
        from .credential_diagnostic import credential_storage_report, default_shared_root
        parser = argparse.ArgumentParser()
        parser.add_argument('output', type=Path)
        parser.add_argument('--root', type=Path)
        args = parser.parse_args(sys.argv[2:])
        root = args.root if args.root is not None else default_shared_root()
        if not root.is_absolute() or not args.output.is_absolute() or args.output.exists():
            raise SystemExit(2)
        result = credential_storage_report(root)
        validated_local_root(args.output.parent).mkdir(parents=True, exist_ok=True)
        write_json(args.output, result)
        raise SystemExit(0)
    if sys.argv[1:2] in (['--version-profile-export'], ['--version-profile-import']):
        import argparse
        import getpass
        from .portable_profile import export_profile, import_profile
        parser = argparse.ArgumentParser()
        parser.add_argument('file', type=Path)
        parser.add_argument('--root', required=True, type=Path)
        parser.add_argument('--report', required=True, type=Path)
        args = parser.parse_args(sys.argv[2:])
        if not args.root.is_absolute() or not args.file.is_absolute() or not args.report.is_absolute() or args.report.exists():
            raise SystemExit(2)
        password = getpass.getpass('配置传输密码（至少 8 个字符）：')
        result = export_profile(args.root, args.file, password) if sys.argv[1] == '--version-profile-export' else import_profile(args.root, args.file, password)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.report, result)
        raise SystemExit(0)
    if sys.argv[1:2] == ['--version-compat-check']:
        import argparse
        parser = argparse.ArgumentParser()
        parser.add_argument('output', type=Path)
        parser.add_argument('--root', required=True, type=Path)
        parser.add_argument('--step', choices=('read', 'write', 'update', 'delete'), default='read')
        args = parser.parse_args(sys.argv[2:])
        if not args.root.is_absolute() or not args.output.is_absolute() or args.output.exists():
            raise SystemExit(2)
        result = bootstrap(__version__, args.root, migrate_legacy=False)
        backend = result['backend']
        service, account = 'SJTU Learning Assistant - AI Classification', 'version-compatibility-probe'
        if args.step == 'write':
            backend.set_password(service, account, 'synthetic-version-probe-initial')
        elif args.step == 'update':
            backend.set_password(service, account, 'synthetic-version-probe-updated')
        elif args.step == 'delete':
            backend.delete_password(service, account)
        value = backend.get_password(service, account)
        from .database import create_database_engine
        from .desktop_database import bootstrap_sqlite
        engine = create_database_engine()
        try:
            bootstrap_sqlite(engine)
        finally:
            engine.dispose()
        report = dict(version=__version__, line=result['line'], created=result['created'],
                      database_seed=result['database_seed'], probe_present=value is not None,
                      probe_is_updated=value == 'synthetic-version-probe-updated',
                      storage='encrypted_local_file', system_keychain_accessed=False,
                      original_profile_preserved=True)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.output, report)
        raise SystemExit(0)
    if getattr(sys, 'frozen', False) and not (sys.argv[1:] and sys.argv[1].startswith('--')):
        bootstrap(__version__)
