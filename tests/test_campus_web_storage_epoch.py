"""账户清除覆盖未打开业务与旧原生存储，元数据不含凭据。"""
import os
import stat
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant.campus_web import store_identifier
from sjtu_learning_assistant.campus_web_storage_epoch import NativeStorageEpoch


def test_clear_epoch_invalidates_inactive_and_legacy_stores_until_restored(tmp_path):
    account = {'epoch': 0}
    cache = SimpleNamespace(account_epoch=lambda: account['epoch'])
    contexts = [NativeStorageEpoch(tmp_path, store_identifier(tmp_path, 'default', context=site), cache)
                for site in (None, 'library_seat', 'transcribe')]
    for guard in contexts:
        assert not guard.needs_reset(0)
        assert guard.restored(0)
    account['epoch'] = 1
    assert all(guard.needs_reset(1) for guard in contexts)
    assert contexts[1].restored(1)
    assert not contexts[1].needs_reset(1)
    assert contexts[0].needs_reset(1) and contexts[2].needs_reset(1)
    assert all(guard.path.read_bytes() in (b'0', b'1') for guard in contexts)
    if os.name == 'posix':
        assert stat.S_IMODE(contexts[1].path.stat().st_mode) == 0o600
        assert stat.S_IMODE(contexts[1].path.parent.stat().st_mode) == 0o700


def test_clear_during_restore_cannot_acknowledge_old_epoch(tmp_path):
    cache = SimpleNamespace(account_epoch=lambda: 2)
    guard = NativeStorageEpoch(tmp_path, store_identifier(tmp_path, 'default', context='library_seat'), cache)
    assert not guard.restored(1)
    assert not guard.path.exists()
    assert guard.needs_reset(2)


def test_account_clear_does_not_invalidate_alternate_account_metadata(tmp_path):
    default = NativeStorageEpoch(tmp_path, store_identifier(tmp_path, 'default'), SimpleNamespace(account_epoch=lambda: 2))
    secondary = NativeStorageEpoch(tmp_path, store_identifier(tmp_path, 'secondary'), SimpleNamespace(account_epoch=lambda: 0))
    assert default.needs_reset(2) and not secondary.needs_reset(0)
    assert default.path != secondary.path


def test_metadata_link_never_reads_or_overwrites_target(tmp_path):
    guard = NativeStorageEpoch(tmp_path, store_identifier(tmp_path, 'default'), SimpleNamespace(account_epoch=lambda: 1))
    guard.path.parent.mkdir(mode=0o700)
    target = tmp_path / 'preserved-metadata'
    target.write_bytes(b'synthetic-private-content')
    guard.path.symlink_to(target)
    with pytest.raises((OSError, ValueError)):guard.needs_reset(1)
    with pytest.raises(ValueError):guard.restored(1)
    assert target.read_bytes() == b'synthetic-private-content'


def test_invalid_account_epoch_is_a_bounded_bootstrap_failure(tmp_path):
    guard = NativeStorageEpoch(tmp_path, store_identifier(tmp_path, 'default'), SimpleNamespace(account_epoch=lambda: -1))
    assert not guard.stable(0)
    with pytest.raises(ValueError):guard.account_epoch()
