"""按单次请求预算装配工具；延迟装载仍受本轮授权范围约束。"""
from copy import deepcopy
import json
import re

from ..ai_limits import MAX_CHAT_TOOL_DEFINITIONS, MAX_CHAT_TOOL_DEFINITION_CHARS
from .tools import AgentToolError, ToolExecution

DISCOVER = 'sjtu_discover_tools'


def encoded_size(definitions):
    return len(json.dumps(definitions, ensure_ascii=False))


def fits(definitions):
    return len(definitions) <= MAX_CHAT_TOOL_DEFINITIONS and encoded_size(definitions) <= MAX_CHAT_TOOL_DEFINITION_CHARS


class ToolCatalog:
    def __init__(self, definitions, query=''):
        self.all = {}
        for definition in deepcopy(definitions):
            name = definition['function']['name']
            if name == DISCOVER:
                raise AgentToolError('工具名称与应用工具目录冲突。', retryable=False)
            if name in self.all and self.all[name] != definition:
                raise AgentToolError('存在同名但定义不同的AI工具，请检查MCP配置。', retryable=False)
            self.all[name] = definition
        self.definitions = list(self.all.values())
        self.dynamic = False
        if fits(self.definitions):
            return
        # 描述是说明文字，参数Schema完全保留；普通综合助手无须加载目录。
        for definition in self.all.values():
            description = definition['function'].get('description', '')
            if isinstance(description, str) and len(description) > 160:
                definition['function']['description'] = description[:160] + '…'
        self.definitions = list(self.all.values())
        if fits(self.definitions):
            return
        self.dynamic = True
        self.loader = {'type': 'function', 'function': {'name': DISCOVER,
            'description': '搜索并加载本轮已获授权的工具。query写任务关键词；names可填写目录返回的准确名称。返回的loaded工具可在下一轮调用；需要其他能力时继续搜索。不会执行业务操作。',
            'parameters': {'type': 'object', 'additionalProperties': False,
                'properties': {'query': {'type': 'string', 'maxLength': 200},
                    'names': {'type': 'array', 'maxItems': 8, 'items': {'type': 'string', 'maxLength': 128}},
                    'offset': {'type': 'integer', 'minimum': 0}},}}}
        self.definitions = self._pack(self._rank(query))

    def _rank(self, query):
        tokens = re.findall(r'[a-z0-9_]+|[\u4e00-\u9fff]{1,2}', query.lower())
        def score(name):
            function = self.all[name]['function']
            text = (name + ' ' + function.get('description', '')).lower()
            return sum(token in text for token in tokens)
        return sorted(self.all, key=lambda name: -score(name))

    def _pack(self, names):
        result = [self.loader]
        for name in dict.fromkeys(names):
            candidate = [*result, self.all[name]]
            if fits(candidate):
                result = candidate
        return result

    def discover(self, raw):
        if (type(raw) is not dict or set(raw) - {'query', 'names', 'offset'}
                or type(raw.get('query', '')) is not str or len(raw.get('query', '')) > 200
                or type(raw.get('offset', 0)) is not int or raw.get('offset', 0) < 0):
            raise AgentToolError('工具目录查询参数无效。')
        requested = raw.get('names', [])
        if type(requested) is not list or len(requested) > 8 or any(type(n) is not str or n not in self.all for n in requested):
            raise AgentToolError('只能加载本轮目录中已获授权的准确工具名称。')
        order = self._rank(raw.get('query', ''))
        offset = raw.get('offset', 0)
        page = order[offset:offset + 8]
        names = list(dict.fromkeys([*requested, *page]))
        # 显式选择的单个Schema也必须能合法发送；不能截掉required/enum等约束。
        unavailable = [name for name in names if not fits([self.loader, self.all[name]])]
        selected = [self.all[name] for name in requested if name not in unavailable]
        if not fits([self.loader, *selected]):
            raise AgentToolError('所选工具的参数定义合计过大，请分批加载。', retryable=True)
        self.definitions = self._pack([*requested, *page, *order])
        loaded = [d['function']['name'] for d in self.definitions if d['function']['name'] != DISCOVER]
        result = {'items': [{'name': name, 'description': self.all[name]['function'].get('description', ''),
                             'loaded': name in loaded, 'schema_too_large': name in unavailable} for name in names],
                  'total': len(order), 'next_offset': offset + 8 if offset + 8 < len(order) else None,
                  'loaded': loaded, 'unavailable': unavailable,
                  'note': 'schema_too_large表示单个参数定义超过请求预算，需在MCP服务中精简该定义；本次没有执行业务工具。'}
        return ToolExecution(DISCOVER, result, {'requested': len(requested)}, {'loaded': len(loaded)})

    def fit_current(self, definitions, query=''):
        """后续动态enum等也计入预算；不重新加入已经失败移除的工具。"""
        if fits(definitions):
            return definitions
        replacement = ToolCatalog([d for d in definitions if d['function']['name'] != DISCOVER], query)
        self.all.update(replacement.all)
        if replacement.dynamic:
            self.dynamic, self.loader = True, replacement.loader
        self.definitions = replacement.definitions
        if self.dynamic and not any(d['function']['name'] == DISCOVER for d in self.definitions):
            self.definitions = self._pack([d['function']['name'] for d in self.definitions])
        return self.definitions
