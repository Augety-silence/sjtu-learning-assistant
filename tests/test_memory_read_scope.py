"""只看记忆不能由本人预约、历史bot建议或模型推断替代。"""
from copy import deepcopy
import json

import pytest

from sjtu_learning_assistant.agent_runtime.memory_read_scope import (
    memory_read_requested, memory_read_workflow_call,
)


REQUEST = '我常坐图书馆哪个区哪个座位啊，只看记忆别预约'
EXPECTED = dict(query=REQUEST, domain='library', limit=12)


@pytest.mark.parametrize('text', [
    REQUEST, '我常坐图书馆哪个区哪个座位啊', '你记得我常坐哪个座位吗',
    '我老位置是啥，只看记忆别取消', '我的图书馆预约偏好有哪些',
    '只查个人记忆，别改记忆', '只读记忆，不要清空', '看看我的记忆有哪些',
    '我的学习偏好是什么，只查记忆', '我常用的复习方式是哪种？',
    '我的回复语言偏好是啥', '我常用的工作方式是什么？',
    '我的提醒偏好是什么，只看记忆', '只看记忆里的图书馆和学习偏好',
    '查看已保存的偏好', '只查看记忆，不需要预约，不用取消',
    '我有空时的学习偏好是什么，只查记忆',
    '我的复习偏好是有空就整理错题，只看记忆',
    '我的学习偏好有没有空闲时做的内容，只看记忆',
    '只看记忆，图书馆有没有空位', '只看记忆，图书馆老位置有空吗',
    '只看记忆别联网，我老位置现在有空么', '别联网，我老位置现在有空吗',
    '只看记忆，我老位置今晚21:00有没有空',
    '只看记忆，我的日历状态是什么',
    '只看记忆，图书馆空间查询有哪些空位',
    '只看记忆，我的图书馆预约记录还在吗', '只看记忆，我的预约号是多少',
    '只看记忆，我的预约状态是什么', '只看记忆，不要再创建日程',
])
def test_current_personal_preference_or_explicit_memory_read(text):
    assert memory_read_requested(text)


@pytest.mark.parametrize('text', [
    '', None, 123, '只看记忆' + 'a' * 2000,
    '你记得魏煊是谁', '上海交大魏煊是谁', '解释记忆模块怎么实现',
    '什么是memory机制', '论文里的记忆是什么意思', '课件.md里面偏好是什么意思',
    '我现在的预约还在吗', '查询我的日历权限，只读别创建',
    '图书馆空间主馆有哪些空位，只查不预约',
    '只查记忆然后帮我预约一个老位置', '我的老位置是啥，取消之前那条',
    '只看记忆，更新我的偏好', '记住我常坐B200中区', '清空我的记忆',
    '只看记忆并保存我的学习偏好', '我常坐图书馆哪里，顺便约一下',
    '我的复习偏好是什么，请记录一下', '请读这个例句：我常坐哪个座位',
    '查下我常坐的位置今晚19:00–23:00有没有空', '我常坐那里今天19-23有没空',
    'B200中区老座位今晚19-23看看',
    '查查我常坐那里有空么', '查下我常坐的位置有空吗',
    '我的老位置现在能不能用，查一下', '我常坐的位置现在空不空',
    '我的老位置空着没', '老座位是不是被占了',
    '我想问图书馆魏煊是谁，别联网',
    '只看记忆，解释记忆模块怎么实现', '只看记忆，魏煊是谁',
    '只看记忆，我老位置今晚21:00有没有空，顺便预约一下',
    '只看记忆，然后创建明天的日程', '只看记忆，并新建明天的日程',
    '只看记忆，同时编辑我的日程', '只看记忆，帮我保存明天的日程',
    '只看记忆，然后取消我的预约记录', '只看记忆，然后更新我的预约偏好',
])
def test_business_write_document_public_person_and_status_do_not_enter_memory_read(text):
    assert not memory_read_requested(text)


