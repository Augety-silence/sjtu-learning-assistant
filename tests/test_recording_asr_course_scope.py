"""ASR discovery maps local course keys to remote recording source identifiers."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy.orm import Session

from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.database import create_database_engine, default_sqlite_url
from sjtu_learning_assistant.desktop_database import bootstrap_sqlite
from sjtu_learning_assistant.models import Course


@pytest.fixture
def discovery(tmp_path):
    engine = create_database_engine(default_sqlite_url(tmp_path / "scope.db"))
    bootstrap_sqlite(engine)
    with Session(engine) as session, session.begin():
        session.add_all([
            Course(id=11, source_id="100501", name="本学期课程", term_name="2026 秋", raw_data={}),
            Course(id=12, source_id="100502", name="历史课程", term_name="2026 春", raw_data={}),
        ])
    # Use the production database and discovery methods without starting background workers.
    service = object.__new__(DashboardService)
    service.engine = engine
    service._effective_settings = lambda: SimpleNamespace(recording_asr_scope="current_term")
    videos = Mock()
    videos.list_course_videos.side_effect = lambda course_id, **kwargs: [
        {"source_id": f"sjtu-video:{course_id}:20", "title": "课堂录播"}
    ]
    service._video_service = lambda: videos
    yield service, videos
    engine.dispose()


def test_current_term_maps_database_ids_to_remote_source_ids(discovery):
    service, videos = discovery
    sources = list(service._recording_asr_sources())
    assert [row["course_id"] for row in sources] == ["100501"]
    assert sources[0]["term_name"] == "2026 秋"
    assert sources[0]["course_name"] == "本学期课程"
    videos.list_course_videos.assert_called_once_with(
        "100501", course_name="本学期课程", limit=10000
    )
    assert service._recording_asr_coverage == {
        "status": "complete", "total_courses": 1, "scanned_courses": 1,
        "inaccessible_courses": [], "missing_sources": 0,
    }


def test_all_unfinished_keeps_historical_courses(discovery):
    service, videos = discovery
    service._effective_settings = lambda: SimpleNamespace(recording_asr_scope="all_unfinished")
    sources = list(service._recording_asr_sources())
    assert {row["course_id"] for row in sources} == {"100501", "100502"}
    assert videos.list_course_videos.call_count == 2
    assert service._recording_asr_coverage["status"] == "complete"
    assert service._recording_asr_coverage["total_courses"] == 2


def test_unknown_term_reports_partial_without_scanning_all(discovery):
    service, videos = discovery
    with Session(service.engine) as session, session.begin():
        for course in session.query(Course):
            course.term_name = None
    assert list(service._recording_asr_sources()) == []
    videos.list_course_videos.assert_not_called()
    assert service._recording_asr_coverage["status"] == "partial"
    assert service._recording_asr_coverage["scope_error"]


def test_inaccessible_current_course_is_partial(discovery):
    service, videos = discovery
    videos.list_course_videos.side_effect = RuntimeError("not accessible")
    assert list(service._recording_asr_sources()) == []
    coverage = service._recording_asr_coverage
    assert coverage["status"] == "partial"
    assert coverage["total_courses"] == 1
    assert coverage["scanned_courses"] == 0
    assert [row["course_id"] for row in coverage["inaccessible_courses"]] == ["100501"]


def test_execution_and_status_scope_use_remote_course_id(discovery):
    service, _ = discovery
    assert service._recording_asr_in_scope({'course_id': '100501'})
    assert not service._recording_asr_in_scope({'course_id': '100502'})
    assert not service._recording_asr_in_scope({'course_id': '11'})
    assert not service._recording_asr_in_scope({})


def test_execution_scope_includes_history_only_when_selected(discovery):
    service, _ = discovery
    service._effective_settings = lambda: SimpleNamespace(recording_asr_scope='all_unfinished')
    assert service._recording_asr_in_scope({'course_id': '100502'})


def test_selected_history_filters_both_discovery_and_execution(discovery):
    from sjtu_learning_assistant.course_scope import term_identity
    service, videos = discovery
    scope = term_identity({}, '2026 春')[0]
    service._effective_settings = lambda: SimpleNamespace(recording_asr_scope=scope)
    assert [row['course_id'] for row in service._recording_asr_sources()] == ['100502']
    assert service._recording_asr_in_scope({'course_id': '100502'})
    assert not service._recording_asr_in_scope({'course_id': '100501'})


def test_scope_snapshot_reads_settings_once_per_status_batch(discovery):
    service, _ = discovery
    service._effective_settings = Mock(return_value=SimpleNamespace(recording_asr_scope="current_term"))
    predicate = service._recording_asr_scope_snapshot()
    assert sum(predicate({"course_id": "100501"}) for _ in range(291)) == 291
    service._effective_settings.assert_called_once_with()
    assert not predicate({"course_id": "100502"})
    service._effective_settings.return_value.recording_asr_scope = "all_unfinished"
    assert service._recording_asr_scope_snapshot()({"course_id": "100502"})
