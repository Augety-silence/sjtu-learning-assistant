"""应用自己的校园 SSO 适配。"""
from __future__ import annotations

from contextlib import closing, contextmanager
import json
import math
import os
from pathlib import Path
import secrets
import threading
import time
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

import httpx

from .campus_secret_store import CampusSecretStore
from .local_file_lock import exclusive_file_lock

SERVICE = "SJTU Learning Assistant - Campus SSO"
ACCOUNT = "session-v2"
JACCOUNT = "https://jaccount.sjtu.edu.cn/"
PAN = "https://pan.sjtu.edu.cn"
MAIL = "https://mail.sjtu.edu.cn"
SOAP = MAIL + "/service/soap"
MAX_RESPONSE = 32 * 1024 * 1024


class CampusSSOError(RuntimeError):
    def __init__(self, message="校园连接暂不可用，请稍后重试。", code="network"):
        self.code = code
        super().__init__(message)


def campus_url(url):
    try:
        p = urlsplit(str(url))
        return (p.scheme == "https" and p.port in {None, 443} and not p.username and not p.password
                and (p.hostname == "sjtu.edu.cn" or (p.hostname or "").endswith(".sjtu.edu.cn")))
    except (ValueError, TypeError):
        return False


class CampusSSOService:
    def __init__(self, root=None, *, store=None, client=None, clock=time.time):
        if root is None:
            from .database import APP_SUPPORT_DIR
            root = APP_SUPPORT_DIR
        self.root = Path(root)
        self.store = store if store is not None else CampusSecretStore(self.root)
        self.client = client or httpx.Client(timeout=20, follow_redirects=False)
        self.owns_client = client is None
        self.clock = clock
        self.lock = threading.RLock()

    def close(self):
        if self.owns_client:
            self.client.close()

    @contextmanager
    def _transaction(self):
        with self.lock:
            directory = self.root / "local-config"
            directory.mkdir(parents=True, mode=0o700, exist_ok=True)
            path = directory / "campus-sso.lock"
            if directory.is_symlink() or path.is_symlink():
                raise CampusSSOError("本机校园配置无法读取，原文件已保留。", "local_store")
            fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
            try:
                if os.fstat(fd).st_size == 0:
                    os.write(fd, b"0")
                with exclusive_file_lock(fd):
                    yield
            finally:
                os.close(fd)

    def _read(self):
        try:
            raw = self.store.get_password(SERVICE, ACCOUNT)
            data = json.loads(raw) if raw else {"version": 2}
            if not isinstance(data, dict) or data.get("version") != 2:
                raise ValueError()
            return data
        except Exception:
            raise CampusSSOError("本机校园配置无法读取，原文件已保留。", "local_store") from None

    def _write(self, data):
        try:
            self.store.set_password(SERVICE, ACCOUNT, json.dumps(data, ensure_ascii=False))
        except Exception:
            raise CampusSSOError("本机校园配置无法保存，原文件已保留。", "local_store") from None

    def generation(self):
        with self.lock:
            return self._read().get('generation', 0)

    def _browser_session_rows(self, *, generation=None):
        """仅供默认原生宿主恢复同一校园会话；不返回给状态、UI或模型。"""
        with self.lock:
            data = self._read()
        captured = data.get('captured_at'); now = self.clock()
        if (data.get('disabled') or data.get('needs_login') or
                generation is not None and generation != data.get('generation', 0) or
                type(captured) not in (int, float) or not math.isfinite(captured) or
                not 0 <= now - captured <= 24 * 3600): return []
        cookies = data.get('cookies')
        if type(cookies) is not dict: return []
        rows = []
        for name in ('JAAuthCookie', 'JATrustCookie'):
            value = cookies.get(name)
            if (type(value) is str and 0 < len(value) <= 16384 and
                    not any(ord(char) < 33 or ord(char) == 127 for char in value)):
                rows.append(dict(name=name,value=value,domain='jaccount.sjtu.edu.cn',path='/',
                    secure=True,http_only=True,expires=None,captured_at=captured))
        return rows if any(row['name'] == 'JAAuthCookie' for row in rows) else []

    def capture(self, rows, *, generation=None, allow_reenable=False):
        selected = {}
        if not isinstance(rows, list):
            raise CampusSSOError("校园登录状态无效。", "needs_login")
        for row in rows[:512]:
            if (isinstance(row, dict) and row.get("domain", "").lstrip(".") == "jaccount.sjtu.edu.cn"
                    and row.get("name") in {"JAAuthCookie", "JATrustCookie"} and row.get("path") == "/"
                    and isinstance(row.get("value"), str) and 0 < len(row["value"]) <= 16384
                    and not any(ord(c) < 33 or ord(c) == 127 for c in row["value"])):
                selected[row["name"]] = row["value"]
        if not selected.get("JAAuthCookie"):
            return False
        with self._transaction():
            data = self._read()
            if generation is not None and generation != data.get('generation', 0):
                return False
            if data.get("disabled") and not (allow_reenable and generation is not None):
                return False
            if not data.get("disabled") and data.get("cookies") == selected:
                return True
            if data.get("needs_login") and data.get("cookies", {}).get("JAAuthCookie") == selected["JAAuthCookie"]:
                data["cookies"] = selected
                self._write(data)
                return True
            data = {"version": 2, "cookies": selected, "captured_at": self.clock(),
                    "generation": data.get('generation', 0),
                    "device_id": data.get("device_id") or secrets.token_hex(16)}
            self._write(data)
        return True

    def _restore_browser_cache(self):
        data = self._read()
        if data.get("disabled") or data.get("needs_login"):
            return
        from .campus_web_session import CampusSessionCache
        rows = CampusSessionCache(self.root, "default").load()
        if rows:
            self.capture(rows)

    def status(self):
        with self.lock:
            d = self._read()
        connected = bool(d.get("cookies", {}).get("JAAuthCookie")) and not d.get("needs_login")
        return {"state": "connected" if connected else "login_required", "connected": connected,
                "mail_connected": bool(d.get("mail", {}).get("token")) and connected,
                "cloud_connected": bool(d.get("cloud", {}).get("token")) and connected,
                "encrypted": True, "storage": "local_file", "last_synced_at": d.get("last_synced_at"),
                "mail_account": d.get("mail_account", ""), "login_revision": d.get("captured_at")}

    def retire_legacy_configuration(self):
        """统一连接验证后清除本应用的旧邮箱密码及云盘手动令牌。"""
        with self._transaction():
            d = self._login_data()
            if not d.get('mail', {}).get('token') or not d.get('cloud', {}).get('token'):
                raise CampusSSOError('邮箱与云盘连接尚未验证，旧配置已保留。', 'needs_login')
            try:
                removed = self.store.backend.delete_service_passwords((
                    'SJTU Learning Assistant - mail.sjtu.edu.cn',
                    'SJTU Learning Assistant - SJTU Pan',
                ))
                d['legacy_configuration_retired'] = True
                self._write(d)
                return removed
            except CampusSSOError:
                raise
            except Exception:
                raise CampusSSOError('旧配置清理未完成，请重新连接。', 'local_store') from None

    def has_login(self):
        if not self.status()["connected"]:
            self._restore_browser_cache()
        return self.status()["connected"]

    def disconnect(self):
        with self._transaction():
            generation = self._read().get('generation', 0) + 1
            self._write({"version": 2, "disabled": True, "generation": generation})
        return self.status()

    def enable_login(self):
        with self._transaction():
            d = self._read()
            d.pop("disabled", None)
            self._write(d)

    def _seed(self, data):
        self.client.cookies.clear()
        for name, value in data.get("cookies", {}).items():
            if name in {"JAAuthCookie", "JATrustCookie"}:
                self.client.cookies.set(name, value, domain="jaccount.sjtu.edu.cn", path="/")

    def _request(self, method, url, *, body=None, authenticated=True, max_bytes=MAX_RESPONSE, redirect_observer=None):
        for hop in range(21):
            if not campus_url(url):
                raise CampusSSOError("校园服务返回了不受支持的跳转地址。", "invalid_redirect")
            try:
                headers = {"Accept": "application/json, text/html, */*", "User-Agent": "SJTU-Learning-Assistant/2.1.0"}
                if body is not None:
                    headers["Content-Type"] = "application/json"
                request = self.client.build_request(method, url, headers=headers, content=body)
                if not authenticated:
                    request.headers.pop("Cookie", None)
                response = self.client.send(request, stream=True, follow_redirects=False)
                with closing(response):
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw) > max_bytes:
                            raise CampusSSOError("校园响应超过读取上限。", "response_limit")
                    if response.status_code in {301, 302, 303, 307, 308}:
                        if not authenticated or hop == 20 or not response.headers.get("Location"):
                            raise CampusSSOError("校园服务跳转未完成。", "invalid_redirect")
                        next_url = urljoin(str(response.url), response.headers["Location"])
                        parsed = urlsplit(next_url)
                        # 校园邮箱旧 SSO 返回 HTTP 登录地址；请求发出前升级到同源 HTTPS。
                        if (parsed.scheme == "http" and parsed.hostname == "mail.sjtu.edu.cn"
                                and parsed.port in {None, 80} and parsed.path == "/zimbra/jaccount/login.jsp"
                                and not parsed.username and not parsed.password):
                            next_url = parsed._replace(scheme="https", netloc="mail.sjtu.edu.cn").geturl()
                        if redirect_observer:
                            redirect_observer(str(response.url), next_url)
                        url = next_url
                        method, body = "GET", None
                        continue
                    return response.status_code, str(response.url), bytes(raw)
            except httpx.HTTPError:
                raise CampusSSOError() from None
        raise CampusSSOError()

    def _json(self, method, url, **kwargs):
        status, final, raw = self._request(method, url, **kwargs)
        if status in {401, 403}:
            raise CampusSSOError("校园登录已过期，请重新登录一次。", "needs_login")
        try:
            value = json.loads(raw)
        except (ValueError, UnicodeError):
            raise CampusSSOError("校园服务未返回有效数据。", "invalid_response") from None
        if not 200 <= status < 300 or not isinstance(value, dict) or value.get("status", 0) not in {0, None}:
            raise CampusSSOError("校园服务拒绝了此请求。", "service_rejected")
        return value

    @staticmethod
    def _expiry(now, lifetime, fallback):
        try:
            seconds = float(lifetime)
            if not math.isfinite(seconds) or not 60 <= seconds <= 31_536_000:
                raise ValueError()
        except (ValueError, TypeError):
            seconds = fallback
        return now + seconds

    def _login_data(self):
        d = self._read()
        if not d.get("cookies", {}).get("JAAuthCookie") or d.get("needs_login"):
            raise CampusSSOError("请先在应用中登录交大校园账户。", "needs_login")
        self._seed(d)
        return d

    def cloud_user_token(self, *, force=False):
        with self._transaction():
            d = self._login_data()
            cached = d.get("cloud", {})
            if not force and cached.get("token") and cached.get("expires_at", 0) > self.clock()+30:
                return cached["token"]
            state = secrets.token_urlsafe(32)
            issued_state = [None]
            def observe(source, target):
                p = urlsplit(target)
                if issued_state[0] is None and p.hostname == "jaccount.sjtu.edu.cn" and p.path == "/oauth2/authorize":
                    values = parse_qs(p.query).get("state", [])
                    if len(values) == 1 and values[0]:
                        issued_state[0] = values[0]
            url = PAN + "/user/v1/sign-in/sso-login-redirect/xpw8ou8y?" + urlencode(
                {"auto_redirect": "true", "from": "web", "custom_state": state})
            status, final, _ = self._request("GET", url, redirect_observer=observe)
            p = urlsplit(final)
            query = parse_qs(p.query)
            if p.hostname == "jaccount.sjtu.edu.cn":
                d["needs_login"] = True
                self._write(d)
                raise CampusSSOError("校园登录已过期，请重新登录一次。", "needs_login")
            if (status != 200 or p.hostname != "pan.sjtu.edu.cn" or len(query.get("code", [])) != 1
                    or not issued_state[0] or query.get("state") != [issued_state[0]]):
                raise CampusSSOError("云盘登录回调未通过状态校验。", "invalid_callback")
            verify = PAN + "/user/v1/sign-in/verify-account-login/xpw8ou8y?" + urlencode(
                {"device_id": "sjtu-la-" + d["device_id"], "type": "sso", "credential": query["code"][0]})
            value = self._json("POST", verify)
            token = value.get("userToken")
            if not isinstance(token, str) or not 32 <= len(token) <= 4096 or any(c.isspace() for c in token):
                raise CampusSSOError("云盘未返回有效凭据。", "invalid_response")
            d["cloud"] = {"token": token, "expires_at": self._expiry(self.clock(), value.get("expiresIn"), 86400)}
            self._write(d)
            return token

    def _mail_token(self, *, force=False):
        with self._transaction():
            d = self._login_data()
            cached = d.get("mail", {})
            if not force and cached.get("token") and cached.get("expires_at", 0) > self.clock()+30:
                return cached["token"]
            status, final, _ = self._request("GET", "https://my.sjtu.edu.cn/")
            if 500 <= status < 600:
                raise CampusSSOError("校园服务暂时不可用，请稍后重试。", "network_error")
            if urlsplit(final).hostname != "my.sjtu.edu.cn":
                d["needs_login"] = True
                self._write(d)
                raise CampusSSOError("校园登录已过期，请重新登录一次。", "needs_login")
            status, final, _ = self._request("GET", MAIL + "/")
            if 500 <= status < 600:
                raise CampusSSOError("校园服务暂时不可用，请稍后重试。", "network_error")
            token = next((c.value for c in self.client.cookies.jar if c.name == "ZM_AUTH_TOKEN"
                          and c.domain.lstrip(".") == "mail.sjtu.edu.cn"), None)
            if status != 200 or urlsplit(final).hostname != "mail.sjtu.edu.cn" or not token:
                raise CampusSSOError("邮箱登录未完成，请重新登录校园账户。", "needs_login")
            cookies = [{"name": c.name, "value": c.value, "domain": c.domain, "path": c.path}
                       for c in self.client.cookies.jar if c.domain.lstrip(".") == "mail.sjtu.edu.cn"]
            d["mail"] = {"token": token, "expires_at": self.clock()+3600, "cookies": cookies}
            self._write(d)
            return token

    def soap(self, name, params):
        if name not in {"GetFolderRequest", "SearchRequest", "GetMsgRequest", "GetInfoRequest"}:
            raise CampusSSOError("此校园邮箱操作不受支持。", "invalid_operation")
        with self.lock:
            for attempt in range(2):
                token = self._mail_token(force=bool(attempt))
                payload = {"Header": {"context": {"_jsns": "urn:zimbra", "format": {"type": "js"}, "authToken": token}},
                           "Body": {name: {"_jsns": "urn:zimbraAccount" if name=="GetInfoRequest" else "urn:zimbraMail", **params}}}
                status, _, raw = self._request("POST", SOAP, body=json.dumps(payload).encode(), authenticated=False)
                try:
                    value = json.loads(raw)
                except (ValueError, UnicodeError):
                    raise CampusSSOError("校园邮箱响应无效。", "invalid_response") from None
                if not isinstance(value, dict):
                    raise CampusSSOError("校园邮箱响应无效。", "invalid_response")
                body = value.get("Body", {})
                if not isinstance(body, dict):
                    raise CampusSSOError("校园邮箱响应无效。", "invalid_response")
                fault = body.get("Fault", {})
                if not isinstance(fault, dict):
                    raise CampusSSOError("校园邮箱响应无效。", "invalid_response")
                detail = fault.get("Detail", {})
                if not isinstance(detail, dict):
                    raise CampusSSOError("校园邮箱响应无效。", "invalid_response")
                error = detail.get("Error", {})
                if not isinstance(error, dict):
                    raise CampusSSOError("校园邮箱响应无效。", "invalid_response")
                code = error.get("Code")
                if code is not None and not isinstance(code, str):
                    raise CampusSSOError("校园邮箱响应无效。", "invalid_response")
                if code in {"service.AUTH_REQUIRED", "service.AUTH_EXPIRED"}:
                    if attempt == 0:
                        continue
                    raise CampusSSOError("邮箱登录已过期，请重新登录一次。", "needs_login")
                if fault:
                    raise CampusSSOError("校园邮箱请求未完成。", "service_rejected")
                if status != 200:
                    raise CampusSSOError("校园邮箱请求未完成。", "service_rejected")
                result = body.get(name.replace("Request", "Response"))
                if not isinstance(result, dict):
                    raise CampusSSOError("校园邮箱响应不完整。", "invalid_response")
                return result

    def mail_binary(self, path):
        url = urljoin(MAIL + "/", path)
        if urlsplit(url).netloc != "mail.sjtu.edu.cn" or not urlsplit(url).path.startswith("/service/"):
            raise CampusSSOError("邮件附件地址无效。", "invalid_url")
        with self.lock:
            self._mail_token()
            d = self._read()
            self._seed(d)
            for c in d.get("mail", {}).get("cookies", []):
                self.client.cookies.set(c["name"], c["value"], domain=c["domain"], path=c["path"])
            status, final, raw = self._request("GET", url)
            if status != 200 or urlsplit(final).hostname != "mail.sjtu.edu.cn":
                raise CampusSSOError("邮件附件读取失败。", "service_rejected")
            return raw

    def mail_account(self):
        info = self.soap("GetInfoRequest", {"sections": "mbox"})
        name = info.get("name")
        if not isinstance(name, str) or "@" not in name or len(name) > 256:
            raise CampusSSOError("无法确认校园邮箱账户。", "invalid_response")
        with self._transaction():
            d = self._read()
            d["mail_account"] = name
            self._write(d)
        return name

    def record_synced(self):
        with self._transaction():
            data = self._read()
            data["last_synced_at"] = self.clock()
            self._write(data)
