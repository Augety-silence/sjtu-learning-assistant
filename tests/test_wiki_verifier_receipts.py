"""被Agent拒绝的付费回答仍留在私有验证回执，不隐式重试。"""
from unittest.mock import Mock

import pytest

from scripts.verify_wiki_retrieval import RecordingClient


@pytest.mark.parametrize('method', ['chat_completion', 'chat_completion_stream'])
def test_paid_reply_is_snapshotted_before_runtime_changes_or_rejects_it(method):
    body = dict(content='原MD比较表格的直接引文需要核验。', tool_calls=[])
    backend = Mock()
    getattr(backend, method).return_value = body
    recording = RecordingClient(backend)
    reply = getattr(recording, method)([dict(role='user', content='对照两份资料')])
    reply['content'] = '引用未通过'
    assert recording.responses[0]['content'] == '原MD比较表格的直接引文需要核验。'
    assert getattr(backend, method).call_count == 1
    assert len(recording.requests) == len(recording.responses) == 1


def test_interrupted_paid_fragment_and_exception_are_preserved_without_retry():
    backend = Mock()
    error = RuntimeError('合成超时')
    error.partial_response = dict(content='已接收的付费片段')
    backend.chat_completion_stream.side_effect = error
    recording = RecordingClient(backend)
    with pytest.raises(RuntimeError) as caught:
        recording.chat_completion_stream([dict(role='user', content='读取资料')])
    assert caught.value is error and backend.chat_completion_stream.call_count == 1
    assert recording.responses == [dict(error_type='RuntimeError', partial_response=error.partial_response)]
