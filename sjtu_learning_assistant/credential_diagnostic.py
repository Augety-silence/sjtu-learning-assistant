"""冻结安装包的无密钥诊断；正式配置只读，自检只写独立临时目录。"""
from pathlib import Path
import platform
import sys
import tempfile

from . import __version__
from .credential_store import prepare_credential_write
from .local_credential_store import LocalCredentialStore, local_error
from .unified_keychain import MCP_SERVICE, SCHOOL_MODEL_SERVICE, UnifiedKeychain


def default_shared_root():
    import os
    from platformdirs import user_data_path
    configured = os.environ.get('SJTU_VERSION_ROOT') or os.environ.get('SJTU_APP_SUPPORT_DIR')
    if configured:
        return Path(configured)
    if sys.platform == 'win32':
        return user_data_path('SJTU Learning Assistant', appauthor=False)
    return Path.home() / 'Library/Application Support/SJTU Learning Assistant'


def _isolated_check():
    from .version_bridge import SharedLocalKeyring
    with tempfile.TemporaryDirectory(prefix='sjtu-credential-check-') as directory:
        local = LocalCredentialStore(Path(directory).resolve())
        backend = UnifiedKeychain(local, Path(directory) / 'unified.lock')
        wrapper = SharedLocalKeyring(backend)
        wrapper.set_password(MCP_SERVICE, 'diagnostic-existing', 'synthetic-existing')
        backend.blocked = True  # 模拟一次读取失败留下的缓存。
        prepare_credential_write(wrapper)
        wrapper.set_password(SCHOOL_MODEL_SERVICE, 'diagnostic-school', 'synthetic-school')
        fresh = UnifiedKeychain(LocalCredentialStore(Path(directory).resolve()))
        recovered = fresh.get_password(SCHOOL_MODEL_SERVICE, 'diagnostic-school') == 'synthetic-school'
        preserved = fresh.get_password(MCP_SERVICE, 'diagnostic-existing') == 'synthetic-existing'
        local.key_path.unlink()
        before = local.path.read_bytes()
        blocked = False
        try:
            fresh.initialize(retry=True)
            prepare_credential_write(SharedLocalKeyring(fresh))
            fresh.set_password(SCHOOL_MODEL_SERVICE, 'diagnostic-school', 'synthetic-replacement')
        except Exception:
            blocked = local.path.read_bytes() == before and not local.key_path.exists()
        return dict(explicit_retry=recovered, existing_entry_preserved=preserved,
                    missing_key_blocks_overwrite=blocked)


def credential_storage_report(root):
    result = dict(version=__version__, platform=sys.platform, architecture=platform.machine(),
                  frozen=bool(getattr(sys, 'frozen', False)), examined_store='frozen_shared_local',
                  production_read_only=True, system_keychain_accessed=False)
    try:
        local = LocalCredentialStore(root)
        result['files'] = dict(directory_present=local.directory.exists(),
                               credentials_present=local.path.exists(), key_present=local.key_path.exists())
        state = UnifiedKeychain(local).initialize(interactive=False)
        # 不输出迁移内容、账户、服务名、路径、配置值或异常正文。
        result['production'] = {name: state[name] for name in ('state', 'message', 'error_code') if name in state}
    except Exception as exc:
        error = local_error(exc)
        result['production'] = dict(state='locked', error_code=error.reason, message=str(error))
    try:
        result['isolated_self_test'] = _isolated_check()
    except Exception as exc:
        result['isolated_self_test'] = dict(passed=False, error_code=local_error(exc).reason)
    return result
