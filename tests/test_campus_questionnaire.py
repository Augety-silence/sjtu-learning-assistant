from copy import deepcopy
import pytest
from sqlalchemy import create_engine
from sjtu_learning_assistant.campus_questionnaire import validate_design,make_plan,QuestionnaireService
from sjtu_learning_assistant.campus_web import CampusWebError
from sjtu_learning_assistant.campus_survey_text import plain_text
from sjtu_learning_assistant.campus_web_automation import CampusWebBroker,schemas
from sjtu_learning_assistant.agent_runtime.tools import ReadOnlyToolRegistry


def design(access='public'):
    return {'title':'测试问卷','access':access,'questions':[
        {'title':'姓名','kind':'short_text','required':True},
        {'title':'是否参加','kind':'single_choice','choices':['参加','未参加'],'required':True},
        {'title':'原因','kind':'multiple_choice','choices':['课程冲突','其他'],'required':False},
        {'title':'建议','kind':'long_text','required':False}]}

class Platform:
    def __init__(self):
        self.meta={};self.questions={};self.calls=[];self.fail=None
    def rpc(self,site,profile,command):
        assert site=='questionnaire'
        if command['operation']=='survey_view':return {'status':'dispatched'}
        assert command['operation']=='survey_request'
        action=command['action'];qid=command.get('questionnaire_id');self.calls.append((action,qid))
        if self.fail==action:raise CampusWebError('synthetic failure')
        if action=='create':
            qid=len(self.meta)+1
            self.meta[qid]={'id':qid,'name':'','description':'','permission':{'permission':0},'setting':{},'status':0,'submit_count':0,'alias':'synthetic'+str(qid)};self.questions[qid]=[];value=qid
        elif action=='metadata':value=deepcopy(self.meta[qid])
        elif action=='questions':value=deepcopy(self.questions[qid])
        elif action=='save_metadata':self.meta[qid].update(deepcopy(command['body']));value=None
        elif action=='save_questions':
            self.questions[qid]=[{k:v for k,v in q.items() if k!='new'} for q in deepcopy(command['body']) if not q.get('deleted')];value=None
        elif action=='release':self.meta[qid]['status']=1;value=None
        else:raise AssertionError(action)
        return {'status':'ok','data':value}


def dispatch(b,op,args):return b.dispatch({'operation':op,'arguments':args,'scope':'synthetic-session'})

@pytest.mark.parametrize('bad',[
    {'access':'public','questions':[]},
    dict(design(),questions=[{'title':'姓名','kind':'short_text','required':True,'identity':'name'}]),
    dict(design(),questions=[{'title':'重复','kind':'single_choice','required':True,'choices':['是','是']}]),
    dict(design(),raw={'permission':1}),
])
def test_design_rejects_invalid_or_public_identity(bad):
    with pytest.raises(CampusWebError):validate_design(bad)


def test_login_identity_and_public_plain_fill():
    d=design('login');d['questions'][0]['identity']='name';d=validate_design(d)
    fields,qs=make_plan(d,{'id':1},[])
    assert fields['permission']['permission']==1 and qs[0]['option']['auto_fill']=='name'
    fields,qs=make_plan(validate_design(design()),{'id':1},[])
    assert fields['permission']['permission']==0 and qs[0]['option']['auto_fill']==''


def test_save_then_publish_uses_independent_server_reads(tmp_path):
    p=Platform();b=CampusWebBroker(tmp_path,lambda:p,access_provider=lambda:'full')
    try:
        saved=dispatch(b,'survey_save',{'design':design()})
        e=saved['execution'];assert saved['status']=='applied' and e['saved'] and e['verified'] and not e['published']
        assert [x['kind'] for x in e['questions']]==['short_text','single_choice','multiple_choice','long_text']
        assert e['questions'][2]['choices']==['课程冲突','其他'] and e['questions'][3]['required'] is False
        read=dispatch(b,'survey_read',{'questionnaire_id':1})
        published=dispatch(b,'survey_publish',{'questionnaire_id':1,'revision':read['revision']})
        assert published['execution']['published'] and published['execution']['fill_url'].endswith('/q/synthetic1')
        assert p.calls.count(('metadata',1))>=5 and p.calls[-2:]==[('metadata',1),('questions',1)]
        assert dispatch(b,'survey_save',{'design':design()})['proposal_id']==saved['proposal_id']
        assert len(p.meta)==1
    finally:b.vault.close()


