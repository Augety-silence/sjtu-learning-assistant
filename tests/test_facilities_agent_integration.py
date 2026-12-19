"""真实工具注册与Agent查询链回归，模型和远端为受控夹具。"""
import json
import pytest
from sqlalchemy import create_engine
from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.facilities_intent import is_facilities_request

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
