"""临时转 MD 的范围、保护、中断恢复与检索；不连接真实账号或模型。"""
from dataclasses import replace
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
from unittest.mock import Mock
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sjtu_learning_assistant.current_term_markdown import CurrentTermMarkdown, ready_records, SOURCE, file_fingerprint
from sjtu_learning_assistant.current_term_md_conversion import convert_local
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.local_settings import LocalSettings, SettingsStore
from sjtu_learning_assistant.models import Base, Course, CourseFile, SyncState

@pytest.fixture
def setup(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'test.db')); Base.metadata.create_all(engine)
    root=tmp_path/'archive'; root.mkdir()
    settings=LocalSettings(archive_root=str(root),current_term_md_enabled=True)
    stamp=datetime(2026,11,25,tzinfo=timezone.utc); payload='本学期检索关键词：电磁感应\n'.encode()
    with Session(engine) as s,s.begin():
        for i,label in enumerate(['2025-2026 Fall','2026-2027 Fall',None],1):
            s.add(Course(id=i,source_id=str(i),name='课程'+str(i),term_name=label,raw_data={})); s.flush()
            s.add(CourseFile(id=i,source_id=str(i),course_id=i,display_name='lecture.txt',size=len(payload),source_updated_at=stamp,last_seen_at=stamp,is_active=True))
    def download(source_id,directory,size,cancelled):
        path=directory/'source.bin'; path.write_bytes(payload); digest=hashlib.sha256(payload).hexdigest()
        (directory/'download.json').write_text(json.dumps(dict(source_id=source_id,size=len(payload),sha256=digest)), encoding='utf-8')
        return path,len(payload),digest
    downloader=Mock(side_effect=download)
    def make(**kwargs): return CurrentTermMarkdown(engine,lambda:settings,downloader,**kwargs)
    yield engine,root,settings,downloader,make
    engine.dispose()

def test_inventory_batches_only_side_effect_free_rows(setup):
    from sqlalchemy import event
    engine, _, _, downloader, make = setup
    with Session(engine) as session, session.begin():
        first = session.get(CourseFile, 2)
        first.display_name = 'existing.zip'
        session.add_all([CourseFile(source_id=f'bulk-{i}', course_id=first.course_id,
                                    display_name=f'{i}.zip', is_active=True, last_seen_at=first.last_seen_at)
                         for i in range(1023)])
    commits = []
    def committed(connection):
        commits.append(1)
    event.listen(engine, 'commit', committed)
    try:
        worker = make()
        cold = worker.run_once(); cold_count = len(commits)
        commits.clear()
        warm = worker.run_once(); warm_count = len(commits)
    finally:
        event.remove(engine, 'commit', committed)
    assert cold['unsupported'] == warm['unsupported'] == 1024
    print(f'批量登记：冷扫描提交 {cold_count}，不变复扫提交 {warm_count}')
    assert cold_count <= 17 and warm_count == 0
    downloader.assert_not_called()


def test_markdown_inventory_reads_payload_once(tmp_path, monkeypatch):
    import os
    from sjtu_learning_assistant.current_term_markdown import verify_md
    path = tmp_path / 'text.md'; path.write_text('验收正文。' * 100, encoding='utf-8')
    job_record = dict(md_path='text.md', md_fingerprint=file_fingerprint(path), assets={})
    opened = []
    original = os.open
    def count(path_arg, *args, **kwargs):
        if path_arg == path:
            opened.append(path_arg)
        return original(path_arg, *args, **kwargs)
    monkeypatch.setattr(os, 'open', count)
    for _ in range(1024):
        assert verify_md(tmp_path, job_record, full=True) == path
    print(f'1024 次完整 MD 核验：打开正文 {len(opened)} 次')
    assert len(opened) == 1024
    path.write_text('修改正文。' * 100, encoding='utf-8')
    with pytest.raises(ValueError):
        verify_md(tmp_path, job_record, full=True)


def test_inventory_cache_is_bounded_to_readonly_checks(tmp_path, monkeypatch):
    import os
    from sjtu_learning_assistant import current_term_markdown as worker
    if os.name == 'nt':
        pytest.skip('Windows 不启用基于路径 ctime 的快路径')
    path = tmp_path/'stable.md'; path.write_bytes(b'aaaa')
    assets = tmp_path/'attachment'; assets.write_bytes(b'xx')
    row = dict(md_path=path.name, md_fingerprint=file_fingerprint(path), assets={assets.name:file_fingerprint(assets)})
    future = worker.time.time_ns() + 1_000_000_000
    monkeypatch.setattr(worker.time, 'time_ns', lambda: future)
    actual_open = os.open; reads = []
    def observed(p, *args, **kwargs):
        if p == path:
            reads.append(p)
        return actual_open(p, *args, **kwargs)
    monkeypatch.setattr(os, 'open', observed)
    cache = {}
    for _ in range(1024):
        worker.verify_md(tmp_path, row, inventory_cache=cache)
    assert len(reads) == 1
    worker.verify_md(tmp_path, row, inventory_cache=cache, full=True)
    assert len(reads) == 2
    assets.unlink()
    with pytest.raises(ValueError):
        worker.verify_md(tmp_path, row, inventory_cache=cache)
    assets.write_bytes(b'xx'); prior = path.stat()
    path.write_bytes(b'bbbb'); os.utime(path, ns=(prior.st_atime_ns, prior.st_mtime_ns))
    with pytest.raises(ValueError):
        worker.verify_md(tmp_path, row, inventory_cache=cache)


def job(engine):
    with Session(engine) as s:
        return json.loads(s.scalar(select(SyncState.cursor).where(SyncState.source==SOURCE,SyncState.resource!='scan')))

