"""本轮实际读到的 MD 片段与引用；不读取额外文件或使用 Wiki 综合文作证。"""
from __future__ import annotations

import re
import unicodedata

from sjtu_learning_assistant.ai_limits import AGENT_CONTEXT_CHAR_BUDGET

_PAGE = re.compile(r'^\s*(?:#{1,6}\s*|【)第\s*(\d+)\s*页')
_ANNOTATION = re.compile(r'\[(?:课件|来源)\s*p\.\s*(\d+)\]', re.I)
_QUOTE = re.compile(r'第\s*(\d+)\s*页(?:(?!第\s*\d+\s*页)[^“"\n）)。；;]){0,80}'
                    r'[“"]([^”"\n]{10,4096})[”"]')
_TRAIL_QUOTE = re.compile(r'[“"]([^”"\n]{10,4096})[”"]\s*[（(]\s*'
    r'(?:(?:课件\s*)?第|(?:课件\s*)?p\.)\s*(\d+(?:\s*[-–—、,，]\s*(?:p\.\s*)?\d+)*)\s*页?\s*[）)]')
_DIRECT_QUOTE = re.compile(r'[“"]([^”"\n]{10,4096})[”"]')


def _normal(text):
    # 课件换行可被引文写成中文句间停顿；保留数字、小数、运算符与代码标点。
    text = re.sub(r'(?<=[\u3400-\u9fff])[，；。](?=[\u3400-\u9fff])', '', text)
    text = unicodedata.normalize('NFKC', text).replace('`', '')
    def spacing(match):
        left = text[match.start()-1:match.start()] if match.start() else ''
        right = text[match.end():match.end()+1]
        return ' ' if re.fullmatch(r'[A-Za-z0-9_]', left) and re.fullmatch(r'[A-Za-z0-9_]', right) else ''
    return re.sub(r'\s+', spacing, text)


