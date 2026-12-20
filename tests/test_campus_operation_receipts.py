"""应用回执独立于模型回复；仅使用隔离数据库夹具。"""
from copy import deepcopy
from pathlib import Path
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.local_settings import SettingsStore
from sjtu_learning_assistant.models import AITask, AITaskEvent
from sjtu_learning_assistant.chat_steering import create_chat_task


@pytest.fixture
def service(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'app.db'))
    bootstrap_sqlite(engine)
    service = DashboardService(engine, archive_root=tmp_path / 'archive',
                               settings_store=SettingsStore(tmp_path / 'settings.json'))
    yield service
    service.close(); engine.dispose()


def binding(service):
    chat = service.ai_chat_new('auto', 'standard')
    task, _ = create_chat_task(service.ai_tasks, {'page_id': 'ai-chat'}, chat['id'],
                              '隔离夹具中的用户输入', 'auto', [])
    with Session(service.engine) as session, session.begin():
        session.get(AITask, task['task']['id']).status = 'completed'
    return chat['id'], task['task']['id']


def receipt():
    return dict(questionnaire_id=162695, title='15题问卷', revision='a' * 24,
                saved=True, verified=True, published=True, access='public', answer_count=0,
                questions=[{'kind': 'numeric_fields', 'fields': [{'title': '金额'}, {'title': '天数'}]},
                           {'kind': 'single_choice'}],
                fill_url='https://wj.sjtu.edu.cn/q/gELS2zsN')


def test_verified_receipt_survives_service_reload_without_fabricating_messages(service, tmp_path):
    scope, task_id = binding(service)
    before = service.ai_chat_session(scope)['messages']
    assert service._record_campus_receipt(scope, 'survey_read', receipt(), 'read-revision')
    after = service.ai_chat_session(scope)
    assert after['messages'] == before
    assert after['operation_receipts'][0]['question_count'] == 2
    assert after['operation_receipts'][0]['answer_field_count'] == 3
    assert after['operation_receipts'][0]['action'] == 'survey_read'
    with Session(service.engine) as session:
        assert session.get(AITask, task_id).status == 'completed'
    reloaded = DashboardService(service.engine, archive_root=tmp_path / 'reloaded',
                                settings_store=SettingsStore(tmp_path / 'reloaded/settings.json'))
    try:
        assert reloaded.ai_chat_session(scope)['operation_receipts'] == after['operation_receipts']
        assert reloaded.ai_chat_session(scope)['messages'] == before
    finally:
        reloaded.close()


def test_receipt_is_idempotent_and_does_not_leak_other_session(service):
    scope, _ = binding(service); other, _ = binding(service)
    assert service._record_campus_receipt(scope, 'survey_read', receipt(), 'stable-revision')
    assert service._record_campus_receipt(scope, 'survey_read', receipt(), 'stable-revision')
    assert len(service.ai_chat_session(scope)['operation_receipts']) == 1
    assert service.ai_chat_session(other)['operation_receipts'] == []


@pytest.mark.parametrize('change', [{'verified': False}, {'questionnaire_id': -1},
                                  {'fill_url': 'https://example.test/q/other'}])
def test_unverified_or_foreign_result_cannot_become_receipt(service, change):
    scope, _ = binding(service); value = receipt(); value.update(change)
    assert not service._record_campus_receipt(scope, 'survey_read', value, 'invalid')
    assert service.ai_chat_session(scope)['operation_receipts'] == []


def test_unknown_scope_or_no_task_binding_does_not_create_fake_task(service):
    no_binding = service.ai_chat_new('auto', 'standard')['id']
    assert not service._record_campus_receipt(no_binding, 'survey_read', receipt(), 'none')
    assert not service._record_campus_receipt('unknown-session', 'survey_read', receipt(), 'unknown')
    with Session(service.engine) as session:
        assert session.scalar(select(AITaskEvent).where(AITaskEvent.kind == 'campus_action_receipt')) is None


def test_receipt_keeps_only_public_metadata(service):
    scope, _ = binding(service); value = receipt()
    value.update(cookie='secret-fixture', password='secret-fixture', owner='secret-fixture')
    assert service._record_campus_receipt(scope, 'survey_read', value, 'public-only')
    import json
    assert 'secret-fixture' not in json.dumps(service.ai_chat_session(scope)['operation_receipts'])

def test_publish_receipt_requires_confirmed_published_state(service):
    scope, _ = binding(service); value = receipt(); value['published'] = False
    assert not service._record_campus_receipt(scope, 'survey_publish', value, 'not-released')
    assert service.ai_chat_session(scope)['operation_receipts'] == []


def library_result():
    return dict(status='cancelled', verified=True, cancelled=True,
                source='library_platform_api', booking_id='987654', date='2030-01-02',
                start_time='08:00', end_time='09:00', seat='TEST-A-001')


def test_library_receipt_survives_reload_and_filters_private_metadata(service, tmp_path):
    scope, task = binding(service)
    before = service.ai_chat_session(scope)['messages']
    value = dict(library_result(), token='private-token', uuid='private-cancel-uuid', owner='private-account')
    assert service._record_campus_receipt(scope, 'library_cancel', value, 'cancel-1')
    assert service._record_campus_receipt(scope, 'library_cancel', value, 'cancel-1')
    reloaded = DashboardService(service.engine, archive_root=tmp_path / 'reload-library',
                                settings_store=SettingsStore(tmp_path / 'reload-library/settings.json'))
    try:
        receipts = reloaded.ai_chat_session(scope)['operation_receipts']
        assert len(receipts) == 1 and receipts[0]['action'] == 'library_cancel'
        assert receipts[0]['booking_id'] == '987654' and receipts[0]['created_at']
        assert 'private-' not in __import__('json').dumps(receipts)
        assert reloaded.ai_chat_session(scope)['messages'] == before
        with Session(service.engine) as session:
            assert session.get(AITask, task).status == 'completed'
    finally:
        reloaded.close()


