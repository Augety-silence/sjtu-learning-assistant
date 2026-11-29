"""便携包的完整资源和真实更新解压兼容性。"""
import ctypes
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

from scripts.package_windows_portable import package_portable
from sjtu_learning_assistant.update_installer import extract_windows_package


class WindowsPortableTests(unittest.TestCase):
    def test_unicode_and_hidden_resources_survive_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / "应用目录 空格"
            resource = bundle / "_internal" / "资料" / ".hidden"
            resource.parent.mkdir(parents=True)
            (bundle / "SJTU Learning Assistant.exe").write_bytes(b"synthetic-executable")
            resource.write_bytes(b"hidden-resource")
            if sys.platform == "win32":
                set_attributes = ctypes.WinDLL("kernel32", use_last_error=True).SetFileAttributesW
                set_attributes.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
                self.assertTrue(set_attributes(str(resource), 2))
                self.addCleanup(set_attributes, str(resource), 128)
            package = root / "portable.zip"
            self.assertEqual(package_portable(bundle, package), 2)
            extracted = extract_windows_package(package, root / "解压 空格")
            self.assertEqual((extracted / "_internal/资料/.hidden").read_bytes(), b"hidden-resource")
            with zipfile.ZipFile(package) as archive:
                self.assertEqual(archive.read("SJTU Learning Assistant.exe"), b"synthetic-executable")

    def test_output_inside_bundle_is_rejected_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory)
            (bundle / "SJTU Learning Assistant.exe").write_bytes(b"synthetic")
            with self.assertRaises(ValueError): package_portable(bundle, bundle / "app.zip")
            self.assertFalse((bundle / "app.zip").exists())
