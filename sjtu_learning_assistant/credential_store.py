"""Centralized, secret-safe access to Canvas and mail credentials."""

from __future__ import annotations

import subprocess
import sys
import threading
from typing import Any

CANVAS_SERVICE = "SJTU Learning Assistant - oc.sjtu.edu.cn"
CANVAS_ACCOUNT = "canvas-access-token"
MAIL_SERVICE = "SJTU Learning Assistant - mail.sjtu.edu.cn"
MAX_SECRET_LENGTH = 4096
# CRED_MAX_CREDENTIAL_BLOB_SIZE: keyring writes UTF-16, i.e. about 1280 characters.
WINDOWS_CREDENTIAL_BLOB_LIMIT = 2560

_lock = threading.RLock()


class CredentialStoreError(RuntimeError):
    """A bounded error that never includes credential values."""


def secret_fits_platform_store(value: str) -> bool:
    """Windows Credential Manager rejects blobs larger than 2560 bytes."""
    return (
        sys.platform != "win32"
        or len(value.encode("utf-16-le")) <= WINDOWS_CREDENTIAL_BLOB_LIMIT
    )


def keyring_backend_hint(exc: BaseException) -> str:
    """Return a value-free hint for missing dependency/backend failures."""
    if isinstance(exc, CredentialStoreError):
        return str(exc)
    from sjtu_learning_assistant.unified_keychain import UnifiedKeychainError
    if isinstance(exc, UnifiedKeychainError):
        return str(exc)
    try:
        from keyring.errors import NoKeyringError  # type: ignore[import-not-found]
    except ImportError:
        return ""
    if isinstance(exc, NoKeyringError):
        return "未检测到可用的系统凭据后端，请重新安装应用后重试。"
    return ""


def credential_storage_name() -> str:
    """Return the user-facing name of the platform credential store."""
    from sjtu_learning_assistant.unified_keychain import configured_shared_keyring
    if configured_shared_keyring() is not None:
        return '本机加密配置文件'
    if sys.platform == "win32":
        return "Windows 凭据管理器"
    if sys.platform == "darwin":
        from sjtu_learning_assistant.unified_keychain import enabled
        if enabled():
            return "本机加密配置文件"
        return "macOS Keychain"
    return "系统安全存储"


def _keyring() -> Any:
    try:
        import keyring  # type: ignore[import-not-found]
    except ImportError as exc:
        raise CredentialStoreError(
            f"缺少 keyring 依赖，无法访问 {credential_storage_name()}。"
        ) from exc
    from sjtu_learning_assistant.unified_keychain import platform_keyring
    return platform_keyring(keyring)


def prepare_credential_write(backend) -> None:
    """只在用户明确保存时重试失败的本机连接；后台查询保持失败缓存。"""
    initialize = getattr(backend, 'initialize', None)
    status = getattr(backend, 'status', None)
    if callable(initialize) and callable(status) and status().get('state') not in {'ready', 'migration_required'}:
        state = initialize(retry=True, interactive=True, migrate_interactively=False)
        if state.get('state') not in {'ready', 'migration_required'}:
            from sjtu_learning_assistant.unified_keychain import UnifiedKeychain, UnifiedKeychainError
            # status.message 由应用固定模板生成，不能使用第三方异常正文。
            if isinstance(backend, UnifiedKeychain) or isinstance(getattr(backend, 'backend', None), UnifiedKeychain):
                raise UnifiedKeychainError(state.get('message', '本机凭据暂不可用，请重试连接。'))
            raise CredentialStoreError('本机凭据暂不可用，请重试连接。')


def _secret(value: object, label: str) -> str:
    if type(value) is not str:
        raise CredentialStoreError(f"{label}格式不正确。")
    clean = value.strip()
    if (
        not clean
        or len(clean) > MAX_SECRET_LENGTH
        or any(ord(character) < 32 or ord(character) == 127 for character in clean)
    ):
        raise CredentialStoreError(f"{label}格式不正确。")
    if not secret_fits_platform_store(clean):
        raise CredentialStoreError(
            f"{label}过长，超出 {credential_storage_name()} 单条凭据 2560 字节的上限。"
        )
    return clean


