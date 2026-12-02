"""macOS 应用凭据统一入口；系统密码只在系统授权窗口输入。"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

from keyring.errors import KeyringError

SERVICE = "SJTU Learning Assistant - Unified Credentials"
ACCOUNT = "application-v1"
LEGACY_SERVICES = (
    "SJTU Learning Assistant - oc.sjtu.edu.cn",
    "SJTU Learning Assistant - mail.sjtu.edu.cn",
    "SJTU Learning Assistant - AI Classification",
    "SJTU Learning Assistant - Speech Recognition",
    "SJTU Learning Assistant - SJTU Pan",
    "SJTU Learning Assistant - PostgreSQL",
)
MCP_SERVICE = "SJTU Learning Assistant - MCP Secrets"
CAMPUS_SESSION_SERVICE = "SJTU Learning Assistant - Campus Web Session"
SCHOOL_MODEL_SERVICE = "SJTU Learning Assistant - School Model API"
MAX_BYTES = 1_048_576


def local_web_test(root=None):
    from .campus_web_session import local_test_enabled
    if root is None:
        configured=os.environ.get('SJTU_APP_SUPPORT_DIR')
        root=Path(configured) if configured else Path.home()/'Library/Application Support/SJTU Learning Assistant'
    return local_test_enabled(root)


class UnifiedKeychainError(KeyringError):
    """只包含固定提示和系统状态码，不携带原始异常或凭据。"""
    def __init__(self, message="统一钥匙串暂不可用，请在设置中重新授权。", status=None):
        self.status = status
        super().__init__(message)


def credential_id(service, account):
    return hashlib.sha256(json.dumps([service, account], ensure_ascii=False).encode()).hexdigest()


def empty_document():
    return {"version": 1, "entries": {}, "deleted": [], "legacy_scanned": []}


def decode_document(raw):
    if raw is None:
        return empty_document()
    try:
        if len(raw.encode()) > MAX_BYTES:
            raise ValueError()
        result = json.loads(raw)
        if (type(result) is not dict or set(result) != {"version", "entries", "deleted", "legacy_scanned"}
                or result["version"] != 1 or type(result["entries"]) is not dict
                or type(result["deleted"]) is not list or len(result["entries"]) > 512
                or len(result["deleted"]) > 1024 or type(result["legacy_scanned"]) is not list
                or any(service not in LEGACY_SERVICES for service in result["legacy_scanned"])):
            raise ValueError()
        for identity, row in result["entries"].items():
            if (type(row) is not dict or set(row) != {"service", "account", "value"}
                    or any(type(value) is not str for value in row.values())
                    or credential_id(row["service"], row["account"]) != identity):
                raise ValueError()
        if any(type(value) is not str or len(value) != 64 for value in result["deleted"]):
            raise ValueError()
        return result
    except Exception:
        raise UnifiedKeychainError("统一钥匙串内容无法校验，已保留原凭据；请恢复备份。") from None


class UnifiedKeychain:
    def __init__(self, native=None, lock_path=None):
        if native is None:
            from .native_asr_keychain import NativeASRKeychain
            native = NativeASRKeychain()
        self.native = native
        self.lock_path = lock_path
        self.lock = threading.RLock()
        self.document = None
        self.blocked = False
        self.legacy_blocked = set()
        self.migrated = 0

    @contextmanager
    def _interaction(self, allowed):
        previous = self.native.allow_interaction
        self.native.allow_interaction = allowed
        try:
            yield
        finally:
            self.native.allow_interaction = previous

    def _read(self, interactive):
        with self._interaction(interactive):
            return decode_document(self.native.get_password(SERVICE, ACCOUNT))

    def _load(self, interactive=False):
        if self.blocked:
            raise UnifiedKeychainError()
        if self.document is None:
            if not interactive and self.lock_path is not None and local_web_test(self.lock_path.parent):
                self.blocked=True
                raise UnifiedKeychainError('本机网页原理测试暂缓凭据读取；需要时在设置中主动授权。')
            try:
                self.document = self._read(interactive)
            except Exception as exc:
                self.blocked = True
                raise UnifiedKeychainError(status=getattr(exc, "status", None)) from None
        return self.document

    @contextmanager
    def _write_lock(self):
        if self.lock_path is None:
            yield
            return
        import fcntl
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def _persist(self, additions=None, deletions=(), scanned=()):
        """写入前合并最新内容；失败不更新缓存，不先删除原条目。"""
        try:
            with self._write_lock():
                latest = self._read(False)
                for identity, row in (additions or {}).items():
                    latest["entries"][identity] = row
                    if identity in latest["deleted"]:
                        latest["deleted"].remove(identity)
                for identity in deletions:
                    latest["entries"].pop(identity, None)
                    if identity not in latest["deleted"]:
                        latest["deleted"].append(identity)
                for service in scanned:
                    if service not in latest["legacy_scanned"]:
                        latest["legacy_scanned"].append(service)
                encoded = json.dumps(latest, ensure_ascii=False, separators=(",", ":"))
                decode_document(encoded)
                # Update 保留同一条目的 ACL，创建只在原条目不存在时发生。
                self.native.set_password(SERVICE, ACCOUNT, encoded)
                if self._read(False) != latest:
                    raise UnifiedKeychainError("统一钥匙串保存后校验失败，未标记保存成功。")
                self.document = latest
        except UnifiedKeychainError:
            raise
        except Exception as exc:
            self.blocked = True
            raise UnifiedKeychainError(status=getattr(exc, "status", None)) from None

    def get_password(self, service, account):
        with self.lock:
            document = self._load()
            identity = credential_id(service, account)
            if identity in document["entries"]:
                return document["entries"][identity]["value"]
            if identity in document["deleted"] or service not in LEGACY_SERVICES:
                return None
            if identity in self.legacy_blocked or service in self.legacy_blocked:
                raise UnifiedKeychainError("旧凭据尚未迁移，请在设置中点击迁移并授权。")
            try:
                with self._interaction(False):
                    value = self.native.get_password(service, account)
            except Exception:
                self.legacy_blocked.add(identity)
                raise UnifiedKeychainError("旧凭据尚未迁移，请在设置中点击迁移并授权。") from None
            if value is not None:
                self._persist({identity: {"service": service, "account": account, "value": value}})
                self.migrated += 1
            else:
                # 本会话缓存缺失，避免后台重复读取旧条目。
                self.document["deleted"].append(identity)
            return value

    def set_password(self, service, account, value):
        if service not in LEGACY_SERVICES + (MCP_SERVICE, CAMPUS_SESSION_SERVICE, SCHOOL_MODEL_SERVICE) or not isinstance(value, str):
            raise UnifiedKeychainError("不支持此应用凭据类型。")
        with self.lock:
            self._load()
            identity = credential_id(service, account)
            self._persist({identity: {"service": service, "account": account, "value": value}})
            self.legacy_blocked.discard(identity)

    def delete_password(self, service, account):
        with self.lock:
            self._load()
            self._persist(deletions=(credential_id(service, account),))
            self.legacy_blocked.discard(credential_id(service, account))

    def exists(self, service, account):
        with self.lock:
            if self.document is None or self.blocked:
                return None  # 状态查询不触发解密授权。
            identity = credential_id(service, account)
            if identity in self.document["entries"]:
                return True
            if identity in self.document["deleted"]:
                return False
            return None

    def initialize(self, *, retry=False, migrate_interactively=False, interactive=True):
        with self.lock:
            if retry:
                self.blocked = False
                self.document = None
                self.legacy_blocked.clear()
            try:
                document = self._load(interactive)
                additions = {}
                scanned = []
                native = self.native.security
                for service in LEGACY_SERVICES:
                    if service in document["legacy_scanned"] and not migrate_interactively:
                        continue
                    with self._interaction(migrate_interactively):
                        # macOS 不支持 MatchLimitAll + ReturnData，返回 errSecParam(-50)。
                        # 先仅列账户属性，再用 MatchLimitOne 逐账户读取数据。
                        query = {native.kSecClass: native.kSecClassGenericPassword,
                                 native.kSecAttrService: service,
                                 native.kSecReturnAttributes: True, native.kSecMatchLimit: native.kSecMatchLimitAll}
                        if not migrate_interactively:
                            query[native.kSecUseAuthenticationUI] = native.kSecUseAuthenticationUIFail
                        status, rows = native.SecItemCopyMatching(query, None)
                    if status == -25300:
                        scanned.append(service)
                        continue
                    if status:
                        self.legacy_blocked.add(service)
                        # 用户拒绝后不再遍历弹窗，后台扫描始终禁止交互。
                        if migrate_interactively:
                            break
                        continue
                    self.legacy_blocked.discard(service)
                    service_complete = True
                    for row in rows or []:
                        account = str(row[native.kSecAttrAccount])
                        identity = credential_id(service, account)
                        if identity not in document["entries"] and identity not in document["deleted"]:
                            try:
                                with self._interaction(migrate_interactively):
                                    value = self.native.get_password(service, account)
                            except Exception:
                                self.legacy_blocked.add(identity)
                                service_complete = False
                                if migrate_interactively:
                                    break
                                continue
                            if value is not None:
                                additions[identity] = {"service": service, "account": account,
                                                       "value": value}
                    if service_complete:
                        scanned.append(service)
                    elif migrate_interactively:
                        break
                if additions or scanned:
                    self._persist(additions, scanned=scanned)
                    self.migrated += len(additions)
            except Exception:
                self.blocked = True
            return self.status()

    def status(self):
        state = "locked" if self.blocked else "not_initialized" if self.document is None else "migration_required" if self.legacy_blocked else "ready"
        messages = {
            "locked": "授权已取消或钥匙串不可用；后台已停止重复请求，可在此重新授权。",
            "not_initialized": "启动时统一读取凭据，系统密码只在 macOS 授权窗口输入。",
            "migration_required": "部分旧凭据需首次迁移；系统可能逐项要求确认，旧条目会保留。",
            "ready": "已启用统一钥匙串，本次会话复用授权；日历与文件权限由系统独立管理。",
        }
        return {"supported": True, "state": state, "message": messages[state], "pending": len(self.legacy_blocked)}


_default = None
_default_lock = threading.Lock()


def unified_backend():
    global _default
    with _default_lock:
        if _default is None:
            from .database import APP_SUPPORT_DIR
            _default = UnifiedKeychain(lock_path=APP_SUPPORT_DIR / "unified-credentials.lock")
        return _default


def enabled():
    return sys.platform == "darwin" and os.environ.get("PYTHON_KEYRING_BACKEND", "keyring.backends.macOS.Keyring") == "keyring.backends.macOS.Keyring"


def platform_keyring(fallback):
    return unified_backend() if enabled() else fallback


def unified_status():
    if not enabled():
        return {"supported": False, "state": "platform_store", "message": "使用当前平台的系统安全存储。", "pending": 0}
    if _default is None:
        return {"supported": True, "state": "not_initialized", "message": "启动时统一读取凭据，系统密码只在 macOS 授权窗口输入。", "pending": 0}
    return _default.status()


def cached_presence(service, account):
    if enabled() and local_web_test() and (_default is None or _default.document is None or _default.blocked):
        return False  # 测试模式不回退到security命令，避免后台授权和初始化等待。
    return _default.exists(service, account) if enabled() and _default is not None else None
