"""显式本机授权诊断：只返回白名单结果，不保存探测令牌或跟随回调。"""
from __future__ import annotations

from datetime import datetime, timezone
import secrets
from urllib.parse import urlencode, urlsplit

import httpx

ERROR_MESSAGES = {
    "invalid_client": "官方服务未接受应用凭据；请核对应用启用与凭据生效状态。",
    "unauthorized_client": "官方服务拒绝当前应用发起授权；尚不能确定是应用状态、授权方式还是回调限制。",
    "invalid_scope": "官方服务未接受请求的权限范围。",
    "invalid_redirect_uri": "官方服务未接受当前回调地址。",
    "redirect_uri_mismatch": "官方服务要求的回调与当前配置不一致。",
    "invalid_request": "官方服务认为授权请求参数无效。",
    "unsupported_response_type": "官方服务未接受授权码请求类型。",
    "unsupported_grant_type": "官方服务未接受授权码模式。",
    "access_denied": "官方服务拒绝了此次授权请求。",
    "invalid_grant": "无效探测码被拒绝；这仅用于检查应用凭据，不代表用户已授权。",
}
SCOPE_BITS = dict(basic=0, essential=1, profile=2, privacy=8, read_mails=26,
                  lessons=34, classes=35, exams=36, scores=37)


def _result(response):
    result = {"http_status": response.status_code}
    try:
        body = response.json() if len(response.content) <= 1_048_576 else None
    except ValueError:
        body = None
    error = body.get("error") if isinstance(body, dict) else None
    if error:
        if not isinstance(error, str):
            error = "unknown_error"
        result.update(state="rejected", error=error if error in ERROR_MESSAGES else "unknown_error",
                      message=ERROR_MESSAGES.get(error, "官方服务拒绝请求；响应正文已隐藏。"))
    elif response.is_redirect:
        try:
            target = urlsplit(response.headers.get("location", ""))
        except ValueError:
            return dict(http_status=response.status_code, state="inconclusive",
                        message="服务端返回了无法解析的跳转地址。")
        result.update(state="request_admitted", message="服务端返回了跳转；用户授权仍需完成。",
                      external_navigation_followed=False)
    elif response.status_code == 200 and "html" in response.headers.get("content-type", ""):
        result.update(state="request_admitted", message="服务端返回了网页；用户授权仍需完成。")
    else:
        result.update(state="inconclusive", message="服务端响应尚不能确认授权是否可用。")
    return result


def authorization_probe(service, document, *, scope=None):
    from .jaccount import AUTHORIZE_URL
    query = dict(response_type="code", client_id=document["client_id"],
                 redirect_uri=document["redirect_uri"],
                 scope=scope if scope is not None else " ".join(document["requested_scopes"]),
                 state=secrets.token_urlsafe(32))
    try:
        return _result(service.client.get(AUTHORIZE_URL + "?" + urlencode(query),
                                          follow_redirects=False, timeout=8, auth=None))
    except httpx.HTTPError:
        return dict(state="network_error", message="无法连接官方授权服务，请检查本机网络。")


def diagnose(service, *, document=None):
    from .jaccount import JAccountError, TOKEN_URL, redirect_parts
    document = service._read() if document is None else document
    if not document.get("client_id") or not document.get("client_secret"):
        raise JAccountError("not_configured", "请先保存应用凭据。")
    if not document.get("redirect_uri"):
        raise JAccountError("callback_required", "请先填写完整回调地址。")
    redirect_parts(document["redirect_uri"])
    steps = [dict(name="本机配置", state="passed", message="应用凭据、回调和权限已保存。")]
    named = authorization_probe(service, document)
    steps.append(dict(name="授权入口（权限名称）", **named))
    if set(document["requested_scopes"]) <= SCOPE_BITS.keys():
        numeric = sum(1 << SCOPE_BITS[name] for name in document["requested_scopes"])
        steps.append(dict(name="授权入口（权限数值）",
                          **authorization_probe(service, document, scope=str(numeric))))
    for mode, label in (("basic", "凭据校验（请求头）"), ("post", "凭据校验（表单）")):
        fields = dict(grant_type="authorization_code", code="sjtu-diagnostic-invalid-code",
                      redirect_uri=document["redirect_uri"])
        auth = httpx.BasicAuth(document["client_id"], document["client_secret"]) if mode == "basic" else None
        if mode == "post":
            fields.update(client_id=document["client_id"], client_secret=document["client_secret"])
        try:
            item = _result(service.client.post(TOKEN_URL, data=fields, auth=auth,
                                               follow_redirects=False, timeout=8))
        except httpx.HTTPError:
            item = dict(state="network_error", message="无法连接官方令牌服务，请检查本机网络。")
        if item.get("error") == "invalid_grant":
            item.update(state="credentials_recognized", message="应用凭据被识别，无效探测码已拒绝；尚未完成用户授权。")
        steps.append(dict(name=label, synthetic_invalid_code=True, **item))
    credentials = steps[-2:]
    rejected = all(item.get("error") == "invalid_client" for item in credentials)
    if rejected:
        state, message = "client_rejected", "请求头和表单均返回 invalid_client；当前应用凭据校验未通过。"
    elif named["state"] == "network_error":
        state, message = "network_error", named["message"]
    elif named["state"] == "rejected":
        state, message = "authorization_rejected", named["message"]
    elif named["state"] == "request_admitted":
        state, message = "login_ready", "授权入口可以打开，请继续统一登录；完整流程仍需实际回调验证。"
    else:
        state, message = "inconclusive", "诊断已完成，暂未确认官方授权可用。"
    report = dict(state=state, message=message, steps=steps, redirect_uri=document["redirect_uri"],
                  requested_scopes=document["requested_scopes"], user_authorization_completed=False,
                  official_user_data_read=False, credentials_exposed=False,
                  checked_at=datetime.now(timezone.utc).isoformat())
    return report