def test_latest_scope_cleanup_and_search_without_original(setup):
    engine,root,settings,downloader,make=setup
    result=make().run_once(); assert result['total']==result['completed']==1
    assert downloader.call_args.args[0]=='2'
    item=job(engine); assert item['cleaned'] and not (root/item['temporary_path']).exists()
    with Session(engine) as s:
        assert all(f.local_path is None and f.download_status=='pending' for f in s.scalars(select(CourseFile)))
    ready=ready_records(engine,root); assert len(ready)==1 and ready[0]['course_id']=='2'
    knowledge=CompiledKnowledge(lambda:settings,root.parent/'projects.json',engine=engine)
    found=knowledge.search(query='电磁感应',term_id=ready[0]['term_id'],course_id='2')
    assert found['count']==1 and found['items'][0]['status']=='compiled'
    assert '电磁感应' in knowledge.read(found['items'][0]['id'])['text']
    assert make().run_once()['completed']==1; downloader.assert_called_once()

def test_existing_original_never_downloaded_or_deleted(setup):
    engine,root,_,downloader,make=setup; original=root/'mine.txt'; original.write_bytes(b'preserved'); before=file_fingerprint(original)
    with Session(engine) as s,s.begin():
        f=s.get(CourseFile,2); f.local_path=str(original); f.download_status='downloaded'
    assert make().run_once()['completed']==1; downloader.assert_not_called(); assert file_fingerprint(original)==before

def test_unknown_term_has_no_download_fallback(setup):
    engine,_,_,downloader,make=setup
    with Session(engine) as s,s.begin():
        for c in s.scalars(select(Course)): c.term_name=None; c.raw_data={}
    assert make().run_once()['total']==0; downloader.assert_not_called()

def test_failed_conversion_keeps_source_and_never_blindly_retries(setup):
    engine,root,_,downloader,make=setup; broken=Mock(side_effect=ValueError('invalid'))
    assert make(converter=broken).run_once()['failed']==1
    item=job(engine); assert (root/item['temporary_path']).is_file() and not ready_records(engine,root)
    make(converter=broken).run_once(); broken.assert_called_once(); downloader.assert_called_once()
    for _ in range(2):
        with Session(engine) as s,s.begin():
            state=s.scalar(select(SyncState).where(SyncState.resource==item['key'])); j=json.loads(state.cursor); j['retry_after']=0; state.cursor=json.dumps(j)
        make(converter=broken).run_once()
    assert job(engine)['attempts']==1
    assert job(engine)['failure_code']=='conversion_failed'
    assert broken.call_count==downloader.call_count==1

def test_restart_after_md_publication_only_cleans(setup):
    engine,root,_,downloader,make=setup; first=make(); first._cleanup=Mock(side_effect=InterruptedError)
    assert first.run_once()['pending']==1; item=job(engine); assert item['state']=='md_ready' and (root/item['temporary_path']).exists()
    converter=Mock(side_effect=AssertionError('reuse ready MD')); assert make(converter=converter).run_once()['completed']==1
    assert not (root/item['temporary_path']).exists(); converter.assert_not_called(); downloader.assert_called_once()

def test_restart_after_download_receipt_no_second_download(setup):
    engine,root,_,downloader,make=setup; actual=downloader.side_effect
    def killed(*args): actual(*args); raise KeyboardInterrupt()
    downloader.side_effect=killed
    with pytest.raises(KeyboardInterrupt): make().run_once()
    assert job(engine)['state']=='downloading'; downloader.side_effect=AssertionError('recover download')
    assert make().run_once()['completed']==1; downloader.assert_called_once()

def test_manual_download_race_preserves_both_copies(setup):
    engine,root,_,_,make=setup
    def convert(*args):
        result=convert_local(*args); original=root/'manual.txt'; original.write_text('用户主动下载原件', encoding='utf-8')
        with Session(engine) as s,s.begin():
            f=s.get(CourseFile,2); f.local_path=str(original); f.download_status='downloaded'
        return result
    assert make(converter=convert).run_once()['completed']==1; item=job(engine)
    assert item['state']=='retained' and (root/item['temporary_path']).exists(); assert (root/'manual.txt').read_text(encoding='utf-8')=='用户主动下载原件'

@pytest.mark.parametrize('change',['md','source','symlink','version','asset'])
def test_cleanup_rejects_changed_files_and_versions(setup,change):
    engine,root,_,_,make=setup; first=make(); first._cleanup=Mock(side_effect=InterruptedError); first.run_once(); item=job(engine)
    source=root/item['temporary_path']; md=root/item['md_path']
    if change=='md': md.write_text('用户修改的 MD', encoding='utf-8')
    elif change=='source': source.write_text('用户修改的原件', encoding='utf-8')
    elif change=='symlink':
        other=root/'protected.txt'; other.write_text('保留', encoding='utf-8'); source.unlink(); source.symlink_to(other)
    elif change=='version':
        with Session(engine) as s,s.begin(): s.get(CourseFile,2).source_updated_at+=timedelta(seconds=1)
        assert not ready_records(engine,root) and source.exists(); return
    else:
        asset=md.parent/'assets'/'image.png'; asset.parent.mkdir(); asset.write_bytes(b'original asset')
        with Session(engine) as s,s.begin():
            state=s.scalar(select(SyncState).where(SyncState.resource==item['key'])); j=json.loads(state.cursor); j['assets']={asset.relative_to(root).as_posix():file_fingerprint(asset)}; state.cursor=json.dumps(j)
        asset.write_bytes(b'changed asset!')
    assert make().run_once()['failed']==1; assert source.exists() or source.is_symlink()
    if change=='symlink': assert (root/'protected.txt').read_text(encoding='utf-8')=='保留'

def test_pdf_page_images_survive_cleanup(setup):
    engine,root,settings,downloader,_=setup
    worker = CurrentTermMarkdown(engine, lambda: replace(settings, original_policy="local"), downloader)
    from pypdf import PdfWriter
    original=root/'fixture.pdf'; writer=PdfWriter(); writer.add_blank_page(width=300,height=300)
    with original.open('wb') as output: writer.write(output)
    payload=original.read_bytes(); original.unlink()
    with Session(engine) as s,s.begin(): f=s.get(CourseFile,2); f.display_name='pages.pdf'; f.size=len(payload)
    def download(source_id,directory,size,cancelled):
        source=directory/'source.bin'; source.write_bytes(payload); return source,len(payload),hashlib.sha256(payload).hexdigest()
    downloader.side_effect=download
    assert worker.run_once()['completed']==1; item=job(engine); assert item['units']==1 and item['assets']
    assert all((root/p).is_file() for p in item['assets']) and not (root/item['temporary_path']).exists()

