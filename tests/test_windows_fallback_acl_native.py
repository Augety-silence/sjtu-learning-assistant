"""由真实 Windows PowerShell 5.1 验证合成目录 ACL 的完整恢复。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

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
                    # run_acl 核对完整 ACE 字节、账户、组和全部其他控制标志。
                    gate.run_acl(config, "restore")
            self.assertFalse(gate.verify_denied(Path(fixture["denied"])))
            self.assertEqual(gate.normal.file_hash(Path(fixture["history"])), fixture["history_sha256"])
            self.assertEqual(gate.normal.file_hash(Path(fixture["learning"])), fixture["learning_sha256"])

    def test_comparison_rejects_real_security_changes(self):
        with tempfile.TemporaryDirectory(prefix="sjtu-acl-comparison-") as directory:
            root = Path(directory)
            config = root / "config.json"
            config.write_text(json.dumps(gate.prepare_fixture(root)), encoding="utf-8")
            source = gate.ACL_SCRIPT.split("if ($Mode -eq 'deny') {", 1)[0]
            source += r"""
$baseline = (Get-Acl -LiteralPath $cfg.denied).Sddl
if (-not (Test-SyntheticAclRestored $baseline $baseline)) { throw 'Equal ACL rejected' }
foreach ($change in @('mask', 'flags', 'owner', 'group', 'protected')) {
    $raw = [System.Security.AccessControl.RawSecurityDescriptor]::new($baseline)
    switch ($change) {
        'mask' {$raw.DiscretionaryAcl[0].AccessMask = $raw.DiscretionaryAcl[0].AccessMask -bxor 2}
        'flags' {$raw.DiscretionaryAcl[0].AceFlags = $raw.DiscretionaryAcl[0].AceFlags -bxor 1}
        'owner' {$raw.Owner = [System.Security.Principal.SecurityIdentifier]::new('S-1-0-0')}
        'group' {$raw.Group = [System.Security.Principal.SecurityIdentifier]::new('S-1-0-0')}
        'protected' {$raw.SetFlags($raw.ControlFlags -bxor 4096)}
    }
    $changed = $raw.GetSddlForm([System.Security.AccessControl.AccessControlSections]::All)
    if (Test-SyntheticAclRestored $changed $baseline) { throw 'Security change accepted' }
}
$raw = [System.Security.AccessControl.RawSecurityDescriptor]::new($baseline)
$raw.SetFlags($raw.ControlFlags -bxor 1024)
$auto = $raw.GetSddlForm([System.Security.AccessControl.AccessControlSections]::All)
if (-not (Test-SyntheticAclRestored $auto $baseline)) { throw 'Kernel inheritance bookkeeping rejected' }
'{"ok":true}'
"""
            with mock.patch.object(gate, "ACL_SCRIPT", source):
                gate.run_acl(config, "restore")


if __name__ == "__main__":
    unittest.main()
