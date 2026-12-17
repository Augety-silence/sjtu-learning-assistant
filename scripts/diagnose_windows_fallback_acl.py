"""在合成目录中复现 ACL 恢复，输出阶段与比较布尔，不输出路径或账户。"""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import verify_windows_fallback_startup as gate


def main():
    gate.require(sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS") == "true")
    with tempfile.TemporaryDirectory(prefix="sjtu-acl-diagnostic-", dir=os.environ["RUNNER_TEMP"]) as directory:
        root = Path(directory)
        value = gate.prepare_fixture(root)
        config = root / "config.json"
        config.write_text(json.dumps(value), encoding="utf-8")
        gate.run_acl(config, "deny")
        denied = gate.verify_denied(Path(value["denied"]))
        source = gate.ACL_SCRIPT.replace("if ($Mode -eq 'deny') {", "$phase='dispatch'\ntry {\nif ($Mode -eq 'deny') {")
        source = source.replace("    $saved = Get-Content", "    $phase='read_backup'\n    $saved = Get-Content")
        source = source.replace("        $acl = Get-Acl -LiteralPath $item.path", "        $phase='get_acl'\n        $acl = Get-Acl -LiteralPath $item.path")
        source = source.replace("        $acl.SetSecurityDescriptorSddlForm", "        $phase='parse_sddl'\n        $acl.SetSecurityDescriptorSddlForm")
        source = source.replace("        Set-Acl -LiteralPath $item.path", "        $phase='set_acl'\n        Set-Acl -LiteralPath $item.path")
        source = source.replace("        if ((Get-Acl -LiteralPath $item.path).Sddl", "        $phase='compare_sddl'\n        if ((Get-Acl -LiteralPath $item.path).Sddl")
        source += r"""
} catch {
    $inner = $_.Exception.InnerException
    [ordered]@{ok=$false; phase=$phase; exception_type=$_.Exception.GetType().FullName;
        hresult=$_.Exception.HResult; inner_type=$(if ($inner) {$inner.GetType().FullName} else {'none'});
        inner_hresult=$(if ($inner) {$inner.HResult} else {0})} | ConvertTo-Json -Compress
}
$saved = Get-Content -LiteralPath $cfg.acl_backup -Raw | ConvertFrom-Json
[ordered]@{saved_count=@($saved).Count; saved_type=$saved.GetType().FullName;
    first_sddl_type=$saved[0].sddl.GetType().FullName; first_sddl_length=$saved[0].sddl.Length} | ConvertTo-Json -Compress
$comparisons = @()
foreach ($item in $saved) {
    try {
        $actual = Get-Acl -LiteralPath $item.path
        if (Test-Path -LiteralPath $item.path -PathType Container) {
            $original = [System.Security.AccessControl.DirectorySecurity]::new()
        } else { $original = [System.Security.AccessControl.FileSecurity]::new() }
        $original.SetSecurityDescriptorSddlForm($item.sddl)
        $access = [System.Security.AccessControl.AccessControlSections]::Access
        $actualRaw = [System.Security.AccessControl.RawSecurityDescriptor]::new($actual.Sddl)
        $originalRaw = [System.Security.AccessControl.RawSecurityDescriptor]::new($item.sddl)
        $actualBytes = New-Object byte[] $actualRaw.DiscretionaryAcl.BinaryLength
        $originalBytes = New-Object byte[] $originalRaw.DiscretionaryAcl.BinaryLength
        $actualRaw.DiscretionaryAcl.GetBinaryForm($actualBytes, 0)
        $originalRaw.DiscretionaryAcl.GetBinaryForm($originalBytes, 0)
        $comparisons += [ordered]@{readable=$true; full_sddl_equal=($actual.Sddl -ceq $item.sddl);
            dacl_equal=($actual.GetSecurityDescriptorSddlForm($access) -ceq $original.GetSecurityDescriptorSddlForm($access));
            dacl_binary_equal=([Convert]::ToBase64String($actualBytes) -ceq [Convert]::ToBase64String($originalBytes));
            actual_control_flags=$actualRaw.ControlFlags.ToString(); original_control_flags=$originalRaw.ControlFlags.ToString();
            control_flags_delta=([int]$actualRaw.ControlFlags -bxor [int]$originalRaw.ControlFlags);
            protected_equal=($actual.AreAccessRulesProtected -eq $original.AreAccessRulesProtected);
            owner_equal=($actual.GetOwner([System.Security.Principal.SecurityIdentifier]).Value -ceq $original.GetOwner([System.Security.Principal.SecurityIdentifier]).Value);
            group_equal=($actual.GetGroup([System.Security.Principal.SecurityIdentifier]).Value -ceq $original.GetGroup([System.Security.Principal.SecurityIdentifier]).Value)}
    } catch { $comparisons += [ordered]@{readable=$false; exception_type=$_.Exception.GetType().FullName} }
}
ConvertTo-Json -InputObject $comparisons -Compress
"""
        script = root / "diagnostic.ps1"
        script.write_text(source, encoding="utf-8-sig")
        executable = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        env = {key: val for key, val in os.environ.items() if key.casefold() != "psmodulepath"}
        env["PSModulePath"] = str(executable.parent / "Modules")
        try:
            result = subprocess.run([str(executable), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Config", str(config), "-Mode", "restore"], env=env, capture_output=True, timeout=15)
            receipts = [json.loads(line) for line in result.stdout.decode("utf-8-sig").splitlines() if line.strip()]
            print(json.dumps(dict(denial_verified=denied, restore_exit=result.returncode, receipts=receipts,
                history_preserved=gate.normal.file_hash(Path(value["history"])) == value["history_sha256"],
                learning_preserved=gate.normal.file_hash(Path(value["learning"])) == value["learning_sha256"])))
        finally:
            # 只清除本次临时目录的合成拒写 ACE，再尝试完整原 ACL 恢复。
            account = subprocess.check_output(["whoami", "/user", "/fo", "csv", "/nh"], text=True)
            import re
            sid = re.search(r"S-1-(?:\d+-)+\d+", account).group(0)
            subprocess.run(["icacls", value["denied"], "/remove:d", "*" + sid, "/T", "/C"], capture_output=True, timeout=15, check=True)
            try:
                gate.run_acl(config, "restore")
            except gate.normal.GateError:
                pass


if __name__ == "__main__":
    main()
