"""真实二进制提议、确认、预览、冲突、备份、助手/MCP权限链。"""
import json
from pathlib import Path
import io

import pytest
from docx import Document
from sqlalchemy import create_engine

from sjtu_learning_assistant.ai_workspace import AIWorkspace, AIFileChangeStore, AIWorkspaceError
from sjtu_learning_assistant.office_workspace import propose_office, office_change_payload, inspect_workspace_office
from sjtu_learning_assistant.agent_runtime.tools import ReadOnlyToolRegistry, AgentToolError
from sjtu_learning_assistant.agent_runtime.presets import PresetLoader
from sjtu_learning_assistant.agent_runtime.loop import AgentLoop
from sjtu_learning_assistant.mcp_server import MCPServer
from tests.test_office_documents import word_spec


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / 'workspace'; root.mkdir()
    return AIWorkspace(root, changes_dir=tmp_path/'changes')


def test_office_creation_is_pending_previewable_and_only_writes_on_confirmation(workspace):
    change = propose_office(workspace, 'notes/复习.docx', mode='create', document=word_spec())
    assert change['status'] == 'pending' and not (workspace.root/'notes/复习.docx').exists()
    assert 'binary_content' not in change and 'new_content' not in change
    store = AIFileChangeStore(workspace.changes_dir)
    _, data, artifact = office_change_payload(store, change['change_id'], current_root=str(workspace.root))
    assert len(Document(io.BytesIO(data)).tables) == 1 and artifact['format'] == 'docx'
    applied = store.apply(change['change_id'], current_root=str(workspace.root))
    assert applied['status'] == 'applied'
    assert (workspace.root/'notes/复习.docx').read_bytes() == data
    assert store.apply(change['change_id'], current_root=str(workspace.root)) == applied


@pytest.mark.parametrize("streaming", [False, True])
def test_office_repair_retains_single_leading_system_and_generates_real_preview(workspace, streaming):
    from copy import deepcopy
    from sjtu_learning_assistant.ai_classifier import OpenAIClassificationClient
    import httpx
    requests = []

    def reply(request):
        body = json.loads(request.content)
        requests.append(deepcopy(body))
        roles = [i for i, value in enumerate(body['messages']) if value['role'] == 'system']
        assert roles == [0]
        if len(requests) == 1:
            message = {'role':'assistant', 'content':'这里是复习计划文本。'}
        elif len(requests) == 2:
            assert body['messages'][-1]['role'] == 'user'
            message = {'role':'assistant', 'content':'正在生成文件。', 'tool_calls':[
                {'id':'office-create', 'type':'function', 'function':{'name':'propose_office_document',
                 'arguments':json.dumps({'path':'review.docx', 'mode':'create', 'document':word_spec()})}}]}
        else:
            message = {'role':'assistant', 'content':'已生成预览，等待确认保存。'}
        if body.get('stream'):
            delta = {key:value for key,value in message.items() if key != 'role'}
            if 'tool_calls' in delta:
                delta['tool_calls'] = [dict(item, index=i) for i,item in enumerate(delta['tool_calls'])]
            payload = {'choices':[{'delta':delta, 'finish_reason':'stop'}]}
            return httpx.Response(200, text='data: '+json.dumps(payload)+'\n\ndata: [DONE]\n\n',
                                  headers={'Content-Type':'text/event-stream'})
        return httpx.Response(200, json={'choices':[{'message':message, 'finish_reason':'stop'}]})

    engine = create_engine('sqlite://')
    client = OpenAIClassificationClient(api_key='synthetic-key', model='deepseek-chat',
        base_url='https://models.example.org/v1', transport=httpx.MockTransport(reply), limiter=lambda:None)
    client.supports_streaming = streaming
    try:
        registry = ReadOnlyToolRegistry(engine, workspace=workspace)
        result = AgentLoop(client, registry, PresetLoader().get('general')).run(
            [{'role':'system', 'content':'按用户要求调用生成工具。'},
             {'role':'user', 'content':'生成一份 Word 复习计划。'}],
            user_text='生成一份 Word 复习计划。', max_tokens=800, temperature=0)
        assert len(requests) == 3 and result.status == 'completed'
        assert any(item['tool_name'] == 'propose_office_document' and item['status'] == 'ok'
                   for item in result.tool_runs)
        changes = list(workspace.changes_dir.glob('*.json'))
        assert len(changes) == 1 and json.loads(changes[0].read_text())['status'] == 'pending'
        assert not (workspace.root / 'review.docx').exists()
    finally:
        client.close()
        engine.dispose()