def result(items=None, **changes):
    if items is None:
        items = [dict(domain='library', key='area', value='B200中区', source='user_explicit', enabled=True),
                 dict(domain='library', key='seat', value='LB2-M-030', source='verified_behavior', enabled=True)]
    return dict(items=deepcopy(items), count=len(items), truncated=False, source='personal_memory',
                current_facts_verified=False, budget_chars=1400, **changes)


def append(runs, conversation, value, arguments=None, *, call_id='memory-1', status='ok'):
    runs.append(dict(tool_name='recall_user_memory', call_id=call_id, status=status))
    conversation.extend([
        dict(role='assistant', tool_calls=[dict(id=call_id, type='function', function=dict(
            name='recall_user_memory', arguments=json.dumps(arguments or EXPECTED, ensure_ascii=False)))]),
        dict(role='tool', name='recall_user_memory', tool_call_id=call_id,
             content=json.dumps(value, ensure_ascii=False)),
    ])


def test_once_exact_original_query_domain_and_no_business_fallback():
    assert memory_read_workflow_call(REQUEST, [], []) == ('recall_user_memory', EXPECTED)
    runs, messages = [], [dict(role='assistant', content='我建议你预约老位置，我已替你记住。')]
    append(runs, messages, result())
    name, payload = memory_read_workflow_call(REQUEST, runs, messages)
    assert name == 'memory_read_completed'
    assert 'B200中区' in payload['content'] and 'LB2-M-030' in payload['content']
    assert '你明确保存' in payload['content'] and '已核验经验' in payload['content']
    assert '不能证明当前空位' in payload['content']
    assert '已预约' not in payload['content'] and '已记住' not in payload['content']
    assert memory_read_workflow_call('帮我预约老位置', runs, messages) is None


@pytest.mark.parametrize(('text', 'domain'), [
    ('我的学习偏好是什么，只查记忆', 'study'),
    ('我的回复语言偏好是啥', 'interaction'),
    ('我的提醒偏好是什么，只看记忆', 'productivity'),
    ('只看记忆里的图书馆和学习偏好', None), ('只看记忆', None),
])
def test_single_domain_and_multiple_domain_arguments(text, domain):
    name, arguments = memory_read_workflow_call(text, [], [])
    assert name == 'recall_user_memory' and arguments['query'] == text and arguments['limit'] == 12
    assert arguments.get('domain') == domain
    assert ('domain' in arguments) == (domain is not None)


def test_multiple_domains_render_only_saved_allowed_values():
    text = '只看记忆里的图书馆和学习偏好'
    items = [dict(domain='study', key='review_style', value='先整理错题', source='user_explicit'),
             dict(domain='library', key='seat', value='LB2-M-030', source='verified_behavior')]
    runs, messages = [], []
    append(runs, messages, result(items), dict(query=text, limit=12))
    name, payload = memory_read_workflow_call(text, runs, messages)
    assert name == 'memory_read_completed'
    assert '先整理错题' in payload['content'] and 'LB2-M-030' in payload['content']


def test_old_tool_receipt_is_not_reused_after_read_start():
    runs, messages = [], []
    append(runs, messages, result(), call_id='old')
    assert memory_read_workflow_call(REQUEST, runs, messages, read_start=1) == ('recall_user_memory', EXPECTED)
    append(runs, messages, result([]), call_id='new')
    name, payload = memory_read_workflow_call(REQUEST, runs, messages, read_start=1)
    assert name == 'memory_read_completed' and '未找到' in payload['content']
    assert 'LB2-M-030' not in payload['content']


def test_current_booking_data_is_not_memory_evidence():
    runs = [dict(tool_name='campus_library_query', call_id='booking', status='ok')]
    messages = [dict(role='tool', name='campus_library_query', tool_call_id='booking',
                     content=json.dumps(dict(status='ok', items=[dict(seat='LB2-M-001')])))]
    assert memory_read_workflow_call(REQUEST, runs, messages) == ('recall_user_memory', EXPECTED)


