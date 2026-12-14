"""问卷领域模型、保存计划和服务器回读校验；认证只由原生网页传输层处理。"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import html
import json
import math
import re
import secrets
import threading

from .campus_web import CampusWebError
from .campus_survey_text import plain_text, choice_details
from .campus_survey_logic import validate_logic, compile_logic, read_logic
from .campus_survey_presentation import validate_layout, validate_constraints, grid_valid
from .campus_survey_compound import NUMERIC_FORMATS, validate_compound, compound_summary, compile_compound

KINDS = {'short_text': 1, 'long_text': 1, 'single_choice': 3, 'multiple_choice': 2, 'number': 5, 'numeric_fields': 8, 'matrix_single_choice': 10}
IDENTITIES = {'name', 'mobile', 'code', 'email', 'organization'}
BASE = 'https://wj.sjtu.edu.cn'


def error(message, category='invalid_params'):
    return CampusWebError(message, category=category, retryable=category == 'conflict')


def identifier(value):
    if type(value) is not int or not 0 < value < 2**31:
        raise error('问卷编号必须是正整数。')
    return value


def text(value, limit, name):
    if type(value) is not str or not value.strip() or len(value) > limit or '\x00' in value:
        raise error(name + '格式无效。')
    value = plain_text(value)
    if not value or len(value) > limit: raise error(name + '格式无效。')
    return value


def validate_design(value):
    if type(value) is not dict or set(value) - {'title', 'access', 'questions', 'description', 'constraints'}:
        raise error('问卷设计字段无效。')
    title = text(value.get('title'), 200, '标题')
    access = value.get('access')
    if access not in {'public', 'login'}:
        raise error('请明确填写权限：public 或 login。')
    questions = value.get('questions')
    if type(questions) is not list or not 1 <= len(questions) <= 80:
        raise error('问卷需要 1 至 80 道题目。')
    result = []; previous = {}
    for item in questions:
        if type(item) is not dict or set(item) - {'title', 'kind', 'choices', 'required', 'identity', 'description', 'min', 'max', 'step', 'precision', 'show_when', 'finish_on', 'fields', 'rows', 'format', 'layout'}:
            raise error('题目字段无效。')
        kind = item.get('kind'); identity = item.get('identity')
        if kind not in KINDS:
            raise error('当前问卷工具支持填空、单选、多选、数字、单行数字表格和矩阵单选题。')
        required = item.get('required', True)
        if type(required) is not bool:
            raise error('required 必须是布尔值。')
        question = {'title': text(item.get('title'), 500, '题目标题'), 'kind': kind, 'required': required}
        if item.get('description'):
            question['description'] = text(item['description'], 5000, '题目说明')
        question.update(validate_compound(item, text))
        if 'layout' in item:
            question['layout'] = deepcopy(item['layout'])
        if 'format' in item:
            if kind != 'short_text' or item.get('identity') or type(item['format']) is not str or item['format'] not in NUMERIC_FORMATS:
                raise error('format仅用于普通短填空的固定数字校验。')
            question['format'] = item['format']
        if kind == 'number':
            for field in ('min', 'max', 'step'):
                if field in item:
                    numeric = item[field]
                    if type(numeric) not in {int, float} or not math.isfinite(numeric) or field == 'step' and numeric <= 0:
                        raise error('数字题 ' + field + ' 必须是有限数值，步长必须大于零。')
                    question[field] = numeric
            precision = item.get('precision', 0)
            if type(precision) is not int or not 0 <= precision <= 6:
                raise error('数字题 precision 必须是 0 至 6 的整数。')
            question.update(step=item.get('step', 1), precision=precision)
            if 'min' in question and 'max' in question and question['min'] > question['max']:
                raise error('数字题最小值不能大于最大值。')
        elif any(field in item for field in ('min', 'max', 'step', 'precision')):
            raise error('数字限制仅用于 number 题型。')
        if identity:
            if identity not in IDENTITIES or kind != 'short_text' or access != 'login':
                raise error('个人信息自动填充只用于需要登录的短填空题；公开问卷请使用普通填空。')
            question['identity'] = identity
        if kind in {'single_choice', 'multiple_choice'}:
            options = item.get('choices')
            if type(options) is not list or not 2 <= len(options) <= 80:
                raise error('选择题需要 2 至 80 个选项。')
            question['choices'] = [text(option, 500, '选项') for option in options]
            description, choices = choice_details(question.get('description', ''), question['choices'])
            question['choices'] = [text(option, 500, '选项') for option in choices]
            if description: question['description'] = description
            else: question.pop('description', None)
            if len(set(question['choices'])) != len(options):
                raise error('选择题不能有重复选项。')
        elif kind != 'matrix_single_choice' and item.get('choices'):
            raise error('填空题不能指定选项。')
        question.update(validate_logic(dict(item, **question, input_choices=item.get('choices', [])), previous))
        result.append(question)
        previous[question['title']] = dict(question, input_choices=item.get('choices', []))
    if len({q['title'] for q in result}) != len(result):
        raise error('本工具要求题目标题唯一，避免更新时误认题目。')
    validate_layout(result)
    constraints = validate_constraints(value.get('constraints'), result)
    description = value.get('description', '')
    if type(description) is not str or len(description) > 5000:
        raise error('问卷说明格式无效。')
    normalized = {'title': title, 'access': access, 'questions': result, 'description': plain_text(description)}
    if constraints is not None:
        normalized['constraints'] = constraints
    return normalized


def ordered(questions):
    return sorted((q for q in questions if not q.get('deleted')), key=lambda q: (q.get('row', 0), q.get('col', 0)))


def question_summary(q):
    option = q.get('option') or {}
    kind = {1: 'long_text' if option.get('multiline') else 'short_text', 3: 'single_choice', 2: 'multiple_choice', 5: 'number', 8: 'numeric_fields', 10: 'matrix_single_choice'}.get(q.get('type'), 'unsupported')
    result = {'title': plain_text(q.get('title', '')), 'kind': kind, 'required': bool(q.get('required')), 'question_id': q['id']}
    if q.get('type') in {2, 3}:
        result['choices'] = [plain_text(i.get('title', '')) for i in option.get('items', [])]
    if q.get('type') in {8, 10}:
        try:
            result.update(compound_summary(q))
        except CampusWebError:
            result['kind'] = 'unsupported'
    if q.get('description'):
        result['description'] = plain_text(q['description'])
    if q.get('type') == 5:
        result.update(step=option.get('step', 1), precision=option.get('precision', 0))
        if option.get('limit_min'): result['min'] = option.get('min')
        if option.get('limit_max'): result['max'] = option.get('max')
    if q.get('type') == 1 and not option.get('multiline'):
        numeric_format = next((name for name, pattern in NUMERIC_FORMATS.items() if pattern == option.get('regex')), None)
        if numeric_format:
            result['format'] = numeric_format
    if option.get('auto_fill'):
        result['identity'] = option['auto_fill']
    return result


def question_summaries(questions, *, strict=False):
    previous = {}; result = []
    active = ordered(questions)
    custom_layout = any(q.get('row') != i + 1 or q.get('col') != 1 or q.get('width') != 24 for i, q in enumerate(active))
    for question in active:
        value = question_summary(question)
        if strict and value['kind'] == 'unsupported':
            raise error('既有问卷包含不支持的题型或复合字段配置，不能整体重写。')
        try:
            groups = read_logic(question, previous)
            if groups: value['show_when'] = groups
        except CampusWebError:
            if strict: raise
            value['logic_supported'] = False
        if custom_layout:
            value['layout'] = {key: question.get(key) for key in ('row', 'col', 'width')}
        result.append(value); previous[question['id']] = question
    return result


def revision(meta, questions):
    fields = {k: meta.get(k) for k in ('id', 'name', 'description', 'permission', 'setting', 'status', 'submit_count', 'row_count')}
    return hashlib.sha256(json.dumps([fields, ordered(questions)], ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()[:24]


def make_plan(design, meta, existing):
    """保留题目ID与旧选项值，未表达的字段保留；已有答卷不允许结构修改。"""
    old = ordered(existing)
    question_summaries(old, strict=True)
    if any(q.get('type') not in {1, 2, 3, 5, 8, 10} for q in old):
        raise error('既有问卷包含本工具尚不支持的题型，不能整体重写。')
    by_title = {plain_text(q.get('title', '')): q for q in old}
    if len(by_title) != len(old):
        raise error('既有问卷有重复题目标题，不能自动匹配更新。')
    used = {q['id'] for q in existing}; output = []; retained = set()
    for position, item in enumerate(design['questions']):
        previous = by_title.get(item['title'])
        code = KINDS[item['kind']]
        if previous and previous['type'] != code:
            raise error('同名题目题型不同，请先核对原问卷。')
        if previous:
            q = deepcopy(previous); retained.add(q['id']); q.pop('new', None)
        else:
            qid = secrets.randbelow(9_999_998) + 1
            while qid in used: qid = secrets.randbelow(9_999_998) + 1
            used.add(qid); q = {'id': qid, 'new': True}
        q.update(type=code, **item.get('layout', dict(row=position+1, col=1, width=24)), title=item['title'], required=item['required'])
        q['description'] = item.get('description', '')
        q.setdefault('hint', '请输入' if code == 1 else '请选择')
        option = q.setdefault('option', {})
        if code == 1:
            option.update(multiline=item['kind'] == 'long_text', editable=True, type=0, auto_fill=item.get('identity', ''))
            option.setdefault('max_length', 0); option.setdefault('line_height', 4); option.setdefault('unique', False)
            if 'format' in item:
                option['regex'] = NUMERIC_FORMATS[item['format']]
                q['hint'] = '请输入数字'
        elif code == 5:
            q['hint'] = '请输入数字'
            option.update(limit_min='min' in item, min=item.get('min', 0), limit_max='max' in item, max=item.get('max', 100),
                          step=item['step'], precision=item['precision'], is_percent=False)
        elif code in {8, 10}:
            compile_compound(item, q)
        else:
            prior = {plain_text(i.get('title', '')): i for i in option.get('items', [])}
            # 仅为旧备注中明确重复的选项说明保留原value，避免格式修复生成新选项。
            _, annotated = choice_details(plain_text((previous or {}).get('description', '')), list(prior))
            for original, annotated_title in zip(list(prior), annotated):
                if annotated_title != original: prior.setdefault(annotated_title, prior[original])
            values = [int(i['value'][6:]) for i in option.get('items', []) if re.fullmatch(r'option[0-9]+', str(i.get('value')))]
            next_value = max(values, default=0) + 1; options = []
            for title in item['choices']:
                entry = deepcopy(prior.get(title))
                if entry is None:
                    entry = {'title': title, 'value': 'option' + str(next_value), 'count': 0}; next_value += 1
                entry['title'] = title
                options.append(entry)
            option.update(items=options, type=1, vertical=True, direction=0, add_other=False, other_allow_nil=False, default=None)
            if code == 2: option.update(min=1 if item['required'] else 0, max=len(options))
        output.append(q)
    compile_logic(design, output)
    question_summaries(output, strict=True)
    removed = [dict(q, deleted=True) for q in old if q['id'] not in retained]
    if meta.get('status') == 1 and not meta.get('submit_count', 0):
        raise error('问卷正在收集中，请先暂停收集，再使用最新revision保存结构修改。', 'collecting')
    if meta.get('submit_count', 0):
        before = question_summaries(old); after = question_summaries(output)
        if before != after:
            raise error('该问卷已有答卷，结构化保存拒绝修改题目或选项，以保护已收答案。', 'data_loss')
    permission = deepcopy(meta.get('permission') or {})
    permission.update(permission=0 if design['access'] == 'public' else 1, auto_record_info=design['access'] == 'login')
    setting = deepcopy(meta.get('setting') or {})
    setting.setdefault('show_submit_btn', True)
    if design['access'] == 'public':
        setting.update(only_allow_once=False, can_revoke=False, watermark_enable=False)
    fields = {'id': meta['id'], 'name': design['title'], 'description': '<p>' + html.escape(design['description']).replace('\n', '<br/>') + '</p>',
              'attachment_ids': meta.get('attachment_ids', []), 'permission': permission, 'setting': setting,
              'row_count': max(q['row'] for q in output)}
    return fields, output + removed


class QuestionnaireService:
    def __init__(self, provider):
        self.provider = provider; self.lock = threading.RLock()

    def request(self, profile, action, qid=None, body=None):
        command = {'operation': 'survey_request', 'action': action}
        if qid is not None: command['questionnaire_id'] = identifier(qid)
        if body is not None: command['body'] = body
        result = self.provider().rpc('questionnaire', profile, command)
        if result.get('status') != 'ok':
            raise error('问卷接口未就绪，请先在应用问卷页面完成登录。', 'authentication')
        return result['data']

    def show(self,profile,qid,surface):
        try:
            self.provider().rpc('questionnaire',profile,{'operation':'survey_view','questionnaire_id':qid,'surface':surface})
            return True
        except CampusWebError:return False

    def raw(self, profile, qid):
        meta = self.request(profile, 'metadata', qid)
        questions = self.request(profile, 'questions', qid)
        if type(meta) is not dict or meta.get('id') != qid or type(questions) is not list:
            raise error('问卷平台返回的数据格式不匹配。', 'protocol')
        return meta, questions

    def read(self, profile, qid):
        meta, questions = self.raw(profile, identifier(qid))
        alias = meta.get('alias'); fill = BASE + '/q/' + alias if type(alias) is str and re.fullmatch(r'[A-Za-z0-9_-]+', alias) else None
        active = ordered(questions)
        layout_valid = grid_valid(active, meta.get('row_count'))
        summaries = question_summaries(questions)
        blockers = []
        if not layout_valid:
            blockers.append('题目布局或总行数无效。')
        placeholders = ('【本轮卡费】', '【本轮杯价】')
        for question in summaries:
            contents = (question['title'], question.get('description', ''), *question.get('choices', []),
                        *question.get('rows', []), *(field['title'] for field in question.get('fields', [])))
            if any(token in content for token in placeholders for content in contents):
                blockers.append(question['title'] + '包含未替换的价格占位符。')
        return {'questionnaire_id': qid, 'title': meta.get('name'), 'revision': revision(meta, questions),
                'access': 'public' if (meta.get('permission') or {}).get('permission') == 0 else 'login' if (meta.get('permission') or {}).get('permission') == 1 else 'restricted',
                'published': meta.get('status') == 1, 'answer_count': meta.get('submit_count', 0),
                'questions': summaries, 'publish_ready': not blockers, 'publish_blockers': blockers, 'edit_url': BASE + '/questionnaire/edit/' + str(qid),
                'fill_url': fill, 'layout_valid': layout_valid, 'verified': True, 'status': 'ready', 'source': 'platform_api'}

    def execute(self, row):
        with self.lock:
            command = row['command']; profile = row['profile']; qid = command.get('questionnaire_id')
            if command['operation'] == 'survey_publish':
                before = self.read(profile, qid)
                if before['revision'] != command['revision']:
                    raise error('问卷在确认前已改变，请重新读取后发布。', 'conflict')
                if not before['questions'] or not before['layout_valid']: raise error('问卷为空或布局无效，不能发布。')
                if before['publish_blockers']: raise error('；'.join(before['publish_blockers']))
                if before['published']: return dict(before,status='verified',saved=True,browser_shown=self.show(profile,qid,'fill'))
                self.request(profile, 'release', qid)
                after = self.read(profile, qid)
                if not after['published'] or not after['fill_url']:
                    raise error('发布请求已发出，但服务器未确认收集状态和填写链接。', 'verification')
                return dict(after, status='verified', saved=True, browser_shown=self.show(profile,qid,'fill'))
            design = command['design']
            if qid is None:
                created = self.request(profile, 'create')
                qid = identifier(created.get('id') if type(created) is dict else created)
                # 写入前先记录新编号；任何后续失败都只能续用该编号，不能再建一份。
                command['questionnaire_id'] = qid; row['changes']['问卷编号'] = str(qid)
                meta, old = self.raw(profile, qid)
            else:
                meta, old = self.raw(profile, qid)
                if revision(meta, old) != command.get('revision'):
                    raise error('问卷在确认前已改变，请重新读取后保存。', 'conflict')
            fields, questions = make_plan(design, meta, old)
            self.request(profile, 'save_questions', qid, questions)
            self.request(profile, 'save_metadata', qid, fields)
            after = self.read(profile, qid)
            expected = [{k:v for k,v in q.items() if k!='question_id'} for q in question_summaries(questions)]
            actual = [{k: v for k, v in q.items() if k != 'question_id'} for q in after['questions']]
            if actual != expected or after['title'] != design['title'] or after['access'] != design['access'] or not after['layout_valid']:
                raise error('保存请求已发出，服务器回读与设计不一致；请读取该编号继续核对。', 'verification')
            return dict(after, status='verified', saved=True, browser_shown=self.show(profile,qid,'edit'))


def tool_schemas():
    question = {'type': 'object', 'additionalProperties': False, 'required': ['title', 'kind', 'required'], 'properties': {
        'title': {'type': 'string', 'maxLength': 500}, 'kind': {'type': 'string', 'enum': list(KINDS)},
        'description': {'type': 'string', 'maxLength': 5000, 'description': '纯文本备注，仅补充答题说明。不写HTML/Markdown标签，不重复列出选项；选项解释写在choices对应文字中。'},
        'min': {'type': 'number'}, 'max': {'type': 'number'}, 'step': {'type': 'number', 'exclusiveMinimum': 0},
        'precision': {'type': 'integer', 'minimum': 0, 'maximum': 6},
        'format': {'type': 'string', 'enum': list(NUMERIC_FORMATS), 'description': '仅short_text普通填空，使用固定数字校验；无需表格。生活费hundreds，在校days_120，杯数nonnegative_integer，金额nonnegative_decimal。'},
        'layout': {'type': 'object', 'additionalProperties': False, 'required': ['row', 'col', 'width'], 'description': '可选原生24列响应布局，1起始。使用时整份每题都提供，按行列顺序、连续不重叠。两组各4项可分两行，每行col=1/7/13/19、width=6；手机自动每项独占一行。', 'properties': {'row': {'type': 'integer', 'minimum': 1, 'maximum': 80}, 'col': {'type': 'integer', 'minimum': 1, 'maximum': 24}, 'width': {'type': 'integer', 'minimum': 1, 'maximum': 24}}},
        'required': {'type': 'boolean'}, 'choices': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 80},
        'fields': {'type': 'array', 'minItems': 2, 'maxItems': 20, 'description': '仅用户明确要可编辑表格时使用；普通多项填空不得用此题型，应拆成short_text+format+layout。此题型显示行号、表格操作和横向滚动。', 'items': {'type': 'object', 'additionalProperties': False, 'required': ['title', 'format'], 'properties': {'title': {'type': 'string', 'maxLength': 500}, 'format': {'type': 'string', 'enum': list(NUMERIC_FORMATS)}}}},
        'rows': {'type': 'array', 'minItems': 2, 'maxItems': 80, 'items': {'type': 'string', 'maxLength': 500}, 'description': '仅matrix_single_choice：每行从choices中单选；不设置默认选择。'},
        'identity': {'type': 'string', 'enum': sorted(IDENTITIES), 'description': '仅login问卷短填空可绑定校内身份自动填充；公开问卷省略。'},
        'show_when': {'type': 'array', 'maxItems': 16, 'description': '条件组之间为或，组内条件为且；只引用前面选择题的准确标题和选项。空数组取消显示条件。', 'items': {'type': 'array', 'minItems': 1, 'maxItems': 16, 'items': {'type': 'object', 'additionalProperties': False, 'required': ['question','operator','choice'], 'properties': {'question': {'type':'string'}, 'operator': {'type':'string','enum':['equals','includes','not_equals']}, 'choice': {'type':'string'}}}}},
        'finish_on': {'type': 'array', 'minItems': 1, 'maxItems': 80, 'items': {'type':'string'}, 'description': '选择这些选项后跳过所有后续题，保留提交按钮；不会自动提交。只用于选择题。'}}}
    shared = {'profile': {'type': 'string', 'enum': ['default', 'secondary']}, 'questionnaire_id': {'type': 'integer', 'minimum': 1}, 'revision': {'type': 'string', 'pattern': '^[a-f0-9]{24}$'}}
    definitions = {
        'campus_survey_read': ('通过应用当前问卷登录会话读取指定问卷的服务器保存状态、题目、选项、必填、权限、revision及publish_blockers。优先于反复读取编辑器控件。', {'profile': shared['profile'], 'questionnaire_id': shared['questionnaire_id'], 'record_history': {'type':'boolean','description':'显式为true时，将本次服务器核验保存到当前真实会话的应用操作回执；不创建模型回复或提交答卷。'}}, ['questionnaire_id']),
        'propose_campus_survey_save': ('结构化保存整份问卷。新建省略编号；修改须先read取得编号和revision。full直接执行，confirm等待卡片。服务器回读verified且saved才代表保存成功，默认不发布。已有答卷拒绝结构修改，失败后沿用返回的编号，不重复新建。', {**shared, 'summary': {'type':'string','maxLength':500,'description':'可选任务摘要，不影响题目设计或执行权限。'}, 'design': {'type': 'object', 'additionalProperties': False, 'required': ['title', 'access', 'questions'], 'properties': {
            'constraints': {'type': 'object', 'additionalProperties': False, 'description': '把用户明确的外观及跳转要求列为保存前硬约束。要求非表格填空时plain_inputs=true；列出必须条件显示的全部题目标题，拒绝仅写文字提示的假跳转。', 'properties': {'plain_inputs': {'type': 'boolean'}, 'conditional_questions': {'type': 'array', 'minItems': 1, 'maxItems': 80, 'items': {'type': 'string'}}}},
            'title': {'type': 'string', 'maxLength': 200}, 'description': {'type': 'string', 'maxLength': 5000}, 'access': {'type': 'string', 'enum': ['public', 'login']},
            'questions': {'type': 'array', 'items': question, 'minItems': 1, 'maxItems': 80}}}}, ['design']),
        'propose_campus_survey_publish': ('发布用户已授权的指定问卷；使用read返回的最新编号和revision。full直接执行，confirm等待卡片。回读published=true及fill_url才能报告可发放。不会发送邀请或提交答卷。', shared, ['questionnaire_id', 'revision'])}
    return [{'type': 'function', 'function': {'name': name, 'description': desc, 'parameters': {'type': 'object', 'additionalProperties': False, 'properties': props, 'required': required}}} for name, (desc, props, required) in definitions.items()]
