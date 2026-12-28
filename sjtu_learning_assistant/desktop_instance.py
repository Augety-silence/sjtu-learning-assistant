"""同一数据目录只运行一个桌面实例；重复启动通过本机文件唤回窗口。"""
from __future__ import annotations

import errno
import json
import logging
import os
from pathlib import Path
import select
import stat
import sys
import threading
from time import monotonic, sleep

LOGGER = logging.getLogger(__name__)


class DesktopInstanceError(RuntimeError):
    pass


class DesktopInstance:
    def __init__(self, root: Path):
        self.directory = Path(root) / "run" / "desktop-instance"
        self.path = self.directory / "owner.lock"
        self.request = self.directory / "show-window.json"
        self.fd = None
        self.stopped = threading.Event()
        self.worker = None
        self._wake_pipe: tuple[int, int] | None = None

    def acquire(self) -> bool:
        """返回 False 表示已请求正在运行的实例展示窗口。锁文件永不删除。"""
        try:
            self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
            info = self.directory.lstat()
            if not stat.S_ISDIR(info.st_mode):
                raise DesktopInstanceError("桌面实例目录无效。")
            if os.name != "nt" and (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700):
                raise DesktopInstanceError("桌面实例目录权限无效。")
            flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
            self.fd = os.open(self.path, flags, 0o600)
            info = os.fstat(self.fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise DesktopInstanceError("桌面实例锁文件无效。")
            if os.name != "nt" and (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600):
                raise DesktopInstanceError("桌面实例锁文件权限无效。")
            try:
                self._lock()
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                self._request_window()
                os.close(self.fd)
                self.fd = None
                return False
            # 不清除启动期间的新请求：旧请求最多触发一次无害的窗口恢复，
            # 先清除再初始化会丢失刚拿锁时同时到达的重复启动。
            os.lseek(self.fd, 0, os.SEEK_SET)
            os.write(self.fd, b"\0" + json.dumps({"pid": os.getpid()}).encode("ascii"))
            os.ftruncate(self.fd, os.lseek(self.fd, 0, os.SEEK_CUR))
            return True
        except (OSError, DesktopInstanceError) as error:
            self.close()
            if isinstance(error, DesktopInstanceError):
                raise
            raise DesktopInstanceError("桌面实例协调无法初始化，请检查应用数据目录的权限。") from error

    def _lock(self):
        os.lseek(self.fd, 0, os.SEEK_SET)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(self.fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _request_window(self):
        if os.name == "nt":
            try:
                import ctypes
                os.lseek(self.fd, 1, os.SEEK_SET)
                owner = json.loads(os.read(self.fd, 128))
                ctypes.windll.user32.AllowSetForegroundWindow(int(owner["pid"]))
            except (OSError, ValueError, KeyError, AttributeError):
                pass
        # 唤回是同一个意图，已有请求即可合并。独占创建空标记，避免Windows
        # 正在读取/删除或其他重复启动并发替换同一目标时触发WinError 5。
        deadline = monotonic() + 1.0
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        while True:
            # Windows对目录执行独占创建可能只报Access Denied；先用lstat
            # 严格检查已有目标，让异常路径与短暂的删除共享冲突分别处理。
            try:
                self._request_info()
            except FileNotFoundError:
                pass
            except OSError as error:
                if not self._request_deleting(error):
                    raise
            else:
                return
            try:
                descriptor = os.open(self.request, flags, 0o600)
            except FileExistsError:
                try:
                    self._request_info()
                    return
                except FileNotFoundError as error:
                    retry_error = error
                except OSError as error:
                    if not self._request_deleting(error):
                        raise
                    retry_error = error
            except OSError as error:
                if not self._request_deleting(error):
                    raise
                retry_error = error
                try:
                    self._request_info()
                    return
                except FileNotFoundError:
                    pass
                except OSError as error:
                    if not self._request_deleting(error):
                        raise
                    retry_error = error
            else:
                try:
                    # POSIX的watch可在close前消费并unlink此新标记；nlink=0仍是
                    # 刚独占创建的私有descriptor，唤回已送达，不再发布第二次。
                    self._validate_request(os.fstat(descriptor), created=True)
                finally:
                    os.close(descriptor)
                return
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise retry_error
            sleep(min(0.02, remaining))

    @staticmethod
    def _request_deleting(error):
        return sys.platform == "win32" and getattr(error, "winerror", None) in (5, 32, 33)

    @staticmethod
    def _validate_request(info, *, created=False):
        attributes = getattr(info, "st_file_attributes", 0)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink not in ((0, 1) if created else (1,)) or info.st_size > 1024
                or attributes & (getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
                                 | getattr(stat, "FILE_ATTRIBUTE_READONLY", 1))):
            raise DesktopInstanceError("桌面窗口恢复请求文件无效。")
        if os.name != "nt" and (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600):
            raise DesktopInstanceError("桌面窗口恢复请求文件权限无效。")

    def _request_info(self):
        info = self.request.lstat()
        self._validate_request(info)
        return info

    def watch(self, show):
        """仅在原生窗口就绪后调用；启动期间收到的请求保留到此时。"""
        if self.worker is not None:
            return

        def consume():
            try:
                self._request_info()
                self.request.unlink()
                show()
                LOGGER.info("重复启动已请求恢复主窗口。")
            except FileNotFoundError:
                pass
            except Exception as error:
                LOGGER.warning("主窗口恢复未完成；exception_type=%s", type(error).__name__)

        def run():
            if hasattr(select, "kqueue"):
                dir_fd = None
                kq = None
                read_fd = None
                try:
                    self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
                    flags = getattr(os, "O_EVTONLY", os.O_RDONLY)
                    dir_fd = os.open(self.directory, flags)
                    read_fd, write_fd = os.pipe()
                    self._wake_pipe = (read_fd, write_fd)
                    kq = select.kqueue()
                    events = [
                        select.kevent(
                            dir_fd,
                            filter=select.KQ_FILTER_VNODE,
                            flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                            fflags=select.KQ_NOTE_WRITE | select.KQ_NOTE_RENAME | select.KQ_NOTE_EXTEND,
                        ),
                        select.kevent(
                            read_fd,
                            filter=select.KQ_FILTER_READ,
                            flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                        ),
                    ]
                    kq.control(events, 0, 0)
                    # Check any request written before kqueue registration.
                    consume()
                    while not self.stopped.is_set():
                        fired = kq.control(None, 2, 30.0)
                        if self.stopped.is_set():
                            break
                        if fired or self.request.exists():
                            consume()
                    return
                except Exception:
                    # Fall back to low-frequency polling if kqueue is unavailable.
                    pass
                finally:
                    if kq is not None:
                        try:
                            kq.close()
                        except OSError:
                            pass
                    if dir_fd is not None:
                        try:
                            os.close(dir_fd)
                        except OSError:
                            pass
                    pipe = self._wake_pipe
                    self._wake_pipe = None
                    if pipe is not None:
                        for pfd in pipe:
                            try:
                                os.close(pfd)
                            except OSError:
                                pass
            consume()
            while not self.stopped.wait(0.5):
                consume()
        self.worker = threading.Thread(target=run, name="desktop-instance-window", daemon=True)
        self.worker.start()

    def close(self):
        self.stopped.set()
        pipe = self._wake_pipe
        if pipe is not None:
            try:
                os.write(pipe[1], b"x")
            except OSError:
                pass
        if self.worker is not None and self.worker is not threading.current_thread():
            self.worker.join(timeout=1)
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def restore_window(window):
    """恢复与激活在各平台的原生 UI 线程执行。"""
    if sys.platform == "darwin":
        import AppKit
        from PyObjCTools import AppHelper
        def show():
            native = window.native
            if native.isMiniaturized():
                native.deminiaturize_(None)
            native.makeKeyAndOrderFront_(None)
            AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        AppHelper.callAfter(show)
    elif sys.platform == "win32":
        from System import Action
        from System.Windows.Forms import FormWindowState
        def show():
            native = window.native
            if native.IsDisposed:
                return
            if native.WindowState == FormWindowState.Minimized:
                native.WindowState = FormWindowState.Normal
            native.Show()
            native.Activate()
        window.native.BeginInvoke(Action(show))
    else:
        window.restore()
        window.show()
