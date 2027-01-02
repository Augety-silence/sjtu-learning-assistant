#!/usr/bin/env python3
"""Portless pywebview desktop entry, allowlisted bridge, and in-app scheduler."""

from __future__ import annotations

from sjtu_learning_assistant.campus_web import CampusWebError, CampusWebService
from sjtu_learning_assistant.native_calendar import NativeCalendarError, native_calendar_service
from sjtu_learning_assistant.calendar_export import CalendarExportError, save_calendar_ics

import hashlib
import copy
import json
import logging
import logging.handlers
import os
import queue as thread_queue
import secrets
import signal
import stat
import subprocess
import sys
import time

LOGGER = logging.getLogger(__name__)

def _configure_keyring_backend(platform_name: str | None = None) -> None:
    selected_platform = platform_name or sys.platform
    if selected_platform == "darwin":
        os.environ.setdefault(
            "PYTHON_KEYRING_BACKEND", "keyring.backends.macOS.Keyring"
        )
    elif selected_platform == "win32":
        os.environ.setdefault(
            "PYTHON_KEYRING_BACKEND", "keyring.backends.Windows.WinVaultKeyring"
        )


_configure_keyring_backend()

import re
import threading
from datetime import datetime
from math import isfinite
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import unquote, urlparse

from sqlalchemy.exc import SQLAlchemyError

from sjtu_learning_assistant.archive_service import ArchiveError
from sjtu_learning_assistant.academic_features import AcademicFeatureError
from sjtu_learning_assistant.assignment_service import AssignmentServiceError
from sjtu_learning_assistant.backup_service import BackupError, BackupManager
from sjtu_learning_assistant.cloud_archive_service import CloudArchiveError
from sjtu_learning_assistant.restore_service import RestoreError
from sjtu_learning_assistant.canvas_client import CanvasError
from sjtu_learning_assistant.cloud_storage import (
    CloudStorageError,
    delete_user_token,
    save_user_token,
)
from sjtu_learning_assistant.cloud_drive_service import (
    CloudDriveService,
    TransferCancelled,
    cloud_error_code,
    iter_folder_files,
    safe_local_filename,
    unique_local_path,
)
from sjtu_learning_assistant.local_settings import LocalSettings, SettingsError
from sjtu_learning_assistant.media_features import MediaFeatureError
from sjtu_learning_assistant.desktop_validation import (
    _require_payload,
    _empty_payload,
    _only_keys,
    _bounded_id,
    _validated_local_attachment_path,
    _preset_id,
    _source_id,
    _target_node_id,
    _message_kind,
    _source_ids,
    _transcript_id,
    _artifact_id,
    _v2_artifact_id,
    _positive_id,
    _bounded_text,
    _safe_http_url,
    _remote_path,
    _remote_segments,
    _drive_entries,
    _transfer_id,
)
from sjtu_learning_assistant.video_service import parse_remote_source_id, SJTUVideoError
from sjtu_learning_assistant.update_service import UpdateServiceError
from sjtu_learning_assistant.timetable import TimetableError, TimetableService
from sjtu_learning_assistant.jaccount import JAccountError, JAccountService
from sjtu_learning_assistant.campus_sso import CampusSSOError, CampusSSOService
from sjtu_learning_assistant.mail_sync import MailCheckError
from sjtu_learning_assistant.jaccount_content import JAccountContent
from sjtu_learning_assistant.dashboard_service import (
    DashboardError,
    DashboardService,
    _desktop_open_command,
)
from sjtu_learning_assistant.database import (
    APP_SUPPORT_DIR,
    DatabaseConfigError,
    create_database_engine,
    database_recovery_result,
)
from sjtu_learning_assistant.desktop_database import (
    DesktopDatabaseError,
    initialize_desktop_database,
)
from sjtu_learning_assistant.desktop_instance import DesktopInstance, DesktopInstanceError, restore_window
from sjtu_learning_assistant.diagnostic_bundle import (
    DiagnosticBundleError,
    DiagnosticBundleService,
    default_bundle_filename,
    sanitize_text,
)
from sjtu_learning_assistant.notifications import (
    NotificationError,
    default_notification_sender,
)
from sjtu_learning_assistant.repository import MAIL_ATTACHMENTS_ROOT
from sjtu_learning_assistant.desktop_learning_service import (
    DesktopLearningService,
    LearningServiceError,
)

from sjtu_learning_assistant.frontend_startup import (
    BOOTSTRAP_HTML,
    FrontendResourceError,
    WindowsFrontendLoader,
)
from sjtu_learning_assistant.windows_window_lifecycle import WindowsWindowLifecycle

PROJECT_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
STATIC_INDEX = PROJECT_ROOT / "dashboard-web" / "dist" / "index.html"
SYNC_INTERVAL_SECONDS = 15 * 60


def _static_index_url() -> str:
    """Return a content-addressed URL so WebView never reuses an old UI bundle."""
    uri = STATIC_INDEX.as_uri()
    try:
        fingerprint = hashlib.sha256(STATIC_INDEX.read_bytes()).hexdigest()[:16]
    except (AttributeError, OSError):
        return uri
    return f"{uri}?build={fingerprint}"


_DESKTOP_LOGGING_CONFIGURED = False


class _SafeDesktopFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        # 清洗最终字符串，包含参数及 traceback；不修改其他 handler 共享的 LogRecord。
        return sanitize_text(super().format(copy.copy(record)))


class _PrivateDesktopLogHandler(logging.handlers.RotatingFileHandler):
    def _open(self):
        descriptor = os.open(
            self.baseFilename,
            os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0),
            0o600,
        )
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise OSError("日志目标不是普通文件")
            if hasattr(os, "fchmod"):
                os.fchmod(descriptor, 0o600)
            return os.fdopen(descriptor, "a", encoding="utf-8")
        except BaseException:
            os.close(descriptor)
            raise

    def handleError(self, record: logging.LogRecord) -> None:
        # 日志不可用不能影响操作，也不能由 logging 的 stderr fallback 输出原始参数。
        pass