@pytest.mark.parametrize('format_name,path,document', [
    ('Word', 'review.docx', word_spec()),
    ('PowerPoint', 'review.pptx', {'title': '复习计划', 'slides': [
        {'title': '每日安排', 'blocks': [{'type': 'paragraph', 'text': '下周三考试，按天复习。'}]}]}),
    ('Excel', 'review.xlsx', {'title': '复习计划', 'sheets': [
        {'name': '每日安排', 'rows': [['日期', '任务'], ['下周三', '考试']]}]}),
])
def test_office_study_plan_retains_document_workflow_and_caller_context(workspace, format_name, path, document):
    from copy import deepcopy

    class Client:
        def __init__(self):
            self.requests = []

        def chat_completion(self, messages, **kwargs):
            self.requests.append(deepcopy(messages))
            assert [i for i, item in enumerate(messages) if item['role'] == 'system'] == [0]
            assert '用户给定下周三考试' in messages[0]['content']
            assert not any('本轮用户要求复习计划' in str(item.get('content')) for item in messages)
            if len(self.requests) == 1:
                return {'content': '正在生成文件。', 'tool_calls': [
                    {'id': 'office-plan', 'type': 'function', 'function': {
                        'name': 'propose_office_document', 'arguments': json.dumps({
                            'path': path, 'mode': 'create', 'document': document})}}]}
            return {'content': '已生成预览，等待确认保存。'}

    engine = create_engine('sqlite://')
    try:
        client = Client()
        request = f'生成一份 {format_name} 复习计划，下周三考试。'
        result = AgentLoop(client, ReadOnlyToolRegistry(engine, workspace=workspace),
                           PresetLoader().get('general')).run(
            [{'role': 'system', 'content': '用户给定下周三考试，保留每日安排。'},
             {'role': 'user', 'content': request}],
            user_text=request, max_tokens=800, temperature=0)
        assert result.status == 'completed' and len(client.requests) == 2
        assert any(item['tool_name'] == 'propose_office_document' and item['status'] == 'ok'
                   for item in result.tool_runs)
        changes = list(workspace.changes_dir.glob('*.json'))
        assert len(changes) == 1 and json.loads(changes[0].read_text())['status'] == 'pending'
        assert not (workspace.root / path).exists()
    finally:
        engine.dispose()


def test_conflict_rejection_and_workspace_switch_never_overwrite(workspace):
    change = propose_office(workspace, 'new.docx', mode='create', document=word_spec())
    (workspace.root/'new.docx').write_bytes(b'user-created')
    store = AIFileChangeStore(workspace.changes_dir)
    assert store.apply(change['change_id'], current_root=str(workspace.root))['status'] == 'conflict'
    assert (workspace.root/'new.docx').read_bytes() == b'user-created'
    next_change = propose_office(workspace, 'other.docx', mode='create', document=word_spec())
    assert store.reject(next_change['change_id'])['status'] == 'rejected'
    assert store.apply(next_change['change_id'], current_root=str(workspace.root))['status'] == 'rejected'
    third = propose_office(workspace, 'third.docx', mode='create', document=word_spec())
    assert store.apply(third['change_id'], current_root='/invalid')['status'] == 'conflict'


def test_xml_edit_backs_up_original_and_tampered_binary_never_applies(workspace):
    store = AIFileChangeStore(workspace.changes_dir)
    first = propose_office(workspace, 'review.docx', mode='create', document=word_spec())
    store.apply(first['change_id'], current_root=str(workspace.root))
    original = (workspace.root/'review.docx').read_bytes()
    xml = inspect_workspace_office(workspace, 'review.docx', 'word/document.xml')['xml']
    second = propose_office(workspace, 'review.docx', mode='edit_xml', xml_edits=[{'part':'word/document.xml','xml':xml.replace('线性规划','整数规划')}])
    assert store.apply(second['change_id'], current_root=str(workspace.root))['status'] == 'applied'
    assert (workspace.changes_dir/'backups'/second['change_id']/'review.docx').read_bytes() == original
    third = propose_office(workspace, 'tampered.docx', mode='create', document=word_spec())
    path = workspace.changes_dir/(third['change_id']+'.json')
    raw = json.loads(path.read_text(encoding='utf-8')); raw['binary_content'] = 'aW52YWxpZA=='
    path.write_text(json.dumps(raw), encoding='utf-8', newline='\n')
    assert store.apply(third['change_id'], current_root=str(workspace.root))['status'] == 'failed'
    assert not (workspace.root/'tampered.docx').exists()


@pytest.mark.parametrize('path', ['../outside.docx', '/outside.docx', '.private.docx', 'http://example.com/output.docx', 'fake.txt'])
def test_paths_cannot_escape_or_masquerade_as_text(workspace, path):
    with pytest.raises(AIWorkspaceError): propose_office(workspace, path, mode='create', document=word_spec())


def test_local_symlink_images_are_denied(workspace, tmp_path):
    (workspace.root/'image.png').symlink_to(tmp_path/'outside.png')
    with pytest.raises(AIWorkspaceError): propose_office(workspace, 'new.docx', mode='create', document={'title':'图','blocks':[{'type':'image','path':'image.png'}]})


def test_general_has_office_tools_but_knowledge_stays_isolated_and_mcp_only_proposes(workspace):
    loader = PresetLoader(Path(__file__).resolve().parents[1])
    general, knowledge = loader.get('general'), loader.get('knowledge')
    with create_engine('sqlite://').connect() as connection:
        registry = ReadOnlyToolRegistry(connection.engine, workspace=workspace)
        definitions = registry.definitions(general.allowed_tools)
        assert 'propose_office_document' in [d['function']['name'] for d in definitions]
        assert 'propose_office_document' not in [d['function']['name'] for d in registry.definitions(knowledge.allowed_tools)]
        args = {'path': 'new.docx', 'mode': 'create', 'document': word_spec()}
        with pytest.raises(AgentToolError): registry.execute('propose_office_document', args, knowledge.allowed_tools)
        with pytest.raises(AgentToolError, match='不传format') as invalid:
            registry.execute('propose_office_document', dict(args, format='docx'), general.allowed_tools)
        assert invalid.value.retryable
        result = registry.execute('propose_office_document', args, general.allowed_tools)
        assert result.result_summary['approval'] == 'pending_user'
        assert result.result_summary['artifact']['format'] == 'docx'
        assert not (workspace.root/'new.docx').exists()
        listed = MCPServer(registry).handle_request({'jsonrpc':'2.0','id':1,'method':'tools/list'})['result']['tools']
        names = {item['name']: item for item in listed}
        assert not names['propose_office_document']['annotations']['readOnlyHint']
        assert 'ai_file_change_apply' not in names
