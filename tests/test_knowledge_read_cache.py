"""知识读取缓存须保持来源核验、目录新鲜度和完整导航。"""
import hashlib
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.knowledge_read_cache import KnowledgeReadCache
from sjtu_learning_assistant.knowledge_wiki import CourseWiki


@pytest.fixture
def windows_stat_semantics(monkeypatch):
    """模拟CPython3.12路径ctime为创建时间、fd ctime为ChangeTime。"""
    from sjtu_learning_assistant import knowledge_read_cache as module
    real_stat, real_fstat = Path.stat, os.fstat
    birthtimes = {}

    def snapshot(info, *, path=False):
        values = {name: getattr(info, name) for name in
                  ('st_mode', 'st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')}
        birth = birthtimes.setdefault((info.st_dev, info.st_ino), info.st_ctime_ns - 100_000_000)
        values['st_birthtime_ns'] = birth
        if path:
            values['st_ctime_ns'] = birth
        return SimpleNamespace(**values)

    def path_stat(path, *args, **kwargs):
        return snapshot(real_stat(path, *args, **kwargs), path=True)

    monkeypatch.setattr(Path, 'stat', path_stat)
    monkeypatch.setattr(module.os, 'fstat', lambda fd: snapshot(real_fstat(fd)))
    monkeypatch.setattr(module.sys, 'platform', 'win32')
    return module


def test_windows_path_and_descriptor_times_allow_verified_catalog(tmp_path, windows_stat_semantics):
    knowledge, _, _ = seed_knowledge(tmp_path)
    groups = CourseWiki(knowledge).snapshot()
    assert len(groups) == 1 and len(groups[0]['ready']) == 1
    result = knowledge.search()
    assert result['issues'] == [] and len(result['items']) == 1
    assert '选择运算' in knowledge.read(result['items'][0]['id'])['text']


@pytest.mark.parametrize('operation', ['read', 'fingerprint'])
def test_windows_change_time_invalidates_equal_size_restored_mtime(
        tmp_path, windows_stat_semantics, operation):
    path = tmp_path / 'course.md'
    path.write_bytes(b'original')
    stamp = path.stat()
    cache = KnowledgeReadCache(stat_change_guard_ns=0)
    perform = getattr(cache, operation)
    old = perform(path, 100)
    assert perform(path, 100) == old
    warm = cache.disk_reads
    time.sleep(0.002)
    path.write_bytes(b'modified')
    os.utime(path, ns=(stamp.st_mtime_ns, stamp.st_mtime_ns))
    expected = b'modified' if operation == 'read' else hashlib.sha256(b'modified').hexdigest()
    value = perform(path, 100)
    assert (value if operation == 'read' else value['sha256']) == expected
    assert cache.disk_reads == warm + 1


@pytest.mark.parametrize('field', ['st_ino', 'st_size', 'st_mtime_ns', 'st_birthtime_ns'])
def test_windows_key_rejects_path_descriptor_identity_change(
        tmp_path, windows_stat_semantics, monkeypatch, field):
    path = tmp_path / 'course.md'
    path.write_bytes(b'original')
    module = windows_stat_semantics
    real_fstat = module.os.fstat

    def changed(fd):
        info = real_fstat(fd)
        setattr(info, field, getattr(info, field) + 1)
        return info

    monkeypatch.setattr(module.os, 'fstat', changed)
    cache = KnowledgeReadCache()
    with pytest.raises(ValueError, match='读取前发生变化'):
        cache.read(path, 100)
    assert cache.disk_reads == 0 and cache.metrics()['cached_files'] == 0


def test_windows_read_rejects_change_time_between_key_and_open(
        tmp_path, windows_stat_semantics, monkeypatch):
    path = tmp_path / 'course.md'
    path.write_bytes(b'original')
    module = windows_stat_semantics
    real_fstat, calls = module.os.fstat, 0

    def changed(fd):
        nonlocal calls
        calls += 1
        info = real_fstat(fd)
        if calls == 2:
            info.st_ctime_ns += 1
        return info

    monkeypatch.setattr(module.os, 'fstat', changed)
    with pytest.raises(ValueError, match='读取前发生变化'):
        KnowledgeReadCache().read(path, 100)


