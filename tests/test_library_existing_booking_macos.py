"""固定已有预约的本机验收门禁；全部为隔离夹具，没有真实业务请求。"""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import os
import sqlite3
import sys

import pytest

from scripts import verify_library_existing_booking_macos as verification


def records():
    return dict(status='ready', verified=True, auth_verified=True, complete_verified=True,
                source='library_platform_api', has_more=False, date=verification.TARGET['date'],
                coverage=dict(account_verified=True, begin_date=verification.TARGET['date'],
                              end_date=verification.TARGET['date']),
                items=[dict(verification.EXACT, booking_id=verification.TARGET['booking_id'],
                            business_status='approved', ended=False)])


def completed():
    result = dict(verification.EXACT, operation='library_reserve', existing_booking=True, status='verified',
                  verified=True, reserved=True, auth_verified=True, complete_verified=True, submitted=False,
                  business_status='approved', source='library_platform_api', booking_id=verification.TARGET['booking_id'])
    receipt = dict(result, action='library_reserve', source='campus_native')
    return dict(task_id='original-task', session_id='session-1', status='completed',
                waiting_confirmation=False, execution_results=[result],
                local_record=dict(trace_persisted=True, reply_persisted=True, receipts=[receipt]))


def test_fixed_target_requires_complete_official_personal_record():
    assert verification.verified_existing_record(records())['booking_id'] == '5048345'
    assert verification.TARGET == dict(scenario='library_today_existing', date='2026-12-20', start='21:00',
        end='22:30', booking_id='5048345', seat='LB2-M-001', area='B200-中区（M）', seat_id='3494', area_id='36')


@pytest.mark.parametrize('change', [dict(status='unknown'), dict(verified=False), dict(auth_verified=False),
    dict(complete_verified=False), dict(has_more=True), dict(has_more=None), dict(source='web_click'),
    dict(date='2026-12-21'), dict(coverage={}), dict(items=[])])
def test_incomplete_or_foreign_list_cannot_start_fixed_acceptance(change):
    with pytest.raises(RuntimeError):
        verification.verified_existing_record(dict(records(), **change))


@pytest.mark.parametrize('change', [dict(booking_id='123'), dict(seat_id='123'), dict(area_id='123'),
    dict(start_time='20:00'), dict(end_time='22:00'), dict(business_status='ended'), dict(ended=True)])
def test_inexact_or_invalid_existing_record_is_rejected(change):
    value = records()
    value['items'][0].update(change)
    with pytest.raises(RuntimeError):
        verification.verified_existing_record(value)


def test_duplicate_exact_targets_cannot_be_filtered_into_success():
    value = records()
    value['items'].append(dict(value['items'][0], booking_id='123', business_status='rejected'))
    with pytest.raises(RuntimeError):
        verification.verified_existing_record(value)


def test_completion_requires_real_trace_receipt_and_unchanged_ledger(monkeypatch):
    ledger = dict(operations=dict(count=2, sha256='isolated-hash'))
    monkeypatch.setattr(verification, 'write_ledger_snapshot', lambda: ledger)
    result = verification.verify_completion(completed(), records(), records(), ledger)
    assert result['verified'] and result['existing_booking'] and result['submitted'] is False
    assert result['original_bookings_retained'] and result['write_ledger_unchanged']
    monkeypatch.setattr(verification, 'write_ledger_snapshot', lambda: {})
    with pytest.raises(RuntimeError, match='写账'):
        verification.verify_completion(completed(), records(), records(), ledger)


@pytest.mark.parametrize('path,key,value', [
    ('', 'status', 'failed'), ('', 'waiting_confirmation', True),
    ('local_record', 'trace_persisted', False), ('local_record', 'reply_persisted', False),
    ('execution_results', 'existing_booking', False), ('execution_results', 'auth_verified', False),
    ('execution_results', 'submitted', True), ('execution_results', 'booking_id', '123'),
    ('receipts', 'complete_verified', False), ('receipts', 'seat_id', '123')])
def test_completion_never_claims_unverified_or_new_booking(monkeypatch, path, key, value):
    monkeypatch.setattr(verification, 'write_ledger_snapshot', lambda: {})
    status = completed()
    target = status if not path else status['local_record'] if path == 'local_record' else (
        status['execution_results'][0] if path == 'execution_results' else status['local_record']['receipts'][0])
    target[key] = value
    with pytest.raises(RuntimeError):
        verification.verify_completion(status, records(), records(), {})


def test_original_other_booking_must_remain_in_after_list(monkeypatch):
    monkeypatch.setattr(verification, 'write_ledger_snapshot', lambda: {})
    before = records()
    before['items'].append(dict(verification.EXACT, booking_id='existing-other', seat='LB2-M-002', business_status='approved'))
    with pytest.raises(RuntimeError, match='原有预约'):
        verification.verify_completion(completed(), before, records(), {})


