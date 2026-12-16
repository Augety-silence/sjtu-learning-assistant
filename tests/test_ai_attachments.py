from __future__ import annotations

import contextlib
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from office_fixtures import build_pptx
from PIL import Image
from sqlalchemy import create_engine

from sjtu_learning_assistant.ai_attachments import (
    AIFileError,
    AIManagedFileService,
    MAX_EXTRACT_CHARS,
)
from sjtu_learning_assistant.backup_service import BackupService
from sjtu_learning_assistant.cloud_storage import CloudItem
from sjtu_learning_assistant.models import Base


class MemoryCloudProvider:
    def __init__(self, temporary_root: Path) -> None:
        self.temporary_root = temporary_root
        self.payloads: dict[tuple[str, ...], bytes] = {}
        self.closed = False

    def ensure_directory(self, _path) -> None:
        pass

    def exists(self, path) -> bool:
        return tuple(path) in self.payloads

    def get_info(self, path) -> CloudItem:
        key = tuple(path)
        payload = self.payloads[key]
        return CloudItem(key[-1], key, False, len(payload), etag="verified-etag")

    def simple_upload(self, path, source, *, overwrite=False) -> CloudItem:
        key = tuple(path)
        self.payloads[key] = source.read()
        return self.get_info(key)

    multipart_upload = simple_upload

    @contextlib.contextmanager
    def download_temp(self, path, directory=None):
        root = Path(directory) if directory is not None else self.temporary_root
        root.mkdir(parents=True, exist_ok=True)
        descriptor, filename = tempfile.mkstemp(prefix="cloud-download-", dir=root)
        os.close(descriptor)
        downloaded = Path(filename)
        downloaded.write_bytes(self.payloads[tuple(path)])
        try:
            yield downloaded
        finally:
            downloaded.unlink(missing_ok=True)

    def close(self) -> None:
        self.closed = True


class AIManagedFileServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.archive = self.root / "archive"
        self.engine = create_engine(f"sqlite+pysqlite:///{self.root / 'app.db'}")
        Base.metadata.create_all(self.engine)
        self.service = AIManagedFileService(self.engine, archive_root=self.archive)

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temporary.cleanup()

    def test_ingest_keeps_source_deduplicates_and_returns_safe_summary_dto(self) -> None:
        source = self.root / "用户原始笔记.txt"
        content = "机器学习课程复习重点：梯度下降、线性回归与考试安排。"
        source.write_text(content, encoding="utf-8")

        first = self.service.ingest(source)
        second = self.service.ingest(source)

        self.assertTrue(source.exists())
        self.assertEqual(content, source.read_text(encoding="utf-8"))
        self.assertEqual(first["id"], second["id"])
        self.assertIn("机器学习", first["summary"])
        self.assertTrue(first["tags"])
        serialized = json.dumps(first, ensure_ascii=False)
        self.assertNotIn(str(self.root), serialized)
        self.assertNotIn("controlled_relpath", first)
        self.assertNotIn("cloud_path", first)
        self.assertEqual(1, len(list((self.archive / ".ai_attachments" / "objects").rglob(first["sha256"]))))

    def test_symlink_source_and_controlled_path_escape_are_rejected(self) -> None:
        source = self.root / "outside.txt"
        source.write_text("do not follow", encoding="utf-8")
        link = self.root / "link.txt"
        try:
            link.symlink_to(source)
        except (OSError, NotImplementedError):
            self.skipTest("当前文件系统不支持符号链接")
        with self.assertRaises(AIFileError):
            self.service.ingest(link)

        item = self.service.ingest(source)
        from sqlalchemy.orm import Session
        from sjtu_learning_assistant.models import AIManagedFile

        with Session(self.engine) as session, session.begin():
            row = session.get(AIManagedFile, item["id"])
            assert row is not None
            row.controlled_relpath = "../outside.txt"
        with self.assertRaisesRegex(AIFileError, "越界"):
            self.service.resolve_controlled_copy(item["id"])

    def test_text_extraction_and_read_are_bounded(self) -> None:
        source = self.root / "large.txt"
        source.write_text("甲" * (MAX_EXTRACT_CHARS + 5000), encoding="utf-8")
        item = self.service.ingest(source)
        excerpt = self.service.read_text(item["id"], max_chars=321)
        self.assertEqual(321, len(excerpt["text"]))
        self.assertTrue(excerpt["truncated"])
        self.assertEqual(321, excerpt["returned_chars"])
        with self.assertRaises(AIFileError):
            self.service.read_text(item["id"], max_chars=12_001)

    def test_image_attachment_is_normalized_to_a_bounded_vision_part(self) -> None:
        source = self.root / "diagram.png"
        Image.new("RGB", (120, 80), "navy").save(source)
        item = self.service.ingest(source)

        parts = self.service.vision_message_parts([item["id"]])

        self.assertEqual(1, len(parts))
        self.assertEqual("image_url", parts[0]["type"])
        self.assertTrue(parts[0]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        self.assertEqual({"url"}, set(parts[0]["image_url"]))
        self.assertEqual("unsupported", item["text_status"])

    def test_pptx_attachment_text_is_readable_and_embedded_images_are_bounded(self) -> None:
        source = build_pptx(self.root / "第一章.pptx")
        item = self.service.ingest(source)

        self.assertEqual("ready", item["text_status"])
        self.assertNotIn("【第", item["summary"])
        self.assertIn("封面", item["summary"])
        excerpt = self.service.read_text(item["id"], max_chars=4000)
        self.assertIn("【第 2 页 / 共 2 页】", excerpt["text"])
        self.assertIn("[演讲者备注]\n讲解重点：需求弹性", excerpt["text"])
        # 文档不是图片附件，不会进入强制 Qwen 的图片通道。
        self.assertEqual([], self.service.vision_message_parts([item["id"]]))

        parts, labels, skipped = self.service.document_vision_parts([item["id"]], budget=4)
        self.assertEqual(1, len(parts))
        self.assertTrue(parts[0]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(0, skipped)
        self.assertIn("第 2 页", labels[0])
        self.assertNotIn(str(self.root), labels[0])

        none, no_labels, skipped = self.service.document_vision_parts([item["id"]], budget=0)
        self.assertEqual(([], [], 1), (none, no_labels, skipped))
        with self.assertRaises(AIFileError):
            self.service.document_vision_parts([item["id"]], budget=-1)

    def test_cloud_only_read_verifies_hash_and_restore_then_reveal(self) -> None:
        source = self.root / "cloud.txt"
        payload = b"verified cloud attachment"
        source.write_bytes(payload)
        provider = MemoryCloudProvider(self.root / "downloads")
        service = AIManagedFileService(
            self.engine,
            archive_root=self.archive,
            provider_factory=lambda: provider,
        )
        item = service.ingest(source)
        controlled = service.resolve_controlled_copy(item["id"])
        remote_path = ("backup", "cloud.txt")
        provider.payloads[remote_path] = payload

        cloud = service.mark_cloud_only(
            item["id"],
            cloud_path="/".join(remote_path),
            cloud_size=len(payload),
            cloud_sha256=hashlib.sha256(payload).hexdigest(),
        )
        self.assertEqual("cloud_only", cloud["status"])
        self.assertFalse(controlled.exists())
        self.assertTrue(source.exists(), "绝不能删除用户原始文件")
        self.assertEqual("verified cloud attachment", service.read_text(item["id"])["text"])

        provider.payloads[remote_path] = b"tampered cloud attachment"
        unavailable = service.read_text(item["id"])
        self.assertEqual("unavailable", unavailable["status"])
        with self.assertRaisesRegex(AIFileError, "校验失败"):
            service.restore(item["id"])

        provider.payloads[remote_path] = payload
        commands: list[list[str]] = []
        revealed = service.reveal(
            item["id"],
            lambda command, **_kwargs: commands.append(command) or SimpleNamespace(returncode=0),
        )
        self.assertEqual("revealed", revealed["status"])
        if os.name == "nt":
            self.assertEqual("explorer.exe", commands[0][0])
            self.assertTrue(commands[0][1].startswith("/select,"))
        else:
            self.assertEqual(["/usr/bin/open", "-R"], commands[0][:2])
        self.assertTrue(service.resolve_controlled_copy(item["id"]).exists())
        self.assertNotIn(str(self.root), json.dumps(revealed, ensure_ascii=False))

    def test_windows_reveal_preserves_separate_path_argument_when_path_has_spaces(self) -> None:
        from unittest.mock import patch
        from sjtu_learning_assistant import ai_attachments
        source = self.root / "source.txt"
        source.write_text("synthetic attachment", encoding="utf-8")
        for folder in ("archive_spaceless", "archive with spaces"):
            with self.subTest(folder=folder):
                service = AIManagedFileService(self.engine, archive_root=self.root / folder)
                item = service.ingest(source)
                controlled = service.resolve_controlled_copy(item["id"])
                commands = []
                with patch.object(ai_attachments, "sys", SimpleNamespace(platform="win32")):
                    result = service.reveal(item["id"], lambda argv, **kwargs: commands.append(argv) or SimpleNamespace(returncode=1))
                expected = ["explorer.exe", "/select,", str(controlled)] if any(c.isspace() for c in str(controlled)) else ["explorer.exe", f"/select,{controlled}"]
                self.assertEqual([expected], commands)
                self.assertEqual("revealed", result["status"])
                self.assertNotIn(str(self.root), json.dumps(result, ensure_ascii=False))


    def test_ingest_stream_initialization_failures_release_source_and_temporary_descriptors(self) -> None:
        from unittest.mock import patch
        from sjtu_learning_assistant import ai_attachments
        source = self.root / '流初始化失败原件.txt'
        payload = b'preserve controlled source'
        source.write_bytes(payload)
        real_open, real_dup, real_fdopen = os.open, os.dup, os.fdopen
        real_fstat, real_close = os.fstat, os.close
        for mode in ('wb', 'rb'):
            with self.subTest(mode=mode):
                opened = []
                def track_open(*args, **kwargs):
                    descriptor = real_open(*args, **kwargs)
                    opened.append(descriptor)
                    return descriptor
                def track_dup(descriptor):
                    duplicate = real_dup(descriptor)
                    opened.append(duplicate)
                    return duplicate
                def fail_fdopen(descriptor, selected_mode, *args, **kwargs):
                    if selected_mode == mode:
                        raise OSError('合成受控复制流初始化失败')
                    return real_fdopen(descriptor, selected_mode, *args, **kwargs)
                with patch.object(ai_attachments.os, 'open', side_effect=track_open), \
                     patch.object(ai_attachments.os, 'dup', side_effect=track_dup), \
                     patch.object(ai_attachments.os, 'fdopen', side_effect=fail_fdopen):
                    with self.assertRaisesRegex(AIFileError, '无法安全读取'):
                        self.service.ingest(source)
                leaked = []
                for descriptor in opened:
                    try:
                        real_fstat(descriptor)
                        leaked.append(descriptor)
                    except OSError:
                        pass
                try:
                    self.assertTrue(opened)
                    self.assertFalse(leaked, '受控复制失败后仍占用文件描述符')
                    self.assertEqual(payload, source.read_bytes())
                    self.assertFalse(list((self.archive / '.ai_attachments' / 'objects').glob('.ingest-*')))
                    self.assertEqual(0, self.service.list()['count'])
                finally:
                    for descriptor in leaked:
                        real_close(descriptor)

    def test_ingest_controlled_copy_supports_deep_paths_and_preserves_source(self) -> None:
        source = self.root / '长路径原件.txt'
        payload = '合成资料目录内的受控副本'.encode('utf-8')
        source.write_bytes(payload)
        archive = self.root
        for level in range(4):
            archive = archive / ('资料-' + str(level) + '-' + 'a' * 64)
        service = AIManagedFileService(self.engine, archive_root=archive)
        item = service.ingest(source)
        controlled = service.resolve_controlled_copy(item['id'])
        self.assertGreater(len(str(controlled)), 260)
        self.assertEqual(payload, controlled.read_bytes())
        self.assertEqual(payload, source.read_bytes())
        self.assertNotIn(str(self.root), json.dumps(item, ensure_ascii=False))

    def test_ingest_windows_path_and_lock_failures_preserve_source_and_clean_temporary_copy(self) -> None:
        from unittest.mock import patch
        from sjtu_learning_assistant import ai_attachments
        source = self.root / '失败后保留原件.txt'
        payload = b'preserve source on Windows filesystem failure'
        source.write_bytes(payload)
        for code in (206, 32):
            with self.subTest(winerror=code):
                failure = OSError('合成 Windows 文件系统失败')
                failure.winerror = code
                with patch.object(ai_attachments.os, 'replace', side_effect=failure):
                    with self.assertRaisesRegex(AIFileError, '无法安全读取'):
                        self.service.ingest(source)
                self.assertEqual(payload, source.read_bytes())
                self.assertFalse(list((self.archive / '.ai_attachments' / 'objects').glob('.ingest-*')))
                self.assertEqual(0, self.service.list()['count'])

    def test_backup_keeps_controlled_copy_by_default(self) -> None:
        source = self.root / "source-owned.txt"
        payload = b"backup me safely"
        source.write_bytes(payload)
        item = self.service.ingest(source)
        controlled = self.service.resolve_controlled_copy(item["id"])
        provider = MemoryCloudProvider(self.root / "downloads")
        backup = BackupService(
            self.engine,
            provider,
            archive_root=self.archive,
            mail_attachments_root=self.root / "mail",
            ai_file_service=self.service,
        )

        result = backup.backup()

        self.assertEqual(1, result["uploaded"])
        self.assertEqual(0, result["local_removed"])
        self.assertTrue(controlled.exists())
        self.assertTrue(source.exists())
        stored = self.service.get(item["id"])
        self.assertEqual("local", stored["status"])
        self.assertTrue(stored["cloud_ready"])

    def test_backup_verifies_download_and_only_removes_controlled_copy(self) -> None:
        source = self.root / "source-owned.txt"
        payload = b"backup me safely"
        source.write_bytes(payload)
        item = self.service.ingest(source)
        controlled = self.service.resolve_controlled_copy(item["id"])
        provider = MemoryCloudProvider(self.root / "downloads")
        backup = BackupService(
            self.engine,
            provider,
            archive_root=self.archive,
            mail_attachments_root=self.root / "mail",
            ai_file_service=self.service,
        )

        result = backup.backup(remove_local=True)

        self.assertEqual(1, result["uploaded"])
        self.assertEqual(1, result["local_removed"])
        self.assertEqual(0, result["failed"])
        self.assertFalse(controlled.exists())
        self.assertTrue(source.exists())
        stored = self.service.get(item["id"])
        self.assertEqual("cloud_only", stored["status"])
        self.assertTrue(stored["cloud_ready"])


if __name__ == "__main__":
    unittest.main()
