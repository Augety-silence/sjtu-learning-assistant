from sjtu_learning_assistant.chat_task_state import trace_state

def test_round_state_preserves_pending_confirmation_and_terminal_failures():
    assert trace_state(None,[])=='unknown'
    assert trace_state('failed',[])=='failed'
    assert trace_state('timeout',[])=='incomplete'
    assert trace_state('max_steps',[])=='incomplete'
    assert trace_state('completed',[{'status':'rejected'}])=='completed'
    assert trace_state('completed',[{'status':'ok','result_summary':{'approval':'pending_user'}}])=='incomplete'
    assert trace_state('completed',[{'status':'ok','result_summary':{'content_status':'unavailable'}}])=='completed'
    assert trace_state('completed',[{'status':'ok','result_summary':{'count':4}}])=='completed'


def test_rejected_read_and_recovery_do_not_leave_a_finished_round_incomplete():
    runs = [
        {'tool_name': 'read_compiled_knowledge', 'status': 'rejected', 'result_summary': {'status': 'error'}},
        {'tool_name': 'read_compiled_knowledge', 'status': 'ok', 'result_summary': {'status': 'ok'}},
    ]
    assert trace_state('completed', runs) == 'completed'
    assert trace_state('failed', runs) == 'failed'
    assert trace_state('timeout', runs) == 'incomplete'
    assert trace_state('max_steps', runs) == 'incomplete'


def test_user_confirmation_resolution_closes_pending_round():
    assert trace_state('completed', [{'status':'ok', 'result_summary':{'status':'proposed'}}]) == 'incomplete'
    for status in ['applied', 'cancelled']:
        assert trace_state('completed', [{'status':'ok', 'result_summary':{'status': status, 'approval': status}}]) == 'completed'


def test_latest_message_and_live_binding_control_session_badge():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sjtu_learning_assistant.models import Base, AIChatSession, AIChatMessage, AIAgentTrace, AITask, AITaskEvent
    from sjtu_learning_assistant.chat_task_state import session_task_states

    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(AIChatSession(id='synthetic', title='验收', model='auto', thinking_depth='standard'))
        db.add(AIAgentTrace(id='trace', session_id='synthetic', preset_id='general', status='completed', steps=1,
            tool_runs=[{'status':'rejected','result_summary':{'status':'error'}}]))
        db.flush()
        db.add(AIChatMessage(session_id='synthetic', sequence=1, role='assistant', content='合成已完成结果', trace_id='trace'))
        db.flush()
        assert session_task_states(db, ['synthetic']) == {'synthetic':'completed'}
        task=AITask(id='task', page_id='ai', capability_id='chat', status='running', input_token_budget=1000,
            output_token_budget=1000, max_model_calls=2)
        db.add(task)
        db.flush()
        db.add(AITaskEvent(task_id='task', sequence=1, kind='chat_binding', payload={'session_id':'synthetic'}))
        db.flush()
        assert session_task_states(db, ['synthetic']) == {'synthetic':'running'}
        task.status='completed'
        db.flush()
        assert session_task_states(db, ['synthetic']) == {'synthetic':'completed'}
        db.add(AIChatMessage(session_id='synthetic', sequence=2, role='user', content='新请求尚未回复'))
        db.flush()
        assert session_task_states(db, ['synthetic']) == {'synthetic':'unknown'}
    engine.dispose()


def test_recovery_binding_is_owned_by_session_and_requires_live_task():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sjtu_learning_assistant.models import Base, AITask, AITaskEvent
    from sjtu_learning_assistant.chat_task_state import active_session_task
    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        task = AITask(id='recover', page_id='ai', capability_id='chat', status='running',
                      input_token_budget=1000, output_token_budget=1000, max_model_calls=2)
        db.add(task)
        db.flush()
        db.add(AITaskEvent(task_id='recover', sequence=1, kind='chat_binding',
                           payload={'session_id':'owner', 'user_message_id':42}))
        db.flush()
        assert active_session_task(db, 'owner')['user_message_id'] == '42'
        assert active_session_task(db, 'other') is None
        task.status = 'completed'
        db.flush()
        assert active_session_task(db, 'owner') is None
    engine.dispose()
