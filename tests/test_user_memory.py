"""个人偏好持久化、隔离、纠正与有界检索。"""
import json

import pytest

from sjtu_learning_assistant.user_memory import UserMemoryError, UserMemoryStore
from sjtu_learning_assistant.memory_learning import memory_command, memory_context, location_question, observe_business_result


def test_persistent_memory_isolated_by_account_and_profile(tmp_path):
    first = UserMemoryStore(tmp_path, principal='alice', profile='default')
    first.update('library', 'area', 'b200-中区（M）')
    assert UserMemoryStore(tmp_path, principal='alice').recall('座位')['items'][0]['value'] == 'B200中区'
    assert UserMemoryStore(tmp_path, principal='bob').list()['total'] == 0
    assert UserMemoryStore(tmp_path, principal='alice', profile='work').list()['total'] == 0


def test_edit_conflict_delete_and_expiry(tmp_path):
    now = [100.0]
    store = UserMemoryStore(tmp_path, clock=lambda: now[0])
    old = store.update('library', 'area', 'B200中区', ttl_seconds=10)
    with pytest.raises(UserMemoryError, match='其他操作'):
        store.update('library', 'area', 'B200东区', expected_version=0)
    new = store.update('library', 'area', 'B200东区', expected_version=old['version'], ttl_seconds=10)
    assert new['version'] == old['version'] + 1
    with pytest.raises(UserMemoryError):
        store.delete('library', 'area', expected_version=old['version'])
    now[0] = 111
    assert store.recall('图书馆')['count'] == 0
    assert store.list(include_expired=True)['total'] == 1
    assert store.delete('library', 'area', expected_version=new['version'])['deleted']
    assert not store.delete('library', 'area')['deleted']


def test_close_recall_and_learning_retain_values_until_explicit_delete(tmp_path):
    store = UserMemoryStore(tmp_path)
    store.update('library', 'area', 'B200中区')
    store.update('interaction', 'answer_style', '简洁')
    store.set_enabled(False, domain='library')
    assert store.recall('图书馆', domain='library')['count'] == 0
    assert store.observe('library', 'seat', 'LB2-M-030', event_id='a')['disabled']
    assert store.list()['total'] == 2
    assert store.recall('课程')['count'] == 1
    store.set_enabled(False)
    assert store.recall('课程')['count'] == 0
    store.set_enabled(True)
    assert not store.enabled('library')
    store.set_enabled(True, domain='library')
    assert store.recall('座位', domain='library')['count'] == 1
    store.clear(domain='library')
    assert store.list()['total'] == 1
    store.clear()
    assert store.list()['total'] == 0


def test_learning_requires_distinct_events_and_never_overwrites_explicit(tmp_path):
    store = UserMemoryStore(tmp_path)
    assert not store.observe('library', 'area', 'B200中区', event_id='a')['learned']
    assert not store.observe('library', 'area', 'B200中区', event_id='a')['learned']
    assert store.observe('library', 'area', 'B200中区', event_id='b')['learned']
    assert store.list()['items'][0]['source'] == 'verified_behavior'
    store.update('library', 'area', 'B200东区')
    assert store.observe('library', 'area', 'B200中区', event_id='c')['protected_explicit']
    assert store.list()['items'][0]['value'] == 'B200东区'


def test_competing_learning_values_are_not_arbitrarily_selected(tmp_path):
    store = UserMemoryStore(tmp_path)
    store.observe('library', 'area', 'B200中区', event_id='a')
    store.observe('library', 'area', 'B200东区', event_id='b')
    assert store.list()['total'] == 0
    store.observe('library', 'area', 'B200中区', event_id='c')
    version = store.list()['items'][0]['version']
    assert store.observe('library', 'area', 'B200中区', event_id='c')['duplicate_event']
    assert store.list()['items'][0]['version'] == version
    store.observe('library', 'area', 'B200东区', event_id='d')
    assert store.list()['total'] == 0
    assert store.observe('library', 'area', 'B200东区', event_id='e')['learned']
    assert store.list()['items'][0]['value'] == 'B200东区'


@pytest.mark.parametrize('domain,key,value', [('wrong', 'area', 'B200中区'), ('library', 'password', 'hi'),
    ('library', 'area', '随便'), ('library', 'seat', '030'), ('interaction', 'language', '随便'),
    ('study', 'goal', 'https://example.com/?token=secret'), ('study', 'goal', '我的密码abc')])
def test_invalid_or_sensitive_values_rejected(tmp_path, domain, key, value):
    with pytest.raises(UserMemoryError):
        UserMemoryStore(tmp_path).update(domain, key, value)


