"""真实工具注册与Agent查询链回归，模型和远端为受控夹具。"""
import json
import pytest
from sqlalchemy import create_engine
from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.facilities_intent import is_facilities_request, facilities_workflow_requested


SEAT_SUBJECT = '今天我图书馆约了啥座位'
SEAT_CONTINUE = '帮我21:00-22:30继续预约这个座位'
SEAT_CANCEL = '取消刚刚的预约'


@pytest.mark.parametrize('followup', ['晚上九点到结束，约下我现在座位', '晚上九点到结束约现在座位'])
@pytest.mark.parametrize('current,expected', [('确定', 'reserve'), ('确认', 'reserve'),
    ('取消刚刚的预约', 'cancel'), ('取消上一预约', 'cancel'), ('取消我之前的预约', 'cancel')])
def test_colloquial_current_seat_and_confirmation_keep_only_user_library_context(followup, current, expected):
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_write_requested
    history = [dict(role='user', content=SEAT_SUBJECT),
               dict(role='assistant', content='当前座位 TEST-A-001，建议延长到23点。'),
               dict(role='user', content=followup),
               dict(role='assistant', content='请确认预约。'), dict(role='user', content=current)]
    question = AgentLoop._followup_question(history, current)
    assert is_facilities_request(question) and library_write_requested(question) == expected
    assert 'TEST-A-001' not in question and '23点' not in question
    if expected == 'reserve':
        assert followup in question and '到结束' in question
        assert '22:30' not in question  # 结束时刻须读取官网可约规则，路由不补默认值。


@pytest.mark.parametrize('current', ['确定', '确认', '可以'])
def test_confirmation_without_user_library_write_never_grants_booking_permission(current):
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_write_requested
    for prior in ['解释文本分析课程', SEAT_SUBJECT]:
        history = [dict(role='user', content=prior),
                   dict(role='assistant', content='帮你预约图书馆座位TEST-A-001？'),
                   dict(role='user', content=current)]
        assert library_write_requested(AgentLoop._followup_question(history, current)) is None


@pytest.mark.parametrize('current', ['不要约下我现在座位', '能否约下我现在座位',
                                  '只解释怎么约下我现在座位', '可以约下我现在座位吗'])
def test_colloquial_question_or_negation_does_not_grant_booking_permission(current):
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_write_requested
    history = [dict(role='user', content=SEAT_SUBJECT), dict(role='user', content=current)]
    assert library_write_requested(AgentLoop._followup_question(history, current)) is None


@pytest.mark.parametrize('text,expected', [
    ('请把我之前的图书馆预约提前结束，区域TEST-A，座位TEST-A-001，预约号987654。已授权只结束这一条，保留其他预约。', 'cancel'),
    ('提前结束刚刚的预约', 'cancel'),
    ('不要提前结束图书馆座位预约987654', None),
    ('我的图书馆座位预约已提前结束', None),
    ('查询图书馆座位预约是否已提前结束', None)])
def test_early_end_uses_existing_cancel_capability_only_for_explicit_user_action(text, expected):
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_write_requested
    history = [dict(role='user', content=SEAT_SUBJECT), dict(role='user', content=text)]
    assert library_write_requested(AgentLoop._followup_question(history, text)) == expected


@pytest.mark.parametrize('text', ['晚上九点到结束，约下我我现在的图书馆座位',
    '晚上九点到结束，约下我现在的图书馆座位', '晚上九点到结束，约下现在的图书馆座位'])
def test_exact_current_seat_wording_itself_anchors_confirmation_without_older_query(text):
    from sjtu_learning_assistant.agent_runtime.facilities_intent import (
        library_write_requested, library_seat_booking_requested)
    history = [dict(role='user', content=text)]
    assert library_seat_booking_requested(text) and library_write_requested(text) == 'reserve'
    assert facilities_workflow_requested(text)
    history += [dict(role='assistant', content='请确认预约TEST-A-999到23点。'),
                dict(role='user', content='确定')]
    current = AgentLoop._followup_question(history, '确定')
    assert text in current and library_seat_booking_requested(current)
    assert library_write_requested(current) == 'reserve'
    assert 'TEST-A-999' not in current and '23点' not in current


def test_repeated_pronoun_tolerance_is_bounded():
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_write_requested
    assert library_write_requested('晚上九点到结束，约下我我我现在的图书馆座位') is None


