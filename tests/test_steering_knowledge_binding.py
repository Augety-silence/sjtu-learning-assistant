"""运行中换课重新绑定知识证据；真实任务补充、Wiki 与 MD 正文回归。"""
import json
from types import SimpleNamespace

import pytest

from sjtu_learning_assistant.agent_runtime import AgentLoop, AgentPreset, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.tools import AgentToolError
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.knowledge_wiki import CourseWiki
from sjtu_learning_assistant.chat_steering import ChatSteeringControl
from test_chat_steering_service_20261124 import service, start

INITIAL = '数据结构 双端队列考嘛'
STEERING = '不看这个了，文本分析大作业提交办法呢'
TOOLS = ('browse_knowledge_wiki', 'read_compiled_knowledge', 'search_compiled_knowledge')


def corpus(tmp_path):
    archive = tmp_path / 'audit-archive'
    target = archive / 'Knowledge Markdown'
    state = {'version': 1, 'source_root': str(archive), 'items': {}}
    metadata = {}
    for course, name, title, body in [
        ('DS1', '数据结构', '双端队列.pdf', '# 双端队列\n双端队列允许首尾两端插入和删除。'),
        ('TA1', '文本分析', 'Group Project.pptx', '# 大作业提交办法\n大作业提交到 Canvas 课程作业区。'),
    ]:
        relative = f'秋/{name}/{title}'
        original = archive / relative
        original.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(b'original')
        md = target / 'Courses' / (relative + '.md')
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_bytes(body.encode('utf-8'))
        state['items'][relative] = {'text_ready': True, 'status': 'completed', 'contract': 'course-summary-v1'}
        metadata[relative] = dict(term_id='term:30', course_id=course, term_name='秋', course_name=name)
    marker = target / '99_System/Course-Sync.json'
    marker.parent.mkdir(parents=True)
    marker.write_text(json.dumps(state), encoding='utf-8')
    knowledge = CompiledKnowledge(lambda: SimpleNamespace(archive_root=str(archive)), tmp_path/'projects.json', metadata=lambda: metadata)

    def runner(model, system, content):
        data = json.loads(content)
        ids = [s['id'] for s in data['sources']]
        if 'draft' in data:
            return json.dumps(dict(approved=True, covered_documents=ids, issues=[]))
        # 受控精炼器仅提供可定位引用；正文始终由实际 MD 读取工具读取。
        topic = '双端队列' if '双端队列' in content else '大作业提交办法'
        return json.dumps(dict(title='课程知识地图', overview=topic + ' ' + f'[source:{ids[0]}]',
            covered_documents=ids, concepts=[dict(name=topic, aliases=[],
            markdown=topic + ' ' + ' '.join(f'[source:{i}]' for i in ids), source_ids=ids)], relations=[]), ensure_ascii=False)
    wiki = CourseWiki(knowledge, runner)
    knowledge.wiki = wiki.browse
    wiki._persist(dict(version=1, contract='course-wiki-v1', courses={g['id']: dict(batches=wiki._plan_batches(g, {})) for g in wiki.snapshot()}))
    wiki.refresh()
    return knowledge


def call(course):
    return dict(content='', tool_calls=[dict(id='catalog-'+course, type='function', function=dict(
        name='browse_knowledge_wiki', arguments=json.dumps(dict(term_id='term:30', course_id=course))))])


@pytest.mark.parametrize('steering', [STEERING, '改问文本分析大作业提交办法', '文本分析大作业提交办法呢', '先解释文本分析大作业提交办法'])
@pytest.mark.parametrize('old_read_failed', [False, True], ids=['old_answer_ready', 'old_missing'])
def test_replacing_course_binds_real_steering_to_new_md(service, tmp_path, old_read_failed, steering):
    knowledge = corpus(tmp_path)
    registry = ReadOnlyToolRegistry(None, compiled_knowledge=knowledge)
    course_rows = [
        dict(name='数据结构',term='秋',term_id='term:30',course_id='DS1'),
        dict(name='文本分析',term='秋',term_id='term:30',course_id='TA1')]
    queries = []
    def courses(args):
        queries.append(args['query'])
        return dict(items=[item for item in course_rows if args['query'] in item['name']]), dict(query=args['query'])
    registry._handlers['list_courses'] = courses
    listed = []
    session_id, task_id, control = start(service, INITIAL)
    assert isinstance(control, ChatSteeringControl)
    if old_read_failed:
        actual = registry._handlers['read_compiled_knowledge']
        def read(args):
            result, summary = actual(args)
            if result.get('course_id') == 'DS1':
                raise AgentToolError('审查注入：旧课原稿临时读取失败', category='execution', retryable=True)
            return result, summary
        registry._handlers['read_compiled_knowledge'] = read
    submitted = []
    events = []
    requests = []
    new_catalog = []
    new_topic = []
    new_listed = []
    topic_id = knowledge.wiki(term_id='term:30', course_id='TA1')['items'][0]['topics'][0]['id']
    class Client:
        def chat_completion(self, messages, **options):
            requests.append(dict(messages=json.loads(json.dumps(messages)), after_steering=bool(submitted),
                                 tool_names=[d['function']['name'] for d in options.get('tools', [])]))
            if not listed and not submitted and not queries:
                listed.append(True)
                value = call('DS1')
                value['tool_calls'][0]['function'] = dict(name='list_courses',arguments=json.dumps(dict(query='数据结构')))
                return value
            if not submitted:
                return call('DS1')
            if options.get('tools') and not new_listed:
                new_listed.append(True)
                value = call('TA1')
                value['tool_calls'][0]['id'] = 'list-new-course'
                value['tool_calls'][0]['function'] = dict(name='list_courses',arguments=json.dumps(dict(query='文本分析')))
                return value
            if options.get('tools') and not new_catalog:
                new_catalog.append(True)
                return call('TA1')
            if options.get('tools') and not new_topic:
                new_topic.append(True)
                value = call('TA1')
                args = dict(term_id='term:30', course_id='TA1', page_id=topic_id)
                value['tool_calls'][0]['id'] = 'topic-TA1'
                value['tool_calls'][0]['function']['arguments'] = json.dumps(args)
                return value
            return dict(content='文本分析大作业应提交到 Canvas 课程作业区。', tool_calls=[])
    def callback(kind, value):
        events.append((kind, value))
        if kind == 'tool' and value.get('tool_name') == 'read_compiled_knowledge' and not submitted:
            submitted.append(service.ai_chat_steer(session_id, task_id, steering, 'route-audit'))
    result = AgentLoop(Client(), registry, AgentPreset('general','测试','',(*TOOLS,'list_courses'),''), max_steps=6).run(
        [dict(role='user',content=INITIAL)], user_text=INITIAL, max_tokens=500, temperature=0,
        steering_control=control, event_callback=callback)
    assert submitted
    applied = [value for kind,value in events if kind == 'steering_applied']
    assert applied and applied[-1]['messages'][-1]['content'] == steering
    durable = service.ai_chat_session(session_id)['messages']
    assert durable[-1]['content'] == steering
    assert result.status == 'completed'
    assert 'Group Project.pptx.md' in result.content
    assert '来源：秋 / 数据结构' not in result.content
    assert '考试范围' not in result.content
    assert next(r for r in requests if r['after_steering'])['tool_names']  # 旧课 ready 也不能关闭新目标工具。
    first_new = next(r for r in requests if r['after_steering'])['messages']
    assert [m['content'] for m in first_new if m.get('role') == 'user'] == [steering]
    assert INITIAL not in json.dumps(first_new, ensure_ascii=False)
    assert '双端队列允许首尾两端插入和删除' not in json.dumps(first_new, ensure_ascii=False)
    assert queries[-1]=='文本分析' and queries[:-1] and all(q=='数据结构' for q in queries[:-1])
    reads = [row for row in result.tool_runs if row['tool_name']=='read_compiled_knowledge']
    assert any(row['status']=='ok' and row['result_summary'].get('course_id')=='TA1' for row in reads)
    assert any(row['status']==('rejected' if old_read_failed else 'ok') for row in reads)
    fallback_ids=[m['tool_call_id'] for m in requests[-1]['messages']
                  if m.get('role')=='tool' and m.get('tool_call_id','').startswith('knowledge-calls-')]
    assert fallback_ids and len(fallback_ids)==len(set(fallback_ids))
    assert min(int(identity.rsplit('-',1)[1]) for identity in fallback_ids) > 1  # 换课保留读取预算计数，旧轨迹留在 runs 和账本。
    durable_events = [e['kind'] for e in service.ai_tasks.get(task_id)['events']]
    assert 'steering_requested' in durable_events and 'steering_consumed' in durable_events


