"""固定官方下载、归档边界及历史扫描退出语义。"""
from contextlib import contextmanager
import hashlib
import importlib.util
import io
from pathlib import Path
import subprocess
import sys
import tarfile
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("history_secrets_gate", ROOT / "scripts/run_history_secrets_gate.py")
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


def fixture_archive(extra=None):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as archive:
        for name, body in (("LICENSE", b"synthetic license"), ("README.md", b"synthetic readme"),
                           ("gitleaks", b"synthetic executable")):
            if extra and extra.name == name and extra.type != tarfile.REGTYPE:
                continue
            member = tarfile.TarInfo(name)
            member.size = len(body)
            archive.addfile(member, io.BytesIO(body))
        if extra:
            archive.addfile(extra)
    return output.getvalue()


def prepare_main(monkeypatch, body, scan_code=0, download_code=0):
    calls = []
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(gate.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(gate, "ARCHIVE_SHA256", hashlib.sha256(body).hexdigest())
    def run(command, **options):
        calls.append((command, options))
        if "--download-archive" in command:
            if download_code == 0:
                Path(command[-1]).write_bytes(body)
            return SimpleNamespace(returncode=download_code)
        assert Path(command[0]).is_absolute()
        assert Path(command[0]).read_bytes() == b"synthetic executable"
        return SimpleNamespace(returncode=scan_code)
    monkeypatch.setattr(gate.subprocess, "run", run)
    return calls


def test_fixed_official_asset_and_digest_match_published_metadata():
    assert gate.VERSION == "8.28.0"
    assert gate.ARCHIVE_URL == (
        "https://github.com/gitleaks/gitleaks/releases/download/v8.28.0/"
        "gitleaks_8.28.0_linux_x64.tar.gz"
    )
    assert gate.ARCHIVE_SHA256 == "a65b5253807a68ac0cafa4414031fd740aeb55f54fb7e55f386acb52e6a840eb"


def test_release_workflow_keeps_history_gate_and_other_gates():
    source = (ROOT / ".github/workflows/release.yml").read_text()
    checks = source.split("  release-checks:\n", 1)[1].split("  windows-preflight:\n", 1)[0]
    assert checks.count("Redacted history secrets gate") == 1
    assert "run: python scripts/run_history_secrets_gate.py" in checks
    assert "docker run" not in checks
    assert "continue-on-error" not in checks
    for command in ("scripts/scan_secrets.py", "scripts/check_docs.py", "scripts/check_licenses.py",
                    "scripts/check_licenses.mjs", "npm --prefix dashboard-web run test",
                    "npm --prefix dashboard-web run build"):
        assert command in checks


@pytest.mark.parametrize("code", (0, 1, 2, 42, -9))
def test_verified_private_binary_preserves_scan_exit_and_command(monkeypatch, code):
    calls = prepare_main(monkeypatch, fixture_archive(), scan_code=code)
    monkeypatch.setenv("PATH", "untrusted-not-used")
    assert gate.main([]) == (code if code >= 0 else 128 - code)
    assert len(calls) == 2
    download, scan = calls
    assert download[0][0] == sys.executable
    assert download[1]["timeout"] == gate.DOWNLOAD_SECONDS
    assert scan[0][1:] == ["detect", f"--source={gate.ROOT}", f"--config={gate.ROOT / '.gitleaks.toml'}",
                           "--redact", "--no-banner", "--verbose"]
    assert scan[1] == {"cwd": gate.ROOT, "check": False}
    assert not Path(scan[0][0]).exists(), "扫描结束后临时二进制必须清理"


@pytest.mark.parametrize("code", (1, 2, 125))
def test_failed_download_never_starts_scan(monkeypatch, code):
    calls = prepare_main(monkeypatch, fixture_archive(), download_code=code)
    assert gate.main([]) == 2
    assert len(calls) == 1


def test_hash_failure_never_starts_scan(monkeypatch):
    calls = prepare_main(monkeypatch, fixture_archive())
    monkeypatch.setattr(gate, "ARCHIVE_SHA256", "0" * 64)
    assert gate.main([]) == 2
    assert len(calls) == 1


def test_hard_download_deadline_kills_blocked_child(tmp_path, monkeypatch):
    child = tmp_path / "blocked-download.py"
    child.write_text("import time\ntime.sleep(30)\n")
    monkeypatch.setattr(gate, "SCRIPT", child)
    monkeypatch.setattr(gate, "DOWNLOAD_SECONDS", .05)
    with pytest.raises(gate.GateError, match="整体期限"):
        gate.download_archive(tmp_path / "archive.tar.gz")
    assert not (tmp_path / "archive.tar.gz").exists()


@pytest.mark.parametrize("name, kind", (
    ("../escape", tarfile.REGTYPE), ("/absolute", tarfile.REGTYPE),
    ("sub/gitleaks", tarfile.REGTYPE), ("gitleaks", tarfile.SYMTYPE),
    ("gitleaks", tarfile.LNKTYPE), ("gitleaks", tarfile.DIRTYPE),
    ("gitleaks", tarfile.REGTYPE), ("unwanted", tarfile.REGTYPE),
    ("gitleaks", tarfile.CONTTYPE),
))
def test_unapproved_archive_members_never_start_scan(monkeypatch, name, kind):
    extra = tarfile.TarInfo(name)
    extra.type = kind
    extra.linkname = "../escape"
    calls = prepare_main(monkeypatch, fixture_archive(extra))
    assert gate.main([]) == 2
    assert len(calls) == 1


def test_missing_binary_archive_never_starts_scan(monkeypatch):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as archive:
        member = tarfile.TarInfo("LICENSE")
        member.size = 1
        archive.addfile(member, io.BytesIO(b"x"))
    calls = prepare_main(monkeypatch, output.getvalue())
    assert gate.main([]) == 2
    assert len(calls) == 1


def test_http_failure_does_not_write_or_execute(tmp_path, monkeypatch, capsys):
    def failed(*args, **kwargs):
        raise HTTPError(gate.ARCHIVE_URL, 429, "synthetic server response", {}, None)
    monkeypatch.setattr(gate, "build_opener", lambda *args: SimpleNamespace(open=failed))
    destination = tmp_path / "archive.tar.gz"
    assert gate.main(["--download-archive", str(destination)]) == 2
    assert not destination.exists()
    assert "synthetic server response" not in capsys.readouterr().err


def test_download_size_cap_rejects_overlong_body(tmp_path, monkeypatch):
    @contextmanager
    def response(*args, **kwargs):
        yield io.BytesIO(b"x" * 20)
    monkeypatch.setattr(gate, "MAX_ARCHIVE_BYTES", 10)
    monkeypatch.setattr(gate, "build_opener", lambda *args: SimpleNamespace(open=response))
    with pytest.raises(gate.GateError, match="大小上限"):
        gate.download_file(tmp_path / "archive.tar.gz")


@pytest.mark.parametrize("url", ("http://github.com/file", "https://untrusted.invalid/file",
                                 "https://user:pass@github.com/file"))
def test_redirect_rejects_unapproved_destination(url):
    with pytest.raises(gate.GateError, match="跳转"):
        gate.OfficialRedirects().redirect_request(None, None, 302, "Found", {}, url)
