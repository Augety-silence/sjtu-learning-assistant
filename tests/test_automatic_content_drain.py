"""The maintenance runner must retain active results before closing clients."""
from types import SimpleNamespace
import threading
from unittest.mock import Mock, patch

from scripts.complete_automatic_content import drain_service, snapshot


def producer():
    return SimpleNamespace(_stop=threading.Event(), _cancel=threading.Event(),
        _wake=threading.Event(), _notes_wake=threading.Event(), _source_wake=threading.Event())


def test_close_waits_for_inflight_http_checkpoint_and_producer_exit(tmp_path):
    worker = producer()
    entered_http, finish_http, closed = threading.Event(), threading.Event(), threading.Event()
    trace = []
    state = {"consent": True, "enabled": False, "paused": True, "requests": 1}
    unchanged = dict(state)
    client = SimpleNamespace(open=True)
    checkpoint = tmp_path / "response.json"

    def active_job():
        entered_http.set()
        assert finish_http.wait(5)
        assert client.open
        checkpoint.write_text('{"response":"retained"}')
        trace.append("checkpoint")
        trace.append("producer_exit")

    worker._thread = threading.Thread(target=active_job, name="arbitrary-HTTP-producer")
    worker.start = Mock(side_effect=AssertionError("Do not enable ASR"))
    worker.resume = Mock(side_effect=AssertionError("Do not resume ASR"))
    worker._thread.start()
    assert entered_http.wait(2)

    def close():
        assert checkpoint.is_file()
        assert not worker._thread.is_alive()
        client.open = False
        trace.append("clients_closed")
        closed.set()

    service = SimpleNamespace(_recording_asr_instance=worker, close=close)
    drain = threading.Thread(target=drain_service, args=(service,))
    drain.start()
    try:
        assert worker._wake.wait(2)
        assert worker._stop.is_set() and worker._cancel.is_set()
        assert not closed.is_set() and client.open
        finish_http.set()
        drain.join(5)
        assert not drain.is_alive()
        assert closed.is_set()
        assert trace == ["checkpoint", "producer_exit", "clients_closed"]
        assert state == unchanged
        worker.start.assert_not_called()
        worker.resume.assert_not_called()
    finally:
        finish_http.set()
        worker._thread.join(5)
        drain.join(5)


def test_all_queues_stop_and_all_transcript_threads_exit_before_close():
    workers = [producer() for _ in range(5)]
    threads = []
    exited = []
    for index, worker in enumerate(workers):
        thread_fields = ("_thread", "_notes_thread", "_source_thread") if index == 3 else ("_thread",)
        for field in thread_fields:
            def job(worker=worker, key=(index, field)):
                assert worker._wake.wait(5)
                assert all(item._stop.is_set() and item._cancel.is_set() for item in workers)
                exited.append(key)
            thread = threading.Thread(target=job, name="ordinary-producer")
            setattr(worker, field, thread)
            threads.append(thread)
            thread.start()
    def close():
        assert len(exited) == 7
        assert all(not thread.is_alive() for thread in threads)
        assert all(item._notes_wake.is_set() and item._source_wake.is_set() for item in workers)
    service = SimpleNamespace(_current_term_md_instance=workers[0], _course_markdown_instance=workers[1],
        _subtitle_sync_instance=workers[2], _transcript_service_instance=workers[3],
        _recording_asr_instance=workers[4], close=Mock(side_effect=close))
    try:
        drain_service(service)
        service.close.assert_called_once_with()
    finally:
        for worker in workers:
            worker._wake.set()
        for thread in threads:
            thread.join(5)


def test_unrelated_thread_with_matching_old_name_is_not_joined():
    unrelated_release = threading.Event()
    unrelated = threading.Thread(target=lambda: unrelated_release.wait(5), name="sjtu-unrelated")
    unrelated.start()
    service = SimpleNamespace(close=Mock())
    finished = threading.Event()
    def run():
        drain_service(service)
        finished.set()
    drain = threading.Thread(target=run)
    drain.start()
    try:
        assert finished.wait(2)
        assert unrelated.is_alive()
        service.close.assert_called_once_with()
    finally:
        unrelated_release.set()
        unrelated.join(5)
        drain.join(5)


def test_unstarted_owned_thread_is_safe_and_does_not_create_services():
    worker = producer()
    worker._thread = threading.Thread(target=lambda: None)
    service = SimpleNamespace(_current_term_md_instance=worker, close=Mock())
    drain_service(service)
    assert worker._stop.is_set()
    service.close.assert_called_once_with()


def test_snapshot_includes_existing_scanner_counts_and_coverage():
    scan = {"state": "disabled", "counts": {"total": 17},
            "coverage": {"status": "partial", "scanned_courses": 2}}
    service = SimpleNamespace(_recording_asr_instance=object(),
        markdown_sync_progress=Mock(return_value={}), _compiled_knowledge_service=Mock(),
        _effective_settings=lambda: SimpleNamespace(recording_asr_enabled=False, recording_asr_paused=True, asr_provider="sjtu"),
        recording_asr_status=Mock(return_value=scan))
    with patch("sjtu_learning_assistant.knowledge_wiki.CourseWiki") as wiki, \
            patch("sjtu_learning_assistant.asr_service.asr_api_key_saved", side_effect=AssertionError("交大来源不读取独立 Key")):
        wiki.return_value.publication_status.return_value = {}
        result = snapshot(service)
    assert result["asr"] == {"enabled": False, "paused": True, "provider": "sjtu", "uses_api_key": False, "scan": scan}
    service.recording_asr_status.assert_called_once_with()


def test_snapshot_does_not_create_or_start_absent_asr_scanner():
    service = SimpleNamespace(markdown_sync_progress=Mock(return_value={}),
        _compiled_knowledge_service=Mock(), _effective_settings=lambda: SimpleNamespace(recording_asr_enabled=False, recording_asr_paused=True, asr_provider="sjtu"),
        recording_asr_status=Mock(side_effect=AssertionError("Do not create scanner")))
    with patch("sjtu_learning_assistant.knowledge_wiki.CourseWiki") as wiki, \
            patch("sjtu_learning_assistant.asr_service.asr_api_key_saved", return_value=False):
        wiki.return_value.publication_status.return_value = {}
        result = snapshot(service)
    assert "scan" not in result["asr"]
    assert not hasattr(service, "_recording_asr_instance")
    service.recording_asr_status.assert_not_called()


def test_snapshot_after_close_reads_retained_checkpoint_without_factory():
    worker = SimpleNamespace(status=Mock(return_value={"state": "closed", "counts": {"total": 17}}))
    coverage = {"status": "complete", "scanned_courses": 4}
    service = SimpleNamespace(_closed=True, _recording_asr_instance=worker,
        _recording_asr_coverage=coverage, markdown_sync_progress=Mock(return_value={}),
        _compiled_knowledge_service=Mock(), _effective_settings=lambda: SimpleNamespace(recording_asr_enabled=False, recording_asr_paused=True, asr_provider="sjtu"),
        recording_asr_status=Mock(side_effect=AssertionError("Dashboard accessor rejects closed service")))
    with patch("sjtu_learning_assistant.knowledge_wiki.CourseWiki") as wiki, \
            patch("sjtu_learning_assistant.asr_service.asr_api_key_saved", return_value=False):
        wiki.return_value.publication_status.return_value = {}
        result = snapshot(service)
    assert result["asr"]["scan"] == {"state": "closed", "counts": {"total": 17}, "coverage": coverage}
    worker.status.assert_called_once_with()
    service.recording_asr_status.assert_not_called()