@pytest.mark.parametrize('supplement', ['举个例子，短点', '先只说结论，短点'])
def test_same_topic_short_steering_retains_read_evidence(service, tmp_path, supplement):
    knowledge = corpus(tmp_path)
    registry = ReadOnlyToolRegistry(None, compiled_knowledge=knowledge)
    session_id, task_id, control = start(service, INITIAL)
    submitted, requests = [], []
    class Client:
        def chat_completion(self, messages, **options):
            requests.append(options)
            return call('DS1') if not submitted else dict(content='双端队列支持首尾两端插入和删除。')
    def callback(kind, value):
        if kind == 'tool' and value.get('tool_name') == 'read_compiled_knowledge' and not submitted:
            submitted.append(service.ai_chat_steer(session_id, task_id, supplement, 'same-topic'))
    result = AgentLoop(Client(), registry, AgentPreset('general','测试','',TOOLS,'')).run(
        [dict(role='user',content=INITIAL)], user_text=INITIAL, max_tokens=500, temperature=0,
        steering_control=control, event_callback=callback)
    assert result.status == 'completed' and '数据结构' in result.content
    assert len([r for r in result.tool_runs if r['tool_name']=='read_compiled_knowledge']) == 1
    assert not requests[-1]['tools']
    assert service.ai_chat_session(session_id)['active_task']['id'] == task_id


PROGRESS = '我是不是还漏了好多llm wiki跟自动转录 看下哪里停了'


@pytest.mark.parametrize('mode', ['new_task_with_failed_history', 'steering_from_missing_course'])
def test_progress_and_short_supplement_ignore_old_course_gate(service, tmp_path, mode):
    knowledge = corpus(tmp_path)
    provider = lambda: dict(readonly=True,status='ready',md=dict(completed=2),asr=dict(counts=dict(school_waiting=1)))
    registry = ReadOnlyToolRegistry(None, compiled_knowledge=knowledge,knowledge_progress_provider=provider)
    original_read = registry._handlers['read_compiled_knowledge']
    def read(args):
        result, summary = original_read(args)
        if result.get('course_id') == 'DS1':
            raise AgentToolError('旧课原稿临时读取失败',category='execution',retryable=True)
        return result, summary
    registry._handlers['read_compiled_knowledge'] = read
    text = INITIAL if mode == 'steering_from_missing_course' else PROGRESS
    session_id, task_id, control = start(service,text)
    course_switched, progress_seen, short_sent, requests, events = [], [], [], [], []
    class Client:
        def chat_completion(self,messages,**options):
            names = [d['function']['name'] for d in options.get('tools',[])]
            requests.append(names)
            if mode == 'steering_from_missing_course' and not course_switched:
                return call('DS1')
            assert set(names) <= {'get_knowledge_status','get_app_guide'}
            if not progress_seen:
                return dict(content='',tool_calls=[dict(id='progress',type='function',function=dict(name='get_knowledge_status',arguments='{}'))])
            return dict(content='完成：两份课件 Markdown。卡住：一项转录等待校方结果。')
    def callback(kind,value):
        events.append((kind,value))
        if kind != 'tool':
            return
        if value.get('tool_name')=='read_compiled_knowledge' and not course_switched:
            course_switched.append(service.ai_chat_steer(session_id,task_id,PROGRESS,'new-progress'))
        if value.get('tool_name')=='get_knowledge_status':
            progress_seen.append(value)
            if not short_sent:
                short_sent.append(service.ai_chat_steer(session_id,task_id,'完成的和卡住的分开说就好','short-progress'))
    messages = [dict(role='user',content=INITIAL),dict(role='assistant',content='本轮正文未能读取，任务失败。'),dict(role='user',content=PROGRESS)] if text==PROGRESS else [dict(role='user',content=text)]
    result = AgentLoop(Client(),registry,AgentPreset('general','测试','',(*TOOLS,'get_knowledge_status','get_app_guide'),'')).run(
        messages,user_text=text,max_tokens=500,temperature=0,steering_control=control,event_callback=callback)
    assert result.status=='completed' and '等待' in result.content
    assert '数据结构' not in result.content and '考试范围' not in result.content
    assert progress_seen and short_sent
    applied = [value for kind,value in events if kind=='steering_applied']
    assert applied[-1]['messages'][-1]['content']=='完成的和卡住的分开说就好'
    first_applied = next(i for i,(kind,value) in enumerate(events) if kind=='steering_applied')
    assert not any(kind=='tool' and value.get('tool_name') in TOOLS for kind,value in events[first_applied:])
    if mode=='new_task_with_failed_history':
        assert all(r['tool_name']=='get_knowledge_status' for r in result.tool_runs)
    else:
        assert any(r['tool_name']=='read_compiled_knowledge' and r['status']=='rejected' for r in result.tool_runs)


@pytest.mark.parametrize('text', ['wiki哪里停了','转录有没有漏','哪些Wiki完成了','自动转录剩多少','那知识库进度呢'])
def test_progress_concept_queries_do_not_inherit_old_course(text):
    from sjtu_learning_assistant.agent_runtime.loop import _knowledge_progress_question
    assert _knowledge_progress_question(text)
    messages=[dict(role='user',content=INITIAL),dict(role='user',content=text)]
    assert AgentLoop._followup_question(messages,text)==text


@pytest.mark.parametrize('text', ['Wiki漏的补齐','继续自动转录','重试卡住的转录','恢复知识库任务','重新生成Wiki','全部弄一下Wiki'])
def test_progress_write_requests_keep_the_original_business_route(text):
    from sjtu_learning_assistant.agent_runtime.loop import _knowledge_progress_question
    assert not _knowledge_progress_question(text)