def seat_conversation():
    return [dict(role='user', content=SEAT_SUBJECT),
            dict(role='assistant', content='官方本人记录中的座位是LB2-M-001。'),
            dict(role='user', content=SEAT_CONTINUE),
            dict(role='assistant', content='已提交本次预约，编号以官方回读为准。'),
            dict(role='user', content=SEAT_CANCEL)]


@pytest.mark.parametrize('turn,write', [(0, None), (2, 'reserve'), (4, 'cancel')])
def test_real_three_turn_seat_conversation_routes_current_action_and_budget(turn, write):
    from sjtu_learning_assistant.agent_runtime.facilities_intent import (
        library_write_requested, library_seat_booking_requested)
    history = seat_conversation()[:turn + 1]
    current = history[-1]['content']
    question = AgentLoop._followup_question(history, current)
    assert is_facilities_request(question)
    assert library_seat_booking_requested(question)
    assert facilities_workflow_requested(question)
    assert library_write_requested(question) == write
    assert 'LB2-M-001' not in question  # 语境识别不从助手文本生成座位参数。
    if turn:
        assert question == SEAT_SUBJECT + '\n当前指令：' + current


@pytest.mark.parametrize('turn,write', [(0, None), (2, 'reserve'), (4, 'cancel')])
def test_real_seat_followups_first_model_request_has_only_current_capabilities(turn, write):
    from sjtu_learning_assistant.agent_runtime.facilities_intent import FACILITIES_TOOLS
    class Captured(BaseException):
        pass
    class Model:
        def chat_completion(self, messages, **kwargs):
            names = {row['function']['name'] for row in kwargs['tools']}
            assert names <= FACILITIES_TOOLS
            assert 'campus_library_query' in names
            assert 'campus_facilities_query' not in names
            assert {name for name in names if name.startswith('propose_campus_library_')} == (
                {'propose_campus_library_' + write} if write else set())
            raise Captured()
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        registry = ReadOnlyToolRegistry(engine,
            campus_web=type('Campus', (), {'call': lambda *args: pytest.fail('首请求前不能猜测目标')})(),
            config_scope='real-seat-followup-test')
        history = seat_conversation()[:turn + 1]
        with pytest.raises(Captured):
            AgentLoop(Model(), registry, presets['general']).run(history,
                user_text=history[-1]['content'], max_tokens=500, temperature=0)
    finally:
        engine.dispose()


def test_seat_followups_use_at_most_eight_user_messages_and_stop_at_unrelated_subject():
    assert AgentLoop._followup_question([dict(role='user', content=SEAT_SUBJECT)] +
        [dict(role='user', content=SEAT_CONTINUE)] * 7 + [dict(role='user', content=SEAT_CANCEL)],
        SEAT_CANCEL) == SEAT_SUBJECT + '\n当前指令：' + SEAT_CANCEL
    too_far = [dict(role='user', content=SEAT_SUBJECT)] + [dict(role='user', content=SEAT_CONTINUE)] * 8
    for prefix in (too_far, [dict(role='user', content=SEAT_SUBJECT),
                            dict(role='user', content='介绍一下文本分析课程')],
                   [dict(role='assistant', content=SEAT_SUBJECT)]):
        assert AgentLoop._followup_question(prefix + [dict(role='user', content=SEAT_CANCEL)],
                                             SEAT_CANCEL) == SEAT_CANCEL


@pytest.mark.parametrize('interval', ['25:00-26:00', '22:30-21:00', '21:00-21:00', '9:00-10:00'])
def test_invalid_or_incomplete_command_time_does_not_activate_reserve(interval):
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_write_requested
    text = '帮我' + interval + '继续预约这个座位'
    history = [dict(role='user', content=SEAT_SUBJECT), dict(role='user', content=text)]
    assert AgentLoop._followup_question(history, text) == text
    assert library_write_requested(SEAT_SUBJECT + '\n当前指令：' + text) is None


def test_last_current_command_overrides_only_old_action_and_preserves_read_only_negation():
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_write_requested
    assert library_write_requested('只查询图书馆座位预约\n当前指令：' + SEAT_CONTINUE) == 'reserve'
    assert library_write_requested('帮我预约图书馆座位\n当前指令：' + SEAT_CANCEL) == 'cancel'
    assert library_write_requested('帮我预约图书馆座位\n当前指令：只查询当前预约') is None


