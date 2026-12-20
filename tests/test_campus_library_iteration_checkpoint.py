"""实机连续迭代不能重新提交未知写或未取消的成功预约。"""
import json
import sqlite3
import pytest
from scripts.verify_library_reserve_cancel_macos import TARGET, previous_attempt_finished
from scripts.verify_library_reserve_cancel_macos import new_booking_from_results

@pytest.mark.parametrize('state', ['unknown', 'sending', 'success_without_cancel', 'cancel_wrong_owner', 'cancel_wrong_seat', 'cancel_unknown', 'cancel_verified'])
def test_iteration_requires_verified_same_target_cancellation(state):
    command = dict(TARGET, owner_fingerprint='owner')
    result = dict(status='verified', verified=True, reserved=True, booking_id='123')
    if state in ('unknown', 'sending'):
        result.update(status=state, verified=False)
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE operations(command TEXT,result TEXT)')
        # 旧版本的操作账可能没有 command；保持原账，不影响后续已核验取消。
        db.execute('INSERT INTO operations VALUES(?,?)', (None, json.dumps(result)))
        db.execute('INSERT INTO operations VALUES(?,?)', ('invalid-json', json.dumps(result)))
        if state.startswith('cancel_'):
            target = dict(command, booking_id='123')
            cancelled = dict(status='verified', verified=True, cancelled=True, booking_id='123')
            if state == 'cancel_wrong_owner': target['owner_fingerprint'] = 'different'
            if state == 'cancel_wrong_seat': target['seat_id'] = '999'
            if state == 'cancel_unknown': cancelled.update(status='unknown', verified=False)
            db.execute('INSERT INTO operations VALUES(?,?)', (json.dumps(target), json.dumps(cancelled)))
        assert previous_attempt_finished(db, (json.dumps(result), json.dumps(command))) is (state == 'cancel_verified')

@pytest.mark.parametrize('result,allowed', [
    (dict(status='failed', submitted=False), True),
    (dict(status='failed', submitted=True, rejection_verified=True), True),
    (dict(status='failed', submitted=True), False),
    (dict(status='unknown', submitted=False), False),
])
def test_iteration_only_accepts_explicit_failed_attempt(result, allowed):
    with sqlite3.connect(':memory:') as db:
        assert previous_attempt_finished(db, (json.dumps(result), json.dumps(TARGET))) is allowed


def test_only_this_round_new_booking_can_be_cancelled_with_same_slot_history():
    new = dict(TARGET, booking_id='new', business_status='approved')
    old = dict(TARGET, booking_id='old', business_status='ended')
    records = dict(status='ready', source='library_platform_api', verified=True, auth_verified=True,
                   complete_verified=True, has_more=False, items=[old, new])
    execution = dict(new, verified=True, reserved=True, submitted=True)
    assert new_booking_from_results(records, [execution]) == new


@pytest.mark.parametrize('change', [dict(submitted=False), dict(existing_booking=True),
    dict(verified=False), dict(seat_id='other'), dict(booking_id='old')])
def test_existing_or_unverified_receipt_never_authorizes_cancelling_user_booking(change):
    new = dict(TARGET, booking_id='new', business_status='approved')
    records = dict(status='ready', source='library_platform_api', verified=True, auth_verified=True,
                   complete_verified=True, has_more=False, items=[new])
    execution = dict(new, verified=True, reserved=True, submitted=True)
    execution.update(change)
    with pytest.raises(RuntimeError):
        new_booking_from_results(records, [execution])


@pytest.mark.parametrize('change', [dict(auth_verified=False), dict(complete_verified=False),
    dict(has_more=True), dict(source='other')])
def test_incomplete_or_untrusted_query_cannot_authorize_test_cancellation(change):
    new = dict(TARGET, booking_id='new', business_status='approved')
    records = dict(status='ready', source='library_platform_api', verified=True, auth_verified=True,
                   complete_verified=True, has_more=False, items=[new])
    records.update(change)
    with pytest.raises(RuntimeError):
        new_booking_from_results(records, [dict(new, verified=True, reserved=True, submitted=True)])
