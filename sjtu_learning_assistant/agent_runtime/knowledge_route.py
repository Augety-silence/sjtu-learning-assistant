"""本轮课程检索证据状态；目录、综合页和原始 MD 分别记账。"""
from __future__ import annotations

from .tools import AgentToolError
from .knowledge_evidence import KnowledgeEvidence

SEARCH_FALLBACKS = frozenset({
    "wiki_pending", "wiki_failed", "wiki_stale", "wiki_unreadable",
    "wiki_catalog_unavailable", "wiki_topic_missing", "wiki_partial",
    "wiki_tool_unavailable",
})


class KnowledgeRoute:
    def __init__(self, available):
        self.available = set(available)
        self.enabled = "browse_knowledge_wiki" in self.available
        self.courses = {}
        self.catalogs = {}
        self.located = set()
        self.pages = {}
        self.page_ranges = {}
        self.topic_ranges = {}
        self.sources = {}
        self.reads = {}
        self.failures = {}
        self.engaged = False
        self.fallbacks = set()
        self.evidence = KnowledgeEvidence()

    def observe(self, name, args, result):
        if not self.enabled:
            return
        if result.get("error"):
            if name == "browse_knowledge_wiki" and result.get("category") == "knowledge_unavailable":
                scope = (args.get("term_id"), args.get("course_id"))
                if scope in self.catalogs:
                    self.catalogs[scope] = {**self.catalogs[scope], "needs_refresh": True}
            return
        if name == "list_courses":
            for item in result.get("items", []):
                self.courses[(item.get("term_id"), item.get("course_id"))] = item
        elif name == "browse_knowledge_wiki":
            if not args.get("page_id"):
                for item in result.get("items", []):
                    scope = (item.get("term_id"), item.get("course_id"))
                    if all(scope):
                        self.catalogs[scope] = item
                        if args.get("course_id") == scope[1] and args.get("term_id") == scope[0]:
                            self.located.add(scope)
            elif result.get("text", "").strip():
                self.engaged = True
                scope = (result.get("term_id"), result.get("course_id"))
                identity = result.get("id")
                previous = self.pages.get(identity, {})
                if previous.get("content_sha256") != result.get("content_sha256"):
                    self.page_ranges[identity] = []
                    self.topic_ranges[identity] = []
                    previous = {}
                known = {item["id"]: item for item in previous.get("topics", [])}
                known.update({item["id"]: item for item in result.get("topics", [])})
                self.pages[identity] = {**result, "topics": list(known.values())}
                begin = result.get("offset", 0)
                self.page_ranges.setdefault(identity, []).append((begin, begin + len(result["text"])))
                topic_begin = result.get("topic_offset", args.get("topic_offset", 0))
                self.topic_ranges.setdefault(identity, []).append((topic_begin, topic_begin + len(result.get("topics", []))))
                catalog = self.catalogs.get(scope, {})
                if result.get("id") != catalog.get("page_id"):
                    for identity in result.get("source_ids", []):
                        self.sources[identity] = (scope, result.get("source_sha256", {}).get(identity))
        elif name == "read_compiled_knowledge":
            self.engaged = True
            if result.get("read_status") == "ready" and result.get("text", "").strip():
                self.reads[result.get("id")] = result
                self.evidence.record(result)
        elif name == "search_compiled_knowledge" and args.get("query"):
            self.engaged = True
            reason = result.get("fallback_reason") or args.get("fallback_reason", "wiki_tool_unavailable")
            self.fallbacks.add(reason)
            for item in result.get("items", []):
                self.failures[item.get("id")] = reason
        elif name == "search_compiled_knowledge":
            scope = (args.get("term_id"), args.get("course_id"))
            reason = self.catalogs.get(scope, {}).get("fallback_reason")
            if reason:
                for item in result.get("items", []):
                    self.failures[item.get("id")] = reason

    def guard(self, name, args):
        if not self.enabled or name not in {"browse_knowledge_wiki", "read_compiled_knowledge", "search_compiled_knowledge"}:
            return
        if name == "browse_knowledge_wiki" and not args.get("page_id") and not args.get("course_id"):
            return  # 全局目录仅定位课程，不能作为正文证据。
        self.engaged = True
        scope = (args.get("term_id"), args.get("course_id"))
        if name == "read_compiled_knowledge":
            identity = args.get("document_id")
            if identity in self.sources:
                return
            candidates = [item for item in self.catalogs.values()
                          if any(doc.get("id") == identity for doc in item.get("documents", []))]
            if len(candidates) == 1 and candidates[0].get("fallback_reason") and (candidates[0].get("term_id"), candidates[0].get("course_id")) in self.located:
                self.fallbacks.add(candidates[0]["fallback_reason"])
                return
            # 已登记的降级搜索命中仍由正文读取工具重新解析当前文档。
            if identity in self.failures and self.failures[identity] in SEARCH_FALLBACKS:
                return
            raise AgentToolError("先定位学期和课程，读取 Wiki 地图及相关概念，再按概念 source_ids 核验 MD。", category="knowledge_route", retryable=True)
        if name == "browse_knowledge_wiki" and args.get("page_id"):
            identity = args["page_id"]
            if identity == "map" or isinstance(identity, str) and identity.startswith("topic:"):
                catalog = self.catalogs.get(scope)
                if not catalog or scope not in self.located:
                    raise AgentToolError("短引用必须先按 term_id、course_id 浏览该课程目录。", category="knowledge_route", retryable=True)
                candidates = list(catalog.get("topics", [])) + [t for page in self.pages.values()
                    if (page.get("term_id"), page.get("course_id")) == scope for t in page.get("topics", [])]
                identity = catalog.get("page_id") if identity == "map" else next((t["id"] for t in candidates if t.get("ref") == identity), None)
                if not identity:
                    raise AgentToolError("短引用不在本轮已读目录中；先读取 map 或继续概念目录分页。", category="knowledge_route", retryable=True)
            candidates = [(key, item) for key, item in self.catalogs.items()
                          if identity == item.get("page_id") or any(t.get("id") == identity for t in item.get("topics", []))
                          or any(identity == t.get("id") for page in self.pages.values()
                                 if (page.get("term_id"), page.get("course_id")) == key for t in page.get("topics", []))]
            if len(candidates) != 1:
                raise AgentToolError("先按 term_id 和 course_id 浏览当前 Wiki 目录；读取地图用 page_id=map，概念用目录返回的 topic:n ref。", category="knowledge_route", retryable=True)
            scope, catalog = candidates[0]
            if scope not in self.located:
                raise AgentToolError("先按准确 term_id、course_id 浏览该课程 Wiki 目录。", category="knowledge_route", retryable=True)
            if args.get("term_id") and args["term_id"] != scope[0] or args.get("course_id") and args["course_id"] != scope[1]:
                raise AgentToolError("Wiki 页面与所选学期课程不一致。", category="knowledge_route", retryable=True)
            if identity != catalog.get("page_id") and catalog.get("page_id") not in self.pages:
                raise AgentToolError("先读取课程 Wiki 地图正文，再选择相关概念。", category="knowledge_route", retryable=True)
            args.update(term_id=scope[0], course_id=scope[1])
            return
        if not all(scope) or "list_courses" in self.available and scope not in self.courses:
            raise AgentToolError("先用 list_courses 确认学期和课程，传入准确 term_id、course_id；同名跨学期不能混用。", category="knowledge_route", retryable=True)
        if name == "search_compiled_knowledge" and args.get("query"):
            catalog = self.catalogs.get(scope)
            if not catalog:
                raise AgentToolError("关键词降级前先按该学期课程浏览 Wiki。", category="knowledge_route", retryable=True)
            if catalog.get("needs_refresh"):
                raise AgentToolError("Wiki 页面读取失败；先按 term_id、course_id 重新浏览目录，确认当前降级原因。", category="knowledge_route", retryable=True)
            reason = catalog.get("fallback_reason")
            requested = args.get("fallback_reason")
            if not reason and requested in {"wiki_topic_missing", "wiki_partial"}:
                page = self.pages.get(catalog.get("page_id"), {})
                if page and self.map_complete(catalog.get("page_id")) and (requested != "wiki_partial" or catalog.get("status") == "partial"):
                    reason = requested
            if not reason:
                raise AgentToolError("当前 Wiki 可用，先读取地图及相关概念；确无相关主题时传 fallback_reason=wiki_topic_missing。", category="knowledge_route", retryable=True)
            args["fallback_reason"] = reason

    def map_complete(self, identity):
        """末页读取成功不代表读过前页；正文和概念目录均须无间隙覆盖。"""
        page = self.pages.get(identity, {})
        def covered(ranges, total):
            if type(total) is not int:
                return False
            end = 0
            for begin, stop in sorted(ranges):
                if begin > end:
                    return False
                end = max(end, stop)
            return end >= total
        return (covered(self.page_ranges.get(identity, []), page.get("total_chars"))
                and covered(self.topic_ranges.get(identity, []), page.get("total_topics", len(page.get("topics", [])))))

    def missing(self):
        if not self.enabled or not self.engaged:
            return ""
        if "read_compiled_knowledge" not in self.available:
            return "当前助手没有原始 MD 读取权限，不能以 Wiki 目录或综合页声称已核验；请启用课程正文读取工具。"
        if not self.reads:
            return "本轮尚未读取原始 MD 正文，不能以 Wiki 综合页或目录声称查证。"
        if self.evidence.invalid:
            return "同一来源的原 MD 分页内容或指纹不一致，不能拼接为已核验的证据。"
        for identity, (scope, expected) in self.sources.items():
            read = self.reads.get(identity)
            if not read:
                return "概念引用的部分 source_ids 尚未读取原始 MD；请核验后仅依据实际读到的段落回答。"
            if expected and read.get("content_sha256") != expected:
                return "Wiki 来源与本轮 MD 指纹不一致，来源已变化；不能使用旧 Wiki 的综合结论。"
            if read.get("term_id") and (read.get("term_id"), read.get("course_id")) != scope:
                return "本轮原始 MD 与 Wiki 学期课程不一致，不能拼接作答。"
        return ""

    def ambiguity(self, question):
        named = [item for item in self.courses.values() if item.get("name") and item["name"].casefold() in question.casefold()]
        terms = [item for item in named if item.get("term") and item["term"] in question or item.get("term_id") and item["term_id"] in question]
        named = terms or named
        for name in {item["name"] for item in named}:
            matches = [item for item in named if item["name"] == name]
            if len(matches) > 1:
                return "课程“" + name + "”有多个学期，请指定：" + "、".join(item.get("term") or item["term_id"] for item in matches) + "。本轮尚未读取跨学期正文。"
        return ""

    def citations(self):
        return self.evidence.citations()

    def complete_for_answer(self):
        if not self.enabled or not self.engaged or not self.sources or self.missing():
            return False
        scopes = {scope for scope, _ in self.sources.values()}
        for scope in scopes:
            catalog = self.catalogs.get(scope, {})
            page = self.pages.get(catalog.get('page_id'), {})
            identities = set(page.get('source_ids', ()))
            if (not identities or not self.map_complete(page.get('id')) or not identities <= self.sources.keys()
                    or not all(self.evidence.complete(identity) for identity in identities)):
                return False
        return True
