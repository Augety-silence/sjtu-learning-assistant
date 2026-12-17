"""验证发行归档完整性、配方一致性和固定提取边界。"""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from scripts import reuse_verified_windows_ffmpeg as reuse


class FFmpegReuseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'scripts').mkdir()
        for name in ('build_ffmpeg.sh', 'verify_ffmpeg.py'):
            (self.root / 'scripts' / name).write_bytes(b'current recipe\n')
        self.archive = self.root / 'release.zip'
        self.stage = self.root / 'stage'

    def archive_fixture(self, *, duplicate=False, link=False, changed=False):
        with zipfile.ZipFile(self.archive, 'w') as archive:
            for name in reuse.FILES:
                info = zipfile.ZipInfo('_internal/ffmpeg/' + name)
                if link and name == 'bin/ffmpeg.exe':
                    info.external_attr = 0o120777 << 16
                data = b'fixture'
                if name.endswith(('build_ffmpeg.sh', 'verify_ffmpeg.py')):
                    data = b'wrong recipe\n' if changed else b'current recipe\n'
                archive.writestr(info, data)
            archive.writestr('../../outside', b'untrusted')
            if duplicate:
                archive.writestr('_internal/ffmpeg/bin/ffmpeg.exe', b'duplicate')
        return hashlib.sha256(self.archive.read_bytes()).hexdigest()

    def test_wrong_digest_never_creates_stage(self):
        self.archive_fixture()
        with self.assertRaisesRegex(ValueError, '摘要'):
            reuse.extract_verified(self.archive, self.stage, root=self.root)
        self.assertFalse(self.stage.exists())

    def test_only_fixed_files_extracted_and_recipe_bytes_equal(self):
        digest = self.archive_fixture()
        with patch.object(reuse, 'ARCHIVE_SHA256', digest):
            reuse.extract_verified(self.archive, self.stage, root=self.root)
        self.assertEqual(sorted(path.relative_to(self.stage).as_posix() for path in self.stage.rglob('*') if path.is_file()), sorted(reuse.FILES))
        self.assertFalse((self.root / 'outside').exists())

    def test_links_duplicates_and_recipe_changes_rejected_before_writes(self):
        for option in ('duplicate', 'link', 'changed'):
            with self.subTest(option=option):
                digest = self.archive_fixture(**{option: True})
                with patch.object(reuse, 'ARCHIVE_SHA256', digest), self.assertRaises(ValueError):
                    reuse.extract_verified(self.archive, self.stage, root=self.root)
                self.assertFalse(self.stage.exists())

    def test_existing_stage_cannot_be_overwritten(self):
        self.archive_fixture()
        self.stage.mkdir()
        sentinel = self.stage / 'sentinel'
        sentinel.write_bytes(b'preserve')
        with self.assertRaises(ValueError):
            reuse.extract_verified(self.archive, self.stage, root=self.root)
        self.assertEqual(sentinel.read_bytes(), b'preserve')


if __name__ == '__main__':
    unittest.main()