@pytest.mark.parametrize('text', ['先解释数据结构双端队列', '只解释文本分析大作业', '完成文本分析大作业', '先查询图书馆座位预约', '那解释数据结构双端队列'])
def test_explicit_new_target_does_not_inherit_progress(text):
    messages=[dict(role='user',content='wiki哪里停了'),dict(role='user',content=text)]
    assert AgentLoop._followup_question(messages,text)==text


def test_progress_to_explicit_concept_rebuilds_the_body_route(service,tmp_path):
    knowledge=corpus(tmp_path)
    registry=ReadOnlyToolRegistry(None,compiled_knowledge=knowledge)
    target='先解释数据结构双端队列'
    session_id,task_id,control=start(service,PROGRESS)
    submitted,requests=[],[]
    topic=knowledge.wiki(term_id='term:30',course_id='DS1')['items'][0]['topics'][0]['id']
    class Client:
        def chat_completion(self,messages,**options):
            requests.append(options)
            assert '本轮只查询知识库、Wiki、课件 Markdown 与自动转录进度' not in messages[0]['content']
            if len(requests)<=2:
                assert any(d['function']['name']=='browse_knowledge_wiki' for d in options.get('tools',[]))
            if len(requests)==1:
                return call('DS1')
            if len(requests)==2:
                value=call('DS1')
                value['tool_calls'][0]['id']='new-concept'
                value['tool_calls'][0]['function']['arguments']=json.dumps(dict(term_id='term:30',course_id='DS1',page_id=topic))
                return value
            return dict(content='双端队列支持首尾两端插入和删除。')
    def callback(kind,value):
        if kind=='tool' and value.get('tool_name')=='get_knowledge_status' and not submitted:
            submitted.append(service.ai_chat_steer(session_id,task_id,target,'new-concept'))
    result=AgentLoop(Client(),registry,AgentPreset('general','测试','',(*TOOLS,'get_knowledge_status'),'')).run(
        [dict(role='user',content=PROGRESS)],user_text=PROGRESS,max_tokens=500,temperature=0,
        steering_control=control,event_callback=callback)
    assert result.status=='completed' and '数据结构' in result.content
    assert '双端队列.pdf.md' in result.content
    assert any(r['tool_name']=='read_compiled_knowledge' and r['status']=='ok' for r in result.tool_runs)
    assert submitted and service.ai_chat_session(session_id)['messages'][-1]['content']==target


def test_cloud_configuration_is_independent_of_course_listing(service,tmp_path):
    from copy import deepcopy
    from sqlalchemy.orm import Session
    from sjtu_learning_assistant.agent_runtime.loop import _knowledge_progress_question
    from sjtu_learning_assistant.models import Course
    first='我没配交大云盘，下载课件和转录会被卡住吗，先别改设置'
    second='那先列下我这学期的课程，不用备份'
    assert not _knowledge_progress_question(first)
    with Session(service.engine) as session,session.begin():
        session.add(Course(source_id='DS1',name='数据结构',course_code='DS',term_name='秋',raw_data={}))
    registry=ReadOnlyToolRegistry(service.engine,compiled_knowledge=corpus(tmp_path),
        system_config=service._system_config_changes())
    selected=AgentPreset('general','测试','',('get_system_config','get_app_guide','get_knowledge_status','list_courses'),'')
    before=deepcopy(service.settings_store.load())
    requests=[]
    class ConfigClient:
        def chat_completion(self,messages,**options):
            names=[d['function']['name'] for d in options.get('tools',[])]
            requests.append(names)
            assert 'get_system_config' in names
            if len(requests)==1:
                return dict(content='',tool_calls=[dict(id='config',type='function',function=dict(name='get_system_config',arguments='{}'))])
            if len(requests)==2:
                return dict(content='',tool_calls=[dict(id='guide',type='function',function=dict(name='get_app_guide',arguments=json.dumps(dict(query='云盘下载'))))])
            return dict(content='已读取配置与应用说明。云盘备份与课程下载、转录分别核验；本轮没有修改设置。')
    result=AgentLoop(ConfigClient(),registry,selected).run([dict(role='user',content=first)],
        user_text=first,max_tokens=500,temperature=0)
    assert result.status=='completed'
    assert {r['tool_name'] for r in result.tool_runs}=={'get_system_config','get_app_guide'}
    history=[dict(role='user',content=first),dict(role='assistant',content=result.content),dict(role='user',content=second)]
    assert AgentLoop._followup_question(history,second)==second
    class CourseClient:
        def chat_completion(self,messages,**options):
            assert '数据结构' in json.dumps(messages,ensure_ascii=False)
            return dict(content='本次课程列表：数据结构。')
    courses=AgentLoop(CourseClient(),registry,selected).run(history,user_text=second,max_tokens=500,temperature=0)
    assert courses.status=='completed' and '数据结构' in courses.content
    assert any(r['tool_name']=='list_courses' and r['status']=='ok' for r in courses.tool_runs)
    assert not any(r['tool_name'].startswith('propose_') for r in [*result.tool_runs,*courses.tool_runs])
    assert service.settings_store.load()==before


@pytest.mark.parametrize('new_evidence', ['none', 'catalog', 'old_raw', 'new_raw'])
def test_replaced_target_requires_its_own_real_body(service, tmp_path, new_evidence):
    from datetime import datetime, timezone
    from sqlalchemy.orm import Session
    from sjtu_learning_assistant.models import Course, CourseFile
    source_ids = {'DS1': 'old-source', 'TA1': 'new-source'}
    files = {}
    with Session(service.engine) as session, session.begin():
        for identity, name, body in [
            ('DS1', '数据结构', '双端队列允许首尾两端插入和删除。'),
            ('TA1', '文本分析与大模型', '大作业通过邮件提交，主题使用小组编号。'),
        ]:
            course = Course(source_id=identity, name=name, course_code=identity, term_name='秋', raw_data={})
            session.add(course)
            session.flush()
            path = tmp_path / (identity + '.txt')
            path.write_text(body, encoding='utf-8')
            files[source_ids[identity]] = path
            session.add(CourseFile(source_id=source_ids[identity], course_id=course.id,
                display_name='项目须知.txt', local_path=str(path), last_seen_at=datetime.now(timezone.utc), raw_data={}))
    registry = ReadOnlyToolRegistry(service.engine, compiled_knowledge=corpus(tmp_path),
        course_file_resolver=lambda identity: files[identity])
    # 原任务使用实际 Wiki/MD；新目标只做下列指定证据动作。
    registry._handlers['list_courses'] = lambda args: (dict(items=[
        dict(name='数据结构', term='秋', term_id='term:30', course_id='DS1')]), dict(query=args.get('query')))
    session_id, task_id, control = start(service, INITIAL)
    submitted, requests, actions, events = [], [], [], []
    service.ai_tasks.start(task_id)
    class Client:
        def chat_completion(self, messages, **options):
            service.ai_tasks.reserve_call(task_id, options['max_tokens'])
            requests.append(json.loads(json.dumps(messages)))
            if not submitted:
                return call('DS1')
            if not actions and new_evidence != 'none':
                actions.append(True)
                name = 'browse_knowledge_wiki' if new_evidence == 'catalog' else 'read_course_file_text'
                args = {} if new_evidence == 'catalog' else dict(source_id=source_ids[
                    'TA1' if new_evidence == 'new_raw' else 'DS1'], start_page=1)
                return dict(content='', tool_calls=[dict(id='new-body', type='function', function=dict(
                    name=name, arguments=json.dumps(args)))])
            return dict(content=('大作业通过邮件提交，主题使用小组编号。'
                                if new_evidence == 'new_raw' else '大作业在 Canvas 课程作业区提交。'))
    def callback(kind, value):
        events.append((kind, value))
        if kind == 'tool' and value.get('tool_name') == 'read_compiled_knowledge' and not submitted:
            submitted.append(service.ai_chat_steer(session_id, task_id, STEERING, 'body-audit'))
    result = AgentLoop(Client(), registry, AgentPreset('general', '测试', '',
        (*TOOLS, 'list_courses', 'read_course_file_text'), ''), max_steps=6).run(
        [dict(role='user', content=INITIAL), dict(role='assistant', content='旧问题结论：数据结构内容。')],
        user_text=INITIAL, max_tokens=500, temperature=0, steering_control=control, event_callback=callback)
    assert submitted and any(kind == 'steering_applied' for kind, _ in events)
    assert any(row['tool_name'] == 'read_compiled_knowledge' for row in result.tool_runs)  # 旧运行轨迹保留。
    assert service.ai_chat_session(session_id)['messages'][-1]['content'] == STEERING
    task = service.ai_tasks.get(task_id)
    assert task['task']['usage']['model_calls'] == len(requests) and len(requests) >= 2
    assert {'steering_requested', 'steering_consumed'} <= {event['kind'] for event in task['events']}
    if new_evidence == 'new_raw':
        assert result.status == 'completed' and '邮件提交' in result.content
        assert '原课程文件/项目须知.txt' in result.content and '数据结构' not in result.content
        assert 'Canvas' not in result.content
    else:
        assert result.status == 'failed' and '未核实最新问题对应课程' in result.content
        assert 'Canvas' not in result.content


