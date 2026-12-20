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


def material_configuration_context(text):
    return bool(re.search(r'课件|文件夹|课程资料', text) and re.search(r'AI分类|旧分类|归档分类', text, re.I)
                and re.search(r'实际|有哪些|哪里|空|找|位置', text))


def configuration_fact_question(text):
    """自然问法中的本机状态查询，不把用户报告的故障当作已查证事实。"""
    from sjtu_learning_assistant.sensitive_config import is_system_config_query
    if re.search(r'在线|联网|官网|网上', text) or material_configuration_context(text):
        return False
    readonly = bool(re.search(r'别改|不要改|先别|别动|不修改|只(?:查|看|读)', text))
    if not readonly and re.search(r'把.{0,60}(?:改成|改为|换成)|(?:开启|关闭|启用|禁用|设置为|切换到)', text):
        return False
    return bool(is_system_config_query(text)
        or re.search(r'(?:转录|转写|语音|录播).{0,40}(?:交大|硅基|哪家|哪里|哪个|来源|平台|服务)', text)
        or re.search(r'(?:邮箱|邮件).{0,60}(?:设置|配置|填的|填了|填的是|登录.{0,10}不一致)', text)
        or re.search(r'Canvas.{0,60}(?:401|配置|配好|同步)', text, re.I)
        or re.search(r'(?:云盘|备份).{0,60}(?:没配|不配|配置|下载|转录|转写)', text))


def assignment_subject(text):
    if not re.search(r'作业|assignment', text, re.I) or not re.search(r'读|要求|截止|点不开|打不开', text):
        return ''
    quoted = re.search(r'[“"「]([^”"」\n]{2,100})[”"」]', text)
    if quoted:
        return quoted[1].strip()
    named = re.match(r'\s*([A-Za-z][A-Za-z0-9_ .-]{1,100}?)\s*(?:那个|这个|这份|这项)?(?:作业|assignment)', text, re.I)
    if not named:
        named = re.match(r'\s*(.{2,80}?)(?:那个|这个|这份|这项)作业', text)
    return named[1].strip() if named else ''


