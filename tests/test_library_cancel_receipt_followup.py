"""原短句经真实回执绑定、完整AgentLoop查询与一次取消；课程不得抢占。"""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.library_followup import attach_receipts, receipt_target
from sjtu_learning_assistant.dashboard_service import pack_chat_history

NOW = datetime(2026, 12, 21, 7, tzinfo=timezone.utc)
TARGET = dict(booking_id='5052215', date='2026-12-21', start_time='16:00', end_time='17:00',
              seat='LB2-M-030', seat_id='3523', area_id='36', area='B200-中区（M）')

def history():
    rows = [SimpleNamespace(role='user', content='约一下下午16-17的老位置', trace_id='reserve'),
            SimpleNamespace(role='assistant', content='已预约16–17，LB2-M-030，5052215', trace_id='reserve')]
    prompt, _ = pack_chat_history([(row.role, row.content) for row in rows])
    run = dict(tool_name='propose_campus_library_reserve', status='ok',
               result_summary=dict(TARGET, reserved=True, verified=True, source='library_platform_api'))
    attach_receipts(prompt, rows, {'reserve': SimpleNamespace(tool_runs=[run])})
    return prompt

class NoModel:
    def chat_completion(self, *args, **kwargs):
        pytest.fail('真实回执的取消和复核不应等待模型猜工具或调用课程')

class Campus:
    def __init__(self, cancelled=False, invalid=False):
        self.cancelled, self.invalid, self.calls = cancelled, invalid, []
    def call(self, operation, args, scope):
        self.calls.append((operation, dict(args)))
        if operation == 'library_query':
            assert args == dict(action='bookings', date=TARGET['date'], booking_id=TARGET['booking_id'])
            return dict(status='ready', action='bookings', date=TARGET['date'], booking_id=TARGET['booking_id'],
                verified=True, auth_verified=not self.invalid, complete_verified=True, has_more=False,
                source='library_platform_api', coverage=dict(account_verified=True),
                items=[dict(TARGET, business_status='cancelled' if self.cancelled else 'approved',
                            cancellable=not self.cancelled, ended=self.cancelled)])
        assert operation == 'library_cancel' and args == TARGET
        self.cancelled = True
        return dict(status='applied', proposal_id='cancel-test', target='campus_web', execution=dict(
            TARGET, status='verified', source='library_platform_api', verified=True, cancelled=True))

class AbsentCampus(Campus):
    def call(self, operation, args, scope):
        assert operation == 'library_query', '已完整核验不存在的预约不能发送取消'
        result = super().call(operation, args, scope)
        return dict(result, items=[], absence_verified=True)

def execute(messages, text, campus, model=None):
    engine = create_engine('sqlite://')
    try:
        _, presets = PresetLoader().load()
        return AgentLoop(model or NoModel(), ReadOnlyToolRegistry(engine, campus_web=campus,
            now_provider=lambda: NOW), presets['general']).run(messages + [dict(role='user', content=text)],
                                                             user_text=text, max_tokens=500, temperature=0)
    finally:
        engine.dispose()

@pytest.mark.parametrize('text', ['取消这条', '取消这个预约', '取消那条'])
def test_user_short_cancel_after_verified_reserve_queries_then_cancels_exactly_once(text):
    campus = Campus()
    result = execute(history(), text, campus)
    assert result.status == 'completed' and '5052215' in result.content and '已取消' in result.content
    assert [name for name, _ in campus.calls] == ['library_query', 'library_cancel']
    assert [row['tool_name'] for row in result.tool_runs] == ['campus_library_query', 'propose_campus_library_cancel']

@pytest.mark.parametrize('cancelled', [False, True])
def test_are_you_sure_cancelled_is_fresh_read_and_never_repeats_write(cancelled):
    messages = history() + [dict(role='user', content='取消这条'),
                            dict(role='assistant', content='已取消5052215，没有真实执行回执')]
    campus = Campus(cancelled)
    result = execute(messages, '你确定取消了吗', campus)
    assert result.status == 'completed' and '5052215' in result.content
    assert [name for name, _ in campus.calls] == ['library_query']
    assert ('已取消' in result.content) if cancelled else ('审核通过' in result.content)

def test_repeat_cancel_after_official_cancelled_record_does_not_send_write():
    campus = Campus(True)
    result = execute(history(), '取消这条', campus)
    assert result.status == 'completed' and '已取消' in result.content
    assert [name for name, _ in campus.calls] == ['library_query']

