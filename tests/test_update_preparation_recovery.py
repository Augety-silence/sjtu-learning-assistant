"""更新交接失败恢复原应用，已接受的取消不能继续安装。"""
from types import SimpleNamespace
from unittest.mock import Mock, patch
from pathlib import Path
import threading
import pytest

from sjtu_learning_assistant.update_shutdown import prepare_update_shutdown
from sjtu_learning_assistant.automatic_update import AutomaticUpdater, write_state


def service_for_test():
    store = Mock()
    store.load.return_value = SimpleNamespace(ai_enabled=True, recording_asr_paused=False)
    return SimpleNamespace(settings_store=store, _updating=False,
        _ai_task_lock=threading.Lock(), _ai_task_threads={}, _sync_lock=threading.Lock(),
        prepare_recording_asr_quit=Mock(return_value=True))


def test_preference_write_failure_clears_update_gate(tmp_path, monkeypatch):
    monkeypatch.setattr('sjtu_learning_assistant.update_shutdown.APP_SUPPORT_DIR', tmp_path)
    service, scheduler = service_for_test(), Mock()
    original = PermissionError('synthetic preference write failure')
    service.settings_store.update.side_effect = [original, None]
    with pytest.raises(PermissionError) as caught:
        prepare_update_shutdown(service, scheduler)
    assert caught.value is original
    assert service._updating is False
    service.settings_store.update.assert_any_call(dict(ai_enabled=True, recording_asr_paused=False))
    scheduler.stop.assert_not_called()


def test_scheduler_stop_failure_restores_settings_and_scheduler(tmp_path, monkeypatch):
    monkeypatch.setattr('sjtu_learning_assistant.update_shutdown.APP_SUPPORT_DIR', tmp_path)
    service, scheduler = service_for_test(), Mock()
    original = RuntimeError('synthetic stop failure')
    scheduler.stop.side_effect = original
    with pytest.raises(RuntimeError) as caught:
        prepare_update_shutdown(service, scheduler)
    assert caught.value is original
    assert service._updating is False
    service.settings_store.update.assert_any_call(dict(ai_enabled=True, recording_asr_paused=False))
    scheduler.start.assert_called_once()


def test_recovery_write_failure_does_not_hide_initial_error_or_block_scheduler(tmp_path, monkeypatch):
    monkeypatch.setattr('sjtu_learning_assistant.update_shutdown.APP_SUPPORT_DIR', tmp_path)
    service, scheduler = service_for_test(), Mock()
    original = RuntimeError('synthetic initial stop failure')
    scheduler.stop.side_effect = original
    service.settings_store.update.side_effect = [None, PermissionError('synthetic recovery failure')]
    with pytest.raises(RuntimeError) as caught:
        prepare_update_shutdown(service, scheduler)
    assert caught.value is original
    assert service._updating is False
    scheduler.start.assert_called_once()


def test_failed_handoff_resume_restores_all_running_components(tmp_path, monkeypatch):
    monkeypatch.setattr('sjtu_learning_assistant.update_shutdown.APP_SUPPORT_DIR', tmp_path)
    service, scheduler = service_for_test(), Mock()
    service._course_markdown_instance = Mock()
    service._recording_asr_instance = Mock()
    restore = prepare_update_shutdown(service, scheduler)
    assert service._updating
    scheduler.start.assert_not_called()
    restore(resume=True)
    assert service._updating is False
    scheduler.start.assert_called_once()
    service._recording_asr_instance.resume.assert_called_once()
    assert service._course_markdown_instance.notify.call_count == 2


def test_successful_handoff_restores_preferences_without_restarting_work(tmp_path, monkeypatch):
    monkeypatch.setattr('sjtu_learning_assistant.update_shutdown.APP_SUPPORT_DIR', tmp_path)
    service, scheduler = service_for_test(), Mock()
    service._recording_asr_instance = Mock()
    restore = prepare_update_shutdown(service, scheduler)
    restore()
    assert service._updating is True
    scheduler.start.assert_not_called()
    service._recording_asr_instance.resume.assert_not_called()
    service.settings_store.update.assert_any_call(dict(ai_enabled=True, recording_asr_paused=False))


def test_accepted_cancel_during_manifest_write_never_hands_off(tmp_path, monkeypatch):
    monkeypatch.setattr('sjtu_learning_assistant.automatic_update.sys.platform', 'darwin')
    monkeypatch.setattr('sjtu_learning_assistant.automatic_update.download_package', lambda *_args: tmp_path / 'release.zip')
    target = tmp_path / 'installed.app'
    target.mkdir()
    (target / 'original').write_bytes(b'original application')
    staged = tmp_path / 'staged.app'
    staged.mkdir()
    monkeypatch.setattr('sjtu_learning_assistant.update_installer.prepare_package', lambda *_args: staged)
    shutdown = Mock()
    updater = AutomaticUpdater(None, tmp_path / 'updates', target, shutdown)
    updater.state.update(phase='downloading')
    plan = SimpleNamespace(asset_name='package.zip', version='2.1.6')
    def checkpoint(path, state):
        if path.name == 'install.json':
            assert updater.cancel()['phase'] == 'preparing'
        write_state(path, state)
    monkeypatch.setattr('sjtu_learning_assistant.automatic_update.write_state', checkpoint)
    updater._run(plan)
    assert updater.cancelled.is_set()
    assert updater.status()['phase'] == 'cancelled'
    shutdown.assert_not_called()
    assert not staged.exists()
    assert (target / 'original').read_bytes() == b'original application'


@pytest.mark.parametrize('failure_stage', ['helper', 'window'])
def test_real_desktop_failed_handoff_restores_scheduler_and_keeps_first_error(tmp_path, monkeypatch, failure_stage):
    # 执行实际桌面嵌套回调，避免测试替身重复实现；不打开GUI或正式配置。
    import ast
    import logging
    source = Path(__file__).resolve().parents[1] / 'desktop_app.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    callback = next(node for node in ast.walk(tree)
                    if isinstance(node, ast.FunctionDef) and node.name == 'shutdown_for_update')
    module = ast.Module(body=[callback], type_ignores=[])
    service, scheduler, window = service_for_test(), Mock(), Mock()
    original = OSError('synthetic original handoff failure')
    launch = Mock(side_effect=original if failure_stage == 'helper' else None)
    if failure_stage == 'window':
        window.destroy.side_effect = original
    namespace = dict(service=service, scheduler=scheduler, window=window,
        prepare_update_shutdown=prepare_update_shutdown, sys=SimpleNamespace(platform='win32'),
        LOGGER=logging.getLogger('test-update-handoff'))
    monkeypatch.setattr('sjtu_learning_assistant.update_shutdown.APP_SUPPORT_DIR', tmp_path)
    exec(compile(module, str(source), 'exec'), namespace)
    with pytest.raises(OSError) as caught:
        namespace['shutdown_for_update'](launch)
    assert caught.value is original
    assert service._updating is False
    scheduler.start.assert_called_once()
    service.settings_store.update.assert_any_call(dict(ai_enabled=True, recording_asr_paused=False))
