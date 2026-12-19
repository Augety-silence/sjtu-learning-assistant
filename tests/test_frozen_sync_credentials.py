"""冻结入口的合成凭据回读；使用两个新解释器，不访问系统凭据或网络。"""
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

from sjtu_learning_assistant import __version__, version_bridge


COMMON = '''
import asyncio, contextlib, hashlib, io, json, os, socket, sys
from types import SimpleNamespace
import keyring
from keyring.backend import KeyringBackend
class NativeVault(KeyringBackend):
    priority = 1
    def get_password(self, *args):
        raise AssertionError('native credential fallback used')
    def set_password(self, *args):
        raise AssertionError('native credential write used')
    def delete_password(self, *args):
        raise AssertionError('native credential delete used')
keyring.set_keyring(NativeVault())
def forbidden_network(*args):
    raise AssertionError('network used')
socket.socket.connect = forbidden_network
from sjtu_learning_assistant import version_bridge, unified_keychain, credential_store
runtime_sys = SimpleNamespace(**vars(sys))
runtime_sys.platform = 'win32'
runtime_sys.frozen = True
version_bridge.sys = unified_keychain.sys = credential_store.sys = runtime_sys
from sjtu_learning_assistant.version_bridge import runtime_entry, SharedLocalKeyring
assert 'desktop_app' not in sys.modules
'''


def run_isolated(program, environment):
    result=subprocess.run([sys.executable,'-'],input=program,text=True,capture_output=True,
        env=environment,cwd=Path(__file__).resolve().parents[1],timeout=20)
    assert result.returncode==0,result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize('shared_root_inherited',[True,False])
def test_fresh_windows_worker_reads_same_gui_store_without_native_fallback(tmp_path,shared_root_inherited):
    environment=dict(os.environ,SJTU_VERSION_ROOT=str(tmp_path),SJTU_APP_SUPPORT_DIR=str(tmp_path),
        PYTHON_KEYRING_BACKEND='keyring.backends.Windows.WinVaultKeyring')
    environment.pop('SJTU_DATABASE_URL',None)
    parent=run_isolated(COMMON+'''
runtime_sys.argv = ['app']
runtime_entry()
assert isinstance(keyring.get_keyring(), SharedLocalKeyring)
from sjtu_learning_assistant.credential_store import save_canvas_token, canvas_token_saved
token = 'fixture-token'
save_canvas_token(token)
assert canvas_token_saved()
print(json.dumps(dict(digest=hashlib.sha256(token.encode()).hexdigest(),
    root=os.environ['SJTU_VERSION_ROOT'],profile=os.environ['SJTU_APP_SUPPORT_DIR'],
    database=os.environ['SJTU_DATABASE_URL'])))
''',environment)
    # 只传既有目录/数据库环境；合成 token 不进入 argv、环境或诊断 JSON。
    environment.update(SJTU_VERSION_ROOT=parent['root'],SJTU_APP_SUPPORT_DIR=parent['profile'],
        SJTU_DATABASE_URL=parent['database'])
    if not shared_root_inherited:environment.pop('SJTU_VERSION_ROOT')
    child=run_isolated(COMMON+'''
runtime_sys.argv = ['app', '--background-sync', '--canvas-only']
runtime_entry()
assert isinstance(keyring.get_keyring(), SharedLocalKeyring)
assert 'desktop_app' not in sys.modules
from sjtu_learning_assistant.canvas_sync import get_token
with contextlib.redirect_stdout(io.StringIO()):
    token, saved = get_token(use_keychain=True, interactive=False)
assert saved
print(json.dumps(dict(digest=hashlib.sha256(token.encode()).hexdigest(),
    root=os.environ['SJTU_VERSION_ROOT'],profile=os.environ['SJTU_APP_SUPPORT_DIR'],
    database=os.environ['SJTU_DATABASE_URL'])))
''',environment)
    assert child==parent
    assert Path(child['profile'])==tmp_path/'version-profiles'/version_bridge.version_line(__version__)
    assert not (Path(child['profile'])/'version-profiles').exists()


