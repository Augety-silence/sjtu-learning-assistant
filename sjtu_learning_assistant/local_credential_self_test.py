"""真实配置只读检查：封禁钥匙串后仍能读取本机配置，仅输出状态和计数。"""
from pathlib import Path
import argparse
import json
import os

def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    from . import native_asr_keychain
    def forbidden(*args, **kwargs):
        raise RuntimeError('system_keychain_disabled_for_verification')
    native_asr_keychain.NativeASRKeychain.__init__ = forbidden
    from .unified_keychain import unified_backend
    from .local_settings import SettingsStore
    report = dict(ok=False, system_keychain_calls_allowed=False, password_dialogs_allowed=False)
    try:
        backend = unified_backend()
        status = backend.initialize(retry=True, migrate_interactively=False, interactive=False)
        settings = SettingsStore().load()
        report.update(state=status['state'], storage=backend.native.backend_kind,
            stored_entry_count=len(backend.document['entries']), ai_enabled=settings.ai_enabled,
            reply_language=settings.ai_reply_language)
        report['ok'] = status['state'] == 'ready' and backend.native.uses_local_store
    except Exception:
        report['error'] = 'local_configuration_read_failed'
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(report, stream, ensure_ascii=False)
    return 0 if report['ok'] else 1
