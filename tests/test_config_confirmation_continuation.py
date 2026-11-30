"""确认卡片阻塞同一任务，本地决定后自动续接模型。测试不使用真实凭据。"""
import json
import time
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.local_settings import SettingsStore

@contextmanager
def configured_service(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "test.db"}')
    bootstrap_sqlite(engine)
    settings = SettingsStore(tmp_path / 'settings.json')
    settings.update({'ai_key_saved': True, 'theme_mode': 'light'})
    requests = []
    class Client:
        def __init__(self, **kwargs): pass
        def close(self): pass
        def chat_completion(self, messages, **kwargs):
            requests.append(json.loads(json.dumps(messages)))
            if len(requests) == 1:
                return {'content': '', 'tool_calls': [{'id': 'config-1', 'type': 'function', 'function': {'name': 'propose_system_config', 'arguments': json.dumps({'target': 'appearance', 'changes': {'theme_mode': 'dark'}})}}]}
            return {'content': '已处理本地配置确认结果。', 'tool_calls': []}
    service = DashboardService(engine, archive_root=tmp_path / 'archive', settings_store=settings,
        ai_key_loader=lambda: 'synthetic-only', ai_client_factory=Client)
    try: yield service, settings, requests
    finally: service.close(); engine.dispose()

def wait_for(read, predicate):
    end = time.monotonic() + 10
    while time.monotonic() < end:
        value = read()
        if predicate(value): return value
        time.sleep(.025)
    raise AssertionError('合成任务未进入预期状态: ' + str(value))

@pytest.mark.parametrize('decision,expected', [('apply','applied'), ('reject','rejected'), ('natural','applied'), ('feedback','rejected')])
def test_pause_and_automatic_continuation(tmp_path, decision, expected):
    with configured_service(tmp_path) as (service, settings, requests):
        session_id = service.ai_chat_new('deepseek-chat', 'standard', 'general')['id']
        assert service.ai_chat_sessions()['items'] == []
        task_id = service.ai_chat_stream_start(session_id, '把主题改成深色', 'deepseek-chat', 'standard', 'general')['task']['id']
        snapshot = wait_for(lambda: service.ai_task_status(task_id), lambda s: any(e['kind']=='status' and e['payload'].get('state')=='waiting_confirmation' for e in s['events']))
        proposal = next(e['payload']['proposal_id'] for e in snapshot['events'] if e['kind']=='configuration_wait')
        time.sleep(.1)
        assert len(requests) == 1 and settings.load().theme_mode == 'light'
        assert service.ai_task_status(task_id)['task']['status'] == 'running'
        assert service.ai_chat_sessions()['items'][0]['task_state'] == 'running'
        if decision == 'natural':
            service.ai_chat_steer(session_id, task_id, '确认', 'natural-confirmation')
        elif decision == 'feedback':
            service.ai_chat_steer(session_id, task_id, '先保持浅色，我改主意了', 'change-feedback')
        else:
            assert service.ai_config_change(session_id, proposal, decision)['status'] == expected
        final = wait_for(lambda: service.ai_task_status(task_id), lambda s: s['task']['status'] in ('completed','failed','cancelled'))
        assert final['task']['status'] == 'completed', final['task'].get('error')
        assert len(requests) == 2
        result = next(json.loads(m['content']) for m in requests[-1] if m.get('name')=='propose_system_config')
        assert result['status'] == expected
        assert settings.load().theme_mode == ('dark' if expected == 'applied' else 'light')
        assert service.ai_chat_sessions()['items'][0]['task_state'] == 'completed'
        assert service.ai_chat_session(session_id)['messages'][-1]['content'] == '已处理本地配置确认结果。'
        # 相同卡片重复点击不重复写入。
        assert service.ai_config_change(session_id, proposal, 'apply')['status'] == expected


def test_cancel_while_waiting_does_not_write(tmp_path):
    with configured_service(tmp_path) as (service, settings, requests):
        sid = service.ai_chat_new('deepseek-chat','standard','general')['id']
        tid = service.ai_chat_stream_start(sid, '把主题改成深色','deepseek-chat','standard','general')['task']['id']
        wait_for(lambda: service.ai_task_status(tid), lambda s: any(e['kind']=='configuration_wait' for e in s['events']))
        service.ai_task_cancel(tid)
        final = wait_for(lambda: service.ai_task_status(tid), lambda s: s['task']['status'] in ('completed','failed','cancelled'))
        assert final['task']['status']=='cancelled'
        assert settings.load().theme_mode=='light' and len(requests)==1
