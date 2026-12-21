"""固定转录GET协议与Mac/Windows原生回调的会话、导航及锁保护。"""
import ast
import io
import json
from pathlib import Path
import shutil
import subprocess
from types import MethodType, SimpleNamespace
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest

from sjtu_learning_assistant.campus_web import SITES, navigation_kind
from sjtu_learning_assistant.campus_web_windows import WindowsCampusBrowser

ROOT = Path(__file__).resolve().parents[1]
TASK = '72348713-bbe4-45ce-8011-1afa307feeb0'


@pytest.fixture(params=['macos', 'windows'])
def native(request):
    pending, events = [], []
    owner = SimpleNamespace(site='transcribe', phase='loaded', auth='unknown', stopping=False,
        clearing=False, rpc_busy=False, session_generation=0, navigation_generation=0,
        canvas_private_navigation=False, exports=SimpleNamespace(list=lambda: []))
    address = ['https://translate.sjtu.edu.cn/ai/ui/transcribe']
    if request.param == 'macos':
        path = ROOT / 'sjtu_learning_assistant/campus_web_macos.py'
        tree = ast.parse(path.read_text())
        cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'CampusBrowser')
        method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == 'automation')
        namespace = dict(__name__='sjtu_learning_assistant.native_transcription_test', __file__=str(path),
            json=json, Path=Path, urlsplit=urlsplit, SITES=SITES, navigation_kind=navigation_kind)
        exec(compile(ast.Module(body=[method], type_ignores=[]), '<mac-transcription>', 'exec'), namespace)
        owner.automation = MethodType(namespace['automation'], owner)
        owner.web = SimpleNamespace(URL=lambda: SimpleNamespace(absoluteString=lambda: address[0]),
            callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_=lambda source, args, _frame, _world, callback:
                pending.append((source, args['request'], callback)))
        owner.automation_world = object()
        owner.event_stream = io.StringIO()
        owner.emit = Mock()
        def output():
            return [json.loads(line) for line in owner.event_stream.getvalue().splitlines()]
    else:
        owner.automation = MethodType(WindowsCampusBrowser.automation, owner)
        owner._valid_identity = WindowsCampusBrowser._valid_identity
        owner.current_url = lambda: address[0]
        owner.evaluate_fixed = lambda source, args, callback, **options: pending.append((source, args, callback, options))
        owner._reply = lambda identity, result: events.append(dict(request_id=identity, result=result))
        owner.emit = Mock()
        output = lambda: events
    return owner, address, pending, output, request.param


def command(identity='a', site='transcribe'):
    return dict(request_id=identity * 32, site=site,
        arguments=dict(operation='transcription_request', action='task', task_id=TASK))


def test_fixed_native_query_reuses_original_script_and_preserves_empty_text(native):
    owner, _, pending, output, platform = native
    owner.automation(command())
    assert owner.rpc_busy and len(pending) == 1
    assert pending[0][0] == (ROOT / 'sjtu_learning_assistant/sjtu_transcription_transport.js').read_text()
    assert pending[0][1] == dict(command()['arguments'], request_id='a' * 32)
    if platform == 'windows':
        assert pending[0][3] == {'async_body': True}
    result = dict(status='ready', task_id=TASK, rows=[dict(id=TASK, dealMark=2, originalText='')], auth_verified=True)
    pending[0][2](json.dumps(result), None)
    assert output()[-1]['result'] == result and owner.auth == 'signed_in'
    assert not owner.rpc_busy and owner.emit.call_count == 1


@pytest.mark.parametrize('change', ['session', 'navigation', 'site', 'host', 'http', 'port', 'stopping', 'clearing'])
def test_stale_native_query_cannot_publish_original_text_or_change_auth(native, change):
    owner, address, pending, output, _ = native
    owner.automation(command())
    if change in {'session', 'navigation'}:
        name = change + '_generation'; setattr(owner, name, getattr(owner, name) + 1)
    elif change == 'site':
        owner.site = 'questionnaire'
    elif change == 'host':
        address[0] = 'https://example.com/'
    elif change == 'http':
        address[0] = 'http://translate.sjtu.edu.cn/'
    elif change == 'port':
        address[0] = 'https://translate.sjtu.edu.cn:8443/'
    else:
        setattr(owner, change, True)
    pending[0][2](json.dumps(dict(status='ready', auth_verified=True, rows=[dict(originalText='私有转录正文')])), None)
    assert output()[-1]['result']['category'] == 'cancelled'
    assert '私有转录正文' not in json.dumps(output()) and owner.auth == 'unknown'
    assert not owner.rpc_busy and owner.emit.call_count == 0


@pytest.mark.parametrize('result,error,auth', [
    (dict(status='needs_login', category='authentication', auth_verified=False), None, 'needs_login'),
    (dict(status='too_large', category='too_large', auth_verified=False), None, 'unknown'),
    ('invalid-json', None, 'unknown'),
    ([], None, 'unknown'),
    (None, RuntimeError('private callback error'), 'unknown'),
])
def test_native_error_or_auth_result_is_explicit_and_releases_lock(native, result, error, auth):
    owner, _, pending, output, _ = native
    owner.automation(command())
    pending[0][2](result if result == 'invalid-json' else json.dumps(result), error)
    assert owner.auth == auth and not owner.rpc_busy and len(output()) == 1
    assert 'private callback error' not in json.dumps(output())


def test_rejected_concurrent_call_and_duplicate_completion_preserve_current_lock(native):
    owner, _, pending, output, _ = native
    owner.automation(command('a'))
    owner.automation(command('b'))
    assert owner.rpc_busy and len(pending) == 1 and output()[-1]['result']['category'] == 'conflict'
    pending[0][2](json.dumps(dict(status='ready', rows=[], auth_verified=True)), None)
    owner.automation(command('c'))
    pending[0][2](json.dumps(dict(status='ready', rows=[], auth_verified=True)), None)
    assert owner.rpc_busy and len(pending) == 2 and len(output()) == 2
    pending[1][2](json.dumps(dict(status='ready', rows=[], auth_verified=True)), None)
    assert not owner.rpc_busy and len(output()) == 3


def test_transcription_request_rejects_other_campus_context_without_running_script(native):
    owner, address, pending, output, _ = native
    owner.site = 'questionnaire'; address[0] = SITES['questionnaire'][1]
    owner.automation(command(site='questionnaire'))
    assert not pending and not owner.rpc_busy and output()[-1]['result']['category'] == 'invalid_params'


def test_actual_javascript_transport_protocol():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node unavailable')
    result = subprocess.run([node, '--test', str(Path(__file__).with_name('sjtu_transcription_transport_test.mjs'))],
        capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