def test_windows_key_rejects_path_replacement_after_open(
        tmp_path, windows_stat_semantics, monkeypatch):
    path = tmp_path / 'course.md'
    path.write_bytes(b'original')
    real_stat, calls = Path.stat, 0

    def replaced(current, *args, **kwargs):
        nonlocal calls
        info = real_stat(current, *args, **kwargs)
        if current == path:
            calls += 1
            if calls == 2:
                info.st_ino += 1
        return info

    monkeypatch.setattr(Path, 'stat', replaced)
    with pytest.raises(ValueError, match='读取前发生变化'):
        KnowledgeReadCache().read(path, 100)


@pytest.mark.parametrize('operation', ['read', 'fingerprint'])
def test_windows_change_time_during_read_is_rejected(
        tmp_path, windows_stat_semantics, monkeypatch, operation):
    path = tmp_path / 'course.md'
    path.write_bytes(b'original')
    module = windows_stat_semantics
    real_fstat, calls = module.os.fstat, 0

    def changed(fd):
        nonlocal calls
        calls += 1
        info = real_fstat(fd)
        if calls == 3:
            info.st_ctime_ns += 1
        return info

    monkeypatch.setattr(module.os, 'fstat', changed)
    with pytest.raises(ValueError, match='期间发生变化'):
        getattr(KnowledgeReadCache(), operation)(path, 100)


def test_same_size_edit_with_restored_mtime_invalidates_bytes_and_digest(tmp_path):
    path = tmp_path / 'course.md'
    path.write_bytes(b'original')
    time.sleep(0.06)
    cache = KnowledgeReadCache()
    stamp = path.stat()
    assert cache.read(path, 100) == b'original'
    original_hash = cache.fingerprint(path, 100)['sha256']
    for _ in range(3):
        assert cache.read(path, 100) == b'original'
        assert cache.fingerprint(path, 100)['sha256'] == original_hash
    assert cache.disk_reads == 1
    path.write_bytes(b'modified')
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert cache.read(path, 100) == b'modified'
    assert cache.fingerprint(path, 100)['sha256'] != original_hash
    assert cache.disk_reads >= 2
    time.sleep(0.06)
    cache.read(path, 100)
    cache.fingerprint(path, 100)
    warm = cache.disk_reads
    assert cache.read(path, 100) == b'modified'
    assert cache.fingerprint(path, 100)['sha256'] != original_hash
    assert cache.disk_reads == warm


def test_atomic_replacement_symlinks_size_limits_and_capacity(tmp_path):
    path = tmp_path / 'course.md'
    path.write_bytes(b'old!')
    time.sleep(0.06)
    cache = KnowledgeReadCache(max_bytes=8, max_entries=2)
    cache.read(path, 100)
    replacement = tmp_path / 'replacement'
    replacement.write_bytes(b'new!')
    replacement.replace(path)
    assert cache.read(path, 100) == b'new!'
    for index in range(4):
        other = tmp_path / str(index)
        other.write_bytes(b'data')
        cache.read(other, 100)
    assert cache.metrics()['cached_bytes'] <= 8
    assert cache.metrics()['cached_files'] <= 2
    with pytest.raises(ValueError):
        cache.read(path, 3)
    link = tmp_path / 'link'
    try:
        link.symlink_to(path)
    except (OSError, NotImplementedError):
        pytest.skip('当前平台不允许符号链接')
    with pytest.raises(ValueError):
        cache.read(link, 100)
    with pytest.raises(ValueError):
        cache.fingerprint(link, 100)


