"""验证并替换本机主线应用；保留用户数据，验证成功后清理旧包。"""
from pathlib import Path
import argparse
import hashlib
import json
import plistlib
import subprocess
import sys
import time
import uuid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--version', required=True)
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.error('需要本机 macOS。')
    target = Path('/Applications/SJTU Learning Assistant.app')
    report_path = args.workspace / 'mainline-installation.json'
    if report_path.exists():
        parser.error('此构建已有安装回执，未重复替换。')
    built = json.loads((args.workspace / 'verification.json').read_text())
    sys.path.insert(0, str(args.repo))
    from sjtu_learning_assistant import __version__
    version = args.version
    if version != __version__ or built.get('ok') is not True or built.get('version') != version:
        parser.error('构建验证未通过。')
    new = Path(built['app'])
    packages = list(new.parent.glob('*.zip'))
    if len(packages) != 1:
        parser.error('需要唯一的已验证安装 ZIP。')
    sys.path.insert(0, str(args.repo))
    from sjtu_learning_assistant.update_installer import (
        atomic_install, cleanup_macos_install_backups, macos_bundle_processes, prepare_package,
        stop_macos_bundle_processes, validate_macos_bundle, wait_macos_bundle_launch,
    )
    from AppKit import NSWorkspace
    from Foundation import NSDate, NSRunLoop
    def pump_events(duration=.2):
        NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(duration))
    pump_events()
    validate_macos_bundle(new, target, version)
    job = args.workspace / ('installation-' + uuid.uuid4().hex)
    job.mkdir(mode=0o700)
    staged = prepare_package(packages[0], target, version, job)
    identity = plistlib.loads((target / 'Contents/Info.plist').read_bytes())['CFBundleIdentifier']
    projects = Path.home() / 'Projects'

    def development_instances():
        """同 bundle identifier 的开发工作副本；不属于安装目标，但会抢占启动。"""
        pump_events(.1)
        result = []
        for app in NSWorkspace.sharedWorkspace().runningApplications():
            if app.bundleIdentifier() != identity or not app.bundleURL() or app.isTerminated():
                continue
            path = Path(str(app.bundleURL().path()))
            if path != target and path.is_relative_to(projects):
                result.append((app, path))
        return result

    before = macos_bundle_processes(target)
    for app, _ in development_instances():
        app.terminate()
    # 正常退出安装目录与 .backup-* 旧包内的进程；超时则中止，绝不强制结束。
    closed = stop_macos_bundle_processes(target, timeout=30)
    deadline = time.monotonic() + 30
    while development_instances() and time.monotonic() < deadline:
        pump_events(.2)
    if development_instances():
        raise RuntimeError('开发副本仍在运行，安装已中止；当前安装包未改动。')

    def launch(path):
        subprocess.run(['/usr/bin/open', str(path)], check=True)
        deadline = time.monotonic() + 30
        stable_since = None
        while time.monotonic() < deadline:
            pump_events(.25)
            visible = any(app.bundleURL() and str(app.bundleURL().path()) == str(path)
                          for app in NSWorkspace.sharedWorkspace().runningApplications())
            running = [item for item in macos_bundle_processes(target) if item['bundle'] == target.name]
            if visible and running:
                stable_since = stable_since or time.monotonic()
                if time.monotonic() - stable_since >= 3:
                    return
            else:
                stable_since = None
        raise RuntimeError('主线应用启动未确认，恢复旧包。')

    try:
        profile = seed_profile(version)
    except Exception:
        subprocess.run(['/usr/bin/open', str(target)], check=True)
        raise
    backup = atomic_install(staged, target, launch, confirm_launch=True)
    validate_macos_bundle(target, backup, version)
    with packages[0].open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    built_digest = hashlib.sha256((new / 'Contents/MacOS/SJTU Learning Assistant').read_bytes()).hexdigest()
    # 安装后再次按 target 包内进程核对路径与主程序摘要，防止把旧包进程当成新包。
    launched = wait_macos_bundle_launch(target, expected_sha256=built_digest, timeout=30)
    extra = [str(path) for _, path in development_instances()]
    cleanup = (cleanup_macos_install_backups(target) if not extra else
               dict(deleted=[], retained=[str(backup)], error='仍有其他应用实例，未清理历史备份。'))
    receipt = dict(ok=not extra, version=version, installation=str(target),
                   backup=str(backup) if backup.exists() else None, backup_cleanup=cleanup,
                   previous_processes_closed=len(before), stale_processes_closed=len(closed['stopped']),
                   stale_processes_waited=closed['waited'], extra_instances_running=len(extra),
                   launched_pid=launched['pid'], launched_executable=launched['executable'],
                   launched_main_sha256=launched['sha256'], built_main_sha256=built_digest,
                   startup_self_test='passed', user_configuration_replaced=False,
                   github_upload_enabled=True, zip_sha256=digest, profile_preparation=profile)
    report_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2))
    print(json.dumps(receipt, ensure_ascii=False))
    return 0 if receipt['ok'] else 1


def seed_profile(version):
    """仅在新版本配置不存在时快照当前配置；已有版本与共享凭据均保留。"""
    import shutil
    from sjtu_learning_assistant.version_profiles import read_json, write_json, version_line, copy_database, database_revision
    root = Path.home() / 'Library/Application Support/SJTU Learning Assistant/version-profiles'
    target_line = version_line(version)
    target = root / target_line
    if target.exists():
        return dict(created=False, existing_profile_preserved=True)
    active = root / 'active.json'
    if not active.exists():
        return dict(created=False, startup_will_prepare=True)
    state = read_json(active)
    source_line = version_line(state['version'])
    if state.get('line') != source_line:
        raise RuntimeError('当前版本配置元数据不一致，未替换应用。')
    source = root / source_line
    if source.is_symlink() or root.is_symlink():
        raise RuntimeError('配置路径不可为符号链接。')
    revisions = {'0016'} | {p.name.split('_', 1)[0] for p in (Path(__file__).resolve().parents[1] / 'migrations/versions').iterdir() if p.suffix == '.py'}
    database = source / 'data/app.db'
    if database.exists() and database_revision(database) not in revisions | {None}:
        raise RuntimeError('当前数据库版本不兼容，未替换应用。')
    scratch = root / ('.replacement-' + uuid.uuid4().hex)
    def ignore(folder, names):
        return [name for name in names if name.endswith(('.lock', '-wal', '-shm')) or name == 'app.db']
    for entry in source.rglob('*'):
        if entry.is_symlink():
            raise RuntimeError('配置内存在符号链接，未替换应用。')
    try:
        shutil.copytree(source, scratch, ignore=ignore)
        scratch.chmod(0o700)
        if database.exists():
            copy_database(database, scratch / 'data/app.db')
        metadata = read_json(source / 'profile.json')
        metadata.update(line=target_line, version=version, database_seed='compatible_snapshot',
                        source_profile=source_line, original_profile_preserved=True)
        write_json(scratch / 'profile.json', metadata)
        scratch.rename(target)
    except Exception:
        if scratch.exists():
            shutil.rmtree(scratch)
        raise
    return dict(created=True, source_line=source_line, target_line=target_line, original_profile_preserved=True)


if __name__ == '__main__':
    raise SystemExit(main())
