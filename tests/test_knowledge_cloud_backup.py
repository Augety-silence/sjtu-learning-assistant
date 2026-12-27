from __future__ import annotations

import hashlib
import io
import json
import os
import stat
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

from desktop_app import DesktopBridge
from sjtu_learning_assistant.campus_cloud import CampusCloudPanProvider
from sjtu_learning_assistant.cloud_storage import (
    CloudAuthError,
    CloudConflictError,
    CloudItem,
    CloudNetworkError,
    CloudNotFoundError,
    CloudTimeoutError,
)
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.knowledge_cloud_backup import (
    BACKUP_MANIFEST_NAME,
    KnowledgeCloudBackupError,
    KnowledgeCloudBackupService,
    REMOTE_KB_FOLDER,
)
from sjtu_learning_assistant.knowledge_wiki import CourseWiki
from sjtu_learning_assistant.local_settings import LocalSettings, SettingsStore
from sjtu_learning_assistant.models import Base, Course, CourseFile


def _cloud_item(path, *, directory=False, size=None, modified="2026-12-26T12:00:00Z"):
    return CloudItem(
        name=path[-1],
        path=tuple(path),
        is_directory=directory,
        size=size,
        modified_at=modified,
    )


class FakeCloudPan:
    """In-memory SJTU Cloud Pan provider for KnowledgeCloudBackupService tests."""

    def __init__(self):
        self.nodes: dict[tuple[str, ...], CloudItem] = {}
        self.blobs: dict[tuple[str, ...], bytes] = {}
        self.calls: list[tuple] = []
        self.iter_calls = 0
        self.download_calls = 0
        self.upload_error: Exception | None = None
        self.download_chunks_override: list[bytes] | None = None
        self.block_upload = threading.Event()
        self.upload_started = threading.Event()

    def add(self, *path, directory=False, data=b"", modified="2026-12-26T12:00:00Z"):
        key = tuple(path)
        self.nodes[key] = _cloud_item(
            key,
            directory=directory,
            size=None if directory else len(data),
            modified=modified,
        )
        if not directory:
            self.blobs[key] = data

    def get_info(self, path):
        key = tuple(path)
        if key not in self.nodes:
            raise CloudNotFoundError("项目不存在。", status_code=404)
        return self.nodes[key]

    def ensure_directory(self, path):
        current = ()
        for part in tuple(path):
            current += (part,)
            if current in self.nodes:
                if not self.nodes[current].is_directory:
                    raise CloudConflictError("创建目录失败：同名项目不是目录。", status_code=409)
            else:
                self.add(*current, directory=True)

    def create_directory(self, path):
        key = tuple(path)
        if key in self.nodes:
            raise CloudConflictError("SameNameDirectoryOrFileExists", status_code=409)
        self.add(*key, directory=True)

    def iter_directory(self, path, *, page_size=100):
        self.iter_calls += 1
        parent = tuple(path)
        if parent and (parent not in self.nodes or not self.nodes[parent].is_directory):
            raise CloudNotFoundError("目录不存在。", status_code=404)
        for key, node in list(self.nodes.items()):
            if key[:-1] == parent:
                yield node

    def _consume_upload(self, path, source, overwrite):
        key = tuple(path)
        self.upload_started.set()
        if self.block_upload.is_set():
            while self.block_upload.is_set():
                time.sleep(0.01)
        if key in self.nodes and not overwrite:
            raise CloudConflictError("SameNameDirectoryOrFileExists", status_code=409)
        chunks = []
        while True:
            chunk = source.read(16)
            if not chunk:
                break
            chunks.append(chunk)
        if self.upload_error is not None:
            raise self.upload_error
        payload = b"".join(chunks)
        self.add(*key, data=payload)
        return self.nodes[key]

    def simple_upload(self, path, source, *, overwrite=False):
        self.calls.append(("simple_upload", tuple(path), overwrite))
        return self._consume_upload(path, source, overwrite)

    def multipart_upload(self, path, source, *, overwrite=False, chunk_size=4 * 1024 * 1024):
        self.calls.append(("multipart_upload", tuple(path), overwrite, chunk_size))
        return self._consume_upload(path, source, overwrite)

    def download_stream(self, path, *, chunk_size=64 * 1024):
        self.download_calls += 1
        if self.download_chunks_override is not None:
            for chunk in self.download_chunks_override:
                yield chunk
            return
        data = self.blobs[tuple(path)]
        for i in range(0, len(data), max(1, min(chunk_size, 1024))):
            yield data[i : i + max(1, min(chunk_size, 1024))]

    def close(self):
        pass


