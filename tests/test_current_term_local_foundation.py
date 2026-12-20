"""已下载资料进入基础 Markdown，原件与人工修改保持完整。"""
from datetime import datetime, timezone
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.current_term_markdown import (
    CurrentTermMarkdown, SOURCE, file_fingerprint, ready_records,
)
from sjtu_learning_assistant.current_term_md_conversion import convert_local
from sjtu_learning_assistant.knowledge_wiki import CourseWiki
from sjtu_learning_assistant.local_settings import LocalSettings
from sjtu_learning_assistant.models import Base, Course, CourseFile, SyncState


@pytest.fixture
def local_setup(tmp_path):
    root = tmp_path / 'archive'
    root.mkdir()
    engine = create_engine('sqlite:///' + str(tmp_path / 'app.db'))
    Base.metadata.create_all(engine)
    settings = LocalSettings(archive_root=str(root), current_term_md_enabled=True)
    stamp = datetime(2026, 12, 20, tzinfo=timezone.utc)
    with Session(engine) as session, session.begin():
        session.add(Course(id=1, source_id='9041', name='课程', term_name='2026-2027 Fall', raw_data={}))
        session.flush()
        session.add(CourseFile(id=1, source_id='material-1', course_id=1, display_name='资料.txt',
            download_status='downloaded', source_updated_at=stamp, last_seen_at=stamp, is_active=True))
    downloader = Mock(side_effect=AssertionError('已有原件不得下载'))

    def make(converter=convert_local):
        return CurrentTermMarkdown(engine, lambda: settings, downloader, converter=converter)

    def register(path):
        with Session(engine) as session, session.begin():
            file = session.get(CourseFile, 1)
            file.local_path = str(path)
            file.display_name = path.name
            file.size = path.stat().st_size

    yield engine, root, settings, downloader, make, register
    engine.dispose()


def stored_job(engine):
    with Session(engine) as session:
        return json.loads(session.scalar(select(SyncState.cursor).where(
            SyncState.source == SOURCE, SyncState.resource != 'scan')))


@pytest.mark.parametrize('suffix', ('.txt', '.md', '.csv', '.json', '.py', '.docx', '.xlsx'))
def test_downloaded_supported_material_becomes_wiki_input_without_touching_original(local_setup, suffix):
    engine, root, settings, downloader, make, register = local_setup
    path = root / ('课程资料' + suffix)
    if suffix in ('.docx', '.xlsx'):
        from office_fixtures import build_docx, build_xlsx
        (build_docx if suffix == '.docx' else build_xlsx)(path)
    else:
        path.write_text('课程资料的完整正文与引用', encoding='utf-8')
    register(path)
    before = file_fingerprint(path)
    converter = Mock(wraps=convert_local)
    worker = make(converter)
    worker._cleanup = Mock(side_effect=AssertionError('已有原件不得清理'))
    assert worker.run_once()['completed'] == 1
    item = stored_job(engine)
    assert item['originally_downloaded'] is True and item['cleaned'] is False
    assert file_fingerprint(path) == before
    assert not item.get('temporary_path')
    downloader.assert_not_called()
    worker._cleanup.assert_not_called()
    records = ready_records(engine, root)
    assert len(records) == 1 and records[0]['course_id'] == '9041'
    knowledge = CompiledKnowledge(lambda: settings, root.parent / 'projects.json', engine=engine)
    groups = CourseWiki(knowledge)._building_snapshot()[0]
    assert len(groups) == 1 and len(groups[0]['ready']) == 1
    assert groups[0]['ready'][0]['provenance'] == 'current-term-foundation'
    assert groups[0]['ready'][0]['input_mode'] == 'raw-unreviewed'
    assert make(converter).run_once()['completed'] == 1
    converter.assert_called_once()
    with Session(engine) as session:
        file = session.get(CourseFile, 1)
        assert file.download_status == 'downloaded' and file.local_path == str(path)


@pytest.mark.parametrize('suffix', ('.pdf', '.pptx', '.xlsm', '.zip'))
def test_existing_course_compiler_and_unsupported_formats_keep_their_behavior(local_setup, suffix):
    _, root, _, downloader, make, register = local_setup
    path = root / ('旧资料' + suffix)
    path.write_bytes(b'preserved source')
    register(path)
    converter = Mock(side_effect=AssertionError('保留原有队列'))
    assert make(converter).run_once()['existing'] == 1
    converter.assert_not_called()
    downloader.assert_not_called()
    assert path.read_bytes() == b'preserved source'


