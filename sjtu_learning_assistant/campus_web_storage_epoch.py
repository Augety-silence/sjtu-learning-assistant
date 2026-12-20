"""原生业务存储观察到账户清除代际的本机元数据；不保存凭据。"""
from __future__ import annotations

import os
import stat
import uuid
from pathlib import Path


class NativeStorageEpoch:
    def __init__(self, root, identity, account_cache):
        if type(identity) is not str or str(uuid.UUID(identity)) != identity:
            raise ValueError('网页存储标识无效。')
        self.path = Path(root) / 'campus-web-sessions' / (identity + '.store-epoch')
        self.cache = account_cache

    def account_epoch(self):
        read = getattr(self.cache, 'account_epoch', None)
        value = read() if callable(read) else 0
        if type(value) is not int or not 0 <= value < 10 ** 18:
            raise ValueError('账户清除代际无效。')
        return value

    def _directory(self):
        from .local_credential_store import validated_local_root
        directory = self.path.parent
        validated_local_root(directory, ValueError)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or (os.name == 'posix' and
                (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700)):
            raise ValueError('网页存储元数据目录无效。')
        return directory

    def stable(self, epoch):
        try:return self.account_epoch() == epoch
        except (OSError,ValueError):return False

    def needs_reset(self, epoch):
        if not self.path.parent.exists():return epoch > 0
        self._directory()
        try:
            fd = os.open(self.path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        except FileNotFoundError:return epoch > 0
        try:
            info = os.fstat(fd)
            if self.path.is_symlink() or not stat.S_ISREG(info.st_mode) or info.st_size > 18 or (
                    os.name == 'posix' and (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600)):
                raise ValueError('网页存储元数据无效。')
            data = os.read(fd, 19)
        finally:os.close(fd)
        if not data or not data.isdigit():raise ValueError('网页存储代际无效。')
        observed = int(data)
        if observed > epoch:raise ValueError('网页存储代际不一致。')
        return observed < epoch

    def restored(self, epoch):
        if not self.stable(epoch):return False
        directory = self._directory()
        if self.path.is_symlink():raise ValueError('网页存储元数据无效。')
        temporary = directory / (uuid.uuid4().hex + '.store-epoch.tmp')
        try:
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(str(epoch).encode('ascii'))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:temporary.unlink(missing_ok=True)
        return self.stable(epoch)
