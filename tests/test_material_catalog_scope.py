"""本地登记目录的只读范围、空文件夹与原件边界。"""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from sjtu_learning_assistant.agent_runtime.tools import AgentToolError, ReadOnlyToolRegistry
from sjtu_learning_assistant.models import Base, Course, CourseFile, CourseFolder, SyncState


NOW = datetime(2026, 12, 21, tzinfo=timezone.utc)
TOOLS = ('list_courses', 'get_material_tree')


@pytest.fixture
def catalog():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        courses = [Course(source_id='current', name='本学期课程', term_name='2026秋', raw_data={'term': {'id': 'new'}}),
                   Course(source_id='historic', name='历史课程', term_name='2025秋', raw_data={'term': {'id': 'old'}}),
                   Course(source_id='legacy', name='旧目录课程', raw_data={})]
        session.add_all(courses)
        session.flush()
        root = CourseFolder(source_id='root', course_id=courses[1].id, name='课程根目录', last_seen_at=NOW)
        session.add(root)
        session.flush()
        folders = [CourseFolder(source_id='lessons', course_id=courses[1].id, name='原始课件', parent_folder_id=root.id, last_seen_at=NOW),
                   CourseFolder(source_id='empty', course_id=courses[1].id, name='旧分类目录', parent_folder_id=root.id, last_seen_at=NOW),
                   CourseFolder(source_id='inactive-dir', course_id=courses[1].id, name='停用目录', is_active=False, last_seen_at=NOW)]
        session.add_all(folders)
        session.flush()
        session.add_all([CourseFile(source_id='history-file', course_id=courses[1].id, folder_id=folders[0].id,
            display_name='lecture.pdf', ai_category='assignments', download_status='pending', last_seen_at=NOW),
            CourseFile(source_id='legacy-file', course_id=courses[2].id, display_name='old-notes.txt', last_seen_at=NOW),
            CourseFile(source_id='inactive-file', course_id=courses[1].id, folder_id=folders[1].id,
                display_name='inactive.pdf', is_active=False, last_seen_at=NOW)])
        session.add(SyncState(source='canvas', resource='courses', cursor=json.dumps({'version': 1, 'course_ids': ['current']})))
    yield engine, ReadOnlyToolRegistry(engine)
    engine.dispose()


def call(registry, name, args=None):
    return registry.execute(name, args or {}, TOOLS)


def test_unscoped_course_list_covers_all_local_terms_even_with_current_marker(catalog):
    _, registry = catalog
    execution = call(registry, 'list_courses')
    result = execution.result
    assert {row['course_id'] for row in result['items']} == {'current', 'historic', 'legacy'}
    assert result['count'] == result['local_course_count'] == 3
    assert result['scope'] == 'registered_local_catalog' and result['remote_verified'] is False
    assert '无学期筛选时覆盖全部本地Course表' in result['counting_note']
    assert execution.result_summary['scope'] == 'registered_local_catalog'


def test_unmatched_course_search_keeps_remote_and_history_unknown(catalog):
    _, registry = catalog
    result = call(registry, 'list_courses', {'query': '未登记课程'}).result
    assert result['items'] == [] and result['count'] == 0 and result['local_course_count'] == 3
    assert result['remote_verified'] is False
    assert '校方及未登记历史课程未核查' in result['counting_note']
    assert '0命中不能证明课程不存在或未同步' in result['counting_note']


def test_courses_expose_supported_term_filter_and_page_cursor(catalog):
    _, registry = catalog
    schema = registry.definitions(TOOLS)[0]['function']['parameters']['properties']
    assert 'term_id' in schema and 'offset' in schema
    first = call(registry, 'list_courses', {'limit': 1}).result
    second = call(registry, 'list_courses', {'limit': 1, 'offset': first['next_offset']}).result
    assert first['count'] == second['count'] == 3 and first['truncated'] is True
    assert first['items'][0]['course_id'] != second['items'][0]['course_id']
    scoped = call(registry, 'list_courses', {'term_id': 'term:old'}).result
    assert [row['course_id'] for row in scoped['items']] == ['historic']
    assert scoped['local_course_count'] == 3 and scoped['next_offset'] is None


def test_empty_registered_directories_survive_without_inventing_file_deletion(catalog):
    _, registry = catalog
    result = call(registry, 'get_material_tree', {'course_id': 'historic'}).result
    assert result['count'] == result['total_files'] == 1
    directories = {row['folder_id']: row for row in result['directories']}
    assert set(directories) == {'root', 'lessons', 'empty'}
    assert directories['empty']['empty_registered'] is True
    assert directories['empty']['registered_subtree_file_count'] == 0
    assert directories['lessons']['registered_file_count'] == 1
    assert directories['root']['registered_file_count'] == 0
    assert directories['root']['registered_subtree_file_count'] == 1
    assert result['remote_verified'] is result['filesystem_scanned'] is False
    assert '不证明原件删除' in result['counting_note']
    assert '未登记历史目录和校方全量未核查' in result['counting_note']


def test_material_items_keep_contract_and_use_source_folders_without_stale_ai_category(catalog):
    _, registry = catalog
    result = call(registry, 'get_material_tree', {'course_id': 'historic'}).result
    item = result['items'][0]
    assert set(item) == {'source_id', 'name', 'course_id', 'category', 'folders', 'size', 'availability'}
    assert item['folders'] == ['2025秋', '历史课程', '原始课件']
    assert item['category'] == 'courseware'  # 原目录规则，不沿用旧 ai_category=assignments。
    assert result['organization'] == 'source_folders'
    legacy = call(registry, 'get_material_tree', {'course_id': 'legacy'}).result
    assert legacy['total_files'] == 1 and legacy['items'][0]['source_id'] == 'legacy-file'