def test_confirmation_reject_and_changed_revision_never_write(tmp_path):
    p=Platform();b=CampusWebBroker(tmp_path,lambda:p)
    try:
        pending=dispatch(b,'survey_save',{'design':design()});assert pending['status']=='pending' and p.calls==[]
        rejected=b.proposal(pending['proposal_id'],'synthetic-session','reject');assert rejected['status']=='rejected' and not p.meta
        pending=dispatch(b,'survey_save',{'design':design()});saved=b.proposal(pending['proposal_id'],'synthetic-session','apply')
        before=saved['execution'];publish=dispatch(b,'survey_publish',{'questionnaire_id':1,'revision':before['revision']})
        p.meta[1]['name']='外部修改'
        assert b.proposal(publish['proposal_id'],'synthetic-session','apply')['status']=='conflict'
        assert ('release',1) not in p.calls
    finally:b.vault.close()


def test_update_preserves_question_and_option_identity_and_protects_answers(tmp_path):
    p=Platform();s=QuestionnaireService(lambda:p)
    row={'profile':'default','changes':{},'command':{'operation':'survey_save','design':validate_design(design()),'questionnaire_id':None}}
    initial=s.execute(row);ids=[q['id'] for q in p.questions[1]];values=[x['value'] for x in p.questions[1][1]['option']['items']]
    d=design();d['questions'][1]['choices'].append('待定')
    s.execute({'profile':'default','changes':{},'command':{'operation':'survey_save','design':validate_design(d),'questionnaire_id':1,'revision':initial['revision']}})
    assert ids==[q['id'] for q in p.questions[1]] and values==[x['value'] for x in p.questions[1][1]['option']['items']][:2]
    p.meta[1]['submit_count']=1;before=s.read('default',1);calls=len(p.calls)
    with pytest.raises(CampusWebError,match='已有答卷'):s.execute({'profile':'default','changes':{},'command':{'operation':'survey_save','design':validate_design(design()),'questionnaire_id':1,'revision':before['revision']}})
    assert all(action not in {'save_metadata','save_questions'} for action,qid in p.calls[calls:])


def test_partial_failure_returns_id_and_does_not_create_duplicate(tmp_path):
    p=Platform();p.fail='save_questions';b=CampusWebBroker(tmp_path,lambda:p,access_provider=lambda:'full')
    try:
        value=dispatch(b,'survey_save',{'design':design()})
        assert value['status']=='conflict' and value['execution']['questionnaire_id']==1 and value['execution']['verified'] is False
        with pytest.raises(CampusWebError,match='不能重复创建'):dispatch(b,'survey_save',{'design':design()})
        assert len(p.meta)==1
    finally:b.vault.close()


def test_registry_exposes_structured_tools_and_records_approval(tmp_path):
    p=Platform();b=CampusWebBroker(tmp_path,lambda:p);engine=create_engine('sqlite://')
    class Client:
        def call(self,op,args,scope):return b.dispatch({'operation':op,'arguments':args,'scope':scope})
    try:
        registry=ReadOnlyToolRegistry(engine,campus_web=Client(),config_scope='synthetic-session')
        value=registry.execute('propose_campus_survey_save',{'design':design()},registry.names)
        assert value.result['status']=='pending' and value.result_summary['approval']=='pending_user'
        schema=next(s for s in schemas() if s['function']['name']=='propose_campus_survey_save')
        assert 'script' not in schema['function']['parameters']['properties']
    finally:b.vault.close();engine.dispose()