def test_material_view_and_original_download_option_after_cleanup(setup):
    engine,root,settings,_,make=setup
    from sjtu_learning_assistant.dashboard_service import DashboardService
    make().run_once(); store=SettingsStore(root.parent/'settings.json'); store.save(settings); runner=Mock(return_value=Mock(returncode=0))
    service=DashboardService(engine,settings_store=store,command_runner=runner,local_projects_path=root.parent/'projects.json')
    assert 'markdown_ready' in str(service.material_tree()); assert '电磁感应' in service.material_preview('2')['text']
    assert service.open_material('2')['status']=='opened' and runner.call_args.args[0][-1].endswith('document.md')
    assert '--no-download' not in service._fallback_sync_command()
    progress=service.markdown_sync_progress()
    assert progress['courses']['inventory']['markdown_only']==1
    assert progress['courses']['inventory']['not_downloaded']==2
    service.close()

def test_legacy_settings_upgrade_keeps_ai_and_asr_pause(tmp_path):
    payload=LocalSettings(ai_enabled=True,course_markdown_enabled=False,recording_asr_paused=True).to_dict(); payload.pop('current_term_md_enabled')
    path=tmp_path/'settings.json'; path.write_text(json.dumps(payload), encoding='utf-8'); loaded=SettingsStore(path).load()
    assert not loaded.current_term_md_enabled and not loaded.course_markdown_enabled and loaded.ai_enabled and loaded.recording_asr_paused

@pytest.mark.parametrize('suffix',['.pptx','.docx','.xlsx'])
def test_ooxml_text_and_all_assets_saved_before_cleanup(setup,suffix):
    engine,root,settings,downloader,_=setup
    worker = CurrentTermMarkdown(engine, lambda: replace(settings, original_policy="local"), downloader)
    from office_fixtures import build_pptx,build_docx,build_xlsx
    builder={'.pptx':build_pptx,'.docx':build_docx,'.xlsx':build_xlsx}[suffix]
    original=builder(root/('fixture'+suffix)); payload=original.read_bytes(); original.unlink()
    with Session(engine) as s,s.begin(): f=s.get(CourseFile,2); f.display_name='fixture'+suffix; f.size=len(payload)
    def download(source_id,directory,size,cancelled):
        path=directory/'source.bin'; path.write_bytes(payload); return path,len(payload),hashlib.sha256(payload).hexdigest()
    downloader.side_effect=download
    assert worker.run_once()['completed']==1
    item=job(engine); text=(root/item['md_path']).read_text(encoding='utf-8')
    assert item['units']>0 and '未进行 AI' in text and not (root/item['temporary_path']).exists()
    assert all((root/relative).is_file() for relative in item['assets'])
    if suffix=='.pptx': assert '讲解重点' in text and item['assets']

def test_incomplete_extraction_keeps_original(setup,monkeypatch):
    engine,root,_,downloader,make=setup
    from sjtu_learning_assistant.document_text import DocumentText
    monkeypatch.setattr('sjtu_learning_assistant.current_term_md_conversion.extract_document',lambda *a,**k:DocumentText('pdf','pypdf','页',('部分',),2,True))
    with Session(engine) as s,s.begin(): s.get(CourseFile,2).display_name='incomplete.pdf'
    assert make().run_once()['failed']==1
    assert (root/job(engine)['temporary_path']).exists() and not ready_records(engine,root)

def test_batch_skips_ready_md_and_explicit_download_remains_independent(setup):
    engine,root,_,_,make=setup; make().run_once()
    from sjtu_learning_assistant.archive_service import ArchiveService
    service=ArchiveService(engine,archive_root=root)
    context=service._load_contexts(source_id='2')[0]
    service._download_one=Mock(side_effect=AssertionError('no batch redownload'))
    assert service._download_contexts([context])[0].status=='unchanged'; service._download_one.assert_not_called()

def test_temporary_downloader_validates_receipt_and_never_updates_original_records(setup):
    engine,root,_,_,_=setup
    import httpx
    from sjtu_learning_assistant.archive_service import ArchiveService
    payload=b'content'; calls=[]
    def handler(req):
        calls.append(req)
        return httpx.Response(200,json={'url':'https://objects.example.edu/file/2'}) if req.url.host=='oc.sjtu.edu.cn' else httpx.Response(200,content=payload)
    canvas=httpx.Client(base_url='https://oc.sjtu.edu.cn',transport=httpx.MockTransport(handler))
    service=ArchiveService(engine,canvas,archive_root=root,download_client_factory=lambda:httpx.Client(transport=httpx.MockTransport(handler)))
    directory=root/'isolated'; path,size,digest=service.download_temporary('2',directory,len(payload))
    assert path.read_bytes()==payload and size==len(payload) and digest==hashlib.sha256(payload).hexdigest()
    assert json.loads((directory/'download.json').read_text(encoding='utf-8'))['sha256']==digest
    with Session(engine) as s: assert s.get(CourseFile,2).local_path is None and s.get(CourseFile,2).download_attempts==0
    canvas.close()

def test_running_queue_discovers_new_current_term_file_and_stops_cleanly(setup):
    engine,root,_,downloader,make=setup
    import time
    from threading import Event
    worker=make(interval=.03)
    def wait_for(predicate):
        deadline=time.monotonic()+4
        while not predicate():
            assert time.monotonic()<deadline,'后台新增文件发现超时'
            Event().wait(.01)
    worker.start()
    try:
        wait_for(lambda:worker.status()['completed']==1)
        with Session(engine) as s,s.begin():
            original=s.get(CourseFile,2)
            s.add(CourseFile(source_id='new-file',course_id=2,display_name='新增.txt',size=original.size,
                source_updated_at=original.source_updated_at,last_seen_at=datetime.now(timezone.utc),is_active=True))
        worker.notify()
        wait_for(lambda:worker.status()['total']==2 and worker.status()['completed']==2)
        assert downloader.call_count==2 and len(ready_records(engine,root))==2
    finally: worker.close()
    assert not worker._thread.is_alive()


