"""只压缩模型历史输入，保留持久账本与本轮完整知识证据。"""
import json
from copy import deepcopy
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from sqlalchemy.orm import Session

from sjtu_learning_assistant.agent_runtime import AgentLoop
from sjtu_learning_assistant.ai_classifier import AIClassificationError
from sjtu_learning_assistant.dashboard_service import HISTORY_MESSAGE_LIMIT, pack_chat_history
from sjtu_learning_assistant.models import AIChatMessage
import test_ai_chat as chat_fixtures
from test_wiki_retrieval_route import corpus, deque_runtime


def short_history(rounds):
    return [(role, f'{label} {number}') for number in range(rounds)
        for role, label in [('user', '旧问题'), ('assistant', '旧任务未完成')]]


def test_short_history_is_limited_by_message_count_even_below_character_budget():
    original = short_history(40)
    before = deepcopy(original)
    packed, omitted = pack_chat_history(original)
    assert len(packed) == HISTORY_MESSAGE_LIMIT == 20
    assert omitted == 60 and packed[0]['role'] == 'user'
    assert [item['content'] for item in packed] == [text for _, text in original[-20:]]
    assert original == before


def test_many_short_history_messages_reproduce_the_actual_finalizing_capacity_error(corpus):
    history = [dict(role=role, content=text) for role, text in short_history(28)]
    actual = AgentLoop.run
    def inject(self, messages, **kwargs):
        return actual(self, [*history, *messages], **kwargs)
    with patch.object(AgentLoop, 'run', inject):
        with pytest.raises(AIClassificationError, match='本轮上下文容量已达到上限'):
            deque_runtime(corpus, '课程资料包含双端队列定义和练习，未写明老师的考试范围。')


def test_bounded_history_keeps_both_current_originals_and_reaches_model(corpus):
    original = short_history(28)
    packed, omitted = pack_chat_history(original)
    actual = AgentLoop.run
    def inject(self, messages, **kwargs):
        return actual(self, [*packed, *messages], **kwargs)
    with patch.object(AgentLoop, 'run', inject):
        result, client, _, ids = deque_runtime(corpus,
            '课程资料包含双端队列定义和练习，未写明老师的考试范围。')
    assert omitted > 0 and result.status == 'completed'
    assert len(client.requests) == 1
    reads = [row for row in result.tool_runs if row['tool_name'] == 'read_compiled_knowledge']
    assert len(reads) == 2 and {row['arguments_summary']['document_id'] for row in reads} == set(ids)
    request = client.requests[0]
    assert len(request) <= 64
    payload = json.dumps(request, ensure_ascii=False)
    assert '双端队列排序练习' in payload and 'addFront、addRear、removeFront、removeRear' in payload
    assert '课程资料包含双端队列定义和练习' in result.content


@pytest.fixture
def history_context():
    context = chat_fixtures.AIChatHistoryTests('runTest')
    context.setUp()
    try:
        yield context
    finally:
        context.tearDown()


def test_recent_input_is_bounded_without_deleting_original_history(history_context):
    context = history_context
    chat = context.service.ai_chat_new('deepseek-chat', 'standard', 'general')
    before = []
    with Session(context.engine) as session, session.begin():
        for index, (role, text) in enumerate(short_history(40), 1):
            message = AIChatMessage(session_id=chat['id'], sequence=index, role=role,
                content=text, model='deepseek-chat', created_at=datetime.now(timezone.utc))
            session.add(message)
            before.append((role, text))
    result = context.service.ai_chat_send(chat['id'], '查看当前学习进度，旧问题先放着',
        'deepseek-chat', 'standard', 'general')
    request = chat_fixtures.FakeAIClient.requested_messages[-1]
    history = [row for row in request if row['role'] in {'user', 'assistant'}]
    assert len(history) <= 21
    assert any('不会自动成为本轮待办或并行任务' in str(row.get('content')) for row in request)
    with Session(context.engine) as session:
        saved = session.query(AIChatMessage).filter_by(session_id=chat['id']).order_by(AIChatMessage.sequence).all()
        assert [(row.role, row.content) for row in saved[:80]] == before
        assert len(saved) == 82
    assert result['user_message']['content'] == '查看当前学习进度，旧问题先放着'
