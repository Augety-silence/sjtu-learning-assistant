"""原生单行数字表格与矩阵单选；只编译固定校验格式，保留回答字段标识。"""
from copy import deepcopy
from .campus_web import CampusWebError
from .campus_survey_text import plain_text

NUMERIC_FORMATS = {
    'positive_integer': r'^[1-9][0-9]*$',
    'integer_min4': r'^(?:[4-9]|[1-9][0-9]+)$',
    'nonnegative_integer': r'^(?:0|[1-9][0-9]*)$',
    'nonnegative_decimal': r'^(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$',
    'hundreds': r'^(?:0|[1-9][0-9]*00)$',
    'days_120': r'^(?:0|[1-9][0-9]?|1[01][0-9]|120)$',
}


def invalid(message):
    return CampusWebError(message, category='invalid_params')


def labels(values, name, normalize):
    if type(values) is not list or not 2 <= len(values) <= 80:
        raise invalid(name + '需要2至80项。')
    result = [normalize(value, 500, name) for value in values]
    if len(set(result)) != len(result):
        raise invalid(name + '不能重复。')
    return result


def validate_compound(item, normalize):
    kind = item['kind']
    if kind == 'numeric_fields':
        if 'rows' in item or 'choices' in item:
            raise invalid('数字表格不能指定矩阵行或选项。')
        fields = item.get('fields')
        if type(fields) is not list or not 2 <= len(fields) <= 20:
            raise invalid('数字表格需要2至20个字段。')
        result = []
        for field in fields:
            if type(field) is not dict or set(field) != {'title', 'format'}:
                raise invalid('数字字段只能指定title和format。')
            if type(field['format']) is not str or field['format'] not in NUMERIC_FORMATS:
                raise invalid('数字字段format不支持。')
            result.append({'title': normalize(field['title'], 500, '数字字段'), 'format': field['format']})
        if len({field['title'] for field in result}) != len(result):
            raise invalid('数字字段不能重复。')
        return {'fields': result}
    if kind == 'matrix_single_choice':
        if 'fields' in item:
            raise invalid('矩阵单选不能指定数字字段。')
        return {'rows': labels(item.get('rows'), '矩阵行', normalize),
                'choices': labels(item.get('choices'), '矩阵选项', normalize)}
    if 'fields' in item or 'rows' in item:
        raise invalid('fields和rows仅用于对应的复合题型。')
    return {}


def entries(values, key):
    if type(values) is not list or not 2 <= len(values) <= 80:
        raise invalid('不支持的既有复合题配置。')
    titles = [plain_text(value.get('title', '')) for value in values if type(value) is dict]
    identifiers = [value.get(key) for value in values if type(value) is dict]
    if (len(titles) != len(values) or any(not title for title in titles)
            or len(set(titles)) != len(titles)
            or any(type(value) is not str or not value for value in identifiers)
            or len(set(identifiers)) != len(identifiers)):
        raise invalid('不支持的既有复合题字段标识。')
    return titles


def compound_summary(question):
    option = question.get('option') or {}
    if question['type'] == 8:
        if option.get('max_rows') != 1:
            raise invalid('不支持的既有表格行数。')
        columns = option.get('columns')
        titles = entries(columns, 'dataIndex')
        if len(columns) > 20:
            raise invalid('不支持的既有数字字段数量。')
        formats = {pattern: name for name, pattern in NUMERIC_FORMATS.items()}
        fields = []
        for title, column in zip(titles, columns):
            pattern = column.get('regex')
            if (type(pattern) is not str or pattern not in formats or column.get('select')
                    or bool(column.get('required')) != bool(question.get('required'))):
                raise invalid('不支持的既有数字字段格式。')
            fields.append({'title': title, 'format': formats[pattern]})
        return {'fields': fields}
    if option.get('default') not in (None, [], {}):
        raise invalid('不支持的既有矩阵默认选择。')
    return {'rows': entries(option.get('items'), 'value'),
            'choices': entries(option.get('columns'), 'value')}


def preserve_entries(old, titles, key, prefix):
    prior = {plain_text(entry.get('title', '')): entry for entry in old}
    used = {entry[key] for entry in old}
    output = []; number = 1
    for title in titles:
        entry = deepcopy(prior.get(title))
        if entry is None:
            while prefix + str(number) in used:
                number += 1
            code = prefix + str(number); used.add(code)
            entry = {key: code}
        entry['title'] = title
        output.append(entry)
    return output


def compile_compound(item, question):
    option = question.setdefault('option', {})
    if question['type'] == 8:
        columns = preserve_entries(option.get('columns', []),
                                   [field['title'] for field in item['fields']], 'dataIndex', 'field')
        for field, column in zip(item['fields'], columns):
            column.update(required=item['required'], regex=NUMERIC_FORMATS[field['format']])
        option.update(columns=columns, max_rows=1)
        question['hint'] = '请填写各项数字'
    else:
        option.update(columns=preserve_entries(option.get('columns', []), item['choices'], 'value', 'option'),
                      items=preserve_entries(option.get('items', []), item['rows'], 'value', 'row'),
                      default=None)
        question['hint'] = '请每行选择一项'
