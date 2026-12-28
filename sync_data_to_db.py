#!/usr/bin/env python3
"""Incrementally sync Canvas and SJTU Mail into the configured database."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from sqlalchemy.exc import SQLAlchemyError

from sjtu_learning_assistant.ai_classifier import (
    AIClassificationError,
    OpenAIClassificationClient,
)
from sjtu_learning_assistant.ai_keychain import AIKeychainError, get_ai_api_key
from sjtu_learning_assistant.archive_service import (
    DEFAULT_ARCHIVE_ROOT,
    ArchiveError,
    ArchiveService,
    normalize_term,
)
from sjtu_learning_assistant.database import (
    DatabaseConfigError,
    check_database,
    create_database_engine,
)
from sjtu_learning_assistant.desktop_database import (
    DesktopDatabaseError,
    initialize_desktop_database,
)
from sjtu_learning_assistant.local_settings import SettingsError, SettingsStore, validate_canvas_skipped_courses
from sjtu_learning_assistant.mail_client import (
    DEFAULT_INITIAL_LIMIT,
    fetch_email_body_backfill,
    fetch_incremental_mail,
)
from sjtu_learning_assistant.notifications import NotificationService
from sjtu_learning_assistant.repository import (
    get_email_body_backfill_targets,
    get_sync_state,
    persist_canvas_data,
    complete_canvas_sync,
    persist_email_body_backfill,
    persist_emails,
    record_sync_failure,
)
from sjtu_learning_assistant.canvas_sync import (
    CanvasCheckError,
    DEFAULT_BASE_URL,
    DEFAULT_TIMEOUT_SECONDS,
    build_http_client,
    fetch_active_courses,
    fetch_all_courses,
    fetch_course_announcements_incremental,
    fetch_course_assignments_incremental,
    fetch_course_files_incremental,
    fetch_course_folders,
    fetch_course_module_items,
    fetch_course_modules,
    get_token,
)
from sjtu_learning_assistant.mail_sync import (
    MailCheckError,
    get_password,
    normalize_email,
    prompt_email,
)
from sjtu_learning_assistant.sync_diagnostics import diagnostic_run, diagnostic_stage, record_event
from sjtu_learning_assistant.canvas_resource_access import can_skip_canvas_resource

DEFAULT_EMAIL_BODY_BACKFILL_LIMIT = 50


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="增量同步 Canvas 与交大邮箱到本地数据库。"
    )
    parser.add_argument("--email", help="交大邮箱地址；省略时交互输入。")
    parser.add_argument(
        "--canvas-only", action="store_true", help="只同步 Canvas，不同步邮箱。"
    )
    parser.add_argument(
        "--mail-only", action="store_true", help="只同步邮箱，不同步 Canvas。"
    )
    parser.add_argument(
        "--skip-import",
        action="store_true",
        help="初始化全新 SQLite 时不导入旧 PostgreSQL 数据。",
    )
    parser.add_argument(
        "--no-notify",
        action="store_true",
        help="本次同步不发送或登记系统通知。",
    )
    parser.add_argument(
        "--no-download",
        action="store_true",
        help="仍同步全部文件元数据，但本次不自动下载课程文件。",
    )
    parser.add_argument(
        "--archive-root",
        default=None,
        help="显式覆盖设置中的课程文件归档根目录。",
    )
    parser.add_argument(
        "--no-organize-by-category",
        action="store_true",
        help="显式关闭按类别整理，维持旧目录结构。",
    )
    parser.add_argument(
        "--current-term",
        help="覆盖按日期推导的当前学期，格式如 2026-2027 Fall。",
    )
    parser.add_argument(
        "--initial-mail-limit",
        type=int,
        default=DEFAULT_INITIAL_LIMIT,
        help=f"首次导入最近邮件数量，默认 {DEFAULT_INITIAL_LIMIT}。",
    )
    parser.add_argument("--term-id", help="仅同步指定学期，如 term:123。")
    parser.add_argument("--course-id", action="append", help="仅同步指定课程，可重复指定。")
    args = parser.parse_args(argv)
    if args.canvas_only and args.mail_only:
        parser.error("--canvas-only 和 --mail-only 不能同时使用。")
    from sjtu_learning_assistant.course_scope import validate_scope
    try:
        validate_scope(args.term_id or "", args.course_id)
    except ValueError as exc:
        parser.error(str(exc))
    if args.mail_only and (args.term_id or args.course_id):
        parser.error("邮箱同步不能携带课程范围。")
    if args.initial_mail_limit < 1 or args.initial_mail_limit > 5000:
        parser.error("--initial-mail-limit 必须在 1 到 5000 之间。")
    if args.archive_root is not None:
        if not args.archive_root.strip():
            parser.error("--archive-root 不能为空白路径。")
        args.archive_root = Path(args.archive_root).expanduser()
    if args.current_term is not None:
        try:
            args.current_term = normalize_term(args.current_term)
        except ArchiveError as exc:
            parser.error(str(exc))
    return args


def sync_canvas(
    engine,
    *,
    notify: bool = True,
    download: bool = True,
    archive_root: Path = DEFAULT_ARCHIVE_ROOT,
    current_term: str | None = None,
    organize_by_category: bool = True,
    ai_client: OpenAIClassificationClient | None = None,
    ai_enabled: bool = False,
    selected_courses: list[dict] | None = None,
    term_id: str = "",
    course_ids: list[str] | None = None,
    progress=None,
    saved_token: str | None = None,
    skipped_course_ids: Sequence[str] | None = None,
) -> dict:
    skipped_ids = set(validate_canvas_skipped_courses(skipped_course_ids or ()))
    skipped_courses = []
    token = saved_token
    if token is None:
        with diagnostic_stage("canvas", "credentials"):
            token, _ = get_token(use_keychain=True, interactive=False)
    print("正在增量读取 Canvas 课程、公告、作业、文件与模块 …")
    with build_http_client(
        DEFAULT_BASE_URL, token, DEFAULT_TIMEOUT_SECONDS
    ) as client:
        historical = selected_courses is not None or bool(term_id) or course_ids is not None
        if historical:
            notify = False
        if selected_courses is not None:
            raw_courses = selected_courses
        elif historical:
            from sjtu_learning_assistant.course_scope import select_scope
            with diagnostic_stage("canvas", "courses"):
                raw_courses = select_scope(fetch_all_courses(client), term_id, course_ids)
        else:
            with diagnostic_stage("canvas", "courses"):
                raw_courses = fetch_active_courses(client)
        issues = []
        announcements_by_course = {}
        assignments_by_course = {}
        folders_by_course = {}
        files_by_course = {}
        modules_by_course = {}
        module_items_by_course = {}
        announcement_cursors = {}
        assignment_cursors = {}
        file_cursors = {}
        unchanged_announcements = 0
        unchanged_assignments = 0
        unchanged_files = 0
        checkpoints = []

        def save_course(course):
            source = str(course["id"])
            def scoped(values):
                return {source: values[source]} if source in values else {}
            with diagnostic_stage("canvas", "course_checkpoint"):
                checkpoints.append(persist_canvas_data(
                    engine, raw_courses=[course],
                    announcements_by_course=scoped(announcements_by_course),
                    assignments_by_course=scoped(assignments_by_course),
                    folders_by_course=scoped(folders_by_course),
                    files_by_course=scoped(files_by_course),
                    modules_by_course=scoped(modules_by_course),
                    module_items_by_course=scoped(module_items_by_course),
                    announcement_cursors=scoped(announcement_cursors),
                    assignment_cursors=scoped(assignment_cursors),
                    file_cursors=scoped(file_cursors),
                    default_scope=not historical, checkpoint_only=True,
                ))

        for index, course in enumerate(raw_courses):
            record_event("canvas", "course_resources", "started", selected=index, fetched=len(raw_courses))
            source_id = str(course["id"])
            if source_id in skipped_ids:
                skipped_courses.append(source_id)
                record_event("canvas", "resource_access", "skipped", course_id=int(source_id), resource="course", authorization_scope="manual")
                print(f"已按设置跳过课程 {source_id} 的资源读取，保留本地缓存。")
                record_event("canvas", "course_resources", "skipped", selected=index + 1, fetched=len(raw_courses))
                continue
            if progress:
                progress(index, len(raw_courses), "同步课程资料")
            if course.get("access_restricted_by_date") is True:
                issues.append({"course_id": source_id, "resource": "course", "http": 403})
                save_course(course)
                record_event("canvas", "course_resources", "skipped", selected=index + 1, fetched=len(raw_courses))
                continue
            announcement_resource = f"course:{source_id}:announcements"
            assignment_resource = f"course:{source_id}:assignments"
            file_resource = f"course:{source_id}:files"
            announcement_state = get_sync_state(
                engine, "canvas", announcement_resource
            )
            assignment_state = get_sync_state(engine, "canvas", assignment_resource)
            file_state = get_sync_state(engine, "canvas", file_resource)

            # 401 需复核目录权限；局部资源拒绝保留旧缓存，不推进游标。
            try:
                with diagnostic_stage("canvas", "announcements"):
                    announcement_result = fetch_course_announcements_incremental(
                        client,
                        source_id,
                        etag=announcement_state.cursor if announcement_state else None,
                    )
            except CanvasCheckError as exc:
                if not can_skip_canvas_resource(client, exc, source_id, "announcements"):
                    raise
                announcement_result = None
                issues.append({"course_id": source_id, "resource": "announcements", "http": exc.status_code})
                print(
                    f"警告：课程 {source_id} 的公告暂不可读，已跳过：{exc}",
                    file=sys.stderr,
                )
            try:
                with diagnostic_stage("canvas", "assignments"):
                    assignment_result = fetch_course_assignments_incremental(
                        client,
                        source_id,
                        etag=assignment_state.cursor if assignment_state else None,
                    )
            except CanvasCheckError as exc:
                if not can_skip_canvas_resource(client, exc, source_id, "assignments"):
                    raise
                assignment_result = None
                issues.append({"course_id": source_id, "resource": "assignments", "http": exc.status_code})
                print(
                    f"警告：课程 {source_id} 的作业暂不可读，已跳过：{exc}",
                    file=sys.stderr,
                )
            # 文件列表读取成功后，目录失败不能丢弃文件数据和游标。
            folders = None
            try:
                with diagnostic_stage("canvas", "files"):
                    file_result = fetch_course_files_incremental(
                        client,
                        source_id,
                        etag=file_state.cursor if file_state else None,
                    )
            except CanvasCheckError as exc:
                if not can_skip_canvas_resource(client, exc, source_id, "files"):
                    raise
                file_result = None
                issues.append({"course_id": source_id, "resource": "files", "http": exc.status_code})
                print(
                    f"警告：课程 {source_id} 的文件列表暂不可读，已跳过：{exc}",
                    file=sys.stderr,
                )
            try:
                with diagnostic_stage("canvas", "folders"):
                    folders = fetch_course_folders(client, source_id)
            except CanvasCheckError as exc:
                if not can_skip_canvas_resource(client, exc, source_id, "folders"):
                    raise
                issues.append({"course_id": source_id, "resource": "folders", "http": exc.status_code})
            try:
                with diagnostic_stage("canvas", "modules"):
                    modules = fetch_course_modules(client, source_id)
                    module_items = []
                    for module in modules:
                        module_id = module.get("id")
                        if module_id is None:
                            continue
                        with diagnostic_stage("canvas", "module_items"):
                            module_items.extend(
                                fetch_course_module_items(client, source_id, module_id)
                            )
            except CanvasCheckError as exc:
                if not can_skip_canvas_resource(client, exc, source_id, "modules"):
                    raise
                modules = None
                issues.append({"course_id": source_id, "resource": "modules", "http": exc.status_code})
                print(
                    f"警告：课程 {source_id} 的模块暂不可读，已跳过：{exc}",
                    file=sys.stderr,
                )

            if announcement_result is not None:
                announcement_cursors[source_id] = announcement_result.etag
            if assignment_result is not None:
                assignment_cursors[source_id] = assignment_result.etag
            if file_result is not None:
                file_cursors[source_id] = file_result.etag
            if folders is not None:
                folders_by_course[source_id] = folders
            if modules is not None:
                modules_by_course[source_id] = modules
                module_items_by_course[source_id] = module_items
            if announcement_result is None:
                pass
            elif announcement_result.not_modified:
                unchanged_announcements += 1
            else:
                announcements_by_course[source_id] = announcement_result.records
            if assignment_result is None:
                pass
            elif assignment_result.not_modified:
                unchanged_assignments += 1
            else:
                assignments_by_course[source_id] = assignment_result.records
            if file_result is None:
                pass
            elif file_result.not_modified:
                unchanged_files += 1
            else:
                files_by_course[source_id] = file_result.records
            save_course(course)
            record_event("canvas", "course_resources", "succeeded", selected=index + 1, fetched=len(raw_courses))

    if progress:
        progress(len(raw_courses), len(raw_courses), "保存课程资料")
    with diagnostic_stage("canvas", "persist"):
        result = complete_canvas_sync(
            engine,
            raw_courses=raw_courses,
            results=checkpoints,
            default_scope=not historical,
        )
    print(
        ("Canvas 部分同步完成：" if issues else "Canvas 同步成功：") +
        f"课程 {result.courses.fetched}（新增 {result.courses.inserted} / "
        f"更新 {result.courses.updated}），"
        f"公告 {result.announcements.fetched}（新增 "
        f"{result.announcements.inserted} / 更新 {result.announcements.updated}，"
        f"未变化课程 {unchanged_announcements}），"
        f"作业 {result.assignments.fetched}（新增 {result.assignments.inserted} / "
        f"更新 {result.assignments.updated}，未变化课程 {unchanged_assignments}），"
        f"文件夹 {result.folders.fetched}，"
        f"文件 {result.files.fetched}（新增 {result.files.inserted} / "
        f"更新 {result.files.updated}，未变化课程 {unchanged_files}），"
        f"模块 {result.modules.fetched}，模块项 {result.module_items.fetched}。"
    )
    if download:
        if progress:
            progress(len(raw_courses), len(raw_courses), "下载课程资料")
        with diagnostic_stage("canvas", "download"), build_http_client(
            DEFAULT_BASE_URL, token, DEFAULT_TIMEOUT_SECONDS
        ) as archive_client:
            archive_result = ArchiveService(
                engine,
                archive_client,
                archive_root=archive_root,
                current_term=current_term,
                organize_by_category=organize_by_category,
                active_course_source_ids={str(course["id"]) for course in raw_courses if not course.get("access_restricted_by_date") and str(course["id"]) not in skipped_ids},
                ai_client=ai_client,
                ai_enabled=ai_enabled,
                checkpoint=(lambda: progress(len(raw_courses), len(raw_courses), "下载课程资料")) if progress else None,
            ).archive_current_term()
        if archive_result.skipped:
            print("文件归档跳过：%s" % archive_result.message)
        else:
            print(
                "文件归档完成："
                f"学期 {archive_result.term_name}，下载 {archive_result.downloaded}，"
                f"未变化 {archive_result.unchanged}，失败 {archive_result.failed}。"
            )
        for file_result in archive_result.results:
            if file_result.status == "failed":
                print(
                    f"警告：文件 {file_result.source_id} 下载失败：{file_result.error}",
                    file=sys.stderr,
                )

    if notify:
        try:
            notification_result = NotificationService(engine).process_canvas_sync()
            print(
                "通知处理完成："
                f"发送 {notification_result.sent_batches} 批，"
                f"失败 {notification_result.failed_batches} 批，"
                f"首次基线抑制 {notification_result.suppressed_events} 条，"
                f"幂等跳过 {notification_result.duplicate_events} 条。"
            )
        except Exception as exc:
            print(
                f"警告：通知处理失败，但数据同步已成功：{type(exc).__name__}",
                file=sys.stderr,
            )


    history_result = {"courses": 0, "files": 0, "issues": []}
    if not historical:
        from sjtu_learning_assistant.course_material_sync import sync_historical_materials
        with diagnostic_stage("canvas", "historical_materials"), build_http_client(DEFAULT_BASE_URL, token, DEFAULT_TIMEOUT_SECONDS) as history_client:
            history_result = sync_historical_materials(
                engine, history_client, {str(course["id"]) for course in raw_courses},
                progress=progress,
                skipped_course_ids=skipped_ids,
            )
        print(f"往期资料目录：{history_result['courses']} 门课程，更新 {history_result['files']} 个文件，受限资源 {len(history_result['issues'])} 项。")

    if progress:
        progress(len(raw_courses), len(raw_courses), "资料处理结束")
    all_issues = [*issues, *history_result["issues"]]
    record_event("canvas", "completion", "partial" if all_issues else "succeeded",
                 fetched=len(raw_courses) - len(skipped_courses), selected=len(skipped_courses))
    if skipped_courses:
        print(f"Canvas 已按设置跳过 {len(skipped_courses)} 门课程；取消跳过后可重新同步。")
    return {"courses": len(raw_courses) - len(skipped_courses), "issues": all_issues,
            "skipped_courses": skipped_courses,
            "status": "partial" if all_issues else "completed",
            "historical_materials": history_result,
            "downloaded": archive_result.downloaded if download else 0,
            "download_failed": archive_result.failed if download else 0}


def sync_mail(
    engine,
    email_address: str,
    initial_limit: int,
    *,
    body_backfill_limit: int = DEFAULT_EMAIL_BODY_BACKFILL_LIMIT,
) -> None:
    from sjtu_learning_assistant.campus_sso import CampusSSOService
    from sjtu_learning_assistant.campus_mail import fetch_campus_mail, match_existing_mail
    campus_sso = CampusSSOService()
    campus_mode = campus_sso.has_login()
    password = None
    if not campus_mode:
        with diagnostic_stage("email", "credentials"):
            password, _ = get_password(email_address, use_keychain=True, interactive=False)
    state = get_sync_state(engine, "email", "inbox")
    counts = {"fetched": 0, "inserted": 0, "updated": 0}
    batch_count = 0
    def save_batch(batch):
        nonlocal batch_count
        batch_count += 1
        with diagnostic_stage("email", "persist"):
            records = match_existing_mail(engine, batch.messages) if campus_mode else batch.messages
            persisted = persist_emails(engine, records, cursor=batch.cursor)
        for name in counts:
            counts[name] += getattr(persisted, name)
        print(f"邮箱归档：本轮已保存 {counts['fetched']} 封。", flush=True)
    try:
        if campus_mode:
            result = fetch_campus_mail(email_address, state.cursor if state else None,
                initial_limit=initial_limit, on_batch=save_batch, sso=campus_sso)
            campus_sso.record_synced()
        else:
            result = fetch_incremental_mail(email_address, password, state.cursor if state else None,
                initial_limit=initial_limit, on_batch=save_batch)
    finally:
        campus_sso.close()
    # 兼容第三方/测试同步器没有调用批次回调的情况。
    if batch_count == 0:
        save_batch(result)
    record_event("email", "persist", "counts", **counts)
    print(f"邮箱同步成功：获取 {counts['fetched']}，新增 {counts['inserted']}，更新 {counts['updated']}；最高 UID {result.highest_uid}。")

    try:
        targets = () if campus_mode else get_email_body_backfill_targets(
            engine, email_address, limit=body_backfill_limit
        )
        if targets:
            with diagnostic_stage("email", "body_backfill"):
                backfill = fetch_email_body_backfill(email_address, password, targets)
                updated = persist_email_body_backfill(engine, backfill.updates)
            print(
                "旧邮件正文回填："
                f"候选 {backfill.selected}，尝试 {backfill.attempted}，"
                f"成功 {updated}，失败 {backfill.failed}，"
                f"UIDVALIDITY 不匹配 {backfill.uid_validity_mismatched}。"
            )
    except (MailCheckError, SQLAlchemyError):
        # Incremental mail is already committed. Keep the backfill retryable and do not
        # print exception details that might contain server data or credentials.
        print(
            "警告：旧邮件正文回填本次未完成；新邮件同步已成功，稍后可安全重试。",
            file=sys.stderr,
        )

    if result.bootstrap_truncated:
        print(
            "提示：历史邮件回填尚未完成，下次同步将从已保存游标继续。"
        )


def _record_failure(engine, stage: str | None, message: str) -> None:
    # 数据事务已回滚；另起事务登记失败，让 sync_status 不再显示上一次的“成功”。
    # 数据库尚未就绪（stage 为 None）时无处可写，直接跳过。
    if engine is None or stage is None:
        return
    record_sync_failure(engine, source=stage, resource="run", error=message)


def _tolerate_unencodable_output() -> None:
    # Windows 下 stdout/stderr 被重定向到管道或 DEVNULL 时使用 ANSI 代码页（如 cp936）
    # 且 errors="strict"；课程名/邮件主题中的生僻字符不应让 print 抛错中断整轮同步。
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (AttributeError, OSError, ValueError):
                pass


def main(argv: Sequence[str] | None = None) -> int:
    with diagnostic_run():
        result = _main(argv)
        record_event("sync", "run", "finished", exit_code=result)
        return result


def _main(argv: Sequence[str] | None = None) -> int:
    _tolerate_unencodable_output()
    args = parse_args(argv)
    engine = None
    stage: str | None = None
    try:
        with diagnostic_stage("sync", "database"):
            engine = create_database_engine()
            if getattr(getattr(engine, "dialect", None), "name", None) == "sqlite":
                initialize_desktop_database(engine, skip_import=args.skip_import)
            health = check_database(engine)
        stage = "sync"
        print(
            f"已连接数据库：{health.database} "
            f"（server {health.server_version}）"
        )

        with diagnostic_stage("sync", "settings"):
            settings = SettingsStore().resolve(
                archive_root=args.archive_root,
                auto_download_current_term=False if args.no_download else None,
                organize_by_category=False if args.no_organize_by_category else None,
            )

        failed = False
        if not args.mail_only and not args.term_id and not args.course_id:
            from sjtu_learning_assistant.jaccount_content import sync_jaccount_if_connected
            from sjtu_learning_assistant.jaccount import JAccountError
            from sjtu_learning_assistant.timetable import TimetableError
            try:
                unified_result = sync_jaccount_if_connected(engine)
                if unified_result.get("state") == "synced":
                    print("统一交大内容已同步。")
            except (JAccountError, TimetableError) as exc:
                # 统一登录不影响独立通道；后台绝不发起人工登录。
                print(f"统一交大内容暂未同步：{exc}", file=sys.stderr)
        if not args.mail_only:
            sync_options = {"skipped_course_ids": settings.canvas_skipped_course_ids}
            if args.term_id or args.course_id:
                sync_options.update(term_id=args.term_id or "", course_ids=args.course_id)
            ai_client = None
            if (
                settings.auto_download_current_term
                and not settings.current_term_md_enabled
                and settings.ai_enabled
                and settings.ai_key_saved
            ):
                try:
                    ai_key = get_ai_api_key()
                    if ai_key:
                        ai_client = OpenAIClassificationClient(
                            api_key=ai_key,
                            base_url=settings.ai_base_url,
                            model=settings.ai_model,
                        )
                        from sjtu_learning_assistant.provider_usage import ProviderUsageLedger
                        ai_client.usage_recorder = ProviderUsageLedger(engine).record
                except (AIKeychainError, AIClassificationError):
                    ai_client = None
            if not settings.organize_by_category:
                sync_options["organize_by_category"] = False
            if settings.ai_enabled:
                sync_options["ai_client"] = ai_client
                sync_options["ai_enabled"] = True
            stage = "canvas"
            try:
                with diagnostic_stage("canvas", "sync"):
                    canvas_result = sync_canvas(
                        engine,
                        notify=not args.no_notify and not (args.term_id or args.course_id),
                        download=settings.auto_download_current_term and (
                            not settings.current_term_md_enabled or bool(args.term_id or args.course_id)
                        ),
                        archive_root=Path(settings.archive_root),
                        current_term=args.current_term,
                        **sync_options,
                    )
                    if isinstance(canvas_result, dict) and canvas_result.get("status") == "partial":
                        # 保留成功入库的内容，同时让调用方知道本轮仍有失败资源。
                        failed = True
            except (CanvasCheckError, ArchiveError) as exc:
                # Canvas/下载网络故障不应阻断独立的邮箱；整轮仍保留失败退出码。
                print(f"Canvas 同步失败：{exc}", file=sys.stderr)
                _record_failure(engine, stage, f"Canvas 同步失败：{exc}")
                failed = True
            finally:
                if ai_client is not None:
                    ai_client.close()
        if not args.canvas_only:
            stage = "email"
            email_address = (
                normalize_email(args.email) if args.email else prompt_email()
            )
            with diagnostic_stage("email", "sync"):
                sync_mail(engine, email_address, args.initial_mail_limit)
        return 1 if failed else 0
    except (
        ArchiveError,
        CanvasCheckError,
        MailCheckError,
        DatabaseConfigError,
        DesktopDatabaseError,
        SettingsError,
    ) as exc:
        print(f"同步失败：{exc}", file=sys.stderr)
        _record_failure(engine, stage, f"同步失败：{exc}")
        return 1
    except SQLAlchemyError:
        print("数据库事务失败，未推进对应同步游标。", file=sys.stderr)
        _record_failure(engine, stage, "数据库事务失败，未推进对应同步游标。")
        return 1
    except KeyboardInterrupt:
        print("\n已取消。", file=sys.stderr)
        return 130
    except Exception as exc:
        _record_failure(engine, stage, f"同步异常终止：{type(exc).__name__}")
        raise
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
