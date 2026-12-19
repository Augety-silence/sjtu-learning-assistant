"""真实工具注册与Agent查询链回归，模型和远端为受控夹具。"""
import json
import pytest
from sqlalchemy import create_engine
from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.facilities_intent import is_facilities_request, facilities_workflow_requested

@pytest.mark.parametrize('text', [
    '帮我预约图书馆明天早上8到9点', '取消图书馆座位预约1234567',
    '给我预约学生中心会议室', '图书馆预约2026-12-20 08:00到09:00',
    '查询图书馆座位预约列表', '只读核实图书馆座位系统library_seat个人预约1234567',
])
def test_explicit_booking_commands_use_capability_workflow_budget(text):
    assert facilities_workflow_requested(text)

@pytest.mark.parametrize('text', [
    '图书馆还有空位吗', '只查询图书馆空位', '查我的会议室预约',
    '只核实图书馆预约已经取消，不要操作', '只解释图书馆预约规则',
])
def test_read_only_facilities_queries_keep_short_budget(text):
    assert not facilities_workflow_requested(text)

def test_booking_workflow_can_query_more_than_six_steps_without_dom_or_course_tools():
    class Campus:
        def __init__(self): self.calls = []
        def call(self, operation, arguments, scope):
            assert operation == 'library_query' and arguments['action'] == 'bookings'
            self.calls.append(arguments)
            return dict(status='ready', verified=True, complete_verified=True, absence_verified=True, booking_id='1234567', items=[])
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            names = {item['function']['name'] for item in kwargs.get('tools', [])}
            assert not names & {'list_courses', 'search_messages', 'propose_file_change'}
            if self.calls <= 7:
                assert 'campus_library_query' in names and not names & {'campus_web_read', 'campus_web_navigate', 'propose_campus_web_action'}
                return dict(content='', tool_calls=[dict(id='read-'+str(self.calls), type='function',
                    function=dict(name='campus_library_query', arguments=json.dumps(
                        dict(action='bookings', booking_id='1234567', page=self.calls))))])
            return dict(content='受控查询结果：指定记录不存在，本次没有取消其他记录。', tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        campus, model = Campus(), Model()
        _, presets = PresetLoader().load()
        tools = ReadOnlyToolRegistry(engine, campus_web=campus, config_scope='synthetic-facilities')
        loop = AgentLoop(model, tools, presets['general'])
        question = '帮我取消图书馆座位预约1234567'
        result = loop.run([dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
        assert result.status == 'completed' and len(campus.calls) == 7 and model.calls == 8
        assert all(run['call_id'].startswith('read-') and run['started_at'] and run['created_at']
                   for run in result.tool_runs)
    finally:
        engine.dispose()

def test_library_progress_without_verified_capability_cannot_be_completed():
    class Campus:
        def call(self, operation, arguments, scope):
            assert operation == 'status'
            return dict(access_mode='full', states=[])
    class Model:
        calls = 0
        def chat_completion(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return dict(content='', tool_calls=[dict(id='status', type='function',
                    function=dict(name='campus_web_status', arguments='{}'))])
            return dict(content='我需要重新读取页面获取可点击的个人预约入口。', tool_calls=[])
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        model = Model()
        tools = ReadOnlyToolRegistry(engine, campus_web=Campus(), config_scope='synthetic-facilities')
        question = '帮我取消图书馆座位预约1234567'
        result = AgentLoop(model, tools, presets['general']).run(
            [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
        assert result.status == 'failed' and model.calls == 4
        assert '尚未完成' in result.content
    finally:
        engine.dispose()

@pytest.mark.parametrize('text', ['图书馆还有空位吗', '学生中心会议室情况', '查会议室预约', '包玉刚馆人数'])
def test_facilities_intent(text):
    assert is_facilities_request(text)

@pytest.mark.parametrize('text', ['查我的课程', '总结数据库课件', '今天有什么作业'])
def test_course_intent_stays_separate(text):
    assert not is_facilities_request(text)

@pytest.mark.parametrize('question,action', [
    ('图书馆还有空位吗', 'seats'),
    ('查学生中心会议室', 'rooms'),
    ('查我的会议室预约', 'meeting_bookings'),
])
def test_registered_query_and_agent_scope(question, action):
    class Campus:
        def __init__(self): self.calls=[]
        def call(self, operation, arguments, scope):
            assert operation == 'facilities_query'
            assert arguments['action'] == action
            self.calls.append(arguments)
            return dict(status='ok',items=[],total=0,source='合成官方查询',
                url='https://scseat.sjtu.edu.cn/',queried_at='2026-12-19T10:00:00+08:00',read_only=True)
    calls=0
    class Model:
        def chat_completion(self, messages, **kwargs):
            nonlocal calls
            calls+=1
            names={v['function']['name'] for v in kwargs.get('tools',[])}
            assert 'campus_facilities_query' in names
            assert not names & {'list_courses','search_messages','browse_knowledge_wiki'}
            if calls==1:
                return {'content':'','tool_calls':[{'id':'facilities-query','type':'function','function':{
                    'name':'campus_facilities_query','arguments':json.dumps({'action':action})}}]}
            assert any(m.get('name')=='campus_facilities_query' and '2026-12-19T10:00:00' in m['content'] for m in messages)
            return {'content':'官方查询未返回项目，查询时间为2026-12-19 10:00。','tool_calls':[]}
    engine=create_engine('sqlite://')
    try:
        web=Campus()
        _,presets=PresetLoader().load()
        tools=ReadOnlyToolRegistry(engine,campus_web=web,config_scope='synthetic-facilities')
        loop=AgentLoop(Model(),tools,presets['general'])
        assert loop._prefetch(question)==([],[])
        result=loop.run([{'role':'user','content':question}],user_text=question,max_tokens=500,temperature=0)
        assert result.status=='completed'
        assert len(web.calls)==1
    finally: engine.dispose()

def test_desktop_bridge_rejects_bad_actions_before_session():
    from desktop_app import DesktopBridge
    from sjtu_learning_assistant.campus_web import CampusWebError
    bridge=DesktopBridge.__new__(DesktopBridge)
    bridge._campus_service=lambda: pytest.fail('invalid input reached authentication')
    for payload in ({'action':'book'},{'action':'seats','url':'https://example.com'}, {'action':'check','room':'one'}):
        with pytest.raises(CampusWebError): bridge._campus_facilities_query(payload)
