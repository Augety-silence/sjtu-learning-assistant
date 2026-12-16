"""在 Windows 临时目录中复现真实 ACL 拒写；不改用户资料。"""
import re
import subprocess
import sys

import pytest

from sjtu_learning_assistant.windows_browser_storage import prepare_browser_storage


@pytest.mark.skipif(sys.platform != 'win32', reason='requires native Windows ACL enforcement')
def test_unwritable_webview_child_recovers_without_touching_history(tmp_path, monkeypatch):
    preferred = tmp_path / 'user data' / 'webview'
    profile = preferred / 'EBWebView'
    profile.mkdir(parents=True)
    history = profile / 'existing-history.txt'
    history.write_text('existing history', encoding='utf-8')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'current-user-local'))
    account = subprocess.run(['whoami', '/user', '/fo', 'csv', '/nh'], capture_output=True,
                             text=True, encoding='utf-8', errors='replace', timeout=15, check=True)
    sid = re.search(r'S-1-(?:\d+-)+\d+', account.stdout)
    assert sid, 'Windows test account SID unavailable'
    trustee = '*' + sid.group(0)
    try:
        subprocess.run(['icacls', str(profile), '/deny', trustee + ':(OI)(CI)(W)'],
                       capture_output=True, timeout=15, check=True)
        result = prepare_browser_storage(tmp_path / 'support', preferred=preferred)
        assert result.recovered and result.source == 'local_app_data'
        assert result.path != preferred.resolve()
        assert history.read_text(encoding='utf-8') == 'existing history'
        assert not list(preferred.glob('.sjtu-write-check-*'))
    finally:
        subprocess.run(['icacls', str(profile), '/remove:d', trustee, '/T', '/C'],
                       capture_output=True, timeout=15, check=True)
    (profile / 'writable-again.txt').write_text('restored', encoding='utf-8')
