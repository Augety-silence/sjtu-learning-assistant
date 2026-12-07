"""本地文本脱敏与短期加密保管。模型与会话历史只接触引用，真实值供本机配置执行恢复。"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from urllib.parse import unquote

from cryptography.fernet import Fernet
from .mcp_config_fields import credential_args, PLACEHOLDERS

REF = re.compile(r"^\[masked_config_[a-f0-9]{32}\]$")
REF_IN_TEXT = re.compile(r"\[masked_config_[a-f0-9]{32}\]")
SECRET_FIELD = re.compile(r"^(?:(?:[a-z0-9_-]+[_-])?api[_ -]?key|key|(?:[a-z0-9_-]+[_-])?token|password|passwd|(?:[a-z0-9_-]+[_-])?secret(?:[_-]?key)?|appSecret|clientSecret|userAccessToken|accessToken|secretKey|credential|authorization|access[_ -]?token|client[_ -]?secret|密钥|密码|口令)$", re.I)
LABEL = re.compile(r'''(?P<label>(?<![A-Za-z0-9_])["']?(?:(?:[a-z0-9_]+_)?api[_ -]?key|(?:[a-z0-9_]+_)?token|(?:[a-z0-9_]+_)?secret|key|password|passwd|credential|authorization|密钥|密码|口令)["']?\s*(?:[:：=]|是|为|改成|改为|换成|换为|\s)\s*)(?P<value>"[^"\r\n]+"|'[^'\r\n]+'|(?:(?:Bearer|Basic)\s+)?[^\s,，。；;}&<>]+)''', re.I)
TOKEN = re.compile(r"(?<![\w])(?:sk-[A-Za-z0-9_-]{8,}|tvly-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|AIza[A-Za-z0-9_-]{30,}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)(?![\w])")
BEARER = re.compile(r"(?i)(Bearer\s+)([A-Za-z0-9._~+/=-]{8,})")
URL_AUTH = re.compile(r"(https?://)([^\s/@]+(?::[^\s/@]*)?)(@)", re.I)
CONFIG_INTENT = re.compile(r"配置|密钥|API|设置.*(?:模型|接口|网址)|(?:api[_ -]?key|password|token)\s*[:=]", re.I)
CONFIG_CHANGE = re.compile(r'\[masked_config_|(?:配置|设置|修改|更换|换成|改成|改为).{0,24}(?:模型|接口|密钥|key|token|密码|API)|(?:模型|接口|密钥|key|token|密码|API).{0,24}(?:配置|设置|修改|更换|换成|改成|改为)', re.I)
SETTING_TARGET = re.compile(r"模型|接口|API|ASR|语音(?:输入|识别|来源|服务)|转写(?:来源|服务)|转录(?:来源|服务)|主题|外观|字号|字体|回复语言|发送快捷键|代码行号|附件上下文|活动面板|自动下载|分类归档|归档分类|跳过.{0,8}课程|课程.{0,8}跳过|(?:浏览器|网页).{0,8}(?:权限|访问)|系统(?:配置|设置)", re.I)
SETTING_ACTION = re.compile(r"配置|设置|修改|更换|换成|改成|改为|切换|切到|调整|开启|启用|关闭|禁用|关掉", re.I)
SETTING_STATE = re.compile(r"当前|现在|目前|生效|已保存|正在使用|用的是|使用的是|哪家|哪个来源|什么模型|配置(?:详情|内容|状态)|设置(?:详情|内容|状态)", re.I)


def is_system_config_query(text: str) -> bool:
    from .mcp_config_assistant import config_intent
    if config_intent(text):
        return False
    """本机实际配置查询区别于用法指南和外部产品研究。"""
    if re.search(r"在线(?:搜索|检索)|联网(?:搜索|检索)|网上|官网文档", text, re.I):
        return False
    if re.search(r"问卷|题目|题型", text) and not re.search(r"(?:浏览器|网页).{0,8}(?:权限|访问)", text):
        return False
    return "get_system_config" in text or bool(SETTING_TARGET.search(text) and SETTING_STATE.search(text))


def is_system_config_change(text: str) -> bool:
    """带凭据引用的配置请求优先，纯入口和用法问句仍读取应用指南。"""
    from .mcp_config_assistant import config_intent
    if config_intent(text):
        return False
    if REF_IN_TEXT.search(text):
        return True
    if re.search(r"在线(?:搜索|检索)|联网(?:搜索|检索)|网上|官网文档", text, re.I):
        return False
    if re.search(r"在哪|哪里|哪儿|入口|路径|使用方法|教程|(?:如何|怎么|怎样).{0,12}(?:配置|设置)", text):
        return False
    if re.search(r"问卷|题目|题型", text) and not re.search(r"(?:浏览器|网页).{0,8}(?:权限|访问)", text):
        return False
    if re.search(r"(?:语音|转写|转录).{0,8}(?:结果|文字|正文)", text) and not re.search(r"来源|服务|接口|模型|配置", text):
        return False
    return bool(CONFIG_CHANGE.search(text) or (SETTING_TARGET.search(text) and SETTING_ACTION.search(text)))


class SensitiveConfigError(ValueError):
    pass


class SensitiveConfigVault:
    """进程内随机密钥；未确认的密钥不落盘，重启/过期后必须重新输入。"""
    def __init__(self, *, clock=time.monotonic, ttl=3600):
        self.clock, self.ttl = clock, ttl
        self.lock = threading.RLock()
        self.cipher = None
        self.entries = {}

    def _prune(self):
        now = self.clock()
        for ref, row in list(self.entries.items()):
            if row["expires"] <= now:
                del self.entries[ref]

    def _open(self, row):
        return self.cipher.decrypt(row["sealed"]).decode("utf-8")

    def seal(self, scope, value):
        if REF.fullmatch(value):
            with self.lock:
                self._prune()
                row = self.entries.get(value)
                if row is None or row["scope"] != scope or row.get("revoked"):
                    raise SensitiveConfigError("密钥引用已过期或不属于当前会话，请重新输入配置。")
                return value
        if not value or len(value.encode("utf-8")) > 8192:
            raise SensitiveConfigError("敏感配置值不能为空或过长，请在系统设置中输入。")
        with self.lock:
            self._prune()
            if self.cipher is None:
                self.cipher = Fernet(Fernet.generate_key())
            for ref, row in self.entries.items():
                if row["scope"] == scope and not row.get('revoked') and row["target"] is None and self._open(row) == value:
                    return ref
            if len(self.entries) >= 256:
                raise SensitiveConfigError("暂存配置已达上限，请先确认或放弃已有提议。")
            ref = "[masked_config_" + uuid.uuid4().hex + "]"
            self.entries[ref] = dict(scope=scope, sealed=self.cipher.encrypt(value.encode("utf-8")), expires=self.clock()+self.ttl, target=None)
            return ref

    def mask_text(self, scope, text, *, trusted=False):
        # 已知值即使出现在无标签正文、网址或旧历史中，也替换；不修改引用。
        with self.lock:
            self._prune()
            known = sorted(((self._open(row), ref) for ref, row in self.entries.items()), key=lambda item: -len(item[0]))
        storage_scope = scope if trusted else "untrusted:" + scope
        parts = re.split(r'(\[masked_config_[a-f0-9]{32}\])',text)
        for index in range(0,len(parts),2):
            for value, ref in known:
                if len(value)>=8 and value in parts[index]:
                    parts[index]=parts[index].replace(value,self.seal(storage_scope,value))
        text=''.join(parts)
        def labelled(match):
            value = match["value"]
            quote = value[0] if value[0] in "\"'" and value[-1] == value[0] else ""
            raw = value[1:-1] if quote else value
            prefix = "Bearer " if raw.lower().startswith("bearer ") else ""
            raw = raw[len(prefix):]
            if not raw or REF.fullmatch(raw) or raw in ("你的密钥", "your-api-key", "your-api-key-here", "<your-api-key>"):
                return match[0]
            return match["label"] + quote + prefix + self.seal(storage_scope, raw) + quote
        text = LABEL.sub(labelled, text)
        text = URL_AUTH.sub(lambda m: m[1]+self.seal(storage_scope, unquote(m[2]))+m[3], text)
        text = BEARER.sub(lambda m: m[1]+self.seal(storage_scope, m[2]), text)
        return TOKEN.sub(lambda m: self.seal(storage_scope, m[0]), text)

    def safe(self, scope, value, *, trusted=False):
        if isinstance(value, str):
            if value.lstrip().startswith(("{", "[")):
                try:
                    parsed = json.loads(value)
                except (ValueError, TypeError):
                    pass
                else:
                    if isinstance(parsed, (dict, list)):
                        return json.dumps(self.safe(scope, parsed, trusted=trusted), ensure_ascii=False, separators=(",", ":"))
            # 会话正文中的 MCP JSON 也按结构解析，避免 args 内无标签凭据漏出。
            if 'mcpServers' in value:
                decoder = json.JSONDecoder()
                for match in list(re.finditer(r'\{', value))[:64]:
                    try:
                        parsed, length = decoder.raw_decode(value[match.start():])
                    except ValueError:
                        continue
                    if isinstance(parsed, dict) and isinstance(parsed.get('mcpServers'), dict):
                        safe_config = json.dumps(self.safe(scope, parsed, trusted=trusted), ensure_ascii=False)
                        return (self.mask_text(scope, value[:match.start()], trusted=trusted) + safe_config
                                + self.mask_text(scope, value[match.start()+length:], trusted=trusted))
            return self.mask_text(scope, value, trusted=trusted)
        if isinstance(value, dict):
            prepared = dict(value)
            headers=prepared.get('headers')
            if (isinstance(headers,dict) and all(isinstance(item,str) for item in headers.values())
                    and headers.get('type') not in ('object','array','string','number','integer','boolean','null')):
                prepared['headers']={key:self.seal(scope if trusted else 'untrusted:'+scope,item)
                                     if isinstance(item,str) and item and item not in PLACEHOLDERS and not REF.fullmatch(item)
                                     else item for key,item in headers.items()}
            if isinstance(prepared.get('args'), list):
                args = list(prepared['args'])
                for index, prefix, secret in credential_args(args):
                    if secret and secret not in PLACEHOLDERS and not REF.fullmatch(secret):
                        args[index] = prefix + self.seal(scope if trusted else 'untrusted:'+scope, secret)
                prepared['args'] = args
            return {key: self.seal(scope if trusted else "untrusted:"+scope, item) if SECRET_FIELD.fullmatch(str(key)) and isinstance(item, str) and item and item not in PLACEHOLDERS and not REF.fullmatch(item) else self.safe(scope, item, trusted=trusted) for key, item in prepared.items()}
        if isinstance(value, (tuple, list)):
            return [self.safe(scope, item, trusted=trusted) for item in value]
        return value

    def bind(self, scope, ref, target):
        with self.lock:
            self._prune()
            row = self.entries.get(ref)
            if row is None or row["scope"] != scope or row.get("revoked"):
                raise SensitiveConfigError("密钥引用已过期或不属于当前会话，请重新输入配置。")
            if row["target"] not in (None, target):
                raise SensitiveConfigError("该密钥已用于另一类配置，请重新提供对应凭据。")
            row["target"] = target

    def resolve(self, scope, ref, target):
        with self.lock:
            self.bind(scope, ref, target)
            return self._open(self.entries[ref])

    def available(self,scope,ref,target):
        with self.lock:
            self._prune()
            row=self.entries.get(ref)
            return bool(row and row['scope']==scope and not row.get('revoked') and row['target'] in (None,target))

    def forget(self, ref):
        with self.lock:
            if ref in self.entries:
                self.entries[ref]["revoked"] = True

    def close(self):
        with self.lock:
            self.entries.clear()
            self.cipher = None


class MaskedAIClient:
    """在每次模型调用前过滤消息/工具上下文，保留正常 HTTP 鉴权。"""
    def __init__(self, client, vault, scope):
        self.client, self.vault, self.scope = client, vault, scope
        self.model = getattr(client, "model", "unknown")
        # 配置对话整体返回，避免分块输出绕过完整文本脱敏。
        self.supports_streaming = bool(getattr(client, "supports_streaming", callable(getattr(client, "chat_completion_stream", None)))) and not any(row["scope"] == scope for row in vault.entries.values())

    def chat_completion(self, messages, **kwargs):
        return self.vault.safe(self.scope, self.client.chat_completion(self.vault.safe(self.scope, messages), **self.vault.safe(self.scope, kwargs)))

    def chat(self, messages, **kwargs):
        return self.vault.safe(self.scope, self.client.chat(self.vault.safe(self.scope, messages), **self.vault.safe(self.scope, kwargs)))

    def chat_completion_stream(self, messages, **kwargs):
        callback = kwargs.get("on_delta")
        safe_kwargs = self.vault.safe(self.scope, kwargs)
        if callback:
            safe_kwargs["on_delta"] = lambda kind, value: callback(kind, self.vault.safe(self.scope, value))
        return self.vault.safe(self.scope, self.client.chat_completion_stream(self.vault.safe(self.scope, messages), **safe_kwargs))

    def __getattr__(self, name):
        return getattr(self.client, name)
