from sjtu_learning_assistant.chat_task_state import trace_state

def test_execution_does_not_imply_completion_when_unexecuted_or_pending():
    assert trace_state(None,[])=='unknown'
    assert trace_state('failed',[])=='failed'
    assert trace_state('timeout',[])=='incomplete'
    assert trace_state('max_steps',[])=='incomplete'
    assert trace_state('completed',[{'status':'rejected'}])=='incomplete'
    assert trace_state('completed',[{'status':'ok','result_summary':{'approval':'pending_user'}}])=='incomplete'
    assert trace_state('completed',[{'status':'ok','result_summary':{'content_status':'unavailable'}}])=='incomplete'
    assert trace_state('completed',[{'status':'ok','result_summary':{'count':4}}])=='completed'
