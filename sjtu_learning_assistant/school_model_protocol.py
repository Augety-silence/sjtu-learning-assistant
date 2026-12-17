"""学校表单的固定读取协议；与凭据存储、界面及任务调度独立。"""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

from .ai_keychain import validate_ai_api_key

PORTAL = 'https://my.sjtu.edu.cn'
FORM = 'https://form.sjtu.edu.cn'
MODEL_BASE = 'https://models.sjtu.edu.cn/api/v1'
AUTH_HOSTS = frozenset({'my.sjtu.edu.cn', 'form.sjtu.edu.cn', 'jaccount.sjtu.edu.cn'})
COOKIE_DOMAINS = AUTH_HOSTS | {'sjtu.edu.cn'}


class SchoolModelError(ValueError):
    def __init__(self, message, phase='failed'):
        super().__init__(message)
        self.phase = phase


def account_revision(rows):
    """只使用身份Cookie的指纹；门户会话轮换不误判账号切换。"""
    identity = sorted((r.get('domain'), r.get('value')) for r in rows
                      if r.get('name') == 'JAAuthCookie' and
                      r.get('domain', '').lstrip('.') in {'jaccount.sjtu.edu.cn', 'sjtu.edu.cn'})
    if not identity:
        raise SchoolModelError('请在右侧交我办官方页面登录后重新获取。', 'needs_login')
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


@dataclass(frozen=True)
class Application:
    entry_id: str
    instance_id: str
    sort: float

    def dto(self):
        return {'entry_id': self.entry_id, 'instance_id': self.instance_id}


def applications(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get('entities'), list):
        raise SchoolModelError('申请列表格式无效，请刷新登录状态后重试。')
    result = []
    for row in payload['entities']:
        if not isinstance(row, dict) or not isinstance(row.get('app'), dict) or row['app'].get('code') != 'net_ai_api_apply':
            continue
        uri = row.get('uri')
        try:
            parts = urlsplit(uri) if isinstance(uri, str) else None
            # 实例地址可能是数字，也可能是服务器签发的UUID；不把实例与entry混用。
            match = re.fullmatch(r'/infoplus/form/([0-9]{1,20}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})/render', parts.path) if parts else None
            if not match or parts.scheme != 'https' or parts.hostname != 'form.sjtu.edu.cn' or parts.port not in (None, 443) or parts.username or parts.password or parts.query or parts.fragment:
                continue
            entry_id = str(row.get('entryId') or row.get('entry') or match[1])
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', entry_id):
                entry_id = match[1]
            order = float(row.get('sort') or 0)
            if not math.isfinite(order):continue
            result.append(Application(entry_id, match[1], order))
        except (ValueError, TypeError):
            continue
    return result


class StepMetadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.csrf = ''

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'meta' and values.get('itemscope') == 'csrfToken':
            self.csrf = values.get('content') or ''


def step_metadata(text):
    step = re.search(r'\bformStepId\s*=\s*([0-9]{1,20})\b', text)
    metadata = StepMetadata()
    metadata.feed(text)
    if not step or not metadata.csrf or len(metadata.csrf) > 4096:
        raise SchoolModelError('申请步骤页没有有效数据；请确认审批已完成或重新登录。', 'key_missing')
    return step[1], metadata.csrf