@pytest.mark.parametrize('text', ['重试预约', '重新预约这个座位', '帮我再次预约原来的图书馆座位'])
def test_explicit_retry_keeps_reserve_tools_with_user_library_context(text):
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_retry_requested, library_write_requested
    previous = '帮我预约图书馆座位 TEST-A-001，2030-01-02 10:00–11:00'
    question = AgentLoop._followup_question([dict(role='user', content=previous),
        dict(role='assistant', content='结果未确认'), dict(role='user', content=text)], text)
    assert library_retry_requested(text)
    assert library_write_requested(question) == 'reserve'
    assert is_facilities_request(question)


@pytest.mark.parametrize('text', ['不要重试预约', '只查询是否需要重试预约', '为什么要重新预约', '能否重新预约', '只解释重试预约流程'])
def test_retry_explanation_or_negation_never_registers_user_intent(text):
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_retry_requested
    assert not library_retry_requested(text)


def test_short_retry_never_inherits_assistant_or_unrelated_user_target():
    text = '重试预约'
    messages = [dict(role='user', content='介绍一下文本分析课程'),
                dict(role='assistant', content='可以预约图书馆座位 TEST-A-001'), dict(role='user', content=text)]
    assert AgentLoop._followup_question(messages, text) == text


def test_cancel_last_reservation_inherits_only_user_library_request():
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_write_requested
    previous = '帮我预约图书馆座位 TEST-A-001，2030-01-02 10:00–11:00'
    text = '取消刚刚的预约'
    question = AgentLoop._followup_question([dict(role='user', content=previous), dict(role='user', content=text)], text)
    assert library_write_requested(question) == 'cancel'


@pytest.mark.parametrize('scene,expected', [('library_today_query', None),
    ('library_today_reserve', 'reserve'), ('library_today_cancel', 'cancel')])
def test_actual_business_prompt_preserves_its_requested_write_tools(scene, expected):
    from sjtu_learning_assistant.campus_library_business_execution import build_prompt
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_write_requested, library_seat_booking_requested
    target = dict(scenario=scene, date='2030-01-02', start='10:00', end='11:00', seat='TEST-A-001',
                  area='TEST-A', seat_id='101', area_id='201')
    if expected == 'cancel':
        target['booking_id'] = '1234567'
    text = build_prompt(target)
    assert is_facilities_request(text) and library_seat_booking_requested(text)
    assert library_write_requested(text) == expected


@pytest.mark.parametrize('scene,write', [('library_today_query', None),
    ('library_today_reserve', 'reserve'), ('library_today_cancel', 'cancel')])
def test_actual_business_model_receives_only_its_authorized_capability(scene, write):
    from sjtu_learning_assistant.campus_library_business_execution import build_prompt
    from sjtu_learning_assistant.agent_runtime.facilities_intent import FACILITIES_TOOLS
    class Captured(BaseException):
        pass
    class Model:
        def chat_completion(self, messages, **kwargs):
            names = {row['function']['name'] for row in kwargs['tools']}
            assert names <= FACILITIES_TOOLS
            assert 'campus_library_query' in names
            assert {name for name in names if name.startswith('propose_campus_library_')} == (
                {'propose_campus_library_' + write} if write else set())
            raise Captured()
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        registry = ReadOnlyToolRegistry(engine, campus_web=type('Campus', (), {'call': lambda *args: None})(),
                                       config_scope='prompt-capability-test')
        target = dict(scenario=scene, date='2030-01-02', start='10:00', end='11:00', seat='TEST-A-001',
                      area='TEST-A', seat_id='101', area_id='201')
        if write == 'cancel':
            target['booking_id'] = '1234567'
        text = build_prompt(target)
        with pytest.raises(Captured):
            AgentLoop(Model(), registry, presets['general']).run([dict(role='user', content=text)],
                user_text=text, max_tokens=500, temperature=0)
    finally:
        engine.dispose()


@pytest.mark.parametrize('text,expected', [
    ('帮我预约图书馆座位TEST-A-001，完成后只读查询核实；禁止取消其他预约。', 'reserve'),
    ('请取消图书馆座位预约1234567，再只读核实；不要取消其他预约。', 'cancel'),
    ('只查询图书馆座位预约；如尝试预约再说明原因。', None),
    ('不要取消图书馆座位预约。', None)])
