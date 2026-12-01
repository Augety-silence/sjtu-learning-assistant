import json
from sjtu_learning_assistant.agent_runtime.campus_context import compact_campus_pages


def test_compaction_keeps_current_refs_and_original_user_goal():
    messages=[{'role':'system','content':'规则'},{'role':'user','content':'完成七题，保存但不发布'}]
    for n in range(35):
        messages.extend([{'role':'assistant','content':'','tool_calls':[{'id':str(n),'function':{'name':'campus_web_read','arguments':'{}'}}]},
                         {'role':'tool','name':'campus_web_read','tool_call_id':str(n),'content':json.dumps({'status':'ready','snapshot_id':'p'+str(n),'text':'旧页面'*1000,'items':[{'ref':'e1'}]})}])
    compact_campus_pages(messages)
    assert len(messages)<=50 and messages[1]['content']=='完成七题，保存但不发布'
    latest=json.loads(messages[-1]['content'])
    assert latest['snapshot_id']=='p34' and latest['items']==[{'ref':'e1'}]
    for i,m in enumerate(messages):
        if m.get('tool_calls'):
            assert messages[i+1]['tool_call_id']==m['tool_calls'][0]['id']
    old=[json.loads(m['content']) for m in messages if m.get('role')=='tool'][:-1]
    assert all(p['historical'] and 'snapshot_id' not in p for p in old)


def test_post_action_page_is_compacted_but_execution_evidence_is_preserved():
    messages=[{'role':'tool','name':'propose_campus_web_action','content':json.dumps({'status':'applied','proposal_id':'web-1','changes':{'内容':'姓名'},'execution':{'verified':True,'page':{'status':'ready','snapshot_id':'p1','items':[{'ref':'e1'}]}}})}]
    compact_campus_pages(messages,keep_latest=False)
    value=json.loads(messages[0]['content'])
    assert value['execution']['verified'] is True and value['changes']['内容']=='姓名'
    assert 'page' not in value['execution']
    assert value['execution']['historical_page']['historical']


def test_compaction_removes_stale_public_refs_but_keeps_latest_description():
    messages=[]
    for n in range(2):
        messages.extend([{'role':'assistant','content':'正在点击旧控件e99' if n==0 else '当前页面描述','tool_calls':[{'id':str(n)}]},
                         {'role':'tool','name':'campus_web_read','tool_call_id':str(n),'content':json.dumps({'snapshot_id':'p'+str(n),'items':[]})}])
    compact_campus_pages(messages)
    assert messages[0]['content']=='' and messages[0]['tool_calls']==[{'id':'0'}]
    assert messages[2]['content']=='当前页面描述'
