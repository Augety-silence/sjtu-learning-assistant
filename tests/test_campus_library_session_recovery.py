"""旧token恢复必须执行真实脚本，且不能误报网络故障或重发预约。"""
from pathlib import Path
import shutil
import subprocess

import pytest


def test_real_library_recovery_javascript():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node unavailable')
    result = subprocess.run([node, str(Path(__file__).with_name('campus_library_session_recovery_test.mjs'))],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stdout + result.stderr
