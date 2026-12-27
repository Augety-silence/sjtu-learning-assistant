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
    marker.write_text(json.dumps(state), encoding="utf-8", newline="\n")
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
    saved=json.loads(marker.read_text(encoding="utf-8")); item=saved['items'][path.name]
    assert item['status']=='source_only' and item['text_ready'] and item['attempts']==8
    assert item['diagnostic_checks']==3 and saved['quota']['used']==29
    mirror=marker.parents[1]/'Courses'/(path.name+'.md')
    assert 'multimodal_status: unreviewed' in mirror.read_text(encoding="utf-8")
    assert 'Retained local text' in mirror.read_text(encoding="utf-8")
    run.assert_not_called()
    assert job.status()['issue_items'][0]['last_recovery']['status']=='completed'


def test_manual_output_is_not_overwritten_by_selected_import(tmp_path):
    job,path,marker,run=worker(tmp_path)
    mirror=marker.parents[1]/'Courses'/(path.name+'.md'); mirror.parent.mkdir();mirror.write_text('人工资料', encoding="utf-8", newline="\n")
    sid=digest(path.name.encode())[:16]
    job.request_recovery(sid,'import_md','request-12345','新稿')
    job.run_once()
    assert mirror.read_text(encoding="utf-8")=='人工资料'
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


def test_retry_progress_is_visible_while_model_waits_and_error_is_local(tmp_path):
    import threading
    job, path, marker, _ = worker(tmp_path)
    settings = replace(job.settings(), course_markdown_enabled=True, ai_enabled=True, ai_key_saved=True)
    job.settings = lambda: settings
    entered, release = threading.Event(), threading.Event()
    def runner(*args):
        entered.set()
        assert release.wait(5)
        raise DocumentTextError('合成接口错误')
    class Compiler:
        def __init__(self, call, cancel, **kwargs):
            self.call = call
        def compile(self, *args):
            return self.call('synthetic-model', 'synthetic-prompt', 'synthetic-content')
    job.runner = runner
    job.compiler_factory = Compiler
    sid = digest(path.name.encode())[:16]
    job.request_recovery(sid, 'retry', 'progress-request')
    assert job.status()['issue_items'][0]['last_recovery']['phase'] == 'queued'
    thread = threading.Thread(target=job.run_once)
    thread.start()
    try:
        assert entered.wait(5)
        row = job.status()['issue_items'][0]
        progress = row['last_recovery']
        assert row['source_id'] == sid and progress['status'] == 'running'
        assert progress['phase'] == 'waiting_model' and progress['calls'] == 1
        assert progress['model'] == 'synthetic-model' and progress['steps']
    finally:
        release.set()
        thread.join(5)
    progress = job.status()['issue_items'][0]['last_recovery']
    assert progress['status'] == 'source_only' and '合成接口错误' in progress['error']
    assert progress['outcome'] == '已保留可阅读正文；AI总结及视觉复核未完成。'


def test_completed_recovery_remains_visible_for_verification():
    row = {'status': 'completed', 'last_recovery': {'action': 'retry', 'status': 'completed'}}
    assert issue_items({'items': {'done.pdf': row}})[0]['last_recovery']['status'] == 'completed'


def test_manual_retry_changes_strategy_and_persists_text_fallback(tmp_path):
    job, path, marker, _ = worker(tmp_path)
    settings = replace(job.settings(), course_markdown_enabled=True, ai_enabled=True, ai_key_saved=True)
    job.settings = lambda: settings
    sid = digest(path.name.encode())[:16]
    job.request_recovery(sid, 'retry', 'strategy-request')
    from sjtu_learning_assistant.knowledge_documents import DocumentCompiler
    captured = {}
    def fail_compile(compiler, *args):
        captured.update(content_recovery=compiler.content_recovery, auto_recovery=compiler.auto_recovery,
                        text_first=compiler.text_first, max_calls=compiler.max_calls)
        raise DocumentTextError('合成内容结构校验失败')
    with patch.object(DocumentCompiler, 'compile', fail_compile):
        job.run_once()
    assert captured == dict(content_recovery=True, auto_recovery=True, text_first=True, max_calls=10)
    saved = json.loads(marker.read_text(encoding="utf-8"))['items'][path.name]
    assert saved['status']=='source_only' and saved['attempts']==9
    recovery = saved['last_recovery']
    assert recovery['status']=='source_only' and '正文优先' in recovery['strategy']
    assert '合成内容结构校验失败' in recovery['fallback_reason']
    assert any(step['phase']=='local_text_fallback' for step in recovery['steps'])
    # 重启读取同一持久化进度，保留源文件与累计预算。
    paused = replace(settings, course_markdown_enabled=False)
    restored = CourseMarkdownSync(lambda: paused, lambda:[path], Mock())
    restored.run_once()
    assert restored.status()['issue_items'][0]['last_recovery']==recovery
    assert 'Retained local text' in (marker.parents[1]/'Courses'/(path.name+'.md')).read_text(encoding="utf-8")


def test_recovery_filter_respects_budget_and_prior_requests():
    base = dict(status="failed", text_ready=True, error="AI 请求超时", attempts=2,
                diagnosis={"code": "request_outcome_unknown"})
    items = {str(n): {**base, **changes} for n, changes in enumerate([
        {}, {"attempts": 8}, {"last_recovery": {"status": "paused"}}, {"text_ready": False},
        {"diagnosis": {"code": "requires_authorized_segmented_repair"}}, {"local_only": True},
    ])}
    assert [r["name"] for r in issue_items({"items": items}) if r["retryable"]] == ["0"]


def test_excessive_emf_ratio_keeps_xml_only_and_blocks_visual_compiler(tmp_path):
    import zipfile
    from office_fixtures import build_pptx
    from sjtu_learning_assistant.document_text import extract_document, _pptx
    from sjtu_learning_assistant.media_features import PptxTextArchive, UnsafeArchiveError
    source = tmp_path / "archive"
    source.mkdir()
    path = source / "课程.pptx"
    build_pptx(path)
    member = "ppt/media/image19.emf"
    bomb = b"a" * (1024**2 + 1)
    with zipfile.ZipFile(path, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, bomb)
    with pytest.raises(DocumentTextError, match="压缩比"):
        extract_document(path, path.name)
    with PptxTextArchive(path) as archive, pytest.raises(UnsafeArchiveError):
        archive.open(member)
    settings = LocalSettings(archive_root=str(source), course_markdown_enabled=True)
    run = Mock()
    job = CourseMarkdownSync(lambda: settings, lambda: [path], run)
    job.run_once()
    target = source / "Knowledge Markdown"
    item = json.loads((target / "99_System/Course-Sync.json").read_text())["items"][path.name]
    assert item["status"] == "source_only" and item["contract"] == "course-lecture-v2"
    assert "弹性" in (target / "Courses" / (path.name + ".md")).read_text()
    run.assert_not_called()
    with zipfile.ZipFile(path, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("ppt/slides/slide888.xml", bomb)
    with pytest.raises(DocumentTextError, match="压缩比"):
        _pptx(path, 6000000, text_only=True)
