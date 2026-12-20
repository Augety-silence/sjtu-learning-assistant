"""通过应用服务盘点并增量补齐资料；批量转录由应用内授权队列持续执行。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def snapshot(service):
    from sjtu_learning_assistant.knowledge_wiki import CourseWiki
    from sjtu_learning_assistant.asr_service import asr_api_key_saved
    result = service.markdown_sync_progress()
    result["wiki"] = CourseWiki(service._compiled_knowledge_service()).publication_status()
    settings = service._effective_settings()
    result["asr"] = dict(enabled=settings.recording_asr_enabled,
                         paused=settings.recording_asr_paused,
                         provider=settings.asr_provider,
                         uses_api_key=settings.asr_provider != "sjtu")
    if settings.asr_provider != "sjtu":
        result["asr"]["key_saved"] = asr_api_key_saved()
    recording = getattr(service, "_recording_asr_instance", None)
    if recording is not None:
        if getattr(service, "_closed", False):
            # Dashboard's public accessor rejects calls after close; the retained
            # worker can still read its local checkpoint without creating clients.
            result["asr"]["scan"] = {**recording.status(),
                "coverage": dict(getattr(service, "_recording_asr_coverage", {}))}
        else:
            result["asr"]["scan"] = service.recording_asr_status()
    return result


def failed_sources(service):
    """仅遍历应用自身清单，不收集课程正文。"""
    from sjtu_learning_assistant.markdown_progress import _json, _safe
    root = Path(service.archive_root)
    marker = root / "Knowledge Markdown/99_System/Course-Sync.json"
    courses = []
    if _safe(root, marker) and marker.is_file():
        state = _json(marker)
        if state.get("version") != 1 or state.get("source_root") != str(root):
            raise ValueError("课件清单范围不匹配，未重试。")
        for relative, item in state.get("items", {}).items():
            if item.get("status") in {"failed", "pending"}:
                courses.append(dict(source_id=hashlib.sha256(relative.encode()).hexdigest()[:16],
                                    name=Path(relative).name))
    transcripts = []
    root = service.local_projects_path.parent / "transcripts/v1"
    videos = root / "videos"
    if _safe(root, videos) and videos.is_dir():
        for directory in videos.iterdir():
            marker = directory / "manifest.json"
            if not _safe(root, marker) or not marker.is_file():
                continue
            state = _json(marker)
            notes = state.get("lesson_notes", {})
            if notes.get("error_code") or notes.get("auto_paused"):
                transcripts.append(dict(source_id=state.get("source", {}).get("source_id"),
                                        name=state.get("video", {}).get("title")))
    return courses, transcripts


def retry_sources(service, courses, transcripts, operation):
    events = []
    for row in courses:
        try:
            result = service.course_markdown_recover(
                row["source_id"], "retry", operation + "-course-" + row["source_id"])
            events.append(dict(kind="course", **row, result=result))
        except Exception as exc:
            events.append(dict(kind="course", **row, error_type=type(exc).__name__))
    for row in transcripts:
        try:
            request = operation + "-notes-" + hashlib.sha256(str(row["source_id"]).encode()).hexdigest()[:16]
            result = service.transcript_lesson_notes_retry(row["source_id"], request, content_recovery=True)
            events.append(dict(kind="lesson_notes", **row, result=result))
        except Exception as exc:
            events.append(dict(kind="lesson_notes", **row, error_type=type(exc).__name__))
    return events


def brief(result):
    return dict(course_md=result["courses"].get("completed"),
                lesson_md=result["transcripts"].get("completed"),
                lesson_ai=result["transcripts"].get("ai_completed"),
                lesson_failed=result["transcripts"].get("ai_failed"),
                wiki_covered=result["wiki"].get("covered_sources"),
                wiki_pending=result["wiki"].get("pending_sources"),
                current=result.get("current"), current_term_md=result.get("current_term_md"))


def drain_service(service):
    """Stop owned producers, retain in-flight results, then release their clients."""
    producers = [getattr(service, name, None) for name in (
        "_current_term_md_instance", "_course_markdown_instance", "_subtitle_sync_instance",
        "_transcript_service_instance", "_recording_asr_instance",
    )]
    producers = [producer for producer in producers if producer is not None]
    threads = []
    for producer in producers:
        for name in ("_thread", "_notes_thread", "_source_thread"):
            thread = getattr(producer, name, None)
            if isinstance(thread, threading.Thread) and thread not in threads:
                threads.append(thread)
    if threading.current_thread() in threads:
        raise RuntimeError("不能从资料生成线程内关闭其客户端。")
    # Signal every queue before waiting on any one of them. These are local
    # lifecycle events; do not call ASR start/resume or alter saved consent.
    for producer in producers:
        for name in ("_stop", "_cancel"):
            event = getattr(producer, name, None)
            if isinstance(event, threading.Event):
                event.set()
    for producer in producers:
        for name in ("_wake", "_notes_wake", "_source_wake"):
            event = getattr(producer, name, None)
            if isinstance(event, threading.Event):
                event.set()
    print(json.dumps(dict(stage="draining", workers=sum(thread.is_alive() for thread in threads)),
                     ensure_ascii=False), flush=True)
    for thread in threads:
        if thread.ident is not None:
            # Producer exit includes HTTP response/checkpoint handling and its
            # owned executor cleanup. A short timeout would close clients early.
            thread.join()
    service.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--retry-lesson-notes", action="store_true")
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--operation", default="automatic-content-20261220")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--shared-support-dir", type=Path)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 7200 or not args.operation or len(args.operation) > 48:
        parser.error("执行时间或操作标识超出范围。")
    if (args.retry_failed or args.retry_lesson_notes) and not args.apply:
        parser.error("重试失败项需要 --apply。")
    if args.shared_support_dir:
        import keyring
        from sjtu_learning_assistant.local_credential_store import LocalCredentialStore
        from sjtu_learning_assistant.unified_keychain import UnifiedKeychain
        from sjtu_learning_assistant.version_bridge import SharedLocalKeyring
        common = args.shared_support_dir
        backend = UnifiedKeychain(LocalCredentialStore(common), lock_path=common / "unified-credentials.lock")
        backend.initialize(interactive=False, migrate_interactively=False)
        keyring.set_keyring(SharedLocalKeyring(backend))
    from sjtu_learning_assistant.database import create_database_engine
    from sjtu_learning_assistant.dashboard_service import DashboardService
    service = DashboardService(create_database_engine())
    report = dict(operation=args.operation, applied=args.apply, events=[], snapshots=[])
    args.output.parent.mkdir(parents=True, exist_ok=True)

    def save():
        from sjtu_learning_assistant.knowledge_compiler import _atomic_write
        _atomic_write(args.output, json.dumps(report, ensure_ascii=False, indent=2))

    try:
        report["before"] = snapshot(service)
        courses, transcripts = failed_sources(service)
        report["failed_sources"] = dict(courses=courses, lesson_notes=transcripts)
        save()
        print(json.dumps(dict(stage="before", **brief(report["before"])), ensure_ascii=False), flush=True)
        if args.apply:
            service.start_current_term_markdown()
            service.start_course_markdown_sync()
            service.start_transcript_markdown_sync()
            report["subtitle_refresh"] = service.subtitle_sync_all()
            if args.retry_failed or args.retry_lesson_notes:
                report["events"] = retry_sources(service, courses if args.retry_failed else [], transcripts, args.operation)
            report["asr_scan"] = service.recording_asr_scan()
            save()
            deadline = time.monotonic() + args.seconds
            while time.monotonic() < deadline:
                result = snapshot(service)
                report["snapshots"].append(brief(result))
                save()
                print(json.dumps(dict(stage="progress", **brief(result)), ensure_ascii=False), flush=True)
                time.sleep(min(20, max(0, deadline - time.monotonic())))
        report["after"] = snapshot(service)
        save()
    finally:
        drain_service(service)
        report["after"] = snapshot(service)
        save()
    print(json.dumps(dict(stage="after", **brief(report["after"])), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
