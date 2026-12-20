"""通过真实应用能力核验交大转录；不点击网页，不读取或导出凭据。"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import time
import threading


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--shared-support-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--start', action='store_true', help='用户明确授权后首次启用应用队列')
    parser.add_argument('--seconds', type=int, default=30)
    parser.add_argument('--source-id', help='仅核验一条当前课程范围内的真实录播，不修改持久队列范围')
    parser.add_argument('--observe-poll', action='store_true', help='仅查询断点中的首个已知UUID，随后正常退出')
    args = parser.parse_args()
    if sys.platform != 'darwin' or not 1 <= args.seconds <= 600:
        parser.error('需要本机 macOS，执行时间须为1至600秒。')
    if args.observe_poll and (not args.source_id or args.start):
        parser.error('断点查询核验须指定source-id，不能首次启用。')
    project = Path(__file__).resolve().parents[1]
    if not args.output.absolute().is_relative_to(project/'evidence'):
        parser.error('本地执行回执必须在项目evidence目录。')
    sys.path.insert(0, str(project))
    import sjtu_learning_assistant
    from sjtu_learning_assistant.version_bridge import bootstrap
    bootstrap(sjtu_learning_assistant.__version__, args.shared_support_dir, migrate_legacy=False)
    from desktop_app import DesktopBridge
    from sjtu_learning_assistant.database import APP_SUPPORT_DIR, create_database_engine
    from sjtu_learning_assistant.dashboard_service import DashboardService
    from sjtu_learning_assistant.desktop_web_storage import install_desktop_web_storage
    from sjtu_learning_assistant.sjtu_transcription import SchoolRecordingBackend, TranscriptionClient
    import webview
    install_desktop_web_storage(APP_SUPPORT_DIR)
    service = DashboardService(create_database_engine())
    bridge = DesktopBridge(service)
    if args.source_id:
        original_scope = service._recording_asr_in_scope
        service._recording_asr_in_scope = lambda job: (
            job.get('source_id') == args.source_id and original_scope(job))
    report = dict(provider='sjtu', app_owned=True, started=args.start, snapshots=[], calls=dict(upload=0, query=0))
    report['source_id'] = args.source_id
    report['polls'] = []
    observed = threading.Event()
    expected_task_id = None
    class CountedClient(TranscriptionClient):
        def upload(self, *a, **kw):
            report['calls']['upload'] += 1
            return super().upload(*a, **kw)
        def records(self):
            report['calls']['query'] += 1
            return super().records()
        def connect(self):
            report['calls']['query'] += 1
            return super().connect()
    class ObservedBackend(SchoolRecordingBackend):
        def poll(self, task_id, receipt=None):
            if args.observe_poll and (observed.is_set() or task_id != expected_task_id):
                return dict(status='pending', error_code='observation_stopped')
            try:
                result = super().poll(task_id, receipt=receipt)
                report['polls'].append(dict(task_id=task_id, status=result.get('status')))
                return result
            finally:
                if args.observe_poll:
                    service._recording_asr_instance._stop.set()
                    service._recording_asr_instance._wake.set()
                    observed.set()
    def save():
        from sjtu_learning_assistant.knowledge_compiler import _atomic_write
        args.output.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(args.output, json.dumps(report, ensure_ascii=False, indent=2))
    def brief():
        status = service.recording_asr_status()
        jobs = service._recording_asr_instance._load_jobs()
        selected = [job for job in jobs if service._recording_asr_in_scope(job)]
        evidence = []
        for job in selected:
            chunks = []
            for chunk in job.get('chunks', []):
                chunks.append(dict(state=chunk.get('state'), school_task_id=chunk.get('school_task_id'),
                    next_poll_at=chunk.get('next_poll_at'), request_count=chunk.get('request_count')))
            evidence.append(dict(source_id=job.get('source_id'), state=job.get('state'),
                request_count=job.get('request_count'), error=job.get('error'), chunks=chunks))
        return dict(state=status.get('state'), enabled=status.get('enabled'), paused=status.get('paused'),
                    counts=status.get('counts'), provider=status.get('provider'),
                    error=status.get('error'), uses_api_key=status.get('uses_api_key'), jobs=evidence)
    window = webview.create_window('SJTU 转录连接验证', html='<html><body></body></html>',
                                  js_api=bridge, width=480, height=320, hidden=True)
    def view_provider():
        native = getattr(window, 'native', None)
        if native is None:
            raise RuntimeError('主窗口尚未就绪')
        return native.webview
    bridge._campus_view_provider = view_provider
    def work():
        nonlocal expected_task_id
        try:
            report['before'] = brief()
            if args.observe_poll:
                expected_task_id = next((chunk.get('school_task_id')
                    for job in report['before']['jobs'] for chunk in job['chunks']
                    if chunk.get('school_task_id') and chunk.get('state') != 'completed'), None)
                report['expected_task_id'] = expected_task_id
                if expected_task_id is None:
                    report['error_type'] = 'NoPendingSchoolCheckpoint'
                    return
            campus = bridge._campus_service()
            def saved_snapshot():
                rows = bridge._school_transcription_snapshot()
                report['snapshot_rows'] = len(rows)
                return rows
            backend = ObservedBackend(saved_snapshot, client_factory=CountedClient)
            campus._recording_transcription_backend = backend
            bridge._school_transcription()
            service.set_recording_school_backend(backend)
            client = None
            try:
                rows, _ = backend._session()
                report['saved_session_available'] = True
                client = CountedClient(rows)
                records = client.connect()
                report['connection'] = dict(provider='sjtu', connected=True, record_count=len(records))
            except Exception as error:
                report['connection'] = dict(provider='sjtu', connected=False,
                    error_code=backend._error_code(error))
                report['native'] = dict(supported=campus.supported,
                    phases=tuple(item.get('phase') for item in campus.states.values()))
            finally:
                if client is not None:
                    client.close()
            if report['connection'].get('connected') is not True:
                save()
                return
            result = bridge.invoke('recording_asr_start', dict(consent=True)) if args.start else dict(
                ok=bridge._initialize_recording_asr())
            report['start_result'] = result
            save()
            deadline = time.monotonic()+args.seconds
            while time.monotonic() < deadline and not observed.is_set():
                report['snapshots'].append(brief())
                save()
                time.sleep(min(2, max(0, deadline-time.monotonic())))
        except Exception as error:
            report['error_type'] = type(error).__name__
        finally:
            # The normal App shutdown drains already sent responses and keeps
            # user preferences intact. This harness does not rewrite a manifest.
            save()
            try:
                service.prepare_recording_asr_quit()
            except Exception as error:
                report['quit_error_type'] = type(error).__name__
                save()
                raise
            worker = getattr(service, '_recording_asr_instance', None)
            if worker is not None:
                status = worker.status()
                report['after'] = dict(state=status.get('state'), counts=status.get('counts'),
                    enabled=service._effective_settings().recording_asr_enabled,
                    paused=service._effective_settings().recording_asr_paused)
                report['checkpoint'] = brief()
            save()
            service.close()
            service.engine.dispose()
            if bridge._campus_browser is not None:
                bridge._campus_browser.close()
            save()
            window.destroy()
    webview.start(work, private_mode=False, storage_path=str(APP_SUPPORT_DIR/'webview'), debug=False)
    print(json.dumps(dict(connection=report.get('connection'), calls=report['calls'],
                         after=report.get('after'), error_type=report.get('error_type')), ensure_ascii=False))
    passed = report.get('connection', {}).get('connected') is True
    if args.observe_poll:
        passed = passed and report['calls']['upload'] == 0 and len(report['polls']) == 1 and (
            report['polls'][0]['task_id'] == expected_task_id)
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