def test_fingerprint_stream_initialization_failure_releases_owned_descriptor(tmp_path, monkeypatch):
    import os
    from sjtu_learning_assistant import current_term_markdown
    source = tmp_path / '合成原件.txt'
    payload = '原件必须保留'.encode('utf-8')
    source.write_bytes(payload)
    opened = []
    real_open, real_fstat, real_close = os.open, os.fstat, os.close
    failure = OSError('合成流初始化失败')
    def track_open(*args, **kwargs):
        descriptor = real_open(*args, **kwargs)
        opened.append(descriptor)
        return descriptor
    monkeypatch.setattr(current_term_markdown.os, 'open', track_open)
    monkeypatch.setattr(current_term_markdown.os, 'fdopen', Mock(side_effect=failure))
    with pytest.raises(OSError) as caught:
        file_fingerprint(source)
    assert caught.value is failure
    leaked = []
    for descriptor in opened:
        try:
            real_fstat(descriptor)
            leaked.append(descriptor)
        except OSError:
            pass
    try:
        assert opened and not leaked, '流初始化失败后仍占用原件描述符'
        assert source.read_bytes() == payload
    finally:
        for descriptor in leaked:
            real_close(descriptor)


@pytest.mark.parametrize('phase', ('download', 'conversion'))
def test_service_close_drains_blocked_local_worker_preserves_checkpoint_and_restart(setup, phase):
    from threading import Event, Thread
    from types import SimpleNamespace
    from sjtu_learning_assistant.dashboard_service import DashboardService
    engine, root, settings, downloader, make = setup
    entered, release, closed, client_closed = Event(), Event(), Event(), Event()
    close_errors = []
    original = root / '用户自己的原件.txt'
    original.write_text('永不自动清理', encoding='utf-8')
    before = file_fingerprint(original)
    download = downloader.side_effect
    def block_after_download(*args):
        result = download(*args)
        if phase == 'download':
            entered.set()
            assert release.wait(5), '测试下载屏障未释放'
        return result
    def block_after_conversion(*args):
        result = convert_local(*args)
        if phase == 'conversion':
            entered.set()
            assert release.wait(5), '测试转换屏障未释放'
        return result
    downloader.side_effect = block_after_download
    worker = make(converter=block_after_conversion)
    store = SettingsStore(root.parent / 'close-settings.json')
    store.save(settings)
    service = DashboardService(engine, settings_store=store, local_projects_path=root.parent / 'projects.json')
    service._canvas_client = SimpleNamespace(close=client_closed.set)
    service._current_term_md_instance = worker
    def close_service():
        try:
            service.close()
        except BaseException as exc:
            close_errors.append(exc)
        finally:
            closed.set()
    closer = Thread(target=close_service, daemon=True)
    worker.start()
    try:
        assert entered.wait(3), '后台任务未到受控屏障'
        closer.start()
        assert worker._stop.wait(3), '服务退出未请求停止队列'
        assert not closed.wait(.1), '线程尚在写检查点时关闭了服务'
        assert not client_closed.is_set(), '工作线程退出前关闭了共享客户端'
        with Session(engine) as session:
            assert session.get(CourseFile, 2).download_status == 'pending'
    finally:
        release.set()
        if closer.ident is not None:
            closer.join(4)
        else:
            worker.close()
        if worker._thread is not None:
            worker._thread.join(4)
    assert not close_errors and closed.is_set() and client_closed.is_set()
    assert not closer.is_alive() and not worker._thread.is_alive()
    assert file_fingerprint(original) == before
    item = job(engine)
    assert item['state'] == 'downloaded' and (root / item['temporary_path']).is_file()
    assert not ready_records(engine, root)
    assert make().run_once()['completed'] == 1
    downloader.assert_called_once()
    assert len(ready_records(engine, root)) == 1 and file_fingerprint(original) == before


def test_history_by_stable_id_and_all_terms(setup):
    from dataclasses import replace
    from sjtu_learning_assistant.course_scope import term_identity
    engine, root, settings, downloader, make = setup
    historical = term_identity({}, '2025-2026 Fall')[0]
    worker = CurrentTermMarkdown(engine, lambda: replace(settings, material_scope=historical), downloader)
    assert worker.run_once()['completed'] == 1
    assert downloader.call_args.args[0] == '1'
    worker.settings = lambda: replace(settings, material_scope='all_unfinished')
    assert worker.run_once()['completed'] == 3
    assert [call.args[0] for call in downloader.call_args_list] == ['1','2','3']


@pytest.mark.parametrize('mismatch', [True, False])
def test_stream_cloud_requires_readback_before_unlink(setup, mismatch):
    from dataclasses import replace
    from sjtu_learning_assistant.cloud_archive_service import CloudArchiveService
    engine, root, settings, downloader, make = setup
    provider = Mock()
    provider.exists.return_value = False
    stored = {}
    def upload(remote, stream, overwrite):
        assert not overwrite
        stored[remote] = stream.read()
    provider.simple_upload.side_effect = upload
    provider.download_stream.side_effect = lambda path: iter([b'bad' if mismatch else stored[path]])
    archive = CloudArchiveService(engine, provider_factory=lambda: provider, mark_interrupted=False)
    worker = CurrentTermMarkdown(engine, lambda: replace(settings, original_policy='cloud'),
                                 downloader, cloud=archive)
    summary = worker.run_once()
    item = job(engine)
    assert provider.download_stream.call_count == 1
    assert (root/item['temporary_path']).exists() == mismatch
    assert (root/item['md_path']).is_file()
    with Session(engine) as session:
        row = session.get(CourseFile, 2)
        if mismatch:
            assert summary['failed'] == 1 and not row.cloud_path
        else:
            assert summary['completed'] == 1
            assert row.cloud_path == '/'.join(next(iter(stored))) == item['original_archive']['cloud_path']


