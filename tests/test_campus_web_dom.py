"""执行固定 DOM 控制脚本，核验真实 focus 事件与既有操作门禁。"""
from pathlib import Path
import shutil
import subprocess

import pytest


def test_native_dom_focus_and_existing_action_guards():
    root=Path(__file__).resolve().parents[1]
    node=shutil.which('node')
    if not node or not (root/'dashboard-web/node_modules/jsdom/package.json').is_file():
        pytest.skip('此 DOM 行为回归需要 Node 和前端 jsdom 依赖')
    completed=subprocess.run([node,str(Path(__file__).with_name('campus_web_dom_focus_test.mjs'))],
                             cwd=root,capture_output=True,text=True,timeout=30)
    assert completed.returncode==0,completed.stdout+completed.stderr
    assert '22 DOM focus' in completed.stdout


def test_read_diagnostics_do_not_read_frame_content_or_secret_fields():
    root=Path(__file__).resolve().parents[1]
    node=shutil.which('node')
    if not node or not (root/'dashboard-web/node_modules/jsdom/package.json').is_file():
        pytest.skip('此 DOM 行为回归需要 Node 和前端 jsdom 依赖')
    completed=subprocess.run([node,str(Path(__file__).with_name('campus_web_dom_diagnostics_test.mjs'))],
                             cwd=root,capture_output=True,text=True,timeout=30)
    assert completed.returncode==0,completed.stdout+completed.stderr
    assert '4 safe iframe' in completed.stdout