def test_repeat_cancel_after_actual_early_end_uses_fresh_official_ended_record():
    class EndedCampus(Campus):
        def call(self, operation, args, scope):
            assert operation == 'library_query', '提前结束后的重复取消不能写入任何预约'
            result = super().call(operation, args, scope)
            return dict(result, items=[dict(TARGET, business_status='ended', ended=True,
                status_code=1217, cancellable=False, endable=False,
                actual_end_date=TARGET['date'], actual_end_time='15:05')])
    result = execute(history(), '取消这条', campus := EndedCampus())
    assert result.status == 'completed' and TARGET['booking_id'] in result.content
    assert '已结束' in result.content and '未重复取消' in result.content and '已取消' not in result.content
    assert [name for name, _ in campus.calls] == ['library_query']

@pytest.mark.parametrize('flags', [dict(business_status='ended', ended=False),
                                 dict(business_status='active', ended=True),
                                 dict(business_status='unknown', ended=True)])
def test_inconsistent_end_flags_do_not_claim_resolved_or_write(flags):
    class InconsistentCampus(Campus):
        def call(self, operation, args, scope):
            assert operation == 'library_query', '矛盾状态不能发送取消请求'
            result = super().call(operation, args, scope)
            return dict(result, items=[dict(TARGET, cancellable=False, endable=False, **flags)])
    class Model:
        def chat_completion(self, *args, **kwargs): return dict(content='暂未完成取消。', tool_calls=[])
    result = execute(history(), '取消这条', campus := InconsistentCampus(), Model())
    assert result.status != 'completed' and '未重复取消' not in result.content
    assert [name for name, _ in campus.calls] == ['library_query']

def test_already_absent_target_returns_verified_explanation_instead_of_empty_reply():
    campus = AbsentCampus()
    result = execute(history(), '取消这条', campus)
    assert result.status == 'completed' and '5052215' in result.content and '不在' in result.content
    assert '未重复取消' in result.content and '已取消' not in result.content
    assert [name for name, _ in campus.calls] == ['library_query']


@pytest.mark.parametrize('absent', [False, True])
def test_explicit_cancel_id_does_not_wait_for_model_to_choose_execution(absent):
    class DirectCampus(Campus):
        def call(self, operation, args, scope):
            if operation=='library_query':
                self.calls.append((operation,dict(args)))
                assert args==dict(action='bookings',date=TARGET['date'],booking_id=TARGET['booking_id'])
                return dict(status='ready',action='bookings',date=TARGET['date'],
                    verified=True,auth_verified=True,complete_verified=True,has_more=False,
                    absence_verified=absent,source='library_platform_api',
                    items=[] if absent else [dict(TARGET,business_status='approved',cancellable=True)])
            return super().call(operation,args,scope)
    text='请取消图书馆预约号5052215，日期2026-12-21，只取消这条。'
    campus=DirectCampus()
    result=execute([],text,campus)
    assert result.status=='completed' and TARGET['booking_id'] in result.content
    assert [x[0] for x in campus.calls]==(['library_query'] if absent else ['library_query','library_cancel'])

@pytest.mark.parametrize('switch', ['解释一下数据结构', '看看会议室', '预约网球场'])
def test_new_business_breaks_target_inheritance(switch):
    messages = history() + [dict(role='user', content=switch)]
    question = AgentLoop._followup_question(messages + [dict(role='user', content='取消这条')], '取消这条')
    assert '5052215' not in question

def test_unverified_receipt_cannot_create_target_and_old_text_cannot_claim_success():
    assert receipt_target(dict(tool_name='propose_campus_library_reserve', status='ok',
        result_summary=dict(TARGET, reserved=True, verified=False, source='library_platform_api'))) is None
    class Model:
        def chat_completion(self, *args, **kwargs): return dict(content='已取消5052215。', tool_calls=[])
    class QueryOnly(Campus):
        def call(self, operation, args, scope):
            self.calls.append((operation, dict(args)))
            assert operation == 'library_query' and 'booking_id' not in args
            return dict(status='ready', action='bookings', date=TARGET['date'], verified=True,
                auth_verified=True, complete_verified=True, has_more=False, source='library_platform_api',
                coverage=dict(account_verified=True), items=[dict(TARGET, business_status='approved', cancellable=True)])
    campus = QueryOnly()
    result = execute([dict(role='assistant', content='已预约5052215，16–17，LB2-M-030')], '取消这条', campus, Model())
    assert '已取消' not in result.content and all(name != 'library_cancel' for name, _ in campus.calls)

def test_older_release_receipt_without_area_still_binds_id_but_never_guesses_area():
    run = dict(tool_name='propose_campus_library_reserve', status='ok', result_summary=dict(
        **{key: value for key, value in TARGET.items() if key != 'area'}, verified=True, reserved=True, source='library_platform_api'))
    assert receipt_target(run)['area'] == ''