def test_retain_original_and_protect_later_edits(setup):
    from dataclasses import replace
    from pathlib import Path
    engine, root, settings, downloader, make = setup
    worker = CurrentTermMarkdown(engine, lambda: replace(settings, original_policy='local'), downloader)
    assert worker.run_once()['completed'] == 1
    with Session(engine) as session:
        row = session.get(CourseFile, 2)
        assert row.download_status == 'downloaded'
        path = Path(row.local_path)
    assert path.is_file() and path.is_relative_to(root)
    path.write_bytes(b'my edits')
    make().run_once()
    assert path.read_bytes() == b'my edits'
    downloader.assert_called_once()


@pytest.mark.parametrize('mode', ['ok', 'auth', 'bad_hash', 'remote_changed', 'registration_changed', 'cancel', 'resume', 'invalid_path'])
def test_registered_cloud_original_downloads_without_canvas(setup, mode):
    from pathlib import Path
    from sjtu_learning_assistant.cloud_storage import CloudAuthError, CloudItem
    from sjtu_learning_assistant.dashboard_service import DashboardService
    engine, root, settings, canvas, _ = setup
    payload = b'cloud-only original\n'
    path = ('Archive', 'cloud.txt')
    expected = hashlib.sha256(payload).hexdigest()
    with Session(engine) as session, session.begin():
        row = session.get(CourseFile, 2)
        row.cloud_path = 'Archive/../cloud.txt' if mode == 'invalid_path' else '/'.join(path)
        row.cloud_backed_up_at = row.source_updated_at
        row.cloud_size = len(payload)
        row.download_sha256 = '0' * 64 if mode == 'bad_hash' else expected
        row.download_status = 'cloud_only'
    provider = Mock()
    provider.get_info.side_effect = (
        CloudAuthError('synthetic token must not leak') if mode == 'auth' else
        [CloudItem(path[-1], path, False, len(payload), etag='first'),
         CloudItem(path[-1], path, False, len(payload), etag='changed' if mode == 'remote_changed' else 'first')]
    )
    local = lambda: replace(settings, original_policy='local')
    service = DashboardService(engine, archive_root=root, cloud_provider_factory=lambda: provider,
                               local_projects_path=root.parent / 'projects.json')
    worker = CurrentTermMarkdown(engine, local, canvas, cloud_downloader=service._download_cloud_course_original)

    def stream(remote):
        assert remote == path
        yield payload[:3]
        if mode == 'registration_changed':
            with Session(engine) as session, session.begin():
                session.get(CourseFile, 2).cloud_path = 'Archive/new.txt'
        if mode == 'cancel':
            worker.close()
        yield payload[3:]
    provider.download_stream.side_effect = stream
    try:
        if mode == 'resume':
            def interrupted(*args):
                service._download_cloud_course_original(*args)
                raise KeyboardInterrupt()
            worker.cloud_downloader = interrupted
            with pytest.raises(KeyboardInterrupt):
                worker.run_once()
            assert job(engine)['state'] == 'downloading'
            worker.cloud_downloader = Mock(side_effect=AssertionError('must reuse verified receipt'))
        summary = worker.run_once()
        item = job(engine)
        with Session(engine) as session:
            row = session.get(CourseFile, 2)
            if mode in {'ok', 'resume'}:
                assert row.download_status == 'downloaded' and row.cloud_path == '/'.join(path)
                assert Path(row.local_path).read_bytes() == payload
                assert item['state'] == 'complete' and (root / item['md_path']).is_file()
                assert summary['completed'] == 1
            else:
                assert not row.local_path
                if mode == 'cancel':
                    assert summary['pending'] == 1
                    assert not list((root / item['cache']).glob('.cloud-download-*'))
                else:
                    code = 'auth_required' if mode == 'auth' else 'cloud_integrity'
                    assert summary['transfer_failures'] == {code: 1}
                    assert 'synthetic token' not in str(summary) + str(item)
        if mode == 'auth':
            assert 'next_retry' not in summary
            assert worker.run_once()['transfer_failures'] == {'auth_required': 1}
            provider.get_info.assert_called_once()
            provider.get_info.side_effect = None
            provider.get_info.return_value = CloudItem(path[-1], path, False, len(payload), etag='first')
            worker.notify(cloud_credentials_changed=True)
            assert worker.run_once()['completed'] == 1
            assert job(engine)['state'] == 'complete'
        canvas.assert_not_called()
        if mode in {'ok', 'resume', 'auth'}:
            provider.download_stream.assert_called_once_with(path)
        provider.move.assert_not_called()
        provider.simple_upload.assert_not_called()
        assert provider.close.call_count == (0 if mode == 'invalid_path' else 2 if mode == 'auth' else 1)
    finally:
        service.close()


def test_cloud_auth_failure_does_not_retry_each_file_or_block_canvas(setup):
    from sjtu_learning_assistant.cloud_storage import CloudAuthError
    engine, _, settings, canvas, _ = setup
    with Session(engine) as session, session.begin():
        first = session.get(CourseFile, 2)
        first.cloud_path, first.cloud_size, first.cloud_backed_up_at = 'Archive/one.txt', first.size, first.source_updated_at
        for source in ('second-cloud', 'canvas-next'):
            row = CourseFile(source_id=source, course_id=first.course_id, display_name=source+'.txt',
                             size=first.size, is_active=True, last_seen_at=first.last_seen_at)
            if source == 'second-cloud':
                row.cloud_path, row.cloud_size, row.cloud_backed_up_at = 'Archive/two.txt', first.size, first.source_updated_at
            session.add(row)
    cloud = Mock(side_effect=CloudAuthError())
    worker = CurrentTermMarkdown(engine, lambda: replace(settings, original_policy='local'), canvas, cloud_downloader=cloud)
    result = worker.run_once()
    assert result['completed'] == 1 and result['transfer_failures'] == {'auth_required': 2}
    assert 'next_retry' not in result
    cloud.assert_called_once()
    canvas.assert_called_once()
    assert canvas.call_args.args[0] == 'canvas-next'


