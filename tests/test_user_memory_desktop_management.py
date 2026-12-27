"""用户在桌面管理真实持久偏好；隔离账户并保护版本和来源。"""
import ast
from pathlib import Path
from types import SimpleNamespace
import threading

import pytest

from sjtu_learning_assistant.user_memory import UserMemoryError
from sjtu_learning_assistant.user_memory_service import UserMemoryService


@pytest.fixture
def service(tmp_path):
    value = UserMemoryService()
    value._client_lock = threading.RLock()
    value.settings_store = SimpleNamespace(path=tmp_path / 'settings.json')
    return value


def test_saved_preference_restarts_in_same_profile_and_other_profile_stays_empty(service):
    row = service.user_memory_update(domain='library', key='area', value='b200中区', expected_version=0)
    assert row['value'] == 'B200中区' and row['source'] == 'user_explicit'
    service._user_memory_stores.clear()
    assert service.user_memory_status()['items'][0]['value'] == 'B200中区'
    assert service.user_memory_status(profile='secondary')['items'] == []


def test_failed_version_update_and_delete_preserve_saved_preference(service):
    row = service.user_memory_update(domain='library', key='seat', value='LB2-M-030', expected_version=0)
    with pytest.raises(UserMemoryError):
        service.user_memory_update(domain='library', key='seat', value='LB2-M-001', expected_version=row['version'] + 1)
    with pytest.raises(UserMemoryError):
        service.user_memory_delete(domain='library', key='seat', expected_version=row['version'] + 1)
    assert service.user_memory_status()['items'][0]['value'] == 'LB2-M-030'


def test_disable_preserves_content_and_clear_only_changes_selected_account(service):
    service.user_memory_update(domain='library', key='area', value='B200中区', expected_version=0)
    service.user_memory_update(domain='study', key='goal', value='复习数据结构', expected_version=0, profile='secondary')
    status = service.user_memory_enabled(enabled=False)
    assert not status['enabled'] and len(status['items']) == 1
    assert service._user_memory().recall('图书馆')['items'] == []
    service.user_memory_clear()
    assert service.user_memory_status()['items'] == []
    assert service.user_memory_status(profile='secondary')['items'][0]['value'] == '复习数据结构'


def test_desktop_bridge_rejects_spoofed_learning_source_before_store(service):
    tree = ast.parse((Path(__file__).resolve().parents[1] / 'desktop_app.py').read_text())
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'DesktopBridge')
    method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == '_user_memory_call')
    def only_keys(payload, allowed):
        if set(payload) - allowed:
            raise ValueError('unknown fields')
    namespace = {'_only_keys': only_keys, 'DashboardError': ValueError}
    exec(compile(ast.Module(body=[method], type_ignores=[]), '<memory-bridge>', 'exec'), namespace)
    bridge = SimpleNamespace(_service=service)
    call = namespace['_user_memory_call']
    with pytest.raises(ValueError):
        call(bridge, dict(domain='library', key='area', value='B200中区', source='verified_behavior'), 'update')
    assert service.user_memory_status()['items'] == []
    row = call(bridge, dict(domain='library', key='area', value='B200中区', expected_version=0), 'update')
    assert row['source'] == 'user_explicit'


def test_notes_preview_dedup_pause_and_versioned_deletion(service):
    note = dict(domain='study', key='note', value='概率论用树形图讲解', expected_version=0)
    first = service.user_memory_update(**note)
    with pytest.raises(UserMemoryError):
        service.user_memory_update(**note)
    assert service.user_memory_preview(query='概率论条件分布')['items'][0]['value'] == note['value']
    assert not service.user_memory_preview(query='概率论', profile='secondary')['items']
    service.user_memory_enabled(enabled=False, domain='study')
    assert not service.user_memory_preview(query='概率论')['items']
    service.user_memory_enabled(enabled=True, domain='study')
    new = service.user_memory_update(domain='study', key=first['key'], value='概率论多举例', expected_version=1)
    with pytest.raises(UserMemoryError):
        service.user_memory_delete(domain='study', key=first['key'], expected_version=1)
    service.user_memory_delete(domain='study', key=first['key'], expected_version=new['version'])
    assert not service.user_memory_preview(query='概率论')['items']
    with pytest.raises(UserMemoryError):
        service.user_memory_update(domain='study', key=first['key'], value='旧表单', expected_version=0)