def test_bounded_recall_and_preference_context_do_not_claim_facts(tmp_path):
    store = UserMemoryStore(tmp_path)
    for domain, key, value in [('library', 'area', 'B200中区'), ('library', 'seat', 'LB2-M-030'),
        ('interaction', 'answer_style', '简洁'), ('study', 'course', '数据结构'), ('study', 'goal', '通过考试'),
        ('productivity', 'work_style', '早上集中处理')]:
        store.update(domain, key, value)
    recall = store.recall('图书馆学习任务记忆', limit=3, max_chars=900)
    assert recall['count'] <= 3 and recall['truncated'] and not recall['current_facts_verified']
    assert len(json.dumps(recall['items'], ensure_ascii=False, separators=(',', ':'))) <= 900
    context = memory_context(store, '图书馆学习任务记忆')
    assert '当前用户明确指令优先' in context and '不能作为当前空位' in context
    assert 'version' not in context and 'updated_at' not in context


def test_colloquial_save_correct_forget_and_toggle(tmp_path):
    store = UserMemoryStore(tmp_path)
    assert memory_command(store, '以后优先主图b200中区')['result']['saved']
    assert memory_command(store, '我常坐LB2-M-030')['result']['saved']
    assert memory_command(store, '以后回复简短一点，用中文')['result']['saved']
    assert memory_command(store, '以后优先主图b200东区')['result']['saved']
    assert 'B200东区' in memory_command(store, '你记住了我什么')['content']
    command = memory_command(store, '别记我座位了')
    assert command['action'] == 'forget_domain' and not store.enabled('library')
    assert store.list(domain='library')['total'] == 0
    assert store.list(domain='interaction')['total'] == 2
    assert memory_command(store, '关闭记忆')['action'] == 'disable'
    assert memory_command(store, '恢复记忆')['action'] == 'enable'
    assert memory_command(store, '清空我的记忆')['action'] == 'clear'


def test_more_memory_domains_support_natural_management_without_authorization(tmp_path):
    store = UserMemoryStore(tmp_path)
    for text in ['以后我优先复习数据结构', '记住我的学习目标是掌握核心概念',
                 '以后复习先刷题', '以后任务完成提醒只给摘要', '我习惯早上处理任务']:
        assert memory_command(store, text)['result']['saved']
    values = {row['value'] for row in store.list()['items']}
    assert values == {'数据结构', '掌握核心概念', '以做题复习为主', '简洁摘要', '上午集中处理'}
    assert len(memory_command(store, '查看我的学习偏好')['result']['items']) == 3
    assert memory_command(store, '忘掉我的学习偏好')['action'] == 'clear_domain'
    assert store.list()['total'] == 2
    assert memory_command(store, '以后帮我自动预约座位') is None


@pytest.mark.parametrize('text', ['帮我约LB2-M-030', '查一下常坐的位置', '我刚约了LB2-M-030',
    '记住B200中区然后帮我预约', '记住以后只查一下', '你说过我常坐LB2-M-030',
    '我常坐LB2-M-030今天19-23有没空', '记住B200中区然后帮我约了'])
def test_business_and_assistant_history_are_not_dedicated_save_commands(tmp_path, text):
    store = UserMemoryStore(tmp_path)
    assert memory_command(store, text) is None
    assert store.list()['total'] == 0


def favorite(tmp_path):
    store = UserMemoryStore(tmp_path)
    store.update('library', 'area', 'B200中区')
    store.update('library', 'seat', 'LB2-M-030')
    return store


def test_location_fuzzy_favorite_and_current_preference_precedence(tmp_path):
    store = favorite(tmp_path)
    text = '查一下常坐的位置今晚19-23有没空'
    question = location_question(store, text, text)
    assert question.startswith('图书馆 B200中区 LB2-M-030') and question.endswith(text)
    text = 'B200中区我常坐位置今晚19-23有没空'
    assert 'LB2-M-030' in location_question(store, text, text)
    for text in ['今天B200东区有没有座位', '主图C200中区查下空位', '包玉刚图书馆常坐位查下',
                 '李政道图书馆座位', '今天会议室有没有空', '课程知识有啥']:
        assert location_question(store, text, text) == text
    text = '主图东区看看030，今天19-23'
    question = location_question(store, text, text)
    assert question.startswith('图书馆 B200东区') and 'LB2-M-030' not in question
    text = '查下常坐位置有没有空'
    question = location_question(store, text, text)
    assert '2026' not in question and '19:00' not in question
    store.set_enabled(False)
    assert location_question(store, text, text) == text


def booking_result(*ids):
    return dict(verified=True, auth_verified=True, complete_verified=True, source='library_platform_api',
        coverage=dict(account_verified=True), items=[dict(booking_id=identity, area='B200-中区（M）',
        seat='LB2-M-030', business_status='approved', ended=False) for identity in ids])


