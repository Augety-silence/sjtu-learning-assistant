"""隔离验证重复启动唤回原生窗口；不读取产品数据库或登录态。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sjtu_learning_assistant.desktop_instance import DesktopInstance, restore_window


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform not in ("darwin", "win32"):
        parser.error("需要原生 macOS 或 Windows。")
    import webview

    result = {"ok": False, "platform": sys.platform, "owner_pid": os.getpid()}
    with tempfile.TemporaryDirectory(prefix="sjtu-desktop-instance-") as temporary:
        instance = DesktopInstance(Path(temporary))
        if not instance.acquire():
            raise RuntimeError("无法获取桌面单实例锁。")
        window = webview.create_window("SJTU 启动隔离验证", html="<p>启动验证</p>", width=420, height=280)

        def native_call(function):
            done = threading.Event()
            values = []
            errors = []
            def run():
                try:
                    values.append(function())
                except Exception as error:
                    errors.append(error)
                finally:
                    done.set()
            if sys.platform == "darwin":
                from PyObjCTools import AppHelper
                AppHelper.callAfter(run)
            else:
                from System import Action
                window.native.BeginInvoke(Action(run))
            if not done.wait(10):
                raise RuntimeError("原生窗口线程超时。")
            if errors:
                raise errors[0]
            return values[0] if values else None

        def visible():
            return bool(window.native.isVisible()) if sys.platform == "darwin" else bool(window.native.Visible)

        def hide():
            if sys.platform == "darwin":
                window.native.orderOut_(None)
            else:
                window.native.Hide()

        def check():
            try:
                if not window.events.loaded.wait(20):
                    raise RuntimeError("原生界面加载超时。")
                instance.watch(lambda: restore_window(window))
                native_call(hide)
                result["hidden_before"] = not native_call(visible)
                if not result["hidden_before"]:
                    raise RuntimeError("原生窗口未能进入隐藏状态。")
                code = (
                    "import sys; from pathlib import Path; "
                    "sys.path.insert(0, sys.argv[1]); "
                    "from sjtu_learning_assistant.desktop_instance import DesktopInstance; "
                    "instance = DesktopInstance(Path(sys.argv[2]))\n"
                    "if instance.acquire():\n"
                    "    instance.close()\n"
                    "    raise SystemExit(1)\n"
                    "instance.close()"
                )
                duplicate = subprocess.run((sys.executable, "-c", code, str(ROOT), temporary),
                                           capture_output=True, text=True, timeout=15)
                result["duplicate_exit"] = duplicate.returncode
                if duplicate.returncode != 0:
                    raise RuntimeError("重复启动没有复用已有实例。")
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and not native_call(visible):
                    threading.Event().wait(0.1)
                result["visible_after"] = native_call(visible)
                if not result["visible_after"]:
                    raise RuntimeError("重复启动未恢复隐藏窗口。")
                result["ok"] = True
            except Exception as error:
                result["error_type"] = type(error).__name__
                result["error"] = str(error)
            finally:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
                print(json.dumps(result, ensure_ascii=False), flush=True)
                instance.close()
                window.destroy()

        try:
            webview.start(check, gui="cocoa" if sys.platform == "darwin" else "edgechromium")
        finally:
            instance.close()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
