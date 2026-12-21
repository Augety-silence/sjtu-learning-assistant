"""通过真实AgentLoop验证跨会话偏好命中和写权限边界，不执行网页点击。"""
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine

from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.user_memory import UserMemoryStore


NOW = datetime(2026, 12, 21, 11, tzinfo=timezone.utc)


class NoModel:
    def chat_completion(self, *args, **kwargs):
        pytest.fail('确定性记忆命令与精确空位读取不应调用模型')


def make_loop(engine, store, campus=None, model=None):
    _, presets = PresetLoader().load()
    registry = ReadOnlyToolRegistry(engine, user_memory=store, campus_web=campus, now_provider=lambda: NOW)
    return AgentLoop(model or NoModel(), registry, presets['general'])


def run(loop, text):
    return loop.run([dict(role='user', content=text)], user_text=text, max_tokens=500, temperature=0)


def test_dedicated_natural_commands_save_and_delete_without_model(tmp_path):
    engine = create_engine('sqlite://')
    try:
        store = UserMemoryStore(tmp_path)
        loop = make_loop(engine, store)
        for text in ['以后优先主图b200中区', '我常坐LB2-M-030', '以后回答简短点']:
            result = run(loop, text)
            assert result.status == 'completed' and result.steps == 0 and not result.tool_runs
            assert '已记住' in result.content
        assert UserMemoryStore(tmp_path).list()['total'] == 3
        assert 'LB2-M-030' in run(loop, '查看我的记忆').content
        assert '已关闭' in run(loop, '关闭记忆').content
        assert not store.enabled()
        assert '已开启' in run(loop, '开启记忆').content
        assert '停止记忆' in run(loop, '别记我座位了').content
        assert store.list()['total'] == 1
    finally:
        engine.dispose()


@pytest.mark.parametrize('available', [True, False])
@pytest.mark.parametrize('text', ['查下我常坐的位置今晚19:00–23:00有没有空',
                                 '我常坐那里今天19-23有没空', 'B200中区老座位今晚19-23看看'])
def test_new_conversation_fuzzy_favorite_makes_one_fresh_read_without_write(tmp_path, available, text):
    store = UserMemoryStore(tmp_path)
    store.update('library', 'area', 'B200中区')
    store.update('library', 'seat', 'LB2-M-030')
    class Campus:
        def __init__(self): self.calls = []
        def call(self, operation, arguments, scope):
            self.calls.append((operation, dict(arguments)))
            assert operation == 'library_query' and arguments['action'] == 'availability'
            assert arguments['area'] == 'B200中区'
            assert arguments['date'] == '2026-12-21' and arguments['start_time'] == '19:00' and arguments['end_time'] == '23:00'
            item = dict(date=arguments['date'], start_time=arguments['start_time'], end_time=arguments['end_time'],
                seat='LB2-M-030', area='B200-中区（M）', available=available)
            return dict(status='ready', action='availability', verified=True, auth_verified=True,
                source='library_platform_api', complete_verified=True, has_more=False, items=[item], **{k: item[k] for k in ('date', 'start_time', 'end_time', 'area')})
    engine = create_engine('sqlite://')
    try:
        campus = Campus()
        result = run(make_loop(engine, UserMemoryStore(tmp_path), campus), text)
        assert result.status == 'completed' and len(campus.calls) == 1
        assert 'LB2-M-030' in result.content
        assert ('可预约' in result.content) if available else ('不可预约' in result.content)
        assert [item['tool_name'] for item in result.tool_runs] == ['campus_library_query']
        assert store.list()['total'] == 2
    finally:
        engine.dispose()


def test_personal_recall_is_read_only_and_profile_bound(tmp_path):
    engine = create_engine('sqlite://')
    try:
        store = UserMemoryStore(tmp_path, profile='work')
        store.update('study', 'course', '数据结构')
        registry = ReadOnlyToolRegistry(engine, user_memory=store)
        assert 'recall_user_memory' in registry.names
        result, metadata = registry._recall_user_memory(dict(query='复习', domain='study'))
        assert result['items'][0]['value'] == '数据结构'
        assert not result['current_facts_verified']
        assert 'recall_user_memory' not in ReadOnlyToolRegistry(engine).names
        with pytest.raises(Exception, match='参数字段无效'):
            registry._recall_user_memory(dict(query='复习', domain='study', value='test'))
    finally:
        engine.dispose()


def test_failed_memory_storage_does_not_hallucinate_saved_state(tmp_path):
    class BrokenStore:
        def list(self, **kwargs):
            raise OSError('disk unavailable')
    engine = create_engine('sqlite://')
    try:
        result = run(make_loop(engine, BrokenStore()), '查看我的记忆')
        assert result.status == 'failed' and '未完成' in result.content
        assert not result.tool_runs
    finally:
        engine.dispose()