@pytest.mark.parametrize('change', [
    lambda r: r.update(source='campus_library'), lambda r: r.update(items=None),
    lambda r: r.update(count=True), lambda r: r.update(count=3), lambda r: r.update(truncated='false'),
    lambda r: r.update(current_facts_verified=True), lambda r: r.update(error='unavailable'),
    lambda r: r.update(status='error'),
    lambda r: r.update(category='error'), lambda r: r['items'][0].update(domain='other'),
    lambda r: r['items'][0].update(domain=['library']), lambda r: r['items'][0].update(key='booking_id'),
    lambda r: r['items'][0].update(value=''), lambda r: r['items'][0].update(value=123),
    lambda r: r['items'][0].update(value='https://secret.example/token'),
    lambda r: r['items'][1].update(value='030'), lambda r: r['items'][0].update(source='current_booking'),
    lambda r: r['items'][0].update(source=[]), lambda r: r['items'][0].update(enabled=False),
    lambda r: r.update(items=[r['items'][0]] * 13, count=13),
    lambda r: r.update(items=[r['items'][0]] * 2, count=2),
])
def test_unverified_result_or_invalid_memory_field_fails_without_retry(change):
    runs, messages = [], []
    value = result(); change(value)
    append(runs, messages, value)
    name, payload = memory_read_workflow_call(REQUEST, runs, messages)
    assert name == 'memory_read_failed'
    assert '无法确认' in payload['content']


@pytest.mark.parametrize('change', [
    lambda r, m: r[0].update(status='rejected'), lambda r, m: r[0].update(call_id='unmatched'),
    lambda r, m: m[-1].update(name='campus_library_query'),
    lambda r, m: m[-1].update(content='invalid-json'),
    lambda r, m: m[0]['tool_calls'][0]['function'].update(name='campus_library_query'),
    lambda r, m: m[0]['tool_calls'][0]['function'].update(arguments=json.dumps(dict(EXPECTED, query='old'))),
    lambda r, m: m[0].update(tool_calls=123),
    lambda r, m: m.append(deepcopy(m[-1])),
    lambda r, m: m.reverse(),
])
def test_exact_tool_id_name_arguments_and_unique_receipt_required(change):
    runs, messages = [], []
    append(runs, messages, result())
    change(runs, messages)
    assert memory_read_workflow_call(REQUEST, runs, messages)[0] == 'memory_read_failed'


def test_two_reads_do_not_hide_first_failure_or_create_unbounded_retries():
    runs, messages = [], []
    append(runs, messages, result(), call_id='one')
    append(runs, messages, result(), call_id='two')
    assert memory_read_workflow_call(REQUEST, runs, messages)[0] == 'memory_read_failed'


@pytest.mark.parametrize('empty', [True, False])
def test_truncated_result_never_claims_all_memory_covered(empty):
    runs, messages = [], []
    value = result([] if empty else None); value['truncated'] = True
    append(runs, messages, value)
    name, payload = memory_read_workflow_call(REQUEST, runs, messages)
    assert name == 'memory_read_completed'
    assert '已截断' in payload['content'] and '尚未覆盖全部' in payload['content']
    if empty:
        assert '未找到' not in payload['content']


def test_disabled_memory_actual_recall_has_no_top_level_enabled(tmp_path):
    from sjtu_learning_assistant.user_memory import UserMemoryStore
    store = UserMemoryStore(tmp_path)
    store.update('library', 'area', 'B200中区')
    store.set_enabled(False, domain='library')
    value = store.recall(REQUEST, domain='library', limit=12)
    assert 'enabled' not in value and value['items'] == []
    runs, messages = [], []
    append(runs, messages, value)
    name, payload = memory_read_workflow_call(REQUEST, runs, messages)
    assert name == 'memory_read_completed' and '未找到' in payload['content']
    assert '已关闭' not in payload['content']


def test_other_domain_receipt_cannot_answer_library_preference():
    runs, messages = [], []
    append(runs, messages, result([dict(domain='study', key='goal', value='完成复习', source='user_explicit')]))
    assert memory_read_workflow_call(REQUEST, runs, messages)[0] == 'memory_read_failed'


class NoModel:
    def chat_completion(self, *args, **kwargs):
        pytest.fail('明确只读记忆不应调用模型')


