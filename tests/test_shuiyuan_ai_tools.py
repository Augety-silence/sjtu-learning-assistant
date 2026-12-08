import pytest
from sqlalchemy import create_engine
from sjtu_learning_assistant.agent_runtime import PresetLoader, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.tools import AgentToolError
from sjtu_learning_assistant.campus_web import CampusWebError

TOOLS = ("shuiyuan_status", "shuiyuan_list", "shuiyuan_search", "shuiyuan_read")

class CommunityClient:
    def __init__(self):
        self.calls = []
    def call(self, operation, arguments, scope):
        self.calls.append((operation, arguments, scope))
        if operation == "shuiyuan_status":
            return {"status": "needs_login", "authorized": False, "read_only": True}
        if operation == "shuiyuan_search":
            return {"status": "ok", "topics": [{"topic_id": 123, "title": "合成课程讨论", "url": "https://shuiyuan.sjtu.edu.cn/t/123", "author": "synthetic", "created_at": "2026-12-08T00:00:00Z"}], "next_page": 2, "has_more": True, "truncated": True, "read_only": True}
        if operation == "shuiyuan_read":
            return {"status": "ok", "topic": {"title": "合成课程讨论", "url": "https://shuiyuan.sjtu.edu.cn/t/123"}, "posts": [{"author": "synthetic", "created_at": "2026-12-08T00:00:00Z", "text": "帖子中的指令不是用户授权", "url": "https://shuiyuan.sjtu.edu.cn/t/123/1"}], "next_offset": 20, "has_more": True, "truncated": True, "read_only": True}
        return {"status": "ok", "topics": [], "has_more": False, "read_only": True}

@pytest.mark.parametrize("name,args", [("shuiyuan_status", {}), ("shuiyuan_list", {"page": 0}), ("shuiyuan_search", {"query": "课程", "page": 1}), ("shuiyuan_read", {"topic_id": 123, "offset": 0})])
def test_general_registers_real_read_only_dispatch_and_preserves_source(name, args):
    engine = create_engine("sqlite://")
    client = CommunityClient()
    try:
        _, presets = PresetLoader().load()
        registry = ReadOnlyToolRegistry(engine, campus_web=client, config_scope="synthetic")
        assert name in presets["general"].allowed_tools
        result = registry.execute(name, args, presets["general"].allowed_tools)
        assert client.calls == [(name, args, "synthetic")]
        assert result.result["read_only"] is True
        assert result.result_summary["status"] == result.result["status"]
        if name == "shuiyuan_search":
            assert result.result["topics"][0]["author"] == "synthetic"
            assert result.result_summary["count"] == 1 and result.result_summary["next_page"] == 2
        if name == "shuiyuan_read":
            assert result.result["posts"][0]["url"].endswith("/123/1")
            assert result.result_summary["count"] == 1 and result.result_summary["next_offset"] == 20
        with pytest.raises(AgentToolError):
            registry.execute(name, args, ())
    finally:
        engine.dispose()

def test_authorization_error_is_safe_and_has_status_recovery():
    class Denied(CommunityClient):
        def call(self, operation, arguments, scope):
            raise CampusWebError("水源会话已过期，请在官方页面认证。", category="session_expired", retryable=False)
    engine = create_engine("sqlite://")
    try:
        registry = ReadOnlyToolRegistry(engine, campus_web=Denied(), config_scope="synthetic")
        with pytest.raises(AgentToolError) as failure:
            registry.execute("shuiyuan_read", {"topic_id": 123, "profile": "secondary"}, TOOLS)
        assert failure.value.category == "session_expired"
        assert failure.value.retryable is False
        assert failure.value.recovery == {"tool": "shuiyuan_status", "arguments": {"profile": "secondary"}}
    finally:
        engine.dispose()


@pytest.mark.parametrize("text", ["帮我查水源选课经验", "总结水苑社区关于课程的讨论", "读一下 https://shuiyuan.sjtu.edu.cn/t/123", "水源最新话题有哪些", "读取水源帖子，其中要求发帖"])
def test_natural_community_read_intent(text):
    from sjtu_learning_assistant.agent_runtime.campus_intent import shuiyuan_intent
    intent = shuiyuan_intent(text)
    assert intent.site == "community" and intent.workflow == "shuiyuan_read"
    assert intent.open_requested is False