def test_large_collection_cache_does_not_evict_at_old_2048_file_threshold(tmp_path):
    # 实际用户目录含原文、审校页和多批次索引，共超过2048个小文件。
    cache = KnowledgeReadCache(stat_change_guard_ns=0)
    paths = []
    for index in range(2100):
        path = tmp_path / f'{index}.md'
        path.write_bytes(b'course source')
        paths.append(path)
        cache.read(path, 100)
    warm = cache.disk_reads
    for path in paths:
        assert cache.read(path, 100) == b'course source'
    assert cache.disk_reads == warm
    assert cache.metrics()['byte_evictions'] == 0
    assert cache.metrics()['disk_reads_by_type']['markdown'] == 2100


def test_cached_path_replacement_and_lru_eviction_keep_path_index_consistent(tmp_path):
    cache = KnowledgeReadCache(max_entries=2, stat_change_guard_ns=0)
    paths = [tmp_path / str(index) for index in range(3)]
    for path in paths:
        path.write_bytes(b'old')
        cache.read(path, 10)
        cache.fingerprint(path, 10)
    assert cache.metrics()['byte_evictions'] == cache.metrics()['digest_evictions'] == 1
    assert len(cache._byte_paths) == len(cache._digest_paths) == 2
    replacement = tmp_path / 'replacement'
    replacement.write_bytes(b'new')
    replacement.replace(paths[2])
    assert cache.read(paths[2], 10) == b'new'
    assert cache.fingerprint(paths[2], 10)['sha256'] == hashlib.sha256(b'new').hexdigest()
    assert len(cache._byte_paths) == len(cache._digest_paths) == 2


def seed_knowledge(tmp_path, *, count=1, raw=False, metadata=None):
    archive = tmp_path / 'archive'
    marker = archive / 'Knowledge Markdown/99_System/Course-Sync.json'
    marker.parent.mkdir(parents=True)
    items = {}
    for index in range(count):
        relative = f'2026-2027 Fall/数据库/课件/第{index}课.txt'
        original = archive / relative
        original.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(b'original-source')
        source_hash = hashlib.sha256(original.read_bytes()).hexdigest()
        body = '# 数据库\n选择运算按条件过滤行。'
        if raw:
            body = f'---\nconverted_by: local-text\nsource_sha256: {source_hash}\n---\n' + body
        mirror = archive / 'Knowledge Markdown/Courses' / (relative + '.md')
        mirror.parent.mkdir(parents=True, exist_ok=True)
        # 清单哈希对应实际UTF-8字节，避免Windows默认换行翻译为CRLF。
        mirror.write_bytes(body.encode('utf-8'))
        items[relative] = dict(text_ready=True, status='pending' if raw else 'completed',
            contract='course-lecture-v2' if raw else 'course-summary-v1', source_relative=relative,
            source_hash=source_hash, mirror_hash=hashlib.sha256(body.encode()).hexdigest())
    marker.write_text(json.dumps(dict(version=1, source_root=str(archive), items=items)), encoding='utf-8')
    time.sleep(0.06)
    knowledge = CompiledKnowledge(lambda: SimpleNamespace(archive_root=str(archive)),
        tmp_path / 'projects.json', metadata=metadata)
    return knowledge, items, marker


@pytest.mark.parametrize('newline', ['\n', '\r\n'])
def test_raw_source_accepts_exact_disk_hash_and_rejects_other_newline_hash(tmp_path, newline):
    knowledge, items, marker = seed_knowledge(tmp_path, raw=True)
    relative = next(iter(items))
    mirror = Path(knowledge.settings().archive_root) / 'Knowledge Markdown/Courses' / (relative + '.md')
    text = mirror.read_bytes().decode('utf-8')
    raw = text.replace('\n', newline).encode('utf-8')
    mirror.write_bytes(raw)
    state = json.loads(marker.read_text(encoding='utf-8'))
    state['items'][relative]['mirror_hash'] = hashlib.sha256(raw).hexdigest()
    marker.write_text(json.dumps(state), encoding='utf-8')
    wiki = CourseWiki(knowledge)
    assert len(wiki.snapshot()[0]['ready']) == 1
    other_newline = '\r\n' if newline == '\n' else '\n'
    state['items'][relative]['mirror_hash'] = hashlib.sha256(
        text.replace('\n', other_newline).encode('utf-8')).hexdigest()
    marker.write_text(json.dumps(state), encoding='utf-8')
    assert wiki.snapshot()[0]['ready'] == []