def test_general_preset_and_campus_scope_include_structured_tools():
    from sjtu_learning_assistant.agent_runtime.presets import PresetLoader
    from sjtu_learning_assistant.agent_runtime.campus_intent import CAMPUS_TASK_TOOLS
    names={'campus_survey_read','propose_campus_survey_save','propose_campus_survey_publish'}
    preset=PresetLoader().get('general')
    assert names<=set(preset.allowed_tools) and names<=CAMPUS_TASK_TOOLS


def test_grid_contract_is_one_based_and_bad_layout_cannot_publish(tmp_path):
    p=Platform();b=CampusWebBroker(tmp_path,lambda:p,access_provider=lambda:'full')
    try:
        saved=dispatch(b,'survey_save',{'design':design()})
        assert [(q['row'],q['col']) for q in p.questions[1]]==[(1,1),(2,1),(3,1),(4,1)]
        p.questions[1][0]['row']=0
        bad=dispatch(b,'survey_read',{'questionnaire_id':1})
        assert not bad['layout_valid']
        outcome=dispatch(b,'survey_publish',{'questionnaire_id':1,'revision':bad['revision']})
        assert outcome['status']=='conflict' and ('release',1) not in p.calls
    finally:b.vault.close()


def test_release_of_already_published_verified_survey_is_idempotent(tmp_path):
    p=Platform();b=CampusWebBroker(tmp_path,lambda:p,access_provider=lambda:'full')
    try:
        dispatch(b,'survey_save',{'design':design()})
        for _ in range(2):
            before=dispatch(b,'survey_read',{'questionnaire_id':1})
            result=dispatch(b,'survey_publish',{'questionnaire_id':1,'revision':before['revision']})
            assert result['execution']['published']
        assert p.calls.count(('release',1))==1
    finally:b.vault.close()


def test_numeric_precision_bounds_description_and_server_read(tmp_path):
    p=Platform();b=CampusWebBroker(tmp_path,lambda:p,access_provider=lambda:'full')
    d={'title':'价格调研','access':'public','questions':[{'title':'太便宜不敢买的价格','kind':'number','required':True,'min':0,'step':0.1,'precision':1,'description':'请输入金额（元）\n保留一位小数'}]}
    try:
        saved=dispatch(b,'survey_save',{'design':d})
        assert saved['execution']['saved'] and saved['execution']['verified']
        question=saved['execution']['questions'][0]
        assert question['kind']=='number' and question['precision']==1 and question['step']==0.1
        assert question['description']==d['questions'][0]['description']
        assert p.questions[1][0]['type']==5 and p.questions[1][0]['option']['limit_min']
        assert not p.questions[1][0]['option']['limit_max']
    finally:b.vault.close()

@pytest.mark.parametrize('fields',[{'min':10,'max':1},{'step':0},{'precision':-1},{'precision':True},{'max':float('inf')}])
def test_bad_numeric_constraints_never_write(fields):
    d={'title':'价格','access':'public','questions':[dict(title='金额',kind='number',required=True,**fields)]}
    with pytest.raises(CampusWebError):validate_design(d)


def test_plain_remarks_move_matching_option_details_without_losing_scenario():
    d=design();d['questions'][1].update(description='<p>按实际情况填写。<br/>参加（包含线上参与）<br/>未参加</p>')
    normalized=validate_design(d)
    q=normalized['questions'][1]
    assert q['description']=='按实际情况填写。'
    assert q['choices']==['参加（包含线上参与）','未参加']
    fields,questions=make_plan(normalized,{'id':1},[])
    assert questions[1]['description']=='按实际情况填写。'
    assert '<p>' not in questions[1]['description']
    assert '<p>' in fields['description']  # 问卷总说明仍使用平台富文本。
    old=deepcopy(questions)
    old[1]['description']='<p>按实际情况填写。<br/>参加（包含线上参与）<br/>未参加</p>'
    old[1]['option']['items'][0]['title']='参加'
    _,fixed=make_plan(normalized,{'id':1},old)
    assert fixed[1]['option']['items'][0]['value']==old[1]['option']['items'][0]['value']