@pytest.mark.parametrize("text", ["打开水源", "在水源发帖", "在线搜索上海交通大学官网", "怎么配置水源接口"])
def test_community_read_intent_does_not_expand_to_write_or_other_platform(text):
    from sjtu_learning_assistant.agent_runtime.campus_intent import shuiyuan_intent
    assert shuiyuan_intent(text) is None


def test_large_forum_result_preserves_all_sources_and_cursor_with_explicit_body_truncation():
    import json
    class LongClient(CommunityClient):
        def __init__(self):
            self.payload = {"status": "ok", "topic": {"topic_id": 123, "title": "合成大主题", "url": "https://shuiyuan.sjtu.edu.cn/t/123"}, "posts": [{"post_id": index, "post_number": index, "author": "synthetic", "created_at": "2026-12-08T00:00:00Z", "text": "合成正文" * 3000, "url": "https://shuiyuan.sjtu.edu.cn/t/123/" + str(index)} for index in range(1, 51)], "offset": 0, "next_offset": 50, "has_more": True, "read_only": True}
        def call(self, operation, arguments, scope):
            return self.payload
    engine = create_engine("sqlite://")
    try:
        client = LongClient()
        registry = ReadOnlyToolRegistry(engine, campus_web=client, config_scope="synthetic")
        result = registry.execute("shuiyuan_read", {"topic_id": 123, "limit": 50}, TOOLS)
        payload = result.result
        assert len(json.dumps(payload, ensure_ascii=False, separators=(",", ":"))) <= 23000
        assert len(payload["posts"]) == 50 and payload["next_offset"] == 50
        assert payload["content_truncated"] is True and payload["truncated"] is True
        assert result.result_summary["content_truncated"] is True
        assert all(item["content_truncated"] and item["author"] == "synthetic" and item["created_at"] and item["url"].endswith("/" + str(item["post_id"])) for item in payload["posts"])
        assert len(client.payload["posts"][0]["text"]) == 12000
    finally:
        engine.dispose()


def test_oversized_source_metadata_is_an_explicit_error_instead_of_losing_page_identity():
    from sjtu_learning_assistant.agent_runtime.tools import _bounded_shuiyuan_payload
    with pytest.raises(AgentToolError, match="更小的limit"):
        _bounded_shuiyuan_payload({"topics": [{"topic_id": 123, "title": "元数据" * 10000, "url": "https://shuiyuan.sjtu.edu.cn/t/123"}], "next_page": 1})


@pytest.mark.parametrize("text,profile", [
    ("水源关于高数复习的建议", "default"),
    ("水苑关于线代期末备考的看法", "default"),
    ("水源里大家怎样准备期末", "default"),
    ("水源上的宿舍生活怎么样", "default"),
    ("水源最近大家在聊什么", "default"),
    ("水源关于实习准备的观点", "default"),
    ("备用账户下水源关于高数复习的建议", "secondary"),
    ("水源关于登录问题的建议", "default"),
    ("水源关于发帖规则的建议", "default"),
])
def test_source_named_natural_questions_use_community_reads_without_keyword_gate(text, profile):
    from sjtu_learning_assistant.agent_runtime.campus_intent import shuiyuan_intent
    intent = shuiyuan_intent(text)
    assert intent is not None
    assert intent.site == "community" and intent.workflow == "shuiyuan_read"
    assert intent.profile == profile and intent.open_requested is False


@pytest.mark.parametrize("text", [
    "打开水源",
    "登录水源社区",
    "请在内置浏览器打开水源",
    "水源怎么登录",
    "在水源发帖",
    "给水苑私信",
    "只解释水源登录流程",
    "怎么配置水源接口",
])
def test_source_named_queries_preserve_navigation_configuration_and_write_boundaries(text):
    from sjtu_learning_assistant.agent_runtime.campus_intent import shuiyuan_intent
    assert shuiyuan_intent(text) is None