def test_independent_exam_question_model_history_excludes_old_wiki_goal(tmp_path):
    knowledge = corpus(tmp_path)
    registry = ReadOnlyToolRegistry(None, compiled_knowledge=knowledge)
    requests = []
    previous = '我是不是还漏了好多llm wiki和其他自动转录'
    class Client:
        def chat_completion(self, messages, **options):
            requests.append(json.loads(json.dumps(messages)))
            assert previous not in json.dumps(messages, ensure_ascii=False)
            assert '旧 Wiki 结论' not in json.dumps(messages, ensure_ascii=False)
            return call('DS1') if len(requests) == 1 else dict(content='双端队列支持首尾两端插入和删除。')
    result = AgentLoop(Client(), registry, AgentPreset('general', '测试', '', TOOLS, '')).run(
        [dict(role='system', content='调用方附件摘要：本轮没有新附件。'),
         dict(role='user', content=previous), dict(role='assistant', content='旧 Wiki 结论：任务全量完成。'),
         dict(role='user', content=INITIAL)], user_text=INITIAL, max_tokens=500, temperature=0)
    assert result.status == 'completed' and '双端队列.pdf.md' in result.content
    assert '调用方附件摘要' in requests[0][0]['content']
    assert [item['content'] for item in requests[0] if item['role'] == 'user'] == [INITIAL]


def ordinary_question(identity):
    from pathlib import Path
    matrix = json.loads((Path(__file__).parents[1] / 'docs/releases/ordinary-language-validation.json').read_text())
    return next(row['turns'][0]['content'] for row in matrix['cases'] if row['id'] == identity)


