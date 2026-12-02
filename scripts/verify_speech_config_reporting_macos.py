#!/usr/bin/env python3
"""驱动安装应用回答固定语音来源问题；仅读取此验收会话的回答。"""
from pathlib import Path
import argparse
import json
import sqlite3
import sys
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant.campus_web_automation import CampusWebClient
from sjtu_learning_assistant.database import APP_SUPPORT_DIR, DEFAULT_SQLITE_PATH


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'status'))
    parser.add_argument('--output', type=Path, default=Path('/tmp/sjtu-speech-report-acceptance.json'))
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.error('需要 macOS 安装应用。')
    if args.output.is_symlink():
        parser.error('输出不能为符号链接。')
    client = CampusWebClient(APP_SUPPORT_DIR)
    if args.action == 'start':
        if args.output.exists():
            parser.error('已有验收记录，请读取 status。')
        configuration = client.call('test_ai_speech', {'action': 'configuration'}, 'local-ai-acceptance')
        connection = client.call('test_ai_speech', {'action': 'connection'}, 'local-ai-acceptance')
        value = client.call('test_ai_start', {'scenario': 'speech_provider'}, 'local-ai-acceptance')
        report = dict(configuration=configuration, connection=connection, task=value)
    else:
        report = json.loads(args.output.read_text())
        value = client.call('test_ai_status', {'task_id': report['task']['task_id']}, 'local-ai-acceptance')
        report['result'] = value
        if value['completed']:
            with sqlite3.connect('file:' + quote(str(DEFAULT_SQLITE_PATH)) + '?mode=ro', uri=True) as db:
                rows = db.execute('SELECT role, content FROM ai_chat_messages WHERE session_id=? ORDER BY sequence', (report['task']['session_id'],)).fetchall()
            question = '你看一下，现在我们的语音转写服务用的是交大自己的，还是硅基流动的。'
            assert rows and rows[0] == ('user', question), '验收会话不匹配。'
            report['answer'] = '\n'.join(content for role, content in rows if role == 'assistant')
            report['configuration_matches_saved_source'] = report['configuration']['configuration']['active_service']['provider'] == 'sjtu'
            report['queried_system_config'] = any(tool['name'] == 'get_system_config' and tool['status'] == 'ok' for tool in value['tools'])
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    args.output.chmod(0o600)
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
