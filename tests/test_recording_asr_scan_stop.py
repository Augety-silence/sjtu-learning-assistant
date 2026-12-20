"""录播目录发现停止后不再访问后续课程，也不改上传授权。"""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from sjtu_learning_assistant.dashboard_service import DashboardService


@pytest.fixture
def scan_service():
    service = object.__new__(DashboardService)
    service.engine = object()
    service._closed = False
    service._recording_asr_instance = SimpleNamespace(_stop=Event())
    settings = SimpleNamespace(recording_asr_scope='all_unfinished',
        recording_asr_enabled=False, recording_asr_paused=True)
    service._effective_settings = lambda: settings
    service.settings_store = Mock(side_effect=AssertionError('扫描不修改设置'))
    service._subtitle_courses = Mock(return_value=[('1', '课程一'), ('2', '课程二'), ('3', '课程三')])
    video = Mock()
    service._video_service = Mock(return_value=video)
    with patch('sjtu_learning_assistant.dashboard_service.transcript_course_metadata', return_value={}):
        yield service, video, settings


@pytest.mark.parametrize('reason', ('worker_stop', 'service_closed'))
def test_scan_stopped_before_start_preserves_previous_coverage(scan_service, reason):
    service, video, settings = scan_service
    service._recording_asr_coverage = dict(status='partial', total_courses=8, scanned_courses=2,
        inaccessible_courses=[dict(course_id='old-course')], missing_sources=1)
    if reason == 'worker_stop':
        service._recording_asr_instance._stop.set()
    else:
        service._closed = True
    assert list(service._recording_asr_sources()) == []
    coverage = service._recording_asr_coverage
    assert coverage['status'] == 'cancelled' and coverage['cancelled'] is True
    assert coverage['total_courses'] == 8 and coverage['scanned_courses'] == 2
    assert coverage['missing_sources'] == 1 and coverage['inaccessible_courses'][0]['course_id'] == 'old-course'
    service._subtitle_courses.assert_not_called()
    service._video_service.assert_not_called()
    assert not settings.recording_asr_enabled and settings.recording_asr_paused
    service.settings_store.update.assert_not_called()


@pytest.mark.parametrize('response', ('empty', 'failure', 'nonempty'))
def test_stop_during_course_request_never_accesses_next_course(scan_service, response):
    service, video, _ = scan_service
    def fetch(course_id, **kwargs):
        assert course_id == '1'
        service._recording_asr_instance._stop.set()
        if response == 'failure':
            raise RuntimeError('课程无权限或网络失败')
        return [] if response == 'empty' else [dict(source_id='sjtu-video:1:10', title='录播')]
    video.list_course_videos.side_effect = fetch
    assert list(service._recording_asr_sources()) == []
    video.list_course_videos.assert_called_once()
    coverage = service._recording_asr_coverage
    assert coverage['total_courses'] == 3 and coverage['status'] == 'cancelled'
    assert coverage['scanned_courses'] == (0 if response == 'failure' else 1)


def test_stop_after_yield_preserves_record_and_skips_rest_of_course(scan_service):
    service, video, _ = scan_service
    video.list_course_videos.return_value = [dict(source_id='sjtu-video:1:10', title='已发现录播'),
        dict(source_id='sjtu-video:1:11', title='尚未消费录播')]
    sources = service._recording_asr_sources()
    first = next(sources)
    assert first['source_id'] == 'sjtu-video:1:10'
    service._recording_asr_instance._stop.set()
    assert list(sources) == []
    video.list_course_videos.assert_called_once()
    assert service._recording_asr_coverage['scanned_courses'] == 1
    assert service._recording_asr_coverage['status'] == 'cancelled'


def test_consecutive_empty_and_failed_courses_stop_as_soon_as_service_closes(scan_service):
    service, video, _ = scan_service
    def fetch(course_id, **kwargs):
        if course_id == '1':
            return []
        assert course_id == '2'
        service._closed = True
        raise RuntimeError('失败不能导致继续扫描下一个课程')
    video.list_course_videos.side_effect = fetch
    assert list(service._recording_asr_sources()) == []
    assert [call.args[0] for call in video.list_course_videos.call_args_list] == ['1', '2']
    coverage = service._recording_asr_coverage
    assert coverage['total_courses'] == 3 and coverage['scanned_courses'] == 1
    assert coverage['status'] == 'cancelled'
