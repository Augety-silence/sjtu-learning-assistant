"""下载清单必须绑定安装包、ZIP 与经过验签的最终主程序。"""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from scripts.collect_windows_download_trust import collect, sha256


class WindowsDownloadTrustTests(unittest.TestCase):
    def fixture(self, folder):
        root = Path(folder)
        app, setup, portable = root / "app.exe", root / "setup.exe", root / "portable.zip"
        app.write_bytes(b"synthetic final app")
        setup.write_bytes(b"synthetic final installer")
        with zipfile.ZipFile(portable, "w") as archive:
            archive.write(app, app.name)
        reports = []
        for file in (app, setup):
            report = file.with_suffix(".json")
            report.write_text(json.dumps(dict(schema=1, file=file.name, sha256=sha256(file),
                size=file.stat().st_size, mode="unsigned", signature_status="NotSigned",
                publisher_verified=False, trust_status="unsigned", smartscreen_reputation="not-measured")))
            reports.append(report)
        return app, setup, portable, reports[0], reports[1], root / "trust.json"

    def test_unsigned_release_remains_unsigned_with_exact_embedded_executable(self):
        with tempfile.TemporaryDirectory() as folder:
            args = self.fixture(folder)
            result = collect(*args)
            self.assertFalse(result["publisher_verified"])
            self.assertTrue(result["smartscreen_warning_may_remain"])
            self.assertEqual(result["files"][args[2].name]["embedded_executable_sha256"], sha256(args[0]))
            self.assertEqual(json.loads(args[-1].read_text()), result)

    def test_changed_final_installer_invalidates_old_report(self):
        with tempfile.TemporaryDirectory() as folder:
            args = self.fixture(folder)
            collect(*args)
            args[1].write_bytes(b"changed installer")
            with self.assertRaises(ValueError):
                collect(*args)
            self.assertFalse(args[-1].exists())

    def test_changed_embedded_executable_fails_even_with_valid_zip_crc(self):
        with tempfile.TemporaryDirectory() as folder:
            args = self.fixture(folder)
            with zipfile.ZipFile(args[2], "w") as archive:
                archive.writestr(args[0].name, b"different final executable")
            with self.assertRaises(ValueError):
                collect(*args)
            self.assertFalse(args[-1].exists())

    def test_duplicate_executable_in_zip_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            args = self.fixture(folder)
            with zipfile.ZipFile(args[2], "w") as archive:
                archive.writestr(args[0].name, b"a")
                with self.assertWarns(UserWarning):
                    archive.writestr(args[0].name, b"b")
            with self.assertRaises(ValueError):
                collect(*args)

    def test_unsigned_metadata_cannot_claim_verified_publisher(self):
        with tempfile.TemporaryDirectory() as folder:
            args = self.fixture(folder)
            data = json.loads(args[4].read_text())
            data["publisher_verified"] = True
            args[4].write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                collect(*args)

    def test_inputs_cannot_be_overwritten_by_report(self):
        with tempfile.TemporaryDirectory() as folder:
            args = self.fixture(folder)
            with self.assertRaises(ValueError):
                collect(*args[:-1], args[1])
            self.assertEqual(args[1].read_bytes(), b"synthetic final installer")


if __name__ == "__main__":
    unittest.main()