class NoCampus:
    def call(self, *args, **kwargs):
        pytest.fail('只看记忆不能查询本人预约或校园API')


class RecallOnly:
    def __init__(self, store, issue=None):
        self.store, self.issue, self.calls = store, issue, []

    def recall(self, query, **kwargs):
        self.calls.append((query, dict(kwargs)))
        if self.issue == 'broken':
            from sjtu_learning_assistant.user_memory import UserMemoryError
            raise UserMemoryError('记忆暂不可用')
        value = self.store.recall(query, **kwargs)
        if self.issue == 'wrong_source':
            value['source'] = 'current_booking'
        return value

    def __getattr__(self, name):
        if name in {'list', 'update', 'observe', 'clear', 'delete', 'set_enabled'}:
            pytest.fail('只读流程不应调用额外记忆方法：' + name)
        raise AttributeError(name)


@pytest.mark.parametrize('text', [
    '查查我常坐那里有空么', '查下我常坐的位置有空吗',
    '我的老位置现在能不能用，查一下', '我常坐的位置现在空不空',
    '我的老位置空着没', '老座位是不是被占了',
])
def test_live_library_questions_without_slot_do_not_enter_memory_workflow(tmp_path, text):
    from sqlalchemy import create_engine
    from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
    from sjtu_learning_assistant.user_memory import UserMemoryStore

    class SlotClarification:
        def __init__(self):
            self.calls = 0
        def chat_completion(self, *args, **kwargs):
            self.calls += 1
            return dict(content='请提供需要查询的日期和时段。', tool_calls=[])

    store = UserMemoryStore(tmp_path)
    store.update('library', 'area', 'B200中区')
    store.update('library', 'seat', 'LB2-M-030')
    before = store.list(include_expired=True)
    engine = create_engine('sqlite://')
    try:
        model = SlotClarification()
        registry = ReadOnlyToolRegistry(engine, user_memory=store, campus_web=NoCampus())
        response = AgentLoop(model, registry, PresetLoader().get('general')).run(
            [dict(role='user', content=text)], user_text=text, max_tokens=500, temperature=0)
        assert model.calls == 1
        assert not any(row['tool_name'] == 'recall_user_memory' for row in response.tool_runs)
        assert '已保存的个人偏好' not in response.content
        assert '时段' in response.content
        assert store.list(include_expired=True) == before
    finally:
        engine.dispose()


@pytest.mark.parametrize('text', [
    '只看记忆，图书馆有没有空位', '只看记忆，图书馆老位置有空吗',
    '只看记忆别联网，我老位置现在有空么', '别联网，我老位置现在有空吗',
    '只看记忆，我老位置今晚21:00有没有空',
    '只看记忆，图书馆空间查询有哪些空位',
])
def test_memory_only_constraint_with_live_fact_wording_never_queries_official_site(tmp_path, text):
    from sqlalchemy import create_engine
    from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
    from sjtu_learning_assistant.user_memory import UserMemoryStore
    store = UserMemoryStore(tmp_path)
    store.update('library', 'area', 'B200中区')
    store.update('library', 'seat', 'LB2-M-030')
    before = store.list(include_expired=True)
    proxy = RecallOnly(store)
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine, user_memory=proxy, campus_web=NoCampus())
        response = AgentLoop(NoModel(), registry, PresetLoader().get('general')).run(
            [dict(role='user', content=text)], user_text=text, max_tokens=500, temperature=0)
        assert response.status == 'completed'
        assert [row['tool_name'] for row in response.tool_runs] == ['recall_user_memory']
        assert proxy.calls == [(text, dict(domain='library', limit=12))]
        assert 'LB2-M-030' in response.content and '这些记忆不能证明当前空位' in response.content
        assert not any(claim in response.content for claim in ('可预约', '已预约', '已取消'))
        assert store.list(include_expired=True) == before
    finally:
        engine.dispose()


