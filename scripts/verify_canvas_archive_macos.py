"""在真实项目中调用整理能力，保留本机回执；不点击网页、不导出课程正文。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--shared-support-dir', type=Path, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--before-install', action='store_true', help='核验候选及真实项目资料，完成后不重开旧 App')
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    if sys.platform != 'darwin':
        parser.error('需要原生 Mac')
    if not args.output.absolute().is_relative_to(project / 'evidence'):
        parser.error('回执需位于项目 evidence 目录')
    proof_path = Path(json.loads((args.candidate / 'location.json').read_text())['evidence']) / 'manifest.json'
    proof = json.loads(proof_path.read_text())
    if not all(proof.get(k) is True for k in ('gates_passed', 'build_passed', 'native_passed')):
        parser.error('候选尚未完成验收')
    production = tuple(name for name in proof['source_sha256']
                       if name.startswith('dashboard-web/src/') or
                       name.endswith('.py') and not name.startswith(('tests/', 'scripts/')))
    for name in production:
        if hashlib.sha256((project / name).read_bytes()).hexdigest() != proof['source_sha256'][name]:
            parser.error('项目源码与已验收候选不一致')
    target = Path('/Applications/SJTU Learning Assistant.app')
    verified_bundle = Path(proof['bundle']) if args.before_install else target
    executable = verified_bundle / 'Contents/MacOS/SJTU Learning Assistant'
    if hashlib.sha256(executable.read_bytes()).hexdigest() != proof.get('executable_sha256'):
        parser.error('已安装 App 与已验收候选不一致')
    subprocess.run(('/usr/bin/codesign', '--verify', '--deep', '--strict', str(verified_bundle)),
                   check=True, capture_output=True)

    from AppKit import NSWorkspace
    from Foundation import NSDate, NSRunLoop
    def running():
        NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(.1))
        return tuple(app for app in NSWorkspace.sharedWorkspace().runningApplications()
                     if app.bundleURL() and Path(str(app.bundleURL().path())) == target and not app.isTerminated())
    report = dict(started_at=datetime.now().astimezone().isoformat(), execution='project_desktop_bridge',
                  production_matches_candidate=True, bundle_signature_verified=True, installed=not args.before_install,
                  action='archive_organize', candidate=args.candidate.name, executable_sha256=proof['executable_sha256'])
    def save():
        from sjtu_learning_assistant.knowledge_compiler import _atomic_write
        args.output.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(args.output, json.dumps(report, ensure_ascii=False, indent=2))

    sys.path.insert(0, str(project))
    import sjtu_learning_assistant
    from sjtu_learning_assistant.version_bridge import bootstrap
    bootstrap(sjtu_learning_assistant.__version__, args.shared_support_dir, migrate_legacy=False)
    from sjtu_learning_assistant.database import create_database_engine
    from sjtu_learning_assistant.dashboard_service import DashboardService
    from desktop_app import DesktopBridge
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from sjtu_learning_assistant.models import CourseFile

    apps = running()
    for app in apps:
        if not app.terminate():
            parser.error('App 尚未接受正常退出；保留现有任务')
    deadline = time.monotonic() + 60
    while running() and time.monotonic() < deadline:
        time.sleep(.2)
    if running():
        parser.error('App 仍在保存响应，未强制结束；请稍后重试')
    report['normal_shutdown'] = True
    service = None
    manual_before = None
    try:
        service = DashboardService(create_database_engine())
        def manual_snapshot():
            with Session(service.engine) as session:
                rows = tuple(session.execute(select(
                    CourseFile.id, CourseFile.manual_override, CourseFile.manual_category,
                    CourseFile.manual_folder_id).order_by(CourseFile.id)).all())
            return hashlib.sha256(repr(rows).encode()).hexdigest()
        manual_before = manual_snapshot()
        service.start_course_markdown_sync()
        worker = service._course_markdown_instance
        report['background_before'] = dict(status=worker.status().get('status'))
        bridge = DesktopBridge(service)
        started = time.monotonic()
        report['first'] = bridge.invoke('archive_organize')
        report['elapsed_seconds'] = round(time.monotonic() - started, 3)
        save()
        if report['first'].get('ok') is True:
            report['repeat'] = bridge.invoke('archive_organize')
        report['background_after'] = dict(status=worker.status().get('status'),
                                          pause_count=worker._archive_pauses)
        report['passed'] = bool(report['first'].get('ok') and
                                report.get('repeat', {}).get('ok') and
                                report['repeat']['data'].get('moved') == 0)
        report['partial_files'] = dict(
            first=report['first'].get('data', {}).get('failed', 0),
            repeat=report.get('repeat', {}).get('data', {}).get('failed', 0))
        report['knowledge_issue_counts'] = dict(
            first=len(report['first'].get('data', {}).get('knowledge_issues', [])),
            repeat=len(report.get('repeat', {}).get('data', {}).get('knowledge_issues', [])))
        report['passed'] = report['passed'] and not any(report['partial_files'].values())
    except Exception as error:
        report['error_type'] = type(error).__name__
        report['passed'] = False
    finally:
        if service is not None:
            try:
                worker = getattr(service, '_course_markdown_instance', None)
                if worker is not None:
                    worker.close()
                    if worker._thread is not None:
                        while worker._thread.is_alive():
                            worker._thread.join(timeout=1)
                            report['draining'] = worker._thread.is_alive()
                            try:
                                save()
                            except Exception as error:
                                report['save_error_type'] = type(error).__name__
                    report['worker_drained'] = worker._thread is None or not worker._thread.is_alive()
                    report['pause_count_after_drain'] = worker._archive_pauses
                report['manual_classification_preserved'] = (
                    manual_before is not None and manual_snapshot() == manual_before)
                report['passed'] = bool(report.get('passed') and report.get('worker_drained') and
                                        report['pause_count_after_drain'] == 0 and
                                        report['manual_classification_preserved'])
            except Exception as error:
                report['drain_error_type'] = type(error).__name__
                report['passed'] = False
            finally:
                try:
                    service.close()
                    service.engine.dispose()
                except Exception as error:
                    report['service_close_error_type'] = type(error).__name__
                    report['passed'] = False
        report['finished_at'] = datetime.now().astimezone().isoformat()
        try:
            save()
        except Exception as error:
            report['save_error_type'] = type(error).__name__
            report['passed'] = False
        try:
            if args.before_install:
                report['app_reopen_deferred_to_installer'] = True
                save()
            else:
                subprocess.run(('/usr/bin/open', str(target)), check=True)
            end = time.monotonic() + 20
            stable = None
            while not args.before_install and time.monotonic() < end:
                if running():
                    stable = stable or time.monotonic()
                    if time.monotonic() - stable >= 5:
                        report['app_reopened'] = True
                        break
                else:
                    stable = None
                time.sleep(.2)
        except Exception as error:
            report['reopen_error_type'] = type(error).__name__
            report['passed'] = False
        try:
            save()
        except Exception as error:
            report['save_error_type'] = type(error).__name__
            report['passed'] = False
    # 终端仅显示计数和错误代码；完整安全业务提示留在项目回执内。
    summary = {key: value for key, value in report.items() if key not in ('first', 'repeat')}
    for name in ('first', 'repeat'):
        result = report.get(name, {})
        data = result.get('data', {})
        summary[name] = dict(ok=result.get('ok'), error_code=result.get('error', {}).get('code'),
                             moved=data.get('moved'), unchanged=data.get('unchanged'),
                             failed=data.get('failed'), knowledge_migrated=data.get('knowledge_migrated'))
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if report.get('passed') and (args.before_install or report.get('app_reopened')) else 1


if __name__ == '__main__':
    raise SystemExit(main())
