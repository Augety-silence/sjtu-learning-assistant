"""Windows下载交接的真实字节、恢复、取消与只定位文件边界。"""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
import pytest

from desktop_app import DesktopBridge
from sjtu_learning_assistant.automatic_update import AutomaticUpdater
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.update_discovery import UpdateDiscovery
from sjtu_learning_assistant.update_service import DownloadPlan, ReleaseMetadata, UpdateCheck, UpdateService, UpdateServiceError
from sjtu_learning_assistant.windows_update_delivery import setup_name, verify_setup, windows_desktop_directory


@pytest.fixture
def delivery(tmp_path):
    body = bytearray(256)
    body[:2] = b'MZ'
    body[60:64] = (64).to_bytes(4, 'little')
    body[64:68] = b'PE\0\0'
    body = bytes(body)
    page = 'https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v2.1.7'
    name = setup_name('2.1.7')
    url = page.replace('/tag/', '/download/') + '/' + name
    plan = DownloadPlan('2.1.7', name, url, len(body), hashlib.sha256(body).hexdigest(), None, page)
    desktop = tmp_path / 'OneDrive 中文用户' / '桌面'
    desktop.mkdir(parents=True)
    request = Mock(side_effect=lambda _: httpx.Response(200, content=body))
    service = UpdateService('2.1.6', transport=httpx.MockTransport(request))
    shutdown = Mock()
    with patch('sjtu_learning_assistant.automatic_update.sys.platform', 'win32'):
        updater = AutomaticUpdater(service, tmp_path / 'updates', tmp_path / 'installed', shutdown,
                                   desktop_provider=lambda: desktop)
    return SimpleNamespace(body=body, plan=plan, desktop=desktop, updater=updater, request=request, shutdown=shutdown)


def finish(d):
    d.updater.start(d.plan)
    d.updater.thread.join(5)
    assert not d.updater.thread.is_alive()
    return d.updater.status()


def test_download_to_redirected_desktop_never_runs_installer_or_shuts_down(delivery):
    d = delivery
    with patch('sjtu_learning_assistant.update_installer.prepare_package') as prepare, \
         patch('sjtu_learning_assistant.automatic_update.subprocess.Popen') as launch:
        status = finish(d)
    assert status['phase'] == 'ready_to_install'
    assert status['delivery_mode'] == 'windows_manual'
    assert Path(status['package_path']) == d.desktop / d.plan.asset_name
    assert Path(status['package_path']).read_bytes() == d.body
    assert d.updater.ready_package().name == d.plan.asset_name
    assert not list(d.updater.root.glob('job-*'))
    prepare.assert_not_called()
    launch.assert_not_called()
    d.shutdown.assert_not_called()
    if os.name == 'nt':
        assert 'ZoneId=3' in Path(status['package_path'] + ':Zone.Identifier').read_text(encoding='utf-8')


def test_ready_download_is_reused_and_survives_restart(delivery):
    d = delivery
    state = finish(d)
    assert d.updater.start(d.plan) == state
    with patch('sjtu_learning_assistant.automatic_update.sys.platform', 'win32'):
        restored = AutomaticUpdater(d.updater.service, d.updater.root, d.updater.target, d.shutdown,
                                    desktop_provider=lambda: d.desktop)
    assert restored.status() == state
    assert restored.start(d.plan) == state
    assert d.request.call_count == 1


@pytest.mark.parametrize('change', ['remove', 'modify', 'symlink'])
def test_ready_package_change_is_rejected_before_reveal(delivery, change):
    d = delivery
    finish(d)
    path = d.updater.ready_package()
    if change == 'modify':
        path.write_bytes(b'x' * len(d.body))
    else:
        path.unlink()
        if change == 'symlink':
            source = d.desktop / 'other.exe'
            source.write_bytes(d.body)
            try:
                path.symlink_to(source)
            except OSError:
                pytest.skip('当前Windows未开放符号链接权限')
    assert d.updater.status()['phase'] == 'failed'
    with pytest.raises(UpdateServiceError):
        d.updater.ready_package()


@pytest.mark.parametrize('damaged', [{'sha256': None}, {'total': '256'}, {'package_path': []}, {'version': '../bad'}])
def test_invalid_ready_cache_never_blocks_startup(delivery, damaged):
    d = delivery
    state = finish(d)
    state.update(damaged)
    d.updater.state_path.write_text(json.dumps(state), encoding='utf-8')
    with patch('sjtu_learning_assistant.automatic_update.sys.platform', 'win32'):
        restored = AutomaticUpdater(d.updater.service, d.updater.root, d.updater.target, d.shutdown,
                                    desktop_provider=lambda: d.desktop)
    assert restored.status()['phase'] in {'idle', 'failed'}
    assert (d.desktop / d.plan.asset_name).read_bytes() == d.body


def test_existing_desktop_user_file_is_not_overwritten(delivery):
    d = delivery
    path = d.desktop / d.plan.asset_name
    path.write_bytes(b'user file')
    assert finish(d)['phase'] == 'failed'
    assert path.read_bytes() == b'user file'
    assert not list(d.desktop.glob('.sjtu-update-*'))


