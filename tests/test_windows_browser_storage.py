"""WebView2 的真实目录检查、故障恢复与会话保留回归。"""
from pathlib import Path

import pytest

from sjtu_learning_assistant import windows_browser_storage as storage


def test_empty_root_creates_and_reads_webview_profile_without_leaving_probe(tmp_path):
    result = storage.prepare_browser_storage(tmp_path / 'support')
    assert result.source == 'preferred' and not result.recovered
    assert result.path == tmp_path / 'support/webview'
    assert (result.path / 'EBWebView').is_dir()
    assert not list(result.path.rglob('.sjtu-write-check-*'))


def test_existing_profile_and_history_are_not_changed(tmp_path):
    directory = tmp_path / 'support/webview/EBWebView/Default'
    directory.mkdir(parents=True)
    history = directory / 'History'
    history.write_bytes(b'synthetic-existing-history')
    storage.prepare_browser_storage(tmp_path / 'support')
    assert history.read_bytes() == b'synthetic-existing-history'
    assert tuple(path.name for path in directory.iterdir()) == ('History',)


@pytest.mark.parametrize('bad_child', ('webview', 'webview/EBWebView', 'webview/EBWebView/Default'))
def test_invalid_legacy_directory_uses_current_user_fallback_and_keeps_original(tmp_path, monkeypatch, bad_child):
    root = tmp_path / 'support'
    bad = root / bad_child
    bad.parent.mkdir(parents=True)
    bad.write_bytes(b'preserved-original')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'current-user'))
    result = storage.prepare_browser_storage(root)
    assert result.source == 'local_app_data' and result.recovered
    assert result.path.is_relative_to(tmp_path / 'current-user')
    assert bad.read_bytes() == b'preserved-original'


def test_old_child_permission_failure_recovers_and_clears_only_probe(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'current-user'))
    root = tmp_path / 'support'
    original = storage._write_probe
    def probe(path):
        if path == root / 'webview/EBWebView':
            raise PermissionError('synthetic-private-path')
        original(path)
    monkeypatch.setattr(storage, '_write_probe', probe)
    result = storage.prepare_browser_storage(root)
    assert result.recovered
    assert not list(root.rglob('.sjtu-write-check-*'))


def test_unsafe_link_cannot_redirect_browser_data(tmp_path, monkeypatch):
    root = tmp_path / 'support'
    root.mkdir()
    unrelated = tmp_path / 'unrelated'
    unrelated.mkdir()
    (root / 'webview').symlink_to(unrelated, target_is_directory=True)
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'current-user'))
    result = storage.prepare_browser_storage(root)
    assert result.recovered
    assert not tuple(unrelated.iterdir())


def test_missing_local_app_data_falls_back_to_private_temp(tmp_path, monkeypatch):
    root = tmp_path / 'support'
    root.mkdir()
    (root / 'webview').write_text('occupied')
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    monkeypatch.setattr(storage.tempfile, 'gettempdir', lambda: str(tmp_path / 'private-temp'))
    assert storage.prepare_browser_storage(root).source == 'temporary'


def test_campus_profiles_and_roots_never_share_fallback_storage(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'current-user'))
    preferred = tmp_path / 'occupied'
    preferred.write_text('original')
    results = [storage.prepare_browser_storage(tmp_path / root, purpose='campus', profile=profile, preferred=preferred)
        for root, profile in (('one', 'default'), ('one', 'secondary'), ('two', 'default'))]
    assert len({result.path for result in results}) == 3
    assert storage.prepare_browser_storage(tmp_path / 'one', purpose='campus', preferred=preferred).path == results[0].path


def test_all_directories_fail_with_actionable_redacted_error(tmp_path, monkeypatch):
    def fail(path): raise PermissionError('synthetic-username/private-location')
    monkeypatch.setattr(storage, '_probe_directory', fail)
    with pytest.raises(storage.BrowserStorageError) as error:
        storage.prepare_browser_storage(tmp_path)
    assert 'synthetic-username' not in str(error.value)
    assert '学习资料和配置已保留' in str(error.value)


@pytest.mark.parametrize('purpose,profile', (('other', 'default'), ('desktop', '../other')))
def test_unknown_browser_target_is_rejected_without_writing(tmp_path, purpose, profile):
    with pytest.raises(storage.BrowserStorageError):
        storage.prepare_browser_storage(tmp_path, purpose=purpose, profile=profile)
    assert not tuple(tmp_path.iterdir())



def test_desktop_uses_verified_fallback_without_changing_support_root(tmp_path, monkeypatch):
    import desktop_app
    from types import SimpleNamespace
    from unittest.mock import Mock
    root = tmp_path / 'support'
    backup = tmp_path / 'verified-browser'
    prepare = Mock(return_value=storage.BrowserStorage(backup, 'local_app_data', True))
    monkeypatch.setattr(storage, 'prepare_browser_storage', prepare)
    monkeypatch.setattr(desktop_app, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setattr(desktop_app, 'APP_SUPPORT_DIR', root)
    assert desktop_app._prepare_desktop_browser_storage() == backup
    prepare.assert_called_once_with(root, purpose='desktop', preferred=root / 'webview')
    assert desktop_app.APP_SUPPORT_DIR == root


def test_desktop_storage_failure_occurs_before_gui_and_background_services(tmp_path, monkeypatch):
    import desktop_app
    import sys
    from types import SimpleNamespace
    from unittest.mock import Mock
    webview = SimpleNamespace(create_window=Mock(), start=Mock())
    monkeypatch.setitem(sys.modules, 'webview', webview)
    monkeypatch.setattr(desktop_app, '_configure_desktop_logging', Mock())
    monkeypatch.setattr(desktop_app, 'STATIC_INDEX', SimpleNamespace(is_file=lambda: True))
    monkeypatch.setattr(desktop_app, '_prepare_desktop_browser_storage', Mock(side_effect=storage.BrowserStorageError()))
    report, engine = Mock(), Mock()
    monkeypatch.setattr(desktop_app, '_report_startup_error', report)
    monkeypatch.setattr(desktop_app, 'create_database_engine', engine)
    assert desktop_app.run_desktop_app() == 2
    engine.assert_not_called()
    webview.create_window.assert_not_called()
    webview.start.assert_not_called()
    assert '浏览器数据目录暂不可写' in report.call_args.args[0]