def test_readback_and_prohibition_never_reverse_the_actual_command(text, expected):
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_write_requested
    assert library_write_requested(text) == expected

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
        def __init__(self):
            self.calls = []
        def call(self, operation, arguments, scope):
            self.calls.append(operation)
            if operation == 'status':
                return dict(access_mode='full', states=[])
            assert operation == 'library_query'
            return dict(status='needs_login', action='bookings', verified=False,
                        auth_verified=False, complete_verified=False, items=[])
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
        campus = Campus()
        tools = ReadOnlyToolRegistry(engine, campus_web=campus, config_scope='synthetic-facilities')
        question = '帮我取消图书馆座位预约1234567'
        result = AgentLoop(model, tools, presets['general']).run(
            [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
        assert result.status == 'failed' and model.calls == 5
        assert campus.calls == ['status', 'library_query']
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


@pytest.mark.parametrize('text',['再预约一下','在预约一下','确认'])
def test_cancel_then_short_rebook_and_confirmation_use_latest_reserve_intent(text):
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_write_requested
    original='帮我预约图书馆座位 TEST-A-001，2030-01-02 21:30–22:30，区域TEST-A'
    cancelled='请取消刚刚预约的图书馆座位 TEST-A-001，2030-01-02 21:30–22:30'
    history=[dict(role='user',content=original),dict(role='assistant',content='已预约。'),
             dict(role='user',content=cancelled),dict(role='assistant',content='已提前结束。')]
    if text=='确认':history.extend([dict(role='user',content='在预约一下'),dict(role='assistant',content='请确认。')])
    history.append(dict(role='user',content=text))
    question=AgentLoop._followup_question(history,text)
    assert is_facilities_request(question) and library_write_requested(question)=='reserve'
    assert '21:30–22:30' in question and 'TEST-A-001' in question
    assert '当前指令：'+('在预约一下' if text=='确认' else text) in question


def test_typo_short_rebook_does_not_inherit_assistant_or_unrelated_target():
    from sjtu_learning_assistant.agent_runtime.facilities_intent import library_write_requested
    text='在预约一下'
    history=[dict(role='user',content='介绍一下数据结构'),dict(role='assistant',content='可以预约图书馆座位TEST-A-001')]
    assert AgentLoop._followup_question(history+[dict(role='user',content=text)],text)==text
    assert library_write_requested(text) is None


NATURAL_SEAT_QUERY = '看下主图b200明天下午14-15中区有空位置吗'


@pytest.mark.parametrize('current', ['就这个吧', '再试试', '我不是登录了吗', '重启'])
def test_natural_scheduled_availability_anchors_short_followups_through_login_explanations(current):
    from sjtu_learning_assistant.agent_runtime.facilities_intent import (
        library_seat_context_requested, library_write_requested)
    history = [dict(role='user', content=NATURAL_SEAT_QUERY),
               dict(role='assistant', content='B200中区可以选择LB2-M-001。')]
    assert is_facilities_request(NATURAL_SEAT_QUERY)
    assert library_seat_context_requested(NATURAL_SEAT_QUERY)
    assert library_write_requested(NATURAL_SEAT_QUERY) is None
    first = AgentLoop._followup_question([*history, dict(role='user', content='就这个吧')], '就这个吧')
    assert library_write_requested(first) == 'reserve'
    history += [dict(role='user', content='就这个吧'),
                dict(role='assistant', content='官网拒绝：学工号为：的预约。'),
                dict(role='user', content='我不是登录了吗'),
                dict(role='assistant', content='登录问题还需要核实。')]
    if current == '再试试':
        history += [dict(role='user', content='重启'), dict(role='assistant', content='保留原目标。')]
    question = AgentLoop._followup_question([*history, dict(role='user', content=current)], current)
    assert question.startswith(NATURAL_SEAT_QUERY)
    assert '当前指令：' + current in question
    assert library_write_requested(question) is None
    assert 'LB2-M-001' not in question and '学工号' not in question


@pytest.mark.parametrize('current', ['就这个吧', '再试试', '我不是登录了吗', '重启'])
def test_natural_seat_followups_do_not_cross_new_user_subject_or_eight_message_limit(current):
    prefixes = [[dict(role='assistant', content=NATURAL_SEAT_QUERY)],
                [dict(role='user', content=NATURAL_SEAT_QUERY), dict(role='user', content='介绍数据结构')],
                [dict(role='user', content=NATURAL_SEAT_QUERY)] + [dict(role='user', content='重启')] * 8]
    for prefix in prefixes:
        question = AgentLoop._followup_question([*prefix, dict(role='user', content=current)], current)
        assert NATURAL_SEAT_QUERY not in question


@pytest.mark.parametrize('outcome',['rejected','needs_login','invalid','success','recovered'])
@pytest.mark.parametrize('action',['rooms','check','meeting_bookings'])
def test_current_meeting_query_controls_agent_completion_and_trace_state(outcome,action,monkeypatch):
    # 隔离原模型回执门禁；确定性名单读取另有真实注册链覆盖。
    monkeypatch.setattr('sjtu_learning_assistant.agent_runtime.facilities_intent.meeting_rooms_query_plan', lambda *args: None)
    from sjtu_learning_assistant.campus_web import CampusWebError
    from sjtu_learning_assistant.chat_task_state import trace_state
    class Campus:
        def __init__(self):self.calls=0
        def call(self,operation,arguments,scope):
            assert operation=='facilities_query' and arguments['action']==action
            self.calls+=1
            if outcome=='rejected' or outcome=='recovered' and self.calls==1:
                raise CampusWebError('页面尚未就绪，请先打开指定平台并等待加载。',category='not_ready',
                    retryable=outcome=='recovered')
            if outcome=='needs_login':return dict(status='needs_login',items=[],site='meeting',message='本轮尚未完成认证。')
            if outcome=='invalid':return dict(status='ok',items=None,site='meeting')
            return dict(status='ok',items=[],site='meeting',total=0,read_only=True)
    class Model:
        calls=0
        def chat_completion(self,messages,**kwargs):
            self.calls+=1
            if self.calls==1 or outcome=='recovered' and self.calls==2:
                arguments=dict(action=action)
                if action=='check':arguments.update(room='TEST-ROOM',date='2026-12-21',start_time='10:00',end_time='10:30')
                return dict(content='',tool_calls=[dict(id='meeting-'+str(self.calls),type='function',
                    function=dict(name='campus_facilities_query',arguments=json.dumps(arguments)))])
            return dict(content='没有会议室，查询已完成。',tool_calls=[])
    engine=create_engine('sqlite://')
    try:
        _,presets=PresetLoader().load();campus=Campus()
        registry=ReadOnlyToolRegistry(engine,campus_web=campus,config_scope='meeting-read-contract')
        question={'rooms':'图书馆先放着 看看学生中心会议室有哪些',
            'check':'查学生中心会议室TEST-ROOM今天10:00到10:30是否可用',
            'meeting_bookings':'查我的学生中心会议室预约'}[action]
        result=AgentLoop(Model(),registry,presets['general']).run(
            [dict(role='user',content=question)],user_text=question,max_tokens=500,temperature=0)
        expected='completed' if outcome in {'success','recovered'} else 'failed'
        assert result.status==expected and trace_state(result.status,list(result.tool_runs))==expected
        from sjtu_learning_assistant.ai_tasks import AITaskLedger
        from sjtu_learning_assistant.models import Base
        Base.metadata.create_all(engine);ledger=AITaskLedger(engine)
        task=ledger.create(dict(page_id='ai-chat',source='assistant'),model='deepseek-chat')['task']
        ledger.start(task['id'])
        ledger.complete(task['id'],dict(chat_result=dict(trace=dict(status=result.status,
            tool_runs=list(result.tool_runs)),assistant_message=dict(content=result.content))))
        persisted=ledger.get(task['id'])['task']
        assert persisted['status']==expected and persisted['result']['chat_result']['trace']['status']==expected
        assert campus.calls==(2 if outcome=='recovered' else 1)
        if expected=='failed':
            assert '查询未完成' in result.content and '没有会议室' not in result.content
        if outcome=='recovered':assert result.tool_runs[0]['status']=='rejected'
    finally:engine.dispose()


def test_current_explicit_meeting_read_cannot_complete_using_old_success_without_new_query():
    class Campus:
        calls=0
        def call(self,*args):
            self.calls+=1
            return dict(status='needs_login',items=[],site='meeting',message='本轮认证未完成。')
    class Model:
        def chat_completion(self,messages,**kwargs):return dict(content='没有会议室，查询已完成。',tool_calls=[])
    engine=create_engine('sqlite://')
    try:
        _,presets=PresetLoader().load()
        question='图书馆先放着 看看学生中心会议室有哪些'
        messages=[dict(role='user',content='查看会议室'),dict(role='assistant',content='',tool_calls=[
            dict(id='old-meeting',type='function',function=dict(name='campus_facilities_query',arguments='{"action":"rooms"}'))]),
            dict(role='tool',name='campus_facilities_query',tool_call_id='old-meeting',content='{"status":"ok","items":[]}'),
            dict(role='assistant',content='上轮没有会议室。'),dict(role='user',content=question)]
        campus=Campus()
        result=AgentLoop(Model(),ReadOnlyToolRegistry(engine,campus_web=campus),presets['general']).run(
            messages,user_text=question,max_tokens=500,temperature=0)
        assert result.status=='failed' and len(result.tool_runs)==1 and '查询未完成' in result.content
        assert campus.calls==1
    finally:engine.dispose()


@pytest.mark.parametrize('question', [
    '图书馆先放着 看看学生中心会议室有哪些',
    '不要查图书馆，看看学生中心会议室有哪些',
    '不要查图书馆 看看学生中心会议室有哪些',
    '查学生中心会议室', '学生中心会议室有哪些',
])
@pytest.mark.parametrize('budget', [0, 1, 40])
def test_meeting_rooms_read_runs_once_without_model_or_prefetch_budget(question,budget,monkeypatch):
    from datetime import datetime,timezone
    monkeypatch.setattr('sjtu_learning_assistant.agent_runtime.loop.PREFETCH_CHAR_BUDGET',budget)
    class Campus:
        calls=[]
        def call(self,operation,arguments,scope):
            assert operation=='facilities_query'
            self.calls.append(dict(arguments))
            return dict(status='ok',site='meeting',items=[dict(name='TEST-会议室1',capacity=12,
                open_time='08:00',close_time='22:00')],total=1,date=arguments['date'],
                queried_at='2026-12-20T01:18:00+08:00',read_only=True)
    class Model:
        def chat_completion(self,*args,**kwargs):pytest.fail('名单查询不应等待模型选择工具')
    engine=create_engine('sqlite://')
    try:
        _,presets=PresetLoader().load();campus=Campus()
        registry=ReadOnlyToolRegistry(engine,campus_web=campus,config_scope='meeting-explicit-read')
        registry.now_provider=lambda:datetime(2026,12,19,17,18,tzinfo=timezone.utc)
        events=[]
        result=AgentLoop(Model(),registry,presets['general']).run([dict(role='user',content=question)],
            user_text=question,max_tokens=500,temperature=0,event_callback=lambda kind,value:events.append((kind,value)))
        assert result.status=='completed' and len(campus.calls)==1 and len(result.tool_runs)==1
        assert campus.calls[0]==dict(action='rooms',date='2026-12-20',limit=50,page=1)
        assert 'TEST-会议室1（12人，08:00–22:00）' in result.content and '2026-12-20' in result.content
        assert not any(word in result.content for word in ('可预约','可用','空闲'))
        assert result.tool_runs[0]['call_id'] and result.tool_runs[0]['phase']=='prefetch'
        assert [kind for kind,_ in events].count('tool')==1
    finally:engine.dispose()


@pytest.mark.parametrize('text', [
    '不要查会议室', '不用查会议室，看看图书馆', '打开学生中心会议室独立窗口',
    '帮我预约学生中心会议室', '查我的会议室预约',
    '查学生中心会议室今天10:00到10:30是否可用', '如何查询会议室',
    '修改会议室浏览器权限配置', '查容量20人的会议室', '查TEST101会议室',
    '查会议室2026-02-30', '查会议室下周一',
])
def test_meeting_rooms_plan_preserves_complex_negative_display_and_write_routes(text):
    from datetime import datetime
    from sjtu_learning_assistant.agent_runtime.facilities_intent import meeting_rooms_query_plan
    assert meeting_rooms_query_plan(text,datetime(2026,12,20)) is None


@pytest.mark.parametrize('text,expected', [('查会议室明天','2026-12-21'),
    ('查看2026-12-22学生中心会议室','2026-12-22')])
def test_meeting_rooms_plan_keeps_explicit_date(text,expected):
    from datetime import datetime
    from sjtu_learning_assistant.agent_runtime.facilities_intent import meeting_rooms_query_plan
    assert meeting_rooms_query_plan(text,datetime(2026,12,20))['date']==expected


def test_meeting_rooms_plan_uses_current_instruction_only():
    from datetime import datetime
    from sjtu_learning_assistant.agent_runtime.facilities_intent import meeting_rooms_query_plan
    assert meeting_rooms_query_plan('查会议室\n当前指令：不要查会议室',datetime(2026,12,20)) is None


@pytest.mark.parametrize('outcome', ['error','invalid','missing_name','empty','more'])
def test_meeting_rooms_local_short_answer_uses_only_current_complete_receipt(outcome):
    from sjtu_learning_assistant.campus_web import CampusWebError
    class Campus:
        calls=0
        def call(self,operation,arguments,scope):
            self.calls+=1
            if outcome=='error':raise CampusWebError('校方服务未就绪。',category='not_ready',retryable=True)
            return dict(status='ok',site='meeting',items=(None if outcome=='invalid' else
                [dict(capacity=10)] if outcome=='missing_name' else [] if outcome=='empty' else
                [dict(name='TEST-ROOM')]),has_more=outcome=='more',total=70)
    class Model:
        def chat_completion(self,*args,**kwargs):pytest.fail('不能让模型替代当前回执')
    engine=create_engine('sqlite://')
    try:
        _,presets=PresetLoader().load();campus=Campus();question='学生中心会议室有哪些'
        result=AgentLoop(Model(),ReadOnlyToolRegistry(engine,campus_web=campus),presets['general']).run(
            [dict(role='user',content=question)],user_text=question,max_tokens=500,temperature=0)
        assert campus.calls==1 and len(result.tool_runs)==1
        assert result.status==('completed' if outcome in {'empty','more'} else 'failed')
        if outcome=='empty':assert '本次查询范围内没有记录' in result.content
        if outcome=='more':assert '还有后续分页' in result.content and '70 间' not in result.content
        if result.status=='failed':assert '查询未完成' in result.content and '没有记录' not in result.content
    finally:engine.dispose()


def test_meeting_rooms_read_does_not_extend_preset_authorization():
    from dataclasses import replace
    class Captured(BaseException):pass
    class Campus:
        def call(self,*args):pytest.fail('未授权能力不得触达远端')
    class Model:
        def chat_completion(self,messages,**kwargs):
            assert 'campus_facilities_query' not in {d['function']['name'] for d in kwargs.get('tools',[])}
            raise Captured()
    engine=create_engine('sqlite://')
    try:
        _,presets=PresetLoader().load()
        preset=replace(presets['general'],allowed_tools=tuple(
            name for name in presets['general'].allowed_tools if name!='campus_facilities_query'))
        loop=AgentLoop(Model(),ReadOnlyToolRegistry(engine,campus_web=Campus()),preset)
        with pytest.raises(Captured):
            loop.run([dict(role='user',content='学生中心会议室有哪些')],
                user_text='学生中心会议室有哪些',max_tokens=500,temperature=0)
    finally:engine.dispose()


@pytest.mark.parametrize('boundary',['idle_race','interrupt','cancel'])
def test_meeting_rooms_read_obeys_steering_and_never_duplicates_on_idle_race(boundary):
    from sjtu_learning_assistant.chat_steering import ChatSteeringInterrupt
    from sjtu_learning_assistant.ai_tasks import AITaskCancelled
    class Control:
        checks=0;seals=0
        def take_pending(self):return []
        def check_request(self):
            self.checks+=1
            if boundary=='cancel':raise AITaskCancelled('AI任务已取消。')
            if boundary=='interrupt' and self.checks==1:raise ChatSteeringInterrupt('新补充到达。')
        def seal_if_idle(self):
            self.seals+=1
            return boundary!='idle_race' or self.seals>1
        def finish_pending(self):return []
    class Campus:
        calls=0
        def call(self,*args):
            self.calls+=1
            return dict(status='ok',site='meeting',items=[dict(name='TEST-ROOM')])
    class Model:
        def chat_completion(self,*args,**kwargs):pytest.fail('稳定读取不应走模型')
    engine=create_engine('sqlite://')
    try:
        _,presets=PresetLoader().load();campus=Campus();control=Control()
        loop=AgentLoop(Model(),ReadOnlyToolRegistry(engine,campus_web=campus),presets['general'])
        def run():return loop.run([dict(role='user',content='学生中心会议室有哪些')],
            user_text='学生中心会议室有哪些',max_tokens=500,temperature=0,steering_control=control)
        if boundary=='cancel':
            with pytest.raises(AITaskCancelled):run()
            assert campus.calls==0
        else:
            result=run()
            assert result.status=='completed' and campus.calls==1 and len(result.tool_runs)==1
    finally:engine.dispose()
