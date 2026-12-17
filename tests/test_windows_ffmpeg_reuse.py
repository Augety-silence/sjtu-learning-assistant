"""验证发行归档完整性、配方一致性和固定提取边界。"""
import hashlib
import io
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

    def test_current_replaced_release_remains_pinned_to_reviewed_archive(self):
        self.assertEqual(reuse.URL, 'https://github.com/Augety-silence/sjtu-learning-assistant/releases/download/'
                         'v2.1.5/SJTU-Learning-Assistant-2.1.5-Windows-x64-portable.zip')
        self.assertEqual(reuse.ARCHIVE_SHA256, 'c8d6da5b28738adc21278b08d2d54970b04098ac8ec3bc458c02cebe1fe44f6d')
        self.assertEqual(reuse.FILES, ('build-manifest.json', 'bin/ffmpeg.exe', 'licenses/COPYING.LGPLv2.1',
                                     'source/FFmpeg-n7.1.3.tar.gz', 'source/build_ffmpeg.sh', 'source/verify_ffmpeg.py'))

    def test_main_downloads_fixed_archive_then_runs_original_native_verifier(self):
        downloaded = b'fixed download bytes'
        order = []
        def extract(archive, stage):
            self.assertEqual(archive.read_bytes(), downloaded)
            self.assertEqual(stage, self.stage)
            order.append('extract_verified')
        def run(command, *, check):
            self.assertEqual(command, [reuse.sys.executable, str(reuse.ROOT / 'scripts/verify_ffmpeg.py'),
                                       '--stage', str(self.stage)])
            self.assertTrue(check)
            order.append('original_native_verifier')
        with patch.object(reuse.sys, 'platform', 'win32'), \
                patch.object(reuse.urllib.request, 'urlopen', return_value=io.BytesIO(downloaded)) as fetch, \
                patch.object(reuse, 'extract_verified', side_effect=extract), \
                patch.object(reuse.subprocess, 'run', side_effect=run):
            self.assertEqual(reuse.main(['--archive', str(self.archive), '--stage', str(self.stage)]), 0)
        fetch.assert_called_once_with(reuse.URL, timeout=60)
        self.assertEqual(order, ['extract_verified', 'original_native_verifier'])

    def test_main_digest_rejection_cannot_reach_native_verifier_or_create_stage(self):
        # 实际 extract_verified 对未知归档的摘要拒绝必须保留，不能自动接受服务器新摘要。
        with patch.object(reuse.sys, 'platform', 'win32'), \
                patch.object(reuse.urllib.request, 'urlopen', return_value=io.BytesIO(b'unknown replacement')), \
                patch.object(reuse.subprocess, 'run') as native, self.assertRaisesRegex(ValueError, '摘要'):
            reuse.main(['--archive', str(self.archive), '--stage', str(self.stage)])
        native.assert_not_called()
        self.assertFalse(self.stage.exists())


if __name__ == '__main__':
    unittest.main()
