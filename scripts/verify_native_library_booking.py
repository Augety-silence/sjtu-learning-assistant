"""通过运行中的学习助手核验图书馆预约；所有写操作只执行一次。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from sjtu_learning_assistant import __version__
from sjtu_learning_assistant.campus_web import CampusWebError
from sjtu_learning_assistant.campus_web_automation import CampusWebClient
from sjtu_learning_assistant.version_profiles import version_line


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('status', 'open', 'read', 'navigate', 'fill', 'click'))
    parser.add_argument('--ref', default='')
    parser.add_argument('--value', default='')
    parser.add_argument('--query', default='')
    parser.add_argument('--action', default='url', choices=('url', 'reload', 'back', 'forward'))
    parser.add_argument('--url', default='')
    parser.add_argument('--mode', default='window', choices=('window', 'embedded'))
    parser.add_argument('--app-support-dir', type=Path, default=Path.home() / 'Library' / 'Application Support' / 'SJTU Learning Assistant' / 'version-profiles' / version_line(__version__))
    args = parser.parse_args()
    client = CampusWebClient(args.app_support_dir)
    snapshot_path = PROJECT / 'evidence' / 'tomorrow-booking' / 'page.json'
    context = dict(site='library_seat', profile='default')
    scope = 'native-library-booking-verification'
    try:
        if args.operation == 'status':
            print(json.dumps(client.call('status', scope=scope), ensure_ascii=False))
            return 0
        if args.operation == 'open':
            command = dict(context)
            if args.mode == 'window':
                command['mode'] = 'window'
            if args.url:
                command['url'] = args.url
            result = client.call('open', command, scope)
            execution = result.get('execution', {})
            page = execution.get('page', {})
        elif args.operation == 'read':
            result = client.call('read', dict(context, query=args.query), scope)
            page, execution = result, None
        elif args.operation == 'navigate':
            command = dict(context, action=args.action)
            if args.action == 'url':
                command['url'] = args.url
            result = client.call('navigate', command, scope)
            execution = result.get('execution', {})
            page = execution.get('page', {})
        else:
            if not snapshot_path.is_file() or not args.ref:
                parser.error('请先读取当前页面，再提供本次读取的 ref。')
            previous = json.loads(snapshot_path.read_text())
            if previous.get('app_support_dir') != str(args.app_support_dir.resolve()):
                parser.error('运行中的资料目录已改变，请重新读取页面。')
            command = dict(context, operation=args.operation, snapshot_id=previous['page']['snapshot_id'], ref=args.ref)
            if args.operation == 'fill':
                command['value'] = args.value
            result = client.call('propose', command, scope)
            execution = result.get('execution', {})
            page = execution.get('page', {})
        if not page:
            page = client.call('read', dict(context, query=args.query), scope)
        snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(snapshot_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, 'w') as stream:
            json.dump(dict(app_support_dir=str(args.app_support_dir.resolve()), page=page), stream, ensure_ascii=False)
        snapshot_path.chmod(0o600)
        items = page.get('items', [])
        inputs = [dict(ref=row.get('ref'), label=row.get('label'), value=row.get('value'), disabled=row.get('disabled')) for row in items if row.get('role') == 'input']
        controls = [dict(ref=row.get('ref'), label=row.get('label'), context=row.get('context'), disabled=row.get('disabled')) for row in items if row.get('role') != 'input' and not row.get('label', '').startswith('LC2-')]
        seats = [dict(ref=row.get('ref'), label=row.get('label'), disabled=row.get('disabled')) for row in items if row.get('label', '').startswith('LC2-')][:6]
        print(json.dumps(dict(status=page.get('status'), execution_status=execution.get('status') if execution else None, proposal_status=result.get('status'), inputs=inputs, controls=controls, seats=seats, diagnostics=page.get('diagnostics'), text=page.get('text', '')[:2500]), ensure_ascii=False))
        return 0
    except CampusWebError as error:
        print(json.dumps(dict(error=str(error), category=error.category), ensure_ascii=False))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
