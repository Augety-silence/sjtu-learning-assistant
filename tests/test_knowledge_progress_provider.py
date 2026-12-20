"""普通 AI 只读盘点：沿用发布状态，区分已登记队列与未扫描的缺口。"""
import hashlib
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from sjtu_learning_assistant.agent_runtime.tools import AgentToolError, ReadOnlyToolRegistry
from sjtu_learning_assistant.agent_runtime.prefetch_budget import PREFETCH_PREFIX, fit_prefetch_result
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.local_settings import LocalSettings
from sjtu_learning_assistant.recording_asr_service import RecordingASRService


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding='utf-8')


def symlink_or_skip(path, target):
    try:
        path.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip('当前平台不允许创建符号链接')


def service_at(tmp_path):
    service = DashboardService.__new__(DashboardService)
    service.local_projects_path = tmp_path / 'state/projects'
    settings = LocalSettings(archive_root=str(tmp_path / 'archive'), asr_provider='sjtu',
        recording_asr_enabled=True, recording_asr_paused=False, recording_asr_scope='current_term')
    service._effective_settings = lambda: settings
    service.now = lambda: datetime(2026, 12, 21, 1, 2, 3, tzinfo=timezone.utc)
    service._course_markdown_paths = lambda: []
    service._recording_asr_coverage = dict(status='complete', total_courses=2, scanned_courses=2,
        missing_sources=0, inaccessible_courses=[])
    return service


def seed_inventories(service):
    settings = service._effective_settings()
    from pathlib import Path
    archive = Path(settings.archive_root)
    write_json(archive / 'Knowledge Markdown/99_System/Course-Sync.json',
        dict(version=1, source_root=str(archive), items={}))
    (service.local_projects_path.parent / 'transcripts/v1/videos').mkdir(parents=True)
    root = service.local_projects_path.parent / 'recording-asr/v1'
    write_json(root / 'manifest.json', dict(version=1, consent=True, paused=False))
    (root / 'jobs').mkdir()
    return root


def seed_job(root, number, *, state='completed', chunks=None, **overrides):
    identity = f'sjtu-video:10:{number}'
    ref = hashlib.sha256(identity.encode()).hexdigest()[:16]
    job = dict(source_id=identity, state=state, attempts=1, request_count=1,
        chunks=[dict(state='completed')] if chunks is None else chunks)
    job.update(overrides)
    path = root / 'jobs' / ref / 'job.json'
    write_json(path, job)
    return path


def file_snapshot(root):
    return {path.relative_to(root).as_posix(): (path.stat().st_mtime_ns,
        hashlib.sha256(path.read_bytes()).hexdigest())
        for path in root.rglob('*') if path.is_file() and not path.is_symlink()}


