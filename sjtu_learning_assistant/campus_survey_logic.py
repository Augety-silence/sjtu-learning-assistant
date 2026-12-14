"""将题目标题和选项文字编译为平台条件，独立于编辑器与网页控件。"""
from copy import deepcopy
from .campus_web import CampusWebError
from .campus_survey_text import plain_text

OPERATORS = {'equals': 'only_choose', 'includes': 'contains', 'not_equals': 'not_choose'}


def invalid(message):
    return CampusWebError(message, category='invalid_params')


def validate_logic(item, previous):
    result = {}
    if 'show_when' in item:
        groups = item['show_when']
        if type(groups) is not list or len(groups) > 16:
            raise invalid('show_when 必须是条件组数组；组间为或，组内为且。')
        normalized = []
        for group in groups:
            if type(group) is not list or not 1 <= len(group) <= 16:
                raise invalid('每个显示条件组需要1至16个条件。')
            conditions = []
            for condition in group:
                if type(condition) is not dict or set(condition) != {'question', 'operator', 'choice'}:
                    raise invalid('显示条件需要question、operator和choice。')
                if any(type(condition[k]) is not str for k in condition):
                    raise invalid('显示条件字段必须是文字。')
                source = previous.get(plain_text(condition['question']))
                if source is None or source['kind'] not in {'single_choice', 'multiple_choice'}:
                    raise invalid('显示条件只能引用本题之前的选择题标题。')
                choice = plain_text(condition['choice'])
                aliases = dict(zip((plain_text(c) for c in source.get('input_choices', [])), source['choices']))
                choice = aliases.get(choice, choice)
                if condition['operator'] not in OPERATORS or choice not in source['choices']:
                    raise invalid('显示条件运算符或选项不存在。')
                conditions.append(dict(condition, question=source['title'], choice=choice))
            normalized.append(conditions)
        result['show_when'] = normalized
    if 'finish_on' in item:
        choices = item['finish_on']
        if item['kind'] not in {'single_choice', 'multiple_choice'} or type(choices) is not list or not 1 <= len(choices) <= 80:
            raise invalid('finish_on 只能指定选择题的一个或多个结束选项。')
        if any(type(c) is not str for c in choices):raise invalid('结束选项必须是文字。')
        aliases = dict(zip((plain_text(c) for c in item.get('input_choices', [])), item['choices']))
        choices = [aliases.get(plain_text(c), plain_text(c)) for c in choices]
        if any(c not in item['choices'] for c in choices) or len(set(choices)) != len(choices):
            raise invalid('结束选项不存在或重复。')
        result['finish_on'] = list(choices)
    return result


def compile_logic(design, questions):
    previous = {}; stop_conditions = []
    for item, question in zip(design['questions'], questions):
        if 'show_when' in item:
            groups = []
            for group in item['show_when']:
                compiled = []
                for condition in group:
                    source = previous[condition['question']]
                    option = next(o for o in source['option']['items'] if plain_text(o['title']) == condition['choice'])
                    code = OPERATORS[condition['operator']]
                    if code == 'contains' and source['type'] == 3: code = 'only_choose'
                    compiled.append({'question_id': source['id'], 'type': code, 'value': option['value']})
                groups.append(compiled)
            question['visible_logic'] = groups or None
        groups = deepcopy(question.get('visible_logic') or [[]])
        if stop_conditions:
            for group in groups:
                for condition in stop_conditions:
                    if condition not in group: group.append(deepcopy(condition))
            question['visible_logic'] = groups
        previous[item['title']] = question
        for title in item.get('finish_on', []):
            option = next(o for o in question['option']['items'] if plain_text(o['title']) == title)
            stop_conditions.append({'question_id': question['id'], 'type': 'not_choose', 'value': option['value']})


def read_logic(question, previous):
    groups = question.get('visible_logic') or []
    normalized = []
    for group in groups:
        if type(group) is not list: raise invalid('服务器显示条件格式不受支持。')
        conditions = []
        for condition in group:
            if type(condition) is not dict: raise invalid('服务器显示条件格式不受支持。')
            source = previous.get(condition.get('question_id'))
            if source is None or source['type'] not in {2, 3}:
                raise invalid('服务器显示条件引用了无效的前置选择题。')
            choice = next((plain_text(o['title']) for o in source['option']['items'] if o['value'] == condition.get('value')), None)
            operator = next((k for k, v in OPERATORS.items() if v == condition.get('type')), None)
            if choice is None or operator is None: raise invalid('服务器包含未支持的显示条件，不能整体改写。')
            conditions.append({'question': plain_text(source['title']), 'operator': operator, 'choice': choice})
        if conditions: normalized.append(conditions)
    return normalized
