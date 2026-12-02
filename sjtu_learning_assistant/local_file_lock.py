"""跨平台本机文件锁；Windows 锁定固定字节，POSIX 使用 flock。"""
import os
import time
from contextlib import contextmanager

@contextmanager
def exclusive_file_lock(fd):
    if os.name == 'nt':
        import msvcrt
        deadline = time.monotonic() + 60
        while True:
            os.lseek(fd, 0, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
        try:
            yield
        finally:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