class KnowledgeEvidence:
    def __init__(self):
        self.documents = {}
        self.invalid = set()
        self.cited_pages = {}

    def record(self, result):
        identity, text = result.get('id'), result.get('text')
        begin, total = result.get('offset', 0), result.get('total_chars')
        if (not isinstance(identity, str) or not isinstance(text, str) or not text
                or type(begin) is not int or begin < 0 or type(total) is not int
                or begin + len(text) > total):
            return
        document = self.documents.get(identity)
        fingerprint = result.get('content_sha256')
        if document is None or document['fingerprint'] != fingerprint:
            if document is None and len(self.documents) >= 64:
                return
            document = dict(fingerprint=fingerprint, total=total, chunks={}, metadata=dict(result))
            document['metadata'].pop('text', None)
            self.documents[identity] = document
            self.invalid.discard(identity)
            self.cited_pages.pop(identity, None)
        if document['total'] != total:
            self.invalid.add(identity)
            return
        for offset, (known, _) in document['chunks'].items():
            left, right = max(begin, offset), min(begin + len(text), offset + len(known))
            if left < right and text[left-begin:right-begin] != known[left-offset:right-offset]:
                self.invalid.add(identity)
                return
        existing = document['chunks'].get(begin, ('', ''))[0]
        size = sum(len(chunk[0]) for item in self.documents.values() for chunk in item['chunks'].values())
        if len(text) < len(existing) or size - len(existing) + len(text) > AGENT_CONTEXT_CHAR_BUDGET:
            return
        document['chunks'][begin] = (text, result.get('section', ''))
        document['metadata'] = {key: value for key, value in result.items() if key != 'text'}

    def segments(self, identity):
        segments = []
        for begin, (text, section) in sorted(self.documents.get(identity, {}).get('chunks', {}).items()):
            if segments and begin <= segments[-1][0] + len(segments[-1][1]):
                previous = segments[-1]
                overlap = previous[0] + len(previous[1]) - begin
                segments[-1] = (previous[0], previous[1] + text[max(0, overlap):], previous[2])
            else:
                segments.append((begin, text, section))
        return segments

    def next_offset(self, identity):
        if identity in self.invalid or identity not in self.documents:
            return None
        end = 0
        for begin, text, _ in self.segments(identity):
            if begin > end:
                return end
            end = max(end, begin + len(text))
        return end if end < self.documents[identity]['total'] else None

    def complete(self, identity):
        return (identity in self.documents and identity not in self.invalid
                and self.next_offset(identity) is None
                and bool(self.segments(identity)) and self.segments(identity)[0][0] == 0)

    def page_blocks(self):
        result = {}
        for identity in self.documents:
            if identity in self.invalid:
                continue
            pages = result.setdefault(identity, {})
            for _, text, section in self.segments(identity):
                seed = re.search(r'第\s*(\d+)\s*页', section)
                current = (int(seed.group(1)),) if seed else ()
                active, lines = (), []
                def flush():
                    if lines:
                        for page in active:
                            pages.setdefault(page, []).append(''.join(lines))
                for line in text.splitlines(keepends=True):
                    heading = _PAGE.search(line)
                    annotated = tuple(int(page) for page in _ANNOTATION.findall(line))
                    if heading:
                        current = (int(heading.group(1)),)
                    elif annotated:
                        current = annotated
                    if current != active:
                        flush()
                        active, lines = current, []
                    lines.append(line)
                flush()
        return result

    def verify_answer(self, content, *, include_quotes=False):
        """仅修正可在已读原文中唯一定位的直接引文页码，歧义和未读引用拒绝。"""
        pages = self.page_blocks()
        masked = re.sub(r'```.*?```', lambda match: ' ' * len(match.group()), content, flags=re.S)
        replacements, corrections, issues, citations = [], [], [], {}
        observed = set()
        def issue(category, quote, claimed=None):
            item = dict(category=category)
            if claimed is not None:
                item['claimed_page'] = claimed
            if include_quotes:
                item['quote_excerpt'] = quote[:240]
            issues.append(item)
        def candidates_for(quote):
            fragments = [_normal(part) for part in re.split(r'…+|\.{3}', quote) if len(_normal(part)) >= 6]
            if sum(map(len, fragments)) < 10:
                return set()
            return {(identity, page) for identity, blocks in pages.items() for page, texts in blocks.items()
                          if any(all(fragment in _normal(text) for fragment in fragments) for text in texts)}
        def check(quote, claimed, span):
            candidates = candidates_for(quote)
            # 同一引文的页码在多个来源中均成立时，保留正确声明；错误且歧义时不猜。
            matching = {(identity, page) for identity, page in candidates if page in claimed}
            if matching:
                for identity, page in matching:
                    citations.setdefault(identity, set()).add(page)
            elif len(candidates) == 1:
                identity, page = next(iter(candidates))
                replacements.append((*span, str(page)))
                citations.setdefault(identity, set()).add(page)
                corrections.append(dict(source_id=identity, claimed_page=min(claimed), verified_page=page))
            else:
                issue('citation_unverified' if not candidates else 'citation_ambiguous', quote, min(claimed))
        for match in _QUOTE.finditer(masked):
            observed.add(match.span(2))
            check(match.group(2), {int(match.group(1))}, match.span(1))
        for match in _TRAIL_QUOTE.finditer(masked):
            if match.span(1) in observed:
                continue
            observed.add(match.span(1))
            expression = match.group(2)
            claimed = set(map(int, re.findall(r'\d+', expression)))
            for left, right in re.findall(r'(\d+)\s*[-–—]\s*(\d+)', expression):
                if 0 <= int(right)-int(left) <= 200:
                    claimed.update(range(int(left), int(right)+1))
            check(match.group(1), claimed, match.span(2))
        for match in _DIRECT_QUOTE.finditer(masked):
            if match.span(1) in observed:
                continue
            prefix = masked[max(0, match.start()-100):match.start()]
            if not re.search(r'课件|原\s*MD|原文|写明|指出|明确', prefix, re.I):
                continue
            candidates = candidates_for(match.group(1))
            if not candidates:
                issue('citation_unverified', match.group(1))
            else:
                for identity, page in candidates:
                    citations.setdefault(identity, set()).add(page)
        for begin, end, replacement in sorted(replacements, reverse=True):
            content = content[:begin] + replacement + content[end:]
        if not issues:
            self.cited_pages = citations
        return content, corrections, issues

    def explanatory_notes(self, content):
        symbols = set(re.findall(r'[α-ωΑ-Ω]', content))
        text = ''.join(segment[1] for identity in self.documents for segment in self.segments(identity))
        missing = sorted(symbols - set(text))
        if not missing:
            return ''
        return ('本轮已读原 MD 未出现符号 ' + '、'.join(missing)
                + '；相关符号记法和示例属于解释性补充，不作为原 MD 的直接引文。')

    def citations(self):
        result = []
        for identity, document in self.documents.items():
            if identity in self.invalid or not document['metadata'].get('citation'):
                continue
            metadata = document['metadata']
            pages = sorted(self.cited_pages.get(identity, ()))
            section = ('已核验引文：第 ' + '、'.join(map(str, pages)) + ' 页') if pages else (
                '已读原 MD 全文' if self.complete(identity) else '已读原 MD 片段')
            result.append({**{key: metadata.get(key) for key in ('id', 'citation', 'term_name', 'course_name')},
                           'section': section, 'offset': self.segments(identity)[0][0],
                           'next_offset': self.next_offset(identity)})
        return result