@pytest.mark.parametrize('change', ('source', 'markdown', 'source_path', 'source_version'))
def test_changed_original_or_manual_markdown_stays_preserved_and_not_wiki_ready(local_setup, change):
    engine, root, _, _, make, register = local_setup
    path = root / '原始资料.txt'
    path.write_text('原来的资料正文', encoding='utf-8')
    register(path)
    assert make().run_once()['completed'] == 1
    item = stored_job(engine)
    markdown = root / item['md_path']
    if change == 'source':
        path.write_text('用户改变了原件内容', encoding='utf-8')
    elif change == 'markdown':
        markdown.write_text('用户手动编辑的知识稿', encoding='utf-8')
    elif change == 'source_path':
        with Session(engine) as session, session.begin():
            session.get(CourseFile, 1).local_path = str(root / '已丢失.txt')
    else:
        with Session(engine) as session, session.begin():
            session.get(CourseFile, 1).display_name = '新版本.txt'
    original_bytes, markdown_bytes = path.read_bytes(), markdown.read_bytes()
    assert ready_records(engine, root) == []
    if change != 'source_version':
        converter = Mock(side_effect=AssertionError('不得覆盖人工内容'))
        assert make(converter).run_once()['failed'] == 1
        converter.assert_not_called()
    assert path.read_bytes() == original_bytes and markdown.read_bytes() == markdown_bytes


@pytest.mark.parametrize('kind', ('outside', 'symlink', 'knowledge_output'))
def test_existing_original_path_stays_inside_registered_archive(local_setup, kind):
    engine, root, _, downloader, make, register = local_setup
    protected = root.parent / 'protected.txt'
    protected.write_text('不能操作这份原件', encoding='utf-8')
    if kind == 'outside':
        path = protected
    elif kind == 'symlink':
        path = root / 'link.txt'
        path.symlink_to(protected)
    else:
        path = root / 'Knowledge Markdown' / '不能递归.txt'
        path.parent.mkdir()
        path.write_bytes(protected.read_bytes())
    register(path)
    converter = Mock(side_effect=AssertionError('拒绝不安全来源'))
    assert make(converter).run_once()['failed'] == 1
    converter.assert_not_called()
    downloader.assert_not_called()
    assert protected.read_text(encoding='utf-8') == '不能操作这份原件'
    assert ready_records(engine, root) == []


def test_original_changes_during_conversion_never_publishes_ready_record(local_setup):
    engine, root, _, _, make, register = local_setup
    path = root / '资料.txt'
    path.write_text('转换开始的原文', encoding='utf-8')
    register(path)
    def convert_then_change(*args):
        result = convert_local(*args)
        path.write_text('转换期间用户更新了原文', encoding='utf-8')
        return result
    assert make(convert_then_change).run_once()['failed'] == 1
    assert ready_records(engine, root) == []
    assert path.read_text(encoding='utf-8') == '转换期间用户更新了原文'


def test_relocated_unchanged_original_reuses_existing_markdown(local_setup):
    engine, root, _, _, make, register = local_setup
    path = root / '资料.txt'
    path.write_text('没有变更的原件内容', encoding='utf-8')
    register(path)
    assert make().run_once()['completed'] == 1
    moved = root / '整理后' / path.name
    moved.parent.mkdir()
    path.rename(moved)
    register(moved)
    converter = Mock(side_effect=AssertionError('目录迁移无需重复转换'))
    assert make(converter).run_once()['completed'] == 1
    assert len(ready_records(engine, root)) == 1
    converter.assert_not_called()


def test_restart_after_local_markdown_checkpoint_reuses_conversion(local_setup):
    engine, root, _, downloader, make, register = local_setup
    path = root / '资料.txt'
    path.write_text('重启后复用原件与知识稿', encoding='utf-8')
    register(path)
    worker = make()
    save = worker._save
    def interrupt_after_markdown(root, item):
        save(root, item)
        if item.get('state') == 'md_ready':
            raise InterruptedError()
    worker._save = interrupt_after_markdown
    assert worker.run_once()['pending'] == 1
    assert stored_job(engine)['state'] == 'md_ready'
    converter = Mock(side_effect=AssertionError('复用已完成基础稿'))
    assert make(converter).run_once()['completed'] == 1
    assert len(ready_records(engine, root)) == 1
    assert path.read_text(encoding='utf-8') == '重启后复用原件与知识稿'
    converter.assert_not_called()
    downloader.assert_not_called()


def test_relative_registered_path_and_missing_display_name_use_local_filename(local_setup):
    engine, root, _, _, make, register = local_setup
    path = root / '课程资料.txt'
    path.write_text('相对路径资料正文', encoding='utf-8')
    register(path)
    with Session(engine) as session, session.begin():
        file = session.get(CourseFile, 1)
        file.local_path = path.relative_to(root).as_posix()
        file.display_name = file.filename = ''
    assert make().run_once()['completed'] == 1
    assert len(ready_records(engine, root)) == 1
    assert stored_job(engine)['name'] == path.name
    assert path.read_text(encoding='utf-8') == '相对路径资料正文'
