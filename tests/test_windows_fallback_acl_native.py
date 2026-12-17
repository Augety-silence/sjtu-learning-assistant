"""由真实 Windows PowerShell 5.1 验证合成目录 ACL 的完整恢复。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

from scripts import verify_windows_fallback_startup as gate


@unittest.skipUnless(sys.platform == "win32", "需要真实 Windows ACL 和系统 PowerShell")
class WindowsFallbackACLNativeTests(unittest.TestCase):
    def test_denial_restore_and_original_files(self):
        with tempfile.TemporaryDirectory(prefix="sjtu-native-acl-") as directory:
            root = Path(directory)
            fixture = gate.prepare_fixture(root)
            config = root / "config.json"
            config.write_text(json.dumps(fixture), encoding="utf-8")
            try:
                gate.run_acl(config, "deny")
                self.assertTrue(gate.verify_denied(Path(fixture["denied"])))
            finally:
                if Path(fixture["acl_backup"]).is_file():
                    # run_acl 同时要求两个对象的完整 SDDL 与原备份逐字一致。
                    gate.run_acl(config, "restore")
            self.assertFalse(gate.verify_denied(Path(fixture["denied"])))
            self.assertEqual(gate.normal.file_hash(Path(fixture["history"])), fixture["history_sha256"])
            self.assertEqual(gate.normal.file_hash(Path(fixture["learning"])), fixture["learning_sha256"])


if __name__ == "__main__":
    unittest.main()