def test_encoded_markup_and_numeric_comparisons_are_handled_as_text():
    from sjtu_learning_assistant.campus_survey_text import plain_text
    assert plain_text('&lt;p&gt;金额 ≤ 5，比例 < 10%<br/>无需 **加粗**&lt;/p&gt;')=='金额 ≤ 5，比例 < 10%\n无需 加粗'


def branching_design():
    d=design()
    d['questions'][1]['choices'].append('退出')
    d['questions'][1]['finish_on']=['退出']
    d['questions'][2]['show_when']=[[{'question':'是否参加','operator':'equals','choice':'未参加'}]]
    return d


def test_conditional_questions_and_finish_options_survive_api_roundtrip(tmp_path):
    p=Platform();b=CampusWebBroker(tmp_path,lambda:p,access_provider=lambda:'full')
    try:
        saved=dispatch(b,'survey_save',{'design':branching_design(),'summary':'创建包含条件分支的公开草稿'})
        assert saved['status']=='applied' and saved['execution']['verified']
        qs=p.questions[1];items=qs[1]['option']['items'];value={plain_text(x['title']):x['value'] for x in items}
        def visible(q, answer):
            return not q.get('visible_logic') or any(all((answer==c['value']) if c['type']=='only_choose' else (answer!=c['value']) for c in group) for group in q['visible_logic'])
        assert visible(qs[2],value['未参加']) and not visible(qs[2],value['参加'])
        assert not visible(qs[2],value['退出']) and not visible(qs[3],value['退出'])
        before=dispatch(b,'survey_read',{'questionnaire_id':1})
        assert len(before['questions'][2]['show_when'][0])==2
        rebuilt={'title':before['title'],'access':before['access'],'questions':[{k:v for k,v in q.items() if k!='question_id'} for q in before['questions']]}
        dispatch(b,'survey_save',{'design':rebuilt,'questionnaire_id':1,'revision':before['revision']})
        assert [q['id'] for q in p.questions[1]]==[q['question_id'] for q in before['questions']]
        assert dispatch(b,'survey_read',{'questionnaire_id':1})['questions']==before['questions']
    finally:b.vault.close()


def test_or_groups_and_multiselect_includes_are_not_flattened():
    d=design();d['questions'][3]['show_when']=[
        [{'question':'是否参加','operator':'equals','choice':'参加'}],
        [{'question':'原因','operator':'includes','choice':'其他'}]]
    _,qs=make_plan(validate_design(d),{'id':1},[])
    assert len(qs[3]['visible_logic'])==2
    assert qs[3]['visible_logic'][1][0]['type']=='contains'


@pytest.mark.parametrize('condition',[
    {'question':'建议','operator':'equals','choice':'不存在'},
    {'question':'是否参加','operator':'eval','choice':'参加'},
    {'question':'是否参加','operator':'equals','choice':'不存在'},
])
def test_invalid_branches_are_rejected_before_saving(condition):
    d=design();d['questions'][2]['show_when']=[[condition]]
    with pytest.raises(CampusWebError):validate_design(d)


def test_rewriting_existing_logic_cannot_remove_source_or_change_collected_answers():
    d=validate_design(branching_design());meta={'id':1};_,qs=make_plan(d,meta,[])
    changed=design();changed['questions'].pop(1)
    with pytest.raises(CampusWebError):make_plan(validate_design(changed),meta,qs)
    changed=branching_design();changed['questions'][2]['show_when']=[]
    with pytest.raises(CampusWebError,match='已有答卷'):make_plan(validate_design(changed),dict(meta,submit_count=1),qs)