def normalize_mail_account(value: object) -> str:
    if type(value) is not str:
        raise CredentialStoreError("邮箱账号格式不正确。")
    account = value.strip()
    if not account or len(account) > 320 or any(
        character.isspace() or ord(character) < 32 or ord(character) == 127
        for character in account
    ):
        raise CredentialStoreError("邮箱账号格式不正确。")
    return account


def keychain_item_exists(service: str, account: str) -> bool:
    if sys.platform == "darwin":
        from sjtu_learning_assistant.unified_keychain import enabled, unified_backend
        if enabled():
            # 本机文件可读才算已配置，旧钥匙串元数据不能代替可用凭据。
            backend = unified_backend()
            backend._load()
            return backend.exists(service, account) is True
    if sys.platform != "darwin":
        try:
            return _keyring().get_password(service, account) is not None
        except Exception:
            raise CredentialStoreError("无法查询系统凭据状态。") from None
    try:
        result = subprocess.run(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-s",
                service,
                "-a",
                account,
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise CredentialStoreError("无法查询 macOS Keychain 配置状态。") from None
    if result.returncode == 0:
        return True
    if result.returncode == 44:
        return False
    raise CredentialStoreError("无法查询 macOS Keychain 配置状态。")


def _exists(service: str, account: str) -> bool:
    try:
        with _lock:
            return keychain_item_exists(service, account)
    except Exception:
        raise CredentialStoreError(
            f"无法读取 {credential_storage_name()} 中的配置状态。"
        ) from None


def _save(service: str, account: str, value: object, label: str) -> None:
    clean = _secret(value, label)
    try:
        with _lock:
            backend = _keyring()
            prepare_credential_write(backend)
            backend.set_password(service, account, clean)
    except Exception as exc:
        raise CredentialStoreError(
            f"无法将{label}保存到 {credential_storage_name()}。{keyring_backend_hint(exc)}"
        ) from None


def _delete(service: str, account: str, label: str) -> None:
    backend = _keyring()
    try:
        with _lock:
            existing = backend.get_password(service, account)
            if existing is not None:
                backend.delete_password(service, account)
    except Exception:
        raise CredentialStoreError(
            f"无法从 {credential_storage_name()} 删除{label}。"
        ) from None


def canvas_token_saved() -> bool:
    return _exists(CANVAS_SERVICE, CANVAS_ACCOUNT)


def save_canvas_token(value: object) -> None:
    _save(CANVAS_SERVICE, CANVAS_ACCOUNT, value, "Canvas Access Token")
    from sjtu_learning_assistant.canvas_sync import clear_canvas_credential_cache

    clear_canvas_credential_cache()


def delete_canvas_token() -> None:
    _delete(CANVAS_SERVICE, CANVAS_ACCOUNT, "Canvas Access Token")
    from sjtu_learning_assistant.canvas_sync import clear_canvas_credential_cache

    clear_canvas_credential_cache()


def mail_password_saved(account: object) -> bool:
    if type(account) is not str or not account.strip():
        return False
    return _exists(MAIL_SERVICE, normalize_mail_account(account))


def save_mail_password(account: object, value: object) -> None:
    normalized = normalize_mail_account(account)
    _save(MAIL_SERVICE, normalized, value, "邮箱密码")
    from sjtu_learning_assistant.mail_sync import clear_mail_credential_cache

    clear_mail_credential_cache()


def delete_mail_password(account: object) -> None:
    normalized = normalize_mail_account(account)
    _delete(MAIL_SERVICE, normalized, "邮箱密码")
    from sjtu_learning_assistant.mail_sync import clear_mail_credential_cache

    clear_mail_credential_cache()
