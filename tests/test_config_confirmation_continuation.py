"""确认卡片阻塞同一任务，本地决定后自动续接模型。测试不使用真实凭据。"""
import json
import threading
import time
from contextlib import contextmanager

import pytest
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.database import (
    SQLITE_BUSY_TIMEOUT_MS,
    create_database_engine,
    default_sqlite_url,
)
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.local_settings import SettingsStore

@contextmanager
def configured_service(tmp_path):
    engine = create_database_engine(default_sqlite_url(tmp_path / 'test.db'))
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
    finally:
        with service._ai_task_lock:
            workers = tuple(service._ai_task_threads.values())
        try:
            service.close()
        finally:
            try:
                for worker in workers:
                    worker.join(2)
                assert all(not worker.is_alive() for worker in workers), '配置确认线程未回收'
            finally:
                engine.dispose()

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


def test_configured_service_uses_production_sqlite_policy_on_each_connection(tmp_path):
    with configured_service(tmp_path) as (service, _settings, _requests):
        with service.engine.connect() as first, service.engine.connect() as second:
            assert first.connection.driver_connection is not second.connection.driver_connection
            for connection in (first, second):
                assert connection.exec_driver_sql('PRAGMA journal_mode').scalar() == 'wal'
                assert connection.exec_driver_sql('PRAGMA busy_timeout').scalar() == SQLITE_BUSY_TIMEOUT_MS
                assert connection.exec_driver_sql('PRAGMA foreign_keys').scalar() == 1


def test_task_status_remains_readable_during_independent_writer_transaction(tmp_path):
    with configured_service(tmp_path) as (service, _settings, _requests):
        task_id = service.ai_tasks.create(None, model='deepseek-chat')['task']['id']
        service.ai_tasks.claim_execution(task_id)
        returned = threading.Event()
        outcome = {}

        def read_status():
            try:
                outcome['snapshot'] = service.ai_task_status(task_id)
            except BaseException as error:
                outcome['error'] = error
            finally:
                returned.set()

        reader = threading.Thread(target=read_status, name='test-config-status-reader')
        try:
            with service.engine.connect() as writer:
                writer.exec_driver_sql('BEGIN EXCLUSIVE')
                writer.exec_driver_sql('UPDATE ai_task_events SET payload=payload WHERE task_id=?', (task_id,))
                reader.start()
                try:
                    assert returned.wait(2), '任务状态读取被独立写事务阻塞'
                    assert 'error' not in outcome, outcome.get('error')
                    assert outcome['snapshot']['task']['id'] == task_id
                    assert outcome['snapshot']['task']['status'] == 'queued'
                finally:
                    writer.rollback()
        finally:
            if reader.ident is not None:
                reader.join(2)
                assert not reader.is_alive(), '状态读取线程未回收'
            service.ai_tasks.release_execution(task_id)


def test_configured_service_cleanup_joins_waiting_configuration_worker(tmp_path):
    with configured_service(tmp_path) as (service, settings, requests):
        session_id = service.ai_chat_new('deepseek-chat', 'standard', 'general')['id']
        task_id = service.ai_chat_stream_start(session_id, '把主题改成深色', 'deepseek-chat', 'standard', 'general')['task']['id']
        wait_for(lambda: service.ai_task_status(task_id), lambda snapshot: any(event['kind'] == 'configuration_wait' for event in snapshot['events']))
        with service._ai_task_lock:
            worker = service._ai_task_threads[task_id]
        assert worker.is_alive()
    assert not worker.is_alive(), '配置确认等待线程必须在数据库释放前结束'
    assert len(requests) == 1
    assert settings.load().theme_mode == 'light'
