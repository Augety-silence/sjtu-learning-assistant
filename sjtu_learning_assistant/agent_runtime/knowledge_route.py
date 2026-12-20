"""本轮课程检索证据状态；目录、综合页和原始 MD 分别记账。"""
from __future__ import annotations

import hashlib
import re

from .tools import AgentToolError
from .knowledge_evidence import KnowledgeEvidence

SEARCH_FALLBACKS = frozenset({
    "wiki_pending", "wiki_failed", "wiki_stale", "wiki_unreadable",
    "wiki_catalog_unavailable", "wiki_topic_missing", "wiki_partial",
    "wiki_tool_unavailable",
})

EXAM_QUESTION = re.compile(r'考不考|会不会考|(?:会|要|必)考|考[吗嘛么]|考试|考点|考核范围|不考')


def course_query_hint(question):
    """只使用用户明确写在主题前的课程名，不猜测或替换课程名称。"""
    match = re.match(r'^\s*([^\s:：，,。？！?!]{2,32})\s+\S', question)
    if (EXAM_QUESTION.search(question) and match
            and match[1] not in {'请问', '帮我', '这个', '这些', '这门', '今天', '明天', '看看'}):
        return match[1]
    return ''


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
        self.targeted_sources = set()
        self.targeted_maps = {}
        self.target_question = ''
        self.course_queries = {}
        self.raw_sections = {}

    def bind_target(self, question):
        self.target_question = question
        self.engaged = True

    def matches_target(self, result):
        if not self.target_question:
            return True
        scope = (result.get('term_id'), result.get('course_id'))
        course = self.courses.get(scope, self.catalogs.get(scope, {}))
        name = (result.get('course_name') or result.get('course') or course.get('name')
                or course.get('course_name') or course.get('course'))
        if not isinstance(name, str) or not name:
            return False
        aliases = [name, re.split(r'与|和|[（(]', name, maxsplit=1)[0]]
        return (any(len(alias) >= 2 and alias.casefold() in self.target_question.casefold() for alias in aliases)
                or any(query.casefold() in self.target_question.casefold() and query.casefold() in name.casefold()
                       for query in self.course_queries.get(scope, ()) if len(query) >= 2))

    def query_terms(self, question):
        text = question.casefold()
        for course in self.courses.values():
            for key in ('name', 'term'):
                if course.get(key):
                    text = text.replace(course[key].casefold(), ' ')
        text = EXAM_QUESTION.sub(' ', text)
        text = re.sub(r'是什么|怎么|如何|为什么|解释|证明|推导|例子|比较|计算|总结|归纳|关系|课程|请问|是否', ' ', text)
        return [word for word in re.split(r'[\s:：，,。？！?!；;]+', text) if len(word) >= 2]

    def map_sources(self, page, question, limit=2):
        """只选择当前准确课程地图中明确引用的相关来源。"""
        scope = (page.get('term_id'), page.get('course_id'))
        catalog = self.catalogs.get(scope, {})
        if (scope not in self.located or page.get('id') != catalog.get('page_id')
                or page.get('status') not in {'completed', 'partial'}
                or not re.fullmatch(r'[a-f0-9]{64}', str(page.get('content_sha256', '')))):
            return []
        terms = self.query_terms(question)
        if not terms:
            return []
        allowed = set(page.get('source_ids', []))
        selected = []
        for line in re.split(r'[\n。！？]', page.get('text', '')):
            previous = 0
            for match in re.finditer(r'\[source:([a-f0-9]{32})\]', line):
                phrase, identity = line[previous:match.start()].casefold(), match[1]
                previous = match.end()
                expected = page.get('source_sha256', {}).get(identity)
                if (identity in allowed and re.fullmatch(r'[a-f0-9]{64}', str(expected or ''))
                        and any(term in phrase for term in terms) and identity not in selected):
                    selected.append(identity)
                    if len(selected) >= limit:
                        return selected
        return selected

    def admit_map_sources(self, page, question, limit=2):
        """地图只定位来源；必须读取已经提供给模型的地图和绑定指纹的原始 MD。"""
        if self.pages.get(page.get('id'), {}).get('content_sha256') != page.get('content_sha256'):
            return []
        selected = self.map_sources(page, question, limit)
        scope = (page['term_id'], page['course_id'])
        for identity in selected:
            self.sources[identity] = (scope, page['source_sha256'][identity])
            self.targeted_sources.add(identity)
        self.targeted_maps.setdefault(page['id'], set()).update(selected)
        return selected

    def relevant_topics(self, page, question, limit=2):
        scope = (page.get('term_id'), page.get('course_id'))
        known = {item['id']: item for item in self.catalogs.get(scope, {}).get('topics', [])}
        known.update({item['id']: {**known.get(item['id'], {}), **item} for item in page.get('topics', [])})
        terms = self.query_terms(question)
        result = []
        for item in known.values():
            names = [item.get('title', ''), *item.get('aliases', [])]
            if any(term in name.casefold() or name and name.casefold() in question.casefold()
                   for term in terms for name in names):
                result.append(item)
        return result[:limit]

    def ground_exam_answer(self, content, question):
        if not EXAM_QUESTION.search(question) or not self.reads:
            return content
        original = '\n'.join(segment[1] for identity in self.evidence.documents
                             if identity in self.reads and self.evidence.complete(identity)
                             for segment in self.evidence.segments(identity))
        course = course_query_hint(question)
        terms = [term for term in self.query_terms(question) if term != course]
        claim = re.compile(r'不会考|不要考|必考|不考|(?:会|要)考|(?:一定|肯定).{0,8}考')
        uncertain = re.compile(r'不能|无法|未能|尚未|没(?:有|法)|不(?:能|确定|清楚|知道|一定|代表)|'
                               r'未(?:明确|说明|查到)|是否|会不会|能否|未必|可能|不保证|并非|不是|难以')
        def assertions(text):
            for match in claim.finditer(text):
                # “不能确认是否会考”“未必考”等并非肯定断言。
                before = text[max(0, match.start()-18):match.start()]
                after = text[match.end():match.end()+18]
                if (uncertain.search(before) or re.search(r'(?:不|未|非)$', before) or re.match(r'[吗嘛么?？]', after)
                        or re.match(r'.{0,4}(?:不代表|不等于|无法确认|不能确认)', after)):
                    continue
                yield 'negative' if match[0].startswith('不') else 'positive'
        # 必须是本轮完整原文对目标主题的明确说明；一般考试安排不构成证据。
        supported = set()
        for clause in re.split(r'[。！？!?；;\n，,]', original):
            if terms and any(term.casefold() in clause.casefold() for term in terms):
                supported.update(assertions(clause))
        pieces = re.split(r'(?<=[。！？!?；;\n，,])', content)
        kept = [piece for piece in pieces if not any(kind not in supported for kind in assertions(piece))]
        if len(kept) != len(pieces):
            # 仅删除未经证实的考试断言，保留模型对已读概念和习题的说明。
            content = ''.join(kept).strip().rstrip('，,；;')
            if content and content[-1] not in '。！？!?':
                content += '。'
        note = '本轮已读原始资料不足以确认这个知识点是否会考，仍需核对老师明确的考试范围说明。'
        if not content:
            return note
        if supported:
            return content
        return content if '考试范围' in content else content.rstrip() + '\n\n' + note

    def observe(self, name, args, result):
        if not self.enabled and not self.target_question:
            return
        if result.get("error"):
            if name == "browse_knowledge_wiki" and result.get("category") == "knowledge_unavailable":
                scope = (args.get("term_id"), args.get("course_id"))
                if scope in self.catalogs:
                    self.catalogs[scope] = {**self.catalogs[scope], "needs_refresh": True}
            return
        if name == "list_courses":
            for item in result.get("items", []):
                scope = (item.get("term_id"), item.get("course_id"))
                self.courses[scope] = item
                if isinstance(args.get('query'), str) and args['query'].strip():
                    self.course_queries.setdefault(scope, set()).add(args['query'].strip())
        elif name == "browse_knowledge_wiki":
            if not args.get("page_id"):
                for item in result.get("items", []):
                    scope = (item.get("term_id"), item.get("course_id"))
                    if self.target_question and not self.matches_target(item):
                        continue
                    if all(scope):
                        self.catalogs[scope] = item
                        if args.get("course_id") == scope[1] and args.get("term_id") == scope[0]:
                            self.located.add(scope)
            elif result.get("text", "").strip():
                if not self.matches_target(result):
                    return
                self.engaged = True
                scope = (result.get("term_id"), result.get("course_id"))
                identity = result.get("id")
                previous = self.pages.get(identity, {})
                if previous.get("content_sha256") != result.get("content_sha256"):
                    for source_id in self.targeted_maps.pop(identity, set()):
                        self.targeted_sources.discard(source_id)
                        self.sources.pop(source_id, None)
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
                known_topics = [*catalog.get('topics', []), *self.pages.get(catalog.get('page_id'), {}).get('topics', [])]
                if (scope in self.located and result.get("id") != catalog.get("page_id")
                        and any(topic.get('id') == result.get('id') for topic in known_topics)):
                    for identity in result.get("source_ids", []):
                        self.sources[identity] = (scope, result.get("source_sha256", {}).get(identity))
        elif name == "read_compiled_knowledge":
            if not self.matches_target(result):
                return
            self.engaged = True
            if result.get("read_status") == "ready" and result.get("text", "").strip():
                self.reads[result.get("id")] = result
                self.evidence.record(result)
        elif name == 'read_course_file_text' and self.target_question:
            if result.get('status') != 'ready' or not result.get('text', '').strip() or not self.matches_target(result):
                return
            text = result['text']
            identity = 'course-file:' + str(result.get('source_id')) + ':' + str(result.get('start_page'))
            complete = result.get('start_page') == 1 and result.get('next_page') is None and not any(
                result.get(key) for key in ('page_text_clipped', 'document_truncated', 'context_truncated'))
            section = f"原课程文件第 {result.get('start_page')}–{result.get('end_page')} 页（本轮已读）"
            original = dict(id=identity, text=text, offset=0, total_chars=len(text) + (0 if complete else 1),
                content_sha256=hashlib.sha256(text.encode()).hexdigest(), course_name=result.get('course'),
                citation='原课程文件/' + str(result.get('name') or result.get('source_id')), section=section)
            self.reads[identity] = original
            self.raw_sections[identity] = section
            self.evidence.record(original)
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
        if self.target_question and name in {'browse_knowledge_wiki', 'search_compiled_knowledge'} and args.get('course_id'):
            scope = (args.get('term_id'), args.get('course_id'))
            known = self.courses.get(scope, self.catalogs.get(scope))
            if known and not self.matches_target(dict(term_id=scope[0], course_id=scope[1])):
                raise AgentToolError('所选课程不属于最新问题；请重新定位当前课程并读取其原始正文。', category='knowledge_route', retryable=True)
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
        if self.target_question and not self.reads:
            return '本轮尚未读取原始 MD 或课程文件正文，未核实最新问题对应课程；旧课程、目录或历史助手回答不能代替当前来源。'
        if (not self.enabled and not self.target_question) or not self.engaged:
            return ""
        if "read_compiled_knowledge" not in self.available and not (self.target_question and 'read_course_file_text' in self.available):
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
        return [dict(item, section=self.raw_sections[item['id']]) if item['id'] in self.raw_sections else item
                for item in self.evidence.citations()]

    def complete_for_answer(self):
        if not self.enabled or not self.engaged or not self.sources or self.missing():
            return False
        if self.targeted_sources:
            return all(self.evidence.complete(identity) for identity in self.sources)
        scopes = {scope for scope, _ in self.sources.values()}
        for scope in scopes:
            catalog = self.catalogs.get(scope, {})
            page = self.pages.get(catalog.get('page_id'), {})
            identities = set(page.get('source_ids', ()))
            if (not identities or not self.map_complete(page.get('id')) or not identities <= self.sources.keys()
                    or not all(self.evidence.complete(identity) for identity in identities)):
                return False
        return True
