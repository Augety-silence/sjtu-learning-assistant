"""Windows 官方 Setup 下载交接；只保存与定位文件，不启动安装程序。"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import uuid

from .update_service import DownloadPlan, UpdateServiceError, require_sha256


def setup_name(version: str) -> str:
    if not isinstance(version, str) or not re.fullmatch(r'\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?', version):
        raise UpdateServiceError('新版安装包版本无效。')
    return f'SJTU-Learning-Assistant-{version}-Windows-x64-Setup.exe'


def windows_desktop_directory() -> Path:
    """使用系统真实桌面路径，兼容中文用户名、OneDrive和重定向桌面。"""
    if os.name != 'nt':
        raise UpdateServiceError('当前环境没有 Windows 桌面目录。')
    from ctypes import wintypes
    class GUID(ctypes.Structure):
        _fields_ = [('Data1', wintypes.DWORD), ('Data2', wintypes.WORD),
                    ('Data3', wintypes.WORD), ('Data4', ctypes.c_ubyte * 8)]
    folder = GUID.from_buffer_copy(uuid.UUID('B4BFCC3A-DB2C-424C-B029-7FE99A87C641').bytes_le)
    output = ctypes.c_wchar_p()
    shell = ctypes.WinDLL('shell32', use_last_error=True)
    ole = ctypes.WinDLL('ole32', use_last_error=True)
    lookup = shell.SHGetKnownFolderPath
    lookup.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
    lookup.restype = ctypes.c_long
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole.CoTaskMemFree.restype = None
    try:
        if lookup(ctypes.byref(folder), 0, None, ctypes.byref(output)) != 0 or not output.value:
            raise UpdateServiceError('无法读取系统桌面位置，请检查桌面目录是否可用。')
        desktop = Path(output.value)
        if not desktop.is_absolute() or not desktop.is_dir():
            raise UpdateServiceError('系统桌面目录不可用，请恢复后重试。')
        return desktop.resolve()
    finally:
        if output:
            ole.CoTaskMemFree(ctypes.cast(output, ctypes.c_void_p))


def verify_setup(package: Path, version: str, size: int, sha256: str) -> None:
    """校验官方下载字节与PE容器，不将摘要校验表述为Windows信任签名。"""
    if package.is_symlink() or not stat.S_ISREG(package.stat().st_mode) or package.stat().st_size != size:
        raise UpdateServiceError('桌面安装包已被修改或丢失，请重新下载。')
    setup_name(version)
    require_sha256(package, sha256)
    with package.open('rb') as stream:
        header = stream.read(64)
        if len(header) != 64 or header[:2] != b'MZ':
            raise UpdateServiceError('官方安装包不是有效的 Windows Setup 程序。')
        offset = int.from_bytes(header[60:64], 'little')
        if offset < 64 or offset > min(size - 24, 1024 * 1024):
            raise UpdateServiceError('官方 Windows 安装包结构无效。')
        stream.seek(offset)
        if stream.read(4) != b'PE\x00\x00':
            raise UpdateServiceError('官方 Windows 安装包结构无效。')


def publish_setup(package: Path, plan: DownloadPlan, desktop: Path) -> Path:
    name = setup_name(plan.version)
    if plan.asset_name != name:
        raise UpdateServiceError('Windows 更新需要官方 Setup.exe 安装包，请查看发布页。')
    desktop = desktop.resolve(strict=True)
    if not desktop.is_dir():
        raise UpdateServiceError('桌面目录不可用。')
    verify_setup(package, plan.version, plan.size, plan.sha256)
    destination = desktop / name
    # 同名用户文件不覆盖；已校验的相同安装包可直接恢复交接。
    if destination.exists() or destination.is_symlink():
        verify_setup(destination, plan.version, plan.size, plan.sha256)
        return destination
    fd, filename = tempfile.mkstemp(prefix='.sjtu-update-', suffix='.part', dir=desktop)
    temporary = Path(filename)
    try:
        with os.fdopen(fd, 'wb') as output, package.open('rb') as source:
            shutil.copyfileobj(source, output, 1024 * 1024)
            output.flush()
            os.fsync(output.fileno())
        verify_setup(temporary, plan.version, plan.size, plan.sha256)
        if os.name == 'nt':
            # 保留互联网来源标记，由Windows正常判断程序签名和信任状态。
            Path(str(temporary) + ':Zone.Identifier').write_text(
                '[ZoneTransfer]\nZoneId=3\nHostUrl=https://github.com/Augety-silence/sjtu-learning-assistant/\n',
                encoding='utf-8')
            # Windows rename 不覆盖同名文件；MOTW随文件一起移动。
            temporary.rename(destination)
        else:
            os.link(temporary, destination)
        return destination
    except FileExistsError:
        verify_setup(destination, plan.version, plan.size, plan.sha256)
        return destination
    except OSError as exc:
        raise UpdateServiceError('无法将安装包保存到桌面，请检查空间与目录权限后重试。') from exc
    finally:
        temporary.unlink(missing_ok=True)
