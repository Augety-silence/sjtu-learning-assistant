"""将已独立审校的单批正式页面还原为相同内容，禁止模型或任意正文导入。"""
from __future__ import annotations

import re
from pathlib import PurePosixPath
from urllib.parse import unquote

from .compiled_knowledge import CompiledKnowledgeError, _read_bytes, _safe


def reviewed_draft(wiki, publication):
    pages = publication['pages']
    bodies = []
    for page in pages:
        text = _read_bytes(_safe(wiki.root, page['relative_path']),
                           wiki._formal_page_byte_limit(page['relative_path'])).decode('utf-8')
        header = re.match(r'^---\r?\n[\s\S]*?\r?\n---\r?\n\r?\n', text)
        if header is None:
            raise CompiledKnowledgeError('已审校 Wiki 页面头部无效，未导入。')
        text = text[header.end():]
        title = '# ' + page['title'] + '\n\n'
        if not text.startswith(title) or text.count('\n\n## MD 来源\n') != 1:
            raise CompiledKnowledgeError('已审校 Wiki 页面结构无效，未导入。')
        bodies.append(text[len(title):].split('\n\n## MD 来源\n')[0])
    index = bodies[0]
    for marker in ('\n\n## 概念导航\n', '\n\n## 知识联系\n', '\n\n## 原始 Markdown 来源\n'):
        if index.count(marker) != 1:
            raise CompiledKnowledgeError('已审校 Wiki 地图结构无效，未导入。')
    intro, remaining = index.split('\n\n## 概念导航\n')
    scope, overview = intro.split('\n\n', 1)
    if not scope.startswith(('本版本发布时覆盖：', '当前 Wiki 发布来源：', '部分知识地图：')):
        raise CompiledKnowledgeError('已审校 Wiki 覆盖声明无效，未导入。')
    topics, remaining = remaining.split('\n\n## 知识联系\n')
    relations, _ = remaining.split('\n\n## 原始 Markdown 来源\n')
    expected_topics = {page['title']: PurePosixPath(page['relative_path']).name for page in pages[1:]}
    observed = {}
    for line in topics.splitlines():
        found = re.fullmatch(r'- \[([^\]\n]+)\]\(concepts/([^()\n]+)\)', line)
        if not found or found[1] in observed:
            raise CompiledKnowledgeError('已审校 Wiki 概念导航无效，未导入。')
        observed[found[1]] = unquote(found[2])
    if observed != expected_topics:
        raise CompiledKnowledgeError('已审校 Wiki 导航与实际概念不一致，未导入。')
    edges = []
    if relations != '未建立有来源依据的概念关系。':
        for line in relations.splitlines():
            found = re.fullmatch(r'- \[([^\]\n]+)\]\(concepts/([^()\n]+)\) → '
                                 r'\[([^\]\n]+)\]\(concepts/([^()\n]+)\)：(.+)', line)
            if (not found or expected_topics.get(found[1]) != unquote(found[2])
                    or expected_topics.get(found[3]) != unquote(found[4])):
                raise CompiledKnowledgeError('已审校 Wiki 关系导航无效，未导入。')
            edges.append({'from': found[1], 'to': found[3], 'reason': found[5]})
    return dict(title=pages[0]['title'], overview=overview,
                covered_documents=publication['source_ids'],
                concepts=[dict(name=p['title'], aliases=p['aliases'], markdown=body,
                               source_ids=p['source_ids']) for p, body in zip(pages[1:], bodies[1:])],
                relations=edges)