@pytest.mark.parametrize('changes', [dict(verified=False), dict(cancelled=False), dict(status='unknown'),
    dict(source='web_click'), dict(booking_id=''), dict(date='2030-02-30'), dict(end_time='07:00')])
def test_library_unverified_or_invalid_cancellation_cannot_become_receipt(service, changes):
    scope, _ = binding(service)
    assert not service._record_campus_receipt(scope, 'library_cancel', dict(library_result(), **changes), 'bad-cancel')
    assert service.ai_chat_session(scope)['operation_receipts'] == []


def test_library_query_absence_requires_complete_verified_coverage(service):
    scope, _ = binding(service)
    value = dict(library_result(), status='absent', items=[], absence_verified=True)
    assert not service._record_campus_receipt(scope, 'library_query', value, 'partial-query')
    value['complete_verified'] = True
    assert service._record_campus_receipt(scope, 'library_query', value, 'complete-query')
    row = service.ai_chat_session(scope)['operation_receipts'][0]
    assert row['absence_verified'] and row['complete_verified'] and row['count'] == 0


def test_verified_library_pending_review_is_recorded_without_claiming_reservation_success(service):
    scope, _ = binding(service)
    value = dict(library_result(), status='verified', cancelled=False, reserved=False,
                 business_status='awaiting_review', submitted=True)
    assert service._record_campus_receipt(scope, 'library_reserve', value, 'pending-review')
    row = service.ai_chat_session(scope)['operation_receipts'][0]
    assert row['business_status'] == 'awaiting_review'
    assert not service._record_campus_receipt(scope, 'library_reserve', dict(value, verified=False), 'unknown')


def test_verified_early_end_receipt_survives_reload_and_keeps_its_distinct_action(service):
    scope, _ = binding(service)
    result = dict(library_result(), status='verified', ended=True,
                  cancellation_mode='end_early', business_status='ended')
    assert service._record_campus_receipt(scope, 'library_cancel', result, 'end-owned')
    row = service.ai_chat_session(scope)['operation_receipts'][0]
    assert row['ended'] and row['cancellation_mode'] == 'end_early' and row['business_status'] == 'ended'
    assert not service._record_campus_receipt(scope, 'library_cancel', dict(result, ended=False), 'end-unknown')


def existing_library_result():
    return dict(library_result(), status='verified', existing_booking=True, reserved=True,
                cancelled=False, auth_verified=True, complete_verified=True, submitted=False,
                business_status='approved', seat_id='101', area_id='201')


def test_existing_booking_receipt_is_trusted_persisted_and_keeps_old_task_terminal(service, tmp_path):
    scope, task = binding(service)
    before = service.ai_chat_session(scope)['messages']
    value = dict(existing_library_result(), token='private-token', uuid='private-uuid', owner='private-account')
    assert service._record_campus_receipt(scope, 'library_reserve', value, 'existing-owned')
    assert service._record_campus_receipt(scope, 'library_reserve', value, 'existing-owned')
    reloaded = DashboardService(service.engine, archive_root=tmp_path / 'reload-existing',
                                settings_store=SettingsStore(tmp_path / 'reload-existing/settings.json'))
    try:
        records = reloaded.ai_chat_session(scope)['operation_receipts']
        assert len(records) == 1
        row = records[0]
        assert row['existing_booking'] and row['auth_verified'] and row['complete_verified'] and row['reserved']
        assert row['submitted'] is False and row['seat_id'] == '101' and row['area_id'] == '201'
        assert row['booking_id'] == '987654' and row['business_status'] == 'approved'
        assert 'private-' not in __import__('json').dumps(records)
        assert reloaded.ai_chat_session(scope)['messages'] == before
        with Session(service.engine) as session:
            assert session.get(AITask, task).status == 'completed'
    finally:
        reloaded.close()


@pytest.mark.parametrize('change', [dict(verified=False), dict(auth_verified=False), dict(complete_verified=False),
    dict(reserved=False), dict(submitted=True), dict(submitted=None), dict(status='unknown'),
    dict(business_status='awaiting_review'), dict(business_status='ended'), dict(source='web_click'),
    dict(seat_id=''), dict(area_id=''), dict(seat_id='bad'), dict(area_id='bad'), dict(booking_id='1' * 17)])
def test_existing_booking_receipt_rejects_unverified_partial_or_new_write(service, change):
    scope, _ = binding(service)
    assert not service._record_campus_receipt(scope, 'library_reserve', dict(existing_library_result(), **change), 'invalid-existing')
    assert service.ai_chat_session(scope)['operation_receipts'] == []


@pytest.mark.parametrize('action', ['library_query', 'library_cancel'])
def test_existing_marker_cannot_impersonate_query_or_cancel_receipt(service, action):
    scope, _ = binding(service)
    assert not service._record_campus_receipt(scope, action, existing_library_result(), 'wrong-action')
