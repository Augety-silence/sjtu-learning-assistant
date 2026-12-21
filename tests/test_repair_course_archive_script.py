"""独立归档脚本先预览，保留人工编辑原件和完整回滚备份。"""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from sjtu_learning_assistant.local_settings import LocalSettings
from sjtu_learning_assistant.models import Base, Course, CourseFile, CourseFolder


def test_preview_and_apply_preserve_profile_and_manual_original(tmp_path, monkeypatch):
    database = tmp_path / 'app.sqlite'
    archive = tmp_path / 'archive'
    profile = tmp_path / 'profile'
    profile.mkdir()
    source = archive / '2026-2027 Fall/课程/其他/lecture.txt'
    source.parent.mkdir(parents=True)
    downloaded = b'original downloaded content'
    manual = b'manually edited course content'
    source.write_bytes(manual)
    settings = profile / 'settings.json'
    # 没有内部迁移标记的旧配置；只读预览不能主动改写。
    settings.write_text(json.dumps(LocalSettings(archive_root=str(archive), organize_by_category=True).to_dict()), encoding='utf-8')
    before_settings = settings.read_bytes()
    engine = create_engine('sqlite:///' + str(database))
    Base.metadata.create_all(engine)
    now = datetime(2026, 12, 21, tzinfo=timezone.utc)
    with Session(engine) as session, session.begin():
        course = Course(source_id='course', name='课程', term_name='2026-2027 Fall', raw_data={})
        session.add(course)
        session.flush()
        folder = CourseFolder(source_id='folder', course_id=course.id, name='Week 1',
            is_active=True, last_seen_at=now, raw_data={})
        session.add(folder)
        session.flush()
        session.add(CourseFile(source_id='file', course_id=course.id, folder_id=folder.id,
            filename='lecture.txt', display_name='lecture.txt', size=len(downloaded),
            local_path=str(source), download_status='downloaded', downloaded_size=len(downloaded),
            download_sha256=hashlib.sha256(downloaded).hexdigest(), download_attempts=2,
            is_active=True, last_seen_at=now, raw_data={}))
    script = Path(__file__).resolve().parents[1] / 'scripts/repair_course_archive.py'
    spec = importlib.util.spec_from_file_location('repair_course_archive_test', script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr('httpx.Client', lambda *a, **kw: (_ for _ in ()).throw(AssertionError('不得请求网络')))
    common = ['repair', '--profile', str(profile), '--database', str(database)]
    preview = tmp_path / 'preview'
    monkeypatch.setattr(sys, 'argv', [*common, '--evidence', str(preview)])
    module.main()
    assert json.loads((preview / 'archive-preview.json').read_text(encoding='utf-8'))['needs_organize'] == 1
    assert settings.read_bytes() == before_settings and source.read_bytes() == manual
    output = tmp_path / 'apply'
    monkeypatch.setattr(sys, 'argv', [*common, '--evidence', str(output), '--apply'])
    module.main()
    result = json.loads((output / 'archive-result.json').read_text(encoding='utf-8'))
    assert result['organize']['moved'] == 1 and result['organize']['failed'] == 0
    assert (output / 'backup/app.sqlite').is_file()
    assert (output / 'backup/settings.json').read_bytes() == before_settings
    receipt = json.loads((output / 'backup/original-receipts.json').read_text(encoding='utf-8'))[0]
    assert Path(receipt['backup_path']).read_bytes() == manual
    with Session(engine) as session:
        file = session.scalar(select(CourseFile).where(CourseFile.source_id == 'file'))
        assert Path(file.local_path).read_bytes() == manual
        assert file.download_sha256 == hashlib.sha256(downloaded).hexdigest()
        assert file.download_attempts == 2
    assert settings.read_bytes() == before_settings
    engine.dispose()
