"""本机加密配置文件；读取不调用系统钥匙串，也不弹出密码窗口。"""
from __future__ import annotations
from contextlib import contextmanager
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import threading
import time
from cryptography.fernet import Fernet, InvalidToken

MAX_BYTES = 4_194_304


class LocalCredentialError(RuntimeError):
    def __init__(self, reason='unavailable'):
        messages = {
            'unavailable': '本机加密配置暂不可用，原文件已保留，请检查配置备份。',
            'missing_key': '加密密钥文件缺失，原配置已保留；请恢复同一备份中的密钥与配置文件。',
            'invalid_data': '本机配置无法解密或校验，原文件已保留；请恢复同一备份中的密钥与配置文件。',
            'permission_denied': '本机配置目录或文件拒绝访问，原配置已保留；请检查当前用户权限后重试连接。',
            'file_busy': '本机配置文件被占用，原配置已保留；请关闭其他应用实例后重试连接。',
        }
        self.reason = reason if reason in messages else 'unavailable'
        super().__init__(messages[self.reason])


def local_error(exc):
    """只暴露固定原因，禁止把异常路径、文件内容或凭据传给界面。"""
    if isinstance(exc, LocalCredentialError):
        return exc
    if isinstance(exc, TimeoutError) or getattr(exc, 'winerror', None) in {32, 33}:
        return LocalCredentialError('file_busy')
    if isinstance(exc, PermissionError):
        return LocalCredentialError('permission_denied')
    if isinstance(exc, (InvalidToken, ValueError, UnicodeError)):
        return LocalCredentialError('invalid_data')
    return LocalCredentialError()


def validated_local_root(root, error_type=LocalCredentialError):
    """拒绝自定义祖先链接，允许 macOS 固定系统别名后统一实际路径。"""
    path = Path(os.path.abspath(root))
    aliases = {Path('/tmp'): Path('/private/tmp'), Path('/var'): Path('/private/var'),
               Path('/etc'): Path('/private/etc')} if sys.platform == 'darwin' else {}
    try:
        for component in (path, *path.parents):
            if component.is_symlink():
                if (component not in aliases or component.resolve() != aliases[component]
                        or component.lstat().st_uid != 0):
                    raise error_type()
            if getattr(component, 'is_junction', lambda: False)():
                raise error_type()
            try:
                info = component.lstat()
            except FileNotFoundError:
                continue
            # Python 3.10/3.11 没有 Path.is_junction，仍检查 Windows 目录挂载点。
            if getattr(info, 'st_reparse_tag', 0) == getattr(stat, 'IO_REPARSE_TAG_MOUNT_POINT', 0xA0000003):
                raise error_type()
        return path.resolve()
    except Exception as exc:
        if error_type is LocalCredentialError:
            raise local_error(exc) from None
        raise error_type() from None


