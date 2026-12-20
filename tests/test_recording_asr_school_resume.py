"""独立新实例的学校转录接续；全部为合成音频/服务，不上传真实音频。"""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4
import time

import pytest

from sjtu_learning_assistant import recording_asr_service as module
from sjtu_learning_assistant.recording_audio import file_metadata

SOURCE = 'sjtu-video:120:340'
RECORD = dict(source_id=SOURCE, course_id='120', course_name='课程', title='录播', term_name='本学期')
EMPTY = dict(status='empty', vtt=None)


class Runtime:
    def __init__(self, *args, **kwargs):
        pass
    @contextmanager
    def request(self, *args, **kwargs):
        yield


class School:
    def __init__(self):
        self.scope = hashlib.sha256(b'synthetic session').hexdigest()
        self.posts, self.gets, self.reconciles = [], [], []
        self.results = {}
        self.on_poll = None
        self.on_submit = None
        self.fail_upload = False
    def identity(self):
        return dict(provider='sjtu', endpoint='https://translate.sjtu.edu.cn', model='交大转录', session_scope=self.scope)
    def submit(self, path, request_id, *, expected_scope=None):
        stored = json.loads((path.parent/'job.json').read_text())
        chunk = next(c for c in stored['chunks'] if c['file'] == path.name)
        assert chunk['state'] == 'sending' and chunk['history'][-1]['school_request_id'] == request_id
        assert chunk['attempts'] > 0 and stored['request_count'] > 0
        assert expected_scope == chunk['history'][-1]['request_identity']['session_scope']
        if self.on_submit:
            self.on_submit(path)
        if expected_scope != self.scope:
            return dict(status='failed', submitted=False, error_code='school_session_changed')
        self.posts.append((path.name, request_id))
        if self.fail_upload:
            return dict(status='outcome_unknown', error_code='school_network_error')
        task_id = str(uuid4())
        receipt = dict(version=1, provider='sjtu', task_id=task_id, request_id=request_id,
            session_scope=self.scope, audio_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        return dict(status='submitted', task_id=task_id, receipt=receipt)
    def poll(self, task_id, receipt=None):
        self.gets.append(task_id)
        assert receipt['task_id'] == task_id
        result = self.results.get(task_id, dict(status='pending', task_id=task_id))
        if self.on_poll:
            self.on_poll(task_id, result)
        return result
    def reconcile(self, request_id, receipt=None):
        self.reconciles.append(request_id)
        return dict(status='outcome_unknown')


def wait_for(predicate, timeout=5):
    deadline = time.monotonic()+timeout
    while not predicate():
        assert time.monotonic() < deadline, '持久队列未到达预期检查点'
        time.sleep(.01)


@pytest.fixture
def factory(tmp_path):
    settings = SimpleNamespace(asr_provider='sjtu', asr_model=module.DEFAULT_MODEL,
        recording_asr_enabled=True, recording_asr_paused=False)
    school, instances = School(), []
    options = dict(chunks=1)
    key = Mock(side_effect=AssertionError('学校转录不读取独立Key'))
    def extractor(playback, directory):
        source = directory/'source-audio.m4a'
        if not source.exists():
            source.write_bytes(b'synthetic source audio')
        chunks = []
        for index in range(options['chunks']):
            path = directory/f'chunk-{index:03d}.m4a'
            if not path.exists():
                path.write_bytes(('synthetic chunk '+str(index)).encode())
            chunks.append(file_metadata(path, 10))
        return dict(audio=file_metadata(source, 10), chunks=chunks)
    def create(**kwargs):
        worker = module.RecordingASRService(settings=lambda: settings, discover_sources=lambda: iter([RECORD]),
            fetch_subtitles=lambda _: EMPTY, fetch_playback=lambda _: {}, root=tmp_path/'queue',
            markdown_root=lambda: tmp_path/'Knowledge Markdown', school_backend=school,
            school_poll_seconds=.01, extractor=extractor, key_provider=key,
            request_runner=Mock(side_effect=AssertionError('学校转录不走硅基接口')),
            runtime_factory=Runtime, **kwargs)
        instances.append(worker)
        return worker
    yield SimpleNamespace(create=create, settings=settings, school=school, options=options,
        key=key, root=tmp_path, extractor=extractor)
    for worker in instances:
        worker.close()


def disk(worker):
    with worker._locked():
        try:
            return json.loads((worker._directory(SOURCE)/'job.json').read_text())
        except FileNotFoundError:
            return {}


def task(worker):
    return disk(worker)['chunks'][0]['school_task_id']


def finish_all(factory, worker):
    for chunk in disk(worker)['chunks']:
        if chunk.get('school_task_id'):
            identity = chunk['school_task_id']
            factory.school.results[identity] = dict(status='completed', task_id=identity, original_text='完整机器转录正文')


def test_uuid_checkpoint_restart_only_polls_existing_task_without_post(factory):
    first = factory.create()
    first.start(consent=True)
    wait_for(lambda: bool(factory.school.posts) and disk(first)['state'] == 'school_waiting')
    identity = task(first)
    first.close()
    assert disk(first)['chunks'][0]['school_receipt']['task_id'] == identity
    assert not first._manifest()['paused']
    finish_all(factory, first)
    second = factory.create()
    wait_for(lambda: disk(second)['state'] == 'completed')
    assert len(factory.school.posts) == 1 and identity in factory.school.gets
    assert disk(second)['attempts'] == disk(second)['request_count'] == 1
    factory.key.assert_not_called()


def test_school_pending_is_persistent_and_does_not_block_shutdown(factory):
    first = factory.create()
    first.start(consent=True)
    wait_for(lambda: bool(factory.school.posts) and disk(first)['state'] == 'school_waiting')
    assert disk(first)['next_poll_at'] is not None
    first.close()
    assert first.wait_closed(timeout=1)
    assert len(factory.school.posts) == 1


def test_first_chunk_completed_normal_quit_continues_only_second_chunk(factory):
    factory.options['chunks'] = 2
    first = factory.create()
    first.start(consent=True)
    wait_for(lambda: len(factory.school.posts) == 1 and disk(first)['state'] == 'school_waiting')
    identity = task(first)
    def stop_after_result(task_id, result):
        if result['status'] == 'completed':
            first._stop.set()
    factory.school.on_poll = stop_after_result
    factory.school.results[identity] = dict(status='completed', task_id=identity, original_text='第一段已完成')
    wait_for(lambda: disk(first)['chunks'][0]['state'] == 'completed')
    first.close()
    assert len(factory.school.posts) == 1 and disk(first)['chunks'][1]['attempts'] == 0
    factory.school.on_poll = None
    second = factory.create()
    wait_for(lambda: len(factory.school.posts) == 2 and disk(second)['chunks'][1].get('school_task_id'))
    second_id = disk(second)['chunks'][1]['school_task_id']
    factory.school.results[second_id] = dict(status='completed', task_id=second_id, original_text='第二段接续完成')
    wait_for(lambda: disk(second)['state'] == 'completed')
    assert [entry[0] for entry in factory.school.posts] == ['chunk-000.m4a', 'chunk-001.m4a']
    assert disk(second)['attempts'] == 1 and disk(second)['request_count'] == 2


def test_manual_pause_survives_restart_and_explicit_resume_uses_uuid(factory):
    first = factory.create()
    first.start(consent=True)
    wait_for(lambda: len(factory.school.posts) == 1 and disk(first)['state'] == 'school_waiting')
    first.pause()
    first.close()
    finish_all(factory, first)
    second = factory.create()
    assert second.status()['paused'] and second._thread is None
    second.resume()
    wait_for(lambda: disk(second)['state'] == 'completed')
    assert len(factory.school.posts) == 1


def test_unknown_upload_remains_unknown_after_restart_without_second_post(factory):
    factory.school.fail_upload = True
    first = factory.create()
    first.start(consent=True)
    wait_for(lambda: disk(first).get('state') == 'outcome_unknown')
    first.close()
    second = factory.create()
    wait_for(lambda: disk(second)['chunks'][0].get('school_reconcile_checked'))
    assert disk(second)['state'] == 'outcome_unknown' and len(factory.school.posts) == 1
    assert not disk(second)['chunks'][0].get('school_task_id') and factory.school.reconciles


@pytest.mark.parametrize('change', ('session', 'provider', 'model'))
def test_configuration_change_checks_known_uuid_but_never_uploads_next_chunk(factory, change):
    factory.options['chunks'] = 2
    first = factory.create()
    first.start(consent=True)
    wait_for(lambda: len(factory.school.posts) == 1 and disk(first)['state'] == 'school_waiting')
    identity = task(first)
    first.close()
    if change == 'session':
        factory.school.scope = hashlib.sha256(b'changed session').hexdigest()
    elif change == 'provider':
        factory.settings.asr_provider = 'siliconflow'
    else:
        original = factory.school.identity
        factory.school.identity = lambda: {**original(), 'model': '新平台模型'}
    factory.school.results[identity] = dict(status='completed', task_id=identity, original_text='已有UUID仍可查结果')
    second = factory.create()
    wait_for(lambda: disk(second)['state'] == 'configuration_changed')
    assert len(factory.school.posts) == 1 and identity in factory.school.gets
    assert disk(second)['chunks'][0]['state'] == 'completed'
    assert disk(second)['chunks'][1]['attempts'] == 0 and disk(second)['attempts'] == 1


def test_session_changes_after_binding_before_submit_preserves_checkpoint_without_post(factory):
    factory.options['chunks'] = 2
    first = factory.create()
    first.start(consent=True)
    wait_for(lambda: len(factory.school.posts) == 1 and disk(first)['state'] == 'school_waiting')
    identity = task(first)
    old_scope = disk(first)['request_identity']['session_scope']
    first.close()
    factory.school.results[identity] = dict(status='completed', task_id=identity, original_text='已付费第一段')
    def change_before_post(path):
        assert path.name == 'chunk-001.m4a'
        factory.school.scope = hashlib.sha256(b'session changed immediately before POST').hexdigest()
    factory.school.on_submit = change_before_post
    second = factory.create()
    wait_for(lambda: disk(second)['state'] == 'configuration_changed')
    second.close()
    job = disk(second)
    assert len(factory.school.posts) == 1  # The changed session sends no new POST.
    assert job['error'] == 'school_session_changed' and job['chunks'][0]['state'] == 'completed'
    assert job['chunks'][0]['school_task_id'] == identity
    assert job['chunks'][1]['history'][-1]['request_identity']['session_scope'] == old_scope
    assert job['chunks'][1]['attempts'] == 1 and job['request_count'] == 2
    factory.create()
    assert disk(second)['state'] == 'configuration_changed' and len(factory.school.posts) == 1


def seed_saved(factory, *, state='outcome_unknown', blocked=False):
    first = factory.create()
    directory = first._directory(SOURCE)
    directory.mkdir(parents=True)
    prepared = factory.extractor({}, directory)
    chunk = {**prepared['chunks'][0], 'index': 0, 'attempts': 3, 'state': state}
    attempt = dict(attempt=3, response_file='chunk-000-attempt-3.response', outcome='sending')
    raw = b'{"text":"retained complete original transcript"}'
    module._atomic(directory/attempt['response_file'], raw, immutable=True)
    module._json_write(directory/(attempt['response_file']+'.json'), {**attempt, 'http_status': 200,
        'response_sha256': hashlib.sha256(raw).hexdigest()}, immutable=True)
    chunk['history'] = [attempt]
    job = {**RECORD, 'provider': 'sjtu', 'model': '交大转录', 'state': state,
        'attempts': 3, 'request_count': 3, 'audio': prepared['audio'], 'chunks': [chunk]}
    first._save(job)
    with first._locked():
        manifest = first._manifest()
        manifest.update(consent=True, paused=True, account_blocked=blocked)
        first._put_manifest(manifest)
    first.close()
    return first


@pytest.mark.parametrize('mode', ('paused', 'disabled', '402', 'school_waiting'))
def test_complete_saved_response_auto_recovers_locally_without_key_post_or_get(factory, mode):
    factory.settings.recording_asr_paused = True
    factory.settings.recording_asr_enabled = mode != 'disabled'
    seed_saved(factory, state='school_waiting' if mode == 'school_waiting' else 'outcome_unknown', blocked=mode == '402')
    second = factory.create()
    wait_for(lambda: disk(second)['state'] == 'completed')
    assert not factory.school.posts and not factory.school.gets
    assert disk(second)['attempts'] == disk(second)['request_count'] == 3
    assert second._manifest()['paused'] and not factory.school.reconciles
    factory.key.assert_not_called()


def test_manual_markdown_edit_is_preserved_during_local_restart(factory):
    factory.settings.recording_asr_paused = True
    first = seed_saved(factory)
    job = disk(first)
    chunk = job['chunks'][0]
    first._restore_saved_response(job, chunk)
    first._consume_response(job, chunk)
    first._publish(job)
    output = factory.root/'Knowledge Markdown'/job['markdown_relative']
    output.write_text('用户手动编辑必须保留', encoding='utf-8')
    job['state'] = 'publishing'
    first._save(job)
    second = factory.create()
    wait_for(lambda: disk(second)['state'] == 'user_edit_protected')
    assert output.read_text(encoding='utf-8') == '用户手动编辑必须保留'
    assert not factory.school.posts and not factory.school.gets


def test_crash_after_uuid_receipt_before_job_commit_restores_id_and_only_gets(factory):
    first = factory.create()
    first.start(consent=True)
    wait_for(lambda: len(factory.school.posts) == 1 and disk(first).get('state') == 'school_waiting')
    identity = task(first)
    first.close()
    job = disk(first)
    chunk = job['chunks'][0]
    chunk.pop('school_task_id')
    chunk.pop('school_receipt')
    chunk['state'] = 'sending'
    chunk['history'][-1].pop('school_task_id', None)
    chunk['history'][-1]['outcome'] = 'sending'
    job.update(state='transcribing', next_poll_at=None)
    first._save(job)
    factory.school.results[identity] = dict(status='completed', task_id=identity, original_text='UUID收据恢复原文')
    second = factory.create()
    wait_for(lambda: disk(second)['state'] == 'completed')
    assert len(factory.school.posts) == 1 and identity in factory.school.gets
    assert disk(second)['request_count'] == disk(second)['attempts'] == 1


def test_crash_after_complete_response_before_job_commit_recovers_without_get(factory):
    first = factory.create()
    first.start(consent=True)
    wait_for(lambda: len(factory.school.posts) == 1 and disk(first).get('state') == 'school_waiting')
    first.close()
    job = disk(first)
    attempt = job['chunks'][0]['history'][-1]
    raw = b'{"text":"already returned school original"}'
    directory = first._directory(SOURCE)
    module._atomic(directory/attempt['response_file'], raw, immutable=True)
    module._json_write(directory/(attempt['response_file']+'.json'), {**attempt, 'http_status': 200,
        'response_sha256': hashlib.sha256(raw).hexdigest(), 'outcome': 'response_saved'}, immutable=True)
    factory.settings.recording_asr_paused = True
    factory.school.gets.clear()
    second = factory.create()
    wait_for(lambda: disk(second)['state'] == 'completed')
    assert len(factory.school.posts) == 1 and not factory.school.gets
    assert disk(second)['request_count'] == disk(second)['attempts'] == 1


def test_explicit_bounded_retry_accepts_new_session_only_for_remaining_chunk(factory):
    factory.options['chunks'] = 2
    first = factory.create()
    first.start(consent=True)
    wait_for(lambda: len(factory.school.posts) == 1 and disk(first).get('state') == 'school_waiting')
    identity = task(first)
    old_scope = disk(first)['request_identity']['session_scope']
    first.close()
    factory.school.scope = hashlib.sha256(b'explicitly accepted resumed session').hexdigest()
    factory.school.results[identity] = dict(status='completed', task_id=identity, original_text='旧分段原文')
    second = factory.create()
    wait_for(lambda: disk(second)['state'] == 'configuration_changed')
    assert len(factory.school.posts) == 1
    second.resume()  # Ordinary automatic resume cannot accept changed identity.
    assert disk(second)['state'] == 'configuration_changed'
    second.retry(SOURCE)
    wait_for(lambda: len(factory.school.posts) == 2 and disk(second)['chunks'][1].get('school_task_id'))
    new_identity = disk(second)['chunks'][1]['school_task_id']
    factory.school.results[new_identity] = dict(status='completed', task_id=new_identity, original_text='新会话接续原文')
    wait_for(lambda: disk(second)['state'] == 'completed')
    job = disk(second)
    assert job['chunks'][0]['history'][0]['request_identity']['session_scope'] == old_scope
    assert job['chunks'][1]['history'][0]['request_identity']['session_scope'] == factory.school.scope
    assert job['chunks'][0]['attempts'] == job['chunks'][1]['attempts'] == 1
    assert job['attempts'] == job['request_count'] == 2


def test_unbound_school_adapter_waits_without_extracting_or_changing_pause(factory):
    first = factory.create()
    first.start(consent=True)
    wait_for(lambda: len(factory.school.posts) == 1 and disk(first).get('state') == 'school_waiting')
    first.close()
    school = factory.school
    # Reproduce a status-created worker before desktop attaches its backend.
    third = module.RecordingASRService(settings=lambda: factory.settings, discover_sources=lambda: iter([RECORD]),
        fetch_subtitles=Mock(side_effect=AssertionError('未绑定时不提取新来源')),
        fetch_playback=Mock(side_effect=AssertionError('未绑定时不下载')),
        root=factory.root/'queue', markdown_root=lambda: factory.root/'Knowledge Markdown',
        key_provider=factory.key, school_poll_seconds=.01, runtime_factory=Runtime)
    try:
        assert third._cancelled() and not third._manifest()['paused']
        assert disk(third)['state'] == 'school_waiting'
        finish_all(factory, third)
        third.school_backend = school
        third._wake.set()
        wait_for(lambda: disk(third)['state'] == 'completed')
        assert len(factory.school.posts) == 1
    finally:
        third.close()
