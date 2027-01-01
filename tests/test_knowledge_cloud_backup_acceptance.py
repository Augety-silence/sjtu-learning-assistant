from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import time
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from desktop_app import DesktopBridge
from sjtu_learning_assistant.cloud_storage import (
    CloudAuthError,
    CloudConflictError,
    CloudItem,
    CloudNotFoundError,
)
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge, CompiledKnowledgeError
from sjtu_learning_assistant.course_scope import knowledge_metadata
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.knowledge_wiki import CourseWiki
from sjtu_learning_assistant.local_settings import SettingsStore
from sjtu_learning_assistant.models import Base, Course, CourseFile


class FakeCloudStorageProvider:
    """In-memory fake CloudStorageProvider for black-box acceptance tests."""

    def __init__(self) -> None:
        self.nodes: dict[tuple[str, ...], CloudItem] = {}
        self.blobs: dict[tuple[str, ...], bytes] = {}
        self.auth_error: Exception | None = None
        self._lock = threading.Lock()

    def put_file(self, *path: str, data: bytes, modified_at: str = "2026-12-26T12:00:00Z") -> None:
        key = tuple(path)
        with self._lock:
            self.nodes[key] = CloudItem(
                name=key[-1],
                path=key,
                is_directory=False,
                size=len(data),
                modified_at=modified_at,
            )
            self.blobs[key] = data

    def put_dir(self, *path: str, modified_at: str = "2026-12-26T12:00:00Z") -> None:
        key = tuple(path)
        with self._lock:
            self.nodes[key] = CloudItem(
                name=key[-1],
                path=key,
                is_directory=True,
                size=None,
                modified_at=modified_at,
            )

    def get_info(self, path):
        if self.auth_error is not None:
            raise self.auth_error
        key = tuple(path)
        with self._lock:
            if key not in self.nodes:
                raise CloudNotFoundError("远端路径不存在。", status_code=404)
            return self.nodes[key]

    def ensure_directory(self, path):
        if self.auth_error is not None:
            raise self.auth_error
        current = ()
        for part in tuple(path):
            current += (part,)
            with self._lock:
                existing = self.nodes.get(current)
                if existing is not None:
                    if not existing.is_directory:
                        raise CloudConflictError("创建目录失败：同名项目不是目录。", status_code=409)
                else:
                    self.nodes[current] = CloudItem(
                        name=current[-1],
                        path=current,
                        is_directory=True,
                        size=None,
                        modified_at="2026-12-26T12:00:00Z",
                    )

    def iter_directory(self, path, *, page_size=100):
        if self.auth_error is not None:
            raise self.auth_error
        parent = tuple(path)
        with self._lock:
            if parent and (parent not in self.nodes or not self.nodes[parent].is_directory):
                raise CloudNotFoundError("目录不存在。", status_code=404)
            children = [node for key, node in self.nodes.items() if key[:-1] == parent]
        for child in children:
            yield child

    def _upload(self, path, source, *, overwrite=False):
        if self.auth_error is not None:
            raise self.auth_error
        key = tuple(path)
        payload = source.read()
        with self._lock:
            if key in self.nodes and not overwrite:
                raise CloudConflictError("远端文件已存在。", status_code=409)
            self.nodes[key] = CloudItem(
                name=key[-1],
                path=key,
                is_directory=False,
                size=len(payload),
                modified_at="2026-12-26T13:10:00Z",
            )
            self.blobs[key] = payload
            return self.nodes[key]

    def simple_upload(self, path, source, *, overwrite=False):
        return self._upload(path, source, overwrite=overwrite)

    def multipart_upload(self, path, source, *, overwrite=False, chunk_size=4 * 1024 * 1024):
        return self._upload(path, source, overwrite=overwrite)

    def download_stream(self, path, *, chunk_size=64 * 1024):
        if self.auth_error is not None:
            raise self.auth_error
        key = tuple(path)
        with self._lock:
            if key not in self.blobs:
                raise CloudNotFoundError("远端文件不存在。", status_code=404)
            data = self.blobs[key]
        for idx in range(0, len(data), max(1, min(chunk_size, 4096))):
            yield data[idx : idx + max(1, min(chunk_size, 4096))]

    def close(self) -> None:
        pass