def test_platform_plain_text_roundtrip_keeps_text_and_logic_ids(tmp_path):
    from sjtu_learning_assistant.campus_survey_text import plain_text
    p = Platform()
    b = CampusWebBroker(tmp_path, lambda: p, access_provider=lambda: 'full')
    d = branching_design()
    d['questions'][0].update(title='名称 < 4 & 同意', description='第一行\n第二行')
    try:
        saved = dispatch(b, 'survey_save', {'design': d})
        assert saved['execution']['saved']
        q = p.questions[1][0]
        assert q['title'] == '名称 < 4 & 同意'
        assert '<p>' not in q['title'] and '&lt;' not in q['title']
        assert plain_text(q['description']) == '第一行\n第二行'
        assert '<br/>' not in q['description']
        assert p.questions[1][1]['option']['items'][0]['title'] == '参加'
        assert saved['execution']['questions'][0]['title'] == '名称 < 4 & 同意'
        before = dispatch(b, 'survey_read', {'questionnaire_id': 1})
        rebuilt = dict(title=before['title'], access=before['access'], questions=[
            {k: v for k, v in q.items() if k != 'question_id'} for q in before['questions']])
        ids = [q['id'] for q in p.questions[1]]
        option_values = [o['value'] for o in p.questions[1][1]['option']['items']]
        dispatch(b, 'survey_save', dict(design=rebuilt, questionnaire_id=1, revision=before['revision']))
        assert ids == [q['id'] for q in p.questions[1]]
        assert option_values == [o['value'] for o in p.questions[1][1]['option']['items']]
        assert dispatch(b, 'survey_read', {'questionnaire_id': 1})['questions'] == before['questions']
    finally:
        b.vault.close()


def test_save_records_grid_row_count_and_read_detects_missing_rows(tmp_path):
    p = Platform()
    b = CampusWebBroker(tmp_path, lambda: p, access_provider=lambda: 'full')
    try:
        saved = dispatch(b, 'survey_save', {'design': design()})
        assert p.meta[1].get('row_count') == 4
        before = saved['execution']
        p.meta[1]['row_count'] = 0
        broken = dispatch(b, 'survey_read', {'questionnaire_id': 1})
        assert broken['revision'] != before['revision']
        assert not broken['layout_valid']
        outcome = dispatch(b, 'survey_publish', dict(questionnaire_id=1, revision=broken['revision']))
        assert outcome['status'] == 'conflict'
        assert ('release', 1) not in p.calls
    finally:
        b.vault.close()


@pytest.mark.parametrize('location', ['title', 'description', 'choice'])
def test_unresolved_prices_can_save_draft_but_cannot_publish(tmp_path, location):
    p = Platform()
    b = CampusWebBroker(tmp_path, lambda: p, access_provider=lambda: 'full')
    d = design()
    if location == 'choice':
        d['questions'][1]['choices'][0] = '支付【本轮卡费】元'
    else:
        d['questions'][0][location] = '本轮价格【本轮杯价】元'
    try:
        saved = dispatch(b, 'survey_save', {'design': d})
        before = saved['execution']
        assert before['saved'] and not before['published']
        assert before.get('publish_ready') is False
        assert before.get('publish_blockers')
        outcome = dispatch(b, 'survey_publish', dict(questionnaire_id=1, revision=before['revision']))
        assert outcome['status'] == 'conflict'
        assert '价格占位符' in outcome['error']
        assert ('release', 1) not in p.calls
    finally:
        b.vault.close()

def compound_design():
    return {'title': '复合问卷', 'access': 'public', 'questions': [
        {'title': '生活费与在校安排', 'kind': 'numeric_fields', 'required': True,
         'fields': [{'title': '月生活费（元）', 'format': 'hundreds'},
                    {'title': '在校天数', 'format': 'days_120'}], 'show_when': []},
        {'title': '考虑因素', 'kind': 'matrix_single_choice', 'required': True,
         'rows': ['提神', '口味'], 'choices': ['1 不重要', '2 一般', '3 重要'], 'show_when': []}]}