def test_material_scope_isolated_by_course_and_term_and_unknown_scope_stays_local(catalog):
    _, registry = catalog
    scoped = call(registry, 'get_material_tree', {'term_id': 'term:old'}).result
    assert {row['course_id'] for row in scoped['items']} == {'historic'}
    assert {row['course_id'] for row in scoped['directories']} == {'historic'}
    empty = call(registry, 'get_material_tree', {'course_id': 'not-registered'}).result
    assert empty['matched_course_count'] == empty['total_files'] == empty['directory_count'] == 0
    assert empty['remote_verified'] is empty['filesystem_scanned'] is False
    assert empty['scope'] == 'registered_local_catalog'


def test_file_and_directory_pagination_keep_separate_totals(catalog):
    _, registry = catalog
    first = call(registry, 'get_material_tree', {'limit': 1, 'directory_limit': 1}).result
    assert first['total_files'] == 2 and first['count'] == 1 and first['next_offset'] == 1
    assert first['directory_count'] == 3 and first['next_directory_offset'] == 1
    second = call(registry, 'get_material_tree', {'limit': 1, 'offset': 1, 'directory_limit': 1, 'directory_offset': 1}).result
    assert second['items'][0]['source_id'] != first['items'][0]['source_id']
    assert second['directories'][0]['folder_id'] != first['directories'][0]['folder_id']
    assert second['next_offset'] is None and second['next_directory_offset'] == 2


def test_catalog_read_never_scans_moves_or_rewrites_the_original(catalog, tmp_path, monkeypatch):
    engine, registry = catalog
    original = tmp_path / 'AI分类' / '原课件.pdf'
    original.parent.mkdir()
    original.write_bytes(b'original unchanged')
    with Session(engine) as session, session.begin():
        file = session.scalar(select(CourseFile).where(CourseFile.source_id == 'history-file'))
        file.local_path, file.download_status = str(original), 'downloaded'
    before = hashlib.sha256(original.read_bytes()).hexdigest()
    def forbidden(*args, **kwargs):
        raise AssertionError('登记查询不能检查、移动原件或发起网络')
    with monkeypatch.context() as context:
        for name in ('exists', 'stat', 'rename', 'replace', 'unlink', 'iterdir'):
            context.setattr(Path, name, forbidden)
        context.setattr('httpx.Client.__init__', forbidden)
        context.setattr('subprocess.Popen', forbidden)
        result = call(registry, 'get_material_tree', {'course_id': 'historic'}).result
    assert result['items'][0]['availability'] == 'local' and result['filesystem_scanned'] is False
    assert hashlib.sha256(original.read_bytes()).hexdigest() == before
    with Session(engine) as session:
        file = session.scalar(select(CourseFile).where(CourseFile.source_id == 'history-file'))
        assert file.local_path == str(original) and file.ai_category == 'assignments'
        assert file.download_status == 'downloaded'
    assert str(tmp_path) not in json.dumps(result)


def test_manual_view_preserves_selected_folder_without_changing_source_directory_counts(catalog):
    from sjtu_learning_assistant.material_tree import CATEGORY_LABELS
    engine, registry = catalog
    with Session(engine) as session, session.begin():
        file = session.scalar(select(CourseFile).where(CourseFile.source_id == 'history-file'))
        target = session.scalar(select(CourseFolder).where(CourseFolder.source_id == 'empty'))
        file.manual_override, file.manual_category, file.manual_folder_id = True, 'assignments', target.id
    result = call(registry, 'get_material_tree', {'course_id': 'historic'}).result
    assert result['items'][0]['folders'] == ['2025秋', '历史课程', CATEGORY_LABELS['assignments'], '旧分类目录']
    assert result['items'][0]['category'] == 'assignments'
    directories = {row['folder_id']: row for row in result['directories']}
    assert directories['lessons']['registered_file_count'] == 1
    assert directories['empty']['empty_registered'] is True
    assert '目录按来源folder_id另计，手工视图可能不同' in result['counting_note']


def test_directory_metadata_budget_has_real_cursor_and_keeps_original_file_total(catalog):
    engine, registry = catalog
    with Session(engine) as session, session.begin():
        course = session.scalar(select(Course).where(Course.source_id == 'legacy'))
        parent_id = None
        for index in range(40):
            folder = CourseFolder(source_id=f'large-{index}', course_id=course.id,
                name=f'{index:03d}' + '长目录' * 45, parent_folder_id=parent_id, last_seen_at=NOW)
            session.add(folder)
            session.flush()
            parent_id = folder.id
    first = call(registry, 'get_material_tree', {'course_id': 'legacy', 'directory_limit': 50}).result
    assert first['directory_count'] == 40 and first['total_files'] == 1
    assert first['truncated'] is first['directories_truncated'] is True
    assert first['files_truncated'] is False and first['next_offset'] is None
    assert 0 < len(first['directories']) < 40
    cursor = first['next_directory_offset']
    assert cursor == len(first['directories'])
    second = call(registry, 'get_material_tree', {'course_id': 'legacy', 'directory_limit': 50, 'directory_offset': cursor}).result
    assert not {row['folder_id'] for row in first['directories']} & {row['folder_id'] for row in second['directories']}
    assert second['directory_count'] == 40 and second['total_files'] == 1


@pytest.mark.parametrize('args', [{'offset': True}, {'directory_offset': -1}, {'term_id': 'bad'},
    {'directory_limit': 0}, {'offset': 10001}, {'move': True}])
def test_material_scope_rejects_invalid_arguments(catalog, args):
    _, registry = catalog
    with pytest.raises(AgentToolError):
        call(registry, 'get_material_tree', args)
