"""转录读取必须绑定原UUID、有效正文和本轮原生会话证明。"""
from unittest.mock import Mock

import pytest

from sjtu_learning_assistant.sjtu_transcription import NativeSchoolRecordingBackend

TASK = '72348713-bbe4-45ce-8011-1afa307feeb0'
OTHER = '0d038de4-5e09-4a63-b9c4-8fe0ce2f1a32'


def reply(rows, **changes):
    return dict(status='ready', task_id=TASK, read_only=True,
                auth_verified=True, verified=len(rows) == 1, rows=rows, **changes)


def binding(result):
    snapshot = Mock(side_effect=AssertionError('读取旧任务不得取出Cookie或重新上传'))
    reader = Mock(return_value=result)
    return NativeSchoolRecordingBackend(snapshot, reader), reader


def test_exact_native_task_can_return_complete_unmodified_original():
    text = '原始正文\n' * 12000
    backend, reader = binding(reply([dict(id=TASK, dealMark=2, originalText=text)]))
    output = backend.poll(TASK)
    assert output['status'] == 'completed'
    assert output['original_text'] == text.strip()
    assert output['source'] == 'native_transcription_api'
    reader.assert_called_once_with(TASK)


def test_completed_empty_is_not_claimed_as_still_processing_or_published():
    backend, _ = binding(reply([dict(id=TASK, dealMark='2', originalText='')]))
    output = backend.poll(TASK)
    assert output == dict(status='pending', task_id=TASK,
                          remote_state='completed_empty', error_code='school_result_empty')


@pytest.mark.parametrize('rows,code', [
    ([], 'school_task_not_visible'),
    ([dict(id=TASK), dict(id=TASK)], 'school_task_ambiguous'),
    ([dict(id=OTHER, dealMark=2, originalText='其他录音')], 'school_receipt_mismatch'),
])
def test_absent_duplicate_or_other_task_cannot_supply_original(rows, code):
    backend, _ = binding(reply(rows))
    output = backend.poll(TASK)
    assert output['status'] == 'pending' and output['error_code'] == code
    assert 'original_text' not in output


@pytest.mark.parametrize('result,code', [
    (dict(status='needs_login', task_id=TASK, category='authentication'), 'school_login_required'),
    (dict(status='too_large', task_id=TASK, category='too_large'), 'school_result_too_large'),
    (dict(status='ready', task_id=OTHER), 'school_response_format'),
])
def test_unverified_or_oversized_result_is_preserved_for_later_read(result, code):
    backend, _ = binding(result)
    assert backend.poll(TASK)['error_code'] == code


def test_receipt_mismatch_never_reaches_native_reader():
    backend, reader = binding({})
    receipt = dict(version=1, provider='sjtu', request_id='existing-request-001',
                   task_id=OTHER, session_scope='a' * 64, audio_sha256='b' * 64)
    assert backend.poll(TASK, receipt)['error_code'] == 'school_receipt_mismatch'
    reader.assert_not_called()


def test_restart_reads_same_uuid_again_without_submit():
    result = reply([dict(id=TASK, dealMark='2', originalText='已完成正文')])
    first, first_reader = binding(result)
    restarted, next_reader = binding(result)
    assert first.poll(TASK) == restarted.poll(TASK)
    first_reader.assert_called_once_with(TASK)
    next_reader.assert_called_once_with(TASK)