def test_compound_roundtrip_uses_native_types_and_one_row_per_question(tmp_path):
    p = Platform(); b = CampusWebBroker(tmp_path, lambda: p, access_provider=lambda: 'full')
    try:
        saved = dispatch(b, 'survey_save', {'design': compound_design()})['execution']
        assert saved['saved'] and saved['verified'] and saved['layout_valid']
        assert p.meta[1]['row_count'] == 2
        table, matrix = p.questions[1]
        assert table['type'] == 8 and table['option']['max_rows'] == 1
        assert len(table['option']['columns']) == 2
        assert matrix['type'] == 10 and len(matrix['option']['items']) == 2
        assert matrix['option']['default'] is None
        assert not table.get('visible_logic') and not matrix.get('visible_logic')
        assert saved['questions'][0]['fields'] == compound_design()['questions'][0]['fields']
        assert saved['questions'][1]['rows'] == ['提神', '口味']
        rebuilt = dict(title=saved['title'], access=saved['access'],
                       questions=[{k: v for k, v in q.items() if k != 'question_id'} for q in saved['questions']])
        again = dispatch(b, 'survey_save', dict(design=rebuilt, questionnaire_id=1, revision=saved['revision']))['execution']
        assert again['questions'] == saved['questions']
        assert dispatch(b, 'survey_publish', dict(questionnaire_id=1, revision=again['revision']))['execution']['published']
    finally:
        b.vault.close()


@pytest.mark.parametrize('kind,accepted,rejected', [
    ('nonnegative_integer', ['0', '1', '49', '120', '1000'], ['-1', '1.5', '', '1e3']),
    ('nonnegative_decimal', ['0', '0.0', '7.9', '29', '120.50'], ['-1', '', '1e3', 'NaN']),
    ('hundreds', ['0', '100', '2000', '2500'], ['-100', '50', '2550', '2000.5']),
    ('days_120', ['0', '1', '99', '100', '119', '120'], ['-1', '121', '1000', '1.5']),
])
def test_compound_numeric_formats_enforce_document_bounds(kind, accepted, rejected):
    import re
    from sjtu_learning_assistant.campus_survey_compound import NUMERIC_FORMATS
    pattern = NUMERIC_FORMATS[kind]
    assert all(re.fullmatch(pattern, value) for value in accepted)
    assert not any(re.fullmatch(pattern, value) for value in rejected)


@pytest.mark.parametrize('mutation', [
    lambda d: d['questions'][0]['fields'][0].update(format='arbitrary_regex'),
    lambda d: d['questions'][0]['fields'][0].update(regex='.*'),
    lambda d: d['questions'][0]['fields'].append(deepcopy(d['questions'][0]['fields'][0])),
    lambda d: d['questions'][0].update(choices=['是', '否']),
    lambda d: d['questions'][0].update(rows=['一', '二']),
    lambda d: d['questions'][1].update(fields=[{'title': '价格', 'format': 'hundreds'}]),
    lambda d: d['questions'][1].update(rows=['提神', '提神']),
    lambda d: d['questions'][1].update(choices=['1', '1']),
    lambda d: d['questions'][1].update(rows=['提神']),
    lambda d: d['questions'][1].update(default='1'),
    lambda d: d['questions'][1].update(min=0),
])
def test_compound_invalid_or_mixed_structure_never_writes(mutation):
    d = compound_design(); mutation(d)
    with pytest.raises(CampusWebError):
        validate_design(d)


