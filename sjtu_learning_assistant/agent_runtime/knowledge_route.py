"""本轮课程检索证据状态；目录、综合页和原始 MD 分别记账。"""
from __future__ import annotations

import hashlib
import re
from difflib import SequenceMatcher

from .tools import AgentToolError
from .knowledge_evidence import KnowledgeEvidence

SEARCH_FALLBACKS = frozenset({
    "wiki_pending", "wiki_failed", "wiki_stale", "wiki_unreadable",
    "wiki_catalog_unavailable", "wiki_topic_missing", "wiki_partial",
    "wiki_tool_unavailable",
})

EXAM_QUESTION = re.compile(r'考不考|会不会考|(?:会|要|必)考|考[吗嘛么]|考试|考点|考核范围|不考')
PROJECT_QUESTION = re.compile(r'大作业|课程项目|小组项目|(?<![A-Za-z])projects?(?![A-Za-z])', re.I)


def explicit_md_requested(question):
    """明确课程 Markdown 原文请求；不把普通公众、预约或日历问题拉入正文路由。"""
    return bool(isinstance(question, str) and (
        re.search(r'\.(?:pptx?|pdf|docx?)\.md(?![\w.])', question, re.I)
        or re.search(r'\.md(?![\w.])', question, re.I)
        and re.search(r'资料|课件|讲义|课程|知识库|markdown', question, re.I)
        or re.search(r'(?:资料|课件|讲义|课程|知识库).{0,20}markdown|markdown.{0,20}(?:资料|课件|讲义|课程|知识库)', question, re.I)))


def explicit_md_filename(question):
    """只提取用户原样写出的唯一 Markdown 文件名，不猜测课程或主题。"""
    if not explicit_md_requested(question):
        return ''
    quoted = list(re.finditer(r'[「“"\']([^」”"\'\n]{1,255}\.md)[」”"\']', question, re.I))
    unquoted = question
    for match in reversed(quoted):
        unquoted = unquoted[:match.start()] + ' ' * (match.end() - match.start()) + unquoted[match.end():]
    plain = re.findall(r'(?<![A-Za-z]:)(?<![\w./\\])([^\s/\\，,。；;！？!?：:「」“”"\']{1,255}\.md)(?![\w.])', unquoted, re.I)
    filenames = {match[1] for match in quoted} | set(plain)
    if len(filenames) != 1:
        return ''
    filename = filenames.pop()
    return filename if 3 < len(filename) <= 255 and not any(ord(c) < 32 for c in filename) and not any(c in filename for c in '/\\:') else ''


def study_plan_requested(question):
    """纯复习安排与原文查证分开；同时要求核实考点时仍走正文证据流程。"""
    if not isinstance(question, str):
        return False
    planning = re.search(r'复习计划|备考计划|学习计划|复习(?:日程|安排|时间表)'
                         r'|(?:规划|制定|安排|生成|设计).{0,16}(?:复习|备考)', question)
    return bool(planning and not re.search(r'考不考|会不会考|考[吗嘛么]|考试范围|考核范围'
                                          r'|(?:核实|确认|查证|课件|资料|原文).{0,12}(?:必考|不考|会考|考点|考试重点)'
                                          r'|(?:解释|核实|查证|讲解|证明|推导).{0,16}(?:定义|含义|原理|实现|性质|区别|复杂度)'
                                          r'|(?:什么是|怎么实现|如何实现|为什么|怎么证明)', question))