class LocalCredentialStore:
    uses_local_store = True
    allow_interaction = False
    backend_kind = 'encrypted_local_file'

    def __init__(self, root=None):
        shared_root = os.environ.get('SJTU_VERSION_ROOT')
        active_root = os.environ.get('SJTU_APP_SUPPORT_DIR')
        if shared_root and (root is None or (active_root and Path(root).absolute() == Path(active_root).absolute())):
            root = Path(shared_root)
        if root is None:
            from .database import APP_SUPPORT_DIR
            root = APP_SUPPORT_DIR
        self.directory = validated_local_root(root) / 'local-config'
        self.key_path = self.directory / 'credentials-v1.key'
        self.path = self.directory / 'credentials-v1.bin'
        self.lock_path = self.directory / 'credentials-v1.lock'
        self.lock = threading.RLock()

    def _directory(self, create=False):
        validated_local_root(self.directory)
        if not self.directory.exists():
            if not create:
                return False
            self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        info = self.directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or (os.name == "posix" and stat.S_IMODE(info.st_mode) != 0o700):
            raise LocalCredentialError()
        if hasattr(os, 'getuid') and info.st_uid != os.getuid():
            raise LocalCredentialError()
        return True

    def _read(self, path, limit):
        if path.is_symlink():
            raise LocalCredentialError()
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0))
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                raise LocalCredentialError()
            if os.name == 'posix' and stat.S_IMODE(info.st_mode) != 0o600:
                raise LocalCredentialError()
            if hasattr(os, 'getuid') and info.st_uid != os.getuid():
                raise LocalCredentialError()
            with os.fdopen(fd, 'rb', closefd=False) as stream:
                return stream.read(limit + 1)
        finally:
            os.close(fd)

    @contextmanager
    def _locked(self):
        self._directory(create=True)
        if self.lock_path.is_symlink():
            raise LocalCredentialError()
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or (os.name == 'posix' and stat.S_IMODE(info.st_mode) != 0o600):
                raise LocalCredentialError()
            if hasattr(os, 'getuid') and info.st_uid != os.getuid():
                raise LocalCredentialError()
            from .local_file_lock import exclusive_file_lock
            with exclusive_file_lock(fd, timeout=5):
                yield
        finally:
            os.close(fd)

    def _cipher(self, create=False):
        if not self.key_path.exists():
            if self.path.exists() or not create:
                raise LocalCredentialError('missing_key')
            key = Fernet.generate_key()
            fd = os.open(self.key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0), 0o600)
            try:
                with os.fdopen(fd, 'wb', closefd=False) as stream:
                    stream.write(key)
                    stream.flush()
                    os.fsync(stream.fileno())
            finally:
                os.close(fd)
        return Fernet(self._read(self.key_path, 44))

    def _document(self):
        if not self.path.exists():
            return {'version': 1, 'entries': {}}
        raw = self._cipher().decrypt(self._read(self.path, MAX_BYTES))
        return self._validate_document(json.loads(raw))

    def _validate_document(self, result):
        if not isinstance(result, dict) or set(result) != {'version', 'entries'} or result['version'] != 1:
            raise LocalCredentialError('invalid_data')
        if not isinstance(result['entries'], dict) or len(result['entries']) > 1024:
            raise LocalCredentialError('invalid_data')
        for identity, row in result['entries'].items():
            if not isinstance(row, dict) or set(row) != {'service', 'account', 'value'} or any(not isinstance(v, str) for v in row.values()):
                raise LocalCredentialError('invalid_data')
            if identity != self._id(row['service'], row['account']):
                raise LocalCredentialError('invalid_data')
        return result

    @staticmethod
    def _id(service, account):
        import hashlib
        return hashlib.sha256(json.dumps([service, account]).encode()).hexdigest()

    def _write(self, document):
        # 写入与回读遵循相同约束，拒绝超限时保留原加密文件。
        self._validate_document(document)
        # 二进制 UTF-8 写入：Windows 文本换行转换不参与加密和校验。
        raw = json.dumps(document, ensure_ascii=False).encode('utf-8')
        if len(raw) > MAX_BYTES // 2:
            raise LocalCredentialError()
        encrypted = self._cipher(create=True).encrypt(raw)
        fd, name = tempfile.mkstemp(prefix='.credentials-', dir=self.directory)
        temporary = Path(name)
        try:
            try:
                with os.fdopen(fd, 'wb', closefd=False) as stream:
                    stream.write(encrypted)
                    stream.flush()
                    os.fsync(stream.fileno())
            finally:
                os.close(fd)
            if self.path.is_symlink():
                raise LocalCredentialError()
            # Windows 读者短暂持有句柄时不允许替换；拒写不盲目重试。
            for attempt in range(6):
                try:
                    os.replace(temporary, self.path)
                    break
                except OSError as exc:
                    if getattr(exc, 'winerror', None) not in {32, 33} or attempt == 5:
                        raise
                    time.sleep(0.05)
            if os.name == 'posix':
                directory_fd = os.open(self.directory, os.O_RDONLY)
                try: os.fsync(directory_fd)
                finally: os.close(directory_fd)
        finally:
            temporary.unlink(missing_ok=True)

    def get_password(self, service, account):
        try:
            with self.lock:
                if not self._directory():
                    return None
                row = self._document()['entries'].get(self._id(service, account))
                return row['value'] if row else None
        except Exception as exc:
            raise local_error(exc) from None

    def set_password(self, service, account, value):
        if any(not isinstance(v, str) for v in (service, account, value)):
            raise LocalCredentialError()
        try:
            with self.lock, self._locked():
                document = self._document()
                document['entries'][self._id(service, account)] = dict(service=service, account=account, value=value)
                self._write(document)
        except Exception as exc:
            raise local_error(exc) from None

    def compare_and_set_passwords(self, expected, replacements):
        """在同一文件锁中校验并写入配置和迁移记录；冲突时不写文件。"""
        if not isinstance(expected, dict) or not isinstance(replacements, dict):
            raise LocalCredentialError()
        for identity, value in (*expected.items(), *replacements.items()):
            if (not isinstance(identity, tuple) or len(identity) != 2
                    or any(not isinstance(part, str) for part in identity)
                    or (value is not None and not isinstance(value, str))):
                raise LocalCredentialError()
        if any(value is None for value in replacements.values()):
            raise LocalCredentialError()
        try:
            with self.lock, self._locked():
                document = self._document()
                for (service, account), value in expected.items():
                    row = document['entries'].get(self._id(service, account))
                    if (None if row is None else row['value']) != value:
                        return False
                for (service, account), value in replacements.items():
                    document['entries'][self._id(service, account)] = dict(service=service, account=account, value=value)
                self._write(document)
                return True
        except Exception as exc:
            raise local_error(exc) from None

    def delete_password(self, service, account):
        try:
            with self.lock, self._locked():
                document = self._document()
                if document['entries'].pop(self._id(service, account), None) is not None:
                    self._write(document)
        except Exception as exc:
            raise local_error(exc) from None

    def delete_service_passwords(self, services):
        """在同一文件锁中删除指定服务的条目，保留其他配置。"""
        if not isinstance(services, (tuple, list)) or not services or any(not isinstance(v, str) or not v for v in services):
            raise LocalCredentialError()
        try:
            with self.lock, self._locked():
                document = self._document()
                removed = [key for key, row in document['entries'].items() if row.get('service') in services]
                for key in removed:
                    del document['entries'][key]
                if removed:
                    self._write(document)
                return len(removed)
        except Exception as exc:
            raise local_error(exc) from None