def test_compound_updates_preserve_values_and_protect_collected_answers():
    d = validate_design(compound_design())
    _, old = make_plan(d, {'id': 1}, [])
    old[0]['option']['columns'][0]['dataIndex'] = 'preserved_field'
    old[1]['option']['items'][0]['value'] = 'preserved_row'
    old[1]['option']['columns'][0]['value'] = 'preserved_choice'
    _, after = make_plan(d, {'id': 1, 'submit_count': 1}, old)
    assert after[0]['option']['columns'][0]['dataIndex'] == 'preserved_field'
    assert after[1]['option']['items'][0]['value'] == 'preserved_row'
    assert after[1]['option']['columns'][0]['value'] == 'preserved_choice'
    changed = compound_design(); changed['questions'][0]['fields'][0]['format'] = 'nonnegative_decimal'
    with pytest.raises(CampusWebError, match='已有答卷'):
        make_plan(validate_design(changed), {'id': 1, 'submit_count': 1}, old)
    changed = compound_design(); changed['questions'][1]['rows'].reverse()
    with pytest.raises(CampusWebError, match='已有答卷'):
        make_plan(validate_design(changed), {'id': 1, 'submit_count': 1}, old)


@pytest.mark.parametrize('mutation', [
    lambda qs: qs[0]['option'].update(max_rows=2),
    lambda qs: qs[0]['option']['columns'][0].update(regex='.+'),
    lambda qs: qs[0]['option']['columns'][0].update(select=['选项']),
    lambda qs: qs[1]['option'].update(default='option1'),
    lambda qs: qs[1]['option']['items'][1].update(value=qs[1]['option']['items'][0]['value']),
])
def test_unknown_compound_configuration_cannot_be_rewritten(mutation):
    d = validate_design(compound_design()); _, old = make_plan(d, {'id': 1}, [])
    mutation(old)
    with pytest.raises(CampusWebError, match='不支持'):
        make_plan(d, {'id': 1}, old)


@pytest.mark.parametrize('location', ['field', 'matrix_row', 'matrix_choice'])
def test_compound_unresolved_price_is_a_publish_blocker(tmp_path, location):
    p = Platform(); b = CampusWebBroker(tmp_path, lambda: p, access_provider=lambda: 'full')
    d = compound_design()
    if location == 'field': d['questions'][0]['fields'][0]['title'] = '【本轮卡费】元'
    elif location == 'matrix_row': d['questions'][1]['rows'][0] = '【本轮杯价】'
    else: d['questions'][1]['choices'][0] = '【本轮杯价】元'
    try:
        before = dispatch(b, 'survey_save', {'design': d})['execution']
        assert not before['publish_ready']
        outcome = dispatch(b, 'survey_publish', dict(questionnaire_id=1, revision=before['revision']))
        assert outcome['status'] == 'conflict' and ('release', 1) not in p.calls
    finally:
        b.vault.close()

def test_survey_receipts_are_scoped_and_read_recording_is_explicit(tmp_path):
    p = Platform(); calls = []
    def record(scope, action, result, identity):
        calls.append((scope, action, result['verified'], identity))
        return True
    b = CampusWebBroker(tmp_path, lambda: p, access_provider=lambda: 'full', receipt_recorder=record)
    try:
        saved = dispatch(b, 'survey_save', {'design': compound_design()})['execution']
        assert saved['history_recorded'] is True
        dispatch(b, 'survey_read', {'questionnaire_id': 1})
        assert len(calls) == 1
        value = dispatch(b, 'survey_read', {'questionnaire_id': 1, 'record_history': True})
        assert value['history_recorded'] is True
        assert [c[1] for c in calls] == ['survey_save', 'survey_read']
        assert all(c[0] == 'synthetic-session' and c[2] for c in calls)
        with pytest.raises(CampusWebError):
            dispatch(b, 'survey_read', {'questionnaire_id': 1, 'record_history': 'yes'})
    finally:
        b.vault.close()


def test_history_failure_does_not_relabel_successful_survey_as_failed(tmp_path):
    p = Platform()
    def fail(*args):
        raise RuntimeError('isolated history failure')
    b = CampusWebBroker(tmp_path, lambda: p, access_provider=lambda: 'full', receipt_recorder=fail)
    try:
        result = dispatch(b, 'survey_save', {'design': compound_design()})['execution']
        assert result['saved'] and result['verified'] and result['history_recorded'] is False
    finally:
        b.vault.close()
