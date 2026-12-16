"""jAccount 授权码登录与自动续期；凭据仅保存在本机配置文件。"""
from __future__ import annotations

from contextlib import contextmanager
import json
import math
import os
import re
from pathlib import Path
import secrets
import threading
import time
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from .campus_secret_store import CampusSecretStore
from .local_file_lock import exclusive_file_lock

SERVICE = "SJTU Learning Assistant - jAccount OAuth"
ACCOUNT = "oauth-v1"
AUTHORIZE_URL = "https://jaccount.sjtu.edu.cn/oauth2/authorize"
TOKEN_URL = "https://jaccount.sjtu.edu.cn/oauth2/token"
API_ORIGIN = "https://api.sjtu.edu.cn"
READ_ENDPOINTS = {
    "profile": ("/v1/me/profile", {"basic", "essential", "profile", "privacy"}),
    # classes 的授权含课程及课表；公开 Education 文档只列出这个读取路径。
    # 仅有 classes 时也尝试文档路径，服务端拒绝则明确显示权限不兼容。
    "lessons": ("/v1/me/lessons", {"lessons", "classes"}),
    "classes": ("/v1/me/lessons", {"classes"}),
    "examinations": ("/v1/me/examinations", {"exams", "scores"}),
    "gpa": ("/v1/gpa", {"scores"}),
    "mail": ("/v1/mails/", {"read_mails"}),
}
SUPPORTED_SCOPES = {"basic", "essential", "profile", "privacy", "lessons", "classes", "exams", "scores", "read_mails"}
EDUCATION_SCOPES = "basic classes exams scores"
DOCUMENTATION_PENDING = frozenset({"examinations", "gpa"})


