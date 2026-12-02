#!/usr/bin/env python3
"""本机测试模式下驱动安装版的固定设置入口；不接收或输出凭据。"""
from pathlib import Path
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sjtu_learning_assistant.campus_web_automation import CampusWebClient
from sjtu_learning_assistant.database import APP_SUPPORT_DIR


def main():
    parser = argparse.ArgumentParser(description='学校模型 API 安装版验收')
    parser.add_argument('action', choices=('open', 'acquire', 'status', 'login', 'custom', 'authorize', 'verify'))
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.error('安装版原生验收需要 macOS；其他环境使用单元测试。')
    actions = {'open': 'school_config', 'acquire': 'school_acquire', 'status': 'school_status', 'login': 'school_login',
               'custom':'school_custom', 'verify':'school_verify_saved'}
    try:
        result = CampusWebClient(APP_SUPPORT_DIR).call('test_ai_authorize', {}, 'local-ai-acceptance') if args.action == 'authorize' else CampusWebClient(APP_SUPPORT_DIR).call('test_ai_browser_ui', {'action': actions[args.action]}, 'local-ai-acceptance')
    except Exception:
        print(json.dumps({'completed': False, 'message': '安装版验收通道未就绪；请确认新版已安装并启用本机测试模式。'}, ensure_ascii=False))
        return 1
    # 固定入口只返回脱敏状态。即便未来新增字段，也不扩展此输出范围。
    output = {key: result[key] for key in ('action', 'dispatched', 'runtime', 'ui', 'authorized', 'state') if key in result}
    if 'connection' in result:
        status = result['connection']
        output['connection'] = {key: status[key] for key in ('phase', 'stage', 'message', 'applied', 'has_key', 'saved', 'active', 'text_verified', 'model', 'models', 'records') if key in status}
    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
