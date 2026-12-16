"""正常启动的版本初始化失败须在进入桌面模块前给出安全诊断。"""
import os
from pathlib import Path
import stat
import sys
import time


_MAX_LOG_BYTES = 16 * 1024
_SAFE_ERROR_TYPES = {
    "VersionProfileError", "SettingsError", "ImportError", "ModuleNotFoundError",
    "OSError", "PermissionError", "RuntimeError", "ValueError",
}
_FAILURE_MESSAGE = "版本配置初始化失败，应用未启动。原资料已保留，请查看启动诊断日志或联系支持人员。"


def _is_redirected(path):
    if path.is_symlink():
        return True
    if not path.exists():
        return False
    return bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400)


def _write_failure_log(error_type):
    """只追加固定阶段和允许的异常类型；不读取配置，不覆盖既有日志。"""
    try:
        raw = os.environ.get("LOCALAPPDATA", "")
        root = Path(raw)
        if (not root.is_absolute() or raw.startswith(("\\\\", "//"))
                or ".." in root.parts or any(ord(char) < 32 for char in raw)):
            return False
        directory = root / "SJTU Learning Assistant" / "logs"
        if any(_is_redirected(path) for path in (directory, *directory.parents)):
            return False
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        return _append_failure_log(directory, error_type)
    except (OSError, ValueError):
        return False


def _append_failure_log(directory, error_type):
    # 非阻塞文件锁使并发启动也遵守日志上限；关闭描述符即释放锁。
    lock_path = directory / "startup.lock"
    if _is_redirected(lock_path):
        return False
    flags = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT | flags, 0o600)
    with os.fdopen(descriptor, "r+b") as lock:
        metadata = os.fstat(lock.fileno())
        if (not stat.S_ISREG(metadata.st_mode)
                or getattr(metadata, "st_file_attributes", 0) & 0x400
                or metadata.st_size not in (0, 1)):
            return False
        if metadata.st_size == 0:
            lock.write(b"\0")
            lock.flush()
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        target = directory / "startup.log"
        if _is_redirected(target):
            return False
        line = (str(int(time.time())) + " startup_failure stage=version_runtime error_type="
                + error_type + "\n").encode("utf-8")
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_APPEND | flags, 0o600)
        with os.fdopen(descriptor, "ab") as stream:
            metadata = os.fstat(stream.fileno())
            if (not stat.S_ISREG(metadata.st_mode)
                    or getattr(metadata, "st_file_attributes", 0) & 0x400
                    or metadata.st_size + len(line) > _MAX_LOG_BYTES):
                return False
            stream.write(line)
        return True


def _report_failure(error):
    name = type(error).__name__
    error_type = name if name in _SAFE_ERROR_TYPES else "unknown"
    logged = _write_failure_log(error_type)
    message = _FAILURE_MESSAGE + (
        " 诊断入口：%LOCALAPPDATA%\\SJTU Learning Assistant\\logs\\startup.log。"
        if logged else " 启动诊断日志无法保存。"
    )
    if sys.stderr is not None:
        try:
            print(message, file=sys.stderr)
        except Exception:
            pass
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, "SJTU 学习助手", 0x10)
        except Exception:
            pass


try:
    from sjtu_learning_assistant.version_bridge import runtime_entry
    runtime_entry()
except Exception as error:
    if (sys.platform != "win32" or not getattr(sys, "frozen", False)
            or (sys.argv[1:] and sys.argv[1].startswith("--"))):
        raise
    _report_failure(error)
    raise SystemExit(1) from None