class ApplicationFacts:
    """本轮配置与指定作业的事实依赖；旧回答和课程目录不提供这些证据。"""
    def __init__(self, question, kind):
        self.question, self.kind = question, kind
        self.results = {}
        self.subject = assignment_subject(question) if kind == 'assignment_read' else ''
        self.matches = {}
        self.details = {}

    def observe(self, name, args, result):
        if result.get('error') or result.get('context_truncated'):
            return
        if name in {'get_system_config', 'get_app_guide', 'get_deadlines', 'search_messages'}:
            self.results[name] = result
        if self.subject and name == 'search_messages':
            for item in result.get('items', []):
                if item.get('kind') == 'assignment' and self.subject.casefold() in item.get('title', '').casefold():
                    self.matches[item['ref']] = item
        if (self.subject and name == 'get_message_detail' and result.get('kind') == 'assignment'
                and result.get('ref') in self.matches
                and self.subject.casefold() in result.get('title', '').casefold() and result.get('body', '').strip()):
            previous = self.details.get(result['ref'], {})
            if args.get('offset', 0) and args.get('offset') == previous.get('next_offset'):
                result = {**result, 'body': previous.get('body', '') + result['body']}
            self.details[result['ref']] = result

    def next_call(self):
        if self.kind == 'configuration' and configuration_fact_question(self.question):
            if not isinstance(self.results.get('get_system_config', {}).get('items'), list):
                return 'get_system_config', {}
            if re.search(r'云盘|备份|Canvas.{0,60}401', self.question, re.I) and 'get_app_guide' not in self.results:
                return 'get_app_guide', {'query': self.question[:500]}
        if self.subject:
            if 'search_messages' not in self.results:
                return 'search_messages', {'query': self.subject, 'kind': 'assignment', 'limit': 20}
            if 'get_deadlines' not in self.results:
                return 'get_deadlines', {'hours': 24 * 90, 'limit': 30}
            if len(self.matches) == 1:
                ref = next(iter(self.matches))
                if ref not in self.details:
                    return 'get_message_detail', {'kind': 'assignment', 'ref': ref}
                following = self.details[ref].get('next_offset')
                if type(following) is int:
                    return 'get_message_detail', {'kind': 'assignment', 'ref': ref, 'offset': following}
        return None

    def final_answer(self, content):
        if self.subject:
            if not self.matches:
                return f'本轮作业消息中没有找到“{self.subject}”，尚未读取其要求和截止；请补充课程或准确作业名。'
            if len(self.matches) > 1:
                choices = '；'.join(item.get('source_label', '') + ' / ' + item['title'] for item in self.matches.values())
                return f'找到多个同名作业：{choices}。请指定课程，再读取对应正文。'
            ref = next(iter(self.matches))
            if ref not in self.details:
                return f'已定位“{self.subject}”，本轮尚未取得它的消息正文，要求和截止尚未核实。'
            detail = self.details[ref]
            deadlines = [row for row in self.results.get('get_deadlines', {}).get('items', [])
                         if row.get('title', '').casefold() == detail['title'].casefold()]
            due = '\n截止：' + str(deadlines[0]['due_at']) if len(deadlines) == 1 else '\n截止：本轮未取得唯一对应的截止记录。'
            if detail.get('next_offset') is not None:
                due += '\n正文尚有未读分页，以上只包含本轮已读片段。'
            # 消息正文及当前截止才是指定作业的来源，不能借另一份课件回答。
            return (detail['title'] + '\n' + detail['body'] + due
                    + '\n来源：' + detail.get('citation', '#/messages?kind=assignment&ref=' + ref))
        if self.kind != 'configuration' or not configuration_fact_question(self.question):
            return content
        config = self.results.get('get_system_config', {})
        items = {item.get('target'): item for item in config.get('items', []) if isinstance(item, dict)}
        if re.search(r'(?:转录|转写|语音|录播).{0,40}(?:交大|硅基|哪家|哪个|来源|平台|服务)', self.question):
            item = items.get('asr', {})
            service, recording = item.get('active_service', {}), item.get('classroom_recording_service', {})
            names = [part.get('provider_name') or part.get('provider') for part in (service, recording)]
            if all(isinstance(name, str) and name for name in names):
                return f'本轮已读取配置：语音输入来源是{names[0]}，课堂录播来源是{names[1]}。配置来源不能证明后台转录正在运行。'
            return '本轮配置未提供完整的语音输入和课堂录播来源，暂不能确认。'
        if re.search(r'(?:邮箱|邮件).{0,60}(?:填的|填了|填的是|哪个邮箱|不一致)', self.question):
            account = items.get('mail', {}).get('values', {}).get('mail_account')
            configured = f'本轮读取的邮箱设置账户：{account}。' if isinstance(account, str) and account else '本轮邮箱设置没有填写账户。'
            return configured + '当前校园登录账户尚未从本轮接口核验，不能判断两者是否一致。'
        if '自动下载' in self.question and re.search(r'邮箱|邮件', self.question):
            enabled = items.get('sync', {}).get('values', {}).get('auto_download_current_term')
            state = '已开启' if enabled is True else '已关闭' if enabled is False else '本轮未提供'
            account = items.get('mail', {}).get('values', {}).get('mail_account')
            address = account if isinstance(account, str) and account else '未填写'
            return f'本轮配置：自动下载{state}；邮箱账户为{address}。邮箱连接及本次同步结果尚未实时核实。'
        uncertain = re.compile(r'不能|无法|未能|尚未|未核实|未确认|不代表|不等于|不证明|不保证|可能|未必|需要.{0,20}核验|需.{0,20}确认')
        claim = re.compile(r'已连接|连接正常|连接成功|认证成功|验证通过|已登录|登录(?:状态)?(?:正常|有效)|'
            r'(?:Token|令牌|凭据).{0,8}(?:有效|可用|正常|正确)|(?:账号|账户|身份).{0,8}一致|同步成功|正常同步|'
            r'(?:后台|自动下载).{0,16}(?:正常|正在运行)|(?:邮箱|Canvas|同步).{0,30}(?:无异常|没有异常|一切正常)|'
            r'(?:网页|登录态|会话).{0,16}(?:过期|失效)|重新登录.{0,20}(?:就能|即可|会恢复|就会恢复|便可)|'
            r'(?:401|同步失败).{0,30}(?:就是|因为|由于|说明|表明).{0,40}(?:过期|失效|错误|丢失)', re.I)
        pieces = re.split(r'(?<=[。！？!?；;\n])', content)
        safe = ''.join(piece for piece in pieces if not (claim.search(piece) and not uncertain.search(piece))).strip()
        if safe != content.strip() or re.search(r'邮箱|邮件|Canvas|同步|云盘|备份', self.question, re.I):
            note = ('本轮只读取保存配置与应用说明，401 的具体原因尚未实时核实，配置已保存不代表 Token 有效。'
                    if re.search(r'Canvas|401', self.question, re.I) else
                    '本轮只核对配置与应用说明，后台下载或转录的运行状态尚未验证。'
                    if re.search(r'云盘|备份', self.question) else
                    '本轮读取的是保存配置；邮箱连接及同步结果尚未实时核实。')
            safe += '\n' + note
        return safe.strip()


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