def _poll_bridge_job(bridge: DesktopBridge, kind: str, *, timeout: float = 10.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        res = bridge.invoke("knowledge_cloud_backup_status", {"refresh": False})
        assert res["ok"], res
        job = res["data"][f"{kind}_job"]
        if job["status"] != "running":
            return job
        time.sleep(0.02)
    raise AssertionError(f"{kind} job did not finish within {timeout}s")


def _fake_wiki_runner(_model: str, _system: str, content: str) -> str:
    data = json.loads(content)
    ids = [source["id"] for source in data["sources"]]
    if "draft" in data:
        return json.dumps({"approved": True, "covered_documents": ids, "issues": []})
    return json.dumps(
        {
            "title": f"{data['course']}知识图谱",
            "overview": f"核心知识总结 [source:{ids[0]}]",
            "covered_documents": ids,
            "concepts": [
                {
                    "name": "事务隔离级别",
                    "aliases": ["Isolation"],
                    "markdown": f"可串行化与快照隔离 [source:{ids[0]}]",
                    "source_ids": ids,
                }
            ],
            "relations": [],
        },
        ensure_ascii=False,
    )


class KnowledgeCloudBackupAcceptanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        app_support = self.root / "app_support"
        app_support.mkdir(parents=True, exist_ok=True)
        env_patch = patch.dict(os.environ, {"SJTU_APP_SUPPORT_DIR": str(app_support)})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.cloud = FakeCloudStorageProvider()
        # Preserve existing cloud Archive area to verify isolation
        self.cloud.put_dir("SJTU Learning Assistant", "Archive")
        self.cloud.put_file("SJTU Learning Assistant", "Archive", "raw-course.pdf", data=b"%PDF-raw")

    def _create_device(self, name: str) -> tuple[Path, object, SettingsStore, DashboardService, DesktopBridge]:
        dev_root = self.root / name
        archive_root = dev_root / "archive"
        archive_root.mkdir(parents=True, exist_ok=True)
        db_path = dev_root / "app.db"
        engine = create_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(engine)
        settings_store = SettingsStore(dev_root / "settings.json")
        settings_store.update({"archive_root": str(archive_root)})
        service = DashboardService(
            engine,
            archive_root=archive_root,
            settings_store=settings_store,
            cloud_provider_factory=lambda: self.cloud,
            local_projects_path=dev_root / "local-projects.json",
        )
        bridge = DesktopBridge(service)
        self.addCleanup(engine.dispose)
        self.addCleanup(service.close)
        return archive_root, engine, settings_store, service, bridge

    def _seed_device_a(self, archive_a: Path, engine_a) -> dict[str, str]:
        km_a = archive_a / "Knowledge Markdown"
        rel_fall = "2026-2027 Fall/数据库原理/课件/第3章_事务.pdf"
        orig_fall = archive_a / rel_fall
        orig_fall.parent.mkdir(parents=True, exist_ok=True)
        orig_fall.write_bytes(b"%PDF-1.5-fall")

        rel_spring = "2025-2026 Spring/操作系统/课件/进程调度.pdf"
        orig_spring = archive_a / rel_spring
        orig_spring.parent.mkdir(parents=True, exist_ok=True)
        orig_spring.write_bytes(b"%PDF-1.5-spring")

        (km_a / "Courses" / (rel_fall + ".md")).parent.mkdir(parents=True, exist_ok=True)
        (km_a / "Courses" / (rel_fall + ".md")).write_text(
            "# 第三章 事务管理\n\nACID 特性与两阶段锁协议。", encoding="utf-8"
        )
        (km_a / "Courses" / (rel_spring + ".md")).parent.mkdir(parents=True, exist_ok=True)
        (km_a / "Courses" / (rel_spring + ".md")).write_text(
            "# 进程调度\n\n时间片轮转与多级反馈队列。", encoding="utf-8"
        )
        (km_a / "Recordings ASR").mkdir(parents=True, exist_ok=True)
        (km_a / "Recordings ASR/lecture03.md").write_text("# 课堂录音转写\n\n锁粒度讨论。", encoding="utf-8")
        (km_a / "90_Inbox/Documents/doc1").mkdir(parents=True, exist_ok=True)
        (km_a / "90_Inbox/Documents/doc1/document.md").write_text("# Inbox 编译产物", encoding="utf-8")
        (km_a / "90_Inbox/Documents/doc1/manifest.json").write_text('{"pages": 1}', encoding="utf-8")
        (km_a / "90_Inbox/Documents/doc1/raw.jpg").write_bytes(b"\xff\xd8\xff\xe0heavy-image")
        (km_a / "Current Term/Documents/item1").mkdir(parents=True, exist_ok=True)
        (km_a / "Current Term/Documents/item1/doc.md").write_text("# Current Term MD", encoding="utf-8")
        (km_a / "Current Term/Documents/item1/thumb.png").write_bytes(b"\x89PNG-heavy")
        (km_a / "99_System").mkdir(parents=True, exist_ok=True)
        (km_a / "99_System/Document-Compiler.lock").write_text("99999", encoding="utf-8")

        sync_manifest = {
            "version": 1,
            "source_root": str(archive_a),
            "items": {
                rel_fall: {"text_ready": True, "status": "completed", "contract": "course-summary-v1"},
                rel_spring: {"text_ready": True, "status": "completed", "contract": "course-summary-v1"},
            },
            "quota": {"day": "2026-12-26", "used": 2},
        }
        (km_a / "99_System/Course-Sync.json").write_text(json.dumps(sync_manifest, ensure_ascii=False), encoding="utf-8")

        with Session(engine_a) as session:
            c_fall = Course(
                source_id="93157",
                name="数据库原理",
                term_name="2026-2027 Fall",
                raw_data={"id": 93157, "term": {"id": 30, "name": "2026-2027 Fall"}},
            )
            c_spring = Course(
                source_id="81002",
                name="操作系统",
                term_name="2025-2026 Spring",
                raw_data={"id": 81002, "term": {"id": 29, "name": "2025-2026 Spring"}},
            )
            session.add_all([c_fall, c_spring])
            session.flush()
            now_utc = datetime.now(timezone.utc)
            session.add_all(
                [
                    CourseFile(
                        source_id="cf-1",
                        course_id=c_fall.id,
                        display_name="第3章_事务.pdf",
                        local_path=str(orig_fall),
                        download_status="downloaded",
                        is_active=True,
                        last_seen_at=now_utc,
                    ),
                    CourseFile(
                        source_id="cf-2",
                        course_id=c_spring.id,
                        display_name="进程调度.pdf",
                        local_path=str(orig_spring),
                        download_status="downloaded",
                        is_active=True,
                        last_seen_at=now_utc,
                    ),
                ]
            )
            session.commit()

        ck_a = CompiledKnowledge(
            lambda: SimpleNamespace(archive_root=str(archive_a)),
            archive_a.parent / "projects.json",
            metadata=lambda: knowledge_metadata(engine_a, archive_a),
            engine=engine_a,
        )
        wiki_a = CourseWiki(ck_a, _fake_wiki_runner)
        wiki_res = wiki_a.refresh()
        self.assertEqual(2, wiki_res["built"])
        return {"rel_fall": rel_fall, "rel_spring": rel_spring}

    def test_cross_device_backup_and_non_conflicting_disaster_recovery(self) -> None:
        archive_a, engine_a, _store_a, _svc_a, bridge_a = self._create_device("device_a")
        seeded = self._seed_device_a(archive_a, engine_a)

        # Device A: inspect initial status & perform one-click backup via DesktopBridge
        st0 = bridge_a.invoke("knowledge_cloud_backup_status", {"refresh": True})
        self.assertTrue(st0["ok"], st0)
        self.assertTrue(st0["data"]["available"])
        self.assertEqual("交大学习助手", st0["data"]["remote_folder"])
        self.assertEqual([], st0["data"]["remote_backups"])
        self.assertGreaterEqual(st0["data"]["local_summary"]["total_files"], 6)

        start_b = bridge_a.invoke("knowledge_cloud_backup_start", {})
        self.assertTrue(start_b["ok"], start_b)
        self.assertEqual("started", start_b["data"]["status"])
        backup_job = _poll_bridge_job(bridge_a, "backup")
        self.assertEqual("completed", backup_job["status"], backup_job)

        remote_path = tuple(backup_job["result"]["remote_path"])
        self.assertEqual("交大学习助手", remote_path[0])
        self.assertIn(("SJTU Learning Assistant", "Archive", "raw-course.pdf"), self.cloud.blobs)

        # Verify packaged zip exclusions and manifest privacy
        with zipfile.ZipFile(io.BytesIO(self.cloud.blobs[remote_path]), "r") as zf:
            names = set(zf.namelist())
            self.assertIn(f"Courses/{seeded['rel_fall']}.md", names)
            self.assertIn("99_System/Course-Sync.json", names)
            self.assertIn("99_System/Course-Wiki.json", names)
            self.assertIn("Recordings ASR/lecture03.md", names)
            self.assertIn("90_Inbox/Documents/doc1/document.md", names)
            self.assertIn("Current Term/Documents/item1/doc.md", names)
            self.assertNotIn("99_System/Document-Compiler.lock", names)
            self.assertNotIn("90_Inbox/Documents/doc1/raw.jpg", names)
            self.assertNotIn("Current Term/Documents/item1/thumb.png", names)
            manifest_raw = zf.read("BACKUP_MANIFEST.json").decode("utf-8")
            self.assertNotIn(str(self.root), manifest_raw)

        # Device B: different archive_root, empty DB, no raw Canvas files
        archive_b, engine_b, _store_b, _svc_b, bridge_b = self._create_device("device_b")
        st_b0 = bridge_b.invoke("knowledge_cloud_backup_status", {"refresh": True})
        self.assertTrue(st_b0["ok"], st_b0)
        self.assertFalse(st_b0["data"]["local_exists"])
        self.assertEqual(1, len(st_b0["data"]["remote_backups"]))

        start_r = bridge_b.invoke("knowledge_cloud_restore_start", {})
        self.assertTrue(start_r["ok"], start_r)
        restore_job = _poll_bridge_job(bridge_b, "restore")
        self.assertEqual("completed", restore_job["status"], restore_job)
        self.assertEqual(0, restore_job["result"]["conflicted_files"])
        self.assertIsNone(restore_job["result"]["conflict_backup_relpath"])
        self.assertGreater(restore_job["result"]["restored_files"], 0)

        km_b = archive_b / "Knowledge Markdown"
        sync_b = json.loads((km_b / "99_System/Course-Sync.json").read_text(encoding="utf-8"))
        self.assertEqual(str(archive_b), sync_b["source_root"])
        self.assertTrue(sync_b["items"][seeded["rel_fall"]]["restored_from_cloud"])
        wiki_b_json = json.loads((km_b / "99_System/Course-Wiki.json").read_text(encoding="utf-8"))
        self.assertEqual(2, len(wiki_b_json["courses"]))

        # Verify CompiledKnowledge & CourseWiki readability through DesktopBridge and domain APIs
        search_res = bridge_b.invoke("compiled_knowledge_search", {"query": "两阶段锁"})
        self.assertTrue(search_res["ok"], search_res)
        self.assertEqual(1, search_res["data"]["count"])
        doc_id = search_res["data"]["items"][0]["id"]

        read_res = bridge_b.invoke("compiled_knowledge_read", {"document_id": doc_id})
        self.assertTrue(read_res["ok"], read_res)
        self.assertIn("ACID 特性", read_res["data"]["text"])

        wiki_res = bridge_b.invoke("compiled_knowledge_wiki", {"scope": "current_term"})
        self.assertTrue(wiki_res["ok"], wiki_res)
        self.assertEqual("current_term", wiki_res["data"]["scope_status"])
        self.assertEqual(1, wiki_res["data"]["count"])
        self.assertEqual("数据库原理", wiki_res["data"]["items"][0]["course"])

        ck_b = CompiledKnowledge(
            lambda: SimpleNamespace(archive_root=str(archive_b)),
            archive_b.parent / "projects.json",
            metadata=lambda: knowledge_metadata(engine_b, archive_b),
            engine=engine_b,
        )
        wiki_domain = CourseWiki(ck_b)
        page_res = wiki_domain.browse(page_id=wiki_res["data"]["items"][0]["page_id"])
        self.assertIn("事务隔离级别", page_res["text"])

    def test_cross_device_restore_with_conflicting_and_local_only_state(self) -> None:
        # Device A creates backup
        archive_a, engine_a, _store_a, _svc_a, bridge_a = self._create_device("device_a_conflict")
        seeded = self._seed_device_a(archive_a, engine_a)
        self.assertTrue(bridge_a.invoke("knowledge_cloud_backup_start", {})["ok"])
        self.assertEqual("completed", _poll_bridge_job(bridge_a, "backup")["status"])

        # Device C has pre-existing conflicting file, local-only file, and local-only manifest items
        archive_c, engine_c, _store_c, _svc_c, bridge_c = self._create_device("device_c_conflict")
        km_c = archive_c / "Knowledge Markdown"
        fall_md_rel = f"Courses/{seeded['rel_fall']}.md"
        (km_c / fall_md_rel).parent.mkdir(parents=True, exist_ok=True)
        (km_c / fall_md_rel).write_text("# 本地手写笔记\n\n未同步的本地修改。", encoding="utf-8")

        spring_md_rel = f"Courses/{seeded['rel_spring']}.md"
        (km_c / spring_md_rel).parent.mkdir(parents=True, exist_ok=True)
        (km_c / spring_md_rel).write_text("# 进程调度\n\n时间片轮转与多级反馈队列。", encoding="utf-8")

        local_only_rel = "2026-2027 Fall/机器学习/笔记.pdf"
        (archive_c / local_only_rel).parent.mkdir(parents=True, exist_ok=True)
        (archive_c / local_only_rel).write_bytes(b"%PDF-local-only")
        (km_c / "Courses" / (local_only_rel + ".md")).parent.mkdir(parents=True, exist_ok=True)
        (km_c / "Courses" / (local_only_rel + ".md")).write_text("# 本地独有课程笔记\n\n梯度下降。", encoding="utf-8")

        (km_c / "99_System").mkdir(parents=True, exist_ok=True)
        (km_c / "99_System/Course-Sync.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "source_root": str(archive_c),
                    "items": {
                        local_only_rel: {"text_ready": True, "status": "completed", "contract": "course-summary-v1"},
                    },
                    "quota": {"day": "2026-12-26", "used": 1},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (km_c / "99_System/Course-Wiki.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "contract": "course-wiki-v1",
                    "courses": {
                        "local-only-course-cid": {"status": "partial", "pages": []},
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        # Execute restore via DesktopBridge
        start_r = bridge_c.invoke("knowledge_cloud_restore_start", {})
        self.assertTrue(start_r["ok"], start_r)
        restore_job = _poll_bridge_job(bridge_c, "restore")
        self.assertEqual("completed", restore_job["status"], restore_job)

        result = restore_job["result"]
        conflict_dir = result["conflict_backup_relpath"]
        self.assertIsNotNone(conflict_dir)
        self.assertTrue(conflict_dir.startswith(".restore-conflicts/"))
        self.assertGreaterEqual(result["conflicted_files"], 3)  # fall_md + Course-Sync + Course-Wiki
        self.assertGreaterEqual(result["unchanged_files"], 1)  # spring_md
        self.assertGreaterEqual(result["preserved_local_files"], 1)  # local_only_rel.md

        # Pre-restore conflicting files were safely backed up before overwriting
        self.assertEqual(
            "# 本地手写笔记\n\n未同步的本地修改。",
            (km_c / conflict_dir / fall_md_rel).read_text(encoding="utf-8"),
        )
        self.assertEqual(
            "# 第三章 事务管理\n\nACID 特性与两阶段锁协议。",
            (km_c / fall_md_rel).read_text(encoding="utf-8"),
        )
        self.assertTrue((km_c / conflict_dir / "99_System/Course-Sync.json").is_file())
        self.assertTrue((km_c / conflict_dir / "99_System/Course-Wiki.json").is_file())

        # Local-only file preserved & manifests merged + normalized
        self.assertEqual(
            "# 本地独有课程笔记\n\n梯度下降。",
            (km_c / "Courses" / (local_only_rel + ".md")).read_text(encoding="utf-8"),
        )
        merged_sync = json.loads((km_c / "99_System/Course-Sync.json").read_text(encoding="utf-8"))
        self.assertEqual(str(archive_c), merged_sync["source_root"])
        self.assertIn(local_only_rel, merged_sync["items"])
        self.assertIn(seeded["rel_fall"], merged_sync["items"])

        merged_wiki = json.loads((km_c / "99_System/Course-Wiki.json").read_text(encoding="utf-8"))
        self.assertIn("local-only-course-cid", merged_wiki["courses"])
        self.assertGreaterEqual(len(merged_wiki["courses"]), 3)

        # CompiledKnowledge reads both restored and local-only files, never indexing .restore-conflicts/
        ck_c = CompiledKnowledge(
            lambda: SimpleNamespace(archive_root=str(archive_c)),
            archive_c.parent / "projects.json",
            metadata=lambda: knowledge_metadata(engine_c, archive_c),
            engine=engine_c,
        )
        all_docs = ck_c.search("")
        self.assertEqual(3, all_docs["count"])
        self.assertEqual(0, ck_c.search("本地手写笔记")["count"])
        self.assertEqual(1, ck_c.search("梯度下降")["count"])
        self.assertEqual(1, ck_c.search("两阶段锁")["count"])
        wiki_c = CourseWiki(ck_c).browse(scope="all")
        self.assertEqual(3, wiki_c["count"])
        by_course = {item["course"]: item for item in wiki_c["items"]}
        self.assertEqual("completed", by_course["数据库原理"]["status"])
        self.assertEqual("completed", by_course["操作系统"]["status"])
        self.assertEqual("pending", by_course["机器学习"]["status"])

    def test_cross_device_restored_wiki_remains_readable_when_other_device_sources_absent(self) -> None:
        """Restored Wiki built with cross-device sources (e.g. transcripts/current-term-md) stays readable,
        while tampered pages or modified local sources are still rejected."""
        archive_a, engine_a, _store_a, _svc_a, bridge_a = self._create_device("device_a_xsrc")
        seeded = self._seed_device_a(archive_a, engine_a)
        km_a = archive_a / "Knowledge Markdown"

        # Simulate Device A having a Wiki publication referencing an extra source (e.g. transcript on Device A)
        wiki_path = km_a / "99_System/Course-Wiki.json"
        wiki_state = json.loads(wiki_path.read_text(encoding="utf-8"))
        # Pick the fall course record (数据库原理)
        fall_cid = next(
            cid for cid, rec in wiki_state["courses"].items()
            if any("数据库原理" in p.get("relative_path", "") for p in rec.get("pages", []))
        )
        rec = wiki_state["courses"][fall_cid]
        extra_sid = "a" * 32
        extra_sha = "b" * 64
        rec["source_ids"] = sorted(set(rec["source_ids"]) | {extra_sid})
        for page in rec["pages"]:
            page["source_ids"] = sorted(set(page["source_ids"]) | {extra_sid})
        # Update review.json on Device A to include the extra approved source
        rev_path = km_a / Path(rec["pages"][0]["relative_path"]).parent / "review.json"
        rev_data = json.loads(rev_path.read_text(encoding="utf-8"))
        rev_data["sources"].append({"id": extra_sid, "sha256": extra_sha})
        rev_data["review"]["covered_documents"] = sorted(rec["source_ids"])
        rev_path.write_text(json.dumps(rev_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        wiki_path.write_text(json.dumps(wiki_state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        self.assertTrue(bridge_a.invoke("knowledge_cloud_backup_start", {})["ok"])
        self.assertEqual("completed", _poll_bridge_job(bridge_a, "backup")["status"])

        # Restore onto Device B (which does NOT have extra_sid in its local catalog)
        archive_b, engine_b, _store_b, _svc_b, bridge_b = self._create_device("device_b_xsrc")
        self.assertTrue(bridge_b.invoke("knowledge_cloud_restore_start", {})["ok"])
        self.assertEqual("completed", _poll_bridge_job(bridge_b, "restore")["status"])

        km_b = archive_b / "Knowledge Markdown"
        restored_wiki_json = json.loads((km_b / "99_System/Course-Wiki.json").read_text(encoding="utf-8"))
        self.assertTrue(restored_wiki_json["courses"][fall_cid]["restored_from_cloud"])

        # Verify restored Wiki is readable via DesktopBridge and CourseWiki domain API
        wiki_res = bridge_b.invoke("compiled_knowledge_wiki", {"scope": "current_term", "include_topics": "all"})
        self.assertTrue(wiki_res["ok"], wiki_res)
        self.assertEqual(1, wiki_res["data"]["count"])
        course_item = wiki_res["data"]["items"][0]
        self.assertEqual("数据库原理", course_item["course"])
        self.assertEqual("partial", course_item["status"])
        self.assertEqual("", course_item["fallback_reason"])
        self.assertEqual(2, course_item["published_count"])
        self.assertIsNotNone(course_item["page_id"])
        self.assertGreaterEqual(course_item["total_topics"], 1)

        page_res = bridge_b.invoke("compiled_knowledge_wiki", {"page_id": course_item["page_id"]})
        self.assertTrue(page_res["ok"], page_res)
        self.assertIn("事务隔离级别", page_res["data"]["text"])

        # Verify legacy v2.1.8 restore (without restored_from_cloud on Course-Wiki.json) also works via Course-Sync metadata
        restored_wiki_json["courses"][fall_cid].pop("restored_from_cloud", None)
        (km_b / "99_System/Course-Wiki.json").write_text(
            json.dumps(restored_wiki_json, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        legacy_res = bridge_b.invoke("compiled_knowledge_wiki", {"scope": "current_term"})
        self.assertTrue(legacy_res["ok"], legacy_res)
        self.assertEqual("partial", legacy_res["data"]["items"][0]["status"])

        # Edge case 0: independently regenerated per-device transcript (outside Knowledge Markdown) with a
        # different SHA-256 must NOT invalidate the cloud-restored Wiki when backed-up course MD still matches.
        ck_b = CompiledKnowledge(
            lambda: SimpleNamespace(archive_root=str(archive_b)),
            archive_b.parent / "projects.json",
            metadata=lambda: knowledge_metadata(engine_b, archive_b),
            engine=engine_b,
        )
        wiki_b = CourseWiki(ck_b)
        groups_b = wiki_b._snapshot(ck_b._catalog(), allow_partial=True)
        fall_group = next(g for g in groups_b if g["id"] == fall_cid)
        fall_group_with_transcript = {
            **fall_group,
            "ready": [
                *fall_group["ready"],
                {
                    "id": extra_sid,
                    "title": "课堂回放总结.md",
                    "citation": "课堂字幕与总结/fake/lesson.md",
                    "status": "completed",
                    "abstract": "",
                    "text": "另一台设备重新生成的课堂总结",
                    "sha256": "c" * 64,
                    "canonical_sha256": "c" * 64,
                },
            ],
        }
        pub_xtranscript = wiki_b._verified_cloud_restored_publication(
            fall_group_with_transcript, restored_wiki_json["courses"][fall_cid]
        )
        self.assertEqual("partial", pub_xtranscript["status"])
        self.assertGreaterEqual(len(pub_xtranscript["pages"]), 2)

        # Edge case 0b: modifying a backed-up Recordings ASR source MUST invalidate the restored Wiki (not treated as external transcript)
        fall_group_with_modified_asr = {
            **fall_group,
            "ready": [
                *fall_group["ready"],
                {
                    "id": extra_sid,
                    "title": "录播转写.md",
                    "citation": "录播原始转写（人工未校对）/Recordings ASR/2026-2027 Fall/数据库原理/rec.md",
                    "status": "completed",
                    "abstract": "",
                    "text": "被用户本地修改过的录播转写",
                    "sha256": "d" * 64,
                    "canonical_sha256": "d" * 64,
                },
            ],
        }
        with self.assertRaises(CompiledKnowledgeError):
            wiki_b._verified_cloud_restored_publication(
                fall_group_with_modified_asr, restored_wiki_json["courses"][fall_cid]
            )

        # Edge case 0c: non-batched cloud-restored Wiki where ALL covered sources exist locally with matching
        # SHA-256, plus an additional local document on Device B (fingerprint changed), MUST remain readable as partial.
        fall_group_with_extra_local_doc = {
            **fall_group,
            "fingerprint": "f" * 64,
            "ready": [
                *fall_group["ready"],
                {
                    "id": extra_sid,
                    "title": "课堂回放总结.md",
                    "citation": "课堂字幕与总结/fake/lesson.md",
                    "status": "completed",
                    "abstract": "",
                    "text": "与备份哈希一致的来源",
                    "sha256": extra_sha,
                    "canonical_sha256": extra_sha,
                },
                {
                    "id": "e" * 32,
                    "title": "本地新增课件.md",
                    "citation": "自动课件 Markdown/2026-2027 Fall/数据库原理/extra.md",
                    "status": "completed",
                    "abstract": "",
                    "text": "设备 B 本地新下载的一份课件",
                    "sha256": "e" * 64,
                    "canonical_sha256": "e" * 64,
                },
            ],
        }
        with self.assertRaises(CompiledKnowledgeError):
            wiki_b._verified_publication(
                fall_group_with_extra_local_doc, restored_wiki_json["courses"][fall_cid]
            )
        pub_extra_local = wiki_b._verified_cloud_restored_publication(
            fall_group_with_extra_local_doc, restored_wiki_json["courses"][fall_cid]
        )
        self.assertEqual("partial", pub_extra_local["status"])
        self.assertGreaterEqual(len(pub_extra_local["pages"]), 2)

        # Edge case 1: modifying a local overlapping source MUST still mark Wiki stale
        local_md = km_b / "Courses" / (seeded["rel_fall"] + ".md")
        original_md = local_md.read_text(encoding="utf-8")
        local_md.write_text(original_md + "\n\n新增修改内容。", encoding="utf-8")
        stale_res = bridge_b.invoke("compiled_knowledge_wiki", {"scope": "current_term"})
        self.assertTrue(stale_res["ok"], stale_res)
        self.assertEqual("pending", stale_res["data"]["items"][0]["status"])
        self.assertEqual("wiki_stale", stale_res["data"]["items"][0]["fallback_reason"])
        local_md.write_text(original_md, encoding="utf-8")

        # Edge case 2: tampering a restored Wiki page on disk MUST reject publication
        wiki_page_path = km_b / restored_wiki_json["courses"][fall_cid]["pages"][0]["relative_path"]
        original_page = wiki_page_path.read_text(encoding="utf-8")
        wiki_page_path.write_text(original_page + "\ntampered", encoding="utf-8")
        tampered_res = bridge_b.invoke("compiled_knowledge_wiki", {"scope": "current_term"})
        self.assertTrue(tampered_res["ok"], tampered_res)
        self.assertEqual("pending", tampered_res["data"]["items"][0]["status"])
        self.assertIsNone(tampered_res["data"]["items"][0]["page_id"])
        wiki_page_path.write_text(original_page, encoding="utf-8")

        # Edge case 3: missing review.json MUST reject publication
        rev_b = km_b / Path(restored_wiki_json["courses"][fall_cid]["pages"][0]["relative_path"]).parent / "review.json"
        rev_b.unlink()
        unreviewed_res = bridge_b.invoke("compiled_knowledge_wiki", {"scope": "current_term"})
        self.assertTrue(unreviewed_res["ok"], unreviewed_res)
        self.assertEqual("pending", unreviewed_res["data"]["items"][0]["status"])
        self.assertIsNone(unreviewed_res["data"]["items"][0]["page_id"])

    def test_bridge_surfaces_redacted_errors_when_cloud_auth_fails(self) -> None:
        _archive, _engine, _store, _svc, bridge = self._create_device("device_auth_err")
        self.cloud.auth_error = CloudAuthError("UserToken=/Users/alice/secret-token expired")

        res = bridge.invoke("knowledge_cloud_backup_status", {"refresh": True})
        self.assertFalse(res["ok"])
        self.assertEqual("auth_required", res["error"]["code"])
        self.assertNotIn("/Users/alice", res["error"]["message"])
        self.assertNotIn("secret-token", res["error"]["message"])
