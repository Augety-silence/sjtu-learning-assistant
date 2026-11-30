"""仅在随机隔离存储中验证WebKit会话；不读取真实账户Cookie。"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from sjtu_learning_assistant.campus_web import available, store_identifier

COOKIE_DOMAIN = 'campus-web-self-test.invalid'
COOKIE_NAME = 'synthetic_session'


def _worker(mode: str, root: Path) -> int:
    import AppKit
    import Foundation
    import WebKit
    from PyObjCTools import AppHelper

    AppKit.NSApplication.sharedApplication().setActivationPolicy_(AppKit.NSApplicationActivationPolicyProhibited)
    def store(profile):
        identifier = Foundation.NSUUID.alloc().initWithUUIDString_(store_identifier(root, profile))
        return WebKit.WKWebsiteDataStore.dataStoreForIdentifier_(identifier)
    shared = store('default')
    isolated = store('secondary')
    views = []
    for data in (shared, shared, isolated):
        config = WebKit.WKWebViewConfiguration.new()
        config.setWebsiteDataStore_(data)
        views.append(WebKit.WKWebView.alloc().initWithFrame_configuration_(Foundation.NSMakeRect(0, 0, 10, 10), config))
    stream = sys.stdout or os.fdopen(1, 'w', encoding='utf-8', closefd=False)
    checks = {}
    def finish():
        print(json.dumps(dict(mode=mode, checks=checks, passed=all(checks.values()))), file=stream, flush=True)
        AppHelper.stopEventLoop()
    def contains(cookies):
        return any(str(c.domain()).lstrip('.') == COOKIE_DOMAIN and str(c.name()) == COOKIE_NAME and str(c.value()) == 'synthetic-test' for c in cookies)
    def inspect(index=0):
        if index == len(views):
            AppHelper.callLater(2.0 if mode == 'write' else 0.1, finish)
            return
        def got(cookies):
            found = contains(cookies)
            checks[('shared_one', 'shared_two', 'account_isolation')[index]] = found if index < 2 else not found
            inspect(index + 1)
        views[index].configuration().websiteDataStore().httpCookieStore().getAllCookies_(got)
    def remove(index=0):
        if index == 2:
            checks['isolated_storage_cleared'] = True
            finish()
            return
        (shared, isolated)[index].removeDataOfTypes_modifiedSince_completionHandler_(WebKit.WKWebsiteDataStore.allWebsiteDataTypes(), Foundation.NSDate.dateWithTimeIntervalSince1970_(0), lambda: remove(index + 1))
    def start():
        if mode == 'write':
            cookie = Foundation.NSHTTPCookie.cookieWithProperties_({
                Foundation.NSHTTPCookieDomain: COOKIE_DOMAIN,
                Foundation.NSHTTPCookieName: COOKIE_NAME,
                Foundation.NSHTTPCookieValue: 'synthetic-test',
                Foundation.NSHTTPCookiePath: '/',
                Foundation.NSHTTPCookieExpires: Foundation.NSDate.dateWithTimeIntervalSinceNow_(3600),
                Foundation.NSHTTPCookieSecure: 'TRUE',
            })
            shared.httpCookieStore().setCookie_completionHandler_(cookie, lambda: inspect())
        elif mode == 'read':
            inspect()
        else:
            remove()
    AppHelper.callAfter(start)
    AppHelper.runEventLoop()
    return 0 if checks and all(checks.values()) else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='隔离的WebKit持久会话实验')
    parser.add_argument('--worker', choices=('write', 'read', 'clear'))
    parser.add_argument('--root', type=Path)
    args = parser.parse_args(argv)
    if not available():
        print(json.dumps(dict(passed=False, reason='macOS 14及以上才能运行原生存储验证。'), ensure_ascii=False))
        return 2
    if args.worker:
        if args.root is None or not args.root.name.startswith('sjtu-campus-web-test-'):
            return 2
        return _worker(args.worker, args.root)
    results = []
    with tempfile.TemporaryDirectory(prefix='sjtu-campus-web-test-') as temporary:
        root = Path(temporary)
        for mode in ('write', 'read', 'clear'):
            command = [sys.executable, '--campus-web-self-test'] if getattr(sys, 'frozen', False) else [sys.executable, '-m', 'sjtu_learning_assistant.campus_web_self_test']
            try:
                result = subprocess.run(command + ['--worker', mode, '--root', str(root)], capture_output=True, text=True, encoding='utf-8', timeout=35)
                data = json.loads(result.stdout.strip().splitlines()[-1])
                data['passed'] = result.returncode == 0 and data.get('passed') is True
            except (subprocess.TimeoutExpired, ValueError, IndexError, OSError):
                data = dict(mode=mode, passed=False, reason='原生验证未完成。')
            results.append(data)
    passed = all(r['passed'] for r in results)
    print(json.dumps(dict(passed=passed, synthetic_only=True, results=results), ensure_ascii=False), flush=True)
    return 0 if passed else 1


if __name__ == '__main__':
    os._exit(main())
