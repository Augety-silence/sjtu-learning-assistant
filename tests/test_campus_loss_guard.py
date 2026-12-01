"""真实保存警告反例：取消后不能被完整访问的自动恢复再次保存。"""
import json
import uuid

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.campus_web_automation import CampusWebBroker
from sjtu_learning_assistant.campus_web import CampusWebError


def warning():
    return {'status':'ready', 'snapshot_id':str(uuid.uuid4()),
            'dialog':{'active':True, 'historical_answer_loss':True},
            'blocking_warning':'本次保存会丢失历史答卷数据',
            'items':[{'ref':'e1','label':'否','operations':['click']},
                     {'ref':'e2','label':'是','operations':['click']}]}


@pytest.mark.parametrize('ending', ['cancel', 'unverified_cancel', 'prose', 'second_save', 'same_batch', 'cancel_error'])
def test_loss_warning_stops_recovery_and_additional_writes(ending):
    class Client:
        def __init__(self): self.actions=[]
        def call(self, operation, args, scope):
            if operation=='status': return {'supported':True,'access_mode':'full','states':[]}
            if operation=='open': return {'status':'opening'}
            if operation=='read':
                return {'status':'ready','snapshot_id':str(uuid.uuid4()),'items':[{'ref':'e1','label':'保存'}]}
            assert operation=='propose'
            self.actions.append(args)
            if len(self.actions)==1:
                return {'proposal_id':'web-save','target':'campus_web','status':'applied',
                        'execution':{'status':'dispatched','page':warning()}}
            if ending=='cancel_error': raise CampusWebError('页面引用已变化',category='conflict',retryable=True)
            verified=ending=='cancel'
            return {'proposal_id':'web-cancel','target':'campus_web','status':'applied','changes':{'目标':'否','操作':'click'},
                    'execution':{'status':'dispatched','cancelled_loss_warning':verified,
                                 'page':{'status':'ready','snapshot_id':str(uuid.uuid4()),'items':[]} if verified else warning()}}
    def call(name, args):
        return {'id':str(uuid.uuid4()),'type':'function','function':{'name':name,'arguments':json.dumps(args)}}
    class Model:
        def __init__(self): self.calls=0
        def chat_completion(self, messages, **kwargs):
            self.calls+=1
            assert self.calls<=3, '取消或报告未完成后不应再调用模型'
            if self.calls==1: tools=[call('campus_web_read',{'site':'questionnaire'})]
            else:
                page=next(json.loads(m['content']) for m in reversed(messages) if m.get('role')=='tool')
                page=page.get('execution',{}).get('page',page)
                args={'site':'questionnaire','snapshot_id':page['snapshot_id'],'ref':'e1','operation':'click'}
                if self.calls==2:
                    tools=[call('propose_campus_web_action',args)]
                    if ending=='same_batch': tools.append(call('propose_campus_web_action',args))
                elif ending=='prose': return {'content':'保存未完成，需要继续保存。','tool_calls':[]}
                else:
                    if ending=='second_save': args['operation']='fill';args['value']='再次保存'
                    tools=[call('propose_campus_web_action',args)]
            return {'content':'','tool_calls':tools}
    engine=create_engine('sqlite://'); client=Client(); model=Model();events=[]
    try:
        _,presets=PresetLoader().load()
        registry=ReadOnlyToolRegistry(engine,campus_web=client,config_scope='loss-regression')
        question='继续在交大问卷平台保存并核验现有问卷'
        result=AgentLoop(model,registry,presets['general']).run([{'role':'user','content':question}],
                    user_text=question,max_tokens=500,temperature=0,event_callback=lambda kind,payload:events.append((kind,payload)))
        assert result.status=='failed' and '保存未完成' in result.content
        assert len(client.actions)==(2 if ending in {'cancel','unverified_cancel','cancel_error'} else 1)
        assert not any(kind=='status' and payload.get('reason','').startswith('网页控件已变化') for kind,payload in events)
        assert ('已核验警告关闭并取消保存' in result.content)==(ending=='cancel')
        assert any(kind=='tool' and payload['tool_name']=='propose_campus_web_action' for kind,payload in events)
    finally: engine.dispose()


@pytest.mark.parametrize('mode', ['confirm','full'])
@pytest.mark.parametrize('failure', [False,True])
def test_broker_verifies_loss_warning_cancel_after_animation(tmp_path,monkeypatch,mode,failure):
    class Site:
        def __init__(self): self.reads=0
        def rpc(self,site,profile,args):
            if args['operation']=='inspect':
                return {'status':'ready','label':'否','operations':['click'],'historical_answer_loss':True}
            if args['operation']=='click': return {'status':'dispatched'}
            self.reads+=1
            if failure: raise CampusWebError('回读连接中断',category='connection')
            return warning() if self.reads<3 else {'status':'ready','snapshot_id':str(uuid.uuid4()),'items':[]}
    monkeypatch.setattr('sjtu_learning_assistant.campus_web_automation.time.sleep',lambda _:None)
    site=Site();broker=CampusWebBroker(tmp_path,lambda:site,access_provider=lambda:mode)
    try:
        row=broker.dispatch({'operation':'propose','arguments':{'site':'questionnaire','operation':'click','ref':'e1','snapshot_id':str(uuid.uuid4())},'scope':'regression'})
        assert 'loss_warning_cancel' not in row
        if mode=='confirm':
            assert row['status']=='pending' and site.reads==0
            row=broker.proposal(row['proposal_id'],'regression','apply')
        assert row['status']=='applied'
        assert row['execution']['cancelled_loss_warning'] is (not failure)
        assert site.reads==(1 if failure else 3)
    finally: broker.close()
