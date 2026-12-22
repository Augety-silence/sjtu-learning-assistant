"""官网字体拆分、生成指纹和秘密扫描规则保持严格。"""
from pathlib import Path
import base64
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('website_font_secret_rules', ROOT / 'scripts/scan_secrets.py')
scanner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(scanner)


class WebsiteFontResourcesTests(unittest.TestCase):
    def test_pdf_worker_font_data_remains_the_original_bytes(self):
        resources = json.loads((ROOT / 'website/public/story-resources.json').read_text())
        expected = {
            'LiberationSans-Bold.ttf': '361c61b82d575c5c35fd9157fda8b0194bcfcd0d88ea8521a4fb5dd53d33dddc',
            'LiberationSans-BoldItalic.ttf': 'a224075ac17495ad0a3af3bc0a419ac0704a8b3fd1095456201fb9b095fc281d',
            'LiberationSans-Italic.ttf': '832b4406dbef23628800d3aaad21048534ac84d7e3ad955be83b8172ed8ef512',
            'LiberationSans-Regular.ttf': 'f8ace1f892b2bd9dc1792ba7f097fa7588f84fed48321480e04de5390828221f',
        }
        for filename, digest in expected.items():
            item = resources['pdf-assets/standard_fonts/' + filename]
            # PDF worker 字体已改为外链静态文件，正文不再内联 base64；字节仍须与原始一致。
            if 'data' in item:
                self.assertEqual({'mime', 'data'}, set(item))
                payload = base64.b64decode(item['data'], validate=True)
            else:
                self.assertEqual({'mime', 'bytes', 'sha256', 'url'}, set(item))
                self.assertTrue(item['url'].startswith('story-static/'), item['url'])
                payload = (ROOT / 'website/public' / item['url']).read_bytes()
                self.assertEqual(len(payload), item['bytes'])
                self.assertEqual(digest, item['sha256'])
            self.assertEqual(digest, hashlib.sha256(payload).hexdigest())

    def test_actual_font_manifest_and_bytes_preserve_all_original_resource_keys(self):
        directory = ROOT / 'website/public'
        raw = (directory / 'story-resources.json').read_bytes()
        resources = json.loads(raw)
        self.assertEqual(441, len(resources))
        fonts = {name: item for name, item in resources.items() if name.endswith(('.ttf', '.otf', '.woff', '.woff2')) and not name.startswith('pdf-assets/')}
        self.assertEqual(59, len(fonts))
        for name, item in fonts.items():
            self.assertNotIn('data', item)
            self.assertEqual('story-fonts/' + name.rsplit('/', 1)[-1], item['url'])
            data = (directory / item['url']).read_bytes()
            self.assertEqual(len(data), item['bytes'])
            self.assertEqual(hashlib.sha256(data).hexdigest(), item['sha256'])
        self.assertTrue(all(pattern.search(raw.decode()) is None for pattern in scanner.PATTERNS))

    def test_homepage_hashes_cover_new_manifest_and_static_font_runtime(self):
        directory = ROOT / 'website/public'
        html = (directory / 'index.html').read_text()
        for filename, attribute in (('story-resources.json', 'resources'), ('story-runtime.js', 'runtime')):
            digest = hashlib.sha256((directory / filename).read_bytes()).hexdigest()
            self.assertIn(f'data-{attribute}-sha="{digest}"', html)
        self.assertIn('/* sjtu-static-fonts */', (directory / 'story-runtime.js').read_text())

    def test_secret_gate_still_detects_real_looking_ids_and_has_no_resource_allowlist(self):
        fake = 'AK' + 'IA' + 'A' * 16
        self.assertIsNotNone(scanner.PATTERNS[0].search(fake))
        self.assertNotIn('website/public/story-resources.json', scanner.ALLOWLIST)

    @unittest.skipUnless(shutil.which('node'), '生成器回归需要 Node，正式 Release Ubuntu/Mac 环境已安装。')
    def test_static_font_generator_runtime_and_idempotence_regressions(self):
        result = subprocess.run(('node', '--test', 'website/scripts/split-font-resources.test.mjs'), cwd=ROOT,
                                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
