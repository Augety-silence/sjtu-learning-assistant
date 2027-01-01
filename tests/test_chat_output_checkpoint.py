"""Restart recovery against a throwaway SQLite DB and entirely fake models."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import threading

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from sjtu_learning_assistant.ai_tasks import AITaskError, AITaskLedger
from sjtu_learning_assistant.chat_output_checkpoint import claim_output_checkpoint
from sjtu_learning_assistant.chat_steering import ChatSteeringControl, create_chat_task
from sjtu_learning_assistant.dashboard_service import DashboardError, DashboardService
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.local_settings import SettingsStore
from sjtu_learning_assistant.agent_runtime.tools import ReadOnlyToolRegistry
from sjtu_learning_assistant.models import AITask, Course
from sjtu_learning_assistant.sensitive_config import SensitiveConfigVault


class FakeModel:
    supports_streaming = False

    def __init__(self):
        self.requests = []

    def chat_completion(self, messages, **kwargs):
        self.requests.append((messages, kwargs))
        return {'content': '这里是全新结尾。', 'response_metadata': {'finish_reason': 'stop'},
                'usage': {'prompt_tokens': 43, 'completion_tokens': 17, 'total_tokens': 60}}


@pytest.fixture
def service(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "app.db"}')
    bootstrap_sqlite(engine)
    settings = SettingsStore(tmp_path / 'settings.json')
    settings.update({'ai_key_saved': True})
    fake = FakeModel()
    dashboard = DashboardService(engine, archive_root=tmp_path / 'archive', settings_store=settings,
                                 ai_key_loader=lambda: 'synthetic', ai_client_factory=lambda **kwargs: fake)
    yield dashboard, fake
    dashboard.close()
    engine.dispose()


def make_checkpoint(dashboard, monkeypatch, *, text='已有正文第一段。', dead=True, unsettled=False,
                    question='请写一段文字说明。'):
    session_id = dashboard.ai_chat_new('deepseek-chat', 'standard', 'general')['id']
    task, original_id = create_chat_task(dashboard.ai_tasks, {'page_id': 'ai-chat'}, session_id,
                                         question, 'deepseek-chat', [])
    task_id = task['task']['id']
    dashboard.ai_tasks.claim_execution(task_id)
    dashboard.ai_tasks.start(task_id)
    first, allowed = dashboard.ai_tasks.reserve_call(task_id, 400)
    dashboard.ai_tasks.record_call(task_id, first, model='deepseek-chat', requested_output_tokens=allowed,
                                  response={'usage': {'prompt_tokens': 10, 'completion_tokens': 20, 'total_tokens': 30}})
    owner = dashboard.ai_tasks.execution_owner(task_id)
    control = ChatSteeringControl(dashboard.ai_tasks, task_id, session_id, original_id)
    control.configure_output_checkpoint(execution_id=owner['execution_id'], model='deepseek-chat',
                                        depth='standard', vault=SensitiveConfigVault())
    if text is not None:
        control.save_output_checkpoint(text, continuations=1)
    if unsettled:
        dashboard.ai_tasks.reserve_call(task_id, 700)
    if dead:
        real_alive = dashboard.ai_tasks._owner_alive
        monkeypatch.setattr(AITaskLedger, '_owner_alive', staticmethod(
            lambda payload: False if payload == owner else real_alive(payload)))
        dashboard.ai_tasks.release_execution(task_id)
    return session_id, task_id, original_id, control


def forbid(*args, **kwargs):
    pytest.fail('恢复路径不应进入有副作用的准备或授权')


def test_explicit_resume_runs_real_loop_with_fake_client_and_same_budget(service, monkeypatch):
    dashboard, fake = service
    session_id, task_id, original_id, _ = make_checkpoint(dashboard, monkeypatch, unsettled=True)
    for name in ('_external_mcp', '_ai_workspace', '_campus_web_client', '_user_memory'):
        monkeypatch.setattr(dashboard, name, forbid)
    monkeypatch.setattr(dashboard, '_library_retry_authorizer', forbid, raising=False)
    before = dashboard.ai_chat_session(session_id)
    assert before['resumable_output_task_id'] == task_id and before['active_task'] is None
    assert '已有正文' not in str(before)
    status = dashboard.ai_task_status(task_id)
    assert status['task']['status'] == 'failed' and status['task']['usage']['model_calls'] == 2
    assert '已有正文' not in str(status) and fake.requests == []
    budget = status['task']['budget']
    tail = max(item['sequence'] for item in status['events'])
    launched = []
    original_start = threading.Thread.start

    def start(thread):
        if thread.name.startswith('ai-chat-'):
            launched.append(thread)
        else:
            original_start(thread)

    monkeypatch.setattr(threading.Thread, 'start', start)
    resumed = dashboard.ai_chat_stream_start(session_id, '继续', resume_task_id=task_id,
                                             resume_revision=before['resumable_output_revision'])
    assert resumed['task']['id'] == task_id and resumed['task']['budget'] == budget
    assert resumed['after_sequence'] == tail
    assert all(item['sequence'] > tail for item in resumed['events'])
    assert dashboard.ai_chat_session(session_id)['active_task']['after_sequence'] == tail
    with pytest.raises(DashboardError):
        dashboard.ai_chat_steer(session_id, task_id, '新的补充不应落盘', 'new-request')
    with pytest.raises(DashboardError):
        dashboard.ai_chat_stream_start(session_id, '继续', resume_task_id=task_id,
                                       resume_revision=before['resumable_output_revision'])
    assert len(launched) == 1
    send = dashboard.ai_chat_send
    captured = []

    def watch(*args, **kwargs):
        try:
            return send(*args, **kwargs)
        except Exception as exc:
            captured.append(exc)
            raise

    monkeypatch.setattr(dashboard, 'ai_chat_send', watch)
    launched[0].run()
    if captured:
        raise captured[0]
    after = dashboard.ai_task_status(task_id, tail)
    assert after['task']['status'] == 'completed', after['task']['result']
    assert after['task']['usage']['model_calls'] == 3
    assert after['task']['budget'] == budget
    assert len(fake.requests) == 1
    messages, options = fake.requests[0]
    assert not options.get('tools') and options.get('tool_choice') is None
    assert messages[-2] == {'role': 'assistant', 'content': '已有正文第一段。'}
    assert messages[-3] == {'role': 'user', 'content': '请写一段文字说明。'}
    history = dashboard.ai_chat_session(session_id)
    assert history['resumable_output_task_id'] is None
    assert [item['content'] for item in history['messages']] == ['请写一段文字说明。', '已有正文第一段。这里是全新结尾。']
    assert int(history['messages'][0]['id']) == original_id
    with pytest.raises(DashboardError):
        dashboard.ai_chat_stream_start(session_id, '继续', resume_task_id=task_id,
                                       resume_revision=before['resumable_output_revision'])
    assert len(launched) == 1


def test_two_ledgers_single_claim_and_second_crash_without_new_checkpoint(service, monkeypatch):
    dashboard, _ = service
    session_id, task_id, _, _ = make_checkpoint(dashboard, monkeypatch)
    stores = [AITaskLedger(dashboard.engine), AITaskLedger(dashboard.engine)]
    revision = dashboard.ai_chat_session(session_id)['resumable_output_revision']
    gate = threading.Barrier(2)

    def claim(store):
        gate.wait(timeout=5)
        try:
            return store, claim_output_checkpoint(store, session_id, task_id, revision)
        except AITaskError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [item for item in pool.map(claim, stores) if item is not None]
    assert len(results) == 1
    winner, value = results[0]
    assert value.task_id == task_id
    new_owner = winner.execution_owner(task_id)
    live = winner._owner_alive
    monkeypatch.setattr(AITaskLedger, '_owner_alive', staticmethod(
        lambda payload: False if payload == new_owner else live(payload)))
    winner.release_execution(task_id)
    assert dashboard.ai_chat_session(session_id)['resumable_output_task_id'] is None
    with pytest.raises(DashboardError):
        dashboard.ai_chat_stream_start(session_id, '继续', resume_task_id=task_id, resume_revision=revision)


def test_cancelled_live_superseded_and_foreign_tasks_do_not_resume(service, monkeypatch):
    dashboard, fake = service
    live_session, live_task, _, _ = make_checkpoint(dashboard, monkeypatch, dead=False)
    assert dashboard.ai_chat_session(live_session)['resumable_output_task_id'] is None
    with pytest.raises(DashboardError):
        dashboard.ai_chat_stream_start(live_session, '继续', resume_task_id=live_task)
    session_id, task_id, _, _ = make_checkpoint(dashboard, monkeypatch)
    revision = dashboard.ai_chat_session(session_id)['resumable_output_revision']
    with pytest.raises(DashboardError) as foreign:
        dashboard.ai_chat_stream_start(live_session, '继续', resume_task_id=task_id, resume_revision=revision)
    assert foreign.value.category == 'resume_unavailable'
    assert dashboard.ai_task_status(task_id)['task']['status'] == 'failed'
    assert dashboard.ai_task_cancel(task_id)['task']['status'] == 'cancelled'
    with pytest.raises(DashboardError) as cancelled:
        dashboard.ai_chat_stream_start(session_id, '继续', resume_task_id=task_id, resume_revision=revision)
    assert cancelled.value.category == 'resume_cancelled' and not cancelled.value.retryable
    with pytest.raises(DashboardError) as foreign_cancelled:
        dashboard.ai_chat_stream_start(live_session, '继续', resume_task_id=task_id, resume_revision=revision)
    assert foreign_cancelled.value.category == 'resume_unavailable'
    session_id, task_id, _, _ = make_checkpoint(dashboard, monkeypatch)
    revision = dashboard.ai_chat_session(session_id)['resumable_output_revision']
    monkeypatch.setattr(dashboard, '_launch_ai_chat_task', lambda snapshot, *a, **kw: snapshot)
    new = dashboard.ai_chat_stream_start(session_id, '继续')
    assert new['task']['id'] != task_id
    assert [item['content'] for item in dashboard.ai_chat_session(session_id)['messages']] == ['请写一段文字说明。', '继续']
    with pytest.raises(DashboardError):
        dashboard.ai_chat_stream_start(session_id, '继续', resume_task_id=task_id, resume_revision=revision)
    assert not fake.requests


@pytest.mark.parametrize('text', ['<think>隐藏推理</think>', 'API key: sk-synthetic-secret-value'])
def test_never_checkpoints_reasoning_or_credentials(service, monkeypatch, text):
    dashboard, _ = service
    session_id, task_id, _, _ = make_checkpoint(dashboard, monkeypatch, text=text)
    assert dashboard.ai_chat_session(session_id)['resumable_output_task_id'] is None
    with pytest.raises(DashboardError):
        dashboard.ai_chat_stream_start(session_id, '继续', resume_task_id=task_id)


def test_second_crash_can_use_only_a_new_checkpoint(service, monkeypatch):
    dashboard, _ = service
    session_id, task_id, original, _ = make_checkpoint(dashboard, monkeypatch)
    first_revision = dashboard.ai_chat_session(session_id)['resumable_output_revision']
    first = claim_output_checkpoint(dashboard.ai_tasks, session_id, task_id, first_revision)
    dashboard.ai_tasks.start(task_id)
    control = ChatSteeringControl(dashboard.ai_tasks, task_id, session_id, original, output_resume=first.output)
    control.configure_output_checkpoint(execution_id=first.execution_id, model='deepseek-chat',
                                        depth='standard', vault=SensitiveConfigVault())
    control.save_output_checkpoint('已有正文第一段。新的安全段落。', continuations=2)
    old_owner = dashboard.ai_tasks.execution_owner(task_id)
    real_alive = dashboard.ai_tasks._owner_alive
    monkeypatch.setattr(AITaskLedger, '_owner_alive', staticmethod(
        lambda payload: False if payload == old_owner else real_alive(payload)))
    dashboard.ai_tasks.release_execution(task_id)
    second_revision = dashboard.ai_chat_session(session_id)['resumable_output_revision']
    assert len(first_revision) == len(second_revision) == 64 and first_revision != second_revision
    with pytest.raises(DashboardError) as late:
        dashboard.ai_chat_stream_start(session_id, '继续', resume_task_id=task_id, resume_revision=first_revision)
    assert late.value.category == 'resume_unavailable' and not late.value.retryable
    assert dashboard.ai_chat_session(session_id)['resumable_output_revision'] == second_revision
    assert not service[1].requests
    second = claim_output_checkpoint(dashboard.ai_tasks, session_id, task_id, second_revision)
    assert second.after_sequence > first.after_sequence
    assert second.output == {'text': '已有正文第一段。新的安全段落。', 'continuations': 2}
    dashboard.ai_tasks.release_execution(task_id)


def test_pending_supplement_disables_checkpoint_in_same_transaction(service, monkeypatch):
    dashboard, _ = service
    session_id, task_id, _, control = make_checkpoint(dashboard, monkeypatch, dead=False)
    dashboard._chat_steering_controls[task_id] = control
    dashboard.ai_chat_steer(session_id, task_id, '改用另一种结尾', 'supplement')
    assert control.has_pending()
    control.take_pending()
    control.save_output_checkpoint('新正文不能略过补充。', continuations=2)
    owner = dashboard.ai_tasks.execution_owner(task_id)
    real_alive = dashboard.ai_tasks._owner_alive
    monkeypatch.setattr(AITaskLedger, '_owner_alive', staticmethod(
        lambda payload: False if payload == owner else real_alive(payload)))
    dashboard.ai_tasks.release_execution(task_id)
    assert dashboard.ai_chat_session(session_id)['resumable_output_task_id'] is None
    with pytest.raises(DashboardError):
        dashboard.ai_chat_stream_start(session_id, '继续', resume_task_id=task_id)


def test_missing_or_wrong_revision_never_falls_back_or_consumes(service, monkeypatch):
    dashboard, fake = service
    session_id, task_id, _, _ = make_checkpoint(dashboard, monkeypatch)
    revision = dashboard.ai_chat_session(session_id)['resumable_output_revision']
    monkeypatch.setattr(dashboard, '_launch_ai_chat_task', forbid)
    for options in ({'resume_task_id': task_id}, {'resume_revision': revision},
                    {'resume_task_id': task_id, 'resume_revision': ' '},
                    {'resume_task_id': task_id, 'resume_revision': 'f' * 64}):
        with pytest.raises(DashboardError) as error:
            dashboard.ai_chat_stream_start(session_id, '继续', **options)
        assert error.value.category == 'resume_unavailable' and not error.value.retryable
        snapshot = dashboard.ai_chat_session(session_id)
        assert (snapshot['resumable_output_task_id'], snapshot['resumable_output_revision']) == (task_id, revision)
        assert len(snapshot['messages']) == 1
    assert not fake.requests


def test_legacy_revisionless_checkpoint_never_restored_or_upgraded_on_read(service, monkeypatch):
    dashboard, fake = service
    session_id, task_id, _, _ = make_checkpoint(dashboard, monkeypatch)
    with dashboard.engine.begin() as connection:
        connection.exec_driver_sql('ALTER TABLE ai_chat_output_checkpoints DROP COLUMN revision')
    snapshot = dashboard.ai_chat_session(session_id)
    assert (snapshot['resumable_output_task_id'], snapshot['resumable_output_revision']) == (None, None)
    with pytest.raises(DashboardError) as missing:
        dashboard.ai_chat_stream_start(session_id, '继续', resume_task_id=task_id, resume_revision='f' * 64)
    assert missing.value.category == 'resume_unavailable'
    with dashboard.engine.connect() as connection:
        assert 'revision' not in {row[1] for row in connection.exec_driver_sql('PRAGMA table_info(ai_chat_output_checkpoints)')}
    new_session, _, _, _ = make_checkpoint(dashboard, monkeypatch)
    assert len(dashboard.ai_chat_session(new_session)['resumable_output_revision']) == 64
    assert dashboard.ai_chat_session(session_id)['resumable_output_task_id'] is None
    assert not fake.requests


def seed_catalog(dashboard):
    with Session(dashboard.engine) as db, db.begin():
        db.add(Course(source_id='course-101', name='线性代数', course_code='MA101', term_name='2026秋',
                      raw_data={'private': 'not part of the evidence'}))


def catalog_fixture(dashboard, monkeypatch):
    seed_catalog(dashboard)
    sid, tid, _, control = make_checkpoint(dashboard, monkeypatch, text=None, dead=False,
                                           question='请列出本地登记的课程列表')
    tool = ReadOnlyToolRegistry(dashboard.engine).execute('list_courses', {'limit': 50}, ('list_courses',))
    payload = {'tool': 'list_courses', 'arguments': {'limit': 50}, 'result': tool.result}
    runs = [{'tool_name': 'list_courses', 'phase': 'prefetch', 'status': 'ok',
             'result_summary': {'context_included': True, 'context_truncated': False}}]
    return sid, tid, control, runs, payload


def disconnect(dashboard, monkeypatch, tid):
    owner, alive = dashboard.ai_tasks.execution_owner(tid), dashboard.ai_tasks._owner_alive
    monkeypatch.setattr(AITaskLedger, '_owner_alive', staticmethod(lambda p: False if p == owner else alive(p)))
    dashboard.ai_tasks.release_execution(tid)


@pytest.mark.parametrize('mutation', ['rename', 'delete', 'new', 'source_version'])
def test_changed_course_source_refuses_before_dispatch(service, monkeypatch, mutation):
    from datetime import datetime, timezone
    dashboard, fake = service
    sid, tid, control, runs, payload = catalog_fixture(dashboard, monkeypatch)
    evidence = control.commit_course_catalog(runs, payload)
    assert evidence['source'] == 'local_course_catalog'
    disconnect(dashboard, monkeypatch, tid)
    before = dashboard.ai_chat_session(sid)
    assert before['resumable_output_mode'] == 'verified_read_only'
    assert before['resumable_output_usage'] is not None
    with Session(dashboard.engine) as db, db.begin():
        row = db.scalar(select(Course))
        if mutation == 'rename': row.name = '课程新名称'
        if mutation == 'delete': db.delete(row)
        if mutation == 'new': db.add(Course(source_id='course-102', name='新课程'))
        if mutation == 'source_version': row.source_updated_at = datetime(2030, 1, 1, tzinfo=timezone.utc)
    after = dashboard.ai_chat_session(sid)
    assert all(after[key] is None for key in ('resumable_output_task_id', 'resumable_output_revision',
                                               'resumable_output_mode', 'resumable_output_usage'))
    monkeypatch.setattr(dashboard, '_launch_ai_chat_task', forbid)
    with pytest.raises(DashboardError) as stale:
        dashboard.ai_chat_stream_start(sid, '继续', resume_task_id=tid, resume_revision=before['resumable_output_revision'])
    assert stale.value.category == 'resume_unavailable' and not fake.requests


@pytest.mark.parametrize('mutation', ['unknown', 'mixed_write', 'write_only', 'wrong_arguments', 'truncated',
                                       'invented_result', 'failed', 'missing_trace', 'secret'])
def test_uncommitted_or_non_allowlisted_steps_never_recover(service, monkeypatch, mutation):
    dashboard, fake = service
    sid, tid, control, runs, payload = catalog_fixture(dashboard, monkeypatch)
    # Replace a previously admissible projection; unsafe evidence cannot fall back to it.
    assert control.commit_course_catalog(runs, payload)
    runs, payload = deepcopy(runs), deepcopy(payload)
    if mutation == 'unknown': runs[0]['status'] = 'unknown'
    if mutation == 'mixed_write': runs.append({'tool_name': 'propose_file_change', 'status': 'ok'})
    if mutation == 'write_only': runs[0]['tool_name'] = payload['tool'] = 'native_calendar_save'
    if mutation == 'wrong_arguments': payload['arguments']['query'] = 'another scope'
    if mutation == 'truncated': payload['result']['truncated'] = True
    if mutation == 'invented_result': payload['result']['items'][0]['name'] = '虚构'
    if mutation == 'failed': runs[0]['status'] = 'rejected'
    if mutation == 'missing_trace': runs.clear()
    if mutation == 'secret': payload['result']['items'][0]['name'] = 'API key: sk-synthetic-only'
    assert control.commit_course_catalog(runs, payload) is None
    disconnect(dashboard, monkeypatch, tid)
    assert dashboard.ai_chat_session(sid)['resumable_output_task_id'] is None
    assert not fake.requests


def test_catalog_original_loop_commits_then_recovery_only_synthesizes(service, monkeypatch):
    dashboard, fake = service
    seed_catalog(dashboard)
    sid = dashboard.ai_chat_new('deepseek-chat', 'standard', 'general')['id']
    question = '请列出本地登记的课程列表'
    snap, original_id = create_chat_task(dashboard.ai_tasks, {'page_id': 'ai-chat'}, sid, question, 'deepseek-chat', [])
    tid = snap['task']['id']
    dashboard.ai_tasks.claim_execution(tid)
    dashboard.ai_tasks.start(tid)
    control = ChatSteeringControl(dashboard.ai_tasks, tid, sid, original_id)
    monkeypatch.setattr(dashboard, '_external_mcp', lambda: None)
    monkeypatch.setattr(dashboard, '_ai_workspace', lambda: None)
    for name in ('_user_memory', '_compiled_knowledge_service', '_system_config_changes', '_campus_web_client'):
        monkeypatch.setattr(dashboard, name, lambda: None)
    monkeypatch.setattr('sjtu_learning_assistant.dashboard_service.native_calendar_service', lambda: None)
    execute = ReadOnlyToolRegistry.execute
    called = []

    def count(registry, name, *args, **kwargs):
        called.append(name)
        return execute(registry, name, *args, **kwargs)

    class ExitAtPaidRequest(BaseException):
        pass

    def stop_provider(messages, **kwargs):
        assert '线性代数' in json.dumps(messages, ensure_ascii=False) and not kwargs.get('tools')
        raise ExitAtPaidRequest()

    monkeypatch.setattr(ReadOnlyToolRegistry, 'execute', count)
    monkeypatch.setattr(fake, 'chat_completion', stop_provider)
    with pytest.raises(ExitAtPaidRequest):
        dashboard.ai_chat_send(sid, question, 'deepseek-chat', task_id=tid, persisted_user_id=original_id,
                               steering_control=control, event_callback=lambda *_: None)
    assert called == ['list_courses']
    disconnect(dashboard, monkeypatch, tid)
    before = dashboard.ai_chat_session(sid)
    assert before['resumable_output_mode'] == 'verified_read_only'
    assert all(value not in str(before) for value in ('not part of the evidence', '线性代数'))
    monkeypatch.setattr(ReadOnlyToolRegistry, 'execute', forbid)
    monkeypatch.setattr(dashboard, '_external_mcp', forbid)
    monkeypatch.setattr(dashboard, '_user_memory', forbid)
    monkeypatch.setattr(fake, 'chat_completion', lambda messages, **kwargs: fake.requests.append((messages, kwargs)) or
                        {'content': '本地已登记线性代数（MA101）。', 'response_metadata': {'finish_reason': 'stop'},
                         'usage': {'prompt_tokens': 30, 'completion_tokens': 13}})
    threads = []
    monkeypatch.setattr(threading.Thread, 'start', lambda thread: threads.append(thread))
    resumed = dashboard.ai_chat_stream_start(sid, '继续', resume_task_id=tid, resume_revision=before['resumable_output_revision'])
    assert resumed['task']['id'] == tid and len(threads) == 1
    threads[0].run()
    end = dashboard.ai_task_status(tid)['task']
    assert end['status'] == 'completed', end.get('result')
    assert len(fake.requests) == 1 and not fake.requests[0][1].get('tools')
    outbound = json.dumps(fake.requests[0][0], ensure_ascii=False)
    assert '线性代数' in outbound and 'MA101' in outbound and 'not part of the evidence' not in outbound
    assert 'source_updated_at' not in outbound and 'version' not in fake.requests[0][0][-1]['content']
    assert [r['content'] for r in dashboard.ai_chat_session(sid)['messages']] == [question, '本地已登记线性代数（MA101）。']


def test_catalog_prefix_and_evidence_are_both_in_recovery_request(service, monkeypatch):
    dashboard, fake = service
    sid, tid, control, runs, payload = catalog_fixture(dashboard, monkeypatch)
    assert control.commit_course_catalog(runs, payload)
    prefix = '已有清单开头。'
    control.save_output_checkpoint(prefix, continuations=1)
    disconnect(dashboard, monkeypatch, tid)
    before = dashboard.ai_chat_session(sid)
    assert before['resumable_output_mode'] == 'verified_read_only'
    monkeypatch.setattr(ReadOnlyToolRegistry, 'execute', forbid)
    threads = []
    monkeypatch.setattr(threading.Thread, 'start', lambda thread: threads.append(thread))
    dashboard.ai_chat_stream_start(sid, '继续', resume_task_id=tid, resume_revision=before['resumable_output_revision'])
    threads[0].run()
    assert dashboard.ai_task_status(tid)['task']['status'] == 'completed'
    messages, options = fake.requests[0]
    assert len(fake.requests) == 1 and not options.get('tools')
    assert any(m['role'] == 'assistant' and m['content'] == prefix for m in messages)
    assert any(m['role'] == 'user' and 'MA101' in m['content'] and '线性代数' in m['content'] for m in messages)
    assert not any('not part of the evidence' in m['content'] for m in messages)


def test_unidentified_usage_gap_blocks_claim(service, monkeypatch):
    dashboard, _ = service
    session_id, task_id, _, _ = make_checkpoint(dashboard, monkeypatch)
    revision = dashboard.ai_chat_session(session_id)['resumable_output_revision']
    with Session(dashboard.engine) as db, db.begin():
        db.get(AITask, task_id).model_calls += 1
    with pytest.raises(DashboardError, match='用量不可核实'):
        dashboard.ai_chat_stream_start(session_id, '继续', resume_task_id=task_id, resume_revision=revision)
