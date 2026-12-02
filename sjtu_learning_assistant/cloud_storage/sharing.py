"""交大云盘原生分享；复用已有登录，不返回凭据或签名下载地址。"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .errors import CloudRemoteApiError, CloudNetworkError

_ID = re.compile(r'^[A-Za-z0-9_-]{1,128}$')
_CODE = re.compile(r'^[A-Za-z0-9_-]{1,200}$')
_EXTRACTION = re.compile(r'^[A-Za-z0-9]{4,16}$')


def share_id(value: object) -> str:
    if type(value) is int and value > 0:
        value = str(value)
    if type(value) is not str or not _ID.fullmatch(value):
        raise ValueError('分享编号不正确。')
    return value


def share_options(expiry_days: object, extraction_code: object, can_preview: object,
                  can_download: object, can_save: object) -> dict[str, Any]:
    if type(expiry_days) is not int or expiry_days not in {0, 1, 7, 30}:
        raise ValueError('分享有效期须为 1、7、30 天或长期有效。')
    if type(extraction_code) is not str or (extraction_code and not _EXTRACTION.fullmatch(extraction_code)):
        raise ValueError('提取码须为 4 到 16 位字母或数字，也可以留空。')
    if any(type(value) is not bool for value in (can_preview, can_download, can_save)):
        raise ValueError('分享权限不正确。')
    if not any((can_preview, can_download, can_save)):
        raise ValueError('至少允许预览、下载或保存中的一项。')
    expire = datetime.now(ZoneInfo('Asia/Shanghai')).date() + timedelta(days=expiry_days or 7)
    # 永久有效由原生标记表达；不能用超远日期模拟，服务端会拒绝。
    options = dict(expireTime=expire.isoformat(), isPermanent=expiry_days == 0, canModify=False, linkToLatestVersion=True,
                   canPreview=can_preview, canDownload=can_download, canSaveToNetDisc=can_save)
    if extraction_code:
        options['extractionCode'] = extraction_code
    return options


def serialize_share(provider: Any, raw: object) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise CloudRemoteApiError('云盘分享响应格式错误。')
    try:
        identity = share_id(raw.get('id'))
    except ValueError:
        raise CloudRemoteApiError('云盘分享响应缺少有效编号。') from None
    code = raw.get('code')
    secrets = [provider._user_token, provider._credential.access_token if provider._credential else None]
    if any(secret and (secret in str(code) or secret in identity) for secret in secrets):
        raise CloudRemoteApiError('云盘分享响应格式错误。')
    if type(code) is not str or not _CODE.fullmatch(code):
        raise CloudRemoteApiError('云盘分享响应缺少有效链接。')
    # endpoint/url 等未知服务器字段不透传；链接固定为本服务的分享页。
    return dict(id=identity, name=str(raw.get('name') or '')[:255],
                url=f'{provider._base_url}/web/share/{code}',
                expires_at=str(raw.get('expireTime') or '')[:64],
                created_at=str(raw.get('creationTime') or '')[:64],
                permanent=raw.get('isPermanent') is True,
                disabled=raw.get('disabled') is True,
                extraction_code=str(raw.get('extractionCode') or '')[:16])


def share_request(provider: Any, method: str, suffix: str, *, body: Any = None,
                  params: Mapping[str, Any] | None = None) -> Any:
    credential = provider.get_space_credentials()
    organization = provider._get_organization_id(credential)
    response = provider._send_raw(method, f'{provider._base_url}/user/v1/share/{organization}/{suffix}',
        params=dict(params or {}, user_token=provider._token()),
        **({'json': body} if body is not None else {}), retryable=method == 'GET')
    try:
        return provider._decode(response, '创建分享' if method == 'POST' and not suffix else '管理分享')
    finally:
        response.close()


def create_share(provider: Any, entries: Sequence[tuple[tuple[str, ...], bool]], *,
                 expiry_days: int = 7, extraction_code: str = '', can_preview: bool = True,
                 can_download: bool = True, can_save: bool = False) -> dict[str, Any]:
    options = share_options(expiry_days, extraction_code, can_preview, can_download, can_save)
    if not entries or len(entries) > 200:
        raise ValueError('请选择 1 到 200 个分享项目。')
    specs = []
    seen = set()
    normalized_entries = []
    for path, is_directory in entries:
        path = tuple(path)
        if (not path or type(is_directory) is not bool or
            any(type(p) is not str or not p.strip() or p in {'.', '..'} or '/' in p or '\\' in p or
                any(ord(c) < 32 or ord(c) == 127 for c in p) for p in path)):
            raise ValueError('分享项目路径或类型不正确。')
        if path in seen:
            continue
        seen.add(path)
        normalized_entries.append((path, is_directory))
    for parent, directory in normalized_entries:
        if directory and any(path != parent and path[:len(parent)] == parent for path, _ in normalized_entries):
            raise ValueError('请只选择文件夹，或只选择其中的文件，不能同时分享父目录和子项目。')
    credential = provider.get_space_credentials()
    organization = provider._get_organization_id(credential)
    for path, is_directory in normalized_entries:
        item = provider.get_info(path)
        if item.is_directory != is_directory:
            raise ValueError('分享项目类型已改变，请刷新目录。')
        specs.append(dict(spaceOrgId=organization, spaceId=credential.space_id,
                          path='/'.join(path), type='dir' if is_directory else 'file'))
    name = entries[0][0][-1] if len(specs) == 1 else f'{entries[0][0][-1]} 等 {len(specs)} 项'
    payload = share_request(provider, 'POST', '', body=dict(options, name=name[:255], directoryInfoList=specs))
    try:
        result = serialize_share(provider, payload)
    except CloudRemoteApiError:
        raise CloudNetworkError('分享请求已发出，但结果无法确认，请先查看我的分享。') from None
    # 创建本身不自动重试。回读失败仍保留返回的分享，避免再次创建。
    result.update(name=name[:255], extraction_code=extraction_code,
                  expires_at=str(payload.get('expireTime') or options['expireTime']),
                  permanent=payload.get('isPermanent') is True, verified=False)
    try:
        page = provider.list_shares(page=1, page_size=100)
        matched = next((item for item in page['items'] if item['id'] == result['id'] and item['url'] == result['url']), None)
        if matched is not None:
            result.update(permanent=matched['permanent'], expires_at=matched['expires_at'],
                          extraction_code=matched['extraction_code'],
                          verified=matched['permanent'] == options['isPermanent'])
            if not result['verified']:
                result['verification_pending'] = True
    except Exception:
        result['verification_pending'] = True
    return result


def list_shares(provider: Any, *, page: int = 1, page_size: int = 20) -> dict[str, Any]:
    if type(page) is not int or not 1 <= page <= 10000 or type(page_size) is not int or not 1 <= page_size <= 100:
        raise ValueError('分享列表分页参数不正确。')
    payload = share_request(provider, 'GET', 'list', params=dict(page=page, page_size=page_size,
                             order_by='creationTime', order_by_type='desc'))
    if not isinstance(payload, Mapping) or not isinstance(payload.get('contents'), list):
        raise CloudRemoteApiError('云盘分享列表响应格式错误。')
    total = payload.get('totalNum')
    if type(total) is not int or total < 0:
        raise CloudRemoteApiError('云盘分享列表数量不正确。')
    return dict(items=[serialize_share(provider, raw) for raw in payload['contents']],
                total=total, page=page, page_size=page_size)


def delete_share(provider: Any, identity: object) -> dict[str, Any]:
    normalized = share_id(identity)
    share_request(provider, 'POST', 'delete', body=[normalized])
    return dict(id=normalized, revoked=True)