def course_query_hint(question):
    """只使用用户明确写在主题前的课程名，不猜测或替换课程名称。"""
    project = re.match(r'^\s*(.{2,32}?)的\s*(?:group\s*)?projects?(?![A-Za-z])', question, re.I)
    if project:
        return project[1].strip()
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
        self.planning_question = ''
        self.course_queries = {}
        self.raw_sections = {}
        self.file_catalog = {}
        self.raw_pages = {}
        self.observed_course_names = set()
        self.failed_file_sources = set()
        self.project_message_search = False
        self.message_candidates = {}
        self.message_reads = {}
        self.message_attempts = set()
        self.file_catalog_scopes = set()
        self.md_filename_result = None
        self.md_filename_query = ''
        self.md_filename_candidates = {}
        self.md_course_queries = set()
        self.profile_reads = {}

    def bind_target(self, question):
        self.target_question = question
        self.engaged = True

    def bind_planning(self, question):
        self.planning_question = question if study_plan_requested(question) else ''

    def next_explicit_md_call(self):
        """文件名目录只定位唯一课程；正文仍经实际 Wiki 地图和指纹准入。"""
        filename = explicit_md_filename(self.target_question)
        if not filename or not self.enabled or 'search_compiled_knowledge' not in self.available:
            return None
        if self.md_filename_result is None or self.md_filename_query != filename:
            return 'search_compiled_knowledge', dict(filename=filename, offset=0, limit=20)
        result = self.md_filename_result
        items = result.get('items')
        if (result.get('error') or result.get('issues') or result.get('truncated')
                or result.get('context_truncated') or result.get('next_offset') is not None
                or result.get('search_scope') != 'markdown_filename' or result.get('filename') != filename
                or type(items) is not list or not items or type(result.get('count')) is not int
                or result['count'] != len(items)):
            return None
        if any(not isinstance(item, dict) or item.get('match_kind') != 'filename'
               or not re.fullmatch(r'[a-f0-9]{32}', str(item.get('id', '')))
               or not isinstance(item.get('source_id'), str) or not item['source_id']
               or str(item.get('title', '')).casefold() != filename.casefold()
               or not all(isinstance(item.get(key), str) and item[key] for key in ('term_id', 'course_id'))
               for item in items):
            return None
        scopes = {(item['term_id'], item['course_id']) for item in items}
        if len(scopes) != 1:
            return None
        scope = scopes.pop()
        from sjtu_learning_assistant.course_scope import validate_scope
        try:
            validate_scope(scope[0], [scope[1]])
        except ValueError:
            return None
        explicit_terms = set(re.findall(r'(?<![\w])(?:term:[A-Za-z0-9_-]{1,128}|legacy:[a-f0-9]{24})(?![\w-])',
                                        self.target_question))
        named_terms = {key[0] for key, course in self.courses.items()
                       if course.get('term') and course['term'] in self.target_question}
        if any(terms and terms != {scope[0]} for terms in (explicit_terms, named_terms)):
            return None
        self.md_filename_candidates = {scope: {item['id'] for item in items}}
        if scope not in self.courses:
            names = {item.get('course_name') for item in items} - {None, ''}
            if len(names) != 1 or 'list_courses' not in self.available:
                return None
            name = names.pop()
            if not isinstance(name, str) or (scope[0], name) in self.md_course_queries:
                return None
            return 'list_courses', dict(term_id=scope[0], query=name, limit=50)
        if scope not in self.located:
            return 'browse_knowledge_wiki', dict(term_id=scope[0], course_id=scope[1])
        return None

    def project_question(self):
        return bool(PROJECT_QUESTION.search(self.target_question))

    def next_project_catalog(self):
        if not self.target_question or not self.project_question() or self.project_reads():
            return None
        matching = [course for course in self.courses.values() if self.matches_target(course)]
        if len(matching) != 1 or 'read_course_file_text' not in self.available:
            return None
        course = matching[0]['course_id']
        if str(course) in self.file_catalog_scopes:
            return None
        if 'list_course_files' in self.available:
            return 'list_course_files', dict(course_id=course, limit=50)
        if 'search_course_files' in self.available:
            title = re.search(r'(?:group\s+)?projects?(?![A-Za-z])', self.target_question, re.I)
            return 'search_course_files', dict(course_id=course, query=title[0] if title else '项目', limit=50)
        return None

    def file_score(self, item):
        name = str(item.get('name') or item.get('title') or item.get('citation') or '')
        stem = re.sub(r'\.(?:pptx?|pdf|docx?|md|txt)$', '', name, flags=re.I).strip()
        stem = re.sub(r'[+\s]+', ' ', stem)
        if len(stem) >= 3 and stem.casefold() in self.target_question.casefold():
            return 3
        if re.search(r'课程介绍|课程简介|教学大纲|syllabus|course\s+intro|项目案例|项目示例', name, re.I):
            return 0
        return 1 if re.search(r'project|课程项目|课程设计|期末项目|小组项目|大作业|项目', name, re.I) else 0

    def preferred_files(self):
        candidates = [item for item in self.file_catalog.values() if self.matches_target(item) and self.file_score(item)]
        maximum = max((self.file_score(item) for item in candidates), default=0)
        return [item for item in candidates if self.file_score(item) == maximum]

    def project_reads(self):
        if not self.project_question():
            return set()
        preferred = self.preferred_files()
        selected = {str(item['source_id']) for item in preferred}
        return {identity for identity, item in self.reads.items() if self.file_score(item)
                and (not selected or str(item.get('source_id') or item.get('course_file_source_id')) in selected
                     or not identity.startswith('course-file:'))}

    def next_project_read(self):
        if not self.project_question() or any(self.evidence.complete(identity) for identity in self.project_reads()):
            return None
        candidates = self.preferred_files()
        titles = {re.sub(r'[+\s]+', ' ', str(item.get('name') or item.get('title') or '')).casefold()
                  for item in candidates}
        if not candidates or len(titles) != 1 or 'read_course_file_text' not in self.available:
            return None
        candidate = next((item for item in candidates if str(item['source_id']) not in self.failed_file_sources), None)
        if candidate is None:
            return None
        source = str(candidate['source_id'])
        pages = self.raw_pages.get(source, {})
        cursor = 1
        for begin, item in sorted(pages.items()):
            if begin > cursor:
                break
            cursor = max(cursor, item.get('end_page', begin) + 1)
        if pages and cursor > max(item.get('unit_count', item.get('end_page', 0)) for item in pages.values()):
            return None  # 无分页可继续的截断不能冒充完整正文。
        return dict(source_id=source, start_page=cursor, max_chars=10000)

    def message_matches_project(self, item):
        text = '\n'.join(str(item.get(key) or '') for key in ('title', 'source_label'))
        matching = [course for course in self.courses.values() if self.matches_target(course)]
        if any(item.get(key) is not None for key in ('course_id', 'term_id')) and not any(
                all(item.get(key) is None or str(item[key]) == str(course.get(key))
                    for key in ('course_id', 'term_id')) for course in matching):
            return False
        if any(item.get(key) for key in ('course_name', 'course')) and not self.matches_target(item):
            return False
        return (bool(PROJECT_QUESTION.search(str(item.get('title') or '')))
                and (self.matches_target(item) or any(self.matches_target(course)
                     and str(course.get('name') or course.get('course_name') or '') in text
                     for course in self.courses.values())))

    def project_message_ready(self):
        preferred = self.preferred_files()
        return (bool(self.message_reads) and not any(self.evidence.complete(identity) for identity in self.project_reads())
                and (not preferred or all(str(item['source_id']) in self.failed_file_sources for item in preferred))
                and all(item.get('next_offset') is None for item in self.message_reads.values()))

    def next_project_message(self):
        if (not self.target_question or not self.project_question()
                or any(self.evidence.complete(identity) for identity in self.project_reads())
                or self.next_project_read() or self.project_message_ready()):
            return None
        if 'get_message_detail' in self.available:
            for ref, candidate in self.message_candidates.items():
                if not self.message_matches_project(candidate):
                    continue
                previous = self.message_reads.get(ref)
                if previous is None and ref in self.message_attempts:
                    continue
                if previous is None or previous.get('next_offset') is not None:
                    return 'get_message_detail', dict(kind=candidate['kind'], ref=ref,
                        offset=previous.get('next_offset', 0) if previous else 0, max_chars=6000)
        if not self.project_message_search and 'search_messages' in self.available:
            return 'search_messages', dict(query='提交' if re.search(r'提交|咋交|怎么交', self.target_question) else '项目', kind='all', limit=20)
        return None

    def clarification(self):
        if not self.target_question or self.reads or not self.project_question():
            return ''
        names = {item.get('name') or item.get('course_name') or item.get('course')
                 for item in [*self.courses.values(), *self.catalogs.values()]}
        names.update(self.observed_course_names)
        names = {name for name in names if isinstance(name, str) and name}
        if any(self.matches_target(dict(course=name)) for name in names):
            return ''
        hint = re.match(r'^\s*(.{2,32}?)(?:那个|这个|那门|这门|大作业|课程项目)', self.target_question)
        if not hint:
            return ''
        candidates = []
        for name in sorted(names):
            alias = re.split(r'与|和|[（(]', name, maxsplit=1)[0]
            if SequenceMatcher(None, hint[1], alias).ratio() >= .65:
                candidates.append(name)
        if candidates:
            return '课程名尚未明确。你指的是' + '、'.join('“' + name + '”' for name in candidates[:3]) + '吗？确认课程后再核实大作业正文。'
        return ''

    def matches_target(self, result):
        if not self.target_question:
            return True
        title = str(result.get('title') or result.get('name') or '')
        if (result.get('read_status') and re.search(r'\.md(?![\w.])', self.target_question, re.I)
                and title and title.casefold() not in self.target_question.casefold()):
            return False
        result = dict(self.file_catalog.get(str(result.get('source_id')), {}), **result)
        nested = result.get('course') if isinstance(result.get('course'), dict) else {}
        scope = (result.get('term_id') or nested.get('term_id'), result.get('course_id') or nested.get('source_id') or nested.get('id'))
        course = self.courses.get(scope, self.catalogs.get(scope, {}))
        if not course and scope[1] is not None:
            candidates = [item for key, item in self.courses.items() if str(key[1]) == str(scope[1])]
            if len(candidates) == 1:
                course = candidates[0]
        name = (result.get('course_name') or result.get('course') or course.get('name')
                or course.get('course_name') or course.get('course'))
        if isinstance(name, dict):
            name = name.get('name') or name.get('course_name')
        aliases = [name, re.split(r'与|和|[（(]', name, maxsplit=1)[0]] if isinstance(name, str) and name else []
        if (any(len(alias) >= 2 and alias.casefold() in self.target_question.casefold() for alias in aliases)
                or any(query.casefold() in self.target_question.casefold() and query.casefold() in name.casefold()
                       for query in self.course_queries.get(scope, ()) if len(query) >= 2 and isinstance(name, str))):
            return True
        identity = result.get('id')
        if (result.get('read_status') and identity in self.targeted_sources
                and self.sources.get(identity, (None,))[0] == scope
                and (not explicit_md_requested(self.target_question)
                     or str(result.get('title') or result.get('name') or '').casefold() in self.target_question.casefold()
                     and bool(result.get('title') or result.get('name')))
                and any(identity in self.map_sources(page, self.target_question, len(page.get('source_ids', [])))
                        for page in self.pages.values() if (page.get('term_id'), page.get('course_id')) == scope)):
            return True
        if not explicit_md_requested(self.target_question) or scope not in self.courses and scope not in self.catalogs:
            return False
        # 明确文件名允许先浏览已核实课程的目录；用户已指定其他课程时仍不混用。
        if any(item.get('name') and item['name'].casefold() in self.target_question.casefold()
               and key != scope for key, item in self.courses.items()):
            return False
        if result.get('read_status'):
            title = str(result.get('title') or result.get('name') or '')
            return (bool(title) and title.casefold() in self.target_question.casefold()
                    and self.sources.get(result.get('id'), (None,))[0] == scope)
        if result.get('text'):
            return scope in self.located and result.get('id') == self.catalogs.get(scope, {}).get('page_id')
        return True

    def query_terms(self, question):
        text = question.casefold()
        for course in self.courses.values():
            for key in ('name', 'term'):
                if course.get(key):
                    text = text.replace(course[key].casefold(), ' ')
        text = EXAM_QUESTION.sub(' ', text)
        text = re.sub(r'是不是|那个|这个|有说过|说过|呢|[吗嘛么]', ' ', text)
        text = re.sub(r'是什么|是啥|啥意思|什么意思|怎么|如何|为什么|解释|证明|推导|例子|比较|计算|总结|归纳|关系|课程|请问|是否'
                      r'|说的是|原来的|别读|只读|资料|课件|讲义|里的|尽量|三句话|别新建', ' ', text)
        text = re.sub(r'\.(?:pptx?|pdf|docx?|md|txt)(?![a-z])', ' ', text)
        return [word for word in re.split(r'[\s:：，,。？！?!；;]+', text)
                if len(word) >= 2 and word not in {'markdown', 'pptx', 'ppt', 'pdf', 'docx', 'doc', 'md', 'txt'}]

    @staticmethod
    def term_in_label(term, label):
        if re.fullmatch(r'[a-z0-9_]+', term):
            return bool(re.search(r'(?<![a-z0-9_])' + re.escape(term) + r'(?![a-z0-9_])', label))
        return term in label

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
        if explicit_md_requested(question) and self.md_filename_result is not None:
            if self.md_filename_query != explicit_md_filename(question):
                return []
            allowed.intersection_update(self.md_filename_candidates.get(scope, set()))
        labels = [str(topic.get('title') or '').casefold()
                  for topic in [*catalog.get('topics', []), *page.get('topics', [])]]
        labels = [label for label in labels if len(label) >= 2 and label in question.casefold()]
        named = {doc.get('id') for doc in catalog.get('documents', [])
                 if doc.get('title') and str(doc['title']).casefold() in question.casefold()}
        selected = []
        for line in re.split(r'[\n。！？]', page.get('text', '')):
            previous = 0
            for match in re.finditer(r'\[source:([a-f0-9]{32})\]', line):
                phrase, identity = line[previous:match.start()].casefold(), match[1]
                previous = match.end()
                expected = page.get('source_sha256', {}).get(identity)
                if (identity in allowed and re.fullmatch(r'[a-f0-9]{64}', str(expected or ''))
                        and (any(self.term_in_label(term, phrase) for term in terms)
                             or any(label in phrase for label in labels) or identity in named)
                        and identity not in selected):
                    selected.append(identity)
                    if len(selected) >= limit:
                        return selected
        return selected

    def admit_map_sources(self, page, question, limit=2, document_id=None):
        """地图只定位来源；必须读取已经提供给模型的地图和绑定指纹的原始 MD。"""
        observed = self.pages.get(page.get('id'), {})
        if not observed or observed.get('content_sha256') != page.get('content_sha256'):
            return []
        # 不能用相同声明指纹、不同正文的调用参数冒充已经读到的地图。
        page = observed
        selected = self.map_sources(page, question, len(page.get('source_ids', [])) if document_id else limit)
        if document_id:
            selected = [identity for identity in selected if identity == document_id]
        scope = (page['term_id'], page['course_id'])
        for identity in selected:
            self.sources[identity] = (scope, page['source_sha256'][identity])
            self.targeted_sources.add(identity)
        self.targeted_maps.setdefault(page['id'], set()).update(selected)
        return selected

    def explicit_map_source(self, page, question):
        """明确 MD 用本轮地图的精确声明 ID 规划读取，不依赖模型抄写 ID。"""
        if not explicit_md_requested(question):
            return None
        observed = self.pages.get(page.get('id'), {})
        if not observed or observed.get('content_sha256') != page.get('content_sha256'):
            return None
        map_scopes = {(item.get('term_id'), item.get('course_id')) for item in self.pages.values()
            if (item.get('term_id'), item.get('course_id')) in self.located
            and item.get('id') == self.catalogs.get((item.get('term_id'), item.get('course_id')), {}).get('page_id')
            and item.get('status') in {'completed', 'partial'}
            and re.fullmatch(r'[a-f0-9]{64}', str(item.get('content_sha256', '')))}
        if len(map_scopes) != 1:
            return None
        candidates = self.map_sources(observed, question, len(observed.get('source_ids', [])))
        catalog = self.catalogs.get((observed.get('term_id'), observed.get('course_id')), {})
        documents = {doc.get('id'): str(doc.get('title') or '') for doc in catalog.get('documents', [])}
        if len({identity for identity, title in documents.items()
                if title and title.casefold() in question.casefold()}) > 1:
            return None
        named = [identity for identity in candidates if documents.get(identity)
                 and documents[identity].casefold() in question.casefold()]
        candidates = named or candidates
        if len(candidates) != 1:
            return None
        identity = candidates[0]
        if documents.get(identity) and documents[identity].casefold() not in question.casefold():
            return None
        return identity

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
        study_plan = study_plan_requested(question)
        if not (EXAM_QUESTION.search(question) or study_plan) or not (self.reads or study_plan):
            return content
        original = '\n'.join(segment[1] for identity in self.evidence.documents
                             if identity in self.reads and self.evidence.complete(identity)
                             for segment in self.evidence.segments(identity))
        course = course_query_hint(question)
        terms = [term for term in self.query_terms(question) if term != course]
        claim = re.compile(r'不会考|不要考|必考|不考|(?:会|要)考|(?:一定|肯定).{0,8}考|考点|考试重点')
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
        unsupported = len(kept) != len(pieces)
        if unsupported:
            # 仅删除未经证实的考试断言，保留模型对已读概念和习题的说明。
            content = ''.join(kept).strip().rstrip('，,；;')
            if content and content[-1] not in '。！？!?':
                content += '。'
        content = re.sub(r'(?m)^\s*(?:\*\*|__)\s*$', '', content).strip()
        if study_plan:
            # “下周考试，规划复习计划”要求完整安排；不能套用短问“考不考”
            # 的字数裁剪，也不能把建议的复习任务当成老师已确认的考试范围。
            if unsupported:
                note = '复习安排是基于已读资料的建议；尚未核实老师明确的考试范围，不能据此确认具体知识点必考或不考。'
                return content + '\n\n' + note if content else note
            return content
        note = '本轮已读原始资料不足以确认这个知识点是否会考，仍需核对老师明确的考试范围说明。'
        if not content:
            return note
        if supported:
            if not re.search(r'详细|解释|证明|推导|举例|为什么|怎么|如何', question) and len(content) > 300:
                return content[:260].rsplit('。', 1)[0].rstrip('，,；;') + '。'
            return content
        if not re.search(r'详细|解释|证明|推导|举例|为什么|怎么|如何', question):
            # 简短“考不考”只给有证据的涉及范围和无法确认的结论，保留已核验的概念说明。
            sentences = re.split(r'(?<=[。！？!?])|\n+', content)
            concise = next((sentence.strip(' *#-_\t') for sentence in sentences
                            if any(term.casefold() in sentence.casefold() for term in terms)
                            and not any(assertions(sentence)) and len(sentence.strip()) >= 8), '')
            content = concise[:220].rstrip('，,；;')
            if not content:
                mentioned = next((term for term in terms if term.casefold() in original.casefold()), '')
                content = ('本轮已读原文涉及' + mentioned + '。') if mentioned else '本轮已读取相关课程原文。'
        return content if '考试范围' in content and len(content) <= 300 else content.rstrip() + '\n\n' + note

    def ground_project_answer(self, content):
        identities = self.project_reads()
        messages = self.project_message_ready()
        if not identities and not messages:
            return content
        original = ('\n'.join(item['body'] for item in self.message_reads.values()) if messages else
                    '\n'.join(text for identity in identities for _, text, _ in self.evidence.segments(identity)))
        date = re.compile(r'(?:(20\d{2})[年/.-])?(\d{1,2})[月/.-](\d{1,2})日?')
        dates = {}
        for match in date.finditer(original):
            dates.setdefault((int(match[2]), int(match[3])), []).append(match)
        def grounded_date(match):
            candidates = dates.get((int(match[2]), int(match[3])), [])
            exact = next((item for item in candidates if item[1] == match[1]), None)
            yearless = next((item for item in candidates if item[1] is None), None)
            return exact[0] if exact else yearless[0] if yearless else None
        kept = []
        for clause in re.split(r'(?<=[。！？!?；;\n])', content):
            other = re.search(r'第[一二三四五六七八九十\d]+次作业', clause)
            unsupported_date = (re.search(r'截止|deadline|\bDDL\b|due', clause, re.I)
                and any(grounded_date(value) is None for value in date.finditer(clause)))
            if not (other and other[0] not in self.target_question or unsupported_date):
                kept.append(date.sub(lambda match: grounded_date(match) or match[0], clause))
        answer = ''.join(kept).strip()
        if (len(self.target_question) <= 180 and re.search(r'提交|咋交|怎么交|如何交', self.target_question)
                and not re.search(r'详细|逐条|完整总结|全部要求', self.target_question)):
            excerpt = self.project_submission_excerpt(original)
            if excerpt:
                selected, size = [], 0
                for piece in excerpt:
                    if piece in selected or len(piece) > 400 or size + len(piece) > 500:
                        continue
                    if (not re.search(r'组队|组员|拟选题', self.target_question)
                            and re.search(r'截止|提交|deadline|\bdue\b', piece, re.I)
                            and any(match[1] is None for match in date.finditer(piece))):
                        piece += '（原文未注明年份）'
                    selected.append(piece); size += len(piece)
                    if len(selected) >= 8:
                        break
                if selected:
                    answer = '\n'.join(selected)
            elif re.search(r'组队|组员|拟选题|team\s+formation', original, re.I):
                answer = '已读项目资料仅定位到组队或选题要求，尚未核实最终报告的提交方式与截止时间。'
            elif len(answer) > 500:
                answer = '\n'.join(piece for piece in answer.splitlines() if piece.strip())[:450].rsplit('。', 1)[0] + '。'
        if messages:
            answer += '\n依据本轮已读项目消息；项目原课件尚未核验。'
        return answer

    def project_submission_excerpt(self, original):
        """按本轮原文交付阶段选块，组队通知不代替最终报告要求。"""
        team = re.compile(r'组队|组员|组长|成员名单|拟选题|拟思路|拟研究|team\s+formation|form\s+(?:a\s+)?team', re.I)
        final = re.compile(r'提交内容|提交材料|最终|期末报告|项目论文|小组报告|研究报告|技术报告|报告提交|数据.{0,4}代码|\bpaper\b|\breport\b|deliverables?', re.I)
        method = re.compile(r'提交|上交|通过邮件|发送|邮件|邮箱|@|云盘|\bsubmit|\bsend|\be-?mail|upload|附件', re.I)
        schedule = re.compile(r'\d+\s*(?:周|月|日)|deadline|\bdue\b', re.I)
        team_query = bool(team.search(self.target_question))
        blocks = re.split(r'(?mi)(?=^[ \t]*(?:#{1,6}[ \t]*)?[【\[]?(?:第[ \t]*\d+[ \t]*页|page[ \t]+\d+))', original)
        candidates = []
        for block in blocks:
            lines = [piece.strip(' *#-_\t') for piece in re.split(r'(?<=[。！？!?；;])|\n+', block)]
            lines = [line for line in lines if line and not re.match(r'^[【\[]?(?:第\s*\d+\s*页|page\s+\d+)', line, re.I)]
            if not lines:
                continue
            finals, teams = sum(bool(final.search(line)) for line in lines), sum(bool(team.search(line)) for line in lines)
            score = (teams * 4 if team_query else finals * 3 - teams * 4)
            if not team_query:
                score += min(3, sum(bool(method.search(line)) for line in lines))
                score += 8 * bool(re.search(r'提交内容|提交材料|submission\s+requirements|deliverables?', block, re.I))
                score += 6 * bool(re.search(r'提交方式|submission\s+method', block, re.I))
                score += 4 * any(final.search(line) and schedule.search(line) for line in lines)
            candidates.append((score, finals, lines))
        if not candidates:
            return []
        score, finals, lines = max(candidates, key=lambda item: item[0])
        plain_project = not any(team.search(line) for _, _, group in candidates for line in group)
        if score <= 0 and not plain_project:
            return []
        selected = []
        for line in lines:
            if re.fullmatch(r'提交内容|提交材料|deliverables?', line, re.I):
                continue
            if team.search(line) and not team_query:
                continue
            if re.search(r'暂不|不用|无需.{0,20}(?:提交|分工)|等到.{0,20}提交', line):
                continue
            if (team_query and (team.search(line) or method.search(line) or schedule.search(line))
                    or not team_query and (method.search(line) or final.search(line)
                        or (finals or plain_project) and (schedule.search(line) or re.search(r'至少|页|字体|行距|分工|PPT|代码|数据', line, re.I)))):
                selected.append(line)
        # 同一交付块内先给提交渠道和截止，再给交付物，仍保留原文句子。
        return sorted(selected, key=lambda line: (0 if method.search(line) else
            1 if schedule.search(line) and (final.search(line) or plain_project) else
            2 if re.search(r'页|PPT|代码|数据', line, re.I) else 3))

    def observe(self, name, args, result):
        if not self.enabled and not self.target_question and not self.planning_question:
            return
        if name == 'get_message_detail':
            self.message_attempts.add(args.get('ref'))
        if name == 'search_compiled_knowledge' and args.get('filename'):
            self.md_filename_query = args['filename']
            self.md_filename_result = dict(result)
            self.md_filename_candidates = {}
            return
        if name == 'list_courses' and args.get('term_id') and args.get('query'):
            self.md_course_queries.add((args['term_id'], args['query']))
        if result.get("error") or name == 'read_course_file_text' and result.get('status') in {'failed', 'error', 'unavailable'}:
            if name == 'read_course_file_text' and args.get('source_id') is not None:
                self.failed_file_sources.add(str(args['source_id']))
            if name == "browse_knowledge_wiki" and result.get("category") == "knowledge_unavailable":
                scope = (args.get("term_id"), args.get("course_id"))
                if scope in self.catalogs:
                    self.catalogs[scope] = {**self.catalogs[scope], "needs_refresh": True}
            return
        if name == 'search_messages' and self.project_question():
            self.project_message_search = True
            for item in result.get('items', []):
                if item.get('ref') and item.get('kind') in {'email', 'assignment', 'announcement'}:
                    self.message_candidates[item['ref']] = item
        elif name == 'get_message_detail' and self.project_question():
            ref = result.get('ref')
            if not result.get('body', '').strip() or not self.message_matches_project(result):
                return
            previous = self.message_reads.get(ref)
            if args.get('offset', 0) == 0:
                self.message_reads[ref] = dict(result)
            elif previous and args.get('offset') == previous.get('next_offset'):
                self.message_reads[ref] = dict(result, body=previous['body'] + result['body'])
        elif name in {'list_course_files', 'search_course_files', 'get_material_tree'}:
            if args.get('course_id') is not None:
                self.file_catalog_scopes.add(str(args['course_id']))
            for item in [*result.get('items', []), *result.get('files', [])]:
                if not isinstance(item, dict):
                    continue
                nested = item.get('files')
                candidates = [dict(file, course=item.get('name'), course_id=item.get('course_id'))
                              for file in nested if isinstance(file, dict)] if isinstance(nested, list) else [item]
                for file in candidates:
                    if file.get('source_id') is not None:
                        self.file_catalog[str(file['source_id'])] = file
        elif name == "list_courses":
            for item in result.get("items", []):
                scope = (item.get("term_id"), item.get("course_id"))
                self.courses[scope] = item
                if isinstance(args.get('query'), str) and args['query'].strip():
                    self.course_queries.setdefault(scope, set()).add(args['query'].strip())
        elif name == "get_course_profile":
            if result.get("status") == "ready" and result.get("course_key"):
                self.profile_reads[result["course_key"]] = result
        elif name == "browse_knowledge_wiki":
            if args.get("page_id") == "profile" and result.get("page_kind") == "course_profile":
                scope = (result.get("term_id"), result.get("course_id"))
                self.profile_reads[scope] = result
                return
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
        elif name == 'read_course_file_text' and (self.target_question or self.planning_question):
            nested_file = result.get('file') if isinstance(result.get('file'), dict) else {}
            result = dict(nested_file, **result)
            source = result.get('source_id') or args.get('source_id')
            course = result.get('course')
            if isinstance(course, dict):
                result = dict(result, course_name=course.get('name'), course_id=course.get('source_id'),
                              course=course.get('name'), term_id=course.get('term_id'))
            if isinstance(result.get('course'), str):
                self.observed_course_names.add(result['course'])
            if (source is None or result.get('status') != 'ready' or not result.get('text', '').strip()
                    or not self.matches_target(dict(result, source_id=source))):
                return
            begin, end = result.get('start_page'), result.get('end_page')
            if type(begin) is not int or type(end) is not int or begin < 1 or end < begin:
                return
            source = str(source)
            self.file_catalog.setdefault(source, dict(result, source_id=source))
            pages = self.raw_pages.setdefault(source, {})
            pages[begin] = result
            ordered = sorted(pages.items())
            cursor, ranges = 1, []
            for first, page in ordered:
                if first > cursor:
                    break
                cursor = max(cursor, page['end_page'] + 1)
            complete = (cursor > result.get('unit_count', end) and ordered[0][0] == 1
                        and ordered[-1][1].get('next_page') is None
                        and not any(page.get(key) for _, page in ordered
                                    for key in ('page_text_clipped', 'document_truncated', 'context_truncated')))
            text = '\n\n'.join(page['text'] for _, page in ordered)
            identity = 'course-file:' + source
            ranges = '、'.join(f"{first}–{page['end_page']}" for first, page in ordered)
            section = f"原课程文件已读第 {ranges} 页（本轮实际分页）"
            original = dict(id=identity, text=text, offset=0, total_chars=len(text) + (0 if complete else 1),
                content_sha256=hashlib.sha256(text.encode()).hexdigest(), course_name=result.get('course'),
                source_id=source, name=result.get('name'),
                citation='原课程文件/' + str(result.get('name') or source), section=section)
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
        if (name == 'read_course_file_text' and explicit_md_requested(self.target_question)
                and re.search(r'(?:别|不要|禁止|不用)读.{0,12}(?:原来|原始|原件|pptx?|pdf|docx?)',
                              self.target_question, re.I)):
            raise AgentToolError('用户明确要求读取 Markdown 并排除原课件；请定位该 MD，使用 read_compiled_knowledge。',
                                 category='knowledge_route', retryable=True)
        if name == 'search_compiled_knowledge' and args.get('filename'):
            filename = explicit_md_filename(self.target_question)
            if (not filename or args['filename'] != filename or args.get('query') or args.get('offset', 0) != 0
                    or any(args.get(key) for key in ('source_id', 'term_id', 'course_id'))):
                raise AgentToolError('只允许按本轮用户明确写出的唯一 Markdown 文件名定位目录。',
                                     category='knowledge_route', retryable=True)
            return  # 文件名元信息不提供正文证据，也不绕过后续地图准入。
        preferred = self.preferred_files() if self.project_question() else []
        if name == 'read_course_file_text' and len(preferred) == 1 and str(args.get('source_id')) != str(preferred[0]['source_id']):
            raise AgentToolError('已定位当前课程项目文件，请先读取该文件；课程介绍或其他作业不能代替它。', category='knowledge_route', retryable=True)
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
            if identity not in self.sources and self.target_question:
                # 普通原文问题不会触发考试预取；只从本轮已读、准确作用域的地图准入目标。
                candidates = [page for page in self.pages.values()
                    if identity in self.map_sources(page, self.target_question, len(page.get('source_ids', [])))
                    and all(not args.get(key) or args[key] == page.get(key) for key in ('term_id', 'course_id'))]
                if len({(page.get('term_id'), page.get('course_id')) for page in candidates}) == 1:
                    self.admit_map_sources(candidates[0], self.target_question, document_id=identity)
            if identity in self.sources:
                source_scope, _ = self.sources[identity]
                if any(args.get(key) and args[key] != expected for key, expected in zip(('term_id', 'course_id'), source_scope)):
                    raise AgentToolError('原始 MD 与所选学期课程不一致。', category='knowledge_route', retryable=True)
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
            if identity == "profile":
                if not all(scope) or ("list_courses" in self.available and scope not in self.courses and scope not in self.catalogs):
                    raise AgentToolError("读取课程基础信息档案需指定准确的 term_id 和 course_id，或直接使用 get_course_profile。", category="knowledge_route", retryable=True)
                return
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
        if study_plan_requested(self.planning_question or self.target_question):
            # 规划可使用用户日期及已读目录提出建议，未读正文不造成整份安排失败。
            # 实际读到的来源冲突仍须报告，不能将旧指纹拼成已核验内容。
            if self.evidence.invalid:
                return '同一来源的原 MD 分页内容或指纹不一致，不能拼接为已核验的证据。'
            for identity, (scope, expected) in self.sources.items():
                read = self.reads.get(identity)
                if read and expected and read.get('content_sha256') != expected:
                    return 'Wiki 来源与本轮 MD 指纹不一致，来源已变化；不能使用旧 Wiki 的综合结论。'
                if read and read.get('term_id') and (read.get('term_id'), read.get('course_id')) != scope:
                    return '本轮原始 MD 与 Wiki 学期课程不一致，不能拼接作答。'
            return ''
        if self.project_message_ready():
            return ''
        from sjtu_learning_assistant.course_profile import course_profile_question, course_profile_section
        exam_scope_asked = bool(re.search(r"考不考|会不会考|(?:会|要|必)考|考[吗嘛么]|考点|考核范围|考试范围|考试内容|不考", self.target_question))
        pure_grading_profile = course_profile_section(self.target_question) == "grading" and not exam_scope_asked
        if (self.profile_reads and course_profile_question(self.target_question)
                and not self.project_question() and not explicit_md_requested(self.target_question)
                and (not EXAM_QUESTION.search(self.target_question) or pure_grading_profile)
                and not self.sources):
            return ''
        if self.target_question and not self.reads:
            return '本轮尚未读取原始 MD 或课程文件正文，未核实最新问题对应课程；旧课程、目录或历史助手回答不能代替当前来源。'
        if self.project_question() and self.reads and not self.project_reads():
            return '本轮已读取课程资料，但尚未核实当前项目正文，不能使用课程介绍或其他作业代替。'
        if (not self.enabled and not self.target_question) or not self.engaged:
            return ""
        if "read_compiled_knowledge" not in self.available and not (self.target_question and 'read_course_file_text' in self.available):
            return "当前助手没有原始 MD 读取权限，不能以 Wiki 目录或综合页声称已核验；请启用课程正文读取工具。"
        if not self.reads:
            return "本轮尚未读取原始 MD 正文，不能以 Wiki 综合页或目录声称查证。"
        if self.evidence.invalid:
            return "同一来源的原 MD 分页内容或指纹不一致，不能拼接为已核验的证据。"
        for identity, (scope, expected) in self.sources.items():
            if self.project_reads() and identity not in self.project_reads():
                continue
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
        if self.project_message_ready():
            return [dict(item, section='项目消息正文') for item in self.message_reads.values() if item.get('citation')]
        return [dict(item, section=self.raw_sections[item['id']]) if item['id'] in self.raw_sections else item
                for item in self.evidence.citations()
                if not self.project_reads() or item['id'] in self.project_reads()]

    def complete_for_answer(self):
        if self.project_reads() and not self.missing():
            return any(self.evidence.complete(identity) for identity in self.project_reads())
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
