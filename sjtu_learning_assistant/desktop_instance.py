"""同一数据目录只运行一个桌面实例；重复启动通过本机文件唤回窗口。"""
from __future__ import annotations

import errno
import json
import logging
import os
from pathlib import Path
import stat
import sys
import threading
import uuid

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
        temporary = self.directory / (uuid.uuid4().hex + ".tmp")
        try:
            with temporary.open("xb") as stream:
                stream.write(b'{"show":true}\n')
            if os.name != "nt":
                temporary.chmod(0o600)
            os.replace(temporary, self.request)
        finally:
            temporary.unlink(missing_ok=True)

    def watch(self, show):
        """仅在原生窗口就绪后调用；启动期间收到的请求保留到此时。"""
        if self.worker is not None:
            return
        def run():
            while not self.stopped.wait(0.2):
                try:
                    if self.request.is_file():
                        self.request.unlink()
                        show()
                        LOGGER.info("重复启动已请求恢复主窗口。")
                except Exception as error:
                    LOGGER.warning("主窗口恢复未完成；exception_type=%s", type(error).__name__)
        self.worker = threading.Thread(target=run, name="desktop-instance-window", daemon=True)
        self.worker.start()

    def close(self):
        self.stopped.set()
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