def _wait_for_job(service: KnowledgeCloudBackupService, kind: str, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snap = service.status(refresh=False)
        job = snap[f"{kind}_job"]
        if job["status"] != "running":
            return job
        time.sleep(0.01)
    raise AssertionError(f"{kind} job did not finish within {timeout}s")


def _build_valid_zip(entries: dict[str, bytes], *, course_metadata: dict | None = None, tamper_manifest: callable | None = None) -> bytes:
    buf = io.BytesIO()
    manifest_files = {}
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel, data in entries.items():
            zf.writestr(rel, data)
            manifest_files[rel] = {
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        manifest = {
            "schema_version": 1,
            "kind": "sjtu_knowledge_base_backup",
            "created_at": "2026-12-26T12:00:00+00:00",
            "app_version": "2.1.7",
            "platform": "darwin",
            "file_count": len(manifest_files),
            "total_bytes": sum(len(v) for v in entries.values()),
            "course_metadata": course_metadata or {},
            "files": manifest_files,
        }
        if tamper_manifest is not None:
            tamper_manifest(manifest)
        zf.writestr(BACKUP_MANIFEST_NAME, json.dumps(manifest, ensure_ascii=False).encode("utf-8"))
    return buf.getvalue()


class KnowledgeCloudBackupUnitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.archive = self.root / "archive"
        self.km = self.archive / "Knowledge Markdown"
        self.pan = FakeCloudPan()
        self.clock_now = [100.0]
        self.settings = LocalSettings(archive_root=str(self.archive))

    def tearDown(self):
        self.temp.cleanup()

    def _service(self, **kwargs) -> KnowledgeCloudBackupService:
        return KnowledgeCloudBackupService(
            lambda: self.settings,
            lambda: self.pan,
            clock=lambda: self.clock_now[0],
            **kwargs,
        )

    def _write_km(self, rel: str, content: bytes | str) -> Path:
        path = self.km / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def test_packaging_scope_excludes_heavy_binaries_locks_dotfiles_and_symlinks(self):
        self._write_km("Courses/2026-2027 Fall/DB/lecture1.pdf.md", "# Lecture 1\nRelational Algebra")
        self._write_km("Wiki/2026-2027 Fall/DB/index.md", "# Wiki Index")
        self._write_km("Recordings ASR/rec1.md", "# Recording 1")
        self._write_km("99_System/Course-Sync.json", json.dumps({"version": 1, "source_root": str(self.archive), "items": {}, "quota": {"day": "2026-12-26", "used": 0}}))
        self._write_km("99_System/Course-Wiki.json", json.dumps({"version": 1, "contract": "course-wiki-v1", "courses": {}}))
        self._write_km("99_System/Wiki-Batches/b1/reviewed.json", "{}")
        self._write_km("99_System/Document-Compiler.lock", "0")
        self._write_km("99_System/scratch.tmp", "tmp")
        self._write_km("99_System/partial.part", "part")
        self._write_km("90_Inbox/Documents/doc1/document.md", "# Inbox Doc")
        self._write_km("90_Inbox/Documents/doc1/manifest.json", "{}")
        self._write_km("90_Inbox/Documents/doc1/notes.txt", "notes")
        self._write_km("90_Inbox/Documents/doc1/page1.jpg", b"\xff\xd8\xff\xe0jpgdata")
        self._write_km("90_Inbox/Documents/doc1/raw.pdf", b"%PDF-1.4")
        self._write_km("Current Term/Documents/item1/doc.md", "# Current")
        self._write_km("Current Term/Documents/item1/thumb.png", b"\x89PNG")
        self._write_km("Courses/.DS_Store", b"junk")
        self._write_km("Courses/Thumbs.db", b"junk")
        self._write_km("Courses/._hidden.md", "junk")
        self._write_km(".restore-conflicts/old/foo.md", "conflict")

        if os.name != "nt":
            outside = self.root / "secret.md"
            outside.write_text("do not leak", encoding="utf-8")
            (self.km / "Courses/linked.md").symlink_to(outside)

        self.pan.add("SJTU Learning Assistant", "Archive", "keep.bin", data=b"keep")
        service = self._service(
            metadata_getter=lambda: {
                "2026-2027 Fall/DB/lecture1.pdf": {
                    "course_id": "93157",
                    "course_name": "DB",
                    "term_id": "term:30",
                    "term_name": "2026-2027 Fall",
                    "course_file_source_id": "555",
                },
                "/Users/alice/secret": {"course_id": "bad"},
            }
        )
        self.addCleanup(service.close)

        started = service.start_backup()
        self.assertEqual({"status": "started"}, started)
        job = _wait_for_job(service, "backup")
        self.assertEqual("completed", job["status"], job)
        self.assertEqual("finished", job["phase"], job)

        # Remote folder created under personal root without touching Archive
        self.assertTrue(self.pan.get_info(REMOTE_KB_FOLDER).is_directory)
        self.assertIn(("SJTU Learning Assistant", "Archive", "keep.bin"), self.pan.blobs)
        self.assertEqual("simple_upload", self.pan.calls[0][0])

        remote_path = tuple(job["result"]["remote_path"])
        raw_zip = self.pan.blobs[remote_path]
        with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
            names = set(zf.namelist())
            self.assertIn("BACKUP_MANIFEST.json", names)
            self.assertIn("Courses/2026-2027 Fall/DB/lecture1.pdf.md", names)
            self.assertIn("Wiki/2026-2027 Fall/DB/index.md", names)
            self.assertIn("Recordings ASR/rec1.md", names)
            self.assertIn("99_System/Course-Sync.json", names)
            self.assertIn("99_System/Course-Wiki.json", names)
            self.assertIn("99_System/Wiki-Batches/b1/reviewed.json", names)
            self.assertIn("90_Inbox/Documents/doc1/document.md", names)
            self.assertIn("90_Inbox/Documents/doc1/manifest.json", names)
            self.assertIn("90_Inbox/Documents/doc1/notes.txt", names)
            self.assertIn("Current Term/Documents/item1/doc.md", names)

            for excluded in (
                "99_System/Document-Compiler.lock",
                "99_System/scratch.tmp",
                "99_System/partial.part",
                "90_Inbox/Documents/doc1/page1.jpg",
                "90_Inbox/Documents/doc1/raw.pdf",
                "Current Term/Documents/item1/thumb.png",
                "Courses/.DS_Store",
                "Courses/Thumbs.db",
                "Courses/._hidden.md",
                "Courses/linked.md",
                ".restore-conflicts/old/foo.md",
            ):
                self.assertNotIn(excluded, names)

            manifest_text = zf.read(BACKUP_MANIFEST_NAME).decode("utf-8")
            self.assertNotIn("/Users/", manifest_text)
            manifest = json.loads(manifest_text)
            self.assertEqual(1, manifest["schema_version"])
            self.assertEqual("sjtu_knowledge_base_backup", manifest["kind"])
            self.assertEqual(len(names) - 1, manifest["file_count"])
            self.assertIn("2026-2027 Fall/DB/lecture1.pdf", manifest["course_metadata"])
            self.assertNotIn("/Users/alice/secret", manifest["course_metadata"])

    def test_multipart_upload_routing_and_timeout_handling(self):
        self._write_km("Courses/big.md", "A" * 4096)
        service = self._service(simple_upload_limit=64)
        self.addCleanup(service.close)

        service.start_backup()
        job = _wait_for_job(service, "backup")
        self.assertEqual("completed", job["status"], job)
        self.assertEqual("finished", job["phase"], job)
        self.assertEqual("multipart_upload", self.pan.calls[0][0])
        self.assertEqual(job["total"], job["done"])
        self.assertGreater(job["total"], 64)

        # Timeout on upload transitions cleanly to failed
        self.pan.upload_error = CloudTimeoutError("上传确认超时")
        service.start_backup()
        failed_job = _wait_for_job(service, "backup")
        self.assertEqual("failed", failed_job["status"])
        self.assertIn("超时", failed_job["error"])

    def test_remote_folder_blocked_by_regular_file_fails_cleanly(self):
        self._write_km("Courses/a.md", "# A")
        self.pan.add("交大学习助手", directory=False, data=b"not a dir")
        service = self._service()
        self.addCleanup(service.close)

        service.start_backup()
        job = _wait_for_job(service, "backup")
        self.assertEqual("failed", job["status"])
        self.assertIn("同名文件", job["error"])

    def test_status_availability_missing_folder_and_20s_cache(self):
        self._write_km("Courses/a.md", "# A")

        # 1. Unavailable checks auth_checker locally without Pan calls
        unauth = self._service(auth_checker=lambda: False)
        self.addCleanup(unauth.close)
        s0 = unauth.status(refresh=True)
        self.assertFalse(s0["available"])
        self.assertTrue(s0["availability_message"])
        self.assertEqual([], s0["remote_backups"])
        self.assertEqual(0, self.pan.iter_calls)

        # 2. Missing 交大学习助手 folder returns remote_backups=[] cleanly
        service = self._service()
        self.addCleanup(service.close)
        s1 = service.status(refresh=True)
        self.assertTrue(s1["available"])
        self.assertEqual([], s1["remote_backups"])
        self.assertEqual(1, self.pan.iter_calls)

        # 3. Cache avoids Pan iter_directory & disk walk within 20s when refresh=False
        self.pan.add("交大学习助手", directory=True)
        self.pan.add("交大学习助手", "sjtu-knowledge-backup-20261226T100000Z-11111111.zip", data=b"old")
        self.pan.add("交大学习助手", "sjtu-knowledge-backup-20261226T120000Z-22222222.zip", data=b"new")
        self.pan.add("交大学习助手", "unrelated.txt", data=b"ignore")

        self.clock_now[0] = 110.0  # +10s (< 20s)
        s2 = service.status(refresh=False)
        self.assertEqual(1, self.pan.iter_calls)
        self.assertEqual([], s2["remote_backups"])

        # refresh=True bypasses cache and sorts newest-first
        s3 = service.status(refresh=True)
        self.assertEqual(2, self.pan.iter_calls)
        self.assertEqual(
            [
                "sjtu-knowledge-backup-20261226T120000Z-22222222.zip",
                "sjtu-knowledge-backup-20261226T100000Z-11111111.zip",
            ],
            [item["name"] for item in s3["remote_backups"]],
        )

        # Advancing clock > 20s invalidates TTL
        self.clock_now[0] = 135.0
        service.status(refresh=False)
        self.assertEqual(3, self.pan.iter_calls)

    def test_cross_device_non_conflicting_restore_with_compiled_knowledge_and_wiki(self):
        # Device A: Build real Course, CompiledKnowledge, and CourseWiki
        db_a_path = self.root / "db_a.sqlite3"
        engine_a = create_engine(f"sqlite:///{db_a_path}")
        Base.metadata.create_all(engine_a)
        archive_a = self.root / "device_a"
        km_a = archive_a / "Knowledge Markdown"

        rel_fall = "2026-2027 Fall/数据库原理/课件/第一讲.pdf"
        orig_fall = archive_a / rel_fall
        orig_fall.parent.mkdir(parents=True, exist_ok=True)
        orig_fall.write_bytes(b"pdf-bytes")
        md_fall = km_a / "Courses" / (rel_fall + ".md")
        md_fall.parent.mkdir(parents=True, exist_ok=True)
        md_fall.write_text("# 关系代数\n\n选择与投影运算。", encoding="utf-8")

        rel_spring = "2025-2026 Spring/软件工程/课件/概论.pdf"
        orig_spring = archive_a / rel_spring
        orig_spring.parent.mkdir(parents=True, exist_ok=True)
        orig_spring.write_bytes(b"pdf-bytes-spring")
        md_spring = km_a / "Courses" / (rel_spring + ".md")
        md_spring.parent.mkdir(parents=True, exist_ok=True)
        md_spring.write_text("# 软件工程\n\n需求分析。", encoding="utf-8")

        sync_a = {
            "version": 1,
            "source_root": str(archive_a),
            "items": {
                rel_fall: {"text_ready": True, "status": "completed", "contract": "course-summary-v1"},
                rel_spring: {"text_ready": True, "status": "completed", "contract": "course-summary-v1"},
            },
            "quota": {"day": "2026-12-26", "used": 2},
        }
        (km_a / "99_System").mkdir(parents=True, exist_ok=True)
        (km_a / "99_System/Course-Sync.json").write_text(json.dumps(sync_a), encoding="utf-8")

        from sqlalchemy.orm import Session
        with Session(engine_a) as session:
            c_fall = Course(
                source_id="1001",
                name="数据库原理",
                term_name="2026-2027 Fall",
                raw_data={"id": 1001, "term": {"id": 30, "name": "2026-2027 Fall"}},
            )
            c_spring = Course(
                source_id="1002",
                name="软件工程",
                term_name="2025-2026 Spring",
                raw_data={"id": 1002, "term": {"id": 29, "name": "2025-2026 Spring"}},
            )
            session.add_all([c_fall, c_spring])
            session.flush()
            now_utc = datetime.now(timezone.utc)
            session.add_all([
                CourseFile(source_id="5001", course_id=c_fall.id, display_name="第一讲.pdf", local_path=str(orig_fall), download_status="downloaded", is_active=True, last_seen_at=now_utc),
                CourseFile(source_id="5002", course_id=c_spring.id, display_name="概论.pdf", local_path=str(orig_spring), download_status="downloaded", is_active=True, last_seen_at=now_utc),
            ])
            session.commit()

        from sjtu_learning_assistant.course_scope import knowledge_metadata
        ck_a = CompiledKnowledge(
            lambda: SimpleNamespace(archive_root=str(archive_a)),
            self.root / "projects_a.json",
            metadata=lambda: knowledge_metadata(engine_a, archive_a),
            engine=engine_a,
        )

        def fake_wiki_runner(model, system, content):
            data = json.loads(content)
            ids = [s["id"] for s in data["sources"]]
            if "draft" in data:
                return json.dumps({"approved": True, "covered_documents": ids, "issues": []})
            return json.dumps({
                "title": f"{data['course']}知识地图",
                "overview": f"核心概念概览 [source:{ids[0]}]",
                "covered_documents": ids,
                "concepts": [{
                    "name": "核心概念",
                    "aliases": ["Concept"],
                    "markdown": f"详细概念解释 [source:{ids[0]}]",
                    "source_ids": ids,
                }],
                "relations": [],
            }, ensure_ascii=False)

        wiki_a = CourseWiki(ck_a, fake_wiki_runner)
        built = wiki_a.refresh()
        self.assertEqual(2, built["built"])

        svc_a = KnowledgeCloudBackupService(
            lambda: LocalSettings(archive_root=str(archive_a)),
            lambda: self.pan,
            metadata_getter=lambda: knowledge_metadata(engine_a, archive_a),
        )
        self.addCleanup(svc_a.close)
        svc_a.start_backup()
        b_job = _wait_for_job(svc_a, "backup")
        self.assertEqual("completed", b_job["status"], b_job)

        # Device B: Completely fresh archive_root, empty DB, no raw PDFs on disk
        db_b_path = self.root / "db_b.sqlite3"
        engine_b = create_engine(f"sqlite:///{db_b_path}")
        Base.metadata.create_all(engine_b)
        archive_b = self.root / "device_b"
        km_b = archive_b / "Knowledge Markdown"

        callbacks = {"restored": 0}
        ck_b = CompiledKnowledge(
            lambda: LocalSettings(archive_root=str(archive_b)),
            self.root / "projects_b.json",
            metadata=lambda: knowledge_metadata(engine_b, archive_b),
            engine=engine_b,
        )
        # Prime cache before restore
        self.assertEqual(0, ck_b.sources()["count"])

        svc_b = KnowledgeCloudBackupService(
            lambda: LocalSettings(archive_root=str(archive_b)),
            lambda: self.pan,
            on_restored=lambda: (ck_b.invalidate_cache(), callbacks.__setitem__("restored", callbacks["restored"] + 1)),
        )
        self.addCleanup(svc_b.close)
        svc_b.start_restore()
        r_job = _wait_for_job(svc_b, "restore")
        self.assertEqual("completed", r_job["status"], r_job)
        self.assertEqual("finished", r_job["phase"], r_job)
        self.assertEqual(1, callbacks["restored"])
        self.assertIsNone(r_job["result"]["conflict_backup_relpath"])
        self.assertEqual(0, r_job["result"]["conflicted_files"])
        self.assertGreater(r_job["result"]["restored_files"], 0)

        sync_b = json.loads((km_b / "99_System/Course-Sync.json").read_text(encoding="utf-8"))
        self.assertEqual(str(archive_b), sync_b["source_root"])
        self.assertTrue(sync_b["items"][rel_fall]["restored_from_cloud"])
        self.assertEqual("1001", sync_b["items"][rel_fall]["restored_course_metadata"]["course_id"])

        # CompiledKnowledge immediately reads restored docs despite missing originals
        sources = ck_b.sources()
        self.assertEqual(2, sources["count"])
        search_res = ck_b.search("选择与投影")
        self.assertEqual(1, search_res["count"])
        self.assertIn("关系代数", ck_b.read(search_res["items"][0]["id"])["text"])

        # CourseWiki.browse(scope="current_term") falls back to latest_term_courses when DB is empty
        wiki_b = CourseWiki(ck_b)
        current_wiki = wiki_b.browse(scope="current_term")
        self.assertEqual("current_term", current_wiki["scope_status"])
        self.assertEqual(1, current_wiki["count"])
        self.assertEqual("数据库原理", current_wiki["items"][0]["course"])
        self.assertEqual("completed", current_wiki["items"][0]["status"])
        page = wiki_b.browse(page_id=current_wiki["items"][0]["page_id"])
        self.assertIn("核心概念", page["text"])

        # Re-verify non-restored item without original is STILL excluded
        sync_b["items"][rel_fall].pop("restored_from_cloud", None)
        (km_b / "99_System/Course-Sync.json").write_text(json.dumps(sync_b), encoding="utf-8")
        self.assertEqual(1, ck_b.sources()["count"])

        engine_a.dispose()
        engine_b.dispose()

    def test_restore_conflict_backup_unchanged_skip_and_manifest_merge(self):
        archive_bytes = _build_valid_zip(
            {
                "Courses/same.md": b"identical content",
                "Courses/conflict.md": b"cloud version",
                "Courses/new_from_cloud.md": b"new cloud file",
                "99_System/Course-Sync.json": json.dumps({
                    "version": 1,
                    "source_root": "/Users/other/Archive",
                    "items": {
                        "courseA/doc1.pdf": {"text_ready": True, "status": "completed"},
                    },
                    "quota": {"day": "2026-12-25", "used": 10},
                }).encode("utf-8"),
                "99_System/Course-Wiki.json": json.dumps({
                    "version": 1,
                    "contract": "course-wiki-v1",
                    "courses": {"cid_cloud": {"status": "completed"}},
                }).encode("utf-8"),
            },
            course_metadata={
                "courseA/doc1.pdf": {"course_id": "10", "term_id": "term:30", "term_name": "2026-2027 Fall", "course_name": "Course A"},
            },
        )
        backup_name = "sjtu-knowledge-backup-20261226T120000Z-abcdef12.zip"
        self.pan.add("交大学习助手", directory=True)
        self.pan.add("交大学习助手", backup_name, data=archive_bytes)

        # Prepare local files with unchanged, conflicting, and local-only states
        self._write_km("Courses/same.md", b"identical content")
        self._write_km("Courses/conflict.md", b"local newer edits")
        self._write_km("Courses/local_only.md", b"keep local only")
        self._write_km(
            "99_System/Course-Sync.json",
            json.dumps({
                "version": 1,
                "source_root": str(self.archive),
                "items": {
                    "localCourse/only.pdf": {"text_ready": True, "status": "pending"},
                },
                "quota": {"day": "2026-12-26", "used": 3},
            }),
        )
        self._write_km(
            "99_System/Course-Wiki.json",
            json.dumps({
                "version": 1,
                "contract": "course-wiki-v1",
                "courses": {"cid_local": {"status": "partial"}},
            }),
        )

        # Create local original for one item so restored_from_cloud stays unset when original exists
        orig = self.archive / "courseA/doc1.pdf"
        orig.parent.mkdir(parents=True, exist_ok=True)
        orig.write_bytes(b"present locally")

        service = self._service()
        self.addCleanup(service.close)
        service.start_restore()
        job = _wait_for_job(service, "restore")
        self.assertEqual("completed", job["status"], job)

        res = job["result"]
        self.assertEqual(1, res["unchanged_files"])
        self.assertEqual(1, res["restored_files"])  # Courses/new_from_cloud.md
        self.assertEqual(3, res["conflicted_files"])  # conflict.md + Course-Sync.json + Course-Wiki.json
        self.assertEqual(1, res["preserved_local_files"])  # Courses/local_only.md
        conflict_rel = res["conflict_backup_relpath"]
        self.assertTrue(conflict_rel.startswith(".restore-conflicts/"))

        # Check conflict backups & restored content
        self.assertEqual(b"local newer edits", (self.km / conflict_rel / "Courses/conflict.md").read_bytes())
        self.assertEqual(b"cloud version", (self.km / "Courses/conflict.md").read_bytes())
        self.assertEqual(b"new cloud file", (self.km / "Courses/new_from_cloud.md").read_bytes())
        self.assertEqual(b"keep local only", (self.km / "Courses/local_only.md").read_bytes())
        self.assertTrue((self.km / conflict_rel / "99_System/Course-Sync.json").is_file())
        self.assertTrue((self.km / conflict_rel / "99_System/Course-Wiki.json").is_file())

        # Merged manifests preserve local-only keys & local quota, normalize source_root
        merged_sync = json.loads((self.km / "99_System/Course-Sync.json").read_text(encoding="utf-8"))
        self.assertEqual(str(self.archive), merged_sync["source_root"])
        self.assertEqual({"day": "2026-12-26", "used": 3}, merged_sync["quota"])
        self.assertIn("localCourse/only.pdf", merged_sync["items"])
        self.assertIn("courseA/doc1.pdf", merged_sync["items"])
        self.assertNotIn("restored_from_cloud", merged_sync["items"]["courseA/doc1.pdf"])

        merged_wiki = json.loads((self.km / "99_System/Course-Wiki.json").read_text(encoding="utf-8"))
        self.assertIn("cid_local", merged_wiki["courses"])
        self.assertIn("cid_cloud", merged_wiki["courses"])

    def test_restore_without_course_sync_json_initializes_minimal_manifest(self):
        archive_bytes = _build_valid_zip({"Courses/a.md": b"# A"})
        backup_name = "sjtu-knowledge-backup-20261226T120000Z-12345678.zip"
        self.pan.add("交大学习助手", directory=True)
        self.pan.add("交大学习助手", backup_name, data=archive_bytes)

        service = self._service()
        self.addCleanup(service.close)
        service.start_restore()
        job = _wait_for_job(service, "restore")
        self.assertEqual("completed", job["status"], job)

        sync_path = self.km / "99_System/Course-Sync.json"
        self.assertTrue(sync_path.is_file())
        data = json.loads(sync_path.read_text(encoding="utf-8"))
        self.assertEqual(1, data["version"])
        self.assertEqual(str(self.archive), data["source_root"])
        self.assertEqual({}, data["items"])
        self.assertIn("day", data["quota"])
        self.assertEqual(0, data["quota"]["used"])

    def test_security_rejections_and_size_bounds(self):
        self.pan.add("交大学习助手", directory=True)

        # 1. Pre-download get_info size ceiling
        oversize_name = "sjtu-knowledge-backup-20261226T120000Z-00000001.zip"
        self.pan.nodes[("交大学习助手", oversize_name)] = _cloud_item(
            ("交大学习助手", oversize_name), size=1024, modified="2026-12-26T12:00:00Z"
        )
        svc_small = self._service(max_archive_bytes=512)
        self.addCleanup(svc_small.close)
        svc_small.start_restore(oversize_name)
        j = _wait_for_job(svc_small, "restore")
        self.assertEqual("failed", j["status"])
        self.assertEqual(0, self.pan.download_calls)

        # 2. Streaming download byte ceiling (even if get_info reported smaller/None)
        stream_name = "sjtu-knowledge-backup-20261226T120000Z-00000002.zip"
        self.pan.nodes[("交大学习助手", stream_name)] = _cloud_item(
            ("交大学习助手", stream_name), size=None
        )
        self.pan.download_chunks_override = [b"x" * 300, b"y" * 300]
        svc_small.start_restore(stream_name)
        j2 = _wait_for_job(svc_small, "restore")
        self.assertEqual("failed", j2["status"])
        self.assertIn("上限", j2["error"])
        self.pan.download_chunks_override = None

        service = self._service()
        self.addCleanup(service.close)

        # 3. Zip Slip, symlink, forbidden entries, SHA-256 mismatch
        bad_cases = [
            ("zip_slip", lambda zf: zf.writestr("../evil.md", b"bad")),
            ("backslash", lambda zf: zf.writestr("Courses\\evil.md", b"bad")),
            ("lock_file", lambda zf: zf.writestr("99_System/Document-Compiler.lock", b"0")),
            ("tmp_file", lambda zf: zf.writestr("Courses/a.tmp", b"bad")),
            ("part_file", lambda zf: zf.writestr("Courses/a.part", b"bad")),
            ("ds_store", lambda zf: zf.writestr("Courses/.DS_Store", b"bad")),
            ("thumbs_db", lambda zf: zf.writestr("Courses/Thumbs.db", b"bad")),
            ("dot_underscore", lambda zf: zf.writestr("Courses/._a.md", b"bad")),
            ("conflict_dir", lambda zf: zf.writestr(".restore-conflicts/x/a.md", b"bad")),
            ("outside_root", lambda zf: zf.writestr("Other/a.md", b"bad")),
        ]
        for label, writer in bad_cases:
            with self.subTest(case=label):
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w") as zf:
                    writer(zf)
                    zf.writestr(BACKUP_MANIFEST_NAME, json.dumps({"schema_version": 1, "kind": "sjtu_knowledge_base_backup", "files": {}}))
                name = "sjtu-knowledge-backup-20261226T120000Z-aaaa1111.zip"
                self.pan.add("交大学习助手", name, data=buf.getvalue())
                service.start_restore(name)
                job = _wait_for_job(service, "restore")
                self.assertEqual("failed", job["status"], label)
                self.assertFalse(self.km.exists(), f"{label} touched km_root")

        # Symlink ZipInfo entry
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zi = zipfile.ZipInfo("Courses/link.md")
            zi.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(zi, b"/etc/passwd")
            zf.writestr(BACKUP_MANIFEST_NAME, json.dumps({"schema_version": 1, "kind": "sjtu_knowledge_base_backup", "files": {"Courses/link.md": {"size": 11, "sha256": hashlib.sha256(b"/etc/passwd").hexdigest()}}}))
        sym_name = "sjtu-knowledge-backup-20261226T120000Z-bbbb2222.zip"
        self.pan.add("交大学习助手", sym_name, data=buf.getvalue())
        service.start_restore(sym_name)
        sym_job = _wait_for_job(service, "restore")
        self.assertEqual("failed", sym_job["status"])
        self.assertIn("符号链接", sym_job["error"])

        # SHA-256 mismatch
        tampered = _build_valid_zip(
            {"Courses/a.md": b"hello"},
            tamper_manifest=lambda m: m["files"]["Courses/a.md"].update({"sha256": "0" * 64}),
        )
        tamper_name = "sjtu-knowledge-backup-20261226T120000Z-cccc3333.zip"
        self.pan.add("交大学习助手", tamper_name, data=tampered)
        service.start_restore(tamper_name)
        tamper_job = _wait_for_job(service, "restore")
        self.assertEqual("failed", tamper_job["status"])
        self.assertIn("校验和", tamper_job["error"])

        # Zip bomb (spoofed low size in manifest or huge stream)
        with patch("sjtu_learning_assistant.knowledge_cloud_backup.MAX_BACKUP_RAW_BYTES", 32):
            bomb = _build_valid_zip({"Courses/bomb.md": b"B" * 128})
            bomb_name = "sjtu-knowledge-backup-20261226T120000Z-dddd4444.zip"
            self.pan.add("交大学习助手", bomb_name, data=bomb)
            service.start_restore(bomb_name)
            bomb_job = _wait_for_job(service, "restore")
            self.assertEqual("failed", bomb_job["status"])
            self.assertIn("上限", bomb_job["error"])

    def test_mutual_exclusion_and_close_lifecycle(self):
        self._write_km("Courses/a.md", "hello")
        self.pan.block_upload.set()
        service = self._service()

        self.assertEqual({"status": "started"}, service.start_backup())
        self.assertTrue(self.pan.upload_started.wait(timeout=2.0))
        self.assertEqual({"status": "already_running"}, service.start_backup())
        with self.assertRaises(KnowledgeCloudBackupError):
            service.start_restore()

        self.pan.block_upload.clear()
        service.close()
        self.assertEqual(set(), service._active_temp_files)

    def test_idempotent_second_restore_creates_no_orphan_restore_conflicts(self):
        # Backup from another device with compact JSON manifests and non-matching source_root
        archive_bytes = _build_valid_zip(
            {
                "Courses/a.md": b"# Course A",
                "99_System/Course-Sync.json": json.dumps(
                    {
                        "version": 1,
                        "source_root": "/Users/other/Archive",
                        "items": {"a.pdf": {"text_ready": True, "status": "completed"}},
                        "quota": {"day": "2026-12-26", "used": 1},
                    },
                    separators=(",", ":"),
                ).encode("utf-8"),
                "99_System/Course-Wiki.json": json.dumps(
                    {
                        "version": 1,
                        "contract": "course-wiki-v1",
                        "courses": {"cid_1": {"status": "completed"}},
                    },
                    separators=(",", ":"),
                ).encode("utf-8"),
            }
        )
        backup_name = "sjtu-knowledge-backup-20261226T120000Z-11223344.zip"
        self.pan.add("交大学习助手", directory=True)
        self.pan.add("交大学习助手", backup_name, data=archive_bytes)

        # Also exercise naive datetime from now_provider()
        service = self._service(now_provider=lambda: datetime(2026, 12, 26, 12, 0, 0))
        self.addCleanup(service.close)

        service.start_restore(backup_name)
        first = _wait_for_job(service, "restore")
        self.assertEqual("completed", first["status"], first)
        self.assertEqual(0, first["result"]["conflicted_files"])
        self.assertIsNone(first["result"]["conflict_backup_relpath"])
        self.assertFalse((self.km / ".restore-conflicts").exists())

        # Second restore of the exact same backup must be completely idempotent
        service.start_restore(backup_name)
        second = _wait_for_job(service, "restore")
        self.assertEqual("completed", second["status"], second)
        self.assertEqual(0, second["result"]["conflicted_files"])
        self.assertEqual(0, second["result"]["restored_files"])
        self.assertEqual(3, second["result"]["unchanged_files"])
        self.assertIsNone(second["result"]["conflict_backup_relpath"])
        self.assertFalse((self.km / ".restore-conflicts").exists())


class KnowledgeCloudBackupBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.archive = self.root / "archive"
        self.archive.mkdir()
        self.db_path = self.root / "app.db"
        self.engine = create_engine(f"sqlite:///{self.db_path}")
        Base.metadata.create_all(self.engine)
        self.settings_store = SettingsStore(self.root / "settings.json")
        self.settings_store.update({"archive_root": str(self.archive)})
        self.pan = FakeCloudPan()

    def tearDown(self):
        self.engine.dispose()
        self.temp.cleanup()

    def test_dashboard_auth_checker_and_close_wiring(self):
        # Default CampusCloudPanProvider checks user_token_saved() and CampusSSOService().has_login()
        svc_default = DashboardService(
            self.engine,
            archive_root=self.archive,
            settings_store=self.settings_store,
        )
        try:
            with patch("sjtu_learning_assistant.dashboard_service.user_token_saved", return_value=False), \
                 patch("sjtu_learning_assistant.campus_sso.CampusSSOService") as mock_sso:
                mock_sso.return_value.has_login.return_value = False
                st = svc_default.knowledge_cloud_backup_status(refresh=False)
                self.assertFalse(st["available"])

                mock_sso.return_value.has_login.return_value = True
                self.assertTrue(svc_default._knowledge_cloud_backup_service()._auth_checker())
        finally:
            svc_default.close()

        # Custom provider factory defaults auth_checker to True
        svc_custom = DashboardService(
            self.engine,
            archive_root=self.archive,
            settings_store=self.settings_store,
            cloud_provider_factory=lambda: self.pan,
        )
        self.assertTrue(svc_custom.knowledge_cloud_backup_status(refresh=True)["available"])
        kb_service = svc_custom._knowledge_cloud_backup_service()
        with patch.object(kb_service, "close", wraps=kb_service.close) as spy_close:
            svc_custom.close()
            spy_close.assert_called_once()

    def test_bridge_invoke_actions_validation_and_error_routing(self):
        km = self.archive / "Knowledge Markdown"
        (km / "Courses").mkdir(parents=True)
        (km / "Courses/note.md").write_text("# Note\nHello", encoding="utf-8")

        service = DashboardService(
            self.engine,
            archive_root=self.archive,
            settings_store=self.settings_store,
            cloud_provider_factory=lambda: self.pan,
        )
        self.addCleanup(service.close)
        bridge = DesktopBridge(service)

        res_status = bridge.invoke("knowledge_cloud_backup_status", {"refresh": True})
        self.assertTrue(res_status["ok"], res_status)
        self.assertTrue(res_status["data"]["available"])

        bad_refresh = bridge.invoke("knowledge_cloud_backup_status", {"refresh": "yes"})
        self.assertFalse(bad_refresh["ok"])

        bad_start = bridge.invoke("knowledge_cloud_backup_start", {"extra": 1})
        self.assertFalse(bad_start["ok"])

        bad_restore = bridge.invoke("knowledge_cloud_restore_start", {"backup_name": "../evil.zip"})
        self.assertFalse(bad_restore["ok"])
        self.assertEqual("operation_failed", bad_restore["error"]["code"])

        # Round-trip via bridge
        res_b = bridge.invoke("knowledge_cloud_backup_start", {})
        self.assertTrue(res_b["ok"], res_b)
        _wait_for_job(service._knowledge_cloud_backup_service(), "backup")

        res_after = bridge.invoke("knowledge_cloud_backup_status", {"refresh": True})
        self.assertEqual(1, len(res_after["data"]["remote_backups"]))

        # Remove local file and restore via bridge
        (km / "Courses/note.md").unlink()
        res_r = bridge.invoke("knowledge_cloud_restore_start", {})
        self.assertTrue(res_r["ok"], res_r)
        r_job = _wait_for_job(service._knowledge_cloud_backup_service(), "restore")
        self.assertEqual("completed", r_job["status"], r_job)
        self.assertEqual("finished", r_job["phase"], r_job)
        self.assertEqual("# Note\nHello", (km / "Courses/note.md").read_text(encoding="utf-8"))

        # Cloud error code routing & redaction
        with patch.object(
            service,
            "knowledge_cloud_backup_status",
            side_effect=CloudAuthError("/Users/secretuser/token=abc123"),
        ):
            err = bridge.invoke("knowledge_cloud_backup_status", {"refresh": True})
            self.assertFalse(err["ok"])
            self.assertEqual("auth_required", err["error"]["code"])
            self.assertNotIn("/Users/secretuser", err["error"]["message"])

        with patch.object(
            service,
            "knowledge_cloud_backup_status",
            side_effect=CloudNetworkError("offline"),
        ):
            err_net = bridge.invoke("knowledge_cloud_backup_status", {"refresh": True})
            self.assertEqual("network_error", err_net["error"]["code"])