def test_memory_only_calendar_status_wording_reads_saved_preferences_without_native_status(tmp_path):
    from sqlalchemy import create_engine
    from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
    from sjtu_learning_assistant.user_memory import UserMemoryStore
    store = UserMemoryStore(tmp_path)
    store.update('productivity', 'reminder_style', '提前半小时提醒')
    before = store.list(include_expired=True)
    proxy = RecallOnly(store)
    engine = create_engine('sqlite://')
    text = '只看记忆，我的日历状态是什么'
    try:
        registry = ReadOnlyToolRegistry(engine, user_memory=proxy, campus_web=NoCampus())
        response = AgentLoop(NoModel(), registry, PresetLoader().get('general')).run(
            [dict(role='user', content=text)], user_text=text, max_tokens=500, temperature=0)
        assert response.status == 'completed'
        assert [row['tool_name'] for row in response.tool_runs] == ['recall_user_memory']
        assert proxy.calls == [(text, dict(domain=None, limit=12))]
        assert '这些记忆不能证明当前空位、日历状态' in response.content
        assert '已授权' not in response.content and '已连接' not in response.content
        assert store.list(include_expired=True) == before
    finally:
        engine.dispose()


@pytest.mark.parametrize(('text', 'domain'), [
    ('只看记忆，我的图书馆预约记录还在吗', 'library'),
    ('只看记忆，我的预约号是多少', None),
    ('只看记忆，我的预约状态是什么', None),
])
def test_memory_only_booking_nouns_do_not_submit_or_query_booking_status(tmp_path, text, domain):
    from sqlalchemy import create_engine
    from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
    from sjtu_learning_assistant.user_memory import UserMemoryStore
    store = UserMemoryStore(tmp_path)
    store.update('library', 'area', 'B200中区')
    store.update('library', 'seat', 'LB2-M-030')
    before = store.list(include_expired=True)
    proxy = RecallOnly(store)
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine, user_memory=proxy, campus_web=NoCampus())
        response = AgentLoop(NoModel(), registry, PresetLoader().get('general')).run(
            [dict(role='user', content=text)], user_text=text, max_tokens=500, temperature=0)
        assert response.status == 'completed'
        assert [row['tool_name'] for row in response.tool_runs] == ['recall_user_memory']
        assert proxy.calls == [(text, dict(domain=domain, limit=12))]
        assert 'LB2-M-030' in response.content
        assert '这些记忆不能证明' in response.content and '预约状态' in response.content
        assert not any(claim in response.content for claim in ('已预约', '已取消', '审核通过', '仍然存在'))
        assert store.list(include_expired=True) == before
    finally:
        engine.dispose()


def test_real_config_vault_preserves_library_metadata_and_completes_memory_loop(tmp_path):
    from sqlalchemy import create_engine
    from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
    from sjtu_learning_assistant.sensitive_config import SensitiveConfigVault
    from sjtu_learning_assistant.user_memory import UserMemoryStore
    store = UserMemoryStore(tmp_path)
    store.update('library', 'area', 'B200中区')
    store.update('library', 'seat', 'LB2-M-030')
    before = store.list(include_expired=True)
    proxy = RecallOnly(store)
    vault = SensitiveConfigVault()
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine, user_memory=proxy, campus_web=NoCampus(),
            sanitizer=lambda value: vault.safe('memory-vault-test', value))
        captured = []
        execute = registry.execute
        def record(*args, **kwargs):
            execution = execute(*args, **kwargs)
            captured.append(execution.result)
            return execution
        registry.execute = record
        response = AgentLoop(NoModel(), registry, PresetLoader().get('general')).run(
            [dict(role='user', content=REQUEST)], user_text=REQUEST, max_tokens=500, temperature=0)
        assert response.status == 'completed'
        assert [row['tool_name'] for row in response.tool_runs] == ['recall_user_memory']
        assert proxy.calls == [(REQUEST, dict(domain='library', limit=12))]
        assert len(captured) == 1 and captured[0]['source'] == 'personal_memory'
        assert {item['key'] for item in captured[0]['items']} == {'area', 'seat'}
        assert 'B200中区' in response.content and 'LB2-M-030' in response.content
        assert '[masked_config_' not in response.content
        assert not any(claim in response.content for claim in ('已预约', '已取消', '已记住'))
        assert store.list(include_expired=True) == before
    finally:
        vault.close()
        engine.dispose()


