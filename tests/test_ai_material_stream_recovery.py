"""真实 Wiki/原 MD 读取后的流中断恢复；不新读取，不执行业务写入。"""
import json

import pytest

from sjtu_learning_assistant.agent_runtime import AgentLoop, AgentPreset, ReadOnlyToolRegistry
from sjtu_learning_assistant.ai_classifier import AIClassificationError
from test_wiki_retrieval_route import corpus, catalog, call, TOOLS


@pytest.mark.parametrize('outcome', ['completed', 'failed', 'empty_failure', 'new_read', 'new_write'])
@pytest.mark.parametrize('category', ['timeout', 'network'])
def test_original_read_answer_recovers_once_without_repeating_body_reads(corpus, outcome, category):
    knowledge, wiki, _ = corpus
    item = catalog(wiki)
    concept = item['topics'][0]['id']
    events = []

    class Client:
        supports_streaming = True
        calls = 0
        requests = []
        def chat_completion_stream(self, messages, **kwargs):
            self.calls += 1
            self.requests.append(json.loads(json.dumps(messages)))
            if self.calls == 1:
                return call('browse_knowledge_wiki', term_id='term:30', course_id='DB1')
            if self.calls == 2:
                return call('browse_knowledge_wiki', page_id=concept)
            assert any('WHERE 条件对应选择运算' in str(row.get('content')) for row in messages)
            if self.calls == 4 and outcome == 'completed':
                assert not kwargs.get('tools')
                assert any('不重读文件' in str(row.get('content')) for row in messages)
                return dict(content='选择运算按条件过滤行，与 WHERE 查询对应。')
            if self.calls == 4 and outcome == 'new_read':
                return call('read_compiled_knowledge', document_id='new-document')
            if self.calls == 4 and outcome == 'new_write':
                return call('native_calendar_save', title='未授权写入', request_id='invalid')
            if self.calls == 4 and outcome == 'empty_failure':
                raise AIClassificationError('模拟恢复请求无输出中断', category=category)
            kwargs['on_delta']('content', '选择运算按条件过滤行。' if self.calls == 3 else 'WHERE 对应选择运算。')
            error = AIClassificationError('模拟流中断', category=category)
            error.emitted_output = True
            raise error

    client = Client()
    result = AgentLoop(client, ReadOnlyToolRegistry(None, compiled_knowledge=knowledge),
        AgentPreset('test', '测试', '', TOOLS, '')).run(
            [dict(role='user', content='解释选择运算')], user_text='解释选择运算',
            max_tokens=600, temperature=0, event_callback=lambda k, p: events.append((k, p)))
    assert result.status == ('completed' if outcome == 'completed' else 'failed') and client.calls == 4
    names = [row['tool_name'] for row in result.tool_runs]
    assert len([row for row in result.tool_runs if row['tool_name'] == 'browse_knowledge_wiki'
        and row['phase'] == 'model']) == 2
    assert names.count('read_compiled_knowledge') == 2
    assert all(row['status'] == 'ok' for row in result.tool_runs)
    assert len([p for k, p in events if k == 'status' and p.get('reason') ==
        '答案流中断，保留已读正文并重新整理回答']) == 1
    if outcome == 'completed':
        assert '与 WHERE 查询对应' in result.content and '未完成内容' not in result.content
        assert '关系.pdf.md' in result.content and 'SQL.pdf.md' in result.content
    elif outcome == 'failed':
        assert 'WHERE 对应选择运算' in result.content and '未完成内容' in result.content
    elif outcome == 'empty_failure':
        assert '选择运算按条件过滤行' in result.content and '未完成内容' in result.content
    else:
        assert '新增工具调用未执行' in result.content


@pytest.mark.parametrize('snapshot', [None, {}, {'content': None}, {'content': ''}])
def test_streamed_exception_preserves_text_snapshot_and_is_never_zero_output_retry(snapshot):
    class Client:
        supports_streaming = True
        def chat_completion_stream(self, messages, **kwargs):
            kwargs['on_delta']('content', '已读资料的未完成答案')
            error = AIClassificationError('模拟连接中断', category='network')
            error.partial_response = snapshot
            raise error
    loop = AgentLoop(Client(), ReadOnlyToolRegistry(None), AgentPreset('test', '测试', '', (), ''))
    with pytest.raises(AIClassificationError) as raised:
        loop._call_model([dict(role='user', content='问题')], [], 500, 0, None)
    assert raised.value.emitted_output is True
    assert raised.value.partial_response['content'] == '已读资料的未完成答案'