@pytest.mark.parametrize('identity', ['speech_source', 'mail_identity_boundary', 'saved_config', 'canvas_401_boundary', 'cloud_independent_courses'])
def test_current_configuration_facts_read_tools_and_exclude_old_claims(service, tmp_path, identity):
    from copy import deepcopy
    service.settings_store.update(dict(asr_provider='siliconflow', mail_account='current@example.test'))
    before = deepcopy(service.settings_store.load())
    registry = ReadOnlyToolRegistry(service.engine, compiled_knowledge=corpus(tmp_path), system_config=service._system_config_changes())
    question = ordinary_question(identity)
    prior = '旧任务：数据结构的考试范围是什么'
    requests = []
    class Client:
        def chat_completion(self, messages, **options):
            requests.append(json.loads(json.dumps(messages)))
            assert prior not in json.dumps(messages, ensure_ascii=False)
            assert '旧邮箱已连接' not in json.dumps(messages, ensure_ascii=False)
            return dict(content='我查过配置，邮箱已连接且没有异常。Canvas 401说明网页登录已过期，重新登录就能恢复。')
    result = AgentLoop(Client(), registry, AgentPreset('general', '测试', '',
        (*TOOLS, 'list_courses', 'get_system_config', 'get_app_guide'), '')).run(
        [dict(role='user', content=prior), dict(role='assistant', content='旧邮箱已连接，交大转录正常运行。'),
         dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'completed'
    assert all(row['status'] == 'ok' for row in result.tool_runs)
    names = {row['tool_name'] for row in result.tool_runs}
    assert 'get_system_config' in names and names <= {'get_system_config', 'get_app_guide'}
    assert '邮箱已连接' not in result.content and '网页登录已过期' not in result.content and '重新登录就能恢复' not in result.content
    if identity in {'canvas_401_boundary', 'cloud_independent_courses'}:
        assert 'get_app_guide' in names
    if identity == 'speech_source':
        assert '硅基流动' in result.content and '交大转录' not in result.content
        assert '课堂录播' in result.content
    if identity == 'mail_identity_boundary':
        assert 'current@example.test' in result.content and '尚未' in result.content
    assert service.settings_store.load() == before
    assert [row['content'] for row in requests[0] if row['role'] == 'user'] == [question]


def test_failed_current_config_read_cannot_use_historical_source(service, tmp_path):
    registry = ReadOnlyToolRegistry(service.engine, system_config=service._system_config_changes())
    def fail(args):
        raise AgentToolError('本轮配置读取失败', category='execution')
    registry._handlers['get_system_config'] = fail
    question = ordinary_question('speech_source')
    class Client:
        def chat_completion(self, messages, **options):
            return dict(content='已经查过，现在用交大转录，后台工作正常。')
    result = AgentLoop(Client(), registry, AgentPreset('general', '测试', '', ('get_system_config', 'get_app_guide'), '')).run(
        [dict(role='assistant', content='历史配置是交大转录。'), dict(role='user', content=question)],
        user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'failed' and '尚未取得' in result.content
    assert '现在用交大' not in result.content


def test_steering_to_config_requeries_in_same_task_without_old_body(service, tmp_path):
    registry = ReadOnlyToolRegistry(service.engine, compiled_knowledge=corpus(tmp_path), system_config=service._system_config_changes())
    session_id, task_id, control = start(service, INITIAL)
    question = ordinary_question('cloud_independent_courses')
    submitted, requests = [], []
    class Client:
        def chat_completion(self, messages, **options):
            requests.append(json.loads(json.dumps(messages)))
            return call('DS1') if not submitted else dict(content='我已查过配置，后台自动下载正常。')
    def callback(kind, value):
        if kind == 'tool' and value.get('tool_name') == 'read_compiled_knowledge' and not submitted:
            submitted.append(service.ai_chat_steer(session_id, task_id, question, 'current-config'))
    result = AgentLoop(Client(), registry, AgentPreset('general', '测试', '', (*TOOLS, 'get_system_config', 'get_app_guide'), '')).run(
        [dict(role='user', content=INITIAL)], user_text=INITIAL, max_tokens=500, temperature=0,
        steering_control=control, event_callback=callback)
    assert result.status == 'completed' and submitted
    assert {'get_system_config', 'get_app_guide'} <= {row['tool_name'] for row in result.tool_runs}
    assert INITIAL not in json.dumps(requests[1:], ensure_ascii=False)
    assert '后台自动下载正常' not in result.content
    assert service.ai_chat_session(session_id)['messages'][-1]['content'] == question


@pytest.mark.parametrize('duplicate', [False, True])
def test_assignment_request_reads_its_actual_message_and_deadline(service, tmp_path, duplicate):
    from datetime import datetime, timedelta, timezone
    from sqlalchemy.orm import Session
    from sjtu_learning_assistant.models import Assignment, Course, UnifiedItem
    now = datetime(2026, 12, 21, tzinfo=timezone.utc)
    with Session(service.engine) as session, session.begin():
        for index in range(2 if duplicate else 1):
            course = Course(source_id=f'course-{index}', name=f'课程{index}', course_code=f'C{index}', term_name='秋', raw_data={})
            session.add(course); session.flush()
            assignment = Assignment(source_id=f'work-{index}', course_id=course.id, name='groupwork',
                due_at=now + timedelta(days=3), last_seen_at=now, raw_data={'description': '<p>提交小组报告，正文最多两页。</p>'})
            session.add(assignment); session.flush()
            session.add(UnifiedItem(source='canvas', item_type='assignment', source_id=assignment.source_id,
                course_id=course.id, assignment_id=assignment.id, title=assignment.name, occurred_at=now, raw_data={}))
    registry = ReadOnlyToolRegistry(service.engine, compiled_knowledge=corpus(tmp_path), now_provider=lambda: now)
    question = ordinary_question('assignment_body')
    requests = []
    class Client:
        def chat_completion(self, messages, **options):
            requests.append(json.loads(json.dumps(messages)))
            names = {row['function']['name'] for row in options.get('tools', [])}
            assert names <= {'search_messages', 'get_message_detail', 'get_deadlines', 'list_courses'}
            return dict(content='请下载 Group Project 文件，提交方式是 Canvas。')
    result = AgentLoop(Client(), registry, AgentPreset('general', '测试', '',
        (*TOOLS, 'list_courses', 'search_messages', 'get_message_detail', 'get_deadlines', 'read_course_file_text'), '')).run(
        [dict(role='assistant', content='旧结论：Group Project 文件写了提交方式。'), dict(role='user', content=question)],
        user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'completed'
    names = {row['tool_name'] for row in result.tool_runs}
    assert {'search_messages', 'get_deadlines'} <= names and not names & set(TOOLS)
    assert 'Group Project' not in result.content
    assert '旧结论' not in json.dumps(requests, ensure_ascii=False)
    if duplicate:
        assert '多个同名作业' in result.content and '请指定课程' in result.content
        assert 'get_message_detail' not in names
    else:
        assert '提交小组报告' in result.content and '2026-12-24' in result.content
        assert '#/messages?kind=assignment' in result.content and 'get_message_detail' in names


def test_legacy_material_question_keeps_metadata_tools_and_current_config(service, tmp_path):
    registry = ReadOnlyToolRegistry(service.engine, compiled_knowledge=corpus(tmp_path), system_config=service._system_config_changes())
    question = ordinary_question('legacy_layout_read')
    class Client:
        def chat_completion(self, messages, **options):
            names = {row['function']['name'] for row in options.get('tools', [])}
            assert {'list_courses', 'get_material_tree'} <= names
            return dict(content='本轮只读取资料元数据和保存配置，没有移动文件。')
    result = AgentLoop(Client(), registry, AgentPreset('general', '测试', '',
        (*TOOLS, 'list_courses', 'get_material_tree', 'get_system_config'), '')).run(
        [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'completed' and any(row['tool_name'] == 'get_system_config' for row in result.tool_runs)


def test_config_format_steering_keeps_current_evidence_without_requery(service):
    registry = ReadOnlyToolRegistry(service.engine, system_config=service._system_config_changes())
    question = ordinary_question('speech_source')
    session_id, task_id, control = start(service, question)
    submitted = []
    class Client:
        def chat_completion(self, messages, **options):
            return dict(content='历史上是交大转录。')
    def callback(kind, value):
        if kind == 'tool' and value.get('tool_name') == 'get_system_config' and not submitted:
            submitted.append(service.ai_chat_steer(session_id, task_id, '短点', 'short-config'))
    result = AgentLoop(Client(), registry, AgentPreset('general', '测试', '', ('get_system_config', 'get_app_guide'), '')).run(
        [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0,
        steering_control=control, event_callback=callback)
    assert result.status == 'completed' and submitted
    assert len([row for row in result.tool_runs if row['tool_name'] == 'get_system_config']) == 1
    assert '硅基流动' in result.content and '历史上' not in result.content


def test_raw_project_pages_keep_one_source_and_verify_the_last_page():
    from sjtu_learning_assistant.agent_runtime.knowledge_route import KnowledgeRoute
    route = KnowledgeRoute(('list_courses', 'list_course_files', 'browse_knowledge_wiki', 'read_course_file_text'))
    route.bind_target('文本分析大作业提交办法呢')
    route.observe('list_courses', {}, dict(items=[dict(name='文本分析与大模型', term_id='term:30', course_id='TA1')]))
    route.observe('list_course_files', {'course_id': 'TA1'}, dict(items=[
        dict(source_id=555, name='期末项目.pptx', course_id='TA1', course='文本分析与大模型')]))
    base = dict(status='ready', unit_count=41, course={'source_id': 'TA1', 'name': '文本分析与大模型'},
        file={'source_id': 555, 'name': '期末项目.pptx'}, page_text_clipped=False, document_truncated=False)
    route.observe('read_course_file_text', {'source_id': '555'}, dict(base, start_page=1, end_page=25,
        next_page=26, text='【第 1 页 / 共 41 页】\n课程项目说明。'))
    assert not route.complete_for_answer() and route.next_project_read()['start_page'] == 26
    route.observe('read_course_file_text', {'source_id': '555'}, dict(base, start_page=26, end_page=41,
        next_page=None, text='【第 41 页 / 共 41 页】\n提交方式：发送邮件到project@example.test。'))
    assert not route.missing() and route.complete_for_answer() and len(route.reads) == 1
    citation = route.citations()[0]
    assert '1–25' in citation['section'] and '26–41' in citation['section']
    checked, corrections, issues = route.evidence.verify_answer('第1页“提交方式：发送邮件到project@example.test。”', include_quotes=True)
    assert not issues and corrections and '第41页' in checked
    answer = route.ground_project_answer('提交方式是邮件。第三次作业2027-01-08截止，可能也是大作业截止。')
    assert '第三次作业' not in answer and '2027-01-08' not in answer


@pytest.mark.parametrize('typo', [False, True])
def test_project_reads_actual_41_pages_and_typo_can_be_clarified(service, tmp_path, typo):
    from copy import deepcopy
    from datetime import datetime, timezone
    from pptx import Presentation
    from sqlalchemy.orm import Session
    from sjtu_learning_assistant.models import Course, CourseFile
    paths = {}
    for source, title, pages in [('project-id', '期末项目.pptx', 41), ('intro-id', '课程介绍.pptx', 73)]:
        deck = Presentation()
        for index in range(pages):
            slide = deck.slides.add_slide(deck.slide_layouts[1])
            slide.shapes.title.text = f'第{index + 1}页'
            slide.placeholders[1].text = ('提交方式：发送邮件到project@example.test。论文最多18页，演示8.5分钟。'
                if source == 'project-id' and index == 40 else '课程背景与学习方法。')
        path = tmp_path / title
        deck.save(path)
        paths[source] = path
    with Session(service.engine) as session, session.begin():
        course = Course(source_id='TA1', name='文本分析与大模型', course_code='TA', term_name='秋', raw_data={})
        session.add(course); session.flush()
        for source, path in paths.items():
            session.add(CourseFile(source_id=source, course_id=course.id, display_name=path.name,
                local_path=str(path), last_seen_at=datetime.now(timezone.utc), raw_data={}))
    resolved = []
    def resolver(source):
        resolved.append(source)
        return paths[source]
    registry = ReadOnlyToolRegistry(service.engine, compiled_knowledge=corpus(tmp_path), course_file_resolver=resolver)
    preset = AgentPreset('general', '测试', '', (*TOOLS, 'list_courses', 'list_course_files',
        'read_course_file_text', 'search_messages', 'get_deadlines'), '')
    class Client:
        def __init__(self): self.requests = []
        def chat_completion(self, messages, **options):
            self.requests.append(json.loads(json.dumps(messages)))
            if len(self.requests) == 1:
                name, args = 'list_course_files', {'course_id': 'TA1'}
            elif len(self.requests) == 2:
                name, args = 'read_course_file_text', {'source_id': 'project-id' if typo else 'intro-id'}
            else:
                return dict(content='提交方式是邮件发送到project@example.test。第三次作业2027-01-08截止，可能也是大作业截止。')
            return dict(content='', tool_calls=[dict(id='read-' + str(len(self.requests)), type='function',
                function=dict(name=name, arguments=json.dumps(args)))])
    question = ordinary_question('submission_typo') if typo else STEERING
    client = Client()
    history = [dict(role='user', content=question)]
    result = AgentLoop(client, registry, preset).run(history, user_text=question, max_tokens=500, temperature=0)
    if typo:
        assert result.status == 'completed' and '课程名尚未明确' in result.content
        assert '文本分析与大模型' in result.content and 'project@example.test' not in result.content
        second = '我说文本分析与大模型那门'
        history += [dict(role='assistant', content=result.content), dict(role='user', content=second)]
        before = deepcopy(history)
        client = Client()
        result = AgentLoop(client, registry, preset).run(history, user_text=second, max_tokens=500, temperature=0)
        assert history == before
        assert '课程澄清：' in json.dumps(client.requests[0], ensure_ascii=False)
    assert result.status == 'completed' and 'project@example.test' in result.content
    assert '2027-01-08' not in result.content and '第三次作业' not in result.content
    assert '41' in result.content and '课程介绍' not in result.content
    assert resolved and all(source == 'project-id' for source in resolved)
    assert len(client.requests) <= 3


def test_exam_short_answer_removes_isolated_markup_and_unsupported_exam_point(tmp_path):
    from test_wiki_retrieval_route import deque_runtime, corpus as wiki_corpus
    answer = '**\n双端队列属于需要掌握的考点。\n' + '双端队列允许在两端插入和删除。' * 40 + '\n没有明确考试范围。'
    result, _, _, _ = deque_runtime(wiki_corpus.__wrapped__(tmp_path), answer)
    assert result.status == 'completed' and '需要掌握的考点' not in result.content
    assert not any(line.strip() == '**' for line in result.content.splitlines())
    assert '考试范围' in result.content and len(result.content) < 650


def test_course_list_ignores_old_campus_instructions_and_returns_current_metadata(service):
    from sqlalchemy.orm import Session
    from sjtu_learning_assistant.models import Course
    with Session(service.engine) as session, session.begin():
        for index in range(2):
            session.add(Course(source_id=str(index), name=f'课程{index}', course_code=str(index), term_name='秋', raw_data={}))
    registry = ReadOnlyToolRegistry(service.engine)
    question = ordinary_question('course_list')
    class Client:
        def chat_completion(self, messages, **options):
            assert '先打开教学网' not in json.dumps(messages, ensure_ascii=False)
            assert {row['function']['name'] for row in options.get('tools', [])} == {'list_courses'}
            return dict(content='先打开教学网并检查旧会议室状态，才能查询你的课。')
    result = AgentLoop(Client(), registry, AgentPreset('general', '测试', '', ('list_courses', 'campus_web_status'), '')).run(
        [dict(role='user', content='查询会议室'), dict(role='assistant', content='先打开教学网检查登录。'),
         dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'completed' and '课程0' in result.content and '课程1' in result.content
    assert '教学网' not in result.content and '会议室' not in result.content
    assert {row['tool_name'] for row in result.tool_runs} == {'list_courses'}


def test_progress_each_turn_reads_a_new_snapshot_and_reports_unknown_coverage():
    status_calls = []
    def provider():
        status_calls.append(True)
        return dict(readonly=True, status='ready', md=dict(courses=dict(completed=104, pending=1, ai_failed=7),
                current_term=dict(completed=104, failed=2, unsupported=4, counts_complete=False)),
            transcripts=dict(completed=267, unavailable=250), asr=dict(counts=dict(completed=4,
                skipped_source_text=267, school_waiting=1), coverage_complete=False),
            evidence_limits=dict(activity_change_verified=False, worker_health_verified=False))
    registry = ReadOnlyToolRegistry(None, compiled_knowledge=SimpleNamespace(compilation_status=lambda:
        dict(wiki=dict(completed_courses=251, pending_sources=224))), knowledge_progress_provider=provider)
    class Client:
        def chat_completion(self, messages, **options):
            return dict(content='转录基本没动，只有1个值得注意，Wiki没卡死。')
    preset = AgentPreset('general', '测试', '', ('get_knowledge_status',), '')
    history = [dict(role='user', content=PROGRESS)]
    first = AgentLoop(Client(), registry, preset).run(history, user_text=PROGRESS, max_tokens=500, temperature=0)
    second = '完成的和卡住的分开说就好'
    history += [dict(role='assistant', content=first.content), dict(role='user', content=second)]
    result = AgentLoop(Client(), registry, preset).run(history, user_text=second, max_tokens=500, temperature=0)
    assert first.status == result.status == 'completed' and len(status_calls) == 2
    assert any(row['tool_name'] == 'get_knowledge_status' for row in result.tool_runs)
    assert all(claim not in result.content for claim in ('基本没动', '只有1', '没卡死'))
    assert '校方等待 1' in result.content and '267' in result.content and '未知' in result.content
    assert '后台健康尚未核实' in result.content and '不能证明全量覆盖' in result.content
    assert 'Markdown AI 失败 7' in result.content and '当前学期 Markdown 失败 2' in result.content
    assert '本地 Markdown 可读 104' in result.content and '当前学期 Markdown 不支持 4' in result.content
    assert '来源（已登记）：校方暂无字幕 250，不计作 ASR 失败。' in result.content
    waiting = next(line for line in result.content.splitlines() if line.startswith('等待/失败'))
    assert '250' not in waiting and 'ASR 4' in result.content and '已有文本跳过 ASR：267' in result.content


def test_on_demand_english_project_ignores_old_answer_and_reads_real_file(service, tmp_path):
    from datetime import datetime, timezone
    from pptx import Presentation
    from sqlalchemy.orm import Session
    from sjtu_learning_assistant.models import Course, CourseFile
    deck = Presentation()
    for index in range(3):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = f'第{index + 1}页'
        slide.placeholders[1].text = ('提交方式：发送邮件到project@example.test。截止：1月8日。'
                                     if index == 2 else '课程项目背景。')
    path = tmp_path / 'Group Project.pptx'; deck.save(path)
    with Session(service.engine) as session, session.begin():
        course = Course(source_id='TA1', name='文本分析与大模型', course_code='TA', term_name='秋', raw_data={})
        session.add(course); session.flush()
        session.add(CourseFile(source_id='project-new', course_id=course.id, display_name=path.name,
            local_path=None, last_seen_at=datetime.now(timezone.utc), raw_data={}))
        session.add(CourseFile(source_id='project-copy', course_id=course.id, display_name='Group+Project.pptx',
            local_path=None, last_seen_at=datetime.now(timezone.utc), raw_data={}))
    reads = []
    def resolver(source):
        reads.append(source); return path
    registry = ReadOnlyToolRegistry(service.engine, course_file_loader=resolver)
    course_queries = []; listed_courses = []
    actual_courses = registry._handlers['list_courses']
    def trace_courses(args):
        course_queries.append(dict(args)); result, summary = actual_courses(args)
        listed_courses.append(result); return result, summary
    registry._handlers['list_courses'] = trace_courses
    class Client:
        def __init__(self): self.requests = []
        def chat_completion(self, messages, **options):
            self.requests.append(json.loads(json.dumps(messages)))
            assert 'old-answer@example.test' not in json.dumps(messages, ensure_ascii=False)
            return dict(content='Group Project没下载，无法读取。刚才完整读过41页，请手动下载。截止2027-01-08。' + ''.join(f'说明{index}。' for index in range(200)))
    question = ordinary_question('on_demand_file')
    client = Client()
    result = AgentLoop(client, registry, AgentPreset('general', '测试', '',
        ('list_courses', 'list_course_files', 'read_course_file_text', 'search_messages', 'get_deadlines'), '')).run(
        [dict(role='user', content='文本分析大作业咋交'), dict(role='assistant', content='old-answer@example.test，截止2027-01-08'),
         dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'completed' and reads == ['project-new'], json.dumps((result.content, result.tool_runs), ensure_ascii=False)
    assert 'project@example.test' in result.content and '1月8日' in result.content
    assert not any(word in result.content for word in ('无法读取', '手动下载', '41页', '2027-01-08', '未明确支持'))
    assert len(result.content) < 450
    assert [row['tool_name'] for row in result.tool_runs] == ['list_courses', 'list_course_files', 'read_course_file_text']
    assert course_queries == [dict(limit=50, query='文本分析')]


def test_project_real_yearless_deadline_is_supported_without_inventing_year():
    from sjtu_learning_assistant.agent_runtime.knowledge_route import KnowledgeRoute
    route = KnowledgeRoute(('list_courses', 'read_course_file_text'))
    route.bind_target('文本分析大作业提交办法呢')
    route.observe('list_courses', {}, dict(items=[dict(name='文本分析', term_id='t', course_id='TA')]))
    route.observe('read_course_file_text', dict(source_id='p'), dict(source_id='p', name='Group Project.pptx',
        course='文本分析', status='ready', start_page=1, end_page=1, unit_count=1, next_page=None,
        text='【第1页】\n提交：邮件发送到project@example.test。截止：1月8日。'))
    answer = route.ground_project_answer('提交到Canvas，2027-01-08截止。第三次作业2027-01-08截止。' + '无关说明。' * 200)
    assert '1月8日' in answer and 'project@example.test' in answer and len(answer) < 150
    assert not any(word in answer for word in ('2027', 'Canvas', '第三次作业', '未明确支持'))


def project_phase_route(question, deadline='1月8日', *, only_team=False):
    from sjtu_learning_assistant.agent_runtime.knowledge_route import KnowledgeRoute
    route = KnowledgeRoute(('list_courses', 'read_course_file_text'))
    route.bind_target(question)
    route.observe('list_courses', {}, dict(items=[dict(name='文本分析与大模型', term_id='t', course_id='TA')]))
    text = ('【第37页】\n组队要求\n11月6日23:59前发送组员与拟选题。\n'
            '组队邮件：team@example.test。\n'
            '【第38页】\n项目展示内容\n暂不用分工情况，这个等到最后项目论文提交时候才需要。\n')
    if not only_team:
        text += ('【第40页】\n提交内容\n16周展示的PPT（展示之后无需再修改，仅作归档）。\n'
                 '小组项目论文：总结项目。\n单倍行距，字体大小11，至少18页（包括图表参考文献）。\n'
                 '最后一部分包含小组分工情况。\n相应数据与代码。\n'
                 '提交方式：通过邮件发送final@example.test。\n'
                 '附件过大，可以使用云盘https://cloud.example.test/。\n'
                 f'{deadline}：小组报告提交。\n')
    route.observe('read_course_file_text', dict(source_id='phase-source'), dict(source_id='phase-source',
        name='Group Project.pptx', course='文本分析与大模型', status='ready', start_page=1, end_page=41,
        unit_count=41, next_page=None, text=text))
    assert not route.missing() and route.complete_for_answer()
    return route


@pytest.mark.parametrize('question', [
    '文本分析的Group Project好像没下，直接帮我看看咋交',
    '文本分折那个大作业咋交\n课程澄清：我说文本分析与大模型那门',
    '不看这个了，文本分析大作业提交办法呢'])
@pytest.mark.parametrize('deadline', ['1月8日', '2月14日'])
def test_project_submission_selects_final_delivery_phase_not_team_notice(question, deadline):
    route = project_phase_route(question, deadline)
    answer = route.ground_project_answer('请11月6日23:59发组队邮件到team@example.test。')
    assert 'final@example.test' in answer and 'https://cloud.example.test/' in answer
    assert deadline in answer and '16周' in answer and '至少18页' in answer and '数据与代码' in answer
    assert '小组项目论文' in answer
    assert '原文未注明年份' in answer
    assert len(route.citations()) == 1 and route.citations()[0]['id'] == 'course-file:phase-source'
    assert not any(value in answer for value in ('11月6日', '23:59', 'team@example.test', '拟选题', '暂不用', '2027'))
    assert len(answer) < 400


def test_project_submission_team_only_source_reports_unknown_final_delivery():
    route = project_phase_route('文本分析大作业提交办法呢', only_team=True)
    answer = route.ground_project_answer('11月6日23:59组队邮件就是最终报告提交要求。')
    assert '尚未核实最终报告' in answer and '11月6日' not in answer


def test_project_explicit_team_question_uses_team_phase():
    route = project_phase_route('文本分析的Group Project组队材料咋交')
    answer = route.ground_project_answer('最终报告发送final@example.test。')
    assert '11月6日' in answer and 'team@example.test' in answer
    assert 'final@example.test' not in answer and '1月8日' not in answer


@pytest.mark.parametrize('identity', ['material_folder', 'legacy_layout_read'])
def test_material_complete_exact_zero_finishes_without_model_or_wide_retry(service, identity):
    registry = ReadOnlyToolRegistry(service.engine, system_config=service._system_config_changes())
    actual = registry._handlers['list_courses']; queries = []
    def courses(args):
        queries.append(dict(args)); return actual(args)
    registry._handlers['list_courses'] = courses
    class Client:
        def chat_completion(self, messages, **options):
            raise AssertionError('完整精确空态不应继续发模型请求')
    question = ordinary_question(identity)
    result = AgentLoop(Client(), registry, AgentPreset('general', '测试', '',
        ('list_courses', 'get_material_tree', 'get_system_config', 'campus_web_status'), '')).run(
        [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'completed' and '未命中' in result.content
    assert '磁盘原件和校方同步尚未核实' in result.content
    assert queries == [dict(query='固定收益证券分析', limit=50)]
    assert all(row['status'] == 'ok' for row in result.tool_runs)
    assert not any(row['tool_name'] in {'get_material_tree', 'campus_web_status'} for row in result.tool_runs)


@pytest.mark.parametrize('identity', ['material_folder', 'legacy_layout_read'])
def test_material_requests_query_exact_course_and_only_current_registered_metadata(service, tmp_path, identity):
    from datetime import datetime, timezone
    from sqlalchemy.orm import Session
    from sjtu_learning_assistant.models import Course, CourseFile
    name = '固定收益证券分析'
    with Session(service.engine) as session, session.begin():
        course = Course(source_id='fixed-income', name=name, course_code='FI', term_name='秋', raw_data={})
        session.add(course); session.flush()
        for index in range(2):
            session.add(CourseFile(source_id=f'material-{index}', course_id=course.id,
                display_name=f'资料{index}.pdf', last_seen_at=datetime.now(timezone.utc), raw_data={}))
    registry = ReadOnlyToolRegistry(service.engine, compiled_knowledge=corpus(tmp_path), system_config=service._system_config_changes())
    actual = registry._handlers['list_courses']
    queries = []
    def courses(args):
        queries.append(dict(args)); return actual(args)
    registry._handlers['list_courses'] = courses
    question = ordinary_question(identity)
    class Client:
        def chat_completion(self, messages, **options):
            assert '旧搜索0' not in json.dumps(messages, ensure_ascii=False)
            assert {row['function']['name'] for row in options.get('tools', [])} <= {'list_courses', 'get_material_tree', 'get_system_config'}
            return dict(content='课程搜索0，没同步但不是删除，所以还没进目录。')
    result = AgentLoop(Client(), registry, AgentPreset('general', '测试', '',
        (*TOOLS, 'list_courses', 'get_material_tree', 'get_system_config', 'search_course_files'), '')).run(
        [dict(role='assistant', content='旧搜索0：这个课程没有同步。'), dict(role='user', content=question)],
        user_text=question, max_tokens=500, temperature=0)
    assert result.status == 'completed' and '资料0.pdf' in result.content and '资料1.pdf' in result.content
    assert queries and all(args.get('query') == name for args in queries)
    assert '尚未核实' in result.content and '不能判断' in result.content
    assert '课程搜索0' not in result.content and '没进目录' not in result.content
    names = {row['tool_name'] for row in result.tool_runs}
    assert 'get_material_tree' in names and not names & set(TOOLS)
    if identity == 'legacy_layout_read': assert 'get_system_config' in names


@pytest.mark.parametrize('case_id', ['course_list', 'short_steering'])
def test_current_term_course_list_reads_all_catalog_pages_then_exact_term(service, case_id):
    from sqlalchemy.orm import Session
    from sjtu_learning_assistant.models import Course
    with Session(service.engine) as session, session.begin():
        for index in range(54):
            current = index < 8
            label, term = ('2026-2027 Fall', 30) if current else ('2025-2026 Fall', 25)
            session.add(Course(source_id=f'course-{index}', name=f'课程{index}', course_code=str(index),
                term_name=label, raw_data={'term': {'id': term, 'name': label}}))
    registry = ReadOnlyToolRegistry(service.engine)
    actual = registry._handlers['list_courses']; queries = []
    def courses(args):
        queries.append(dict(args)); return actual(args)
    registry._handlers['list_courses'] = courses
    deadline_calls = []
    def deadlines(args):
        deadline_calls.append(dict(args))
        return dict(items=[dict(title=f'近期作业{index}', due_at=f'2026-12-{24 + index}') for index in range(3)]), dict(count=3)
    registry._handlers['get_deadlines'] = deadlines
    question = ordinary_question(case_id)
    session_id, task_id, control = start(service, question)
    submitted = []
    class Client:
        def chat_completion(self, messages, **options):
            assert {item['function']['name'] for item in options.get('tools', [])} <= {'list_courses', 'get_deadlines'}
            if case_id == 'short_steering' and not submitted:
                submitted.append(service.ai_chat_steer(session_id, task_id, '先只说结论，短点', 'short-course-list'))
            return dict(content='当前8门，已全部列出。')
    result = AgentLoop(Client(), registry, AgentPreset('general', '测试', '', ('list_courses', 'get_deadlines', 'campus_web_status'), '')).run(
        [dict(role='user', content=question)], user_text=question, max_tokens=500, temperature=0, steering_control=control)
    assert result.status == 'completed' and ('（8）' in result.content or '（8门）' in result.content)
    assert any(args.get('offset') == 50 for args in queries)
    assert queries[-1].get('term_id') == 'term:30'
    assert '课程8' not in result.content and '课程7' in result.content
    if case_id == 'short_steering':
        assert submitted and len(deadline_calls) == 1
        assert all(f'近期作业{index}' in result.content for index in range(3))
        assert len(result.content) < 350
    else:
        assert not deadline_calls


def test_unrelated_raw_course_intro_cannot_complete_project():
    from sjtu_learning_assistant.agent_runtime.knowledge_route import KnowledgeRoute
    route = KnowledgeRoute(('read_course_file_text',))
    route.bind_target('文本分析大作业咋交')
    route.observe('read_course_file_text', dict(source_id='intro'), dict(source_id='intro',
        name='课程介绍.pptx', course='文本分析与大模型', status='ready', start_page=1, end_page=73,
        next_page=None, unit_count=73, text='课程背景和第三次作业截止日期。'))
    assert route.reads and route.missing() and not route.complete_for_answer()
    assert '不能使用课程介绍' in route.missing()