def test_warm_reads_avoid_disk_and_new_material_is_visible(tmp_path):
    knowledge, items, marker = seed_knowledge(tmp_path)
    result = knowledge.search()
    identity = result['items'][0]['id']
    knowledge.read(identity)
    warm = knowledge._read_cache.disk_reads
    knowledge.read(identity)
    assert knowledge._read_cache.disk_reads == warm
    assert knowledge.sources()['count'] == 1
    relative = '2026-2027 Fall/数据库/课件/新增.txt'
    archive = Path(knowledge.settings().archive_root)
    (archive / relative).write_text('新原件', encoding='utf-8')
    (archive / 'Knowledge Markdown/Courses' / (relative + '.md')).write_text('新知识', encoding='utf-8')
    state = json.loads(marker.read_text(encoding='utf-8'))
    state['items'][relative] = dict(text_ready=True, status='completed', contract='course-summary-v1')
    marker.write_text(json.dumps(state), encoding='utf-8')
    assert knowledge.sources()['count'] == 2
    assert knowledge.read(identity)['id'] == identity


def test_raw_source_hash_cache_does_not_hide_original_edits(tmp_path):
    knowledge, items, _ = seed_knowledge(tmp_path, raw=True)
    wiki = CourseWiki(knowledge)
    assert len(wiki.snapshot()[0]['ready']) == 1
    warm = knowledge._read_cache.disk_reads
    assert len(wiki.snapshot()[0]['ready']) == 1
    assert knowledge._read_cache.disk_reads == warm
    original = Path(knowledge.settings().archive_root) / next(iter(items))
    old_stat = original.stat()
    original.write_bytes(b'changed!-source')
    os.utime(original, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
    assert wiki.snapshot()[0]['ready'] == []


def test_full_directory_returns_every_published_topic_and_legacy_preview(tmp_path):
    knowledge, _, _ = seed_knowledge(tmp_path)
    def runner(model, system, content):
        data = json.loads(content)
        ids = [row['id'] for row in data['sources']]
        if 'draft' in data:
            return json.dumps(dict(approved=True, covered_documents=ids, issues=[]))
        citation = ' '.join(f'[source:{identity}]' for identity in ids)
        return json.dumps(dict(title='数据库知识地图', overview='课件内容 ' + citation,
            covered_documents=ids, concepts=[dict(name=f'知识点{number}', aliases=[],
                markdown='选择运算的课件说明。 ' + citation, source_ids=ids) for number in range(9)],
            relations=[]), ensure_ascii=False)
    wiki = CourseWiki(knowledge, runner)
    assert wiki.refresh()['built'] == 1
    preview = wiki.browse()['items'][0]
    full = wiki.browse(include_topics='all')['items'][0]
    assert len(preview['topics']) == 6 and preview['more_topics']
    assert len(full['topics']) == full['total_topics'] == 9 and not full['more_topics']
    assert wiki.browse(page_id=full['topics'][-1]['id'])['text']


def test_current_term_scope_without_reliable_term_does_not_include_history(tmp_path):
    knowledge, _, _ = seed_knowledge(tmp_path)
    result = knowledge.wiki(scope='current_term', include_topics='all')
    assert result['items'] == [] and result['scope_status'] == 'unavailable'


def test_metadata_change_updates_folders_and_current_term_scope(tmp_path):
    metadata = {}
    knowledge, items, _ = seed_knowledge(tmp_path, metadata=lambda: metadata)
    relative = next(iter(items))
    metadata[relative] = dict(course_id='11', course_name='数据库', term_id='2026-fall', term_name='2026-2027 Fall')
    # 无数据库时，仍可从真实、可排序的课程学期元数据筛选当前学期。
    assert knowledge.wiki(scope='current_term')['scope_status'] == 'current_term'
    metadata[relative]['course_name'] = '数据库新名称'
    assert knowledge.search()['items'][0]['course_name'] == '数据库新名称'


def test_current_term_filters_historical_course_before_reading_originals(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sjtu_learning_assistant.models import Base, Course
    engine = create_engine('sqlite:///' + str(tmp_path / 'database.sqlite'))
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        session.add_all([Course(id=1, source_id='11', name='数据库', term_name='2026-2027 Fall', raw_data={}),
            Course(id=2, source_id='22', name='历史数据库', term_name='2025-2026 Fall', raw_data={})])
    metadata = {}
    knowledge, items, marker = seed_knowledge(tmp_path, metadata=lambda: metadata)
    knowledge.engine = engine
    current = next(iter(items))
    metadata[current] = dict(course_id='11', course_name='数据库', term_id='current', term_name='2026-2027 Fall')
    historical = '2025-2026 Fall/历史数据库/课件/旧课.txt'
    archive = Path(knowledge.settings().archive_root)
    original = archive / historical
    original.parent.mkdir(parents=True)
    original.write_text('历史原件', encoding='utf-8')
    mirror = archive / 'Knowledge Markdown/Courses' / (historical + '.md')
    mirror.parent.mkdir(parents=True)
    mirror.write_text('历史正文', encoding='utf-8')
    state = json.loads(marker.read_text(encoding='utf-8'))
    state['items'][historical] = dict(text_ready=True, status='completed', contract='course-summary-v1')
    marker.write_text(json.dumps(state), encoding='utf-8')
    metadata[historical] = dict(course_id='22', course_name='历史数据库', term_id='past', term_name='2025-2026 Fall')
    assert knowledge.wiki()['count'] == 2
    original_text = knowledge._text
    knowledge._text = Mock(side_effect=original_text)
    current_term = knowledge.wiki(scope='current_term', include_topics='all')
    assert current_term['count'] == 1 and current_term['items'][0]['course_id'] == '11'
    assert all(call.args[1]['course_id'] == '11' for call in knowledge._text.call_args_list)
    engine.dispose()


def test_internal_hash_folder_is_presented_without_changing_read_identity(tmp_path):
    project = tmp_path / 'project'
    relative = f'Documents/{"a" * 64}/document.md'
    path = project / relative
    path.parent.mkdir(parents=True)
    path.write_text('# 保留资料\n知识正文', encoding='utf-8')
    registry = tmp_path / 'projects.json'
    registry.write_text(json.dumps(dict(version=1, projects=[dict(id='b'*24,
        name='我的资料', target_root=str(project))])), encoding='utf-8')
    knowledge = CompiledKnowledge(lambda: SimpleNamespace(archive_root=str(tmp_path / 'archive')), registry)
    item = knowledge.search()['items'][0]
    assert item['folder'] == '待关联资料'
    assert item['relative_path'] == relative
    assert knowledge.read(item['id'])['text'].startswith('# 保留资料')
    assert knowledge.search(folder='待关联资料', direct_children=True)['count'] == 1


@pytest.mark.parametrize('status,phase,active', [
    ('running', 'idle', False), ('needs_ai', 'waiting_ai', False),
    ('paused', 'local_text', False), ('running', 'ai_summary', True), ('running', 'wiki', True),
])
def test_progress_only_marks_actual_worker_activity(tmp_path, status, phase, active):
    service = DashboardService.__new__(DashboardService)
    service._effective_settings = lambda: SimpleNamespace(course_markdown_enabled=True, archive_root=str(tmp_path))
    service._course_markdown_instance = SimpleNamespace(status=Mock(return_value=dict(
        status=status, phase=phase, completed=0, total=102, current_file=None)))
    assert service.course_markdown_status()['active'] is active
    assert service.course_markdown_status()['progress_semantics'] == 'course_summary_worker'