class JAccountError(RuntimeError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def _text(value, label, maximum=4096):
    if (not isinstance(value, str) or not value.strip() or len(value) > maximum
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise JAccountError("invalid_configuration", f"{label}格式无效。")
    return value.strip()


def redirect_parts(uri):
    """注册回调必须精确匹配；不推测地址，不接受 URL 内的凭据。"""
    try:
        parsed = urlsplit(uri)
        port = parsed.port
        loopback = parsed.hostname in {"127.0.0.1", "localhost"}
        if (parsed.username or parsed.password or parsed.query or parsed.fragment
                or not parsed.hostname or not parsed.path.startswith("/")
                or (parsed.scheme != "https" and not (
                    parsed.scheme == "http" and loopback and port and port >= 1024))):
            raise ValueError()
        return parsed
    except (ValueError, TypeError):
        raise JAccountError("invalid_configuration", "请填写申请中注册的完整回调地址（HTTPS 或本机 HTTP 回调）。") from None


class JAccountService:
    def __init__(self, root=None, *, store=None, client=None, clock=time.time):
        if root is None:
            from .database import APP_SUPPORT_DIR
            root = APP_SUPPORT_DIR
        self.root = Path(root)
        self.store = store if store is not None else CampusSecretStore(self.root)
        if client is not None:
            self.client = client
        else:
            try:
                ssl_context = httpx.create_ssl_context(verify=True, trust_env=True)
            except OSError:
                raise JAccountError("invalid_tls_configuration",
                    "TLS 初始化失败。请检查 SSL_CERT_FILE 和 SSL_CERT_DIR 指定的证书文件、目录及读取权限；未配置时请修复应用安装。原配置已保留。") from None
            try:
                self.client = httpx.Client(timeout=15, follow_redirects=False, verify=ssl_context)
            except (httpx.InvalidURL, ValueError) as error:
                if isinstance(error, ValueError) and not str(error).startswith("Unknown scheme for proxy URL"):
                    raise
                raise JAccountError("invalid_proxy_configuration",
                    "系统代理地址格式无效。请检查 HTTP_PROXY、HTTPS_PROXY 或 ALL_PROXY 的协议、主机及端口。原配置已保留。") from None
        self.clock = clock
        self._lock = threading.RLock()
        self._transaction_active = False
        self._callback_server = None
        self._authorization_error = None

    @contextmanager
    def _transaction(self):
        # 外层锁覆盖读取、刷新和写回，避免多进程同时轮换 refresh_token。
        with self._lock:
            # RLock serializes other threads; nested calls reuse the outer file lock.
            if self._transaction_active:
                yield
                return
            directory = self.root / "local-config"
            directory.mkdir(parents=True, mode=0o700, exist_ok=True)
            path = directory / "jaccount-oauth.lock"
            if path.is_symlink():
                raise JAccountError("local_store", "本机授权配置暂不可用。")
            fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
            try:
                if os.fstat(fd).st_size == 0:
                    os.write(fd, b"0")
                with exclusive_file_lock(fd):
                    self._transaction_active = True
                    try:
                        yield
                    finally:
                        self._transaction_active = False
            finally:
                os.close(fd)

    def _read(self):
        try:
            raw = self.store.get_password(SERVICE, ACCOUNT)
            if not raw:
                return {}
            result = json.loads(raw)
            if not isinstance(result, dict) or result.get("version") != 1:
                raise ValueError()
            return result
        except Exception:
            raise JAccountError("local_store", "本机授权配置无法读取，原配置已保留。") from None

    def _write(self, document):
        try:
            self.store.set_password(SERVICE, ACCOUNT, json.dumps(document, ensure_ascii=False))
        except Exception:
            raise JAccountError("local_store", "本机授权配置无法保存，原配置已保留。") from None

    def configure(self, *, client_id, client_secret="", redirect_uri="", scopes="basic lessons read_mails"):
        identity = _text(client_id, "Client ID", 256)
        if redirect_uri:
            redirect_uri = _text(redirect_uri, "回调地址", 2048)
            redirect_parts(redirect_uri)
        if not isinstance(scopes, str):
            raise JAccountError("invalid_configuration", "授权范围格式无效。")
        selected = sorted(set(scopes.split()))
        if not selected or not set(selected) <= SUPPORTED_SCOPES or len(scopes) > 512:
            raise JAccountError("invalid_configuration", "当前支持身份、课程课表、考试、成绩与邮件列表权限，请按获批范围选择。")
        with self._transaction():
            previous = self._read()
            secret = _text(client_secret, "Client Secret") if client_secret else previous.get("client_secret")
            if not secret or (identity != previous.get("client_id") and not client_secret):
                raise JAccountError("invalid_configuration", "首次配置或更换 Client ID 时需要提供密钥。")
            changed = any((previous.get("client_id") != identity,
                           previous.get("client_secret") != secret,
                           previous.get("redirect_uri") != redirect_uri,
                           previous.get("requested_scopes") != selected))
            document = {} if changed else previous
            document.update(version=1, client_id=identity, client_secret=secret,
                            redirect_uri=redirect_uri, requested_scopes=selected)
            self._write(document)
        self.close_callback()
        return self.status()

    def status(self):
        with self._lock:
            d = self._read()
        configured = bool(d.get("client_id") and d.get("client_secret"))
        token = d.get("user_token", {})
        authorized = bool(token.get("access_token") and not d.get("reauthorize")
                          and (token.get("expires_at", 0) > self.clock() or token.get("refresh_token")))
        state = ("not_configured" if not configured else "callback_required" if not d.get("redirect_uri")
                 else "authorizing" if d.get("pending") else "connected" if authorized
                 else "authorization_required")
        return {"state": state, "configured": configured, "authorized": authorized,
                "client_id": d.get("client_id", ""), "redirect_uri": d.get("redirect_uri", ""),
                "requested_scopes": d.get("requested_scopes", []),
                "granted_scopes": token.get("scopes", []) if authorized else [],
                "client_validated": bool(d.get("client_validated")),
                "profile": d.get("profile", {}), "capabilities": d.get("capabilities", {}),
                "last_synced_at": d.get("last_synced_at"), "last_ablation": d.get("last_ablation"),
                "last_diagnosis": d.get("last_diagnosis"),
                "authorization_error": self._authorization_error or d.get("authorization_error"),
                "grant_type": "authorization_code", "documentation_pending": sorted(DOCUMENTATION_PENDING),
                "storage": "local_file", "manual_login_count": d.get("manual_login_count", 0)}

    def _token_request(self, d, fields, fallback_scopes):
        try:
            response = self.client.post(TOKEN_URL, data=fields,
                auth=httpx.BasicAuth(d["client_id"], d["client_secret"]), follow_redirects=False)
            body = response.json() if len(response.content) <= 1_048_576 else {}
        except (httpx.HTTPError, ValueError):
            raise JAccountError("network", "jAccount 授权服务暂不可用，请稍后重试。") from None
        if response.status_code >= 300 or not isinstance(body, dict) or body.get("error"):
            code = body.get("error") if isinstance(body, dict) else None
            if code == "invalid_grant":
                raise JAccountError("authorization_required", "授权已过期或撤销，请重新登录一次。")
            if code == "invalid_scope":
                raise JAccountError("scope_denied", "申请的权限尚未获批，请核对授权范围。")
            if code == "invalid_client":
                raise JAccountError("client_rejected", "jAccount 返回 invalid_client：应用凭据未通过校验，请核对 Client ID、Secret 及应用启用状态。")
            if code in {"unauthorized_client", "unsupported_grant_type"}:
                raise JAccountError("grant_not_enabled", "应用未开放此授权方式，请核对申请的授权方式。")
            raise JAccountError("client_rejected", "jAccount 拒绝此授权请求，请核对应用密钥、授权方式及注册回调。")
        try:
            access = _text(body.get("access_token"), "访问令牌", 16384)
            if str(body.get("token_type", "Bearer")).lower() != "bearer":
                raise ValueError()
            lifetime = float(body.get("expires_in"))
            if not math.isfinite(lifetime) or not 0 < lifetime <= 31_536_000:
                raise ValueError()
            scope = body.get("scope")
            if scope is not None and not isinstance(scope, str):
                raise ValueError()
            refresh = body.get("refresh_token")
            if refresh:
                refresh = _text(refresh, "续期令牌", 16384)
            return {"access_token": access, "refresh_token": refresh,
                    "expires_at": self.clock() + lifetime,
                    "scopes": sorted(set(scope.split() if scope is not None else fallback_scopes))}
        except (ValueError, TypeError, JAccountError):
            raise JAccountError("invalid_response", "jAccount 返回的授权数据不完整。") from None

    def validate_client(self):
        """检查授权码配置，不要求用户另行获批 client_credentials。"""
        with self._transaction():
            d = self._read()
            if not d.get("client_secret"):
                raise JAccountError("not_configured", "请先保存应用凭据。")
            if not d.get("redirect_uri"):
                raise JAccountError("callback_required", "请补充申请中注册的回调地址。")
            redirect_parts(d["redirect_uri"])
            d["configuration_checked"] = True
            self._write(d)
        return self.status()

    def begin_authorization(self, *, embedded=False):
        self.close_callback()
        self._authorization_error = None
        with self._transaction():
            d = self._read()
            if not d.get("client_secret"):
                raise JAccountError("not_configured", "请先保存应用凭据。")
            uri = d.get("redirect_uri")
            if not uri:
                raise JAccountError("callback_required", "还需要申请中注册的回调地址，才能完成首次统一登录。")
            parts = redirect_parts(uri)
            if parts.scheme == "http" and not embedded:
                self._start_callback(parts)
            state = secrets.token_urlsafe(32)
            d["pending"] = {"state": state, "created_at": self.clock(), "redirect_uri": uri}
            d.pop("authorization_error", None)
            d["manual_login_count"] = d.get("manual_login_count", 0) + 1
            self._write(d)
            url = AUTHORIZE_URL + "?" + urlencode({"response_type": "code", "client_id": d["client_id"],
                "redirect_uri": uri, "scope": " ".join(d["requested_scopes"]), "state": state})
        return {"url": url, "automatic_callback": embedded or parts.scheme == "http"}

    def diagnose(self):
        from .jaccount_diagnostics import diagnose
        original = self._read()
        report = diagnose(self, document=original)
        with self._transaction():
            current = self._read()
            fields = ("client_id", "client_secret", "redirect_uri", "requested_scopes")
            if any(current.get(key) != original.get(key) for key in fields):
                raise JAccountError("configuration_changed", "诊断期间配置已修改，请重新验证。")
            current["last_diagnosis"] = report
            self._write(current)
        return report

    def check_authorization_entry(self):
        """打开窗口前检查服务端拒绝，避免原始错误页造成永久等待。"""
        from .jaccount_diagnostics import authorization_probe
        d = self._read()
        if not d.get("client_id") or not d.get("client_secret"):
            raise JAccountError("not_configured", "请先保存应用凭据。")
        if not d.get("redirect_uri"):
            raise JAccountError("callback_required", "请先填写完整回调地址。")
        redirect_parts(d["redirect_uri"])
        result = authorization_probe(self, d)
        if result["state"] in {"rejected", "network_error"}:
            message = result["message"]
            self.cancel_authorization()
            self.record_result(authorization_error=message)
            raise JAccountError(result.get("error", "network"), message)
        return result

    def browser_callback_matches(self, url):
        """仅匹配本轮注册地址；不把回调码交给网页正文或模型。"""
        try:
            parsed = urlsplit(url)
            d = self._read()
            pending = d.get("pending", {})
            if not pending or not 0 <= self.clock() - pending["created_at"] < 600:
                return False
            expected = urlsplit(pending["redirect_uri"])
            return (parsed.scheme, parsed.netloc, parsed.path, parsed.fragment) == (
                expected.scheme, expected.netloc, expected.path, "")
        except (TypeError, ValueError, KeyError):
            return False

    def cancel_authorization(self):
        with self._transaction():
            d = self._read()
            d.pop("pending", None)
            d.pop("authorization_error", None)
            if d:
                self._write(d)
        self.close_callback()
        self._authorization_error = None
        return self.status()

    def complete_authorization(self, callback_url):
        callback_url = _text(callback_url, "授权回调", 8192)
        try:
            parsed = urlsplit(callback_url)
            query = parse_qs(parsed.query, strict_parsing=True)
        except ValueError:
            raise JAccountError("invalid_callback", "授权回调地址无效。") from None
        with self._transaction():
            d = self._read()
            pending = d.get("pending", {})
            if not pending or not 0 <= self.clock() - pending["created_at"] < 600:
                raise JAccountError("invalid_state", "此次登录已过期，请重新打开统一登录。")
            expected = urlsplit(pending["redirect_uri"])
            if (parsed.scheme, parsed.netloc, parsed.path, parsed.fragment) != (
                    expected.scheme, expected.netloc, expected.path, ""):
                raise JAccountError("invalid_callback", "授权回调与已注册地址不一致。")
            states = query.get("state", [])
            if len(states) != 1 or not secrets.compare_digest(states[0], pending["state"]):
                raise JAccountError("invalid_state", "授权状态校验失败，请使用本次登录的完整回调地址。")
            if query.get("error"):
                d.pop("pending", None)
                self._write(d)
                raise JAccountError("authorization_denied", "此次登录授权已取消。")
            codes = query.get("code", [])
            if len(codes) != 1:
                raise JAccountError("invalid_callback", "授权回调缺少有效授权码。")
            code = _text(codes[0], "授权码", 4096)
            d.pop("pending", None)
            self._write(d)  # 授权码只使用一次；网络失败时由用户重新发起。
            token = self._token_request(d, {"grant_type": "authorization_code", "code": code,
                "redirect_uri": pending["redirect_uri"]}, d["requested_scopes"])
            d.update(user_token=token, reauthorize=False, capabilities={}, profile={}, client_validated=True)
            d.pop("academic_metadata", None)
            d.pop("basic_queries", None)
            d.pop("authorization_error", None)
            self._write(d)
        return self.status()

    def _access_token(self, *, force=False, rejected=None):
        with self._transaction():
            d = self._read()
            token = d.get("user_token", {})
            access = token.get("access_token")
            if not access or d.get("reauthorize"):
                raise JAccountError("authorization_required", "请先完成一次 jAccount 统一登录。")
            if (not force or (rejected is not None and rejected != access)) and token.get("expires_at", 0) > self.clock() + 30:
                return access
            refresh = token.get("refresh_token")
            if not refresh:
                d["reauthorize"] = True
                self._write(d)
                raise JAccountError("authorization_required", "登录令牌已过期，需要重新登录一次。")
            try:
                renewed = self._token_request(d, {"grant_type": "refresh_token", "refresh_token": refresh}, token["scopes"])
            except JAccountError as exc:
                if exc.code == "authorization_required":
                    d["reauthorize"] = True
                    self._write(d)
                raise
            if not renewed.get("refresh_token"):
                renewed["refresh_token"] = refresh
            d["user_token"] = renewed
            self._write(d)
            return renewed["access_token"]

    def read(self, capability, *, page_token=None, term=None):
        if capability not in READ_ENDPOINTS:
            raise JAccountError("unsupported", "此内容没有可用的统一读取接口。")
        path, scopes = READ_ENDPOINTS[capability]
        status = self.status()
        if not status["authorized"]:
            raise JAccountError("authorization_required", "请先完成一次 jAccount 统一登录。")
        if not scopes.intersection(status["granted_scopes"]):
            raise JAccountError("scope_denied", "此次登录未授予所需权限，请核对获批范围。")
        params = {"limit": 100}
        if term is not None:
            if (capability not in {"lessons", "classes", "examinations"} or not isinstance(term, str)
                    or not re.fullmatch(r"\d{4}-\d{4}-[1-3]", term)
                    or int(term[5:9]) != int(term[:4]) + 1):
                raise JAccountError("invalid_configuration", "学期须为相邻学年及学期号，例如 2026-2027-1。")
            path += "/" + term
        if page_token is not None:
            params["pageToken"] = _text(page_token, "分页标识", 4096)
        access = self._access_token()
        for attempt in range(2):
            if not scopes.intersection(self.status()["granted_scopes"]):
                raise JAccountError("scope_denied", "续期后的授权不再包含此内容权限，请重新授权。")
            try:
                response = self.client.get(API_ORIGIN + path, params=params,
                    headers={"Authorization": "Bearer " + access}, follow_redirects=False)
                try:
                    body = response.json() if len(response.content) <= 10_485_760 else {}
                except ValueError:
                    # HTML 响应也按 HTTP 授权状态处理，保留续期与权限拒绝逻辑。
                    if response.status_code not in {401, 403}:
                        raise
                    body = {}
            except (httpx.HTTPError, ValueError):
                raise JAccountError("network", "交大内容服务暂不可用，请稍后重试。") from None
            errno = body.get("errno") if isinstance(body, dict) else None
            if response.status_code == 401 or errno == 10007:
                if not attempt:
                    access = self._access_token(force=True, rejected=access)
                    continue
                self.record_result(reauthorize=True)
                raise JAccountError("authorization_required", "交大服务拒绝此用户令牌，请重新登录。")
            if response.status_code == 403 or errno == 10010:
                raise JAccountError("scope_denied", "交大服务未开放此权限，请核对申请的授权范围。")
            if capability in DOCUMENTATION_PENDING and (response.status_code in {404, 405, 501} or errno == 10008):
                raise JAccountError("api_unavailable", "此官方接口或当前学期数据暂不可用；公开文档仍标注尚未实现。")
            if response.status_code >= 300 or errno != 0:
                raise JAccountError("api_rejected", "交大服务未能返回此内容。")
            rows = body.get("entities")
            if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
                raise JAccountError("invalid_response", "交大服务返回的内容结构不完整。")
            return body

    def read_all(self, capability, *, term=None):
        rows, seen, page = [], set(), None
        for _ in range(100):
            body = self.read(capability, page_token=page, term=term)
            rows.extend(body["entities"])
            page = body.get("nextToken")
            if not page:
                return {"errno": 0, "entities": rows}
            if not isinstance(page, str) or page in seen:
                raise JAccountError("incomplete_content", "分页结果不完整，已停止同步并保留原数据。")
            seen.add(page)
        raise JAccountError("incomplete_content", "内容超过单次同步范围，已保留原数据。")

    def record_result(self, **updates):
        with self._transaction():
            d = self._read()
            d.update(updates)
            self._write(d)

    def disconnect(self):
        with self._transaction():
            d = self._read()
            if d:
                for key in ("user_token", "pending", "profile", "capabilities", "mail_metadata", "academic_metadata", "authorization_error", "last_ablation", "last_synced_at", "basic_queries"):
                    d.pop(key, None)
                self._write(d)
        self.close_callback()
        self._authorization_error = None
        return self.status()

    def _start_callback(self, parts):
        from http.server import BaseHTTPRequestHandler, HTTPServer
        service = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass  # 回调含一次性授权码，不进入访问日志。
            def do_GET(self):
                if urlsplit(self.path).path != parts.path:
                    self.send_error(404)
                    return
                try:
                    service.complete_authorization(f"{parts.scheme}://{parts.netloc}{self.path}")
                    message = "统一登录完成，可以返回学习助手。"
                    status = 200
                except JAccountError as exc:
                    message, status = str(exc), 400
                    service._authorization_error = str(exc)
                encoded = message.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(encoded)
                if status == 200:
                    threading.Thread(target=service.close_callback, daemon=True).start()
        try:
            server = HTTPServer(("127.0.0.1", parts.port), Handler)
            server.timeout = 1
        except OSError:
            raise JAccountError("callback_unavailable", "注册回调端口被占用，请关闭占用该端口的程序后重试。") from None
        self._callback_server = server
        threading.Thread(target=server.serve_forever, name="sjtu-jaccount-callback", daemon=True).start()
        timer = threading.Timer(600, lambda: self.close_callback(server))
        timer.daemon = True
        timer.start()

    def close_callback(self, expected=None):
        server = self._callback_server
        if server is not None and (expected is None or expected is server):
            self._callback_server = None
            server.shutdown()
            server.server_close()
