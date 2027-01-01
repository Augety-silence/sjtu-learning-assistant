"""Offline package gate: synthetic files and SQLite only; never use configured clients."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path


def run(root: Path) -> dict:
    from sqlalchemy import create_engine, event, select
    from sqlalchemy.orm import Session
    from .cloud_storage import CloudItem
    from .chat_steering import ChatSteeringControl, create_chat_task
    from .current_term_markdown import CurrentTermMarkdown, _jobs, local_original, verify_md
    from .dashboard_service import DashboardService
    from .desktop_database import bootstrap_sqlite
    from .local_settings import LocalSettings, SettingsStore
    from .models import Course, CourseFile
    from .sensitive_config import SensitiveConfigVault

    def require(value, message):
        # PyInstaller uses optimize=1, so release gates must not use assert.
        if not value:
            raise RuntimeError(message)

    class SyntheticModel:
        supports_streaming = False
        def __init__(self):
            self.calls = 0
        def chat_completion(self, messages, **options):
            require(not options.get('tools') and options.get('tool_choice') is None, '续写不应请求工具')
            require(any(m.get('role') == 'assistant' and m.get('content') == '已保存的第一段。' for m in messages), '缺少段尾')
            self.calls += 1
            return dict(content='第二段完成。', response_metadata={'finish_reason': 'stop'},
                        usage={'prompt_tokens': 35, 'completion_tokens': 9, 'total_tokens': 44})

    engine = create_engine(f'sqlite:///{root / "test.sqlite3"}')
    bootstrap_sqlite(engine)
    archive = root / 'archive'; archive.mkdir()
    settings = SettingsStore(root / 'settings.json'); settings.update({'ai_key_saved': True})
    payload = '本地合成课件。'.encode()
    cloud_calls = []
    class SyntheticDrive:
        def get_info(self, remote):
            require(tuple(remote) == ('Archive', 'cloud.txt'), '读取了未登记远程课件')
            return CloudItem(remote[-1], tuple(remote), False, len(payload), etag='offline')
        def download_stream(self, remote):
            require(tuple(remote) == ('Archive', 'cloud.txt'), '下载了其他课件')
            cloud_calls.append(1)
            yield payload
    fake = SyntheticModel()
    service = DashboardService(engine, archive_root=archive, settings_store=settings,
                               cloud_provider_factory=SyntheticDrive,
                               local_projects_path=root / 'projects.json', ai_key_loader=lambda: 'synthetic',
                               ai_key_saved_checker=lambda: True,
                               mail_attachments_root=root / 'mail-attachments',
                               ai_client_factory=lambda **unused: fake)
    try:
        chat = service.ai_chat_new('deepseek-chat', 'standard', 'general')['id']
        ledger = service.ai_tasks
        task, message = create_chat_task(ledger, {'page_id': 'ai-chat'}, chat, '写两段说明。', 'deepseek-chat', [])
        key = task['task']['id']; ledger.claim_execution(key); ledger.start(key)
        owner = ledger.execution_owner(key)
        control = ChatSteeringControl(ledger, key, chat, message)
        control.configure_output_checkpoint(execution_id=owner['execution_id'], model='deepseek-chat',
                                            depth='standard', vault=SensitiveConfigVault())
        control.save_output_checkpoint('已保存的第一段。', continuations=1)
        _, reserved = ledger.reserve_call(key, 700)
        ledger.release_execution(key)  # Simulate executor loss after the reservation was committed.
        require(ledger.recover_interrupted(key) == 1, '不能识别已退出执行者')
        initial_detail = service.ai_chat_session(chat)
        require(initial_detail['resumable_output_task_id'] == key, '缺少恢复候选')
        resumed = service.ai_chat_stream_start(chat, '继续', resume_task_id=key,
                                              resume_revision=initial_detail['resumable_output_revision'])
        require(resumed['task']['id'] == key, '恢复时重开了任务')
        limit = time.monotonic() + 15
        while True:
            state = service.ai_task_status(key)['task']
            if state['status'] not in ('queued', 'running') or time.monotonic() > limit:
                break
            time.sleep(0.02)
        history = service.ai_chat_session(chat)['messages']
        require(state['status'] == 'completed' and history[-1]['content'] == '已保存的第一段。第二段完成。', '恢复正文错误')
        require(fake.calls == 1 and state['usage']['model_calls'] == 2 and state['budget'] == task['task']['budget'], '原任务额度或调用次数不一致')

        require(len(cloud_calls) == 0, '无登记资料时不应读取云盘')
        with Session(engine) as session, session.begin():
            course = Course(source_id='offline-course', name='验收', term_name='2026-2027 Fall', raw_data={})
            session.add(course); session.flush()
            for i in range(65):
                session.add(CourseFile(source_id=f'offline-{i}', course_id=course.id,
                            display_name=f'{i}.' + ('txt' if i == 0 else 'zip'), size=len(payload),
                            is_active=True, last_seen_at=datetime.now(timezone.utc)))
        downloads = []
        def download(source_id, directory, size, cancelled):
            path = directory / 'source.bin'; path.write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            (directory / 'download.json').write_text(json.dumps(dict(source_id=source_id, size=size, sha256=digest)))
            downloads.append(source_id)
            return path, size, digest
        options = LocalSettings(archive_root=str(archive), current_term_md_enabled=True, material_scope='all_unfinished')
        worker = CurrentTermMarkdown(engine, lambda: options, download)
        first = worker.run_once()
        require(first['completed'] == 1 and first['unsupported'] == 64, '队列计数不正确')
        commits = []
        def committed(connection):
            commits.append(1)
        event.listen(engine, 'commit', committed)
        try:
            again = worker.run_once()
        finally:
            event.remove(engine, 'commit', committed)
        require(not commits and len(downloads) == 1 and again['completed'] == 1, '不变扫描重复下载或提交')
        # Exercise local-original-first on the same existing records, including unsupported originals.
        from dataclasses import replace
        options = replace(options, original_policy='local')
        with Session(engine) as session, session.begin():
            course_id = session.scalar(select(Course.id))
            now = datetime.now(timezone.utc)
            session.add(CourseFile(source_id='cloud-original', course_id=course_id, display_name='cloud.txt',
                size=len(payload), is_active=True, last_seen_at=now, source_updated_at=now,
                cloud_path='Archive/cloud.txt', cloud_backed_up_at=now, cloud_size=len(payload),
                download_status='cloud_only', download_sha256=hashlib.sha256(payload).hexdigest()))
        worker.cloud_downloader = service._download_cloud_course_original
        local = worker.run_once()
        require(local['completed'] == 2 and local.get('original_only') == 64, '本地原件未独立归档')
        require(cloud_calls == [1] and 'cloud-original' not in downloads, '云盘没有按登记单独转存')
        with Session(engine) as session:
            originals = [local_original(archive, row) for row in session.scalars(select(CourseFile))]
            jobs = list(_jobs(session, archive).values())
        require(len(set(originals)) == 66 and all(p.read_bytes() == payload for p in originals), '归档原件数量或内容不一致')
        documents = [verify_md(archive, job, full=True) for job in jobs if job.get('state') == 'complete']
        require(len(documents) == 2 and all(payload in p.read_bytes() for p in documents), '知识稿内容不匹配')
        require(not list(archive.rglob('source.bin')), '存在未清理临时原件')
        return dict(ok=True, same_task_resume=True, reserved_before_interruption=reserved,
                    synthetic_model_requests=fake.calls, real_model_requests=0, executed_tools=0,
                    scanned=again['total'], unchanged_scan_commits=len(commits), local_original_only=local['original_only'],
                    verified_originals=len(originals), verified_markdown=len(documents), synthetic_cloud_transfers=len(cloud_calls))
    finally:
        service.close()
        engine.dispose()


def main(argv) -> int:
    if len(argv) == 2 and argv[0] in ('crash-initial', 'crash-resume', 'native-windows', 'storage-faults', 'verified-evidence-queue'):
        from .offline_batch_acceptance import main as batch_main
        return batch_main(argv[0], argv[1])
    if len(argv) != 1 or not Path(argv[0]).is_absolute():
        return 2
    output = Path(argv[0])
    if output.is_symlink() or output.exists() or not output.parent.is_dir():
        return 2
    from .frontend_self_test import _isolate_environment
    try:
        with tempfile.TemporaryDirectory(prefix='sjtu-iteration-') as directory:
            _isolate_environment(Path(directory) / 'env')
            result = run(Path(directory))
    except Exception as exc:
        result = dict(ok=False, failure_type=type(exc).__name__, failure=str(exc)[:180])
    fd = os.open(str(output), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    return 0 if result.get('ok') else 1