@pytest.mark.parametrize('reason', ['too_large', 'storage_paused'])
def test_large_original_does_not_starve_smaller_files(setup, monkeypatch, reason):
    engine, _, settings, downloader, _ = setup
    with Session(engine) as session, session.begin():
        row = session.get(CourseFile, 2)
        session.add(CourseFile(source_id='smaller', course_id=row.course_id, display_name='smaller.txt',
                               size=row.size, is_active=True, last_seen_at=row.last_seen_at))
        row.size = (500 * 1024**2 + 1) if reason == 'too_large' else 8192
    if reason == 'storage_paused':
        monkeypatch.setattr('sjtu_learning_assistant.streaming_storage.LIMIT', 8192)
    worker = CurrentTermMarkdown(engine, lambda: replace(settings, original_policy='local'), downloader)
    summary = worker.run_once()
    assert summary['completed'] == 1 and summary['transfer_failures'] == {reason: 1}
    downloader.assert_called_once()
    assert downloader.call_args.args[0] == 'smaller'
    assert summary['pending'] == (1 if reason == 'storage_paused' else 0)


@pytest.mark.parametrize('mode', ['unsupported', 'conversion_failed', 'restore_cleaned', 'recover_failed_cache'])
def test_local_policy_preserves_original_independently_of_markdown(setup, mode):
    from pathlib import Path
    engine, root, settings, downloader, make = setup
    if mode == 'unsupported':
        with Session(engine) as session, session.begin():
            session.get(CourseFile, 2).display_name = 'fixture.zip'
    elif mode == 'restore_cleaned':
        assert make().run_once()['completed'] == 1
        previous = job(engine)['md_path']
    elif mode == 'recover_failed_cache':
        assert make(converter=Mock(side_effect=ValueError)).run_once()['failed'] == 1
    broken = Mock(side_effect=ValueError) if mode in {'unsupported', 'conversion_failed'} else None
    worker = CurrentTermMarkdown(engine, lambda: replace(settings, original_policy='local'), downloader,
                                 converter=broken)
    result = worker.run_once()
    item = job(engine)
    with Session(engine) as session:
        row = session.get(CourseFile, 2)
        assert row.download_status == 'downloaded'
        assert file_fingerprint(Path(row.local_path))['sha256'] == row.download_sha256
    assert item['cleaned'] and not (root / item['temporary_path']).exists()
    if mode in {'unsupported', 'conversion_failed'}:
        assert item['state'] == 'archived_only' and result['original_only'] == 1
        assert not ready_records(engine, root)
        assert result['unsupported' if mode == 'unsupported' else 'failed'] == 1
        assert broken.call_count == int(mode == 'conversion_failed')
    else:
        assert item['state'] == 'complete' and result['completed'] == 1
        assert ready_records(engine, root)
        if mode == 'restore_cleaned':
            assert item['md_path'] == previous
    assert downloader.call_count == (2 if mode == 'restore_cleaned' else 1)
    worker.run_once()
    assert downloader.call_count == (2 if mode == 'restore_cleaned' else 1)


def test_local_policy_restart_resumes_conversion_without_downloading_again(setup):
    from pathlib import Path
    engine, root, settings, downloader, _ = setup
    local = lambda: replace(settings, original_policy='local')
    worker = CurrentTermMarkdown(engine, local, downloader, converter=Mock(side_effect=InterruptedError))
    assert worker.run_once()['pending'] == 1
    item = job(engine)
    assert item['state'] == 'original_ready'
    assert Path(item['original_archive']['local_path']).is_file()
    assert not (root / item['temporary_path']).exists()
    assert CurrentTermMarkdown(engine, local, downloader).run_once()['completed'] == 1
    downloader.assert_called_once()


def test_local_policy_never_links_old_markdown_to_changed_source(setup):
    engine, root, settings, downloader, make = setup
    assert make().run_once()['completed'] == 1
    old_md = root / job(engine)['md_path']
    before = old_md.read_bytes()
    def changed(source_id, directory, size, cancelled):
        payload = b'x' * size
        path = directory / 'source.bin'
        path.write_bytes(payload)
        return path, size, hashlib.sha256(payload).hexdigest()
    downloader.side_effect = changed
    worker = CurrentTermMarkdown(engine, lambda: replace(settings, original_policy='local'), downloader)
    assert worker.run_once()['failed'] == 1
    key = job(engine)['key']
    with Session(engine) as session, session.begin():
        state = session.scalar(select(SyncState).where(SyncState.resource == key))
        cursor = json.loads(state.cursor)
        cursor['retry_after'] = 0
        state.cursor = json.dumps(cursor)
    assert worker.run_once()['failed'] == 1
    assert old_md.read_bytes() == before and not job(engine).get('original_archive')
    assert (root / job(engine)['temporary_path']).exists()
    assert downloader.call_count == 2


def test_low_power_and_existing_cache_defer_network(setup, monkeypatch):
    engine, root, settings, downloader, make = setup
    monkeypatch.setattr('sjtu_learning_assistant.current_term_markdown.low_power', lambda: True)
    assert make().run_once()['status'] == 'blocked'
    monkeypatch.setattr('sjtu_learning_assistant.current_term_markdown.low_power', lambda: False)
    monkeypatch.setattr('sjtu_learning_assistant.streaming_storage.LIMIT', 10)
    cache = root/'Knowledge Markdown/Current Term/.cache'
    cache.mkdir(parents=True)
    (cache/'retained').write_bytes(b'0123456789')
    assert make().run_once()['status'] == 'blocked'
    downloader.assert_not_called()