@pytest.mark.parametrize('case', ['unknown_key', 'api_key', 'nested_key', 'invalid_source',
                                 'secret_value', 'known_secret_value'])
def test_memory_metadata_exception_never_restores_secrets_or_invalid_evidence(tmp_path, case):
    from sqlalchemy import create_engine
    from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
    from sjtu_learning_assistant.sensitive_config import REF, SensitiveConfigVault
    from sjtu_learning_assistant.user_memory import UserMemoryStore
    secret = ('synthetic-private-booking-987654' if case == 'known_secret_value'
              else 'sk-synthetic-private-value-12345678')
    payload = result()
    if case == 'unknown_key':
        payload['items'][0]['key'] = secret
    elif case == 'api_key':
        payload['items'][0]['key'] = 'api_key'
    elif case == 'nested_key':
        payload['items'][0]['details'] = {'key': secret, 'api_key': secret}
    elif case == 'invalid_source':
        payload['source'] = 'unverified_external'
    else:
        payload['items'][0]['value'] = secret
    class FixedMemory(RecallOnly):
        def recall(self, query, **kwargs):
            self.calls.append((query, dict(kwargs)))
            return deepcopy(payload)
    store = UserMemoryStore(tmp_path)
    store.update('library', 'seat', 'LB2-M-030')
    before = store.list(include_expired=True)
    proxy = FixedMemory(store)
    vault = SensitiveConfigVault()
    if case == 'known_secret_value':
        vault.seal('memory-vault-test', secret)
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine, user_memory=proxy, campus_web=NoCampus(),
            sanitizer=lambda value: vault.safe('memory-vault-test', value))
        captured = []
        execute = registry.execute
        def record(*args, **kwargs):
            execution = execute(*args, **kwargs)
            captured.append(execution.result)
            return execution
        registry.execute = record
        response = AgentLoop(NoModel(), registry, PresetLoader().get('general')).run(
            [dict(role='user', content=REQUEST)], user_text=REQUEST, max_tokens=500, temperature=0)
        assert [row['tool_name'] for row in response.tool_runs] == ['recall_user_memory']
        assert proxy.calls == [(REQUEST, dict(domain='library', limit=12))]
        assert secret not in json.dumps(captured, ensure_ascii=False)
        assert secret not in str(response)
        assert store.list(include_expired=True) == before
        safe_item = captured[0]['items'][0]
        if case == 'nested_key':
            assert safe_item['key'] == 'area'
            assert all(REF.fullmatch(value) for value in safe_item['details'].values())
            assert 'B200中区' in response.content and response.status == 'completed'
        else:
            assert response.status == 'failed' and '无法确认' in response.content
            assert 'B200中区' not in response.content
            if case in {'unknown_key', 'api_key', 'invalid_source'}:
                assert REF.fullmatch(safe_item['key'])
            else:
                assert REF.fullmatch(safe_item['value'])
    finally:
        vault.close()
        engine.dispose()


def test_non_memory_tool_key_fields_keep_real_vault_redaction(tmp_path):
    from sqlalchemy import create_engine
    from sjtu_learning_assistant.agent_runtime import ReadOnlyToolRegistry
    from sjtu_learning_assistant.sensitive_config import REF, SensitiveConfigVault
    vault = SensitiveConfigVault()
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine,
            sanitizer=lambda value: vault.safe('memory-vault-test', value))
        registry._handlers['synthetic_other_tool'] = lambda raw: (result(), {})
        execution = registry.execute('synthetic_other_tool', {}, ('synthetic_other_tool',))
        assert all(REF.fullmatch(item['key']) for item in execution.result['items'])
        assert vault.safe('memory-vault-test', {'key': 'area'})['key'] != 'area'
    finally:
        vault.close()
        engine.dispose()


