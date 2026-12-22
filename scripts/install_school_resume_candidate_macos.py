"""安装已验证内部候选；正常退出、保留旧包，无强制结束或用户数据清理。"""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from uuid import uuid4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != 'darwin': parser.error('需要本机Mac')
    project = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(project))
    evidence = Path(json.loads((args.candidate/'location.json').read_text())['evidence'])
    proof = json.loads((evidence/'manifest.json').read_text())
    if not all(proof.get(k) is True for k in ('gates_passed','build_passed','native_passed')):
        parser.error('候选必要门禁尚未完成')
    bundle = Path(proof['bundle'])
    binary = bundle/'Contents/MacOS/SJTU Learning Assistant'
    if hashlib.sha256(binary.read_bytes()).hexdigest() != proof['executable_sha256']:
        parser.error('候选主程序摘要已改变')
    target = Path('/Applications/SJTU Learning Assistant.app')
    from sjtu_learning_assistant import __version__
    from sjtu_learning_assistant.update_installer import (
        validate_macos_bundle, atomic_install, macos_bundle_processes,
        stop_macos_bundle_processes, wait_macos_bundle_launch,
    )
    validate_macos_bundle(bundle, target, __version__)
    from AppKit import NSWorkspace
    from Foundation import NSRunLoop, NSDate
    def running():
        # NSWorkspace notifications require the caller's run loop to advance;
        # otherwise its application list remains the pre-launch snapshot.
        NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(.1))
        return tuple(app for app in NSWorkspace.sharedWorkspace().runningApplications()
            if app.bundleURL() and Path(str(app.bundleURL().path())) == target and not app.isTerminated())
    for app in running(): app.terminate()
    deadline = time.monotonic()+60
    while running() and time.monotonic() < deadline: time.sleep(.2)
    if running(): raise RuntimeError('应用仍在正常保存，保留现有安装，未强制结束')
    # 安装目录与 .backup-* 旧包内的进程一并正常退出；超时中止安装。
    closed = stop_macos_bundle_processes(target, timeout=60)
    staged = target.with_name('.SJTU Learning Assistant.school-resume-'+uuid4().hex+'.app')
    shutil.copytree(bundle, staged, symlinks=True)
    validate_macos_bundle(staged, target, __version__)
    def launch(path):
        subprocess.run(('/usr/bin/open',str(path)), check=True)
        deadline = time.monotonic()+60
        stable = None
        while time.monotonic() < deadline:
            apps = running()
            if apps:
                stable = stable or time.monotonic()
                if time.monotonic()-stable >= 8: return
            else: stable = None
            time.sleep(.25)
        raise RuntimeError('安装后未能确认稳定启动，将恢复旧包')
    backup = atomic_install(staged, target, launch, confirm_launch=True)
    launched = wait_macos_bundle_launch(
        target, expected_sha256=hashlib.sha256((bundle/'Contents/MacOS/SJTU Learning Assistant').read_bytes()).hexdigest(),
        timeout=60)
    report = dict(installed=True, target=str(target), backup=str(backup),
        version=__version__, executable_sha256=hashlib.sha256((target/'Contents/MacOS/SJTU Learning Assistant').read_bytes()).hexdigest(),
        pids=tuple(app.processIdentifier() for app in running()), normal_shutdown=True,
        stale_processes_closed=len(closed['stopped']), launched_pid=launched['pid'],
        launched_executable=launched['executable'], launched_main_sha256=launched['sha256'])
    (evidence/'installation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__': main()
