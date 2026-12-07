"""ZIP 的发布校验必须在 Python 优化模式下仍然生效。"""
from pathlib import Path
import hashlib
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "package_macos_zip.py"
BOOTSTRAP = r"""
import runpy, sys
from pathlib import Path
from unittest.mock import patch
script, app, output, platform, matching = sys.argv[1:]
app, output = Path(app), Path(output)
def fake_run(command, check):
    if command[0] == "codesign":
        return
    if command[1] == "-c":
        output.write_bytes(b"synthetic archive")
    else:
        extracted = Path(command[-1]) / app.name
        extracted.mkdir()
        (extracted / "payload").write_text((app / "payload").read_text() if matching == "1" else "different content")
sys.path.insert(0, str(Path(script).parent))
sys.argv = [script, str(app), str(output)]
with patch.object(sys, "platform", platform), patch("subprocess.run", fake_run):
    runpy.run_path(script, run_name="__main__")
"""

@pytest.mark.parametrize("optimized", [False, True])
@pytest.mark.parametrize("case", ["platform", "missing-app", "existing-output", "digest-mismatch"])
def test_zip_rejects_invalid_release_inputs(tmp_path, optimized, case):
    app = tmp_path / "Synthetic.app"
    if case != "missing-app":
        app.mkdir()
        (app / "payload").write_text("original content")
    output = tmp_path / "Synthetic.zip"
    if case == "existing-output":
        output.write_bytes(b"must remain unchanged")
    arguments = [sys.executable]
    if optimized:
        arguments.append("-O")
    arguments.extend(["-c", BOOTSTRAP, str(SCRIPT), str(app), str(output),
                      "linux" if case == "platform" else "darwin", "0"])
    result = subprocess.run(arguments, text=True, capture_output=True, check=False)
    assert result.returncode != 0, result.stdout + result.stderr
    assert not output.with_name(output.name + ".sha256").exists()
    if case == "existing-output":
        assert output.read_bytes() == b"must remain unchanged"
    elif case != "digest-mismatch":
        assert not output.exists()


@pytest.mark.parametrize("optimized", [False, True])
def test_zip_publishes_checksum_only_after_roundtrip_validation(tmp_path, optimized):
    app = tmp_path / "Synthetic.app"
    app.mkdir()
    (app / "payload").write_text("original content")
    output = tmp_path / "Synthetic.zip"
    arguments = [sys.executable]
    if optimized:
        arguments.append("-O")
    arguments.extend(["-c", BOOTSTRAP, str(SCRIPT), str(app), str(output), "darwin", "1"])
    result = subprocess.run(arguments, text=True, capture_output=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    expected = hashlib.sha256(output.read_bytes()).hexdigest()
    assert output.with_name(output.name + ".sha256").read_text() == expected + "  Synthetic.zip\n"
