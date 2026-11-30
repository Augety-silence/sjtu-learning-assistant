"""应用功能问答使用随包指南，保持课程、账户和外部服务隔离。"""
import json
from pathlib import Path
import unittest

from sqlalchemy import create_engine

from sjtu_learning_assistant import __version__
from sjtu_learning_assistant.app_guide import get_app_guide, is_app_guide_question, GUIDE_ITEMS
from sjtu_learning_assistant.agent_runtime import AgentLoop, AgentToolError, PresetLoader, ReadOnlyToolRegistry


class Client:
    def __init__(self):
        self.requests = []

    def chat_completion(self, messages, **kwargs):
        self.requests.append((messages, kwargs))
        return {"content": "打开设置 → 通用 → 发送快捷键。", "finish_reason": "stop", "tool_calls": []}


class AppGuideTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.registry = ReadOnlyToolRegistry(self.engine)
        _, self.presets = PresetLoader().load()

    def tearDown(self):
        self.engine.dispose()

    def test_all_source_modules_exist_and_tree_matches_version(self):
        root = Path(__file__).resolve().parents[1]
        guide = get_app_guide()
        self.assertEqual(__version__, guide["version"])
        self.assertEqual(len(GUIDE_ITEMS), len(guide["tree"]))
        self.assertEqual(len(GUIDE_ITEMS), len({row["id"] for row in GUIDE_ITEMS}))
        for row in GUIDE_ITEMS:
            self.assertTrue(row["steps"])
            self.assertTrue(row["limits"])
            for module in row["modules"]:
                self.assertTrue((root / module).is_file(), module)

    def test_search_real_entries_and_return_independent_data(self):
        for query, identity in (("发送快捷键在哪", "settings"), ("怎么配置 Tavily", "mcp"),
                                ("Word PPT 怎么输出", "office-output"), ("PDF 搜索正文标注", "materials"),
                                ("项目架构", "architecture"), ("作业提交在哪", "study-navigation"),
                                ("语音输入在哪", "speech")):
            with self.subTest(query=query):
                guide = get_app_guide(query)
                self.assertIn(identity, {row["id"] for row in guide["items"]})
                self.assertLess(len(json.dumps(guide, ensure_ascii=False)), 11000)
        first = get_app_guide(section_id="settings")
        first["items"][0]["steps"].clear()
        self.assertTrue(get_app_guide(section_id="settings")["items"][0]["steps"])
        self.assertEqual([], get_app_guide("不存在的功能 xyzzy")["items"])

    def test_help_routing_does_not_override_course_web_or_actions(self):
        for question in ("发送快捷键在哪", "怎么配置联网搜索 Tavily", "Word/PPT怎么输出", "应用整体架构是什么", "怎么预览PDF", "字幕搜索入口在哪", "作业提交在哪", "消息筛选在哪"):
            self.assertTrue(is_app_guide_question(question), question)
        for question in ("今晚20:30创建日程", "将报告写入工作区", "在线搜索 Tavily 官网文档", "单纯形方法怎么用", "读取建模与优化课程文件", "魏煊是谁"):
            self.assertFalse(is_app_guide_question(question), question)

    def test_registry_validates_and_both_agents_can_read_without_database(self):
        for identity in ("general", "knowledge"):
            selected = self.presets[identity]
            execution = self.registry.execute("get_app_guide", {"section_id": "mcp"}, selected.allowed_tools)
            self.assertEqual("mcp", execution.result["items"][0]["id"])
        for raw in ({"section_id": "../outside"}, {"query": "x" * 501}, {"query": 2}, {"path": "/etc/passwd"}):
            with self.assertRaises(AgentToolError):
                self.registry.execute("get_app_guide", raw, ("get_app_guide",))
        with self.assertRaises(AgentToolError):
            self.registry.execute("get_app_guide", {}, ())

    def test_full_turn_only_prefetches_app_guide_and_exposes_help_tool(self):
        for identity in ("general", "knowledge"):
            for question in ("发送快捷键在哪", "怎么配置联网搜索 Tavily", "Word/PPT怎么输出", "课程知识库文件怎么预览", "模型配置在哪", "如何配置模型", "语音输入在哪"):
                with self.subTest(agent=identity, question=question):
                    client = Client()
                    loop = AgentLoop(client, self.registry, self.presets[identity])
                    result = loop.run([{"role": "user", "content": question}], user_text=question, max_tokens=500, temperature=0)
                    self.assertEqual("completed", result.status)
                    requests = client.requests
                    self.assertEqual(1, len(requests))
                    messages, kwargs = requests[0]
                    self.assertIn("bundled_app_guide", messages[0]["content"])
                    self.assertLessEqual(len(messages[0]["content"]), 14000)
                    self.assertEqual(["get_app_guide"], [d["function"]["name"] for d in kwargs["tools"]])
                    self.assertEqual(["get_app_guide"], [run["tool_name"] for run in result.tool_runs])


if __name__ == "__main__":
    unittest.main()