@pytest.mark.parametrize("kind", ["pdf", "pptx", "scan"])
def test_knowledge_policy_saves_only_verified_text_or_preserves_unreadable_input(setup, kind):
    from office_fixtures import build_pdf, build_pptx
    engine, root, _, downloader, make = setup
    name = "lecture.pptx" if kind == "pptx" else "lecture.pdf"
    if kind == "pptx":
        original = build_pptx(root / name)
    else:
        original = build_pdf(root / name, ("",) if kind == "scan" else ("Lecture One",))
    payload = original.read_bytes()
    with Session(engine) as session, session.begin():
        file = session.get(CourseFile, 2)
        file.display_name, file.size = name, len(payload)

    def download(source_id, directory, size, cancelled):
        path = directory / "source.bin"
        path.write_bytes(payload)
        return path, len(payload), hashlib.sha256(payload).hexdigest()

    downloader.side_effect = download
    result = make().run_once()
    item = job(engine)
    assert original.read_bytes() == payload
    if kind == "scan":
        assert result["failed"] == 1 and (root / item["temporary_path"]).exists()
    else:
        assert result["completed"] == 1 and not (root / item["temporary_path"]).exists()
        md = root / item["md_path"]
        assert not item["assets"] and list(md.parent.iterdir()) == [md]
        assert file_fingerprint(md) == item["md_fingerprint"]
        assert ("讲解重点" if kind == "pptx" else "Lecture One") in md.read_text(encoding="utf-8")


def test_organize_current_term_relocates_archived_original_without_invalidating_ready_records(setup):
    from sjtu_learning_assistant.archive_service import ArchiveService
    engine, root, settings, downloader, _ = setup
    local = lambda: replace(settings, original_policy="local")
    worker = CurrentTermMarkdown(engine, local, downloader)
    assert worker.run_once()["completed"] == 1
    assert len(ready_records(engine, root)) == 1
    organized = ArchiveService(engine, archive_root=root, organize_by_category=False).organize_current_term(all_courses=True)
    assert organized.moved == 1 and organized.failed == 0
    rescan = worker.run_once()
    assert rescan["failed"] == 0 and rescan["completed"] == 1
    state = rescan["material_states"][0]
    assert (state["original_status"], state["md_status"]) == ("local", "ready")
    assert len(ready_records(engine, root)) == 1
    downloader.assert_called_once()
    with Session(engine) as session:
        relocated = Path(session.get(CourseFile, 2).local_path)
    relocated.write_bytes(b"tampered")
    assert ready_records(engine, root) == []
    assert worker.run_once()["failed"] == 1


@pytest.mark.parametrize("via_wake", [False, True])
def test_original_ready_converts_from_local_archive_after_policy_switch(setup, monkeypatch, via_wake):
    from sjtu_learning_assistant import current_term_markdown as queue
    engine, root, settings, downloader, _ = setup
    local = lambda: replace(settings, original_policy="local")
    if via_wake:
        assert CurrentTermMarkdown(
            engine, local, downloader, converter=Mock(side_effect=ValueError("unreadable"))
        ).run_once()["failed"] == 1
        assert job(engine)["state"] == "archived_only"
        with Session(engine) as session, session.begin():
            state = session.scalar(select(SyncState).where(SyncState.source == SOURCE, SyncState.resource != "scan"))
            cursor = json.loads(state.cursor)
            cursor["failure_code"] = "content_unreadable"
            state.cursor = json.dumps(cursor)
        monkeypatch.setattr(queue, "CONVERSION_REVISION", queue.CONVERSION_REVISION + "-v2")
    else:
        assert CurrentTermMarkdown(
            engine, local, downloader, converter=Mock(side_effect=InterruptedError)
        ).run_once()["pending"] == 1
        assert job(engine)["state"] == "original_ready"
    knowledge = lambda: replace(settings, original_policy="knowledge")
    resumed = CurrentTermMarkdown(engine, knowledge, downloader).run_once()
    assert resumed["completed"] == 1 and resumed["failed"] == 0
    assert job(engine)["state"] == "complete"
    assert Path(job(engine)["original_archive"]["local_path"]).is_file()
    downloader.assert_called_once()


def test_cloud_identity_normalizes_naive_and_aware_timestamps():
    from sjtu_learning_assistant.current_term_markdown import cloud_identity
    aware = datetime(2026, 11, 25, 8, 30, tzinfo=timezone.utc)
    naive = datetime(2026, 11, 25, 8, 30)
    f_aware = CourseFile(source_id="1", course_id=1, cloud_path="a/b.pdf", cloud_size=10, cloud_backed_up_at=aware)
    f_naive = CourseFile(source_id="1", course_id=1, cloud_path="a/b.pdf", cloud_size=10, cloud_backed_up_at=naive)
    assert cloud_identity(f_aware) == cloud_identity(f_naive)


def test_mid_scan_preserves_prior_material_states(setup):
    engine, _, settings, downloader, _ = setup
    worker = CurrentTermMarkdown(engine, lambda: settings, downloader)
    first = worker.run_once()
    assert len(first["material_states"]) == 1
    observed = []
    with Session(engine) as session, session.begin():
        original = session.get(CourseFile, 2)
        session.add(CourseFile(
            source_id="second-mid-scan",
            course_id=original.course_id,
            display_name="second.txt",
            size=original.size,
            source_updated_at=original.source_updated_at,
            last_seen_at=original.last_seen_at,
            is_active=True,
        ))
    real_download = downloader.side_effect
    def inspect_mid_scan(*args):
        observed.append(list(worker.status()["material_states"]))
        return real_download(*args)
    downloader.side_effect = inspect_mid_scan
    second = worker.run_once()
    assert len(observed) == 1 and len(observed[0]) == 1
    assert len(second["material_states"]) == 2


def test_convert_local_sanitizes_ooxml_attachment_suffix_and_nested_parents(tmp_path):
    import zipfile
    from office_fixtures import build_pptx
    pptx = build_pptx(tmp_path / "crafted.pptx")
    with zipfile.ZipFile(pptx, "a") as archive:
        archive.writestr("ppt/media/crafted.png)x ", b"fakepng")
    destination = tmp_path / "out" / "nested"
    result = convert_local(pptx, "crafted.pptx", destination)
    assert all(")" not in rel and " " not in rel for rel in result["assets"])
    md_text = (destination / result["md"]).read_text(encoding="utf-8")
    assert ".png)x" not in md_text
    assert all((destination / rel).is_file() for rel in result["assets"])