class SchoolApplicationClient:
    """HTTP会话复用WebKit Cookie；不让Agent决定请求地址或执行脚本。"""
    def __init__(self, rows, *, transport=None):
        jar = httpx.Cookies()
        for row in rows:
            domain = row.get('domain', '')
            if domain.lstrip('.') in COOKIE_DOMAINS and all(isinstance(row.get(k), str) for k in ('name', 'value', 'path')):
                jar.set(row['name'], row['value'], domain=domain, path=row['path'])
        self.client = httpx.Client(cookies=jar, transport=transport, timeout=20, follow_redirects=False)
        self.deadline = time.monotonic() + 120

    def close(self):
        self.client.close()

    def request(self, method, url, **kwargs):
        from .ai_classifier import _DeltaCallbackAbort, _RequestWatch

        def check_deadline():
            if time.monotonic() >= self.deadline:
                raise SchoolModelError('学校接口读取超时，请稍后重试。')

        for _ in range(21):
            try:
                parts = urlsplit(str(url))
                allowed = parts.scheme == 'https' and parts.hostname in AUTH_HOSTS and parts.port in (None, 443) and not parts.username and not parts.password
            except ValueError:
                allowed = False
            if not allowed:
                raise SchoolModelError('学校认证跳转地址不受支持，请使用官方页面重新登录。')
            check_deadline()
            try:
                with _RequestWatch(check_deadline) as watch:
                    options = dict(kwargs)
                    options['timeout'] = httpx.Timeout(max(.001, min(20.0, self.deadline - time.monotonic())))
                    options['extensions'] = {'trace': watch.trace}
                    with self.client.stream(method, url, **options) as streamed:
                        watch.response(streamed)
                        chunks, size = [], 0
                        # Redirects need only headers. Closing their body also
                        # prevents an irrelevant large page delaying login.
                        if not streamed.is_redirect:
                            for chunk in streamed.iter_bytes():
                                watch.check()
                                size += len(chunk)
                                if size > 8_000_000:
                                    raise SchoolModelError('学校接口响应超过读取上限。')
                                chunks.append(chunk)
                        watch.check()
                        headers = dict(streamed.headers)
                        # iter_bytes has already decoded Content-Encoding.
                        # Avoid decoding again when creating a buffered reply.
                        headers.pop('content-encoding', None)
                        headers.pop('content-length', None)
                        response = httpx.Response(streamed.status_code, headers=headers,
                            content=b''.join(chunks), request=streamed.request)
            except _DeltaCallbackAbort as abort:
                raise abort.original from None
            except httpx.TimeoutException:
                raise SchoolModelError('学校接口读取超时，请稍后重试。') from None
            except httpx.HTTPError:
                raise SchoolModelError('学校接口暂时无法访问，请稍后重试。') from None
            if response.is_redirect:
                location = response.headers.get('location')
                if not location:
                    raise SchoolModelError('学校认证没有返回有效跳转。')
                url = response.url.join(location)
                if response.status_code == 303 or (method == 'POST' and response.status_code in (301, 302)):
                    method = 'GET'
                    kwargs = {}
                else:
                    kwargs.pop('params', None)
                continue
            if response.status_code in (401, 403) or response.url.host == 'jaccount.sjtu.edu.cn':
                raise SchoolModelError('学校登录需要重新认证，请在右侧官方页面登录。', 'needs_login')
            if not response.is_success:
                raise SchoolModelError('学校接口读取失败，请稍后重试。')
            return response
        raise SchoolModelError('学校认证跳转次数过多，请重新登录。', 'needs_login')

    @staticmethod
    def data(response):
        try:
            value = response.json()
        except (ValueError, RecursionError):
            raise SchoolModelError('学校接口没有返回申请数据，请重新登录。', 'needs_login') from None
        if isinstance(value, dict) and value.get('errno') not in (None, 0):
            raise SchoolModelError('学校接口未完成读取，请稍后重试或重新登录。')
        return value

    def list_applications(self):
        self.request('GET', PORTAL + '/')
        records = {}
        seen_pages = set()
        for start in range(0, 500, 10):
            response = self.request('GET', PORTAL + '/api/task/me/processes/completed',
                                    params={'limit': 10, 'start': start, 'order': 'auto', 'keyword': '致远一号'},
                                    headers={'Accept-Language': 'zh', 'X-Requested-With': 'XMLHttpRequest'})
            data = self.data(response)
            page = applications(data)
            signature = hashlib.sha256(response.content).digest()
            if signature in seen_pages:
                raise SchoolModelError('申请列表分页未推进，请稍后重试。')
            seen_pages.add(signature)
            records.update({record.instance_id: record for record in page})
            if len(data['entities']) < 10:
                return sorted(records.values(), key=lambda r: r.sort, reverse=True)
        raise SchoolModelError('申请列表超出分页上限，请缩小记录范围后重试。')

    def read_key(self, record):
        response = self.request('GET', FORM + f'/infoplus/form/{record.instance_id}/render')
        step, csrf = step_metadata(response.text)
        data = self.data(self.request('POST', FORM + '/infoplus/interface/render',
                                     data={'stepId': step, 'instanceId': record.instance_id, 'admin': 'false',
                                           'rand': str(time.monotonic() % 999), 'width': '1280', 'lang': 'zh', 'csrfToken': csrf},
                                     headers={'X-Requested-With': 'XMLHttpRequest'}))
        entities = data.get('entities') if isinstance(data, dict) else None
        entity = entities[0] if isinstance(entities, list) and entities else {}
        values = entity.get('data') if isinstance(entity, dict) else None
        value = values.get('fieldAddBusinessApiKey') if isinstance(values, dict) else None
        if not isinstance(value, str) or not value.startswith('sk-'):
            raise SchoolModelError('已找到申请，但该记录尚无已签发的模型 API Key。', 'key_missing')
        try:
            return validate_ai_api_key(value)
        except Exception:
            raise SchoolModelError('学校返回的模型密钥格式无效。', 'key_missing') from None