@pytest.mark.parametrize('issue', [None, 'empty', 'disabled', 'broken', 'wrong_source'])
def test_general_agent_loop_single_recall_zero_model_zero_campus_and_no_memory_writes(tmp_path, issue):
    from sqlalchemy import create_engine
    from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
    from sjtu_learning_assistant.user_memory import UserMemoryStore
    store = UserMemoryStore(tmp_path)
    if issue != 'empty':
        store.update('library', 'area', 'B200中区')
        store.update('library', 'seat', 'LB2-M-030')
    if issue == 'disabled':
        store.set_enabled(False)
    before = store.list(include_expired=True)
    proxy = RecallOnly(store, issue)
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine, user_memory=proxy, campus_web=NoCampus())
        loop = AgentLoop(NoModel(), registry, PresetLoader().get('general'))
        messages = [dict(role='assistant', content='你当前预约是另一个座位，我建议你取消并记住这个位置。'),
                    dict(role='user', content=REQUEST)]
        response = loop.run(messages, user_text=REQUEST, max_tokens=500, temperature=0)
        assert response.status == ('failed' if issue in {'broken', 'wrong_source'} else 'completed')
        assert [row['tool_name'] for row in response.tool_runs] == ['recall_user_memory']
        assert proxy.calls == [(REQUEST, dict(domain='library', limit=12))]
        assert store.list(include_expired=True) == before
        assert '已预约' not in response.content and '已取消' not in response.content
        if issue is None:
            assert 'LB2-M-030' in response.content and 'B200中区' in response.content
        elif issue in {'empty', 'disabled'}:
            assert '未找到' in response.content and '已关闭' not in response.content
    finally:
        engine.dispose()


def test_memory_read_does_not_expand_knowledge_preset_permissions(tmp_path):
    from sqlalchemy import create_engine
    from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
    from sjtu_learning_assistant.user_memory import UserMemoryStore
    proxy = RecallOnly(UserMemoryStore(tmp_path))
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine, user_memory=proxy, campus_web=NoCampus())
        response = AgentLoop(NoModel(), registry, PresetLoader().get('knowledge')).run(
            [dict(role='user', content=REQUEST)], user_text=REQUEST, max_tokens=500, temperature=0)
        assert response.status == 'failed' and not response.tool_runs and not proxy.calls
        assert '能力不可用' in response.content
    finally:
        engine.dispose()


def test_pending_memory_steering_reads_only_latest_original_request(tmp_path):
    from sqlalchemy import create_engine
    from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
    from sjtu_learning_assistant.user_memory import UserMemoryStore

    class Control:
        def __init__(self):
            self.pending = [dict(content=REQUEST, request_id='memory-steer')]
            self.applied = []
        def has_pending(self):
            return bool(self.pending)
        def take_pending(self):
            changes, self.pending = self.pending, []
            self.applied.extend(changes)
            return changes
        def check_request(self):
            assert not self.pending
        def record_response(self, response):
            pass
        def seal_if_idle(self):
            return not self.pending
        def finish_pending(self):
            return self.take_pending()

    store = UserMemoryStore(tmp_path)
    store.update('library', 'area', 'B200中区')
    store.update('library', 'seat', 'LB2-M-030')
    store.update('study', 'review_style', '先整理错题')
    before = store.list(include_expired=True)
    proxy = RecallOnly(store)
    control = Control()
    engine = create_engine('sqlite://')
    try:
        registry = ReadOnlyToolRegistry(engine, user_memory=proxy, campus_web=NoCampus())
        original = '只看我的学习偏好'
        response = AgentLoop(NoModel(), registry, PresetLoader().get('general')).run(
            [dict(role='user', content=original)], user_text=original,
            max_tokens=500, temperature=0, steering_control=control)
        assert response.status == 'completed'
        assert proxy.calls == [(REQUEST, dict(domain='library', limit=12))]
        assert [row['tool_name'] for row in response.tool_runs] == ['recall_user_memory']
        assert control.applied == [dict(content=REQUEST, request_id='memory-steer')]
        assert 'B200中区' in response.content and 'LB2-M-030' in response.content
        assert '先整理错题' not in response.content
        assert '已预约' not in response.content and '已取消' not in response.content
        assert store.list(include_expired=True) == before
    finally:
        engine.dispose()