def test_verify_archived_original_concurrent_modification_and_verify_md_symlink_asset(tmp_path, monkeypatch):
    import os
    from sjtu_learning_assistant import current_term_markdown as queue
    if os.name == "nt":
        pytest.skip("POSIX symlink check")
    original = tmp_path / "archived.txt"
    original.write_bytes(b"hello")
    fp = file_fingerprint(original)
    job_rec = dict(
        temporary_fingerprint=fp,
        original_archive=dict(local_path=str(original), sha256=fp["sha256"]),
    )
    f = CourseFile(source_id="1", course_id=1, download_status="downloaded", local_path=str(original))
    cache = {}
    future = queue.time.time_ns() + 1_000_000_000
    monkeypatch.setattr(queue.time, "time_ns", lambda: future)
    real_fp = queue.file_fingerprint
    def mutate_during_hash(path):
        res = real_fp(path)
        if path == original:
            path.write_bytes(b"world")
            os.utime(path, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
        return res
    monkeypatch.setattr(queue, "file_fingerprint", mutate_during_hash)
    with pytest.raises(ValueError, match="发生变化"):
        queue.verify_archived_original(tmp_path, f, job_rec, inventory_cache=cache)
    assert original not in cache

    md = tmp_path / "doc.md"
    md.write_text("# doc", encoding="utf-8")
    outside = tmp_path.parent / "secret.txt"
    outside.write_bytes(b"abc")
    asset = tmp_path / "asset.txt"
    asset.symlink_to(outside)
    md_job = dict(md_path="doc.md", md_fingerprint=real_fp(md), assets={"asset.txt": dict(size=3, sha256=real_fp(outside)["sha256"])})
    with pytest.raises(ValueError):
        queue.verify_md(tmp_path, md_job, full=False)


def test_cross_device_workspace_move_preserves_syncstate_archived_originals_and_asr_reclaim(tmp_path):
    import shutil
    from sjtu_learning_assistant.current_term_markdown import validate_current_term_bootstrap
    from sjtu_learning_assistant.storage_management import reclaim_recordings
    old_root = tmp_path / "old_host" / "SJTU Study"
    old_root.mkdir(parents=True)
    db_path = tmp_path / "app.db"
    engine = create_engine("sqlite:///" + str(db_path))
    Base.metadata.create_all(engine)
    stamp = datetime(2026, 11, 25, tzinfo=timezone.utc)
    payload = "跨设备迁移原件内容".encode("utf-8")
    with Session(engine) as s, s.begin():
        s.add(Course(id=1, source_id="c1", name="课程", term_name="2026-2027 Fall", raw_data={}))
        s.flush()
        s.add(CourseFile(
            id=1, source_id="f1", course_id=1, display_name="note.txt",
            size=len(payload), source_updated_at=stamp, last_seen_at=stamp, is_active=True,
        ))
    def download(source_id, directory, size, cancelled):
        p = directory / "source.bin"
        p.write_bytes(payload)
        d = hashlib.sha256(payload).hexdigest()
        (directory / "download.json").write_text(json.dumps(dict(source_id=source_id, size=len(payload), sha256=d)), encoding="utf-8")
        return p, len(payload), d
    downloader = Mock(side_effect=download)
    assert CurrentTermMarkdown(engine, lambda: LocalSettings(archive_root=str(old_root), current_term_md_enabled=True, original_policy="local"), downloader).run_once()["completed"] == 1

    # Move workspace to new host path with different root name too
    new_root = tmp_path / "new_host" / "Moved Archive"
    new_root.parent.mkdir(parents=True)
    shutil.move(str(old_root), str(new_root))

    assert len(ready_records(engine, new_root)) == 1
    assert validate_current_term_bootstrap(engine, new_root)

    # Seed recording-asr job pointing to old_root while files live under new_root
    asr_root = tmp_path / "recording-asr" / "v1"
    src_id = "sjtu-video:12:34"
    job_dir = asr_root / "jobs" / hashlib.sha256(src_id.encode()).hexdigest()[:16]
    job_dir.mkdir(parents=True)
    (asr_root / "state.lock").touch()
    old_kb = old_root / "Knowledge Markdown"
    asr_md = new_root / "Knowledge Markdown" / "Recordings ASR/test.md"
    asr_md.parent.mkdir(parents=True, exist_ok=True)
    asr_md.write_bytes(b"transcript text")
    (asr_root / "manifest.json").write_text(json.dumps(dict(authorized_markdown_roots=[str(old_kb)])), encoding="utf-8")
    (job_dir / "source-audio.m4a").write_bytes(b"audio")
    (job_dir / "chunk-000.m4a").write_bytes(b"chunk")
    (job_dir / "job.json").write_text(json.dumps(dict(
        source_id=src_id, state="completed", markdown_root=str(old_kb), updated_at=9999999999.0,
        markdown_relative="Recordings ASR/test.md",
        markdown_sha256=hashlib.sha256(b"transcript text").hexdigest(),
        audio=dict(file="source-audio.m4a", bytes=5, sha256=hashlib.sha256(b"audio").hexdigest()),
        chunks=[dict(file="chunk-000.m4a", bytes=5, sha256=hashlib.sha256(b"chunk").hexdigest(), state="completed")],
        request_count=1,
    )), encoding="utf-8")

    fail_dl = Mock(side_effect=AssertionError("must not redownload after move"))
    res = CurrentTermMarkdown(engine, lambda: LocalSettings(archive_root=str(new_root), current_term_md_enabled=True, original_policy="local"), fail_dl).run_once()
    assert res["completed"] == 1 and res["failed"] == 0
    assert reclaim_recordings(asr_root, markdown_root=new_root / "Knowledge Markdown") == 10
    engine.dispose()