def _configure_desktop_logging() -> None:
    """Persist warnings/errors so windowed builds stay diagnosable without a console.

    PyInstaller windowed builds set stderr to None; without a file handler the
    LOGGER.warning/exception calls in this module (and in the services) are
    silently dropped, leaving users and support staff with no root cause.
    """
    global _DESKTOP_LOGGING_CONFIGURED
    if _DESKTOP_LOGGING_CONFIGURED:
        return
    # Only attach the file sink in packaged runs (or an explicitly redirected
    # profile); dev and unit-test runs keep the default stderr behaviour and
    # must not create log directories in the developer's home folder.
    if not getattr(sys, "frozen", False) and not os.environ.get("SJTU_APP_SUPPORT_DIR"):
        return
    try:
        log_dir = APP_SUPPORT_DIR / "logs"
        log_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if log_dir.is_symlink():
            return
        if os.name != "nt":
            log_dir.chmod(0o700)
        handler = _PrivateDesktopLogHandler(
            log_dir / "desktop.log",
            mode="a",
            maxBytes=512 * 1024,
            backupCount=3,
            encoding="utf-8",
            delay=True,
        )
    except OSError:
        # A read-only profile or missing permissions must not block startup;
        # stderr output still works in dev and console builds.
        return
    handler.setLevel(logging.WARNING)
    handler.setFormatter(
        _SafeDesktopFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root = logging.getLogger()
    root.addHandler(handler)
    _DESKTOP_LOGGING_CONFIGURED = True

_SENSITIVE_PATTERNS = (
    re.compile(r"\w+://[^\s/:]+:[^\s]+@[^\s]+"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9_.~+/=-]+"),
    re.compile(r"(?i)(?:token|password|secret|database_url)\s*[=:]\s*[^\s,;]+"),
    re.compile(r"/Users/[^\s'\"]+"),
    re.compile(r"(?i)\b[A-Z]:[\\/]+Users[\\/]+[^\s'\"]+"),
)


def safe_message(value: object) -> str:
    """Return a bounded user-facing error without secrets or local paths."""
    text = str(value)
    for pattern in _SENSITIVE_PATTERNS:
        text = pattern.sub("[已隐藏]", text)
    text = sanitize_text(" ".join(text.split()), limit=800)
    bounded = text[:400]
    marker = "[已隐藏]"
    marker_position = text.find(marker)
    if 0 <= marker_position < 400 and marker not in bounded:
        bounded = bounded[: 400 - len(marker)] + marker
    return bounded or "操作失败，请稍后重试。"


DRIVE_MAX_PENDING_UPLOADS = 2000


from sjtu_learning_assistant.mail_send import MailSendError
from sjtu_learning_assistant.credential_store import mail_password_saved


_BRIDGE_LOCK_BOOTSTRAP = threading.RLock()


class DesktopBridge:
    """Single pywebview API surface; actions are explicit and allowlisted."""

    def _service_lock(self) -> threading.RLock:
        lock = getattr(self, "_service_init_lock", None)
        if lock is None:
            with _BRIDGE_LOCK_BOOTSTRAP:
                lock = getattr(self, "_service_init_lock", None)
                if lock is None:
                    lock = threading.RLock()
                    self._service_init_lock = lock
        return lock

    def __init__(
        self,
        service: DashboardService,
        learning_service: DesktopLearningService | None = None,
        *,
        file_picker: Callable[[], str | None] | None = None,
        ics_file_picker: Callable[[], str | None] | None = None,
        save_file_picker: Callable[[str], str | None] | None = None,
        multi_file_picker: Callable[[], list[str] | None] | None = None,
        folder_picker: Callable[[], str | None] | None = None,
        drive_service: CloudDriveService | None = None,
        command_runner: Callable[..., Any] | None = None,
        backup_manager: BackupManager | None = None,
        diagnostic_bundle: DiagnosticBundleService | None = None,
        timetable_service: TimetableService | None = None,
        jaccount_service: JAccountService | None = None,
        sync_scheduler: DesktopScheduler | None = None,
    ) -> None:
        self._service = service
        self._service_init_lock = threading.RLock()
        self._facilities_reader = None
        self._shuiyuan_reader = None
        self._market_setup = None
        self._campus_browser: CampusWebService | None = None
        self._campus_browser_lock = threading.Lock()
        self._facilities_monitor_lock = threading.RLock()
        self._onboarding_lock = threading.Lock()
        self._onboarding_checker = None
        self._onboarding_runtime = None
        self._learning_service = learning_service
        self._file_picker = file_picker
        self._ics_file_picker = ics_file_picker
        self._save_file_picker = save_file_picker
        self._backup_manager = backup_manager
        self._diagnostic_bundle = diagnostic_bundle
        self._sync_scheduler = sync_scheduler
        self._timetable = timetable_service
        self._jaccount = jaccount_service
        self._jaccount_content = None
        self._campus_sso = None
        self._picked_files: set[str] = set()
        self._multi_file_picker = multi_file_picker
        self._folder_picker = folder_picker
        self._drive_service = drive_service
        self._drive_lock = threading.Lock()
        # Opaque, single-use renderer capabilities -> (absolute local path, size).
        # Never expose the local path itself to the web view.
        self._drive_uploads: dict[str, tuple[str, int, int, int]] = {}
        self._drive_uploads_in_progress: set[str] = set()
        self._drive_downloads: dict[str, str] = {}
        self._drive_pending_downloads: dict[str, tuple[Any, tuple[str, ...], float]] = {}
        self._command_runner = command_runner or subprocess.run
        self._handlers: dict[str, Callable[[Mapping[str, Any]], Any]] = {
            'onboarding_status': lambda payload: self._onboarding('status', payload),
            'onboarding_verify': lambda payload: self._onboarding('verify', payload),
            'speech_provider_status': lambda payload: self._speech_provider_status(payload),
            'school_model_status': lambda payload: self._school_model_api('status', payload),
            'school_model_check': lambda payload: self._school_model_api('check', payload),
            'school_model_import': lambda payload: self._school_model_api('import', payload),
            **{f"shuiyuan_{op}": (lambda payload, operation=op: self._shuiyuan(operation, payload)) for op in ("status", "list", "search", "read")},
            "canvas_web_connect": lambda payload: self._campus_web("canvas_connect", payload),
            "campus_facilities_query": self._campus_facilities_query,
            **{f"campus_monitor_{op}": (lambda payload, operation=op: self._campus_monitor(operation, payload)) for op in ("list", "save", "control", "check", "ack")},
            "campus_web_status": lambda payload: self._campus_web("status", payload),
            "campus_web_open": lambda payload: self._campus_web("open", payload),
            "campus_web_activate": lambda payload: self._campus_web("activate", payload),
            "campus_web_close_context": lambda payload: self._campus_web("close_context", payload),
            "campus_web_present": lambda payload: self._campus_web("present", payload),
            "campus_web_clear": lambda payload: self._campus_web("clear", payload),
            "campus_web_mount": lambda payload: self._campus_web("mount", payload),
            "campus_web_navigate": lambda payload: self._campus_web("navigate", payload),
            "campus_web_access": lambda payload: self._campus_web("access", payload),
            "campus_web_ack_tabs": lambda payload: self._campus_web("ack_tabs", payload),
            "personal_calendar_export_ics": self._personal_calendar_export_ics,
            **{f"native_calendar_{op}": (lambda payload, operation=op: native_calendar_service().call(operation, dict(payload))) for op in ("status", "connect", "disconnect", "calendars", "events", "get", "save", "delete")},
            "sync_automation_status": lambda payload: self._without_payload(payload, self._sync_automation_status),
            "health": lambda payload: self._without_payload(
                payload, service.health
            ),
            "overview": lambda payload: self._without_payload(
                payload, service.overview
            ),
            "deadlines": self._deadlines,
            "messages": self._messages,
            "message_archive": self._message_archive,
            "message_reference": self._message_reference,
            "message_detail": self._message_detail,
            "message_resource": self._message_resource,
            "mail_attachment_open": self._mail_attachment_open,
            "mail_attachment_reveal": self._mail_attachment_reveal,
            "message_mark_read": self._message_mark_read,
            "mail_send_status": self._mail_send_status,
            "mail_prepare": self._mail_prepare,
            "mail_send": self._mail_send,
            "mail_attachment_pick": self._mail_attachment_pick,
            "mail_attachment_upload": self._mail_attachment_upload,
            "mail_attachment_remove": self._mail_attachment_remove,
            "material_tree": lambda payload: self._course_scope_call(payload, "material_tree"),
            "course_catalog": lambda payload: self._course_scope_call(payload, "course_catalog"),
            "course_history_start": lambda payload: self._course_scope_call(payload, "course_history_start"),
            "course_history_status": lambda payload: self._without_payload(payload, service.course_history_status),
            "sync_status": lambda payload: self._without_payload(
                payload, service.sync_status
            ),
            "sync_trigger": lambda payload: self._without_payload(
                payload, service.trigger_sync
            ),
            "material_download": lambda payload: service.download_material(_source_id(payload)),
            "material_download_bundle": self._material_download_bundle,
            "material_move": self._material_move,
            "material_restore_auto": self._material_restore_auto,
            "material_open": lambda payload: service.open_material(_source_id(payload)),
            "material_preview": lambda payload: service.material_preview(_source_id(payload)),
            "material_reveal": lambda payload: service.reveal_material(_source_id(payload)),
            "settings_status": self._settings_status,
            "user_memory_preview": lambda payload: self._user_memory_call(payload, 'preview'),
            "user_memory_status": lambda payload: self._user_memory_call(payload, 'status'),
            "user_memory_update": lambda payload: self._user_memory_call(payload, 'update'),
            "user_memory_delete": lambda payload: self._user_memory_call(payload, 'delete'),
            "user_memory_clear": lambda payload: self._user_memory_call(payload, 'clear'),
            "user_memory_enabled": lambda payload: self._user_memory_call(payload, 'enabled'),
            "settings_keychain_authorize": self._settings_keychain_authorize,
            "settings_update": self._settings_update,
            "settings_ai_import": self._settings_ai_import,
            "settings_ai_test": self._settings_ai_test,
            "speech_input": self._speech_input,
            "settings_asr_transcribe": self._settings_asr_transcribe,
            "storage_status": lambda payload: self._without_payload(payload, service.storage_status),
            "storage_cleanup": lambda payload: self._without_payload(payload, lambda: service.storage_status(clean=True)),
            "recording_asr_status": lambda payload: self._without_payload(payload, service.recording_asr_status),
            "recording_asr_jobs": self._recording_asr_jobs,
            "recording_asr_scan": self._recording_asr_scan,
            "recording_asr_start": self._recording_asr_start,
            "recording_asr_pause": lambda payload: self._without_payload(payload, service.recording_asr_pause),
            "recording_asr_resume": self._recording_asr_resume,
            "recording_asr_retry": self._recording_asr_retry,
            "settings_credential_save": self._settings_credential_save,
            "settings_credential_delete": self._settings_credential_delete,
            "debug_bundle_export": self._debug_bundle_export,
            "ai_chat": self._ai_chat,
            "ai_presets": self._ai_presets,
            "ai_chat_sessions": self._ai_chat_sessions,
            "ai_chat_session": self._ai_chat_session,
            "ai_chat_new": self._ai_chat_new,
            "ai_chat_send": self._ai_chat_send,
            "ai_chat_stream_start": self._ai_chat_stream_start,
            "ai_chat_steer": self._ai_chat_steer,
            "ai_task_status": self._ai_task_status,
            "ai_task_cancel": self._ai_task_cancel,
            "ai_usage_summary": self._ai_usage_summary,
            "provider_usage_summary": self._provider_usage_summary,
            "ai_chat_delete": self._ai_chat_delete,
            "ai_attachment_list": self._ai_attachment_list,
            "knowledge_compiler_pick_folder": self._knowledge_compiler_pick_folder,
            "knowledge_compiler_inspect": self._knowledge_compiler_inspect,
            "knowledge_compiler_start": self._knowledge_compiler_start,
            "knowledge_compiler_status": self._knowledge_compiler_status,
            "knowledge_compiler_cancel": self._knowledge_compiler_cancel,
            "course_markdown_recover": self._course_markdown_recover,
            "course_markdown_status": lambda payload: self._without_payload(payload, service.course_markdown_status),
            "markdown_sync_progress": lambda payload: self._without_payload(payload, service.markdown_sync_progress),
            "compilation_diagnostics": lambda payload: self._without_payload(payload, service.compilation_diagnostics),
            "compiled_knowledge_sources": lambda payload: self._without_payload(payload, service.compiled_knowledge_sources),
            "compiled_knowledge_search": lambda payload: self._compiled_knowledge_call(payload, "search"),
            "compiled_knowledge_read": lambda payload: self._compiled_knowledge_call(payload, "read"),
            "compiled_knowledge_open": lambda payload: self._compiled_knowledge_call(payload, "open"),
            "compiled_knowledge_wiki": lambda payload: self._compiled_knowledge_call(payload, "wiki"),
            "knowledge_cloud_backup_status": self._knowledge_cloud_backup_status,
            "knowledge_cloud_backup_start": self._knowledge_cloud_backup_start,
            "knowledge_cloud_restore_start": self._knowledge_cloud_restore_start,
            "ai_attachment_pick": self._ai_attachment_pick,
            "ai_attachment_ingest": self._ai_attachment_ingest,
            "ai_attachment_restore": self._ai_attachment_restore,
            "ai_attachment_reveal": self._ai_attachment_reveal,
            "ai_skill_save": self._ai_skill_save,
            "ai_skill_delete": self._ai_skill_delete,
            "ai_skill_import": self._ai_skill_import,
            "ai_skill_update": self._ai_skill_update,
            "ai_skill_read": self._ai_skill_read,
            "ai_skill_output_reveal": self._ai_skill_output_reveal,
            **{f"market_{action}": (lambda payload, operation=action: self._market_action(operation, payload)) for action in ("pending", "prepare", "confirm", "oauth_start", "oauth_status", "oauth_cancel")},
            "ai_mcp_list": lambda payload: self._ai_mcp_action('list',payload),
            "ai_mcp_template": lambda payload: self._ai_mcp_action('template',payload),
            "ai_mcp_import": lambda payload: self._ai_mcp_action('import',payload),
            "ai_mcp_connect": lambda payload: self._ai_mcp_action('connect',payload),
            "ai_mcp_update": lambda payload: self._ai_mcp_action('update',payload),
            "ai_mcp_delete": lambda payload: self._ai_mcp_action('delete',payload),
            "ai_mcp_test": lambda payload: self._ai_mcp_action('test',payload),
            "ai_workspace_status": self._ai_workspace_status,
            "ai_workspace_pick": self._ai_workspace_pick,
            "ai_workspace_clear": self._ai_workspace_clear,
            "ai_file_change_get": self._ai_file_change_get,
            "ai_config_change_get": lambda payload:self._ai_config_change(payload,'get'),
            "ai_config_input_mask": self._ai_config_input_mask,
            "ai_config_change_apply": lambda payload:self._ai_config_change(payload,'apply'),
            "ai_config_change_reject": lambda payload:self._ai_config_change(payload,'reject'),
            "ai_file_change_apply": self._ai_file_change_apply,
            "ai_file_change_reject": self._ai_file_change_reject,
            "ai_file_change_export": self._ai_file_change_export,
            "ai_file_change_preview": lambda payload: service.ai_file_change_preview(self._ai_change_id(payload)),
            "ai_file_change_open": lambda payload: service.ai_file_change_open(self._ai_change_id(payload)),
            "ai_file_change_reveal": lambda payload: service.ai_file_change_open(self._ai_change_id(payload), reveal=True),
            "settings_pick_archive_root": self._settings_pick_archive_root,
            "archive_organize": self._archive_organize,
            "archive_download_current_term": self._archive_download_current_term,
            "backup_status": self._backup_status,
            "backup_start": self._backup_start,
            "backup_token_save": self._backup_token_save,
            "backup_token_delete": self._backup_token_delete,
            "archive_list": self._archive_list,
            "archive_detail": self._archive_detail,
            "archive_start": self._archive_start,
            "archive_retry": self._archive_retry,
            "archive_jobs": self._archive_jobs,
            "archive_job_events": self._archive_job_events,
            "restore_plan": self._restore_plan,
            "restore_execute": self._restore_execute,
            "archive_authorize_root": self._archive_authorize_root,
            "capabilities": self._capabilities,
            "course_capabilities": self._capabilities,
            "calendar": self._calendar,
            "calendar_events": self._calendar,
            "timetable_status": self._timetable_status,
            "jaccount_status": self._jaccount_status,
            "jaccount_diagnose": self._jaccount_diagnose,
            "jaccount_configure": self._jaccount_configure,
            "jaccount_validate_client": self._jaccount_validate_client,
            "jaccount_disconnect": self._jaccount_disconnect,
            "jaccount_authorize": self._jaccount_authorize,
            "jaccount_complete": self._jaccount_complete,
            "jaccount_cancel": self._jaccount_cancel,
            "jaccount_academics": self._jaccount_academics,
            "jaccount_sync": self._jaccount_sync,
            "jaccount_ablation": self._jaccount_ablation,
            "jaccount_mail_metadata": self._jaccount_mail_metadata,
            "campus_sso_status": self._campus_sso_status,
            "campus_sso_login": self._campus_sso_login,
            "campus_sso_connect": self._campus_sso_connect,
            "campus_sso_disconnect": self._campus_sso_disconnect,
            "timetable_schedule": self._timetable_schedule,
            "timetable_preview_local_file": self._timetable_preview,
            "timetable_commit_preview": self._timetable_commit,
            "timetable_load_bundled_sample": self._timetable_sample,
            "timetable_import_ics": self._timetable_import_ics,
            "media": self._course_media,
            "course_media": self._course_media,
            "media_capabilities": self._media_capabilities,
            "ai_capabilities": self._ai_capabilities,
            "media_preview": self._media_preview,
            "video": self._video,
            "video_playback": self._video,
            "video_subtitles": self._video_subtitles,
            "video_slides_metadata": self._video_slides_metadata,
            "video_slide_image": self._video_slide_image,
            "video_slides_pdf": self._video_slides_pdf,
            "video_screenshot_pdf": self._video_screenshot_pdf,
            "transcript_batch_start": self._transcript_batch_start,
            "subtitle_sync_all": lambda payload: self._without_payload(payload, service.subtitle_sync_all),
            "transcript_playback_prepare": self._transcript_playback_prepare,
            "transcript_playback_update": self._transcript_playback_update,
            "transcript_learning_segments": self._transcript_learning_segments,
            "transcript_batch_get": self._transcript_batch_get,
            "transcript_jobs": self._transcript_jobs,
            "transcript_retry": self._transcript_retry,
            "transcript_lesson_notes_retry": self._transcript_lesson_notes_retry,
            "transcript_cancel": self._transcript_cancel,
            "transcript_artifacts": self._transcript_artifacts,
            "transcript_v2_artifacts": self._transcript_v2_artifacts,
            "transcript_artifact_read": self._transcript_artifact_read,
            "transcript_v2_artifact_read": self._transcript_v2_artifact_read,
            "transcript_artifact_reveal": self._transcript_artifact_reveal,
            "update": self._update_check,
            "update_check": self._update_check,
            "update_discover": self._update_discover,
            "update_status": self._update_status,
            "update_cancel": self._update_cancel,
            "update_reveal": self._update_reveal,
            "mcp": self._mcp_config,
            "mcp_config": self._mcp_config,
            "knowledge_mcp_config": lambda payload: self._without_payload(payload, service.knowledge_mcp_config),
            "open_external": self._open_external,
            "assignments_list": self._assignments_list,
            "detail": self._assignment_detail,
            "can_submit": self._assignment_can_submit,
            "submit_text": self._assignment_submit_text,
            "submit_url": self._assignment_submit_url,
            "pick_local_file": self._assignment_pick_local_file,
            "register_local_file": self._assignment_register_local_file,
            "submit_local_file": self._assignment_submit_local_file,
            "pan_list": self._assignment_pan_list,
            "submit_cloud_file": self._assignment_submit_cloud_file,
            "open_external_assignment": self._assignment_open_external,
            # 交大云盘文件浏览器（云盘页面「我的文件」）。
            "drive_space": self._drive_space,
            "drive_list": self._drive_list,
            "drive_info": self._drive_info,
            "drive_mkdir": self._drive_mkdir,
            "drive_rename": self._drive_rename,
            "drive_move": self._drive_move,
            "drive_copy": self._drive_copy,
            "drive_delete": self._drive_delete,
            "drive_share_create": self._drive_share_create,
            "drive_shares": self._drive_shares,
            "drive_share_delete": self._drive_share_delete,
            "drive_upload_pick": self._drive_upload_pick,
            "drive_upload_pick_folder": self._drive_upload_pick_folder,
            "drive_upload_register": self._drive_upload_register,
            "drive_upload_release": self._drive_upload_release,
            "drive_upload": self._drive_upload,
            "drive_prepare_download": self._drive_prepare_download,
            "drive_download": self._drive_download,
            "drive_reveal_download": self._drive_reveal_download,
            "drive_transfers": self._drive_transfers,
            "drive_cancel": self._drive_cancel,
        }

    def _onboarding(self, operation, payload):
        from sjtu_learning_assistant.onboarding import OnboardingService, OnboardingRuntime, live_canvas_cookies
        if operation == 'status': _empty_payload(payload)
        else: _only_keys(payload, {'target'})
        with self._onboarding_lock:
            if self._onboarding_checker is None:
                path = getattr(self._service.settings_store, 'path', None)
                root = Path(path).parent if isinstance(path, (str, Path)) else APP_SUPPORT_DIR
                credential_root = root
                shared_root = os.environ.get('SJTU_VERSION_ROOT')
                if shared_root:
                    from sjtu_learning_assistant import __version__
                    from sjtu_learning_assistant.version_profiles import version_line
                    shared = Path(shared_root).resolve()
                    expected = shared / 'version-profiles' / version_line(__version__)
                    if root.resolve() == APP_SUPPORT_DIR.resolve() == expected:
                        credential_root = shared
                self._onboarding_runtime = OnboardingRuntime(root, credential_root=credential_root,
                    settings=self._service._effective_settings, ai_factory=self._service.ai_client_factory,
                    canvas_session_loader=lambda: live_canvas_cookies(self._campus_browser))
                self._onboarding_checker = OnboardingService(root,
                    identity=self._onboarding_runtime.identity, probe=self._onboarding_runtime.probe)
            checker = self._onboarding_checker
        return checker.status() if operation == 'status' else checker.verify(dict(payload))

    def _campus_service(self):
        # Mount, connect and broker status may arrive on different RPC threads.
        with self._campus_browser_lock:
            if self._campus_browser is None:
                options={}
                if sys.platform in ('darwin', 'win32') and getattr(self,'_campus_view_provider',None):
                    from sjtu_learning_assistant.campus_web_native_host import native_launcher
                    options['launcher']=native_launcher(self._campus_view_provider)
                self._campus_browser = CampusWebService(APP_SUPPORT_DIR, multi_context=True, **options)
            return self._campus_browser

    def _campus_web(self, operation: str, payload: Mapping[str, Any]):
        if operation in {"status", "canvas_connect"}:
            _empty_payload(payload)
        elif operation in {"open", "activate", "close_context"}:
            _only_keys(payload, {"site", "profile"})
        elif operation == 'present':
            _only_keys(payload, {'site', 'profile', 'mode'})
        elif operation == 'mount':
            _only_keys(payload, {'site','profile','rect','visible','detached','revision','lease_ms','viewport','fit_content'})
        elif operation == 'navigate':
            _only_keys(payload, {'site','profile','action','url'})
        elif operation == 'access':
            _only_keys(payload, {'mode'})
            if payload:
                return self._service.update_settings({'campus_web_access_mode':payload.get('mode')})
            return {'mode':self._service._effective_settings().campus_web_access_mode}
        elif operation == 'ack_tabs':
            _only_keys(payload, {'ids'})
            ids = payload.get('ids')
            if type(ids) is not list or len(ids) > 50 or any(type(i) is not str or not i or len(i) > 64 for i in ids):
                raise DashboardError('标签页确认参数无效。')
            return self._campus_service().ack_pending_tabs(ids)
        else:
            _only_keys(payload, {"profile", "confirmed"})
        self._campus_service()
        def present(result):
            result = dict(result)
            supported = self._campus_browser.supported is True
            result['supported'] = supported
            profile = payload.get('profile', result.get('profile', 'default'))
            state = next((state for state in result.get('states', []) if state.get('profile') == profile),
                getattr(self._campus_browser, 'states', {}).get(profile, {}))
            surface_mode = result.get('surface_mode', state.get('surface_mode'))
            placement = result.get('placement', state.get('placement'))
            result['presentation'] = ('detached' if surface_mode == 'window' or placement == 'detached'
                else 'embedded') if supported else 'unavailable'
            return result
        if operation == "canvas_connect":
            return present(self._campus_browser.connect_canvas())
        if operation == "status":
            mode=self._service._effective_settings().campus_web_access_mode if hasattr(self,"_service") else "confirm"
            return present(dict(self._campus_browser.status(include_address=True),access_mode=mode))
        if operation == 'mount':return self._campus_browser.mount(payload.get('site'),payload.get('profile','default'),payload.get('rect'),visible=payload.get('visible',True),detached=payload.get('detached',False),revision=payload.get('revision'),lease_ms=payload.get('lease_ms'),viewport=payload.get('viewport'),fit_content=payload.get('fit_content',False))
        if operation == 'navigate':return present(self._campus_browser.navigate(payload.get('site'),payload.get('profile','default'),payload.get('action'),payload.get('url')))
        if operation == 'present':
            return present(self._campus_browser.present(payload.get('site'), payload.get('profile', 'default'), payload.get('mode', 'window')))
        if operation == "open":
            return present(self._campus_browser.open(payload.get("site"), payload.get("profile", "default"), activate=True))
        if operation == "activate":
            return present(self._campus_browser.activate(payload.get("site"), payload.get("profile", "default")))
        if operation == "close_context":
            return present(self._campus_browser.close_context(payload.get("site"), payload.get("profile", "default")))
        result = self._campus_browser.clear(payload.get("profile", "default"), confirmed=payload.get("confirmed"))
        if payload.get('confirmed') is True and getattr(self, '_facilities_monitor', None) is not None:
            self._facilities_monitor.suspend_profile(payload.get('profile', 'default'))
        return result

    def _campus_facilities_query(self, payload):
        from sjtu_learning_assistant.campus_facilities import CampusFacilitiesService, validate
        arguments = dict(payload)
        action = arguments.pop('action', None)
        validate(action, arguments)
        with self._service_lock():
            if not getattr(self, '_facilities_reader', None):
                self._facilities_reader = CampusFacilitiesService(self._campus_service)
            reader = self._facilities_reader
        return reader.dispatch(action, arguments)

    def _campus_monitor(self, operation, payload):
        if operation == 'list': _empty_payload(payload)
        elif operation == 'control': _only_keys(payload, {'id', 'action'})
        elif operation == 'check': _only_keys(payload, {'id'})
        elif operation == 'ack': _only_keys(payload, {'event_ids'})
        from sjtu_learning_assistant.facility_monitor import FacilityMonitorService
        from sjtu_learning_assistant.campus_facilities_booking import BookingService
        from sjtu_learning_assistant.facility_monitor_notifications import FacilityMonitorNotifier
        with self._facilities_monitor_lock:
            if not getattr(self, '_facilities_monitor', None):
                adapter = BookingService(self._campus_service)
                self._facilities_monitor = FacilityMonitorService(APP_SUPPORT_DIR, adapter, adapter,
                    notifier=FacilityMonitorNotifier())
                self._facilities_monitor.start()
            monitor = self._facilities_monitor
        if operation == 'list': return monitor.list()
        if operation == 'save': return monitor.save(dict(payload))
        if operation == 'control': return monitor.control(payload.get('id'), payload.get('action'))
        if operation == 'check': return monitor.check(payload.get('id'))
        return monitor.ack(payload.get('event_ids'))

    def _shuiyuan(self, operation, payload):
        from sjtu_learning_assistant.shuiyuan import ShuiyuanService
        # 复用既有校园浏览器及本机认证。
        # 先校验参数，再启动浏览器或访问本机认证层。
        from sjtu_learning_assistant.shuiyuan import validate
        validate(operation, dict(payload))
        with self._service_lock():
            if not getattr(self, "_shuiyuan_reader", None):
                self._shuiyuan_reader = ShuiyuanService(self._campus_service)
            reader = self._shuiyuan_reader
        return reader.dispatch(operation, dict(payload))

    def _school_model_api(self, operation, payload):
        from sjtu_learning_assistant.school_model_api import SchoolModelBinding, SchoolModelError
        if operation in {'status', 'check'}:_empty_payload(payload)
        else:
            _only_keys(payload, {'account_revision', 'settings_revision', 'instance_id', 'connect_current'})
            if (type(payload.get('account_revision')) is not str or len(payload['account_revision']) != 64 or
                    type(payload.get('settings_revision')) is not int):
                raise DashboardError('请先检查学校 API 状态。')
            if type(payload.get('connect_current', False)) is not bool:
                raise DashboardError('学校连接方式无效。')
        campus = self._campus_service()
        # 在首次打开设置时创建，不进入模型工具清单。
        with campus.lock:
            if not getattr(campus, '_school_model_binding', None):
                campus._school_model_binding = SchoolModelBinding(campus.school_model_cookie_snapshot,
                    self._service.school_model_configuration, self._service.apply_school_model_key,
                    activate=lambda key, model, expected: self._service.apply_school_model_key(
                        key, model, expected, switch_provider=True))
            binding = campus._school_model_binding
        try:
            if operation == 'status':return binding.status()
            return binding.start(operation, account_revision_value=payload.get('account_revision'),
                settings_revision=payload.get('settings_revision'), instance_id=payload.get('instance_id'),
                connect_current=payload.get('connect_current', False))
        except SchoolModelError as error:
            raise DashboardError(str(error)) from None

    @staticmethod
    def _without_payload(
        payload: Mapping[str, Any], callback: Callable[[], Any]
    ) -> Any:
        _empty_payload(payload)
        return callback()

    def _personal_calendar_export_ics(self, payload):
        _only_keys(payload, {"content"})
        return save_calendar_ics(payload.get("content"))

    def _material_move(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"source_id", "target_node_id"})
        if "source_id" not in payload or "target_node_id" not in payload:
            raise DashboardError("移动资料参数不完整。")
        source_id = _source_id(dict(source_id=payload.get("source_id")))
        return self._service.move_material(source_id, _target_node_id(payload))

    def _material_restore_auto(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"source_id"})
        if "source_id" not in payload:
            raise DashboardError("恢复自动分类参数不完整。")
        return self._service.restore_material_auto(_source_id(payload))

    def _user_memory_call(self, payload, action):
        from sjtu_learning_assistant.user_memory import UserMemoryError
        allowed = {
            'status': {'profile'},
            'preview': {'profile', 'query'},
            'update': {'profile', 'domain', 'key', 'value', 'expected_version'},
            'delete': {'profile', 'domain', 'key', 'expected_version'},
            'clear': {'profile', 'domain'},
            'enabled': {'profile', 'domain', 'enabled'},
        }
        _only_keys(payload, allowed[action])
        try:
            return getattr(self._service, 'user_memory_' + action)(**dict(payload))
        except UserMemoryError as error:
            raise DashboardError(str(error)) from None
        except TypeError:
            raise DashboardError('记忆管理参数不完整。') from None

    def _settings_status(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.settings_status()

    def _settings_keychain_authorize(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        _initialize_keychain(self._service, retry=True, migrate_interactively=True)
        if self._campus_browser is not None:
            for process in self._campus_browser.all_processes():
                browser=getattr(process,'browser',None)
                if browser is not None:browser.session_cache.retry()
        from sjtu_learning_assistant.canvas_sync import clear_canvas_credential_cache
        from sjtu_learning_assistant.mail_sync import clear_mail_credential_cache
        from sjtu_learning_assistant.ai_keychain import clear_ai_credential_cache
        clear_canvas_credential_cache()
        clear_mail_credential_cache()
        clear_ai_credential_cache()
        return self._service.settings_status()

    def _settings_update(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(
            payload,
            {
                "archive_root",
                "auto_download_current_term",
                "current_term_md_enabled",
                "material_scope",
                "original_policy",
                "course_markdown_enabled",
                "course_markdown_daily_calls",
                "organize_by_category",
                "mail_account",
                "ai_enabled",
                "ai_base_url",
                "ai_model",
                "asr_endpoint",
                "asr_model",
                "asr_provider",
                "ai_chat_send_shortcut",
                "ai_chat_font_size",
                "ai_reply_language",
                "ai_attachment_context_budget",
                "ai_auto_open_activity",
                "ai_code_line_numbers",
                "mail_block_external_resources",
                "theme_mode",
            },
        )
        if not payload:
            raise DashboardError("没有可更新的设置。")
        return self._service.update_settings(payload)

    def _settings_ai_import(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"config_json"})
        if "config_json" not in payload:
            raise DashboardError("缺少 AI 连接配置。")
        return self._service.save_ai_connection_json(payload["config_json"])

    def _settings_ai_test(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.test_ai_connection()

    def _school_transcription_snapshot(self):
        """Use the canonical saved campus identity without needing a sidebar."""
        from sjtu_learning_assistant.campus_sso import CampusSSOService
        from sjtu_learning_assistant.asr_service import ASRError
        source = None
        try:
            source = CampusSSOService(APP_SUPPORT_DIR, client=object())
            rows = source._browser_session_rows(generation=source.generation())
        except Exception:
            raise ASRError("保存的交大登录态暂不可读取，请在应用中重新检查连接。") from None
        finally:
            if source is not None:
                source.close()
        if rows:
            # TranscriptionClient performs the official SSO exchange using
            # these private cookies; no browser actions or credentials leave it.
            return rows
        return self._campus_service().transcription_cookie_snapshot()

    def _school_transcription(self):
        from sjtu_learning_assistant.sjtu_transcription import SchoolTranscription, NativeSchoolRecordingBackend
        campus = self._campus_service()
        with campus.lock:
            if not getattr(campus, '_transcription_service', None):
                campus._transcription_service = SchoolTranscription(APP_SUPPORT_DIR, self._school_transcription_snapshot)
            binding = campus._transcription_service
            if not getattr(campus, '_recording_transcription_backend', None):
                campus._recording_transcription_backend = NativeSchoolRecordingBackend(
                    self._school_transcription_snapshot,
                    lambda task_id: self._read_school_recording_task(task_id))
            recording_backend = campus._recording_transcription_backend
        self._service._sjtu_transcriber = binding
        self._service.set_recording_school_backend(recording_backend)
        return binding

    def _read_school_recording_task(self, task_id):
        """复用实际转录网页会话，只查询已有任务，不上传或点击。"""
        from sjtu_learning_assistant.sjtu_transcription import SchoolRecordingBackend
        task_id = SchoolRecordingBackend._task_id(task_id)
        campus = self._campus_service().for_site('transcribe', 'default')
        state = next((row for row in campus.status().get('states', [])
                      if row.get('profile') == 'default'), {})
        if state.get('site') != 'transcribe' or state.get('phase') not in {'loaded', 'opening', 'authenticating'}:
            campus.open('transcribe', 'default')
        return campus.rpc('transcribe', 'default',
                          dict(operation='transcription_request', action='task', task_id=task_id))

    def _initialize_recording_asr(self):
        maintenance = getattr(self._service, "storage_maintenance", None)
        if callable(maintenance) and isinstance(getattr(self._service, "local_projects_path", None), Path):
            threading.Thread(target=maintenance, name="storage-maintenance", daemon=True).start()
        if self._service._effective_settings().asr_provider == 'sjtu':
            self._school_transcription()
        return self._service.start_recording_asr_sync()

    def _recording_asr_resume(self, payload):
        _empty_payload(payload)
        if self._service._effective_settings().asr_provider == 'sjtu':
            self._school_transcription()
        return self._service.recording_asr_resume()

    def _speech_provider_status(self, payload):
        _empty_payload(payload)
        return self._school_transcription().probe()

    def _speech_input(self, payload):
        _only_keys(payload, {'action', 'recording_id', 'content_base64', 'mime_type'})
        action = payload.get('action')
        expected = {'start': {'action'}, 'cancel': {'action', 'recording_id'},
                    'finish': {'action', 'recording_id'}, 'upload': {'action', 'content_base64', 'mime_type'}}
        if action not in expected or set(payload) != expected[action]:
            raise DashboardError('语音输入参数不正确。')
        if self._service._effective_settings().asr_provider == 'sjtu':
            self._school_transcription()
        return self._service.speech_input(action, recording_id=payload.get('recording_id'),
            content_base64=payload.get('content_base64'), mime_type=payload.get('mime_type'))

    def _settings_asr_transcribe(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        if self._file_picker is None:
            raise DashboardError("当前环境不支持选择音频。")
        selected = self._file_picker()
        if not selected:
            return {"cancelled": True}
        # 路径只能来自原生文件选择器，前端不能传任意文件路径。
        if self._service._effective_settings().asr_provider == 'sjtu':
            self._school_transcription()
        return self._service.transcribe_selected_audio(Path(selected))

    def _course_markdown_recover(self, payload):
        source_id = payload.get('source_id')
        action = payload.get('action')
        request_id = payload.get('request_id')
        if set(payload) != {'source_id', 'action', 'request_id'}:
            raise DashboardError('课件恢复参数不正确。')
        markdown = None
        if action == 'import_md':
            if self._file_picker is None:
                raise DashboardError('当前环境不支持选择 Markdown 文件。')
            selected = self._file_picker()
            if not selected:
                return {'cancelled': True}
            path = Path(selected)
            if path.suffix.lower() != '.md' or path.is_symlink() or not path.is_file() or path.stat().st_size > 8 * 1024 * 1024:
                raise DashboardError('请选择8 MiB以内的普通 Markdown 文件。')
            try:
                markdown = path.read_text(encoding='utf-8-sig')
            except (OSError, UnicodeError):
                raise DashboardError('Markdown 文件无法读取，请使用 UTF-8 编码。') from None
        return self._service.course_markdown_recover(source_id, action, request_id, markdown)

    def _recording_asr_jobs(self, payload):
        _only_keys(payload, set(("limit",)))
        limit = payload.get("limit", 100)
        if type(limit) is not int or not 1 <= limit <= 500:
            raise DashboardError("录播转写任务数量限制不正确。")
        return self._service.recording_asr_jobs(limit=limit)

    @staticmethod
    def _validate_recording_scope(payload):
        from sjtu_learning_assistant.local_settings import validate_material_scope
        if payload.get('scope') is not None:
            try:
                validate_material_scope(payload['scope'])
            except ValueError:
                raise DashboardError("录播范围不正确。") from None

    def _recording_asr_scan(self, payload):
        _only_keys(payload, {'scope'})
        self._validate_recording_scope(payload)
        return self._service.recording_asr_scan(scope=payload.get('scope'))

    def _recording_asr_start(self, payload):
        _only_keys(payload, set(("consent", "scope")))
        if payload.get("consent") is not True:
            raise DashboardError("请先明确授权将全部未完成录播音频发送到语音识别接口。")
        self._validate_recording_scope(payload)
        if self._service._effective_settings().asr_provider == 'sjtu':
            self._school_transcription()
        return self._service.recording_asr_start(consent=True, scope=payload.get("scope"))

    def _recording_asr_retry(self, payload):
        _only_keys(payload, set(("source_id", "confirm_unknown")))
        source_id = payload.get("source_id")
        try:
            parse_remote_source_id(source_id)
        except (ValueError, TypeError, SJTUVideoError):
            raise DashboardError("录播来源标识不正确。") from None
        confirm_unknown = payload.get("confirm_unknown", False)
        if type(confirm_unknown) is not bool:
            raise DashboardError("未知响应重试确认必须是布尔值。")
        if self._service._effective_settings().asr_provider == 'sjtu':
            self._school_transcription()
        return self._service.recording_asr_retry(source_id, confirm_unknown=confirm_unknown)

    def _settings_credential_save(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"kind", "value", "account"})
        kind = _bounded_text(payload.get("kind"), limit=16, label="配置类型")
        value = _bounded_text(payload.get("value"), limit=4096, label="凭据")
        account = payload.get("account", "")
        if type(account) is not str or len(account) > 254:
            raise DashboardError("账号格式不正确。")
        return self._service.save_credential(kind, value, account)

    def _settings_credential_delete(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"kind", "account"})
        kind = _bounded_text(payload.get("kind"), limit=16, label="配置类型")
        account = payload.get("account", "")
        if type(account) is not str or len(account) > 254:
            raise DashboardError("账号格式不正确。")
        return self._service.delete_credential(kind, account)

    def _ai_chat(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"messages"})
        if "messages" not in payload:
            raise DashboardError("缺少 AI 对话消息。")
        return self._service.ai_chat(payload["messages"])

    def _ai_presets(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.ai_presets()

    def _ai_chat_sessions(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.ai_chat_sessions()

    def _chat_session_id(self, payload: Mapping[str, Any]) -> str:
        return _bounded_id(payload.get("session_id"), limit=36, label="对话标识")

    def _ai_chat_session(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"session_id"})
        return self._service.ai_chat_session(self._chat_session_id(payload))

    def _ai_chat_new(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"model", "thinking_depth", "preset_id"})
        return self._service.ai_chat_new(
            payload.get("model", "auto"),
            payload.get("thinking_depth", "standard"),
            _preset_id(payload["preset_id"]) if payload.get("preset_id") is not None else None,
        )

    def _ai_chat_send(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(
            payload,
            {
                "session_id",
                "content",
                "model",
                "thinking_depth",
                "preset_id",
                "attachment_ids",
            },
        )
        preset_id = payload.get("preset_id")
        if preset_id is not None:
            preset_id = _preset_id(preset_id)
        base_arguments = (
            self._chat_session_id(payload),
            payload.get("content"),
            payload.get("model", "auto"),
            payload.get("thinking_depth", "standard"),
            preset_id,
        )
        if "attachment_ids" not in payload:
            # Preserve the five-argument bridge contract for older service adapters.
            return self._service.ai_chat_send(*base_arguments)
        attachment_ids = payload["attachment_ids"]
        if type(attachment_ids) is not list or len(attachment_ids) > 20:
            raise DashboardError("附件标识列表无效。")
        normalized: list[int] = []
        for value in attachment_ids:
            attachment_id = _positive_id(value, "附件标识")
            if attachment_id not in normalized:
                normalized.append(attachment_id)
        return self._service.ai_chat_send(*base_arguments, normalized)

    def _ai_chat_stream_start(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        if "resume_task_id" in payload or "resume_revision" in payload:
            revision = payload.get("resume_revision")
            try:
                _only_keys(payload, {"session_id", "content", "resume_task_id", "resume_revision"})
                session_id = self._chat_session_id(payload)
                task_id = _bounded_id(payload.get("resume_task_id"), limit=36, label="AI 任务标识")
            except DashboardError:
                raise DashboardError("续写请求无效。", category="resume_unavailable", retryable=False) from None
            if (payload.get("content") != "继续" or type(revision) is not str or len(revision) != 64
                    or any(char not in "0123456789abcdef" for char in revision)):
                raise DashboardError("续写凭据无效，请重新打开对话。", category="resume_unavailable", retryable=False)
            return self._service.ai_chat_stream_start(
                session_id, "继续", resume_task_id=task_id, resume_revision=revision,
            )
        _only_keys(
            payload,
            {
                "session_id",
                "content",
                "model",
                "thinking_depth",
                "preset_id",
                "attachment_ids",
                "page_context",
                "skill_ids",
            },
        )
        preset_id = payload.get("preset_id")
        if preset_id is not None:
            preset_id = _preset_id(preset_id)
        attachment_ids = payload.get("attachment_ids")
        if attachment_ids is not None:
            if type(attachment_ids) is not list or len(attachment_ids) > 20:
                raise DashboardError("附件标识列表无效。")
            attachment_ids = [
                _positive_id(value, "附件标识") for value in attachment_ids
            ]
        skill_ids = payload.get("skill_ids")
        if skill_ids is not None:
            if type(skill_ids) is not list or len(skill_ids) > 20:
                raise DashboardError("技能标识列表无效。")
            skill_ids = [
                _bounded_id(value, limit=40, label="技能标识") for value in skill_ids
            ]
        page_context = payload.get("page_context")
        if page_context is not None and type(page_context) is not dict:
            raise DashboardError("页面上下文格式无效。")
        return self._service.ai_chat_stream_start(
            self._chat_session_id(payload),
            payload.get("content"),
            payload.get("model", "auto"),
            payload.get("thinking_depth", "standard"),
            preset_id,
            attachment_ids,
            page_context,
            **({'skill_ids': skill_ids} if skill_ids else {}),
        )

    def _ai_task_status(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"task_id", "after_sequence"})
        task_id = _bounded_id(payload.get("task_id"), limit=36, label="AI 任务标识")
        after_sequence = payload.get("after_sequence", 0)
        if type(after_sequence) is not int or after_sequence < 0:
            raise DashboardError("AI 任务事件游标无效。")
        return self._service.ai_task_status(task_id, after_sequence)

    def _ai_chat_steer(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {'session_id', 'task_id', 'content', 'request_id', 'attachment_ids'})
        attachment_ids = payload.get('attachment_ids')
        if attachment_ids is not None:
            if type(attachment_ids) is not list or len(attachment_ids) > 20:
                raise DashboardError('附件标识列表无效。')
            attachment_ids = [_positive_id(value, '附件标识') for value in attachment_ids]
        return self._service.ai_chat_steer(
            self._chat_session_id(payload),
            _bounded_id(payload.get('task_id'), limit=36, label='AI 任务标识'),
            payload.get('content'),
            _bounded_id(payload.get('request_id'), limit=128, label='补充请求标识'),
            attachment_ids,
        )

    def _ai_task_cancel(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"task_id"})
        return self._service.ai_task_cancel(
            _bounded_id(payload.get("task_id"), limit=36, label="AI 任务标识")
        )

    def _ai_usage_summary(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"page_id"})
        page_id = payload.get("page_id")
        if page_id is not None:
            page_id = _bounded_id(page_id, limit=32, label="页面标识")
        return self._service.ai_usage_summary(page_id)

    def _ai_chat_delete(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"session_id"})
        return self._service.ai_chat_delete(self._chat_session_id(payload))

    def _provider_usage_summary(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, set())
        return self._service.provider_usage_summary()

    def _knowledge_compiler_pick_folder(
        self, payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.knowledge_compiler_pick_folder()

    def _knowledge_compiler_inspect(
        self, payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        _only_keys(payload, {"source_root"})
        source_root = _bounded_id(
            payload.get("source_root"), limit=4096, label="素材目录"
        )
        return self._service.knowledge_compiler_inspect(source_root)

    def _knowledge_compiler_start(
        self, payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        _only_keys(payload, {"source_root", "target_root", "mode"})
        source_root = _bounded_id(
            payload.get("source_root"), limit=4096, label="素材目录"
        )
        target_root = _bounded_id(
            payload.get("target_root"), limit=4096, label="输出目录"
        )
        mode = payload.get("mode")
        if type(mode) is not str or mode not in {"foundation", "full", "documents"}:
            raise DashboardError("编译范围不受支持。")
        return self._service.knowledge_compiler_start(
            source_root, target_root, mode
        )

    def _knowledge_compiler_status(
        self, payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        _only_keys(payload, {"target_root"})
        target_root = payload.get("target_root")
        if target_root is not None:
            target_root = _bounded_id(target_root, limit=4096, label="输出目录")
        return self._service.knowledge_compiler_status(target_root)

    def _knowledge_compiler_cancel(
        self, payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.knowledge_compiler_cancel()

    def _compiled_knowledge_call(self, payload: Mapping[str, Any], operation: str) -> dict[str, Any]:
        fields = {"search": {"query", "source_id", "offset", "limit", "folder", "term_id", "course_id", "direct_children"},
                  "read": {"document_id", "offset", "max_chars"},
                  "open": {"source_id", "document_id"},
                  "wiki": {"page_id", "offset", "limit", "max_chars", "term_id", "course_id", "query",
                           "scope", "include_topics", "topic_offset", "topic_limit"}}[operation]
        _only_keys(payload, fields)
        if operation == "read" and "document_id" not in payload:
            raise DashboardError("document_id 不能为空。")
        if operation == "open" and "source_id" not in payload:
            raise DashboardError("source_id 不能为空。")
        return getattr(self._service, "compiled_knowledge_" + operation)(**payload)

    def _course_scope_call(self, payload, operation):
        fields = {"course_catalog": {"refresh"}, "material_tree": {"term_id", "course_ids"},
                  "course_history_start": {"term_id", "course_ids", "download"}}[operation]
        _only_keys(payload, fields)
        return getattr(self._service, operation)(**payload)

    def _ai_attachment_list(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"limit"})
        limit = payload.get("limit", 100)
        if type(limit) is not int or not 1 <= limit <= 500:
            raise DashboardError("附件数量限制无效。")
        return self._service.ai_attachment_list(limit)

    def _ai_attachment_pick(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        if self._file_picker is None:
            raise DashboardError("当前环境不支持本地文件选择。")
        selected = self._file_picker()
        if not selected:
            return {"cancelled": True}
        try:
            selected = _validated_local_attachment_path(selected)
        except DashboardError:
            raise DashboardError("所选文件无效。") from None
        return {
            "cancelled": False,
            "attachment": self._service.ai_attachment_ingest(selected),
        }

    def _ai_attachment_ingest(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Ingest one dropped file without returning its original absolute path."""
        _only_keys(payload, {"path"})
        raw_path = _validated_local_attachment_path(payload.get("path"))
        return self._service.ai_attachment_ingest(raw_path)

    def _ai_attachment_id(self, payload: Mapping[str, Any]) -> int:
        _only_keys(payload, {"attachment_id"})
        return _positive_id(payload.get("attachment_id"), "附件标识")

    def _ai_attachment_restore(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self._service.ai_attachment_restore(self._ai_attachment_id(payload))

    def _ai_attachment_reveal(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self._service.ai_attachment_reveal(self._ai_attachment_id(payload))

    def _ai_skill_save(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"skill"})
        skill = payload.get("skill")
        if type(skill) is not dict or len(json.dumps(skill, ensure_ascii=False)) > 40_000:
            raise DashboardError("技能内容格式无效或过长。")
        return self._service.ai_skill_save(dict(skill))

    def _ai_skill_import(self, payload):
        _empty_payload(payload)
        if self._file_picker is None:raise DashboardError('当前环境不支持本地文件选择。')
        selected=self._file_picker()
        if not selected:return {'cancelled':True}
        return {'cancelled':False,**self._service.ai_skill_import(selected)}

    def _ai_skill_update(self, payload):
        _only_keys(payload,{'skill_id','enabled','allow_scripts'})
        return self._service.ai_skill_update(_bounded_id(payload.get('skill_id'),limit=40,label='技能标识'),payload.get('enabled'),payload.get('allow_scripts'))

    def _ai_skill_read(self, payload):
        _only_keys(payload,{'skill_id','path'})
        from sjtu_learning_assistant.skill_packages import SkillPackageError
        try:return self._service._skill_packages().read(payload.get('skill_id'),payload.get('path'),require_enabled=False)
        except SkillPackageError as exc:raise DashboardError(str(exc)) from None

    def _ai_skill_output_reveal(self,payload):
        _only_keys(payload,{'run_id'})
        return self._service.ai_skill_output_reveal(payload.get('run_id'))

    def _market_action(self, action, payload):
        from sjtu_learning_assistant.market_link import MarketSetup, MarketLinkError
        from sjtu_learning_assistant.mcp_oauth import OAuthError, login_status, cancel_login
        with self._service_lock():
            if getattr(self, "_market_setup", None) is None:
                self._market_setup = MarketSetup(self._service, APP_SUPPORT_DIR)
            market_setup = self._market_setup
        try:
            if action == 'pending':
                _empty_payload(payload)
                return market_setup.pending()
            if action == 'prepare': return market_setup.prepare(payload)
            if action == 'confirm': return market_setup.confirm(payload)
            if action == 'oauth_start': return market_setup.oauth_start(payload)
            _only_keys(payload, {'jobId'})
            job_id = _bounded_id(payload.get('jobId'), limit=32, label='登录流程标识')
            return login_status(job_id) if action == 'oauth_status' else cancel_login(job_id)
        except (MarketLinkError, OAuthError) as exc:
            raise DashboardError(str(exc)) from None

    def _ai_mcp_action(self, action, payload):
        keys={'list':set(),'template':{'provider'},'import':{'config'},'connect':{'id'},'update':{'id','enabled','permission','tools'},'delete':{'id'},'test':{'id','query'}}
        _only_keys(payload,keys[action])
        return self._service.ai_mcp_action(action,payload)

    def _ai_skill_delete(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"skill_id"})
        return self._service.ai_skill_delete(
            _bounded_id(payload.get("skill_id"), limit=32, label="技能标识")
        )

    def _ai_workspace_status(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.ai_workspace_status()

    def _ai_workspace_pick(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.ai_workspace_pick()

    def _ai_workspace_clear(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.ai_workspace_set("")

    def _ai_change_id(self, payload: Mapping[str, Any]) -> str:
        _only_keys(payload, {"change_id"})
        return _bounded_id(payload.get("change_id"), limit=32, label="修改记录标识")

    def _ai_config_change(self,payload,action):
        _only_keys(payload,{'session_id','proposal_id'})
        if set(payload)!={'session_id','proposal_id'}:
            raise DashboardError('配置提议缺少对话或提议标识。')
        return self._service.ai_config_change(payload['session_id'],payload['proposal_id'],action)

    def _ai_config_input_mask(self,payload):
        _only_keys(payload,{'session_id','content','target','credential','api_url','model'})
        if 'session_id' not in payload:
            raise DashboardError('配置输入缺少会话标识。')
        return self._service.ai_mask_config_input(**payload)

    def _ai_file_change_get(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self._service.ai_file_change_get(self._ai_change_id(payload))

    def _ai_file_change_apply(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self._service.ai_file_change_apply(self._ai_change_id(payload))

    def _ai_file_change_export(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        ident = self._ai_change_id(payload)
        change = self._service.ai_file_change_get(ident)
        if not change.get('artifact') or change.get('status') not in ('pending', 'applied'):
            raise DashboardError('此记录没有可导出的 Office 文件。')
        if self._save_file_picker is None:
            raise DashboardError('当前环境不支持另存为。')
        destination = self._save_file_picker(safe_local_filename(change['artifact']['name']))
        if not destination:
            return dict(status='cancelled')
        return self._service.ai_file_change_export(ident, destination)

    def _ai_file_change_reject(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self._service.ai_file_change_reject(self._ai_change_id(payload))

    def _settings_pick_archive_root(
        self, payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.pick_archive_root()

    def _material_download_bundle(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        from sjtu_learning_assistant.material_bundle import MaterialBundleError, validate_source_ids
        _only_keys(payload, {"source_ids"})
        try:
            source_ids = validate_source_ids(payload.get("source_ids"))
        except MaterialBundleError as exc:
            raise DashboardError(str(exc)) from None
        if self._save_file_picker is None:
            raise DashboardError("当前环境不支持选择保存位置。")
        destination = self._save_file_picker(f"课件资料-{datetime.now():%Y%m%d-%H%M%S}.zip")
        if not destination:
            return dict(status="cancelled")
        destination = _validated_local_attachment_path(destination)
        if Path(destination).suffix.casefold() != ".zip":
            destination += ".zip"
        return self._service.download_material_bundle(source_ids, destination)

    def _archive_organize(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.organize_archive()

    def _archive_download_current_term(
        self, payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.download_current_term()

    def _archive_list(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"limit", "offset", "query", "status", "sort", "cursor"})
        limit = payload.get("limit", 100)
        offset = payload.get("offset", 0)
        if type(limit) is not int or type(offset) is not int:
            raise DashboardError("归档列表分页参数无效。")
        values = {}
        for key, maximum in (("query", 256), ("status", 32), ("sort", 32), ("cursor", 128)):
            value = payload.get(key)
            if value is not None:
                if type(value) is not str or len(value) > maximum:
                    raise DashboardError("归档列表查询参数无效。")
                values[key] = value
        return self._service.archive_list(limit, offset, **values)

    def _archive_detail(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"entry_id"})
        return self._service.archive_detail(
            _bounded_id(payload.get("entry_id"), limit=64, label="归档条目标识")
        )

    def _archive_start(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"idempotency_key"})
        if self._file_picker is None:
            raise DashboardError("当前环境不支持选择归档文件。")
        selected = self._file_picker()
        if not selected:
            raise DashboardError("未选择归档文件。")
        key = payload.get("idempotency_key")
        if key is not None:
            key = _bounded_id(key, limit=128, label="幂等键")
        return self._service.archive_start(selected, key)

    def _archive_retry(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"job_id"})
        return self._service.archive_retry(
            _bounded_id(payload.get("job_id"), limit=64, label="任务标识")
        )

    def _archive_jobs(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"limit", "status"})
        limit = payload.get("limit", 100)
        if type(limit) is not int:
            raise DashboardError("任务列表分页参数无效。")
        status = payload.get("status")
        if status is not None:
            status = _bounded_id(status, limit=24, label="任务状态")
        return self._service.archive_jobs(limit, status)

    def _archive_job_events(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"job_id"})
        return self._service.archive_job_events(
            _bounded_id(payload.get("job_id"), limit=64, label="任务标识")
        )

    def _archive_authorize_root(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.archive_authorize_root()

    def _restore_plan(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"entry_id", "version_id", "mode", "authorized_root_id"})
        entry_id = _bounded_id(payload.get("entry_id"), limit=64, label="归档条目标识")
        version_id = payload.get("version_id")
        root_id = payload.get("authorized_root_id")
        mode = payload.get("mode", "original")
        if version_id is not None:
            version_id = _bounded_id(version_id, limit=64, label="归档版本标识")
        if root_id is not None:
            root_id = _bounded_id(root_id, limit=64, label="授权根标识")
        if type(mode) is not str:
            raise DashboardError("恢复模式无效。")
        return self._service.restore_plan(entry_id, version_id, mode, root_id)

    def _restore_execute(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"job_id", "conflict_policy", "confirm_create_dirs"})
        job_id = _bounded_id(payload.get("job_id"), limit=64, label="任务标识")
        policy = _bounded_id(payload.get("conflict_policy"), limit=16, label="冲突策略")
        confirm = payload.get("confirm_create_dirs", False)
        if type(confirm) is not bool:
            raise DashboardError("目录创建确认参数无效。")
        return self._service.restore_execute(job_id, policy, confirm)

    def _backup(self) -> BackupManager:
        if self._backup_manager is None:
            raise BackupError("备份服务未配置。")
        return self._backup_manager

    def _backup_status(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._backup().status()

    def _backup_start(self, payload: Mapping[str, Any]) -> dict[str, str]:
        _only_keys(payload, {"remove_local"})
        if "remove_local" not in payload or type(payload["remove_local"]) is not bool:
            raise DashboardError("必须明确选择是否释放本地空间。")
        return self._backup().start(remove_local=payload["remove_local"])

    def _backup_token_save(self, payload: Mapping[str, Any]) -> dict[str, bool]:
        _only_keys(payload, {"token"})
        if "token" not in payload:
            raise DashboardError("缺少交大云盘 UserToken。")
        save_user_token(payload["token"])
        on_saved = getattr(self._service, "notify_cloud_credentials_saved", None)
        if callable(on_saved):
            on_saved()
        return {"configured": True}

    @staticmethod
    def _backup_token_delete(payload: Mapping[str, Any]) -> dict[str, bool]:
        _empty_payload(payload)
        delete_user_token()
        return {"configured": False}

    def _knowledge_cloud_backup_status(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"refresh"})
        refresh = payload.get("refresh", False)
        if type(refresh) is not bool:
            raise DashboardError("刷新参数必须是布尔值。")
        return self._service.knowledge_cloud_backup_status(refresh=refresh)

    def _knowledge_cloud_backup_start(self, payload: Mapping[str, Any]) -> dict[str, str]:
        _empty_payload(payload)
        return self._service.knowledge_cloud_backup_start()

    def _knowledge_cloud_restore_start(self, payload: Mapping[str, Any]) -> dict[str, str]:
        _only_keys(payload, {"backup_name"})
        backup_name = payload.get("backup_name")
        if backup_name is not None:
            backup_name = _bounded_id(backup_name, limit=128, label="云端备份文件名")
        return self._service.knowledge_cloud_restore_start(backup_name=backup_name)

    def _deadlines(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"window"})
        window = payload.get("window", "7d")
        hours = (
            {"24h": 24, "7d": 168, "14d": 336}.get(window)
            if type(window) is str
            else None
        )
        if hours is None:
            raise DashboardError("截止时间筛选条件无效。")
        return {"items": self._service.deadlines(hours)}

    def _messages(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"kind"})
        return {"items": self._service.messages(_message_kind(payload))}

    def _mail_send_status(self, payload):
        _only_keys(payload, {"draft_id", "confirmation_token"})
        if payload:
            return self._service.mail_sender.status(
                _bounded_id(payload.get("draft_id"), limit=36, label="草稿标识"),
                _bounded_id(payload.get("confirmation_token"), limit=64, label="确认标识"))
        account = self._service._effective_settings().mail_account
        return {"account": account, "configured": bool(account and mail_password_saved(account)),
                "server": "mail.sjtu.edu.cn", "port": 465}

    def _mail_prepare(self, payload):
        _only_keys(payload, {"request_id", "to", "cc", "bcc", "subject", "body", "attachment_ids"})
        return self._service.mail_sender.prepare(self._service._effective_settings().mail_account, dict(payload))

    def _mail_attachment_pick(self, payload):
        _empty_payload(payload)
        if self._multi_file_picker is None:
            raise MailSendError("当前环境不支持多文件选择。")
        paths = self._multi_file_picker()
        if not paths: return {"cancelled": True, "attachments": []}
        if len(paths) > 20: raise MailSendError("一次最多选择20个附件。")
        imported = []
        try:
            for path in paths: imported.append(self._service.mail_sender.ingest_attachment(path))
            if sum(item["size"] for item in imported) > 20 * 1024 * 1024:
                raise MailSendError("附件总大小不能超过20MB。")
            return {"cancelled": False, "attachments": imported}
        except Exception:
            for item in imported: self._service.mail_sender.remove_attachment(item["id"])
            raise

    def _mail_attachment_upload(self, payload):
        _only_keys(payload, {"name", "content_base64"})
        return self._service.mail_sender.upload_attachment(payload.get("name"), payload.get("content_base64"))

    def _mail_attachment_remove(self, payload):
        _only_keys(payload, {"attachment_id"})
        return self._service.mail_sender.remove_attachment(payload.get("attachment_id"))

    def _mail_send(self, payload):
        _only_keys(payload, {"draft_id", "confirmation_token"})
        return self._service.mail_sender.send(self._service._effective_settings().mail_account,
            _bounded_id(payload.get("draft_id"), limit=36, label="草稿标识"),
            _bounded_id(payload.get("confirmation_token"), limit=64, label="确认标识"))

    def _message_reference(self, payload):
        _only_keys(payload, {"kind", "ref"})
        return self._service.message_reference(_message_kind(payload, allow_all=False), payload.get("ref"))

    def _message_archive(self, payload):
        _only_keys(payload, {"kind", "query", "offset", "limit"})
        return self._service.message_archive(_message_kind(payload), query=payload.get("query", ""),
                    offset=payload.get("offset", 0), limit=payload.get("limit", 60))

    def _message_detail(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"kind", "source_id"})
        if "kind" not in payload or "source_id" not in payload:
            raise DashboardError("消息详情参数不完整。")
        return self._service.message_detail(
            _message_kind(payload, allow_all=False), _source_id({"source_id": payload["source_id"]})
        )

    def _message_resource(self, payload: Mapping[str, Any]) -> dict[str, str]:
        _only_keys(payload, {"kind", "source_id", "resource_id"})
        if not {"kind", "source_id", "resource_id"}.issubset(payload):
            raise DashboardError("消息资源参数不完整。")
        return self._service.message_resource(
            _message_kind(payload, allow_all=False),
            _bounded_id(payload["source_id"], limit=255, label="消息标识"),
            _bounded_id(payload["resource_id"], limit=512, label="消息资源标识"),
        )

    def _mail_attachment_payload(
        self, payload: Mapping[str, Any]
    ) -> tuple[str, str]:
        _only_keys(payload, {"kind", "source_id", "attachment_id"})
        if not {"source_id", "attachment_id"}.issubset(payload):
            raise DashboardError("邮件附件参数不完整。")
        if "kind" in payload and _message_kind(payload, allow_all=False) != "email":
            raise DashboardError("邮件附件类型不正确。")
        return (
            _bounded_id(payload["source_id"], limit=255, label="消息标识"),
            _bounded_id(payload["attachment_id"], limit=512, label="附件标识"),
        )

    def _mail_attachment_open(self, payload: Mapping[str, Any]) -> dict[str, str]:
        source_id, attachment_id = self._mail_attachment_payload(payload)
        return self._service.open_mail_attachment(source_id, attachment_id)

    def _mail_attachment_reveal(self, payload: Mapping[str, Any]) -> dict[str, str]:
        source_id, attachment_id = self._mail_attachment_payload(payload)
        return self._service.reveal_mail_attachment(source_id, attachment_id)

    def _message_mark_read(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"kind", "ids", "all", "query"})
        kind = _message_kind(payload)
        mark_all = payload.get("all", False)
        if type(mark_all) is not bool:
            raise DashboardError("全部已读参数不正确。")
        has_ids = "ids" in payload
        if mark_all and has_ids:
            raise DashboardError("请选择消息标识列表或全部标已读。")
        if "all" in payload and not mark_all and not has_ids:
            raise DashboardError("全部已读参数不正确。")
        ids = _source_ids(payload["ids"]) if has_ids else None
        if "query" in payload:
            if not mark_all or has_ids:
                raise DashboardError("搜索范围已读参数不正确。")
            return self._service.message_archive_mark_read(kind, payload["query"])
        return self._service.message_mark_read(kind, ids)

    def _learning(self) -> DesktopLearningService:
        if self._learning_service is None:
            raise LearningServiceError("作业服务未配置；应用的其他功能仍可正常使用。")
        return self._learning_service

    @staticmethod
    def _assignment_ids(payload: Mapping[str, Any], extra: set[str] | None = None) -> tuple[int, int]:
        allowed = {"course_id", "assignment_id"} | (extra or set())
        _only_keys(payload, allowed)
        if not {"course_id", "assignment_id"}.issubset(payload):
            raise DashboardError("课程或作业标识缺失。")
        return (
            _positive_id(payload["course_id"], "课程标识"),
            _positive_id(payload["assignment_id"], "作业标识"),
        )

    def _assignments_list(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"category"})
        category = payload.get("category", "all")
        categories = {"all", "today", "upcoming", "overdue", "missing", "unsubmitted", "submitted", "pending_review", "graded"}
        if type(category) is not str or category not in categories:
            raise DashboardError("作业分类不正确。")
        return self._learning().assignments_list(category)

    def _assignment_detail(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        course_id, assignment_id = self._assignment_ids(payload)
        return self._learning().assignment_detail(course_id, assignment_id)

    def _assignment_can_submit(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        course_id, assignment_id = self._assignment_ids(payload, {"submission_type"})
        value = payload.get("submission_type")
        submission_type = None
        if value is not None:
            submission_type = _bounded_text(value, limit=80, label="提交类型")
            if submission_type not in {"online_text_entry", "online_url", "online_upload"}:
                raise DashboardError("提交类型不正确。")
        return self._learning().can_submit(course_id, assignment_id, submission_type)

    def _assignment_submit_text(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        course_id, assignment_id = self._assignment_ids(payload, {"text"})
        return self._learning().submit_text(
            course_id, assignment_id, _bounded_text(payload.get("text"), limit=200_000, label="文本内容")
        )

    def _assignment_submit_url(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        course_id, assignment_id = self._assignment_ids(payload, {"url"})
        return self._learning().submit_url(course_id, assignment_id, _safe_http_url(payload.get("url")))

    def _register_assignment_local_file(self, value: object) -> dict[str, Any]:
        raw = _validated_local_attachment_path(value)
        path = Path(raw).expanduser().resolve()
        try:
            is_file = path.is_file()
            size = path.stat().st_size if is_file else -1
        except OSError:
            raise DashboardError("拖入文件无效或无法读取。") from None
        if not is_file or size < 0 or size > 2 * 1024**3:
            raise DashboardError("拖入文件无效或超过 2 GiB。")
        normalized = str(path)
        self._picked_files.add(normalized)
        return {"cancelled": False, "path": normalized, "name": path.name, "size": size}

    def _assignment_pick_local_file(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        if self._file_picker is None:
            raise LearningServiceError("当前环境不支持本地文件选择。")
        selected = self._file_picker()
        if not selected:
            return {"cancelled": True}
        try:
            return self._register_assignment_local_file(selected)
        except DashboardError:
            raise DashboardError("所选文件无效或超过 2 GiB。")

    def _assignment_register_local_file(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"path", "drop_token"})
        raw = _validated_local_attachment_path(payload.get("path"))
        normalized = str(Path(raw).expanduser().resolve())
        drop_token = _bounded_text(
            payload.get("drop_token"), limit=128, label="拖放凭证"
        )
        if not _consume_native_drop_capability(normalized, drop_token):
            raise DashboardError("拖入文件凭证无效或已过期，请重新拖入文件。")
        return self._register_assignment_local_file(normalized)

    def _assignment_submit_local_file(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        course_id, assignment_id = self._assignment_ids(payload, {"path"})
        raw = _bounded_text(payload.get("path"), limit=4096, label="本地文件路径")
        path = str(Path(raw).expanduser().resolve())
        if path not in self._picked_files or not Path(path).is_file():
            raise DashboardError("请先通过安全文件选择器选择待提交文件。")
        self._picked_files.discard(path)
        return self._learning().submit_local_file(course_id, assignment_id, path)

    def _assignment_pan_list(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"remote_path", "page", "page_size"})
        path = _remote_path(payload.get("remote_path", []))
        page = payload.get("page", 1)
        page_size = payload.get("page_size", 50)
        if type(page) is not int or not 1 <= page <= 10_000:
            raise DashboardError("页码不正确。")
        if type(page_size) is not int or not 1 <= page_size <= 100:
            raise DashboardError("每页数量不正确。")
        return self._learning().pan_list(path, page, page_size)

    def _assignment_submit_cloud_file(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        course_id, assignment_id = self._assignment_ids(payload, {"remote_path"})
        path = _remote_path(payload.get("remote_path"), allow_root=False)
        return self._learning().submit_cloud_file(course_id, assignment_id, path)

    def _assignment_open_external(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        course_id, assignment_id = self._assignment_ids(payload)
        return self._learning().open_external_assignment(course_id, assignment_id)

    # ------------------------------------------------------------- 交大云盘
    def _drive(self) -> CloudDriveService:
        with self._drive_lock:
            if self._drive_service is None:
                learning = self._learning()
                self._drive_service = CloudDriveService(learning.pan_provider)
            return self._drive_service

    def _drive_space(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._drive().space()

    def _drive_list(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"path", "page", "page_size", "sort_by", "order", "query", "refresh"})
        path = _remote_segments(payload.get("path", []))
        page = payload.get("page", 1)
        page_size = payload.get("page_size", 20)
        sort_by = payload.get("sort_by", "name")
        order = payload.get("order", "asc")
        refresh = payload.get("refresh", False)
        if type(page) is not int or not 1 <= page <= 10_000:
            raise DashboardError("页码不正确。")
        if type(page_size) is not int or not 1 <= page_size <= 200:
            raise DashboardError("每页数量不正确。")
        if sort_by not in {"name", "modified", "size"} or order not in {"asc", "desc"}:
            raise DashboardError("排序参数不正确。")
        if type(refresh) is not bool:
            raise DashboardError("刷新参数不正确。")
        query = _bounded_text(payload.get("query", ""), limit=255, label="搜索词", allow_empty=True)
        return self._drive().list(
            path, page=page, page_size=page_size, sort_by=sort_by, order=order,
            query=query, refresh=refresh,
        )

    def _drive_info(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"path"})
        return self._drive().info(_remote_segments(payload.get("path"), allow_root=False))

    def _drive_mkdir(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"parent", "name"})
        parent = _remote_segments(payload.get("parent", []))
        return self._drive().create_folder(parent, payload.get("name"))

    def _drive_rename(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"path", "name", "is_directory"})
        path = _remote_segments(payload.get("path"), allow_root=False)
        is_directory = payload.get("is_directory", False)
        if type(is_directory) is not bool:
            raise DashboardError("云盘项目类型不正确。")
        return self._drive().rename(path, payload.get("name"), is_directory=is_directory)

    def _drive_transfer(self, payload: Mapping[str, Any], *, copy: bool) -> dict[str, Any]:
        _only_keys(payload, {"items", "destination"})
        entries = _drive_entries(payload.get("items"))
        destination = _remote_segments(payload.get("destination", []))
        return self._drive().transfer(entries, destination, copy=copy)

    def _drive_move(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self._drive_transfer(payload, copy=False)

    def _drive_copy(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self._drive_transfer(payload, copy=True)

    def _drive_delete(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"items"})
        return self._drive().delete(_drive_entries(payload.get("items")))

    def _drive_share_create(self, payload):
        _only_keys(payload, {"items", "expiry_days", "extraction_code", "can_preview", "can_download", "can_save"})
        entries = _drive_entries(payload.get("items"))
        return self._drive().create_share(entries,
            expiry_days=payload.get("expiry_days", 7), extraction_code=payload.get("extraction_code", ""),
            can_preview=payload.get("can_preview", True), can_download=payload.get("can_download", True),
            can_save=payload.get("can_save", False))

    def _drive_shares(self, payload):
        _only_keys(payload, {"page", "page_size"})
        page, size = payload.get("page", 1), payload.get("page_size", 20)
        if type(page) is not int or not 1 <= page <= 10000 or type(size) is not int or not 1 <= size <= 100:
            raise DashboardError("分享列表分页参数不正确。")
        return self._drive().list_shares(page=page, page_size=size)

    def _drive_share_delete(self, payload):
        _only_keys(payload, {"id"})
        return self._drive().delete_share(payload.get("id"))

    def _drive_register_upload(self, value: object, relative: tuple[str, ...] = ()) -> dict[str, Any]:
        raw = _validated_local_attachment_path(value)
        path = Path(raw).expanduser().resolve()
        try:
            metadata = path.stat()
            size = metadata.st_size
        except OSError:
            raise DashboardError("所选文件无效或无法读取。") from None
        if not stat.S_ISREG(metadata.st_mode) or size < 0:
            raise DashboardError("所选文件无效或无法读取。")
        normalized = str(path)
        with self._drive_lock:
            if len(self._drive_uploads) >= DRIVE_MAX_PENDING_UPLOADS:
                raise DashboardError("待上传文件过多，请先完成当前上传。")
            token = secrets.token_urlsafe(24)
            while token in self._drive_uploads:
                token = secrets.token_urlsafe(24)
            self._drive_uploads[token] = (normalized, size, metadata.st_dev, metadata.st_ino)
        return {
            "path": token,
            "name": path.name,
            "size": size,
            "too_large": size > 2 * 1024**3,
            "relative_dir": list(relative),
        }

    def _drive_upload_pick(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        if self._multi_file_picker is None:
            raise LearningServiceError("当前环境不支持本地文件选择。")
        selected = self._multi_file_picker()
        if not selected:
            return {"cancelled": True, "files": []}
        files = []
        skipped_count = 0
        for value in list(selected)[:200]:
            try:
                files.append(self._drive_register_upload(value))
            except DashboardError:
                skipped_count += 1
        return {"cancelled": False, "files": files, "skipped_count": skipped_count}

    def _drive_upload_pick_folder(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        if self._folder_picker is None:
            raise LearningServiceError("当前环境不支持选择文件夹。")
        selected = self._folder_picker()
        if not selected:
            return {"cancelled": True, "files": []}
        root = Path(_validated_local_attachment_path(selected)).expanduser().resolve()
        if not root.is_dir():
            raise DashboardError("所选文件夹无效。")
        files = []
        try:
            for path, relative in iter_folder_files(root):
                files.append(self._drive_register_upload(str(path), relative))
        except DashboardError:
            with self._drive_lock:
                for file in files:
                    self._drive_uploads.pop(file["path"], None)
            raise DashboardError(
                "文件夹中有文件无法读取，或待上传文件过多；本次未加入上传队列。"
            ) from None
        return {
            "cancelled": False,
            "folder": root.name,
            "files": files,
            "skipped_count": 0,
        }

    def _drive_upload_register(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"path", "drop_token"})
        raw = _validated_local_attachment_path(payload.get("path"))
        normalized = str(Path(raw).expanduser().resolve())
        drop_token = _bounded_text(payload.get("drop_token"), limit=128, label="拖放凭证")
        if not _consume_native_drop_capability(normalized, drop_token):
            raise DashboardError("拖入文件凭证无效或已过期，请重新拖入文件。")
        return self._drive_register_upload(normalized)

    def _drive_upload_release(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"tokens"})
        raw_tokens = payload.get("tokens")
        if not isinstance(raw_tokens, list) or len(raw_tokens) > DRIVE_MAX_PENDING_UPLOADS:
            raise DashboardError("待释放的上传凭证不正确。")
        tokens = [
            _bounded_text(value, limit=128, label="上传凭证")
            for value in raw_tokens
        ]
        released = 0
        with self._drive_lock:
            for token in tokens:
                if self._drive_uploads.pop(token, None) is not None:
                    released += 1
        return {"released": released}

    def _drive_upload(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"path", "parent", "conflict", "transfer_id", "relative_dir"})
        token = _bounded_text(payload.get("path"), limit=128, label="上传凭证")
        parent = _remote_segments(payload.get("parent", []))
        relative = _remote_segments(payload.get("relative_dir", []))
        conflict = payload.get("conflict", "ask")
        if conflict not in {"ask", "overwrite", "rename"}:
            raise DashboardError("同名处理方式不正确。")
        if len(parent) + len(relative) > 128:
            raise DashboardError("云盘路径过长。")
        transfer_id = _transfer_id(payload.get("transfer_id"))
        with self._drive_lock:
            authorization = self._drive_uploads.get(token)
            if authorization is None or token in self._drive_uploads_in_progress:
                raise DashboardError("请先通过上传按钮或拖放选择本地文件。")
            self._drive_uploads_in_progress.add(token)
        local, _registered_size, device, inode = authorization
        succeeded = False
        try:
            try:
                source_handle = open(local, "rb")
            except OSError:
                raise DashboardError("所选文件已变化或无法读取，请重新选择。") from None
            with source_handle:
                try:
                    metadata = os.fstat(source_handle.fileno())
                except OSError:
                    raise DashboardError("所选文件已变化或无法读取，请重新选择。") from None
                if (not stat.S_ISREG(metadata.st_mode)
                        or (metadata.st_dev, metadata.st_ino) != (device, inode)):
                    raise DashboardError("所选文件已变化或无法读取，请重新选择。")
                result = self._drive().upload(
                    local, parent + relative, conflict=conflict,
                    transfer_id=transfer_id, ensure_parent=bool(relative),
                    source_handle=source_handle,
                )
            succeeded = True
            return result
        finally:
            with self._drive_lock:
                self._drive_uploads_in_progress.discard(token)
                if succeeded:
                    self._drive_uploads.pop(token, None)

    def _drive_prepare_download(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"path", "transfer_id"})
        path = _remote_segments(payload.get("path"), allow_root=False)
        transfer_id = _transfer_id(payload.get("transfer_id"))
        if transfer_id is None:
            raise DashboardError("传输任务标识不正确。")
        drive = self._drive()
        with self._drive_lock:
            now = time.monotonic()
            for key, (pending, _path, created) in tuple(self._drive_pending_downloads.items()):
                if now - created > 300:
                    self._drive_pending_downloads.pop(key, None)
                    drive.transfers.finish(pending, "cancelled", "已取消")
            if len(self._drive_pending_downloads) >= 200:
                raise DashboardError("待下载任务过多，请稍后重试。")
            transfer = drive.transfers.start(transfer_id, kind="download", name=path[-1], total=None)
            self._drive_pending_downloads[transfer_id] = (transfer, path, now)
        return {"transfer_id": transfer_id}

    def _drive_download(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"path", "transfer_id", "save_mode"})
        path = _remote_segments(payload.get("path"), allow_root=False)
        transfer_id = _transfer_id(payload.get("transfer_id"))
        save_mode = payload.get("save_mode", "dialog")
        if save_mode not in ("dialog", "downloads"):
            raise DashboardError("下载保存方式不正确。")
        drive = self._drive()
        with self._drive_lock:
            pending = self._drive_pending_downloads.get(transfer_id or "")
            if pending is not None:
                transfer, pending_path, _created = pending
                if path != pending_path:
                    raise DashboardError("下载任务与选择的文件不匹配。")
                self._drive_pending_downloads.pop(transfer_id, None)
            elif transfer_id is not None:
                raise DashboardError("下载任务未准备或已过期，请重试。")
            else:
                transfer = drive.transfers.start(None, kind="download", name=path[-1], total=None)
        try:
            if transfer.cancel_event.is_set():
                raise TransferCancelled("传输已取消。")
            if save_mode == "downloads":
                directory = Path.home() / "Downloads"
                directory.mkdir(parents=True, exist_ok=True)
                destination = unique_local_path(directory, path[-1])
            else:
                if self._save_file_picker is None:
                    raise LearningServiceError("当前环境不支持选择下载位置。")
                destination = self._save_file_picker(safe_local_filename(path[-1]))
                if not destination:
                    drive.transfers.finish(transfer, "cancelled", "已取消")
                    return {"status": "cancelled"}
            if transfer.cancel_event.is_set():
                raise TransferCancelled("传输已取消。")
            selected = Path(_validated_local_attachment_path(str(destination))).expanduser()
            # Resolve the parent only. Following the final component would allow a
            # selected symlink to redirect the download to a different file.
            target = selected.parent.resolve() / selected.name
            result = drive.download(path, str(target), transfer_id=transfer_id, transfer=transfer)
        except BaseException as exc:
            if transfer.status == "running":
                status = "cancelled" if isinstance(exc, TransferCancelled) else "failed"
                drive.transfers.finish(transfer, status, "已取消" if status == "cancelled" else "下载失败")
            raise
        with self._drive_lock:
            self._drive_downloads[result["transfer_id"]] = str(target)
            while len(self._drive_downloads) > 50:
                self._drive_downloads.pop(next(iter(self._drive_downloads)))
        return result

    def _drive_reveal_download(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"transfer_id"})
        transfer_id = _transfer_id(payload.get("transfer_id"))
        with self._drive_lock:
            local = self._drive_downloads.get(transfer_id or "")
        if local is None or not Path(local).exists():
            raise DashboardError("下载文件已不存在或已被移动。")
        command = _desktop_open_command(Path(local), reveal=True)
        completed = self._command_runner(command, check=False)
        # explorer.exe /select, returns exit code 1 even on success.
        if command[0] != "explorer.exe" and getattr(completed, "returncode", 0) != 0:
            raise DashboardError("无法在文件管理器中显示下载文件。")
        return {"transfer_id": transfer_id, "status": "revealed"}

    def _drive_transfers(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return {"items": self._drive().transfers.snapshot()}

    def _drive_cancel(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"transfer_id"})
        transfer_id = _transfer_id(payload.get("transfer_id"))
        if transfer_id is None:
            raise DashboardError("传输任务标识不正确。")
        return self._drive().cancel(transfer_id)

    @staticmethod
    def _canvas_ids(value: object, label: str, *, maximum: int = 500) -> list[int]:
        if type(value) is not list or not 1 <= len(value) <= maximum:
            raise DashboardError(f"{label}列表不正确。")
        result: list[int] = []
        for item in value:
            normalized = _positive_id(item, label)
            if normalized not in result:
                result.append(normalized)
        return result

    def _ai_capabilities(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"page_id"})
        page_id = payload.get("page_id")
        if page_id is not None and (
            type(page_id) is not str or not 1 <= len(page_id) <= 40
        ):
            raise DashboardError("AI 能力页面不正确。")
        return self._service.ai_capabilities(page_id)

    def _capabilities(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"course_id"})
        course_id = payload.get("course_id")
        if course_id is not None:
            course_id = _positive_id(course_id, "课程标识")
        return self._service.capabilities(course_id)

    def _calendar(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"year", "month", "course_ids"})
        year = payload.get("year")
        month = payload.get("month")
        if type(year) is not int or not 2000 <= year <= 2100:
            raise DashboardError("日历年份不正确。")
        if type(month) is not int or not 1 <= month <= 12:
            raise DashboardError("日历月份不正确。")
        course_ids = payload.get("course_ids")
        if course_ids is not None:
            course_ids = self._canvas_ids(course_ids, "课程标识")
        return self._service.calendar(year, month, course_ids=course_ids)

    def _require_timetable(self) -> TimetableService:
        if getattr(self, "_timetable", None) is None:
            raise DashboardError("课表服务不可用。")
        return self._timetable

    def _jaccount_service(self):
        with self._service_lock():
            if getattr(self, "_jaccount", None) is None:
                self._jaccount = JAccountService()
            if getattr(self, "_timetable", None) is not None:
                self._timetable.jaccount = self._jaccount
            return self._jaccount

    def _campus_sso_service(self):
        with self._service_lock():
            if getattr(self, "_campus_sso", None) is None:
                self._campus_sso = CampusSSOService(APP_SUPPORT_DIR)
            return self._campus_sso

    def _campus_sso_status(self, payload):
        _empty_payload(payload)
        service = self._campus_sso_service()
        service.has_login()
        return service.status()

    def _campus_sso_login(self, payload):
        _empty_payload(payload)
        campus = self._campus_service()
        campus.prepare_login('default')
        sso = self._campus_sso_service()
        sso.enable_login()
        # 同步运行中原生宿主的代际，避免断开重连后新登录被旧代际拒绝。
        if callable(getattr(campus, 'sync_login_generation', None)):
            campus.sync_login_generation('default', sso.generation())
        # 从官方邮箱入口生成 jasjtumail 登录参数，不重用旧 returl/se。
        result = dict(campus.navigate('mail', 'default', 'url', 'https://mail.sjtu.edu.cn/'))
        supported = campus.supported is True
        result['supported'] = supported
        state = {}
        if getattr(campus, 'multi_context', False):
            child = campus.contexts.get(('default', 'mail'))
            if child is not None:
                with child.lock:
                    state = dict(child.states.get('default', {}))
        else:
            state = dict(getattr(campus, 'states', {}).get('default', {}))
        surface_mode = result.get('surface_mode', state.get('surface_mode'))
        placement = result.get('placement', state.get('placement'))
        result['presentation'] = ('detached' if surface_mode == 'window' or placement == 'detached'
            else 'embedded') if supported else 'unavailable'
        return result

    def _campus_sso_disconnect(self, payload):
        _empty_payload(payload)
        sso = self._campus_sso_service()
        result = sso.disconnect()
        from sjtu_learning_assistant.campus_web_session import CampusSessionCache
        try:
            cache_root = self._campus_browser.root if self._campus_browser is not None else sso.root
            CampusSessionCache(cache_root, 'default').clear_sso_cookies()
        except Exception:
            pass
        if self._campus_browser is not None and callable(getattr(self._campus_browser, 'sync_login_generation', None)):
            self._campus_browser.sync_login_generation('default', sso.generation(), clear_sso_cookies=True)
        return result

    def _campus_sso_connect(self, payload):
        _empty_payload(payload)
        service = self._campus_sso_service()
        if not service.has_login():
            raise CampusSSOError("请先在应用内完成一次校园登录。", "needs_login")
        from sjtu_learning_assistant.campus_cloud import CampusCloudPanProvider
        with CampusCloudPanProvider(campus_sso=service) as cloud:
            cloud.get_space_credentials()
        account = service.mail_account()
        # 身份由邮箱令牌确认；不会让设置中的旧账号影响当前授权。
        self._service.update_settings({"mail_account": account})
        service.retire_legacy_configuration()
        # 附件读取交给原有后台同步进程及其互斥机制，不阻塞配置窗口。
        return {"status": service.status(), "sync": self._service.trigger_sync(), "mail_count": 0}

    def _jaccount_contents(self):
        with self._service_lock():
            if getattr(self, "_jaccount_content", None) is None:
                self._jaccount_content = JAccountContent(self._jaccount_service(),
                    self._require_timetable(), self._service.engine)
            return self._jaccount_content

    def _jaccount_status(self, payload):
        _empty_payload(payload)
        return self._jaccount_service().status()

    def _jaccount_configure(self, payload):
        _only_keys(payload, {"client_id", "client_secret", "redirect_uri", "scopes"})
        return self._jaccount_service().configure(**payload)

    def _jaccount_validate_client(self, payload):
        _empty_payload(payload)
        return self._jaccount_service().validate_client()

    def _jaccount_diagnose(self, payload):
        _empty_payload(payload)
        return self._jaccount_service().diagnose()

    def _jaccount_disconnect(self, payload):
        _empty_payload(payload)
        return self._jaccount_service().disconnect()

    def _jaccount_authorize(self, payload):
        _empty_payload(payload)
        import webbrowser
        self._jaccount_service().check_authorization_entry()
        campus = self._campus_service()
        if campus.supported:
            campus.prepare_login('default')
            result = self._jaccount_service().begin_authorization(embedded=True)
            nav = dict(campus.navigate('mail', 'default', 'url', result['url']))
            state = {}
            if getattr(campus, 'multi_context', False):
                child = campus.contexts.get(('default', 'mail'))
                if child is not None:
                    with child.lock:
                        state = dict(child.states.get('default', {}))
            else:
                state = dict(getattr(campus, 'states', {}).get('default', {}))
            surface_mode = nav.get('surface_mode', state.get('surface_mode'))
            placement = nav.get('placement', state.get('placement'))
            presentation = 'detached' if surface_mode == 'window' or placement == 'detached' else 'embedded'
            return {"state": "authorizing", "site": "mail", "supported": True, "automatic_callback": True, "presentation": presentation}
        result = self._jaccount_service().begin_authorization()
        if not webbrowser.open(result["url"]):
            self._jaccount_service().close_callback()
            raise JAccountError("browser_unavailable", "无法打开登录浏览器，请检查默认浏览器设置。")
        return {"state": "authorizing", "automatic_callback": result["automatic_callback"], "presentation": "external"}

    def _jaccount_cancel(self, payload):
        _empty_payload(payload)
        return self._jaccount_service().cancel_authorization()

    def _jaccount_academics(self, payload):
        _empty_payload(payload)
        return self._jaccount_contents().academic_records()

    def _jaccount_complete(self, payload):
        _only_keys(payload, {"callback_url"})
        return self._jaccount_service().complete_authorization(payload.get("callback_url"))

    def _jaccount_sync(self, payload):
        _empty_payload(payload)
        return self._jaccount_contents().sync()

    def _jaccount_ablation(self, payload):
        _empty_payload(payload)
        return self._jaccount_contents().ablation()

    def _jaccount_mail_metadata(self, payload):
        _empty_payload(payload)
        return self._jaccount_contents().mail_metadata()

    def _timetable_status(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._require_timetable().status()

    def _timetable_schedule(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"startAt", "endAt"})
        try:
            start = datetime.fromisoformat(_bounded_text(payload.get("startAt"), limit=64, label="开始时间").replace("Z", "+00:00"))
            end = datetime.fromisoformat(_bounded_text(payload.get("endAt"), limit=64, label="结束时间").replace("Z", "+00:00"))
        except ValueError as exc:
            raise DashboardError("课表时间格式无效。") from exc
        return self._require_timetable().schedule(start, end)

    def _timetable_preview(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        if self._file_picker is None:
            raise DashboardError("当前环境不支持本地文件选择。")
        selected = self._file_picker()
        if not selected:
            return {"cancelled": True}
        return self._require_timetable().preview_local_file(selected)

    def _timetable_commit(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"previewId"})
        return self._require_timetable().commit_preview(_bounded_id(payload.get("previewId"), limit=32, label="预览标识"))

    def _timetable_sample(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._require_timetable().load_bundled_sample()

    def _timetable_import_ics(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        if self._ics_file_picker is None:
            raise DashboardError("当前环境不支持本地文件选择。")
        selected = self._ics_file_picker()
        if not selected:
            return {"cancelled": True}
        return self._require_timetable().import_ics_local_file(selected)

    def _gradebook(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"course_id"})
        return self._service.gradebook(_positive_id(payload.get("course_id"), "课程标识"))

    def _gradebook_export(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"course_id"})
        return self._service.gradebook_export(
            _positive_id(payload.get("course_id"), "课程标识")
        )

    @staticmethod
    def _roster_options(payload: Mapping[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        roles = payload.get("roles")
        allowed_roles = {"teacher", "ta", "student", "observer", "designer"}
        if roles is not None:
            if type(roles) is not list or not 1 <= len(roles) <= len(allowed_roles):
                raise DashboardError("课程角色筛选不正确。")
            if any(type(role) is not str or role not in allowed_roles for role in roles):
                raise DashboardError("课程角色筛选不正确。")
            result["roles"] = list(dict.fromkeys(roles))
        query = payload.get("query")
        if query is not None:
            result["query"] = _bounded_text(
                query, limit=160, label="成员搜索词", allow_empty=True
            )
        return result

    def _roster(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"course_id", "roles", "query"})
        return self._service.roster(
            _positive_id(payload.get("course_id"), "课程标识"),
            **self._roster_options(payload),
        )

    def _roster_export(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"course_id", "user_ids"})
        user_ids = payload.get("user_ids")
        if user_ids is not None:
            user_ids = self._canvas_ids(user_ids, "用户标识")
        return self._service.roster_export(
            _positive_id(payload.get("course_id"), "课程标识"), user_ids=user_ids
        )

    def _academic_export_reveal(self, payload: Mapping[str, Any]) -> dict[str, str]:
        _only_keys(payload, {"token"})
        token = _bounded_id(payload.get("token"), limit=255, label="导出文件标识")
        return self._service.reveal_academic_export(token)

    @staticmethod
    def _grading_ids(payload: Mapping[str, Any], extra: set[str]) -> tuple[int, int, int | None]:
        _only_keys(payload, {"course_id", "assignment_id", "student_id"} | extra)
        course_id = _positive_id(payload.get("course_id"), "课程标识")
        assignment_id = _positive_id(payload.get("assignment_id"), "作业标识")
        student_id = payload.get("student_id")
        return (
            course_id,
            assignment_id,
            _positive_id(student_id, "学生标识") if student_id is not None else None,
        )

    def _grading_submissions(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        course_id, assignment_id, student_id = self._grading_ids(payload, set())
        if student_id is not None:
            raise DashboardError("提交列表不接受学生标识。")
        return self._service.grading_submissions(course_id, assignment_id)

    def _grading(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        course_id, assignment_id, student_id = self._grading_ids(payload, set())
        return self._service.grading(course_id, assignment_id, student_id)

    def _grading_submission(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        course_id, assignment_id, student_id = self._grading_ids(payload, set())
        if student_id is None:
            raise DashboardError("缺少学生标识。")
        return self._service.grading_submission(course_id, assignment_id, student_id)

    def _grading_update(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        course_id, assignment_id, student_id = self._grading_ids(
            payload, {"grade", "comment"}
        )
        if student_id is None:
            raise DashboardError("缺少学生标识。")
        has_grade = "grade" in payload
        has_comment = "comment" in payload
        if not has_grade and not has_comment:
            raise DashboardError("评分和评论不能同时为空。")
        grade = payload.get("grade")
        if has_grade:
            if grade is not None and type(grade) not in {str, int, float}:
                raise DashboardError("评分格式不正确。")
            if type(grade) is float and not isfinite(grade):
                raise DashboardError("评分格式不正确。")
            if type(grade) is str:
                grade = _bounded_text(grade, limit=64, label="评分", allow_empty=True)
        comment = payload.get("comment")
        if has_comment:
            comment = _bounded_text(comment, limit=10_000, label="评论")
        return self._service.grading_update(
            course_id,
            assignment_id,
            student_id,
            grade=grade,
            comment=comment,
            set_grade=has_grade,
        )

    def _course_media(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"course_id", "limit"})
        limit = payload.get("limit", 5000)
        if type(limit) is not int or not 1 <= limit <= 5000:
            raise DashboardError("媒体数量限制不正确。")
        return self._service.course_media(
            _positive_id(payload.get("course_id"), "课程标识"), limit=limit
        )

    def _media_capabilities(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.media_capabilities()

    def _media_preview(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"source_id"})
        return self._service.media_preview(
            _bounded_id(payload.get("source_id"), limit=255, label="媒体标识")
        )

    def _video(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"source_id"})
        return self._service.video(
            _bounded_id(payload.get("source_id"), limit=255, label="媒体标识")
        )

    def _video_subtitles(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"source_id"})
        source_id = _bounded_id(
            payload.get("source_id"), limit=255, label="远程视频标识"
        )
        if re.fullmatch(r"sjtu-video:[1-9][0-9]{0,18}:[1-9][0-9]{0,18}", source_id) is None:
            raise DashboardError("远程视频标识不正确。")
        return self._service.video_subtitles(source_id)

    def _transcript_batch_start(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"course_id", "source_ids"})
        course_id = _positive_id(payload.get("course_id"), "课程标识")
        raw_source_ids = payload.get("source_ids")
        if type(raw_source_ids) is not list or not 1 <= len(raw_source_ids) <= 100:
            raise DashboardError("录像列表不正确。")
        source_ids: list[str] = list()
        for value in raw_source_ids:
            source_id = _bounded_id(value, limit=255, label="远程视频标识")
            match = re.fullmatch(
                r"sjtu-video:([1-9][0-9]{0,18}):[1-9][0-9]{0,18}", source_id
            )
            if match is None or int(match.group(1)) != course_id:
                raise DashboardError("所选录像不属于当前课程。")
            if source_id in source_ids:
                raise DashboardError("录像列表包含重复项目。")
            source_ids.append(source_id)
        return self._service.transcript_batch_start(course_id, source_ids)

    def _transcript_batch_get(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"batch_id"})
        return self._service.transcript_batch_get(
            _transcript_id(payload.get("batch_id"), "字幕批次标识")
        )

    def _playback_payload(self, payload, *, timed=True, with_seq=False):
        keys = {"course_id", "source_id"}
        if timed:
            keys |= {"position_seconds", "playback_rate"}
        if with_seq:
            keys.add("seq")
        _only_keys(payload, keys)
        course_id = _positive_id(payload.get("course_id"), "课程标识")
        source_id = _bounded_id(payload.get("source_id"), limit=255, label="远程视频标识")
        if re.fullmatch(r"sjtu-video:[1-9][0-9]{0,18}:[1-9][0-9]{0,18}", source_id) is None:
            raise DashboardError("远程视频标识不正确。")
        if not timed:
            return course_id, source_id
        position, rate = payload.get("position_seconds", 0), payload.get("playback_rate", 1)
        for value, minimum, maximum in ((position, 0, 86400), (rate, 0.25, 4)):
            if type(value) not in (int, float) or not isfinite(value) or not minimum <= value <= maximum:
                raise DashboardError("视频播放位置或速度不正确。")
        if with_seq:
            seq = payload.get("seq")
            if type(seq) is not int or not 0 <= seq <= 9_007_199_254_740_991:
                raise DashboardError("播放更新序号不正确。")
            return course_id, source_id, position, rate, seq
        return course_id, source_id, position, rate

    def _transcript_playback_prepare(self, payload):
        return self._service.transcript_playback_prepare(*self._playback_payload(payload))

    def _transcript_playback_update(self, payload):
        return self._service.transcript_playback_update(*self._playback_payload(payload, with_seq=True))

    def _transcript_learning_segments(self, payload):
        return self._service.transcript_learning_segments(*self._playback_payload(payload, timed=False))

    def _transcript_jobs(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"course_id"})
        course_id = payload.get("course_id")
        if course_id is not None:
            course_id = _positive_id(course_id, "课程标识")
        return self._service.transcript_jobs(course_id)

    def _transcript_retry(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"job_id"})
        return self._service.transcript_retry(
            _transcript_id(payload.get("job_id"), "字幕任务标识")
        )

    def _transcript_lesson_notes_retry(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"source_id", "request_id", "content_recovery"})
        source_id = payload.get("source_id")
        try:
            parse_remote_source_id(source_id)
        except (ValueError, TypeError, SJTUVideoError):
            raise DashboardError("录播来源标识不正确。") from None
        request_id = _bounded_text(payload.get("request_id"), limit=128, label="讲稿恢复请求标识")
        content_recovery = payload.get("content_recovery", False)
        if type(content_recovery) is not bool:
            raise DashboardError("讲稿内容恢复选项必须是布尔值。")
        return self._service.transcript_lesson_notes_retry(
            source_id, request_id, content_recovery=content_recovery,
        )

    def _transcript_cancel(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"batch_id", "job_id"})
        has_batch = "batch_id" in payload
        has_job = "job_id" in payload
        if has_batch == has_job:
            raise DashboardError("必须且只能指定一个待取消任务。")
        return self._service.transcript_cancel(
            batch_id=_transcript_id(payload.get("batch_id"), "字幕批次标识") if has_batch else None,
            job_id=_transcript_id(payload.get("job_id"), "字幕任务标识") if has_job else None,
        )

    def _transcript_artifacts(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"job_id"})
        return self._service.transcript_artifacts(
            _transcript_id(payload.get("job_id"), "字幕任务标识")
        )

    def _transcript_v2_artifacts(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"job_id"})
        return self._service.transcript_v2_artifacts(
            _transcript_id(payload.get("job_id"), "字幕任务标识")
        )

    def _transcript_artifact_read(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"artifact_id"})
        return self._service.transcript_artifact_read(_artifact_id(payload.get("artifact_id")))

    def _transcript_v2_artifact_read(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"artifact_id"})
        return self._service.transcript_v2_artifact_read(
            _v2_artifact_id(payload.get("artifact_id"))
        )

    def _transcript_artifact_reveal(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"artifact_id"})
        return self._service.transcript_artifact_reveal(_artifact_id(payload.get("artifact_id")))

    def _video_slides_pdf(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"source_id"})
        source_id = _bounded_id(
            payload.get("source_id"), limit=255, label="远程视频标识"
        )
        if re.fullmatch(r"sjtu-video:[1-9][0-9]{0,18}:[1-9][0-9]{0,18}", source_id) is None:
            raise DashboardError("远程视频标识不正确。")
        return self._service.video_slides_pdf(source_id)

    def _video_slides_metadata(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"source_id"})
        source_id = _bounded_id(
            payload.get("source_id"), limit=255, label="远程视频标识"
        )
        if re.fullmatch(r"sjtu-video:[1-9][0-9]{0,18}:[1-9][0-9]{0,18}", source_id) is None:
            raise DashboardError("远程视频标识不正确。")
        return self._service.video_slides_metadata(source_id)

    def _video_slide_image(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"source_id", "page_index"})
        source_id = _bounded_id(
            payload.get("source_id"), limit=255, label="远程视频标识"
        )
        page_index = payload.get("page_index")
        if re.fullmatch(r"sjtu-video:[1-9][0-9]{0,18}:[1-9][0-9]{0,18}", source_id) is None:
            raise DashboardError("远程视频标识不正确。")
        if type(page_index) is not int or not 0 <= page_index < 200:
            raise DashboardError("课件页码不正确。")
        return self._service.video_slide_image(source_id, page_index)

    def _video_screenshot_pdf(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _only_keys(payload, {"source_id", "interval_seconds"})
        interval = payload.get("interval_seconds", 60)
        if type(interval) is not int or not 1 <= interval <= 3600:
            raise DashboardError("截图间隔必须在 1 到 3600 秒之间。")
        return self._service.video_screenshot_pdf(
            _bounded_id(payload.get("source_id"), limit=255, label="媒体标识"),
            interval,
        )

    def _debug_bundle_export(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        if self._save_file_picker is None or self._diagnostic_bundle is None:
            raise DiagnosticBundleError("当前环境不支持导出调试包。")
        destination = self._save_file_picker(default_bundle_filename())
        if not destination:
            return dict(status="cancelled")
        return self._diagnostic_bundle.export(destination)

    def _update_discover(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.update_discover()

    def _update_check(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        # No URL, path, asset or install flag is accepted from the renderer.
        _empty_payload(payload)
        return self._service.update_check()

    def _update_status(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        updater = getattr(self._service, "automatic_updater", None)
        return updater.status() if updater else dict(phase="idle", message="开发环境不自动安装。")

    def _update_cancel(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        updater = getattr(self._service, "automatic_updater", None)
        if not updater:
            raise DashboardError("当前环境不支持自动安装。")
        return updater.cancel()

    def _update_reveal(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        updater = getattr(self._service, 'automatic_updater', None)
        if updater is None:
            raise DashboardError('安装包尚未下载。')
        from sjtu_learning_assistant.update_service import UpdateServiceError
        try:
            path = updater.ready_package()
            command = _desktop_open_command(path, reveal=True)
            result = self._command_runner(command, check=False)
            if getattr(result, 'returncode', 0) != 0:
                raise DashboardError('无法打开安装包所在文件夹，请到桌面查找安装包。')
        except UpdateServiceError as exc:
            raise DashboardError(str(exc)) from None
        except OSError:
            raise DashboardError('无法打开安装包所在文件夹，请到桌面查找安装包。') from None
        return dict(status='revealed', file_name=path.name)

    def _mcp_config(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        _empty_payload(payload)
        return self._service.mcp_config()

    def _open_external(self, payload: Mapping[str, Any]) -> dict[str, str]:
        _only_keys(payload, {"url"})
        value = payload.get("url")
        if not isinstance(value, str):
            raise DashboardError("链接不正确。")
        return self._service.open_external(value)

    def _sync_automation_status(self):
        scheduler = self._sync_scheduler
        return {"enabled": bool(scheduler and scheduler._thread and scheduler._thread.is_alive()), "interval_seconds": scheduler.interval_seconds if scheduler else None}

    def invoke(self, action: str, payload: object = None) -> dict[str, Any]:
        """The only public Bridge method exposed to JavaScript."""
        try:
            if type(action) is not str or len(action) > 80:
                return {
                    "ok": False,
                    "error": {"code": "not_allowed", "message": "不支持的操作。"},
                }
            handler = self._handlers.get(action)
            if handler is None:
                return {
                    "ok": False,
                    "error": {"code": "not_allowed", "message": "不支持的操作。"},
                }
            result = handler(_require_payload(payload))
            return {"ok": True, "data": result}
        except (
            DashboardError,
            CampusWebError,
            MailSendError,
            AcademicFeatureError,
            ArchiveError,
            BackupError,
            CloudArchiveError,
            RestoreError,
            MediaFeatureError,
            UpdateServiceError,
            DiagnosticBundleError,
            SettingsError,
            LearningServiceError,
            AssignmentServiceError,
            CanvasError,
            CloudStorageError,
            TimetableError,
            JAccountError,
            CampusSSOError,
            MailCheckError,
            NativeCalendarError,
            CalendarExportError,
        ) as exc:
            # The 交大云盘 page branches on auth/not-found/conflict/network; other pages keep
            # the historical generic code.
            code = (
                cloud_error_code(exc)
                if (action.startswith("drive_") or action.startswith("knowledge_cloud_"))
                and isinstance(exc, CloudStorageError)
                else exc.category if action.startswith("shuiyuan_") and isinstance(exc, CampusWebError)
                else exc.code if isinstance(exc, (JAccountError, CampusSSOError)) else "operation_failed"
            )
            if (action == "ai_chat_stream_start" and isinstance(exc, DashboardError)
                    and exc.category in {"resume_cancelled", "resume_unavailable"}):
                return {"ok": False, "error": {
                    "code": exc.category, "message": safe_message(exc), "retryable": False,
                }}
            return {
                "ok": False,
                "error": {"code": code, "message": safe_message(exc)},
            }
        except SQLAlchemyError:
            return {
                "ok": False,
                "error": {"code": "database_unavailable", "message": "本地数据库暂时不可用。"},
            }
        except Exception:
            # The renderer only receives a generic message; keep the traceback
            # in the local desktop log so field failures stay diagnosable.
            LOGGER.exception("桥接操作失败: action=%s", action)
            return {
                "ok": False,
                "error": {
                    "code": "internal_error",
                    "message": "操作失败；未显示底层异常，请稍后重试。",
                },
            }


class DesktopScheduler:
    """Runs a task every 15 minutes; the service owns sync de-duplication."""

    def __init__(
        self,
        task: Callable[[], Any],
        *,
        interval_seconds: float = SYNC_INTERVAL_SECONDS,
    ) -> None:
        self._task = task
        self.interval_seconds = interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="sjtu-sync-scheduler",
            daemon=True,
        )
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            try:
                self._task()
            except Exception:
                # A scheduler failure must not terminate the UI. Errors are visible
                # through sync_status without exposing exception details; keep the
                # traceback in the desktop log for support diagnostics.
                LOGGER.exception("计划同步任务执行失败")
                continue

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)


def _notify_database_recovery(engine, *, sender=None) -> None:
    recovery = database_recovery_result(engine)
    if recovery is None or not recovery.requires_notice:
        return
    message = recovery.user_message()
    if sys.stderr is not None:
        print(f"警告：{message}", file=sys.stderr)
    try:
        (sender or default_notification_sender()).send(
            "SJTU Learning Assistant",
            "本地数据库已自动恢复",
            message,
        )
    except NotificationError:
        pass


def _enable_macos_window_material(window: object) -> None:
    """Restore native shadow and a unified titlebar over pywebview vibrancy.

    Keep a faint dynamic window background instead of a fully clear NSWindow.
    A clear window can disappear from the macOS compositor after switching
    between Aqua and Dark Aqua while its WebKit view remains alive.
    """
    if sys.platform != "darwin" or window is None:
        return
    try:
        import AppKit  # type: ignore[import-not-found]
        from PyObjCTools import AppHelper  # type: ignore[import-not-found]
    except ImportError:
        return

    def apply_material() -> None:
        try:
            native = getattr(window, "native", None)
            if native is None:
                return
            native.setOpaque_(False)
            material_base = AppKit.NSColor.windowBackgroundColor()
            native.setBackgroundColor_(material_base.colorWithAlphaComponent_(0.08))
            native.setHasShadow_(True)
            native.setTitlebarAppearsTransparent_(True)
            native.setTitleVisibility_(AppKit.NSWindowTitleHidden)
            native.setMovableByWindowBackground_(False)
        except (AttributeError, RuntimeError):
            # Visual polish must never block the application from starting.
            return

    AppHelper.callAfter(apply_material)


NATIVE_FILE_DROP_EVENT = "sjtu-native-file-drop"
NATIVE_DROP_CAPABILITY_TTL_SECONDS = 15.0
_MACOS_NATIVE_DROP_HOOK_INSTALLED = False
_NATIVE_DROP_CAPABILITY_LOCK = threading.Lock()
_NATIVE_DROP_CAPABILITIES: dict[str, tuple[str, float]] = {}


def _authorize_native_drop_paths(paths: tuple[str, ...]) -> list[dict[str, str]]:
    """Mint short-lived, single-use capabilities for OS-validated drop paths."""
    now = time.monotonic()
    result: list[dict[str, str]] = []
    with _NATIVE_DROP_CAPABILITY_LOCK:
        for token, (_path, expires_at) in tuple(_NATIVE_DROP_CAPABILITIES.items()):
            if expires_at < now:
                _NATIVE_DROP_CAPABILITIES.pop(token, None)
        for raw in paths:
            normalized = str(Path(raw).expanduser().resolve())
            token = secrets.token_urlsafe(32)
            _NATIVE_DROP_CAPABILITIES[token] = (
                normalized,
                now + NATIVE_DROP_CAPABILITY_TTL_SECONDS,
            )
            result.append({"path": normalized, "drop_token": token})
    return result


def _consume_native_drop_capability(path: str, token: str) -> bool:
    """Consume a capability only when it authorizes this exact local path."""
    now = time.monotonic()
    with _NATIVE_DROP_CAPABILITY_LOCK:
        authorization = _NATIVE_DROP_CAPABILITIES.pop(token, None)
    if authorization is None:
        return False
    authorized_path, expires_at = authorization
    return expires_at >= now and authorized_path == path


# pywebview 5.x copies ``pywebviewFullPath`` from page JavaScript and only
# overwrites it when the file name matches a natively queued drop, so a page
# script can forge it. On Windows (the shipped DOM-bridge platform) capability
# tokens are therefore minted only for paths the native backend itself queued.
_REQUIRE_NATIVE_DROP_RECORD = sys.platform == "win32"
_NATIVE_DROP_TRUST_LOCK = threading.Lock()
_NATIVE_DROP_TRUSTED_PATHS: dict[str, float] = {}


def _native_drop_trust_key(value: object) -> str | None:
    if type(value) is not str or not value or "\x00" in value:
        return None
    try:
        return os.path.normcase(str(Path(value).expanduser().resolve()))
    except (OSError, RuntimeError, ValueError):
        return None


def _record_trusted_native_drop_paths(entries: object) -> None:
    """Remember paths written to pywebview's drop queue by native code only."""
    now = time.monotonic()
    keys: list[str] = []
    try:
        items = list(entries)[:20]  # type: ignore[call-overload]
    except TypeError:
        return
    for item in items:
        if isinstance(item, (list, tuple)) and len(item) >= 2 and isinstance(item[1], str):
            raw = str(item[1])
            # GTK/Qt keep file-URL escapes; pywebview unquotes when joining.
            for candidate in {raw, unquote(raw)}:
                key = _native_drop_trust_key(candidate)
                if key is not None:
                    keys.append(key)
    if not keys:
        return
    with _NATIVE_DROP_TRUST_LOCK:
        for key, expires_at in tuple(_NATIVE_DROP_TRUSTED_PATHS.items()):
            if expires_at < now:
                _NATIVE_DROP_TRUSTED_PATHS.pop(key, None)
        for key in keys:
            _NATIVE_DROP_TRUSTED_PATHS[key] = now + NATIVE_DROP_CAPABILITY_TTL_SECONDS
        while len(_NATIVE_DROP_TRUSTED_PATHS) > 64:
            _NATIVE_DROP_TRUSTED_PATHS.pop(next(iter(_NATIVE_DROP_TRUSTED_PATHS)))


def _take_trusted_native_drop_paths(paths: tuple[str, ...]) -> tuple[str, ...]:
    """Return only natively queued paths, consuming each record once."""
    if not _REQUIRE_NATIVE_DROP_RECORD:
        return paths
    now = time.monotonic()
    result: list[str] = []
    with _NATIVE_DROP_TRUST_LOCK:
        for path in paths:
            key = _native_drop_trust_key(path)
            expires_at = _NATIVE_DROP_TRUSTED_PATHS.pop(key, None) if key else None
            if expires_at is not None and expires_at >= now:
                result.append(path)
    return tuple(result)


class _TrustedNativeDropQueue(list):
    """pywebview 5.x native backends append with ``_dnd_state['paths'] += files``."""

    def __iadd__(self, other):  # type: ignore[override]
        _record_trusted_native_drop_paths(other)
        return super().__iadd__(other)


def _install_trusted_native_drop_queue() -> dict[str, object] | None:
    try:
        from webview.dom import _dnd_state  # type: ignore[import-not-found]
    except (ImportError, AttributeError):
        return None
    if not isinstance(_dnd_state, dict):
        return None
    queue = _dnd_state.get("paths")
    if not isinstance(queue, _TrustedNativeDropQueue):
        _dnd_state["paths"] = _TrustedNativeDropQueue(queue if isinstance(queue, list) else ())
    return _dnd_state


def _macos_dragged_file_paths(
    sender: object,
    *,
    url_class: object,
    file_urls_only_key: object,
    true_value: object = True,
) -> tuple[str, ...]:
    """Extract regular files straight from the native Finder pasteboard."""
    try:
        if sender.draggingSource() is not None:
            return ()
        pasteboard = sender.draggingPasteboard()
        urls = pasteboard.readObjectsForClasses_options_(
            [url_class], {file_urls_only_key: true_value}
        ) or []
    except (AttributeError, RuntimeError):
        return ()
    result: list[str] = []
    for url in urls[:20]:
        try:
            absolute = str(url.filePathURL().absoluteString())
        except (AttributeError, RuntimeError):
            continue
        parsed = urlparse(absolute)
        if parsed.scheme != "file" or parsed.netloc not in {"", "localhost"}:
            continue
        path = Path(unquote(parsed.path))
        try:
            is_file = path.is_file()
        except OSError:
            continue
        if is_file and str(path) not in result:
            result.append(str(path))
    return tuple(result)


def _install_macos_native_file_drop_hook() -> bool:
    """Dispatch Finder paths from WKWebView before pywebview joins by filename."""
    global _MACOS_NATIVE_DROP_HOOK_INSTALLED
    if sys.platform != "darwin":
        return False
    if _MACOS_NATIVE_DROP_HOOK_INSTALLED:
        return True
    from sjtu_learning_assistant.native_file_paste import install_macos_file_paste
    install_macos_file_paste(_authorize_native_drop_paths)
    try:
        import AppKit  # type: ignore[import-not-found]
        from webview.platforms.cocoa import BrowserView  # type: ignore[import-not-found]

        host_class = BrowserView.WebKitHost
        original = host_class.performDragOperation_
    except (ImportError, AttributeError, RuntimeError):
        return False

    def perform_drag_operation(host: object, sender: object) -> object:
        paths = _macos_dragged_file_paths(
            sender,
            url_class=AppKit.NSURL,
            file_urls_only_key=AppKit.NSPasteboardURLReadingFileURLsOnlyKey,
            true_value=AppKit.NSNumber.numberWithBool_(True),
        )
        result = original(host, sender)
        if paths:
            event_name = json.dumps(NATIVE_FILE_DROP_EVENT)
            files = _authorize_native_drop_paths(paths)
            # Keep the historical paths contract for AIChatView alongside the
            # capability tokens used by the assignment workspace.
            detail = json.dumps({"paths": list(paths), "files": files}, ensure_ascii=False)
            script = (
                "window.setTimeout(function(){window.dispatchEvent(new CustomEvent("
                f"{event_name}, {{detail: {detail}}}));}}, 0);"
            )
            try:
                host.evaluateJavaScript_completionHandler_(script, None)
            except (AttributeError, RuntimeError):
                pass
        return result

    try:
        host_class.performDragOperation_ = perform_drag_operation
    except (AttributeError, RuntimeError, TypeError):
        return False
    _MACOS_NATIVE_DROP_HOOK_INSTALLED = True
    return True


def _native_file_drop_paths(
    event: object,
    pending_native_paths: object = (),
) -> tuple[str, ...]:
    """Read OS-validated paths populated by pywebview's native drop handler."""
    result: list[str] = []

    def add_path(value: object) -> None:
        if len(result) >= 20:
            return
        if type(value) is not str or not value or "\x00" in value:
            return
        path = Path(value)
        try:
            is_file = path.is_file()
        except OSError:
            return
        if not is_file:
            return
        normalized = str(path)
        if normalized not in result:
            result.append(normalized)

    if isinstance(event, Mapping):
        transfer = event.get("dataTransfer")
        files = transfer.get("files") if isinstance(transfer, Mapping) else None
        if isinstance(files, list):
            for item in files[:20]:
                if isinstance(item, Mapping):
                    add_path(item.get("pywebviewFullPath"))

    # Cocoa records every Finder path before serializing the DOM event. Its
    # filename-based join can fail for downloaded files whose display name and
    # JavaScript File.name differ, so consume the remaining native queue too.
    if isinstance(pending_native_paths, list):
        for item in pending_native_paths[:20]:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                add_path(item[1])
    return tuple(result)


def _windows_drop_script_host(window: object):
    from System import Action
    from webview.platforms.winforms import BrowserView

    form = BrowserView.instances.get(window.uid)
    if form is None:
        raise RuntimeError("文件拖放窗口已关闭")
    return form, Action


class _WindowsDropScriptBridge:
    """仅供文件拖放使用；不进入 pywebview 5.4 的同步 JS semaphore。"""
    def __init__(self, window, stopped, on_close, *, timeout=5.0):
        self.window, self.stopped, self.on_close = window, stopped, on_close
        self.timeout = timeout
        self.lock = threading.RLock()
        self.current = None
        self.form = None
        self.closing_handler = None

    def _native_closing(self, _sender, args):
        # pywebview 的退出保护先执行；被拒绝的退出不能停掉仍可用的拖放。
        try:
            if not args.Cancel:
                self.on_close()
        except Exception:
            LOGGER.warning("文件拖放关闭回调未完成。")

    def close(self):
        self.stopped.set()
        with self.lock:
            if self.current is not None:
                self.current["submitted"].set()
            form, handler = self.form, self.closing_handler
            self.form = self.closing_handler = None
        if form is not None and handler is not None:
            try:
                form.FormClosing -= handler
            except Exception:
                pass

    def evaluate_js(self, script):
        if self.stopped.is_set():
            raise RuntimeError("文件拖放已停止")
        request = {"submitted": threading.Event(), "task": None, "error": None}
        deadline = time.monotonic() + self.timeout
        with self.lock:
            if self.stopped.is_set():
                raise RuntimeError("文件拖放已停止")
            form, action = _windows_drop_script_host(self.window)
            if self.form is None:
                self.form = form
                self.closing_handler = self._native_closing
                form.FormClosing += self.closing_handler
            self.current = request
        wrapped = (
            "(function(){var value;try{value=eval(" + json.dumps(script) + ");}"
            "catch(error){value={__sjtuDropError:true};}"
            "return window.pywebview.stringify(value);})()"
        )

        def dispatch():
            # CLR/UI 委托中的所有异常必须留在此边界内；没有 Task Python continuation。
            try:
                with self.lock:
                    if self.stopped.is_set():
                        return
                    if form.IsDisposed or form.Disposing:
                        raise RuntimeError("文件拖放窗口已关闭")
                    control = form.browser.webview
                    if control.IsDisposed or control.Disposing:
                        raise RuntimeError("文件拖放浏览器已关闭")
                    request["task"] = control.ExecuteScriptAsync(wrapped)
            except Exception:
                request["error"] = RuntimeError("文件拖放脚本提交失败")
            finally:
                request["submitted"].set()

        try:
            form.BeginInvoke(action(dispatch))
            while not self.stopped.is_set():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self.close()
                    raise RuntimeError("文件拖放脚本等待超时")
                if not request["submitted"].is_set():
                    request["submitted"].wait(min(0.05, remaining))
                    continue
                if request["error"] is not None:
                    raise request["error"]
                task = request["task"]
                if task is None:
                    raise RuntimeError("文件拖放脚本未提交")
                if task.IsCompleted:
                    if task.IsCanceled:
                        raise RuntimeError("文件拖放脚本已取消")
                    if task.IsFaulted:
                        _ = task.Exception  # 观察 managed fault；绝不读取 faulted Task.Result。
                        raise RuntimeError("文件拖放脚本执行失败")
                    value = json.loads(str(task.Result))
                    if isinstance(value, str):
                        value = json.loads(value)
                    if isinstance(value, dict) and value.get("__sjtuDropError"):
                        raise RuntimeError("文件拖放脚本执行失败")
                    if self.stopped.is_set():
                        raise RuntimeError("文件拖放已停止")
                    return value
                self.stopped.wait(min(0.05, remaining))
            raise RuntimeError("文件拖放已停止")
        finally:
            with self.lock:
                if self.current is request:
                    self.current = None


class _WindowsDropWindow:
    def __init__(self, window, scripts):
        self.window, self.scripts = window, scripts

    def __getattr__(self, name):
        return getattr(self.window, name)

    def evaluate_js(self, script):
        return self.scripts.evaluate_js(script)


class _WindowsNativeDropWorker:
    """单窗口可选拖放队列；原生 JS 等待不占用 pywebview 的非 daemon 回调。"""
    def __init__(self, window: object) -> None:
        self.window = window
        self.closed = threading.Event()
        self.lock = threading.RLock()
        self.pending = thread_queue.Queue(maxsize=8)
        self.scripts = _WindowsDropScriptBridge(window, self.closed, self.close)
        self.initialization_attempts = 0
        self.initialized = False
        self.thread = threading.Thread(target=self._run, name="sjtu-native-drop", daemon=True)
        closed = getattr(getattr(window, "events", None), "closed", None)
        if closed is not None:
            closed += self.close

    def start(self) -> None:
        if not self.closed.is_set():
            self.thread.start()

    def close(self, *_args) -> None:
        self.closed.set()
        self.scripts.close()
        with self.lock:
            while True:
                try:
                    self.pending.get_nowait()
                except thread_queue.Empty:
                    break
            try:
                self.pending.put_nowait(None)
            except thread_queue.Full:
                pass
            document = getattr(self.window, "_sjtu_drop_document", None)
            handler = getattr(self.window, "_sjtu_drop_handler", None)
            if document is not None and handler is not None:
                callbacks = getattr(document, "_event_handlers", {}).get("drop", [])
                if handler in callbacks:
                    callbacks.remove(handler)
                    from webview.dom import _dnd_state
                    _dnd_state["num_listeners"] = max(0, _dnd_state["num_listeners"] - 1)
                getattr(document, "_event_handler_ids", {}).pop(handler, None)
                items = getattr(getattr(document.events, "drop", None), "_items", [])
                if handler in items:
                    items.remove(handler)
                elements = getattr(getattr(self.window, "dom", None), "_elements", {})
                if elements.get("document") is document and not any(
                    getattr(document, "_event_handlers", {}).values()
                ):
                    elements.pop("document", None)
            for name in ("_sjtu_drop_document", "_sjtu_drop_handler"):
                if hasattr(self.window, name):
                    delattr(self.window, name)
        if self.thread.is_alive() and threading.current_thread() is not self.thread:
            self.thread.join(timeout=1.0)
        with self.lock:
            while True:
                try:
                    self.pending.get_nowait()
                except thread_queue.Empty:
                    break

    def submit(self, script: str) -> bool:
        with self.lock:
            if _native_drop_cancelled(self.window):
                return False
            try:
                self.pending.put_nowait(script)
                return True
            except thread_queue.Full:
                return False

    def document(self):
        from webview.dom.element import Element
        return Element(_WindowsDropWindow(self.window, self.scripts), "document")

    def _run(self) -> None:
        try:
            if _native_drop_cancelled(self.window):
                return
            for attempt in range(3):
                if _native_drop_cancelled(self.window):
                    return
                self.initialization_attempts = attempt + 1
                try:
                    result = _install_native_file_drop_bridge(self.window)
                    self.initialized = result is not False
                except Exception:
                    self.initialized = False
                if self.initialized:
                    break
                LOGGER.warning("Windows 文件拖放初始化未完成；可使用文件选择按钮。")
                loaded = getattr(getattr(self.window, "events", None), "loaded", None)
                is_loaded = getattr(loaded, "is_set", None)
                # 只重试已加载页面的短暂宿主/JS失败。超时关闭、未加载页面和
                # 部分注册监听不再重试，防止延长等待或叠加监听。
                if (attempt == 2 or _native_drop_cancelled(self.window) or loaded is None
                        or callable(is_loaded) and not is_loaded()
                        or hasattr(self.window, "_sjtu_drop_handler")):
                    break
                if self.closed.wait(.25):
                    return
            while not _native_drop_cancelled(self.window):
                script = self.pending.get()
                if script is None or _native_drop_cancelled(self.window):
                    return
                try:
                    self.scripts.evaluate_js(script)
                except Exception:
                    LOGGER.warning("文件拖放事件转发失败。")
        finally:
            self.scripts.close()


def _native_drop_cancelled(window: object) -> bool:
    worker = getattr(window, "_sjtu_native_drop_worker", None)
    if worker is not None and worker.closed.is_set():
        return True
    closed = getattr(getattr(window, "events", None), "closed", None)
    is_set = getattr(closed, "is_set", None)
    return callable(is_set) and is_set()


def _install_native_file_drop_bridge(window: object) -> bool:
    """Forward native file paths from pywebview DOM events to the React app."""
    try:
        loaded = getattr(getattr(window, "events", None), "loaded", None)
        worker = getattr(window, "_sjtu_native_drop_worker", None)
        ready = False
        if worker is None:
            ready = loaded is not None and loaded.wait(60)
        else:
            deadline = time.monotonic() + 60
            while loaded is not None and not _native_drop_cancelled(window):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                if loaded.wait(min(0.1, remaining)):
                    ready = True
                    break
        if _native_drop_cancelled(window):
            return False
        if not ready:
            LOGGER.warning("文件拖放桥接等待页面加载超时；本次启动不启用拖放。")
            return False
        evaluate = worker.scripts.evaluate_js if worker is not None else window.evaluate_js
        document = worker.document() if worker is not None else window.dom.document
        if _native_drop_cancelled(window):
            return False
    except (AttributeError, RuntimeError):
        return False

    try:
        evaluate(
            "if(!window.__sjtuNativeDropGuard){"
            "document.addEventListener('dragover', event => event.preventDefault(), {capture: true});"
            "document.addEventListener('drop', event => event.preventDefault(), {capture: true});"
            "window.__sjtuNativeDropGuard=true;}"
        )
    except Exception:
        LOGGER.warning("文件拖放默认导航保护安装失败。")
        return False

    if _native_drop_cancelled(window):
        return False

    # Install before registering the listener: pywebview backends only queue
    # native drop paths once a drop listener exists.
    dnd_state = _install_trusted_native_drop_queue()
    if dnd_state is None and _REQUIRE_NATIVE_DROP_RECORD:
        LOGGER.warning(
            "无法安装可信原生拖放队列（pywebview 版本或内部结构不兼容）；"
            "本次启动的文件拖放将不可用，请改用文件选择按钮。"
        )
        return False

    def forward_drop(event: object) -> None:
        worker = getattr(window, "_sjtu_native_drop_worker", None)
        if _native_drop_cancelled(window):
            return
        pending_native_paths: object = ()
        if dnd_state is not None:
            pending_native_paths = list(dnd_state.get("paths", ()))
        paths = _native_file_drop_paths(event, pending_native_paths)
        if dnd_state is not None:
            queue = dnd_state.get("paths")
            if isinstance(queue, _TrustedNativeDropQueue):
                queue.clear()  # keep the recording queue object in place
            else:
                dnd_state["paths"] = _TrustedNativeDropQueue()
        if not paths:
            return
        # AIChatView still consumes the historical paths contract, while the
        # assignment workspace requires per-drop capability tokens, minted
        # only for paths the native backend queued (see _REQUIRE_NATIVE_DROP_RECORD).
        trusted = _take_trusted_native_drop_paths(paths)
        payload: dict[str, object] = {"paths": list(trusted)}
        if trusted:
            payload["files"] = _authorize_native_drop_paths(trusted)
        detail = json.dumps(payload, ensure_ascii=False)
        event_name = json.dumps(NATIVE_FILE_DROP_EVENT)
        script = f"window.dispatchEvent(new CustomEvent({event_name}, {{detail: {detail}}}))"
        if worker is not None:
            worker.submit(script)
            return
        try:
            window.evaluate_js(script)
        except Exception:
            LOGGER.warning("文件拖放事件转发失败。")
            return

    try:
        if _native_drop_cancelled(window):
            return False
        if worker is not None:
            # 关闭先取消 JS 等待，再取得此锁；不会在 UI 线程等待一个依赖 UI 的调用。
            with worker.lock:
                if _native_drop_cancelled(window):
                    return False
                setattr(window, "_sjtu_drop_document", document)
                setattr(window, "_sjtu_drop_handler", forward_drop)
                document.events.drop += forward_drop
        else:
            document.events.drop += forward_drop
            # Keep both objects alive for the lifetime of the native window.
            setattr(window, "_sjtu_drop_document", document)
            setattr(window, "_sjtu_drop_handler", forward_drop)
        if _native_drop_cancelled(window):
            return False
    except (AttributeError, RuntimeError):
        return False
    if not _native_drop_cancelled(window):
        _promote_drop_listener_to_capture(window, document, forward_drop)
        return True
    return False


def _promote_drop_listener_to_capture(window: object, document: object, handler: object) -> None:
    """Run pywebview's document drop listener in the capture phase.

    pywebview registers DOM listeners in the bubble phase, and on WebView2 the
    native file paths are only posted from inside that listener. React 17+
    dispatches from the root container, so a drop zone calling
    ``event.stopPropagation()`` would otherwise stop the native path bridge.
    """
    handler_ids = getattr(document, "_event_handler_ids", None)
    handler_id = handler_ids.get(handler) if isinstance(handler_ids, dict) else None
    if type(handler_id) is not str or re.fullmatch(r"[A-Za-z0-9]{1,32}", handler_id) is None:
        return
    key = json.dumps(handler_id)
    try:
        if _native_drop_cancelled(window):
            return
        worker = getattr(window, "_sjtu_native_drop_worker", None)
        evaluate = worker.scripts.evaluate_js if worker is not None else window.evaluate_js
        evaluate(
            "(function(){var p=window.pywebview,h=p&&p._eventHandlers&&"
            f"p._eventHandlers[{key}];if(!h)return;"
            "document.removeEventListener('drop',h);"
            "document.addEventListener('drop',h,{capture:true});})();"
        )
    except Exception:
        LOGGER.warning("文件拖放监听切换到捕获阶段失败。")


_MACOS_BACKGROUND_INSTALLED = False


def _install_macos_background_lifecycle() -> bool:
    """关窗口只隐藏，Dock重开；继承原应用退出/关机契约，不拦截Cmd-Q。"""
    global _MACOS_BACKGROUND_INSTALLED
    if sys.platform != "darwin":
        return False
    if _MACOS_BACKGROUND_INSTALLED:
        return True
    try:
        from webview.platforms.cocoa import BrowserView

        class SJTUBackgroundWindowDelegate(BrowserView.WindowDelegate):
            def windowShouldClose_(self, native):
                instance = BrowserView.get_instance("window", native)
                if instance is None:
                    return True
                native.orderOut_(None)
                instance.webview.evaluateJavaScript_completionHandler_(
                    "document.querySelectorAll('video,audio').forEach(m=>m.pause())", None)
                return False

        class SJTUBackgroundAppDelegate(BrowserView.AppDelegate):
            def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
                if not visible:
                    for instance in list(BrowserView.instances.values()):
                        instance.show()
                return True

        BrowserView.WindowDelegate = SJTUBackgroundWindowDelegate
        BrowserView.AppDelegate = SJTUBackgroundAppDelegate
        _MACOS_BACKGROUND_INSTALLED = True
        return True
    except (ImportError, AttributeError, RuntimeError, TypeError) as exc:
        LOGGER.warning("后台关窗机制不可用；exception_type=%s", type(exc).__name__)
        return False


def _install_recording_asr_quit_guard(window, service):
    """Cocoa Cmd-Q must preserve an in-flight paid response before NSApp exits."""
    prepare = getattr(service, "prepare_recording_asr_quit", None)
    if not callable(prepare):
        return
    def before_native_quit():
        try:
            # pywebview closing handlers are synchronous/cancellable. Our Mac
            # background red-button delegate hides instead, so it does not pause.
            return False if prepare() is False else None
        except Exception as exc:
            LOGGER.warning("录播ASR退出排空失败；exception_type=%s", type(exc).__name__)
            return False  # refuse unsafe termination; never discard/resend
    window.events.closing += before_native_quit


def _initialize_desktop_window(window: object) -> None:
    instance = getattr(window, "_sjtu_desktop_instance", None)
    if isinstance(instance, DesktopInstance):
        instance.watch(lambda: restore_window(window))
    _enable_macos_window_material(window)
    if sys.platform == "darwin":
        from sjtu_learning_assistant.desktop_power import install_macos_occlusion
        install_macos_occlusion(window)
    if not _MACOS_NATIVE_DROP_HOOK_INSTALLED:
        if sys.platform == "win32":
            if getattr(window, "_sjtu_native_drop_worker", None) is None:
                worker = _WindowsNativeDropWorker(window)
                setattr(window, "_sjtu_native_drop_worker", worker)
                worker.start()
        else:
            _install_native_file_drop_bridge(window)
    start_recording = getattr(window, "_sjtu_recording_asr_start", None)
    if callable(start_recording):
        try:
            start_recording()
        except Exception as exc:
            LOGGER.warning("录播ASR启动失败；exception_type=%s", type(exc).__name__)


def _initialize_keychain(service, *, retry=False, migrate_interactively=False):
    from sjtu_learning_assistant.unified_keychain import active_unified_backend, enabled
    backend = active_unified_backend()
    if backend is None:
        return
    from sjtu_learning_assistant.credential_migration import migrate_credentials, migration_status
    pending = migration_status(backend.native)
    # 老版本首次启动自动尝试无交互迁移；受阻后只在用户点迁移按钮时重试。
    if enabled() and (migrate_interactively or pending['state'] == 'not_started'):
        migrate_credentials(store=backend.native, allow_one_time_read=migrate_interactively)
    state = backend.initialize(retry=retry, migrate_interactively=False, interactive=False)
    if state["state"] == "ready":
        try:
            service._external_mcp().migrate_credentials()
        except Exception:
            # 不记录底层异常；异常可能包含 MCP 环境变量和请求头。
            LOGGER.warning("MCP 凭据尚未迁移到统一钥匙串。")


def _report_startup_error(message: str) -> None:
    """Show a fatal startup error even in windowed builds without a console.

    PyInstaller windowed builds (console=False) set sys.stderr to None, so a
    plain print would exit silently with no window on Windows.
    """
    if sys.stderr is not None:
        print(message, file=sys.stderr)
    if sys.platform == "win32" and (sys.stderr is None or getattr(sys, "frozen", False)):
        try:
            import ctypes

            # MB_OK | MB_ICONERROR
            ctypes.windll.user32.MessageBoxW(None, message, "SJTU 学习助手", 0x10)
        except (AttributeError, OSError):
            pass
    if sys.platform == "darwin" and (sys.stderr is None or getattr(sys, "frozen", False)):
        script = """
on run argv
    display dialog (item 1 of argv) with title "SJTU 学习助手" buttons {"退出"} default button "退出" with icon stop
end run
""".strip()
        try:
            subprocess.run(
                ["/usr/bin/osascript", "-e", script, "--", message],
                check=False,
                capture_output=True,
                text=True,
            )
        except (OSError, subprocess.SubprocessError):
            pass



def _bounded_windows_geometry(size, minimum, position, work_area):
    left, top, width, height = map(int, work_area)
    if width < 64 or height < 64:
        raise ValueError('显示器工作区无效')
    available = (width - 32, height - 32)
    new_size = tuple(min(max(1, int(value)), limit) for value, limit in zip(size, available))
    new_minimum = tuple(min(max(1, int(value)), limit) for value, limit in zip(minimum, new_size))
    bounds = ((left + 16, left + width - 16 - new_size[0]),
              (top + 16, top + height - 16 - new_size[1]))
    new_position = tuple(min(max(int(value), low), high) for value, (low, high) in zip(position, bounds))
    return new_size, new_minimum, new_position


def _fit_windows_native_window(native):
    from System.Drawing import Size, Point
    from System.Windows.Forms import Screen, FormWindowState
    if native.IsDisposed or native.WindowState != FormWindowState.Normal:
        return
    area = Screen.FromControl(native).WorkingArea
    size, minimum, position = _bounded_windows_geometry(
        (native.Width, native.Height), (native.MinimumSize.Width, native.MinimumSize.Height),
        (native.Left, native.Top), (area.Left, area.Top, area.Width, area.Height),
    )
    native.MinimumSize = Size(*minimum)
    native.Size = Size(*size)
    native.Location = Point(*position)


def _fit_windows_window_to_work_area(window):
    if sys.platform != 'win32':
        return
    try:
        from System import Action
        native = getattr(window, 'native', None)
        if native is None or native.IsDisposed:
            return
        def apply():
            try:
                _fit_windows_native_window(native)
            except Exception as error:
                LOGGER.warning('Windows 工作区适配未完成；exception_type=%s', type(error).__name__)
        native.BeginInvoke(Action(apply))
    except Exception as error:
        LOGGER.warning('Windows 工作区适配未排队；exception_type=%s', type(error).__name__)

def _prepare_desktop_browser_storage() -> Path:
    if sys.platform != 'win32':
        return APP_SUPPORT_DIR / 'webview'
    from sjtu_learning_assistant.windows_browser_storage import prepare_browser_storage
    storage = prepare_browser_storage(APP_SUPPORT_DIR, purpose='desktop', preferred=APP_SUPPORT_DIR / 'webview')
    LOGGER.info('Windows 浏览器资料检查完成；source=%s recovered=%s', storage.source, storage.recovered)
    return storage.path


def _request_desktop_shutdown(
    window: object,
    on_before_terminate: Callable[[], None] | None = None,
) -> None:
    if sys.platform == "darwin":
        try:
            import AppKit
            from PyObjCTools import AppHelper

            app = AppKit.NSApplication.sharedApplication()
            is_running = getattr(app, "isRunning", None)
            if app is not None and (not callable(is_running) or is_running()):
                def _terminate() -> None:
                    if on_before_terminate is not None:
                        on_before_terminate()
                    app.terminate_(None)

                AppHelper.callAfter(_terminate)
                return
        except Exception:
            pass
    destroy = getattr(window, "destroy", None)
    if callable(destroy):
        try:
            destroy()
        except Exception:
            pass


def _install_shutdown_signal_handlers(window: object) -> Callable[[], None]:
    if threading.current_thread() is not threading.main_thread():
        return lambda: None
    previous: dict[int, Any] = {}
    shutting_down = False
    received_signum: int | None = None
    logged = False

    def _log_received_signal() -> None:
        nonlocal logged
        if received_signum is not None and not logged:
            logged = True
            LOGGER.info("收到退出信号 %s，正在关闭窗口并释放资源。", received_signum)

    def handle_signal(signum: int, _frame: object) -> None:
        nonlocal shutting_down, received_signum
        if shutting_down:
            return
        shutting_down = True
        received_signum = signum
        _request_desktop_shutdown(window, on_before_terminate=_log_received_signal)

    for name in ("SIGTERM", "SIGINT"):
        signum = getattr(signal, name, None)
        if signum is None:
            continue
        try:
            previous[signum] = signal.getsignal(signum)
            signal.signal(signum, handle_signal)
        except (OSError, ValueError):
            pass

    def restore() -> None:
        for signum, handler in previous.items():
            try:
                signal.signal(signum, handler)
            except (OSError, ValueError):
                pass
        _log_received_signal()

    return restore


def run_desktop_app() -> int:
    """Create the native window. Tests exercise components without calling this."""
    _configure_desktop_logging()
    instance = DesktopInstance(APP_SUPPORT_DIR)
    try:
        if not instance.acquire():
            LOGGER.info("已有桌面实例运行，已请求恢复其主窗口。")
            return 0
        return _run_desktop_app(instance)
    except DesktopInstanceError as error:
        LOGGER.warning("桌面实例初始化失败；exception_type=%s", type(error).__name__)
        _report_startup_error(str(error))
        return 2
    finally:
        instance.close()


def _run_desktop_app(instance: DesktopInstance) -> int:
    if not STATIC_INDEX.is_file():
        if getattr(sys, "frozen", False):
            _report_startup_error("错误：安装包缺少界面资源，请重新安装 SJTU 学习助手。")
        else:
            _report_startup_error("错误：前端尚未构建，请先运行 cd dashboard-web && npm run build。")
        return 2
    try:
        import webview  # type: ignore[import-not-found]
    except ImportError:
        _report_startup_error("错误：缺少 pywebview，请重新安装依赖。")
        return 2

    from sjtu_learning_assistant.windows_browser_storage import BrowserStorageError
    try:
        browser_storage_path = _prepare_desktop_browser_storage()
    except BrowserStorageError as error:
        _report_startup_error(str(error))
        return 2
    if sys.platform == "darwin":
        try:
            from sjtu_learning_assistant.desktop_web_storage import install_desktop_web_storage
            install_desktop_web_storage(APP_SUPPORT_DIR)
        except Exception as exc:
            _report_startup_error(f"错误：网页存储无法初始化（{safe_message(exc)}）。")
            return 2
    _install_macos_native_file_drop_hook()
    _install_macos_background_lifecycle()
    try:
        engine = create_database_engine()
    except DatabaseConfigError as exc:
        _report_startup_error(f"错误：{safe_message(exc)}")
        return 2
    scheduler: DesktopScheduler | None = None
    service: DashboardService | None = None
    learning_service: DesktopLearningService | None = None
    backup_manager: BackupManager | None = None
    bridge: DesktopBridge | None = None
    campus_broker = None
    windows_scripts: WindowsWindowLifecycle | None = None
    try:
        if engine.dialect.name == "sqlite":
            # Desktop startup must never migrate/import a real legacy database implicitly.
            try:
                initialize_desktop_database(engine, skip_import=True)
            except DesktopDatabaseError as exc:
                _report_startup_error(f"错误：{safe_message(exc)}")
                return 2
            _notify_database_recovery(engine)
        def pick_folder() -> str | None:
            result = webview.windows[0].create_file_dialog(webview.FOLDER_DIALOG)
            if not result:
                return None
            return str(result[0] if isinstance(result, (list, tuple)) else result)

        def pick_file() -> str | None:
            result = webview.windows[0].create_file_dialog(webview.OPEN_DIALOG, allow_multiple=False)
            if not result:
                return None
            return str(result[0] if isinstance(result, (list, tuple)) else result)

        def pick_ics_file() -> str | None:
            result = webview.windows[0].create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=False,
                file_types=("ICS 日历文件 (*.ics)",),
            )
            if not result:
                return None
            return str(result[0] if isinstance(result, (list, tuple)) else result)

        def pick_files() -> list[str] | None:
            result = webview.windows[0].create_file_dialog(webview.OPEN_DIALOG, allow_multiple=True)
            if not result:
                return None
            values = result if isinstance(result, (list, tuple)) else [result]
            return [str(value) for value in values]

        def save_file(default_name: str) -> str | None:
            result = webview.windows[0].create_file_dialog(
                webview.SAVE_DIALOG, save_filename=default_name
            )
            if not result:
                return None
            return str(result[0] if isinstance(result, (list, tuple)) else result)

        service = DashboardService(engine, folder_picker=pick_folder)
        learning_service = DesktopLearningService(engine)
        settings_store = getattr(service, "settings_store", None)
        settings = settings_store.load() if settings_store is not None else LocalSettings()
        archive_root = getattr(service, "archive_root", None) or Path(
            getattr(settings, "archive_root", LocalSettings().archive_root)
        )
        backup_manager = BackupManager(
            engine,
            archive_root=archive_root,
            mail_attachments_root=getattr(
                service, "mail_attachments_root", MAIL_ATTACHMENTS_ROOT
            ),
            mail_account=settings.mail_account,
        )
        diagnostic_bundle = DiagnosticBundleService(
            engine,
            config_status_provider=getattr(service, "settings_status", lambda: {}),
            status_provider=getattr(service, "sync_status", lambda: {}),
        )
        scheduler = DesktopScheduler(service.trigger_sync)
        jaccount = JAccountService()
        bridge = DesktopBridge(
            service,
            learning_service,
            file_picker=pick_file,
            ics_file_picker=pick_ics_file,
            save_file_picker=save_file,
            multi_file_picker=pick_files,
            folder_picker=pick_folder,
            backup_manager=backup_manager,
            diagnostic_bundle=diagnostic_bundle,
            sync_scheduler=scheduler,
            jaccount_service=jaccount,
            timetable_service=TimetableService(
                engine, PROJECT_ROOT / "resources" / "samples" / "sjtu_lessons_anonymous.json", jaccount=jaccount
            ),
        )
        if sys.platform in ('darwin', 'win32'):
            from sjtu_learning_assistant.campus_web_automation import CampusWebBroker
            from sjtu_learning_assistant.campus_web_acceptance import CampusAIAcceptance
            campus_acceptance = CampusAIAcceptance(APP_SUPPORT_DIR, bridge)
            campus_broker = CampusWebBroker(APP_SUPPORT_DIR, lambda: bridge._campus_service(), access_provider=lambda: service._effective_settings().campus_web_access_mode, acceptance_provider=campus_acceptance, receipt_recorder=service._record_campus_receipt, assistant_invoker=bridge.invoke).start()
        native_vibrancy = sys.platform == "darwin"
        windows_frontend = None
        if sys.platform == "win32":
            try:
                windows_frontend = WindowsFrontendLoader(
                    STATIC_INDEX, report=_report_startup_error, log=LOGGER.info, error_log=LOGGER.warning
                )
            except FrontendResourceError as exc:
                _report_startup_error(str(exc))
                return 2
        window = webview.create_window(
            "SJTU 学习助手",
            None if windows_frontend else _static_index_url(),
            **({"html": BOOTSTRAP_HTML} if windows_frontend else {}),
            js_api=bridge,
            width=1280,
            height=820,
            min_size=(960, 640),
            background_color="#EAF1FB",
            transparent=native_vibrancy,
            vibrancy=native_vibrancy,
            text_select=True,
        )
        window._sjtu_desktop_instance = instance
        if sys.platform == "win32":
            windows_scripts = WindowsWindowLifecycle(window)
        if sys.platform in ('darwin', 'win32'):
            def campus_view_provider():
                if sys.platform == 'win32':
                    from webview.platforms.winforms import BrowserView
                else:
                    from webview.platforms.cocoa import BrowserView
                instance = BrowserView.instances.get(window.uid)
                if instance is None: raise RuntimeError('主窗口尚未就绪')
                return instance if sys.platform == 'win32' else instance.webview
            bridge._campus_view_provider = campus_view_provider
            bridge._campus_ui_evaluate = window.evaluate_js
        if sys.platform == 'win32':
            shown = getattr(getattr(window, 'events', None), 'shown', None)
            if shown is not None:
                shown += lambda *_args: _fit_windows_window_to_work_area(window)
        if windows_frontend:
            windows_frontend.attach(window, start_timeout=False)
        _install_recording_asr_quit_guard(window, service)
        from sjtu_learning_assistant.automatic_update import AutomaticUpdater, installed_target
        from sjtu_learning_assistant.update_shutdown import prepare_update_shutdown
        target = installed_target()
        if target:
            def shutdown_for_update(launch_helper):
                restore = prepare_update_shutdown(service, scheduler)
                try:
                    launch_helper()
                    restore()
                    if sys.platform == "darwin":
                        import AppKit
                        from PyObjCTools import AppHelper
                        AppHelper.callAfter(AppKit.NSApplication.sharedApplication().terminate_, None)
                    else:
                        window.destroy()
                except Exception:
                    try:
                        restore(resume=True)
                    except Exception as error:
                        LOGGER.warning("更新退出恢复未全部完成；exception_type=%s", type(error).__name__)
                    raise
            service.automatic_updater = AutomaticUpdater(service.update_service, APP_SUPPORT_DIR / "updates", target, shutdown_for_update)
        if sys.platform == "darwin" and getattr(sys, "frozen", False):
            _initialize_keychain(service)
        scheduler.start()
        current_term_start = getattr(service, "start_current_term_markdown", None)
        if callable(current_term_start):
            current_term_start()
        automatic_start = getattr(service, "start_course_markdown_sync", None)
        if callable(automatic_start):
            automatic_start()
        automatic_transcript_start = getattr(service, "start_transcript_markdown_sync", None)
        if callable(automatic_transcript_start):
            try:
                automatic_transcript_start()
            except Exception as exc:
                # 可选字幕存储不可用不能挡住整个App；不记录路径、正文或凭据。
                LOGGER.warning("已保存字幕MD自动补齐启动失败；exception_type=%s", type(exc).__name__)
        # Saved school cookies are read through the native host, which exists
        # after webview.start initializes the window on both macOS and Windows.
        window._sjtu_recording_asr_start = bridge._initialize_recording_asr
        start_options = {
            "http_server": False,
            "debug": False,
            "private_mode": False,
            "storage_path": str(browser_storage_path),
        }
        if sys.platform == 'win32':
            start_options['gui'] = 'edgechromium'
        restore_signals = _install_shutdown_signal_handlers(window)
        try:
            if windows_frontend:
                windows_frontend.arm_timeout()
            webview.start(_initialize_desktop_window, (window,), **start_options)
        except Exception as exc:  # noqa: BLE001 - surface GUI backend failures in windowed builds
            if sys.platform == "win32":
                from sjtu_learning_assistant.windows_startup_error import windows_backend_startup_message
                message = windows_backend_startup_message(exc)
                LOGGER.warning("Windows 界面启动失败；exception_type=%s；diagnosis=%s", type(exc).__name__, message)
                _report_startup_error(message)
            else:
                _report_startup_error(
                    f"错误：无法启动界面（{type(exc).__name__}: {safe_message(exc)}）。请重新安装 SJTU 学习助手。"
                )
            return 2
        finally:
            restore_signals()
        return 0
    except CampusWebError as exc:
        LOGGER.warning("校内网页服务启动失败；category=%s", exc.category)
        if str(exc) == "另一个应用实例正在管理网页会话。":
            message = (
                "已有旧版或项目测试版在后台运行。请在该实例中退出应用后再打开此版本。"
                "登录态和本地数据已保留。"
            )
        else:
            message = "校内网页服务无法初始化，请检查应用数据目录权限。诊断入口：logs/desktop.log。"
        _report_startup_error(message)
        return 2
    except SettingsError as exc:
        # 配置拒读不能在无控制台的发行包中无提示退出；保留原配置。
        LOGGER.warning("本地配置启动失败；exception_type=%s", type(exc).__name__)
        _report_startup_error(
            "本地配置无法加载。请检查应用数据目录中 settings.json 的读取权限，"
            "以及配置的目录和环境变量是否有效，再重新打开应用。"
            "原配置已保留。诊断入口：应用数据目录中的 logs/desktop.log。"
        )
        return 2
    except JAccountError as exc:
        if exc.code == "invalid_tls_configuration":
            LOGGER.warning("TLS 初始化启动失败；exception_type=%s", type(exc).__name__)
            _report_startup_error(
                "TLS 初始化失败。请检查 SSL_CERT_FILE 和 SSL_CERT_DIR 指定的证书文件、目录及读取权限；"
                "未配置这些变量时，请修复应用安装后重试。"
                "原配置已保留。诊断入口：应用数据目录中的 logs/desktop.log。"
            )
            return 2
        if exc.code != "invalid_proxy_configuration":
            raise
        LOGGER.warning("系统代理配置启动失败；exception_type=%s", type(exc).__name__)
        _report_startup_error(
            "系统代理地址无法解析。请检查 HTTP_PROXY、HTTPS_PROXY 或 ALL_PROXY 的协议、主机及端口，再重新打开应用。"
            "原配置已保留。诊断入口：应用数据目录中的 logs/desktop.log。"
        )
        return 2
    finally:
        def _close_quietly(name: str, closer: Callable[[], Any]) -> None:
            try:
                closer()
            except Exception:
                # Shutdown must still release the remaining resources (and
                # dispose the engine) even if one component fails to close.
                LOGGER.exception("应用退出时关闭 %s 失败", name)

        if windows_scripts is not None:
            def close_windows_scripts():
                if not windows_scripts.close():
                    LOGGER.warning("窗口脚本调用在退出期限内未全部返还。")
            _close_quietly("窗口脚本", close_windows_scripts)
        if bridge is not None and getattr(bridge, '_facilities_monitor', None) is not None:
            _close_quietly("设施持续监测", bridge._facilities_monitor.close)
        if bridge is not None and getattr(bridge, '_facilities_reader', None) is not None:
            _close_quietly("图书馆查询连接", bridge._facilities_reader.session.close)
        if campus_broker is not None:
            _close_quietly("校内网页执行", campus_broker.close)
        if bridge is not None and bridge._campus_browser is not None:
            _close_quietly("校内网页", bridge._campus_browser.close)
        if bridge is not None and bridge._jaccount is not None:
            _close_quietly("统一登录回调", bridge._jaccount.close_callback)
            _close_quietly("统一登录连接", bridge._jaccount.client.close)
        if bridge is not None and getattr(bridge, "_campus_sso", None) is not None:
            _close_quietly("校园内容连接", bridge._campus_sso.close)
        if bridge is not None and getattr(bridge, "_onboarding_runtime", None) is not None:
            _close_quietly("新手连接验证", bridge._onboarding_runtime.close)
        if scheduler is not None:
            _close_quietly("计划调度器", scheduler.stop)
        if backup_manager is not None:
            _close_quietly("备份管理器", backup_manager.close)
        if service is not None:
            _close_quietly("主服务", service.close)
        if learning_service is not None:
            _close_quietly("作业服务", learning_service.close)
        _close_quietly("数据库引擎", engine.dispose)


def main() -> int:
    if sys.argv[1:2] == ["--export-runtime-logs"]:
        if len(sys.argv) != 3 or not Path(sys.argv[2]).is_absolute():
            return 2
        try:
            from sjtu_learning_assistant import __version__
            root = Path(os.environ.get("SJTU_VERSION_ROOT", str(APP_SUPPORT_DIR)))
            if not root.is_absolute():
                return 2
            profile = root / "version-profiles" / ".".join(__version__.split(".")[:2])
            logs = (profile if profile.is_dir() else root) / "logs"
            DiagnosticBundleService(
                None, log_path=logs / "sync.jsonl",
                stage_log_path=logs / "sync-stages.jsonl",
                desktop_log_path=logs / "desktop.log",
            ).export(Path(sys.argv[2]))
            return 0
        except DiagnosticBundleError:
            return 1
    if tuple(sys.argv[1:2]) == ('--windows-campus-self-test',):
        if len(sys.argv) != 4 or sys.argv[2] != '--output' or not Path(sys.argv[3]).is_absolute():
            return 2
        from sjtu_learning_assistant.windows_campus_self_test import run_self_test
        return run_self_test(Path(sys.argv[3]))
    if tuple(sys.argv[1:2]) == ('--campus-popup-selftest',):
        if len(sys.argv) != 3 or not Path(sys.argv[2]).is_absolute() or sys.platform != 'darwin':
            return 2
        from sjtu_learning_assistant.campus_web_macos_popup_selftest import run_selftest
        return run_selftest(Path(sys.argv[2]))
    """Dispatch frozen helper modes without opening a desktop window."""
    if tuple(sys.argv[1:2]) == ("--migrate-legacy-credentials",):
        from sjtu_learning_assistant.credential_migration import main as migration_main
        return migration_main(sys.argv[2:])
    if tuple(sys.argv[1:2]) == ("--campus-web-dock-self-test",):
        from sjtu_learning_assistant.campus_web_dock_self_test import main as dock_test
        return dock_test()
    if tuple(sys.argv[1:2]) == ("--speech-input-self-test",):
        from sjtu_learning_assistant.speech_input_self_test import main as speech_test
        return speech_test(sys.argv[2:])
    if tuple(sys.argv[1:2]) == ("--mail-self-test",):
        from sjtu_learning_assistant.mail_send_self_test import main as mail_main
        return mail_main(sys.argv[2:])
    if tuple(sys.argv[1:2]) == ("--local-credentials-status",):
        from sjtu_learning_assistant.local_credential_self_test import main as local_credentials_test
        return local_credentials_test(sys.argv[2:])
    if tuple(sys.argv[1:2]) == ("--mcp-config-self-test",):
        from sjtu_learning_assistant.mcp_config_self_test import main as mcp_config_test
        return mcp_config_test(sys.argv[2:])
    if tuple(sys.argv[1:2]) == ("--mcp-config-fixture",):
        from sjtu_learning_assistant.mcp_config_self_test import fixture_server
        fixture_server()
        return 0
    if tuple(sys.argv[1:2]) == ("--config-self-test",):
        from sjtu_learning_assistant.config_self_test import main as config_test
        return config_test(sys.argv[2:])
    if tuple(sys.argv[1:2]) == ("--office-self-test",):
        from sjtu_learning_assistant.office_output_self_test import main as office_main
        return office_main()
    if sys.argv[1:2] == ["--campus-web-session-self-test"]:
        from sjtu_learning_assistant.campus_web_session_self_test import run
        raise SystemExit(run())
    if getattr(sys, "frozen", False) and sys.argv[1:2] == ["--keychain-self-test"]:
        if len(sys.argv) != 3:
            return 2
        from sjtu_learning_assistant.unified_keychain_self_test import run
        return run(Path(sys.argv[2]))
    if sys.argv[1:2] == ["--apply-update"]:
        if len(sys.argv) != 3:
            return 2
        from sjtu_learning_assistant.update_installer import apply_update
        return apply_update(Path(sys.argv[2]))
    if sys.argv[1:2] in (["--web-search-mcp"], ["--mcp-stdio"], ["--knowledge-mcp-stdio"]):
        from sjtu_learning_assistant.helper_stdio import restore_helper_stdio
        if not restore_helper_stdio():
            return 2
    if tuple(sys.argv[1:2]) == ("--web-search-mcp",):
        from sjtu_learning_assistant.web_search_mcp import main as web_search_main
        return web_search_main()
    if tuple(sys.argv[1:2]) == ("--extensions-self-test",):
        from sjtu_learning_assistant.extensions_self_test import main as extensions_main
        return extensions_main()
    if tuple(sys.argv[1:2]) == ("--search-self-test",):
        from sjtu_learning_assistant.search_self_test import main as search_main
        return search_main()
    if tuple(sys.argv[1:2]) == ("--chat-self-test",):
        from sjtu_learning_assistant.chat_self_test import main as chat_main
        return chat_main()
    if tuple(sys.argv[1:2]) == ("--calendar-self-test",):
        from sjtu_learning_assistant.calendar_self_test import main as calendar_main
        return calendar_main()
    if sys.argv[1:2] == ['--offline-iteration-self-test']:
        from sjtu_learning_assistant.offline_iteration_self_test import main as iteration_main
        return iteration_main(sys.argv[2:])
    if tuple(sys.argv[1:2]) == ("--startup-self-test",):
        from sjtu_learning_assistant.frontend_self_test import main as startup_main
        return startup_main(sys.argv[2:])
    if tuple(sys.argv[1:2]) == ("--app-guide-self-test",):
        from sjtu_learning_assistant.app_guide_self_test import main as guide_main
        return guide_main(sys.argv[2:])
    if getattr(sys, "frozen", False) and sys.argv[1:2] == ["--asr-self-test"]:
        if len(sys.argv) != 3 or not Path(sys.argv[2]).is_absolute():
            return 2
        from sjtu_learning_assistant.asr_self_test import run
        return run(Path(sys.argv[2]))
    if getattr(sys, "frozen", False) and sys.argv[1:2] in (["--mcp-stdio"], ["--knowledge-mcp-stdio"]):
        from sjtu_learning_assistant.mcp_server import create_stdio_registry, create_knowledge_stdio_registry, run_stdio_server, KNOWLEDGE_TOOLS, SERVER_NAME

        if sys.stdin is None or sys.stdout is None:
            _report_startup_error("错误：MCP stdio 模式需要可用的标准输入和标准输出。")
            return 2
        for stream in (sys.stdin, sys.stdout):
            # MCP stdio 要求 UTF-8 + LF；Windows 无控制台时默认是本地代码页（如 cp936）。
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", newline="\n")
        engine = create_database_engine()
        try:
            knowledge_only = sys.argv[1:2] == ["--knowledge-mcp-stdio"]
            registry = create_knowledge_stdio_registry(engine) if knowledge_only else create_stdio_registry(engine)
            run_stdio_server(registry, allowed_tools=KNOWLEDGE_TOOLS if knowledge_only else None,
                             server_name="sjtu-knowledge" if knowledge_only else SERVER_NAME)
        finally:
            engine.dispose()
        return 0
    if getattr(sys, "frozen", False) and sys.argv[1:2] == ["--background-sync"]:
        _configure_desktop_logging()
        from sync_data_to_db import main as sync_main

        return sync_main(sys.argv[2:])
    from sjtu_learning_assistant.market_link import desktop_market_start
    return desktop_market_start(APP_SUPPORT_DIR, sys.argv[1:], run_desktop_app)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--campus-web"]:
        from sjtu_learning_assistant.helper_stdio import restore_helper_stdio
        if not restore_helper_stdio():
            raise SystemExit(2)
        from sjtu_learning_assistant.campus_web import main as campus_main
        raise SystemExit(campus_main(sys.argv[2:]))
    if sys.argv[1:2] == ["--campus-web-automation-self-test"]:
        from sjtu_learning_assistant.campus_web_automation_self_test import main as automation_test
        os._exit(automation_test(sys.argv[2:]))
    if sys.argv[1:2] == ["--campus-web-self-test"]:
        from sjtu_learning_assistant.campus_web_self_test import main as campus_test
        code = campus_test(sys.argv[2:])
        os._exit(code)

    raise SystemExit(main())
