#!/usr/bin/env python3
"""本机测试模式的安装版语音验收，固定合成音频，不接受任意路径或脚本。"""
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant.campus_web_automation import CampusWebClient
from sjtu_learning_assistant.database import APP_SUPPORT_DIR


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('config', 'select', 'custom', 'save', 'login', 'new', 'connection', 'fixture', 'stop', 'status', 'browser'))
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.error('安装版语音验收需要 macOS。')
    client = CampusWebClient(APP_SUPPORT_DIR)
    ui = {'config': 'speech_config', 'save': 'speech_save', 'login': 'speech_login', 'new': 'paste_fixture_new', 'browser': 'status'}
    try:
        if args.action in {'select', 'custom'}:
            # 配置打开时焦点位于关闭按钮；Tab进入来源组，方向键执行实际原生键盘交互。
            import Quartz, time
            from AppKit import NSRunningApplication, NSApplicationActivateIgnoringOtherApps
            applications = NSRunningApplication.runningApplicationsWithBundleIdentifier_('io.github.sjtu-learning-assistant')
            if applications:
                applications[0].activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
            for key in (48, 123 if args.action == 'select' else 124):
                for down in (True, False):
                    event = Quartz.CGEventCreateKeyboardEvent(None, key, down)
                    Quartz.CGEventPost(Quartz.kCGSessionEventTap, event)
                time.sleep(.12)
            result = client.call('test_ai_speech', {'action': 'status'}, 'local-ai-acceptance')
            print(json.dumps(result, ensure_ascii=False))
            return 0
        operation = 'test_ai_browser_ui' if args.action in ui else 'test_ai_speech'
        result = client.call(operation, {'action': ui.get(args.action, args.action)}, 'local-ai-acceptance')
    except Exception as error:
        from sjtu_learning_assistant.campus_web import CampusWebError
        print(json.dumps({'completed': False, 'message': str(error) if isinstance(error, CampusWebError) else '安装版语音验收未就绪。'}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
