import unittest
from unittest.mock import Mock

from desktop_app import DesktopBridge
from sjtu_learning_assistant.dashboard_service import DashboardError


class LessonNotesBridgeTests(unittest.TestCase):
    def setUp(self):
        self.bridge = DesktopBridge.__new__(DesktopBridge)
        self.bridge._service = Mock()

    def test_explicit_content_recovery_reaches_service_without_old_pipeline(self):
        payload = dict(source_id="sjtu-video:95040:123", request_id="notes-20261220-001", content_recovery=True)
        self.bridge._transcript_lesson_notes_retry(payload)
        self.bridge._service.transcript_lesson_notes_retry.assert_called_once_with(
            "sjtu-video:95040:123", "notes-20261220-001", content_recovery=True)
        self.bridge._service.transcript_retry.assert_not_called()

    def test_invalid_source_never_reaches_service(self):
        with self.assertRaises(DashboardError):
            self.bridge._transcript_lesson_notes_retry(dict(source_id="https://example.com", request_id="notes-001"))
        self.bridge._service.transcript_lesson_notes_retry.assert_not_called()

    def test_string_is_not_a_boolean_authorization(self):
        with self.assertRaises(DashboardError):
            self.bridge._transcript_lesson_notes_retry(dict(
                source_id="sjtu-video:95040:123", request_id="notes-001", content_recovery="true"))
        self.bridge._service.transcript_lesson_notes_retry.assert_not_called()

    def test_unknown_payload_cannot_grant_new_budget(self):
        with self.assertRaises(DashboardError):
            self.bridge._transcript_lesson_notes_retry(dict(
                source_id="sjtu-video:95040:123", request_id="notes-001", reset_budget=True))
        self.bridge._service.transcript_lesson_notes_retry.assert_not_called()