def test_only_verified_successful_personal_bookings_are_learned(tmp_path):
    store = UserMemoryStore(tmp_path)
    result = booking_result('a')
    observe_business_result(store, 'library_query', dict(action='availability'), result)
    observe_business_result(store, 'library_query', dict(action='bookings', profile='another'), result)
    observe_business_result(store, 'library_query', dict(action='bookings'), dict(result, auth_verified=False))
    assert store.list()['total'] == 0
    observe_business_result(store, 'library_query', dict(action='bookings'), result)
    observe_business_result(store, 'library_query', dict(action='bookings'), result)
    assert store.list()['total'] == 0
    observe_business_result(store, 'library_query', dict(action='bookings'), booking_result('a', 'b'))
    assert {row['value'] for row in store.list()['items']} == {'B200中区', 'LB2-M-030'}


def test_reservation_receipts_require_verified_source_and_stable_booking_id(tmp_path):
    store = UserMemoryStore(tmp_path)
    receipt = dict(verified=True, reserved=True, source='library_platform_api',
        booking_id='a', area='B200-中区（M）', seat='LB2-M-030')
    observe_business_result(store, 'library_reserve', {}, dict(execution=dict(receipt, verified=False)))
    observe_business_result(store, 'library_reserve', {}, dict(execution=dict(receipt, source='assistant')))
    observe_business_result(store, 'library_reserve', {}, dict(execution=receipt))
    assert store.list()['total'] == 0
    observe_business_result(store, 'library_reserve', {}, dict(execution=dict(receipt, booking_id='b')))
    assert store.list()['total'] == 2


def test_expired_field_can_be_saved_again_from_visible_inventory(tmp_path):
    now = [100]
    store = UserMemoryStore(tmp_path, clock=lambda: now[0])
    store.update('study', 'goal', '旧目标', ttl_seconds=1)
    now[0] += 2
    assert store.list()['total'] == 0
    store.update('study', 'goal', '新目标', expected_version=0)
    assert store.list()['items'][0]['value'] == '新目标'


@pytest.mark.parametrize('text', ['记住：我明天的密码是1234', '记住：帮我自动预约座位', '记住：我喜欢统计学吗？',
                                  '记住：我的 API Key 是示例值', '记住：我喜欢图表然后帮我发送邮件'])
def test_custom_memory_ignores_secrets_and_mixed_actions(tmp_path, text):
    store = UserMemoryStore(tmp_path)
    memory_command(store, text)
    assert store.list()['total'] == 0


def test_context_limits_incidental_memory_mentions_and_preserves_response_preferences(tmp_path):
    from sjtu_learning_assistant.memory_learning import memory_context
    store = UserMemoryStore(tmp_path)
    memory_command(store, '记住：我学数据库时希望先看关系代数例题')
    memory_command(store, '记住：以后回答简洁')
    store.update('library', 'area', 'B200中区')
    context = memory_context(store, '解释一下记忆机制')
    assert '简洁' in context and '例题' not in context and 'B200' not in context
    assert '例题' in memory_context(store, '数据库索引是什么')


def test_conversational_memory_recognizes_long_term_preferences_and_course_aliases(tmp_path):
    from sjtu_learning_assistant.memory_learning import memory_context
    store = UserMemoryStore(tmp_path)
    for text in ('我更喜欢用图形理解线代', '请帮我记一下，学数据库时先看例题', '以后叫我小林'):
        assert memory_command(store, text)['action'] == 'update'
    assert '小林' in memory_context(store, '周三有什么安排')
    assert '图形' in memory_context(store, '线性代数的特征值是什么')
    assert '例题' in memory_context(store, 'SQL 索引原理')
    assert '图形' not in memory_context(store, 'SQL 索引原理')
    for text in ('我平时喜欢什么？', '我更喜欢今天在家', '以后帮我预约座位'):
        assert memory_command(store, text) is None
    assert store.list()['total'] == 3


def test_new_name_supersedes_old_without_inferring_questions(tmp_path):
    from sjtu_learning_assistant.memory_learning import memory_context
    store = UserMemoryStore(tmp_path)
    memory_command(store, '以后叫我小林')
    memory_command(store, '以后叫我阿林')
    assert store.list()['total'] == 1
    assert '阿林' in memory_context(store, '帮我看下今天的课')
    assert '小林' not in memory_context(store, '今天的课')
    assert memory_command(store, '我更喜欢哪种回答方式') is None
    assert memory_command(store, '请记住这次回答简短一点') is None
    assert store.list()['total'] == 1