def test_write_ledger_snapshot_reads_unknown_rows_without_exposing_them(tmp_path, monkeypatch):
    monkeypatch.setattr(verification, 'PROFILE', tmp_path)
    directory = tmp_path / 'library-capabilities'
    directory.mkdir()
    path = directory / 'operations.sqlite3'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE operations(identity TEXT,result TEXT)')
        db.execute('INSERT INTO operations VALUES(?,?)', ('old-unknown', json.dumps(dict(status='unknown', token='private-token'))))
    original = path.read_bytes()
    result = verification.write_ledger_snapshot()
    assert result['operations']['count'] == 1 and len(result['operations']['sha256']) == 64
    assert 'private-token' not in json.dumps(result) and path.read_bytes() == original


@pytest.fixture
def fake_app(tmp_path, monkeypatch):
    import scripts.verify_library_reserve_cancel_macos as existing_verification
    import sjtu_learning_assistant.campus_web_automation as automation
    from sjtu_learning_assistant.campus_library_business_execution import MARKER
    profile = tmp_path / 'profile'
    profile.mkdir()
    evidence = tmp_path / 'local-evidence'
    candidate = tmp_path / 'candidate'
    candidate.mkdir()
    manifest_dir = tmp_path / 'candidate-evidence'
    manifest_dir.mkdir()
    (candidate / 'location.json').write_text(json.dumps(dict(evidence=str(manifest_dir))))
    hashes = {name: hashlib.sha256((verification.PROJECT / name).read_bytes()).hexdigest()
              for name in verification.SOURCE_FILES}
    (manifest_dir / 'manifest.json').write_text(json.dumps(dict(source_sha256=hashes)))
    monkeypatch.setattr(verification, 'PROFILE', profile)
    monkeypatch.setattr(verification, 'EVIDENCE', evidence)
    monkeypatch.setattr(verification, 'write_ledger_snapshot', lambda: {})
    monkeypatch.setattr(existing_verification, 'verified_application', lambda candidate:
                        dict(installed_gui_pid=123, executable_sha256='isolated-exe'))
    class FixedDate:
        @staticmethod
        def now(zone):
            return datetime(2026, 12, 20, 20, 30, tzinfo=zone)
    monkeypatch.setattr(verification, 'datetime', FixedDate)
    calls = []
    class Client:
        def call(self, operation, arguments, scope):
            calls.append((operation, deepcopy(arguments), scope))
            if operation == 'library_query':
                return records()
            if operation == 'test_ai_library_business_start':
                return dict(task_id='original-task', session_id='session-1', started=True)
            if operation == 'test_ai_library_business_status':
                return completed()
            if operation == 'test_ai_library_business_open':
                return dict(task_id='original-task', dispatched=True)
            pytest.fail('禁止其他业务请求：' + operation)
    monkeypatch.setattr(automation, 'CampusWebClient', lambda root: Client())
    def run(action):
        monkeypatch.setattr(sys, 'argv', ['verify-existing', action, '--candidate', str(candidate)])
        verification.main()
    return run, calls, profile / MARKER, evidence


def test_main_only_starts_actual_app_ai_then_reads_original_task_and_preserves_evidence(fake_app):
    run, calls, marker, evidence = fake_app
    run('start')
    assert [row[0] for row in calls] == ['library_query', 'test_ai_library_business_start']
    assert json.loads(marker.read_text()) == verification.TARGET
    assert marker.is_file() and not marker.is_symlink()
    if os.name == 'posix':
        assert marker.stat().st_mode & 0o777 == 0o600
    with pytest.raises(RuntimeError, match='已有持久'):
        run('start')
    run('status')
    assert json.loads((evidence / 'verification.json').read_text())['write_ledger_unchanged']
    run('open')
    run('cleanup')
    assert not marker.exists() and (evidence / 'start-intent.json').exists()
    assert (evidence / 'before-bookings.json').exists() and (evidence / 'status.json').exists()
    assert all(row[0] in {'library_query', 'test_ai_library_business_start',
                         'test_ai_library_business_status', 'test_ai_library_business_open'} for row in calls)
    assert all('nonce' not in json.dumps(row) and 'cancel' not in row[0] for row in calls)


@pytest.mark.parametrize('action', ['confirm', 'cancel', 'reserve'])
def test_cli_exposes_no_write_or_confirmation_entry(fake_app, action):
    run, calls, _, _ = fake_app
    with pytest.raises(SystemExit):
        run(action)
    assert not calls