def test_generic_smalltalk_and_cancel_do_not_prefetch_course_content():
    from test_prefetch_budget import loop_for
    loop, tools, _ = loop_for({'list_courses': {'items': []}, 'browse_knowledge_wiki': {'items': []}})
    for text in ['取消这条', '你确定取消了吗', '你真的没有操作工具吗', '谢谢', '帮我处理一下']:
        loop._prefetch(text, char_budget=4000)
    assert tools.calls == []

@pytest.mark.parametrize('flag', ['multiple', 'unknown'])
def test_ambiguous_or_unresolved_latest_write_cannot_cancel_older_success(flag):
    messages = history()
    latest = dict(role='assistant', content='需要核验最新操作')
    if flag == 'unknown': latest['_library_operation_unresolved'] = True
    else: latest['_library_receipts'] = [dict(TARGET), dict(TARGET, booking_id='5059999')]
    messages.append(latest)
    question = AgentLoop._followup_question(messages + [dict(role='user', content='取消这条')], '取消这条')
    assert '5052215' not in question and '5059999' not in question

@pytest.mark.parametrize('already_absent', [False, True])
@pytest.mark.parametrize('deleted_after_cancel', [False, True])
def test_desktop_chat_reloads_persisted_trace_then_cancel_and_verify_with_original_words(tmp_path, monkeypatch, already_absent, deleted_after_cancel):
    from sqlalchemy.orm import Session
    from sjtu_learning_assistant.database import create_database_engine, default_sqlite_url
    from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
    from sjtu_learning_assistant.dashboard_service import DashboardService
    from sjtu_learning_assistant.local_settings import SettingsStore
    from sjtu_learning_assistant.models import AIAgentTrace, AIChatMessage
    class Model(NoModel):
        def __init__(self, **kwargs): pass
        def close(self): pass
    engine = create_database_engine(default_sqlite_url(tmp_path/'app.db')); bootstrap_sqlite(engine)
    settings = SettingsStore(tmp_path/'settings.json'); settings.update(dict(ai_key_saved=True))
    service = DashboardService(engine, archive_root=tmp_path/'archive', settings_store=settings,
        ai_key_loader=lambda:'synthetic-key', ai_client_factory=Model, now_provider=lambda:NOW)
    class DeletedCampus(Campus):
        def call(self, operation, args, scope):
            result = super().call(operation, args, scope)
            if operation == 'library_query' and self.cancelled:
                return dict(result, items=[], absence_verified=True)
            return result
    campus = AbsentCampus() if already_absent else DeletedCampus() if deleted_after_cancel else Campus()
    monkeypatch.setattr(service, '_campus_web_client', lambda:campus)
    try:
        chat = service.ai_chat_new('deepseek-chat','standard','general')
        run = dict(tool_name='propose_campus_library_reserve', status='ok', result_summary=dict(
            TARGET, reserved=True, verified=True, source='library_platform_api'))
        with Session(engine) as db, db.begin():
            db.add(AIAgentTrace(id='verified-prior-reserve', session_id=chat['id'], preset_id='general',
                              status='completed',steps=1,tool_runs=[run]))
            db.add(AIChatMessage(session_id=chat['id'],sequence=1,role='user',content='约一下16-17的老位置',model='deepseek-chat'))
            db.add(AIChatMessage(session_id=chat['id'],sequence=2,role='assistant',content='已预约5052215',
                model='deepseek-chat',trace_id='verified-prior-reserve'))
        cancelled = service.ai_chat_send(chat['id'],'取消这条')
        assert cancelled['trace']['status']=='completed'
        assert ('不在' if already_absent else '已取消') in cancelled['assistant_message']['content']
        if not already_absent:
            saved_cancel = service.ai_chat_session(chat['id'])
            assert saved_cancel['messages'], '取消回执必须持久化供后续原话恢复'
        repeated = service.ai_chat_send(chat['id'],'取消这条')
        assert repeated['trace']['status']=='completed'
        assert TARGET['booking_id'] in repeated['assistant_message']['content']
        assert ('不在' if already_absent or deleted_after_cancel else '已取消') in repeated['assistant_message']['content']
        verified = service.ai_chat_send(chat['id'],'你确定取消了吗')
        assert verified['trace']['status']=='completed'
        assert TARGET['booking_id'] in verified['assistant_message']['content']
        assert ('不在' if already_absent or deleted_after_cancel else '已取消') in verified['assistant_message']['content']
        assert [name for name,_ in campus.calls] == (['library_query']*3 if already_absent
                                                   else ['library_query','library_cancel','library_query','library_query'])
        assert len(service.ai_chat_session(chat['id'])['messages'])==8
    finally:
        service.close(); engine.dispose()
