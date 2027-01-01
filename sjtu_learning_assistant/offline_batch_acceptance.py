"""Opt-in, offline acceptance. Only synthetic SQLite, text files and the bundled UI.
The crash phases run in separate processes. UI clicks must come from outside this
module: the observer reads the real WKWebView DOM but never dispatches an event.
"""
from __future__ import annotations
import errno
import hashlib
import json
import os
import re
import stat
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

TEXT = '请写一段关于自律的原创短文，分两节。'
A = '第一节：自律让微小的选择变成可靠的习惯。'
B = '第二节：用适度的目标和复盘让习惯长期持续。'
C = '最后，将每一次复盘落实到明天的小行动。'


def check(condition, label):
    if not condition:
        raise RuntimeError(label)


def save(path, data):
    with path.open('x', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush(); os.fsync(f.fileno())


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def safe_root(value):
    root=Path(value)
    check(root.is_absolute() and root.resolve()==root and root.is_relative_to('/private/tmp') and root.is_dir(), 'isolated temporary directory required')
    check(root.name.startswith('sjtu-batch-fixture-') and root.stat().st_uid==os.getuid() and root.stat().st_mode & 0o077 == 0, 'fixture directory ownership or permissions')
    token=root/'.synthetic-batch-fixture'
    check(not token.is_symlink() and token.read_text()=='isolated fixture v1\n', 'fixture marker required')
    home=Path(os.environ.get('HOME',''))
    check(not home.is_symlink() and home.is_dir() and home.is_relative_to(root) and home.resolve().is_relative_to(root),'isolated HOME required')
    check(not any(p.is_symlink() for p in root.iterdir()),'symlink in fixture')
    return root


def make(root, fake, *, fresh=False):
    from sqlalchemy import create_engine
    from .dashboard_service import DashboardService
    from .desktop_database import bootstrap_sqlite
    from .local_settings import SettingsStore
    db=root/'synthetic.sqlite'; check(fresh != db.exists(), 'unexpected fixture database state')
    eng=create_engine('sqlite:///'+str(db))
    if fresh: bootstrap_sqlite(eng)
    store=SettingsStore(root/'settings.json')
    if fresh: store.update({'ai_key_saved':True})
    return DashboardService(eng,archive_root=root/'archive',settings_store=store,ai_key_loader=lambda:'offline-fake',
                            local_projects_path=root/'projects.json',ai_client_factory=lambda **kwargs:fake)


def summary(service, task):
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session
    from .models import AITask, AITaskEvent, AIUsageRecord
    with Session(service.engine) as s:
        obj=s.get(AITask,task)
        return dict(task_rows=s.scalar(select(func.count()).select_from(AITask)), budget=obj.output_token_budget,
                    calls=obj.model_calls, charged=obj.charged_output_tokens, task_status=obj.status,
                    reservations=[list((p['call_index'],p['output_tokens'])) for p in s.scalars(select(AITaskEvent.payload).where(AITaskEvent.task_id==task,AITaskEvent.kind=='model_call_reserved').order_by(AITaskEvent.sequence))],
                    receipts=list(s.scalars(select(AIUsageRecord.call_index).where(AIUsageRecord.task_id==task).order_by(AIUsageRecord.call_index))),
                    claims=s.scalar(select(func.count()).select_from(AITaskEvent).where(AITaskEvent.task_id==task,AITaskEvent.kind=='output_resumed')))


def reply(content, completion, truncated):
    return dict(content=content,tool_calls=[],usage=dict(prompt_tokens=10,completion_tokens=completion,total_tokens=10+completion),
                response_metadata={'finish_reason':'length' if truncated else 'stop'})


def crash(root, initial):
    from sqlalchemy.orm import Session
    from .models import AITask
    from .dashboard_service import CHAT_DEPTH_OPTIONS
    from .agent_runtime.tools import ReadOnlyToolRegistry
    phase='crash-initial' if initial else 'crash-resume'
    worker_errors=[]; error_lock=threading.Lock()
    class Transport:
        def __init__(self):self.calls=[]
        def chat_completion(self, messages, **kw):
            try:
                self.calls.append(kw.get('max_tokens')); check(kw['max_tokens']==600,'synthetic request cap')
                if not initial or len(self.calls)>1: check(not kw.get('tools'),'tools enabled on continuation')
                if len(self.calls)==1:
                    if not initial: check(any(m.get('content')==A for m in messages), 'first recovered anchor missing')
                    return reply(A if initial else B,75 if initial else 50,True)
                state=summary(svc,tid); expected=[1] if initial else [1,3]
                check(state['receipts']==expected and state['calls']==2*len(expected),'crash must follow committed reservation with no matching receipt')
                check(not tool_spy.call_count,'executed a tool before crash')
                save(root/(phase+'.json'),dict(process=os.getpid(),capabilities='dummy transport; real ledger',state=state,synthetic_requests=self.calls,tool_calls=tool_spy.call_count))
                os._exit(73 if initial else 74)
            except BaseException as exc:
                with error_lock: worker_errors.append(exc)
                raise
        def close(self):pass
    raw=Transport(); svc=make(root,raw,fresh=initial)
    with patch.object(ReadOnlyToolRegistry,'execute',side_effect=RuntimeError('unexpected tool')) as tool_spy,patch.dict(CHAT_DEPTH_OPTIONS['standard'],{'max_tokens':600}):
        if initial:
            sid=svc.ai_chat_new('deepseek-chat','standard','general')['id']
            # Interpose worker start only to set the deliberately small original budget before dispatch.
            with patch('threading.Thread.start'): tid=svc.ai_chat_stream_start(sid,TEXT,preset_id='general')['task']['id']
            with Session(svc.engine) as db,db.begin():db.get(AITask,tid).output_token_budget=2600
            save(root/'identity.json',{'session':sid,'task':tid})
            svc._ai_task_threads[tid].run()
        else:
            ident=load(root/'identity.json'); sid,tid=ident['session'],ident['task']
            detail=svc.ai_chat_session(sid); rev=detail['resumable_output_revision']
            check(detail['resumable_output_task_id']==tid and re.fullmatch('[0-9a-f]{64}',rev),'first revision')
            save(root/'first-revision.json',{'revision':rev})
            snap=svc.ai_chat_stream_start(sid,'继续',resume_task_id=tid,resume_revision=rev)
            check(snap['task']['id']==tid,'new task created')
            for _ in range(280):
                with error_lock:
                    if worker_errors:
                        raise worker_errors[0]
                if svc.ai_task_status(tid)['task']['status'] not in ('running','queued'):break
                time.sleep(.05)
    with error_lock:
        if worker_errors:
            raise worker_errors[0]
    raise RuntimeError('expected hard process exit did not occur')


def storage(root):
    from datetime import datetime, timezone
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from .archive_service import ArchiveService
    from .current_term_markdown import CurrentTermMarkdown, OUTPUT, SOURCE, ready_records
    from .local_settings import LocalSettings
    from .models import Base, Course, CourseFile, SyncState
    from .streaming_storage import place_original
    base=root/'storage'; base.mkdir(mode=0o700); archive=base/'archive';archive.mkdir(); eng=create_engine('sqlite:///'+str(base/'fixture.sqlite'));Base.metadata.create_all(eng)
    data='离线合成课件：每一次都能核对。'.encode();sha=hashlib.sha256(data).hexdigest(); now=datetime.now(timezone.utc)
    with Session(eng) as s,s.begin():
        s.add(Course(id=1,source_id='1',name='合成课',term_name='2026-2027 Fall',raw_data={}));s.flush()
        s.add(CourseFile(id=1,source_id='unit',course_id=1,display_name='lecture.txt',size=len(data),source_updated_at=now,last_seen_at=now,is_active=True))
    opts=LocalSettings(archive_root=str(archive),current_term_md_enabled=True,material_scope='all_unfinished')
    receiver=object.__new__(ArchiveService);receiver.archive_root=archive
    calls=[]; barriers=[]; real_fsync=os.fsync
    def stream(url,directory,*,checkpoint):
        checkpoint(); calls.append(1); p=directory/'synthetic.stage';p.write_bytes(data);return p,len(data),sha
    def fault(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode) and list((archive/OUTPUT/'.cache').glob('*/*/source.bin')):
            barriers.append(1);raise OSError(errno.ENOSPC,'synthetic directory barrier')
        return real_fsync(fd)
    def job():
        with Session(eng) as s:
            row=s.get(CourseFile,1);check(row.local_path is None and row.download_status=='pending','premature original registration')
            return json.loads(s.scalar(select(SyncState.cursor).where(SyncState.source==SOURCE,SyncState.resource!='scan')))
    make_worker=lambda: CurrentTermMarkdown(eng, lambda:opts, receiver.download_temporary)
    with patch.object(ArchiveService,'_fetch_download_url',return_value='mock://only'),patch.object(ArchiveService,'_stream_to_temporary',side_effect=stream),patch('sjtu_learning_assistant.streaming_storage.low_power',return_value=False):
        with patch.object(os,'fsync',side_effect=fault):
            for handoff in range(2):
                result=make_worker().run_once(); j=job(); copies=list((archive/OUTPUT/'.cache').glob('*/*/source.bin'))
                check(result['status']=='blocked' and j['state']=='downloading' and not j.get('temporary_path') and not j.get('md_path'),'published before directory barrier')
                check(len(copies)==1 and copies[0].read_bytes()==data and copies[0].with_name('download.json').is_file() and not ready_records(eng,archive),'lost original/receipt or published MD')
        check(make_worker().run_once()['completed']==1 and len(calls)==1 and len(ready_records(eng,archive))==1,'recovery redownload or missing document')
    source=base/'source.txt';source.write_bytes(data)
    def dest_fault(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode): raise OSError(errno.EDQUOT,'synthetic quota barrier')
        return real_fsync(fd)
    with patch.object(os,'fsync',side_effect=dest_fault):
        try: place_original(source,archive,'copy.txt',sha,'local',None)
        except OSError as e:check(e.errno==errno.EDQUOT,'wrong quota category')
        else: raise RuntimeError('receipt returned before destination directory barrier')
    target=archive/'学习助手原件'/sha[:16]/'copy.txt';check(source.read_bytes()==target.read_bytes()==data and source.stat().st_ino!=target.stat().st_ino,'original lost')
    check(place_original(source,archive,'copy.txt',sha,'local',None)['local_path']==str(target),'retry did not reuse archive')
    eng.dispose();return dict(ok=True,synthetic_transfers=len(calls),failed_cache_barriers=len(barriers),premature_registrations=0,recovered_without_redownload=True,independent_originals_after_quota_failure=2,real_disk_not_filled=True)


def main(phase,value):
    root=safe_root(value)
    from .frontend_self_test import _isolate_environment
    _isolate_environment(root/('environment-'+phase))
    try:
        if phase in ('crash-initial','crash-resume'):crash(root,phase=='crash-initial')
        elif phase=='storage-faults': save(root/'storage-faults.json',storage(root))
        elif phase=='verified-evidence-queue':
            check(getattr(sys,'frozen',False) and hasattr(sys,'_MEIPASS'),'package proof requires a frozen app')
            from .offline_batch2_acceptance import run as batch2_run
            save(root/'verified-evidence-queue.json',batch2_run(root))
        elif phase=='native-windows':
            from .offline_batch_native_view import run
            rc=run(root);os._exit(rc)
        else: return 2
    except Exception as e:
        try:
            save(root/(phase+'-error.json'),{'ok':False,'error':type(e).__name__,'detail':str(e)[:240]})
        except FileExistsError:
            print(f'{phase} failed: {type(e).__name__}: {e}', file=sys.stderr)
        return 1
    return 0