@pytest.fixture
def forbid_execution(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('状态查询不得构造服务、启动任务或请求网络')
    monkeypatch.setattr(DashboardService, '_recording_asr_service', forbidden)
    for method in ('__init__', 'start', 'scan', 'resume', 'retry', '_ensure_worker'):
        monkeypatch.setattr(RecordingASRService, method, forbidden)
    monkeypatch.setattr(httpx.Client, '__init__', forbidden)
    monkeypatch.setattr('subprocess.Popen', forbidden)


def registry_for(provider=None):
    base = dict(compilation_status='partial', catalog_complete=False, course_files=None,
        wiki=dict(total_courses=4, pending_sources=7), current_term_markdown=3)
    knowledge = SimpleNamespace(compilation_status=Mock(return_value=base))
    return ReadOnlyToolRegistry(None, compiled_knowledge=knowledge,
        knowledge_progress_provider=provider), knowledge, base


def call_status(registry, args=None):
    return registry.execute('get_knowledge_status', {} if args is None else args,
        ('get_knowledge_status',)).result


def test_old_status_is_unchanged_without_optional_provider():
    registry, knowledge, expected = registry_for()
    assert call_status(registry) == expected
    knowledge.compilation_status.assert_called_once_with()


@pytest.mark.parametrize('value', [None, [], {}, dict(readonly=False), dict(readonly=1)])
def test_invalid_provider_cannot_replace_publication_status(value):
    registry, _, original = registry_for(lambda: value)
    result = call_status(registry)
    assert {key: result[key] for key in original} == original
    progress = result['automatic_progress']
    assert progress['readonly'] and progress['status'] == 'unavailable'
    assert progress['md'] is progress['transcripts'] is progress['asr'] is None


def test_provider_failure_keeps_original_and_does_not_leak_exception():
    def failing():
        raise RuntimeError('api_key=secret /Users/private/file')
    registry, _, original = registry_for(failing)
    result = call_status(registry)
    assert result['wiki'] == original['wiki']
    assert result['automatic_progress']['issues'] == ['progress_provider_unavailable']
    assert 'secret' not in json.dumps(result)


def test_parameter_rejection_precedes_all_providers():
    provider = Mock(return_value=dict(readonly=True))
    registry, knowledge, _ = registry_for(provider)
    with pytest.raises(AgentToolError):
        call_status(registry, dict(scan=True))
    provider.assert_not_called()
    knowledge.compilation_status.assert_not_called()


def test_normal_tool_retains_separate_status_sections(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    root = seed_inventories(service)
    seed_job(root, 1, state='school_waiting', chunks=[dict(state='school_waiting', school_task_id='private-id')])
    before = file_snapshot(tmp_path)
    registry, _, original = registry_for(service._knowledge_progress_snapshot)
    result = call_status(registry)
    progress = result['automatic_progress']
    assert result['compilation_status'] == original['compilation_status']
    assert result['wiki'] == original['wiki']
    assert progress['md']['courses']['total'] == 0
    assert progress['md']['current_term'] is None  # 没有 worker，不构造它来得到零计数。
    assert progress['transcripts']['total'] == 0
    assert progress['asr']['counts'] == {'school_waiting': 1}
    assert progress['asr']['scope'] == 'all_registered'
    assert progress['asr']['requested_scope'] == 'current_term'
    assert progress['asr']['scope_applied'] is False
    assert progress['asr']['remote_verified'] is False
    assert progress['asr']['jobs_preview'][0]['remote_task_pending'] is True
    assert 'private-id' not in json.dumps(result)
    assert file_snapshot(tmp_path) == before
    assert not hasattr(service, '_recording_asr_instance')


def test_absent_inventories_remain_unknown_without_creating_anything(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    before = list(tmp_path.iterdir())
    result = service._knowledge_progress_snapshot()
    assert result['status'] == 'partial'
    assert result['md']['courses'] is None
    assert result['transcripts'] is None
    assert result['asr']['counts'] is None and not result['asr']['counts_complete']
    assert result['asr']['status'] == 'unavailable'
    assert list(tmp_path.iterdir()) == before


@pytest.mark.parametrize('damage', ['missing', 'json', 'schema', 'symlink'])
def test_course_manifest_damage_never_claims_completion(tmp_path, forbid_execution, damage):
    service = service_at(tmp_path)
    seed_inventories(service)
    from pathlib import Path
    marker = Path(service._effective_settings().archive_root) / 'Knowledge Markdown/99_System/Course-Sync.json'
    if damage == 'missing':
        marker.unlink()
    elif damage == 'json':
        marker.write_text('{broken', encoding='utf-8')
    elif damage == 'schema':
        write_json(marker, dict(version=1, source_root='wrong', items={}))
    else:
        target = tmp_path / 'private.json'
        write_json(target, dict(secret='secret'))
        marker.unlink()
        symlink_or_skip(marker, target)
    before = file_snapshot(tmp_path)
    result = service._knowledge_progress_snapshot()
    assert result['status'] == 'partial'
    assert 'course_manifest_unavailable' in result['issues']
    assert result['md']['courses']['counts_complete'] is False
    assert file_snapshot(tmp_path) == before


@pytest.mark.parametrize('damage', ['missing_manifest', 'bad_manifest', 'bad_json', 'bad_hash',
    'symlink', 'large', 'bad_attempts', 'bad_requests', 'too_many_chunks', 'bad_state'])
def test_recording_inventory_damage_is_partial_and_preserves_checkpoint(tmp_path, forbid_execution, damage):
    service = service_at(tmp_path)
    root = seed_inventories(service)
    path = seed_job(root, 1)
    if damage == 'missing_manifest':
        (root / 'manifest.json').unlink()
    elif damage == 'bad_manifest':
        write_json(root / 'manifest.json', dict(version=2, consent=True, paused=False))
    elif damage == 'bad_json':
        path.write_text('{broken', encoding='utf-8')
    elif damage == 'bad_hash':
        path.parent.rename(root / 'jobs' / ('a' * 16))
    elif damage == 'symlink':
        target = tmp_path / 'private.json'
        path.rename(target)
        symlink_or_skip(path, target)
    elif damage == 'large':
        path.write_text(' ' * (2 * 1024 * 1024 + 1), encoding='utf-8')
    else:
        overrides = {'bad_attempts': dict(attempts=4), 'bad_requests': dict(request_count=-1),
            'too_many_chunks': dict(chunks=[dict(state='completed')] * 9),
            'bad_state': dict(state='api_key-secret')}
        seed_job(root, 1, **overrides[damage])
    before = file_snapshot(tmp_path)
    result = service._passive_recording_progress(service._effective_settings())
    assert result['status'] == 'partial' and not result['counts_complete']
    assert result['issues']
    assert file_snapshot(tmp_path) == before


def test_registered_jobs_and_stopped_samples_are_bounded_and_private(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    root = seed_inventories(service)
    seed_job(root, 1, state='school_waiting', chunks=[dict(state='school_waiting', school_task_id='remote-secret')])
    seed_job(root, 2, state='outcome_unknown', chunks=[dict(state='sending')])
    seed_job(root, 3, state='failed', error='api_key=secret /Users/private/file', body='BODY_SECRET')
    for index in range(4, 11):
        seed_job(root, index)
    before = file_snapshot(tmp_path)
    result = service._passive_recording_progress(service._effective_settings())
    assert result['counts'] == dict(completed=7, failed=1, school_waiting=1, outcome_unknown=1)
    assert result['observed_jobs'] == 10 and result['counts_complete']
    assert len(result['jobs_preview']) == 5
    assert [row['state'] for row in result['jobs_preview'][:3]] == ['outcome_unknown', 'school_waiting', 'failed']
    assert any(row['outcome_unknown'] for row in result['jobs_preview'])
    assert any(row['remote_task_pending'] for row in result['jobs_preview'])
    encoded = json.dumps(result)
    assert len(encoded) < 8000
    for secret in ('remote-secret', 'BODY_SECRET', '/Users/', 'api_key', 'sjtu-video:'):
        assert secret not in encoded
    assert file_snapshot(tmp_path) == before


def test_stopped_sample_selection_is_identical_for_reversed_directory_order(tmp_path, forbid_execution, monkeypatch):
    from pathlib import Path
    service = service_at(tmp_path)
    root = seed_inventories(service)
    seed_job(root, 1, state='school_waiting', chunks=[dict(state='school_waiting', school_task_id='remote-secret')])
    seed_job(root, 2, state='outcome_unknown', chunks=[dict(state='sending')])
    for number in range(3, 6):
        seed_job(root, number, state='queued')
    for number in range(6, 15):
        seed_job(root, number)
    directories = list((root / 'jobs').iterdir())
    # 特意先返回所有已完成任务，暴露旧版取前五条的跨平台错误。
    completed = [path for path in directories if json.loads((path / 'job.json').read_text())['state'] == 'completed']
    pending = [path for path in directories if path not in completed]
    original_iterdir = Path.iterdir
    order = completed + pending
    monkeypatch.setattr(Path, 'iterdir', lambda path: iter(order) if path == root / 'jobs' else original_iterdir(path))
    before = file_snapshot(tmp_path)
    first = service._passive_recording_progress(service._effective_settings())
    order = list(reversed(order))
    second = service._passive_recording_progress(service._effective_settings())
    assert first['counts'] == second['counts'] == dict(completed=9, queued=3, school_waiting=1, outcome_unknown=1)
    assert first['observed_jobs'] == second['observed_jobs'] == 14
    assert first['jobs_preview'] == second['jobs_preview']
    assert [row['state'] for row in first['jobs_preview']] == ['outcome_unknown', 'school_waiting', 'queued', 'queued', 'queued']
    assert [row['ref'] for row in first['jobs_preview'][2:]] == sorted(row['ref'] for row in first['jobs_preview'][2:])
    assert first['jobs_preview'][1]['remote_task_pending']
    assert file_snapshot(tmp_path) == before


def test_existing_worker_samples_prioritize_waiting_tasks_with_fixed_ties(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    completed = [dict(source_id=f'sjtu-video:1:{index}', state='completed', attempts=1)
        for index in range(1, 8)]
    pending = [dict(source_id='sjtu-video:1:8', state='school_waiting', attempts=1, remote_task_id='private-id'),
        dict(source_id='sjtu-video:1:9', state='queued', attempts=1),
        dict(source_id='sjtu-video:1:10', state='outcome_unknown', attempts=1)]
    state = dict(state='running', counts=dict(completed=7, school_waiting=1, queued=1, outcome_unknown=1, total=10),
        jobs_preview=completed + pending)
    service._recording_asr_instance = SimpleNamespace(status=lambda: state)
    first = service._passive_recording_progress(service._effective_settings())
    state['jobs_preview'] = list(reversed(state['jobs_preview']))
    second = service._passive_recording_progress(service._effective_settings())
    assert first['counts'] == second['counts'] == state['counts']
    assert first['jobs_preview'] == second['jobs_preview']
    assert len(first['jobs_preview']) == 5
    assert [row['state'] for row in first['jobs_preview'][:3]] == ['outcome_unknown', 'school_waiting', 'queued']
    assert first['jobs_preview'][1]['remote_task_pending']
    assert 'private-id' not in json.dumps(first)


def test_incomplete_coverage_never_equates_empty_registered_queue_with_no_missing_recordings(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    seed_inventories(service)
    service._recording_asr_coverage = dict(status='partial', total_courses=4, scanned_courses=1,
        missing_sources=2, inaccessible_courses=[dict(course_name='private')])
    result = service._passive_recording_progress(service._effective_settings())
    assert result['status'] == 'partial' and not result['coverage_complete']
    assert result['counts'] == {} and result['counts_complete']
    assert result['observed_jobs'] == 0
    assert '未知' in result['counting_note']
    assert 'private' not in json.dumps(result)


@pytest.mark.parametrize('coverage', [{}, dict(status='complete'), dict(status='complete',
    total_courses=3, scanned_courses=1, missing_sources=0, inaccessible_courses=[])])
def test_unverified_scan_metadata_is_not_complete(tmp_path, forbid_execution, coverage):
    service = service_at(tmp_path)
    seed_inventories(service)
    service._recording_asr_coverage = coverage
    result = service._passive_recording_progress(service._effective_settings())
    assert not result['coverage_complete'] and result['status'] == 'partial'


def test_only_existing_worker_status_is_used_and_scope_is_preserved(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    worker = Mock()
    worker.status.return_value = dict(state='paused', paused=True, consent=True,
        counts=dict(completed=2, total=2, requests=4), jobs_preview=[dict(source_id='sjtu-video:1:2',
            state='completed', attempts=1, chunk_count=2, completed_chunks=2)] * 12)
    service._recording_asr_instance = worker
    result = service._passive_recording_progress(service._effective_settings())
    assert result['source'] == 'existing_worker' and result['counts_complete']
    assert result['scope'] == 'current_term' and result['scope_applied']
    assert result['paused'] and not result['remote_verified']
    assert len(result['jobs_preview']) == 5
    assert worker.method_calls == [('status', (), {})]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('counts', [dict(checkpoint_error=1, total=1), dict(total=-1), dict(secret=1)])
def test_existing_worker_bad_counts_remain_partial(tmp_path, forbid_execution, counts):
    service = service_at(tmp_path)
    service._recording_asr_instance = SimpleNamespace(status=lambda: dict(counts=counts, jobs_preview=[]))
    result = service._passive_recording_progress(service._effective_settings())
    assert result['status'] == 'partial' and not result['counts_complete']
    assert result['issues']


def test_existing_worker_failure_does_not_construct_replacement(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    service._recording_asr_instance = SimpleNamespace(status=Mock(side_effect=RuntimeError('secret')))
    result = service._passive_recording_progress(service._effective_settings())
    assert result['status'] == 'unavailable' and result['counts'] is None
    assert result['issues'] == ['worker_status_unavailable']
    assert 'secret' not in json.dumps(result)


def test_truncation_is_explicit_and_stops_at_fixed_inventory_bound(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    root = seed_inventories(service)
    for index in range(1, 502):
        seed_job(root, index)
    result = service._passive_recording_progress(service._effective_settings())
    assert result['observed_jobs'] == 500
    assert result['counts_complete'] is False and result['status'] == 'partial'
    assert 'job_inventory_truncated' in result['issues']
    assert len(result['jobs_preview']) == 5


def test_progress_metadata_sanitizes_arbitrary_strings_and_large_values(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    seed_inventories(service)
    secret = 'api_key=secret /Users/private'
    service.markdown_sync_progress = lambda: dict(courses=dict(total=5, completed=3, pending=2,
        inventory={'secret_key': 1, 'unregistered': 2, 'truncated': True}, issues=[dict(code=secret, name=secret)]),
        current_term_md=dict(status='idle', total=0), transcripts=dict(total=2, completed=1, pending=1),
        current=dict(status=secret, phase=secret, current_file=secret),
        recoveries=[dict(source_id=secret, status=secret, attempts=-1,
            last_recovery=dict(status=secret, phase=secret, calls=2, max_calls=10,
                updated_at=secret, error=secret))] * 20)
    result = service._knowledge_progress_snapshot()
    assert result['md']['courses']['counts_complete'] is False
    assert result['md']['current_term']['counts_complete'] is False
    assert len(result['md']['recoveries']) == 5
    assert result['md']['recoveries'][0]['last_recovery']['calls'] == 2
    assert 'source_id' not in result['md']['recoveries'][0]
    encoded = json.dumps(result)
    assert len(encoded) < 8000 and secret not in encoded and 'secret_key' not in encoded


@pytest.mark.parametrize('value', [{}, dict(total=True), dict(total=-1), dict(total=None),
    dict(total=2, completed=-1), dict(total=2, inventory=dict(database_total=None)),
    dict(status='idle', total=0)])
def test_invalid_or_unscanned_progress_counts_cannot_be_complete(value):
    result = DashboardService._knowledge_progress_group(value)
    assert result['counts_complete'] is False and result['status'] == 'partial'


def test_completed_scan_and_recovery_checkpoint_preserve_only_progress_fields(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    seed_inventories(service)
    service.markdown_sync_progress = lambda: dict(courses=dict(total=2, completed=1, pending=1),
        current_term_md=dict(status='idle', total=3, completed=2, pending=1,
            scanned_at='2026-12-21T08:30:00+08:00'),
        transcripts=dict(total=4, completed=3, pending=1), current=dict(status='running', phase='waiting_model'),
        recoveries=[dict(source_id='a' * 16, status='failed', attempts=3, auto_paused=True,
            last_recovery=dict(status='paused', phase='page_saved', calls=8, max_calls=10,
                current_page=12, updated_at='2026-12-21T08:31:00+08:00', error='secret'))])
    result = service._knowledge_progress_snapshot()
    assert result['status'] == 'ready'
    assert result['md']['current_term']['counts_complete']
    assert result['md']['current_term']['scanned_at'] == '2026-12-21T08:30:00+08:00'
    checkpoint = result['md']['recoveries'][0]['last_recovery']
    assert checkpoint == dict(status='paused', phase='page_saved', calls=8, max_calls=10,
        current_page=12, updated_at='2026-12-21T08:31:00+08:00')
    assert 'secret' not in json.dumps(result)


def test_standard_prefetch_retains_progress_and_small_budget_reports_truncation(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    root = seed_inventories(service)
    seed_job(root, 1, state='school_waiting')
    registry, _, _ = registry_for(service._knowledge_progress_snapshot)
    result = call_status(registry)
    content, _ = fit_prefetch_result('get_knowledge_status', {}, result, 4000)
    payload = json.loads(content[len(PREFETCH_PREFIX):])['result']
    assert payload['automatic_progress']['asr']['counts']['school_waiting'] == 1
    content, truncated = fit_prefetch_result('get_knowledge_status', {}, result, 300)
    assert truncated
    payload = json.loads(content[len(PREFETCH_PREFIX):])['result']
    assert payload['context_truncated']
    assert 'automatic_progress' not in payload


def test_loop_prefetch_compression_keeps_primary_progress(tmp_path, forbid_execution):
    from sjtu_learning_assistant.agent_runtime import AgentLoop, AgentPreset
    service = service_at(tmp_path)
    root = seed_inventories(service)
    seed_job(root, 1, state='outcome_unknown')
    registry, knowledge, original = registry_for(service._knowledge_progress_snapshot)
    knowledge.compilation_status.return_value = {**original, 'catalog_note': '目录说明' * 3000}
    preset = AgentPreset('progress-test', '进度', '只读', ('get_knowledge_status',), '')
    loop = AgentLoop(SimpleNamespace(), registry, preset)
    messages, runs = loop._prefetch('转换进度怎么样', char_budget=4000)
    assert len(messages) == len(runs) == 1
    payload = json.loads(messages[0]['content'][len(PREFETCH_PREFIX):])['result']
    assert payload['context_truncated']
    assert payload['automatic_progress']['asr']['counts']['outcome_unknown'] == 1
    assert payload['automatic_progress']['asr']['remote_verified'] is False


def test_model_tool_round_receives_passive_progress(tmp_path, forbid_execution):
    from sjtu_learning_assistant.agent_runtime import AgentLoop, AgentPreset
    service = service_at(tmp_path)
    root = seed_inventories(service)
    seed_job(root, 1, state='school_waiting')
    registry, _, _ = registry_for(service._knowledge_progress_snapshot)
    requests = []
    replies = [dict(content='', tool_calls=[dict(id='progress-1', type='function',
        function=dict(name='get_knowledge_status', arguments='{}'))]), dict(content='有一项录播等待校方结果。')]
    def complete(messages, **kwargs):
        requests.append(json.loads(json.dumps(messages)))
        return replies.pop(0)
    preset = AgentPreset('progress-test', '进度', '只读', ('get_knowledge_status',), '')
    result = AgentLoop(SimpleNamespace(chat_completion=complete), registry, preset).run(
        [dict(role='user', content='读一下当前处理情况')], user_text='读一下当前处理情况',
        max_tokens=300, temperature=0)
    assert result.status == 'completed'
    assert len(requests) == 2
    message = next(message for message in requests[1] if message['role'] == 'tool')
    payload = json.loads(message['content'])
    assert payload['automatic_progress']['asr']['counts']['school_waiting'] == 1
    assert payload['wiki']['pending_sources'] == 7


def test_subtitle_source_empty_and_readable_markdown_are_separate_from_asr(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    root = seed_inventories(service)
    seed_job(root, 1, state='school_waiting')
    transcripts = service.local_projects_path.parent / 'transcripts/v1'
    empty_id, ready_id = 'sjtu-video:1:1', 'sjtu-video:1:2'
    for identity in (empty_id, ready_id):
        directory = transcripts / 'videos' / hashlib.sha256(identity.encode()).hexdigest()[:32]
        directory.mkdir()
        if identity == ready_id:
            for name in ('lesson.md', 'original.md'):
                (directory / name).write_text('本地字幕', encoding='utf-8')
            write_json(directory / 'manifest.json', dict(artifacts={
                kind: dict(path=name, sha256=hashlib.sha256('本地字幕'.encode()).hexdigest())
                for kind, name in (('lesson', 'lesson.md'), ('original', 'original.md'))}))
    write_json(transcripts / 'batches/source.json', dict(source_only=True,
        jobs=[dict(source_id=empty_id, status='failed', fetch_error_code='source_empty')]))
    before = file_snapshot(tmp_path)
    registry, _, _ = registry_for(service._knowledge_progress_snapshot)
    execution = registry.execute('get_knowledge_status', {}, ('get_knowledge_status',))
    result = execution.result['automatic_progress']
    subtitle = result['transcripts']
    assert (subtitle['total'], subtitle['completed'], subtitle['unavailable'], subtitle['failed'],
        subtitle['pending'], subtitle['ai_completed']) == (2, 1, 1, 0, 0, 0)
    assert subtitle['kind'] == 'official_subtitle_markdown'
    assert 'unavailable为校方暂无字幕(source_empty)' in subtitle['counting_note']
    assert '不是未完成或ASR失败' in subtitle['counting_note']
    assert result['asr']['kind'] == 'recording_asr_jobs'
    assert result['asr']['counts'] == {'school_waiting': 1}
    trace = execution.result_summary['knowledge_progress']
    assert trace['transcripts']['completed'] == 1
    assert trace['transcripts']['unavailable'] == 1
    assert trace['asr']['counts'] == {'school_waiting': 1}
    assert trace['asr']['remote_verified'] is False
    assert file_snapshot(tmp_path) == before


def test_local_markdown_and_worker_queue_preserve_their_own_denominators(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    seed_inventories(service)
    service.markdown_sync_progress = lambda: dict(
        courses=dict(total=4, completed=3, pending=0, failed=1, ai_completed=2),
        current_term_md=dict(status='idle', scanned_at='2026-12-21T08:30:00+08:00',
            total=7, completed=2, existing=1, pending=3, failed=1),
        transcripts=dict(total=0))
    registry, _, _ = registry_for(service._knowledge_progress_snapshot)
    execution = registry.execute('get_knowledge_status', {}, ('get_knowledge_status',))
    md = execution.result['automatic_progress']['md']
    assert md['courses']['scope'] == 'local_course_files'
    assert md['current_term']['scope'] == 'current_term_worker'
    assert '不能相加' in md['courses']['counting_note']
    assert 'existing为已登记下载或本地已有原件' in md['current_term']['counting_note']
    trace = execution.result_summary['knowledge_progress']['md']
    assert trace['courses']['total'] == 4 and trace['courses']['completed'] == 3
    assert trace['current_term']['total'] == 7 and trace['current_term']['pending'] == 3
    assert trace['current_term']['existing'] == 1


def test_publication_counts_do_not_equate_partial_with_complete():
    from sjtu_learning_assistant.knowledge_wiki import CourseWiki
    wiki = CourseWiki.__new__(CourseWiki)
    groups = [dict(id='a', fingerprint='current', documents=[{}, {}]),
              dict(id='b', fingerprint='current', documents=[{}, {}, {}])]
    wiki._snapshot = lambda catalog, **kwargs: groups
    wiki._state = lambda: dict(courses={'a': dict(fingerprint='current'), 'b': dict(fingerprint='current')})
    wiki._verified_publication = lambda group, record: dict(
        status='completed' if group['id'] == 'a' else 'partial', source_ids=['1', '2'])
    result = wiki.publication_status(([], [], [], False))
    assert (result['published_courses'], result['completed_courses'], result['partial_courses']) == (2, 1, 1)
    assert (result['covered_sources'], result['total_sources'], result['pending_sources']) == (4, 5, 1)
    assert result['kind'] == 'current_source_publication' and result['scope'] == 'current_catalog'
    assert 'published_courses包含partial' in result['counting_note']
    assert '全局计数不能证明某门课完成' in result['counting_note']
    assert '不是编译或转录完成率' in result['counting_note']


def test_compilation_status_explains_catalog_documents_and_queue_scope(tmp_path, forbid_execution):
    from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
    service = service_at(tmp_path)
    seed_inventories(service)
    knowledge = CompiledKnowledge.__new__(CompiledKnowledge)
    knowledge.settings = service._effective_settings
    knowledge.engine = None
    knowledge._catalog = lambda: ([], [], [], False)
    result = knowledge.compilation_status()
    assert '可重叠，不能相加' in result['counting_note']
    assert '不是ASR转录完成数' in result['counting_semantics']['classroom_documents']
    assert 'worker任务队列分母不同' in result['counting_semantics']['current_term_markdown']
    assert '不等于Wiki发布完成' in result['counting_semantics']['course_files']


def test_knowledge_progress_trace_is_bounded_and_does_not_copy_arbitrary_fields():
    private = 'api_key=secret /Users/private/file'
    large = dict(total=10**20, completed=True, failed=-1, pending=2, private=private, issues=[private] * 1000)
    result = dict(catalog_documents=3, classroom_documents=6, current_term_markdown=2,
        counting_note=private, course_files={**large, 'text_ready': 2}, wiki={**large,
        'total_sources': 5, 'covered_sources': 4, 'courses_by_status': dict(completed=1, partial=1, private=private)},
        automatic_progress=dict(md=dict(courses=large, current_term=large, recoveries=[private] * 1000),
            transcripts=large, asr=dict(counts={**large, 'school_waiting': 1}, scope=private,
                coverage_complete=False, remote_verified=False, jobs_preview=[private] * 1000)))
    trace = ReadOnlyToolRegistry._knowledge_status_trace(result)
    assert trace['transcripts'] == dict(pending=2, kind='official_subtitle_markdown', scope='registered_subtitle_sources')
    assert trace['wiki']['courses_by_status'] == dict(completed=1, partial=1)
    assert trace['asr']['counts'] == dict(pending=2, school_waiting=1)
    assert trace['asr']['scope'] == 'unknown'
    encoded = json.dumps(trace, ensure_ascii=False)
    assert len(encoded) < 2500 and private not in encoded
    assert ReadOnlyToolRegistry._knowledge_status_trace(dict(truncated=True, summary=private))['available'] is False
    result['automatic_progress']['asr'].update(scope={}, requested_scope=[])
    malformed = ReadOnlyToolRegistry._knowledge_status_trace(result)['asr']
    assert malformed['scope'] == malformed['requested_scope'] == 'unknown'


def test_observed_9rk_counts_do_not_claim_whole_recording_coverage_or_activity(tmp_path, forbid_execution):
    """实机trace形态：已登记队列自洽，仍未扫描来源且没有前后变化/健康证据。"""
    service = service_at(tmp_path)
    seed_inventories(service)
    service._recording_asr_coverage = dict(status='not_scanned', scanned_courses=0,
        missing_sources=0, inaccessible_courses=[])
    service._recording_asr_instance = SimpleNamespace(status=lambda: dict(state='running',
        counts=dict(total=272, requests=5, completed=4, skipped_source_text=267, school_waiting=1),
        jobs_preview=[dict(source_id='sjtu-video:1:2', state='school_waiting', remote_task_id='private-task')]))
    service.markdown_sync_progress = lambda: dict(
        courses=dict(total=105, completed=104, pending=1, ai_completed=80, ai_failed=7,
            issues=[dict(code='ai_validation')]),
        current_term_md=dict(status='running', total=235, existing=125, completed=104, failed=2, unsupported=4),
        transcripts=dict(total=517, completed=267, unavailable=250, ai_completed=267),
        current=dict(status='running', phase='wiki'))
    registry, knowledge, original = registry_for(service._knowledge_progress_snapshot)
    knowledge.compilation_status.return_value = {**original, 'wiki': dict(total_courses=11,
        published_courses=10, completed_courses=2, partial_courses=8,
        total_sources=475, covered_sources=251, pending_sources=224)}
    before = file_snapshot(tmp_path)
    execution = registry.execute('get_knowledge_status', {}, ('get_knowledge_status',))
    progress = execution.result['automatic_progress']
    assert progress['transcripts']['completed'] == progress['transcripts']['ai_completed'] == 267
    assert progress['transcripts']['unavailable'] == 250
    asr = progress['asr']
    assert asr['counts'] == dict(total=272, requests=5, completed=4, skipped_source_text=267, school_waiting=1)
    assert asr['counts_complete'] is True and asr['coverage_complete'] is False
    assert asr['scope'] == 'current_term' and asr['state'] == 'running'
    assert asr['counts_scope'] == 'registered_jobs_in_scope' and asr['gap_scope'] == 'registered_jobs_only'
    assert asr['total_recordings'] is asr['missing_recordings'] is None
    assert asr['unobserved_sources'] == 'unknown'
    assert '已登记等待项不能称为唯一缺口' in asr['counting_note']
    assert 'skipped_source_text为已有文本而跳过ASR，不计为ASR执行完成' in asr['counting_note']
    assert progress['md']['courses']['counts_complete'] is False
    assert progress['md']['current_term']['counts_complete'] is False
    limits = progress['evidence_limits']
    assert limits['observation'] == 'single_snapshot'
    assert limits['activity_change_verified'] is limits['worker_health_verified'] is False
    trace = execution.result_summary['knowledge_progress']
    assert trace['evidence_limits'] == dict(observation='single_snapshot',
        activity_change_verified=False, worker_health_verified=False)
    assert trace['md']['current'] == dict(kind='worker_phase_snapshot', scope='course_summary_worker', status='running', phase='wiki')
    assert trace['asr']['state'] == 'running' and trace['asr']['remote_verified'] is False
    assert trace['asr']['missing_recordings'] is None and trace['asr']['unobserved_sources'] == 'unknown'
    assert trace['wiki']['pending_sources'] == 224
    assert file_snapshot(tmp_path) == before and 'private-task' not in json.dumps(execution.result)


def test_single_snapshot_cannot_prove_worker_health_even_when_registered_queue_is_complete(tmp_path, forbid_execution):
    service = service_at(tmp_path)
    seed_inventories(service)
    service._recording_asr_instance = SimpleNamespace(status=lambda: dict(state='running',
        counts=dict(total=1, completed=1, requests=1), jobs_preview=[]))
    registry, _, _ = registry_for(service._knowledge_progress_snapshot)
    progress = call_status(registry)['automatic_progress']
    assert progress['asr']['counts_complete'] is True and progress['asr']['coverage_complete'] is True
    assert progress['evidence_limits']['worker_health_verified'] is False
    assert progress['evidence_limits']['activity_change_verified'] is False
    assert progress['asr']['total_recordings'] is progress['asr']['missing_recordings'] is None


def test_status_tool_description_separates_publication_queue_and_single_observation():
    registry, _, _ = registry_for()
    description = registry.definitions(('get_knowledge_status',))[0]['function']['description']
    assert 'pending_sources是待覆盖来源，不是已核卡住' in description
    assert '课件worker的wiki阶段不证明全库Wiki正在构建' in description
    assert '单次快照不能判断基本没动/已推进' in description
    assert 'running不证明健康或没卡死' in description
    assert '每轮状态问题重新读取' in description
