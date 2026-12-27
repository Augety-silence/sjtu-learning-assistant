from __future__ import annotations

import hashlib
import io
import json
import os
import re
import threading
import time
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from desktop_app import DesktopBridge
from sjtu_learning_assistant.cloud_storage import (
    CloudItem,
    CloudNotFoundError,
    CloudTimeoutError,
)
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.course_markdown_sync import CourseMarkdownSync
from sjtu_learning_assistant.course_scope import knowledge_metadata
from sjtu_learning_assistant.dashboard_service import DashboardService
from sjtu_learning_assistant.knowledge_cloud_backup import (
    BACKUP_MANIFEST_NAME,
    KnowledgeCloudBackupService,
    SIMPLE_UPLOAD_LIMIT,
)
from sjtu_learning_assistant.knowledge_wiki import CourseWiki
from sjtu_learning_assistant.local_settings import LocalSettings, SettingsStore
from sjtu_learning_assistant.models import Base, Course, CourseFile


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class _ChallengerCloudPan:
    def __init__(self) -> None:
        self.nodes: dict[tuple[str, ...], CloudItem] = {}
        self.blobs: dict[tuple[str, ...], bytes] = {}
        self.calls: list[tuple] = []
        self.iter_calls = 0
        self.download_calls = 0
        self.confirm_timeout = False
        self.block_upload = threading.Event()
        self.upload_started = threading.Event()
        self.block_download = threading.Event()
        self.download_started = threading.Event()

    def add(self, *path: str, directory: bool = False, data: bytes = b"") -> None:
        key = tuple(path)
        self.nodes[key] = CloudItem(
            name=path[-1],
            path=key,
            is_directory=directory,
            size=None if directory else len(data),
            modified_at="2026-12-26T12:00:00Z",
        )
        if not directory:
            self.blobs[key] = data

    def get_info(self, path):
        key = tuple(path)
        if key not in self.nodes:
            raise CloudNotFoundError("not found", status_code=404)
        return self.nodes[key]

    def ensure_directory(self, path):
        cur = ()
        for part in tuple(path):
            cur += (part,)
            if cur not in self.nodes:
                self.add(*cur, directory=True)

    def iter_directory(self, path, *, page_size=100):
        self.iter_calls += 1
        parent = tuple(path)
        if parent not in self.nodes:
            raise CloudNotFoundError("not found", status_code=404)
        for key, node in list(self.nodes.items()):
            if key[:-1] == parent:
                yield node

    def simple_upload(self, path, source, *, overwrite=False):
        self.calls.append(("simple_upload", tuple(path), overwrite))
        return self._do_upload(path, source)

    def multipart_upload(self, path, source, *, overwrite=False, chunk_size=4 * 1024 * 1024):
        self.calls.append(("multipart_upload", tuple(path), overwrite, chunk_size))
        return self._do_upload(path, source)

    def _do_upload(self, path, source):
        self.upload_started.set()
        while self.block_upload.is_set():
            time.sleep(0.01)
        chunks = []
        while True:
            chunk = source.read(64 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
        if self.confirm_timeout:
            raise CloudTimeoutError("confirm_upload timeout")
        payload = b"".join(chunks)
        self.add(*tuple(path), data=payload)
        return self.nodes[tuple(path)]

    def download_stream(self, path, *, chunk_size=64 * 1024):
        self.download_calls += 1
        self.download_started.set()
        data = self.blobs[tuple(path)]
        for i in range(0, len(data), chunk_size):
            while self.block_download.is_set():
                time.sleep(0.01)
            yield data[i : i + chunk_size]

    def close(self):
        pass


def _wait_job(svc: KnowledgeCloudBackupService, kind: str, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = svc.status(refresh=False)[f"{kind}_job"]
        if job["status"] != "running":
            return job
        time.sleep(0.01)
    raise AssertionError(f"{kind} job did not finish within {timeout}s")


class KnowledgeCloudBackupChallengerTests(unittest.TestCase):
    def setUp(self) -> None:
        import tempfile

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def test_backend_job_terminal_status_matches_frontend_contract(self) -> None:
        """Regression test: real backend terminal job status must be recognized by frontend panel & types."""
        arch = self.root / "bridge_arch"
        (arch / "Knowledge Markdown/Courses").mkdir(parents=True, exist_ok=True)
        (arch / "Knowledge Markdown/Courses/a.md").write_text("# A", encoding="utf-8")
        store = SettingsStore(self.root / "settings.json")
        store.update({"archive_root": str(arch)})
        eng = create_engine(f"sqlite:///{self.root / 'bridge.db'}")
        Base.metadata.create_all(eng)
        pan = _ChallengerCloudPan()
        svc = DashboardService(
            eng,
            archive_root=arch,
            settings_store=store,
            cloud_provider_factory=lambda: pan,
        )
        bridge = DesktopBridge(svc)
        try:
            self.assertTrue(bridge.invoke("knowledge_cloud_backup_start", {})["ok"])
            deadline = time.monotonic() + 5.0
            backup_job = None
            while time.monotonic() < deadline:
                st = bridge.invoke("knowledge_cloud_backup_status", {"refresh": False})
                self.assertTrue(st["ok"])
                backup_job = st["data"]["backup_job"]
                if backup_job["status"] != "running":
                    break
                time.sleep(0.01)
            self.assertIsNotNone(backup_job)

            self.assertTrue(bridge.invoke("knowledge_cloud_restore_start", {})["ok"])
            deadline = time.monotonic() + 5.0
            restore_job = None
            while time.monotonic() < deadline:
                st = bridge.invoke("knowledge_cloud_backup_status", {"refresh": False})
                self.assertTrue(st["ok"])
                restore_job = st["data"]["restore_job"]
                if restore_job["status"] != "running":
                    break
                time.sleep(0.01)
            self.assertIsNotNone(restore_job)

            panel_src = (
                PROJECT_ROOT / "dashboard-web/src/components/KnowledgeCloudBackupPanel.tsx"
            ).read_text(encoding="utf-8")
            types_src = (
                PROJECT_ROOT / "dashboard-web/src/lib/types.ts"
            ).read_text(encoding="utf-8")

            match = re.search(
                r"export\s+type\s+KnowledgeCloudJobStatus\s*=\s*([^;]+);",
                types_src,
            )
            self.assertIsNotNone(match, "KnowledgeCloudJobStatus type not found in types.ts")
            allowed_statuses = set(re.findall(r'"([^"]+)"', match.group(1)))

            self.assertEqual("completed", backup_job["status"])
            self.assertEqual("finished", backup_job["phase"])
            self.assertEqual("completed", restore_job["status"])
            self.assertEqual("finished", restore_job["phase"])
            self.assertIn(
                backup_job["status"],
                allowed_statuses,
                f"Backend backup_job.status={backup_job['status']!r} is not in frontend KnowledgeCloudJobStatus={allowed_statuses}",
            )
            self.assertIn(
                restore_job["status"],
                allowed_statuses,
                f"Backend restore_job.status={restore_job['status']!r} is not in frontend KnowledgeCloudJobStatus={allowed_statuses}",
            )
            self.assertIn(
                f'status === "{backup_job["status"]}"',
                panel_src,
                f'KnowledgeCloudBackupPanel.tsx never handles backend terminal status {backup_job["status"]!r}',
            )
            self.assertIn(
                f'status === "{restore_job["status"]}"',
                panel_src,
                f'KnowledgeCloudBackupPanel.tsx never handles backend terminal status {restore_job["status"]!r}',
            )
        finally:
            svc.close()
            eng.dispose()

    def test_cross_device_restore_with_course_markdown_sync_and_wiki(self) -> None:
        pan = _ChallengerCloudPan()
        arch_a = self.root / "dev_a"
        eng_a = create_engine(f"sqlite:///{self.root / 'a.db'}")
        Base.metadata.create_all(eng_a)

        rel_a = "2026-2027 Fall/数据库原理/课件/第一讲.pdf"
        orig_a = arch_a / rel_a
        orig_a.parent.mkdir(parents=True, exist_ok=True)
        orig_a.write_bytes(b"pdf-bytes-a")

        with Session(eng_a) as session:
            c = Course(
                source_id="93157",
                name="数据库原理",
                term_name="2026-2027 Fall",
                raw_data={"id": 93157, "term": {"id": 30, "name": "2026-2027 Fall"}},
            )
            session.add(c)
            session.flush()
            session.add(
                CourseFile(
                    source_id="5001",
                    course_id=c.id,
                    display_name="第一讲.pdf",
                    local_path=str(orig_a),
                    download_status="downloaded",
                    is_active=True,
                    last_seen_at=datetime.now(timezone.utc),
                )
            )
            session.commit()

        def wiki_runner(model, system, content):
            data = json.loads(content)
            ids = [s["id"] for s in data["sources"]]
            if "draft" in data:
                return json.dumps({"approved": True, "covered_documents": ids, "issues": []})
            return json.dumps(
                {
                    "title": f"{data['course']}知识地图",
                    "overview": f"概览 [source:{ids[0]}]",
                    "covered_documents": ids,
                    "concepts": [
                        {
                            "name": "概念1",
                            "aliases": [],
                            "markdown": f"选择与投影 [source:{ids[0]}]",
                            "source_ids": ids,
                        }
                    ],
                    "relations": [],
                },
                ensure_ascii=False,
            )

        ck_a = CompiledKnowledge(
            lambda: LocalSettings(archive_root=str(arch_a)),
            self.root / "pa.json",
            metadata=lambda: knowledge_metadata(eng_a, arch_a),
            engine=eng_a,
        )
        sync_a = CourseMarkdownSync(
            lambda: LocalSettings(
                archive_root=str(arch_a),
                course_markdown_enabled=True,
                ai_enabled=True,
                ai_key_saved=True,
            ),
            lambda: [orig_a],
            wiki_runner,
            wiki_rebuilder=lambda call, cancelled, on_progress=None: CourseWiki(
                ck_a, call, auto_execute_errors=True
            ).refresh(cancelled=cancelled, on_progress=on_progress),
            wiki_progress=True,
            auto_recovery=True,
            deterministic_diagnostics=True,
            auto_execute_errors=True,
        )
        with patch("sjtu_learning_assistant.course_markdown_sync.extract_document") as mock_ext, \
             patch("sjtu_learning_assistant.course_markdown_sync.skipped_active_content", return_value=[]):
            mock_ext.return_value = SimpleNamespace(truncated=False, units=["选择与投影"])
            with patch.object(sync_a, "compiler_factory") as mock_comp:
                def fake_compile_a(source, path, target, **kw):
                    nd = target / "90_Inbox/Documents/doc_a"
                    nd.mkdir(parents=True, exist_ok=True)
                    nf = nd / "document.md"
                    nf.write_text("---\ntype: course-document\nsource: \"placeholder\"\n---\n\n# 第一讲\n\n选择与投影。", encoding="utf-8")
                    return nf

                mock_comp.return_value.compile.side_effect = fake_compile_a
                sync_a.run_once()

        svc_a = KnowledgeCloudBackupService(
            lambda: LocalSettings(archive_root=str(arch_a)),
            lambda: pan,
            metadata_getter=lambda: knowledge_metadata(eng_a, arch_a),
        )
        self.addCleanup(svc_a.close)
        svc_a.start_backup()
        bjob_a = _wait_job(svc_a, "backup")
        self.assertEqual("completed", bjob_a["status"])
        self.assertEqual("finished", bjob_a["phase"])

        # Device B: different archive_root, no raw files for A, plus 1 local-only course file
        arch_b = self.root / "dev_b"
        km_b = arch_b / "Knowledge Markdown"
        eng_b = create_engine(f"sqlite:///{self.root / 'b.db'}")
        Base.metadata.create_all(eng_b)
        rel_b = "2026-2027 Fall/本地课程/课件/本地讲义.pdf"
        orig_b = arch_b / rel_b
        orig_b.parent.mkdir(parents=True, exist_ok=True)
        orig_b.write_bytes(b"pdf-bytes-b")

        ck_b = CompiledKnowledge(
            lambda: LocalSettings(archive_root=str(arch_b)),
            self.root / "pb.json",
            metadata=lambda: knowledge_metadata(eng_b, arch_b),
            engine=eng_b,
        )
        svc_b = KnowledgeCloudBackupService(
            lambda: LocalSettings(archive_root=str(arch_b)),
            lambda: pan,
            on_restored=ck_b.invalidate_cache,
        )
        self.addCleanup(svc_b.close)
        svc_b.start_restore()
        rjob = _wait_job(svc_b, "restore")
        self.assertEqual("completed", rjob["status"], rjob)
        self.assertEqual("finished", rjob["phase"], rjob)

        restored_md_a = km_b / "Courses" / (rel_a + ".md")
        self.assertTrue(restored_md_a.is_file())
        restored_bytes = restored_md_a.read_bytes()

        sync_b = CourseMarkdownSync(
            lambda: LocalSettings(
                archive_root=str(arch_b),
                course_markdown_enabled=True,
                ai_enabled=True,
                ai_key_saved=True,
            ),
            lambda: [orig_b],
            wiki_runner,
            wiki_rebuilder=lambda call, cancelled, on_progress=None: CourseWiki(
                ck_b, call, auto_execute_errors=True
            ).refresh(cancelled=cancelled, on_progress=on_progress),
            wiki_progress=True,
            auto_recovery=True,
            deterministic_diagnostics=True,
            auto_execute_errors=True,
        )
        with patch("sjtu_learning_assistant.course_markdown_sync.extract_document") as mock_ext, \
             patch("sjtu_learning_assistant.course_markdown_sync.skipped_active_content", return_value=[]):
            mock_ext.return_value = SimpleNamespace(truncated=False, units=["本地内容"])
            with patch.object(sync_b, "compiler_factory") as mock_comp:
                def fake_compile_b(source, path, target, **kw):
                    nd = target / "90_Inbox/Documents/doc_b"
                    nd.mkdir(parents=True, exist_ok=True)
                    nf = nd / "document.md"
                    nf.write_text("---\ntype: course-document\nsource: \"placeholder\"\n---\n\n# 本地讲义\n\n本地内容。", encoding="utf-8")
                    return nf

                mock_comp.return_value.compile.side_effect = fake_compile_b
                sync_b.run_once()

        st_b = sync_b.status()
        self.assertNotEqual("blocked", st_b["status"], st_b)
        self.assertEqual([], st_b["issues"])
        self.assertEqual(restored_bytes, restored_md_a.read_bytes())
        self.assertEqual(1, st_b["wiki"]["cached"])
        self.assertEqual(1, st_b["wiki"]["built"])
        self.assertEqual(1, ck_b.search("选择与投影")["count"])
        self.assertEqual(1, ck_b.search("本地内容")["count"])
        self.assertEqual(1, CourseWiki(ck_b).browse(scope="current_term")["count"])

        eng_a.dispose()
        eng_b.dispose()

    def test_concurrent_live_compilation_packaging_and_roundtrip(self) -> None:
        arch = self.root / "conc"
        km = arch / "Knowledge Markdown"
        (km / "99_System").mkdir(parents=True, exist_ok=True)
        (km / "Wiki/2026-2027 Fall/C1").mkdir(parents=True, exist_ok=True)
        for i in range(100):
            (km / f"Wiki/2026-2027 Fall/C1/p_{i:03d}.md").write_text(f"# P {i}", encoding="utf-8")
        sync_path = km / "99_System/Course-Sync.json"
        sync_path.write_text(json.dumps({"version": 1, "source_root": str(arch), "items": {}, "quota": {"day": "2026-12-26", "used": 0}}), encoding="utf-8")

        stop = threading.Event()
        errors: list[str] = []
        writes = [0]

        def _replace_if_unlocked(src: Path, dst: Path) -> None:
            try:
                os.replace(src, dst)
                writes[0] += 1
            except PermissionError:
                # Windows disallows replacing a file while the backup reader holds it open.
                src.unlink(missing_ok=True)
                if os.name != "nt":
                    raise

        def writer():
            idx = 0
            while not stop.is_set():
                try:
                    idx += 1
                    tmp = km / f"99_System/.sync-{idx}.tmp"
                    tmp.write_text(json.dumps({"version": 1, "source_root": str(arch), "items": {}, "quota": {"day": "2026-12-26", "used": idx}}), encoding="utf-8")
                    _replace_if_unlocked(tmp, sync_path)
                    wtarget = km / f"Wiki/2026-2027 Fall/C1/p_{idx % 100:03d}.md"
                    wtmp = km / f"Wiki/2026-2027 Fall/C1/.p-{idx}.tmp"
                    wtmp.write_text(f"# P {idx}", encoding="utf-8")
                    _replace_if_unlocked(wtmp, wtarget)
                    pfile = km / f"99_System/t_{idx % 4}.part"
                    pfile.write_text("part", encoding="utf-8")
                    if idx % 2 == 0:
                        pfile.unlink(missing_ok=True)
                    time.sleep(0.001)
                except Exception as exc:
                    errors.append(repr(exc))

        pan = _ChallengerCloudPan()
        svc = KnowledgeCloudBackupService(lambda: LocalSettings(archive_root=str(arch)), lambda: pan)
        self.addCleanup(svc.close)
        t = threading.Thread(target=writer, daemon=True)
        t.start()
        try:
            time.sleep(0.01)
            svc.start_backup()
            job = _wait_job(svc, "backup", timeout=20.0)
        finally:
            stop.set()
            t.join(timeout=2.0)

        self.assertEqual([], errors)
        self.assertGreater(writes[0], 0)
        self.assertEqual("completed", job["status"], job)
        self.assertEqual("finished", job["phase"], job)
        raw_zip = pan.blobs[tuple(job["result"]["remote_path"])]
        with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
            manifest = json.loads(zf.read(BACKUP_MANIFEST_NAME).decode("utf-8"))
            for rel, meta in manifest["files"].items():
                self.assertFalse(rel.endswith((".tmp", ".part", ".lock")))
                payload = zf.read(rel)
                self.assertEqual(meta["size"], len(payload))
                self.assertEqual(meta["sha256"], hashlib.sha256(payload).hexdigest())

    def test_polling_cache_and_single_flight_concurrency(self) -> None:
        arch = self.root / "cache"
        km = arch / "Knowledge Markdown/Courses"
        km.mkdir(parents=True, exist_ok=True)
        (km / "a.md").write_text("# A", encoding="utf-8")

        pan = _ChallengerCloudPan()
        pan.add("交大学习助手", directory=True)
        now = [100.0]
        walks = [0]
        svc = KnowledgeCloudBackupService(lambda: LocalSettings(archive_root=str(arch)), lambda: pan, clock=lambda: now[0])
        self.addCleanup(svc.close)
        orig_scan = svc._scan_local_summary

        def counted_scan(p):
            walks[0] += 1
            return orig_scan(p)

        svc._scan_local_summary = counted_scan
        svc.status(refresh=True)
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda _: svc.status(refresh=False), range(40)))
        self.assertEqual(1, pan.iter_calls)
        self.assertEqual(1, walks[0])

        pan.block_upload.set()
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: svc.start_backup(), range(8)))
        self.assertEqual(1, sum(r == {"status": "started"} for r in results))
        self.assertEqual(7, sum(r == {"status": "already_running"} for r in results))
        pan.block_upload.clear()
        bjob_sf = _wait_job(svc, "backup")
        self.assertEqual("completed", bjob_sf["status"])
        self.assertEqual("finished", bjob_sf["phase"])

    def test_idempotent_second_restore_creates_no_conflict_dir(self) -> None:
        """Restoring the same backup twice on Device B (missing raw originals) must produce zero conflicts."""
        pan = _ChallengerCloudPan()
        arch_a = self.root / "idem_a"
        km_a = arch_a / "Knowledge Markdown"
        rel_a = "2026-2027 Fall/数据库原理/课件/第一讲.pdf"
        (km_a / "Courses" / (rel_a + ".md")).parent.mkdir(parents=True, exist_ok=True)
        (km_a / "Courses" / (rel_a + ".md")).write_text("# 第一讲\n内容", encoding="utf-8")
        (km_a / "99_System").mkdir(parents=True, exist_ok=True)
        (km_a / "99_System/Course-Sync.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "source_root": str(arch_a),
                    "items": {
                        rel_a: {
                            "text_ready": True,
                            "status": "completed",
                            "contract": "course-summary-v1",
                        }
                    },
                    "quota": {"day": "2026-12-26", "used": 1},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (km_a / "99_System/Course-Wiki.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "contract": "course-wiki-v1",
                    "courses": {"cid1": {"status": "completed"}},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        svc_a = KnowledgeCloudBackupService(
            lambda: LocalSettings(archive_root=str(arch_a)),
            lambda: pan,
            metadata_getter=lambda: {
                rel_a: {
                    "course_id": "93157",
                    "course_name": "数据库原理",
                    "term_id": "term:30",
                    "term_name": "2026-2027 Fall",
                }
            },
        )
        self.addCleanup(svc_a.close)
        svc_a.start_backup()
        bjob = _wait_job(svc_a, "backup")
        self.assertEqual("completed", bjob["status"])
        self.assertEqual("finished", bjob["phase"])

        arch_b = self.root / "idem_b"
        km_b = arch_b / "Knowledge Markdown"
        svc_b = KnowledgeCloudBackupService(
            lambda: LocalSettings(archive_root=str(arch_b)),
            lambda: pan,
        )
        self.addCleanup(svc_b.close)

        # First restore onto Device B (no raw files)
        svc_b.start_restore()
        r1 = _wait_job(svc_b, "restore")
        self.assertEqual("completed", r1["status"], r1)
        self.assertEqual(0, r1["result"]["conflicted_files"])
        self.assertIsNone(r1["result"]["conflict_backup_relpath"])
        self.assertFalse((km_b / ".restore-conflicts").exists())

        # Second restore of the exact same backup must be idempotent
        svc_b.start_restore()
        r2 = _wait_job(svc_b, "restore")
        self.assertEqual("completed", r2["status"], r2)
        self.assertEqual("finished", r2["phase"], r2)
        self.assertEqual(0, r2["result"]["conflicted_files"], r2["result"])
        self.assertIsNone(r2["result"]["conflict_backup_relpath"], r2["result"])
        self.assertEqual(3, r2["result"]["unchanged_files"], r2["result"])
        self.assertFalse((km_b / ".restore-conflicts").exists())
