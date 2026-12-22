"""安装前验证与退出后原子替换；仅处理本机协调器产生的私有清单。"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import plistlib
import posixpath
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath

from sjtu_learning_assistant.update_service import UpdateServiceError, SemanticVersion


def _run(argv: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(argv, check=True, capture_output=True, timeout=timeout,
                              env={**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'})
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdateServiceError('新版应用验证或安装准备失败，原版本保持可用。') from exc


def validate_macos_bundle(bundle: Path, installed: Path, version: str) -> None:
    try:
        info = plistlib.loads((bundle / 'Contents/Info.plist').read_bytes())
        previous = plistlib.loads((installed / 'Contents/Info.plist').read_bytes())
        name = info.get('CFBundleExecutable')
        if not isinstance(name, str) or Path(name).name != name or name != 'SJTU Learning Assistant':
            raise ValueError('executable')
        if (info.get('CFBundleIdentifier') != previous.get('CFBundleIdentifier')
                or not info.get('CFBundleIdentifier') or info.get('CFBundleShortVersionString') != version
                or info.get('CFBundleVersion') != version):
            raise ValueError('identity')
        if not (bundle / 'Contents/MacOS' / name).is_file():
            raise ValueError('missing executable')
    except (OSError, ValueError, plistlib.InvalidFileException) as exc:
        raise UpdateServiceError('新版应用身份或版本与官方发布记录不一致。') from exc
    _run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(bundle)])


def extract_windows_package(package: Path, output: Path) -> Path:
    """不接受穿越、符号链接、重复路径或解压炸弹。"""
    with zipfile.ZipFile(package) as archive:
        infos = archive.infolist()
        if len(infos) > 50000 or sum(i.file_size for i in infos) > 4 * 1024 ** 3:
            raise UpdateServiceError('Windows 安装包超出解压预算。')
        seen = set()
        for info in infos:
            name = getattr(info, "orig_filename", info.filename)
            parts = PurePosixPath(name).parts
            if (not parts or name.startswith('/') or '\\' in name or ':' in name
                    or any(p in {'.', '..'} or p.endswith((' ', '.')) for p in parts)
                    or any(ord(c) < 32 for c in name) or len(name) > 1024
                    or stat.S_ISLNK(info.external_attr >> 16) or info.flag_bits & 1):
                raise UpdateServiceError('Windows 安装包含不安全文件路径。')
            folded = name.rstrip('/').casefold()
            if folded in seen:
                raise UpdateServiceError('Windows 安装包含重复路径。')
            seen.add(folded)
            if info.file_size > 1024 ** 3 or (info.file_size > 1024 ** 2 and info.file_size > max(info.compress_size, 1) * 500):
                raise UpdateServiceError('Windows 安装包压缩比例异常。')
        archive.extractall(output)
    candidates = list(output.glob('*/SJTU Learning Assistant.exe'))
    if (output / 'SJTU Learning Assistant.exe').is_file():
        candidates.append(output / 'SJTU Learning Assistant.exe')
    if len(candidates) != 1:
        raise UpdateServiceError('Windows 安装包缺少唯一应用目录。')
    return candidates[0].parent


def extract_macos_package(package: Path, output: Path) -> Path:
    """检查 ZIP 路径与 bundle 内部链接后，使用 ditto 保留 Mac 应用权限。"""
    with zipfile.ZipFile(package) as archive:
        infos = archive.infolist()
        if len(infos) > 50_000 or sum(i.file_size for i in infos) > 4 * 1024 ** 3:
            raise UpdateServiceError('Mac 安装包超出解压预算。')
        seen, roots, links = set(), set(), set()
        for info in infos:
            name = getattr(info, 'orig_filename', info.filename).rstrip('/')
            parts = name.split('/')
            kind = stat.S_IFMT(info.external_attr >> 16)
            if (not name or '\\' in name or ':' in name or len(name) > 1024
                    or any(p in {'', '.', '..'} for p in parts)
                    or any(ord(c) < 32 for c in name) or info.flag_bits & 1
                    or kind not in {0, stat.S_IFREG, stat.S_IFDIR, stat.S_IFLNK}):
                raise UpdateServiceError('Mac 安装包含不安全文件路径。')
            folded = name.casefold()
            if folded in seen:
                raise UpdateServiceError('Mac 安装包含重复路径。')
            seen.add(folded)
            if parts[0] != '__MACOSX':
                if not parts[0].endswith('.app'):
                    raise UpdateServiceError('Mac 安装包仅允许应用及资源元数据。')
                roots.add(parts[0])
            if info.file_size > 1024 ** 3 or (info.file_size > 1024 ** 2 and info.file_size > max(info.compress_size, 1) * 500):
                raise UpdateServiceError('Mac 安装包压缩比例异常。')
            if kind == stat.S_IFLNK:
                if info.file_size > 4096 or parts[0] == '__MACOSX':
                    raise UpdateServiceError('Mac 安装包含不安全链接。')
                try:
                    target = archive.read(info).decode('utf-8')
                except (ValueError, UnicodeError):
                    raise UpdateServiceError('Mac 安装包含无效链接。') from None
                resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), target))
                if (not target or target.startswith('/') or '\\' in target or ':' in target
                        or any(ord(c) < 32 for c in target)
                        or not resolved.startswith(parts[0] + '/') or len(parts) == 1):
                    raise UpdateServiceError('Mac 安装包含越界链接。')
                links.add(folded)
        if len(roots) != 1:
            raise UpdateServiceError('Mac 安装包缺少唯一应用。')
        # 防止解压时先创建链接，再通过该链接写入另一个位置。
        for name in seen:
            parents = PurePosixPath(name).parents
            if any(str(parent) in links for parent in parents):
                raise UpdateServiceError('Mac 安装包试图通过链接写入文件。')
    output.mkdir(mode=0o700)
    _run(['/usr/bin/ditto', '-x', '-k', str(package), str(output)])
    app = output / next(iter(roots))
    if not app.is_dir() or app.is_symlink():
        raise UpdateServiceError('Mac 安装包缺少有效应用目录。')
    return app


def prepare_package(package: Path, target: Path, version: str, job: Path) -> Path:
    SemanticVersion.parse(version)
    if not target.is_dir() or target.is_symlink():
        raise UpdateServiceError('当前安装位置不可安全更新，请重新安装应用。')
    staged = target.with_name('.' + target.name + '.update-' + uuid.uuid4().hex + ('.app' if sys.platform == 'darwin' else ''))
    # 在下载完成后、退出前确认可写，避免退出后才发现 /Applications 权限不足。
    try:
        staged.mkdir(mode=0o700)
    except OSError as exc:
        raise UpdateServiceError('当前安装目录不可写，请从发布页安装到有权限的位置。') from exc
    try:
        if sys.platform == 'darwin' and package.suffix.casefold() == '.zip':
            app = extract_macos_package(package, job / 'extracted')
            validate_macos_bundle(app, target, version)
            shutil.copytree(app, staged, symlinks=True, dirs_exist_ok=True)
            validate_macos_bundle(staged, target, version)
            executable = staged / 'Contents/MacOS/SJTU Learning Assistant'
        elif sys.platform == 'darwin':
            mount = job / 'mount'
            mount.mkdir()
            attached = False
            try:
                _run(['/usr/bin/hdiutil', 'attach', '-readonly', '-nobrowse', '-noautoopen',
                      '-mountpoint', str(mount), str(package)])
                attached = True
                apps = list(mount.glob('*.app'))
                if len(apps) != 1 or apps[0].is_symlink():
                    raise UpdateServiceError('安装映像缺少唯一应用。')
                validate_macos_bundle(apps[0], target, version)
                shutil.copytree(apps[0], staged, symlinks=True, dirs_exist_ok=True)
            finally:
                if attached:
                    _run(['/usr/bin/hdiutil', 'detach', str(mount)])
            validate_macos_bundle(staged, target, version)
            executable = staged / 'Contents/MacOS/SJTU Learning Assistant'
        elif sys.platform == 'win32':
            extracted = extract_windows_package(package, job / 'extracted')
            shutil.copytree(extracted, staged, dirs_exist_ok=True)
            # 保留原安装器卸载入口，用户数据始终在 AppSupport 而非安装目录。
            for old in target.glob('unins*'):
                if old.is_file() and old.suffix.lower() in {'.exe', '.dat', '.msg'}:
                    shutil.copy2(old, staged / old.name)
            executable = staged / 'SJTU Learning Assistant.exe'
        else:
            raise UpdateServiceError('此系统暂不支持自动安装。')
        if sys.platform == 'win32':
            # Windows 版本资源由发行门禁绑定；本机再次读取 PE 文件版本。
            from sjtu_learning_assistant.update_windows_version import file_version
            if file_version(executable) != version:
                raise UpdateServiceError('Windows 新版应用版本与发布记录不一致。')
        report = job / 'startup.json'
        _run([str(executable), '--startup-self-test', str(report)], timeout=180)
        result = json.loads(report.read_text(encoding='utf-8'))
        if (result.get('result') != 'passed' or not result.get('data_isolated')
                or not result.get('network_blocked')):
            raise UpdateServiceError('新版应用启动验证未通过，原版本保持可用。')
        return staged
    except Exception:
        shutil.rmtree(staged, ignore_errors=True)
        raise


def parent_alive(pid: int) -> bool:
    if sys.platform == 'win32':
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_uint32]
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_uint32()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


_MACOS_LIBPROC = None


def _macos_libproc():
    """惰性加载 libproc；不可用时退回 ps 解析。"""
    global _MACOS_LIBPROC
    if _MACOS_LIBPROC is None:
        try:
            library = ctypes.CDLL('/usr/lib/libproc.dylib', use_errno=True)
            library.proc_pidpath.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
            library.proc_pidpath.restype = ctypes.c_int
        except (OSError, AttributeError):
            library = False
        _MACOS_LIBPROC = library
    return _MACOS_LIBPROC


def macos_pid_executable(pid: int) -> str | None:
    """取进程当前真实可执行文件路径；bundle 被改名后仍返回改名后的路径。"""
    library = _macos_libproc()
    if library:
        buffer = ctypes.create_string_buffer(4096)
        if library.proc_pidpath(int(pid), buffer, len(buffer)) > 0:
            return buffer.value.decode('utf-8', 'replace')
        return None
    try:
        output = subprocess.run(['/bin/ps', '-o', 'comm=', '-p', str(int(pid))], check=True,
                                capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return output or None


def macos_bundle_processes(target: Path) -> list[dict[str, object]]:
    """列出可执行文件属于 target 或同目录旧包/暂存包的进程。

    仅按 target 路径匹配会漏掉安装器改名后仍在运行的 ``.backup-*`` 旧进程，
    这些进程会继续按旧 TOC 偏移打开新二进制，产生 zlib/ImportError 链。
    """
    if sys.platform != 'darwin':
        return []
    try:
        parent = target.parent.resolve()
    except OSError:
        return []
    try:
        listing = subprocess.run(['/bin/ps', '-axo', 'pid=,comm='], check=True, capture_output=True,
                                 text=True, timeout=10).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return []
    prefix = str(parent / target.name) + '/'
    found: list[dict[str, object]] = []
    for line in listing:
        parts = line.strip().split(None, 1)
        if len(parts) != 2 or not parts[0].isdigit():
            continue
        if target.name not in parts[1]:
            continue
        pid = int(parts[0])
        path = macos_pid_executable(pid) or parts[1]
        executable = Path(path)
        try:
            resolved = executable.resolve()
        except OSError:
            continue
        if parent not in resolved.parents:
            continue
        bundle = None
        for ancestor in resolved.parents:
            if ancestor.parent == parent:
                bundle = ancestor.name
                break
        if not bundle or not (bundle == target.name or bundle.startswith('.' + target.name + '.')):
            continue
        found.append(dict(pid=pid, executable=str(executable), bundle=bundle))
    return found


def _macos_terminate(pid: int) -> None:
    """先请 GUI 正常退出，再退回 SIGTERM；绝不使用 SIGKILL。"""
    try:
        from AppKit import NSRunningApplication
        application = NSRunningApplication.runningApplicationWithProcessIdentifier_(int(pid))
        if application is not None and application.terminate():
            return
    except Exception:
        pass
    try:
        os.kill(int(pid), signal.SIGTERM)
    except ProcessLookupError:
        pass


def stop_macos_bundle_processes(target: Path, *, timeout: float = 30.0,
                                terminate=None) -> dict[str, object]:
    """正常结束 target 与旧包内的进程并等待退出；超时抛错，由调用方中止安装。"""
    running = macos_bundle_processes(target)
    if not running:
        return dict(stopped=[], waited=0.0)
    request = terminate or _macos_terminate
    started = time.monotonic()
    for item in running:
        request(int(item['pid']))
    while macos_bundle_processes(target):
        if time.monotonic() - started >= timeout:
            raise UpdateServiceError('旧版本仍在运行，安装已中止；当前安装包和配置都没有改动。')
        time.sleep(.2)
    return dict(stopped=[item['pid'] for item in running],
                waited=round(time.monotonic() - started, 1))


def _sha256_file(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def macos_bundle_executable(bundle: Path) -> Path | None:
    """返回真实 macOS 包的主程序路径；非 bundle 路径返回 None。"""
    try:
        info = plistlib.loads((bundle / 'Contents/Info.plist').read_bytes())
    except (OSError, plistlib.InvalidFileException):
        return None
    name = info.get('CFBundleExecutable')
    if not isinstance(name, str) or Path(name).name != name:
        return None
    binary = bundle / 'Contents/MacOS' / name
    return binary if binary.is_file() else None


def wait_macos_bundle_launch(target: Path, *, expected_sha256: str | None = None,
                             timeout: float = 30.0) -> dict[str, object]:
    """确认新包自身在运行且摘要正确，避免把旧包进程误判为启动成功。"""
    binary = macos_bundle_executable(target)
    if binary is None:
        raise UpdateServiceError('新版本安装包不完整，已恢复原安装。')
    deadline = time.monotonic() + timeout
    while True:
        running = [item for item in macos_bundle_processes(target)
                   if item['bundle'] == target.name
                   and str(item['executable']) == str(binary)]
        if running:
            digest = _sha256_file(binary)
            if expected_sha256 and digest != expected_sha256:
                raise UpdateServiceError('新版本主程序与安装包不一致，已恢复原安装。')
            return dict(pid=running[0]['pid'], executable=str(binary), sha256=digest)
        if time.monotonic() >= deadline:
            raise UpdateServiceError('新版本启动未确认，已恢复原安装。')
        time.sleep(.2)


def _rename_package(source: Path, destination: Path) -> None:
    """等待 WebView2 子进程释放短暂文件锁，权限错误立即返回。"""
    deadline = time.monotonic() + 30
    while True:
        try:
            source.rename(destination)
            return
        except PermissionError as error:
            if (sys.platform != 'win32' or getattr(error, 'winerror', None) not in (32, 33)
                    or time.monotonic() >= deadline):
                raise
            time.sleep(.2)


def atomic_install(staged: Path, target: Path, launch, *, confirm_launch: bool = False) -> Path:
    """保留旧包；替换或重启失败时恢复，绝不改动资料/配置。

    macOS 上先正常退出 target 与同目录旧包内的进程：bundle 被改名后旧进程仍按
    原路径懒加载 PYZ，会在新二进制里按旧偏移解压失败（zlib incorrect header）。
    ``confirm_launch`` 用于真实启动安装包的调用方：启动后核对运行进程的路径与主程序摘要。
    """
    guard = sys.platform == 'darwin' and macos_bundle_executable(target) is not None
    expected = None
    if guard:
        staged_binary = macos_bundle_executable(staged)
        if staged_binary is None:
            raise UpdateServiceError('新版安装包缺少主程序，安装已中止。')
        stop_macos_bundle_processes(target)
        expected = _sha256_file(staged_binary)
    backup = target.with_name('.' + target.name + '.backup-' + uuid.uuid4().hex)
    _rename_package(target, backup)
    try:
        _rename_package(staged, target)
        launch(target)
        if guard and confirm_launch:
            wait_macos_bundle_launch(target, expected_sha256=expected)
    except Exception:
        if target.exists():
            _rename_package(target, staged)
        _rename_package(backup, target)
        launch(target)
        raise
    return backup


def _macos_bundle_identity(bundle: Path) -> tuple[str, str]:
    """仅读取非链接 bundle 的公开身份，不读取用户配置或凭据。"""
    contents = bundle / 'Contents'
    macos = contents / 'MacOS'
    if (bundle.is_symlink() or not bundle.is_dir()
            or contents.is_symlink() or not contents.is_dir()
            or macos.is_symlink() or not macos.is_dir()):
        raise ValueError('unsafe bundle')
    info_path = contents / 'Info.plist'
    if not stat.S_ISREG(info_path.lstat().st_mode):
        raise ValueError('invalid bundle identity')
    descriptor = os.open(info_path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
                         | getattr(os, 'O_NONBLOCK', 0))
    with os.fdopen(descriptor, 'rb') as stream:
        metadata = os.fstat(stream.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > 2 * 1024 * 1024:
            raise ValueError('invalid bundle identity')
        info = plistlib.loads(stream.read(2 * 1024 * 1024 + 1))
    identity = info.get('CFBundleIdentifier')
    executable = info.get('CFBundleExecutable')
    binary = macos / 'SJTU Learning Assistant'
    if (not isinstance(identity, str) or not identity.strip()
            or executable != 'SJTU Learning Assistant'
            or binary.is_symlink() or not binary.is_file()):
        raise ValueError('invalid bundle identity')
    return identity, executable


def cleanup_macos_install_backups(target: Path) -> dict[str, object]:
    """验证后清理同安装目录、同身份的精确 UUID 旧包；失败仅回报保留项。"""
    deleted: list[str] = []
    retained: list[str] = []
    result: dict[str, object] = dict(deleted=deleted, retained=retained)
    try:
        if not target.is_absolute() or not target.name.endswith('.app') or target.parent.is_symlink():
            raise ValueError('unsafe target')
        expected = _macos_bundle_identity(target)
        candidates = sorted(target.parent.iterdir(), key=lambda entry: entry.name)
    except Exception:
        result['error'] = '当前安装身份或目录无法确认，未清理历史备份。'
        return result
    pattern = re.compile(re.escape('.' + target.name + '.backup-') + '[a-f0-9]{32}')
    for candidate in candidates:
        if not pattern.fullmatch(candidate.name):
            continue
        try:
            if _macos_bundle_identity(candidate) != expected:
                retained.append(str(candidate))
                continue
            shutil.rmtree(candidate)
            _unregister_macos_bundle(candidate)
            deleted.append(str(candidate))
        except Exception:
            retained.append(str(candidate))
    return result


def _unregister_macos_bundle(bundle: Path) -> None:
    """尽力撤销旧包的 LaunchServices 登记，避免 open 再次解析到已删除的旧包。"""
    helper = ('/System/Library/Frameworks/CoreServices.framework/Frameworks/'
              'LaunchServices.framework/Support/lsregister')
    try:
        subprocess.run([helper, '-u', str(bundle)], check=False, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass


def apply_update(manifest: Path) -> int:
    from sjtu_learning_assistant.automatic_update import write_state
    from sjtu_learning_assistant.database import APP_SUPPORT_DIR
    status = APP_SUPPORT_DIR / 'updates/status.json'
    try:
        root = (APP_SUPPORT_DIR / 'updates').resolve()
        if manifest.is_symlink() or not manifest.resolve().is_relative_to(root) or manifest.stat().st_size > 8192:
            return 2
        data = json.loads(manifest.read_text(encoding='utf-8'))
        if Path(data['status']).resolve() != status.resolve():
            return 2
        target, staged = Path(data['target']), Path(data['staged'])
        if (not target.is_absolute() or not staged.is_absolute() or target.is_symlink() or staged.is_symlink()
                or target.parent != staged.parent or not re.fullmatch(r'\.' + re.escape(target.name) + r'\.update-[a-f0-9]{32}' + (r'\.app' if sys.platform == 'darwin' else ''), staged.name)):
            return 2
        if type(data['parent_pid']) is not int or data['parent_pid'] <= 1:
            return 2
        SemanticVersion.parse(data['version'])
        deadline = time.monotonic() + 300
        while parent_alive(data['parent_pid']):
            if time.monotonic() > deadline:
                raise UpdateServiceError('应用未能安全退出，更新已停止，原版本仍可使用。')
            time.sleep(.25)
        if sys.platform == 'darwin':
            validate_macos_bundle(staged, target, data['version'])
        def launch(app):
            if sys.platform == 'darwin':
                _run(['/usr/bin/open', '-n', '--env', 'SJTU_APP_SUPPORT_DIR=' + str(APP_SUPPORT_DIR), str(app)])
            else:
                subprocess.Popen([str(app / 'SJTU Learning Assistant.exe')], cwd=app,
                                 env={**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'})
        write_state(status, dict(phase='installing', version=data['version'], message='正在安装新版…'))
        backup = atomic_install(staged, target, launch)
        completed = dict(phase='completed', version=data['version'],
                         message='更新已安装并重新启动。', backup=str(backup))
        if sys.platform == 'darwin':
            validate_macos_bundle(target, backup, data['version'])
            cleanup = cleanup_macos_install_backups(target)
            completed.update(backup=str(backup) if backup.exists() else None,
                             backup_cleanup=cleanup)
        write_state(status, completed)
        return 0
    except Exception:
        write_state(status, dict(phase='failed', message='自动安装未完成；原安装包已保留，可重新检查更新。'))
        return 2