@pytest.mark.parametrize('variant', ['zip', 'wrong_name', 'missing_digest'])
def test_unsupported_plan_cannot_start_download(delivery, variant):
    d = delivery
    changes = {'asset_name': 'Portable.zip'} if variant == 'zip' else \
        {'asset_name': 'Other-Setup.exe'} if variant == 'wrong_name' else {'sha256': None}
    with pytest.raises(UpdateServiceError):
        d.updater.start(replace(d.plan, **changes))
    d.request.assert_not_called()
    d.shutdown.assert_not_called()


def test_cancel_during_download_does_not_publish_setup(delivery):
    d = delivery
    entered, release = threading.Event(), threading.Event()
    def response(_):
        entered.set()
        assert release.wait(5)
        return httpx.Response(200, content=d.body)
    d.request.side_effect = response
    d.updater.start(d.plan)
    try:
        assert entered.wait(5)
        d.updater.cancel()
    finally:
        release.set()
        d.updater.thread.join(5)
    assert d.updater.status()['phase'] == 'cancelled'
    assert not list(d.desktop.iterdir())
    assert not list(d.updater.root.glob('job-*'))


def test_unavailable_desktop_reports_failure_without_running_setup(delivery):
    d = delivery
    d.updater.desktop_provider = lambda: d.desktop / 'missing'
    assert finish(d)['phase'] == 'failed'
    assert not list(d.desktop.iterdir())
    d.shutdown.assert_not_called()


@pytest.mark.parametrize('body', [b'PK' + b'x' * 254, b'MZ' + b'\0' * 254])
def test_matching_digest_does_not_make_non_pe_executable_valid(delivery, body):
    d = delivery
    package = d.desktop / 'candidate'
    package.write_bytes(body)
    with pytest.raises(UpdateServiceError):
        verify_setup(package, d.plan.version, len(body), hashlib.sha256(body).hexdigest())


def test_reveal_uses_only_verified_backend_path(delivery):
    d = delivery
    finish(d)
    runner = Mock(return_value=SimpleNamespace(returncode=0))
    service = SimpleNamespace(automatic_updater=d.updater)
    bridge = DesktopBridge(service, command_runner=runner)
    with patch('sjtu_learning_assistant.dashboard_service.sys.platform', 'win32'):
        result = bridge.invoke('update_reveal', {})
    assert result['ok'] and result['data']['status'] == 'revealed'
    assert runner.call_args.args[0] == ['explorer.exe', '/select,', str(d.updater.ready_package())]
    runner.reset_mock()
    assert not bridge.invoke('update_reveal', {'path': 'other.exe'})['ok']
    runner.assert_not_called()
    runner.side_effect = OSError('private details')
    result = bridge.invoke('update_reveal', {})
    assert not result['ok'] and 'private details' not in json.dumps(result)
    assert d.updater.status()['phase'] == 'ready_to_install'


def test_windows_discovery_and_download_use_setup_while_mac_keeps_automatic(delivery):
    d = delivery
    release = ReleaseMetadata(d.plan.version, 'v2.1.7', d.plan.release_page_url, None, '', False, ())
    check = UpdateCheck('2.1.6', '2.1.7', True, release, d.plan)
    service = SimpleNamespace(current_version='2.1.6', check=Mock(return_value=check))
    dashboard = object.__new__(DashboardService)
    dashboard._client_lock = threading.RLock()
    dashboard._closed = False
    dashboard.update_service = service
    dashboard.automatic_updater = Mock()
    with patch('sjtu_learning_assistant.dashboard_service.sys.platform', 'win32'):
        result = dashboard.update_discover()
        assert result['delivery_mode'] == 'windows_manual'
        assert result['download_available'] and not result['automatic_install']
        service.check.assert_called_once_with(prefer_portable=False)
        dashboard.automatic_updater.start.assert_not_called()
        dashboard.update_check()
        dashboard.automatic_updater.start.assert_called_once_with(d.plan)
        dashboard.automatic_updater.start.reset_mock()
        service.check.return_value = replace(check, download_plan=replace(d.plan, asset_name='Portable.zip'))
        result = dashboard.update_check()
        assert not result['download_available']
        assert result['installation']['phase'] == 'failed'
        dashboard.automatic_updater.start.assert_not_called()
    with patch('sjtu_learning_assistant.dashboard_service.sys.platform', 'darwin'):
        payload = {'download_plan': {'asset_name': 'release.zip'}}
        dashboard._update_delivery(payload)
        assert payload['automatic_install'] and payload['download_available']


@pytest.mark.skipif(os.name != 'nt', reason='Windows真实KnownFolder路径验收')
def test_native_windows_desktop_lookup_is_an_existing_absolute_directory():
    desktop = windows_desktop_directory()
    assert desktop.is_absolute() and desktop.is_dir()