def test_new_token_replaces_cached_token_for_fresh_background_worker(tmp_path):
    environment=dict(os.environ,SJTU_VERSION_ROOT=str(tmp_path),SJTU_APP_SUPPORT_DIR=str(tmp_path),
        PYTHON_KEYRING_BACKEND='keyring.backends.Windows.WinVaultKeyring')
    environment.pop('SJTU_DATABASE_URL',None)
    report='''
assert isinstance(keyring.get_keyring(), SharedLocalKeyring)
print(json.dumps(dict(digest=hashlib.sha256(token.encode()).hexdigest(),
    profile=os.environ['SJTU_APP_SUPPORT_DIR'],database=os.environ['SJTU_DATABASE_URL'])))
'''
    initial=run_isolated(COMMON+'''
runtime_sys.argv = ['app']
runtime_entry()
from sjtu_learning_assistant.credential_store import save_canvas_token
from sjtu_learning_assistant.canvas_sync import get_token
save_canvas_token('fixture-old')
with contextlib.redirect_stdout(io.StringIO()):
    token, saved = get_token(use_keychain=True, interactive=False)
assert saved and token == 'fixture-old'
'''+report,environment)
    environment.update(SJTU_APP_SUPPORT_DIR=initial['profile'],SJTU_DATABASE_URL=initial['database'])
    reader=COMMON+'''
runtime_sys.argv = ['app', '--background-sync', '--canvas-only']
runtime_entry()
from sjtu_learning_assistant.canvas_sync import get_token
with contextlib.redirect_stdout(io.StringIO()):
    token, saved = get_token(use_keychain=True, interactive=False)
assert saved
'''+report
    assert run_isolated(reader,environment)==initial
    # 父进程先读取旧值以填充缓存，再保存新值；另一新进程从磁盘回读。
    updated=run_isolated(COMMON+'''
runtime_sys.argv = ['app']
runtime_entry()
from sjtu_learning_assistant.credential_store import save_canvas_token
from sjtu_learning_assistant.canvas_sync import get_token
with contextlib.redirect_stdout(io.StringIO()):
    old, saved = get_token(use_keychain=True, interactive=False)
assert saved and old == 'fixture-old'
save_canvas_token('fixture-new')
with contextlib.redirect_stdout(io.StringIO()):
    token, saved = get_token(use_keychain=True, interactive=False)
assert saved and token == 'fixture-new'
'''+report,environment)
    assert updated['digest']!=initial['digest']
    assert updated['profile']==initial['profile'] and updated['database']==initial['database']
    assert run_isolated(reader,environment)==updated
    assert Path(updated['profile'])==tmp_path/'version-profiles'/version_bridge.version_line(__version__)


def test_background_bootstrap_preserves_arguments_and_disables_legacy_migration(tmp_path,monkeypatch):
    bootstrap=Mock();monkeypatch.setattr(version_bridge,'bootstrap',bootstrap)
    monkeypatch.setattr(sys,'frozen',True,raising=False)
    args=['app','--background-sync','--canvas-only','--no-download']
    monkeypatch.setattr(sys,'argv',args)
    monkeypatch.setenv('SJTU_VERSION_ROOT',str(tmp_path))
    version_bridge.runtime_entry()
    bootstrap.assert_called_once_with(__version__,str(tmp_path),migrate_legacy=False)
    assert sys.argv is args


@pytest.mark.parametrize('arguments',[[],['workspace']])
def test_normal_frozen_gui_still_uses_original_bootstrap(arguments,monkeypatch):
    bootstrap=Mock();monkeypatch.setattr(version_bridge,'bootstrap',bootstrap)
    monkeypatch.setattr(sys,'frozen',True,raising=False);monkeypatch.setattr(sys,'argv',['app',*arguments])
    version_bridge.runtime_entry()
    bootstrap.assert_called_once_with(__version__)


@pytest.mark.parametrize('helper',['--campus-web','--mcp-stdio','--mail-self-test','--asr-self-test','--unknown-helper'])
def test_other_helpers_do_not_gain_bootstrap(helper,monkeypatch):
    bootstrap=Mock();monkeypatch.setattr(version_bridge,'bootstrap',bootstrap)
    monkeypatch.setattr(sys,'frozen',True,raising=False);monkeypatch.setattr(sys,'argv',['app',helper])
    version_bridge.runtime_entry()
    bootstrap.assert_not_called()


def test_source_mode_background_flag_does_not_change_bootstrap(monkeypatch):
    bootstrap=Mock();monkeypatch.setattr(version_bridge,'bootstrap',bootstrap)
    monkeypatch.setattr(sys,'frozen',False,raising=False)
    monkeypatch.setattr(sys,'argv',['app','--background-sync'])
    version_bridge.runtime_entry()
    bootstrap.assert_not_called()
