"""运行macOS校园浏览器窗口与草稿的原生隔离验收。"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant.campus_web_macos_popup_selftest import main

if __name__ == '__main__':
    raise SystemExit(main())
