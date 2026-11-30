import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch
import pytest
from office_fixtures import build_pdf
from sjtu_learning_assistant.course_markdown_sync import CourseMarkdownSync
from sjtu_learning_assistant.course_sync_recovery import issue_items
from sjtu_learning_assistant.knowledge_documents import digest
from sjtu_learning_assistant.local_settings import LocalSettings
from sjtu_learning_assistant.document_text import DocumentTextError


def worker(tmp_path):
    source=tmp_path/'archive'; source.mkdir()
    path=build_pdf(source/'课程.pdf', ('Retained local text',))
    target=source/'Knowledge Markdown'; marker=target/'99_System/Course-Sync.json'; marker.parent.mkdir(parents=True)
    state=dict(version=1,source_root=str(source),quota=dict(day='2026-11-30',used=29),items={path.name:dict(status='failed',error='既有恢复预算已用尽',attempts=8,auto_paused=True,diagnostic_checks=3)})
    marker.write_text(json.dumps(state))
    settings=LocalSettings(archive_root=str(source), course_markdown_enabled=False)
    run=Mock()
    job=CourseMarkdownSync(lambda: settings, lambda: [path], run, today=lambda:'2026-11-30')
    job.run_once()
    return job,path,marker,run


def test_selected_local_recovery_preserves_paid_budget_and_reports_unreviewed(tmp_path):
    job,path,marker,run=worker(tmp_path)
    source_id=digest(path.name.encode())[:16]
    job.request_recovery(source_id,'local_text','request-12345')
    job.run_once()
    saved=json.loads(marker.read_text()); item=saved['items'][path.name]
    assert item['status']=='source_only' and item['text_ready'] and item['attempts']==8
    assert item['diagnostic_checks']==3 and saved['quota']['used']==29
    mirror=marker.parents[1]/'Courses'/(path.name+'.md')
    assert 'multimodal_status: unreviewed' in mirror.read_text()
    assert 'Retained local text' in mirror.read_text()
    run.assert_not_called()
    assert job.status()['issue_items'][0]['last_recovery']['status']=='completed'


def test_manual_output_is_not_overwritten_by_selected_import(tmp_path):
    job,path,marker,run=worker(tmp_path)
    mirror=marker.parents[1]/'Courses'/(path.name+'.md'); mirror.parent.mkdir();mirror.write_text('人工资料')
    sid=digest(path.name.encode())[:16]
    job.request_recovery(sid,'import_md','request-12345','新稿')
    job.run_once()
    assert mirror.read_text()=='人工资料'
    assert job.status()['issue_items'][0]['last_recovery']['status']=='failed'
    run.assert_not_called()


def test_invalid_source_and_disabled_ai_retry_do_not_mutate_marker(tmp_path):
    job,path,marker,run=worker(tmp_path); before=marker.read_bytes()
    with pytest.raises(DocumentTextError):job.request_recovery('f'*16,'local_text','request-12345')
    with pytest.raises(DocumentTextError):job.request_recovery(digest(path.name.encode())[:16],'retry','request-12345')
    assert marker.read_bytes()==before


def test_operation_id_is_idempotent_and_names_distinguish_equal_errors(tmp_path):
    job,path,marker,run=worker(tmp_path);sid=digest(path.name.encode())[:16]
    job.request_recovery(sid,'local_text','request-12345');job.run_once()
    assert job.request_recovery(sid,'local_text','request-12345')['status']=='completed'
    assert not job._manual_requests
    items=issue_items({'items':{'a.pdf':{'status':'failed','error':'相同错误'},'b.pdf':{'status':'failed','error':'相同错误'}}})
    assert items[0]['name']!=items[1]['name'] and items[0]['source_id']!=items[1]['source_id']
