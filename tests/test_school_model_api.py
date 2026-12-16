import io
import json
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from sjtu_learning_assistant.school_model_api import (
    Application, FORM, MODEL_BASE, PORTAL, SchoolApplicationClient, SchoolModelBinding,
    SchoolModelError, account_revision, applications, probe_model, step_metadata,
)

KEY = 'sk-synthetic-school-test-only'
ROWS = [{'domain': 'jaccount.sjtu.edu.cn', 'name': 'JAAuthCookie', 'value': 'synthetic-identity', 'path': '/'}]
CONFIG = {'revision': 0, 'base_url': MODEL_BASE, 'model': 'deepseek-chat', 'key_saved': True}


def entry(instance='200', sort=1, **overrides):
    return {'app': {'code': 'net_ai_api_apply'}, 'uri': FORM + f'/infoplus/form/{instance}/render',
            'entryId': instance, 'sort': sort, **overrides}


@pytest.mark.parametrize('uri', ['https://evil.example/infoplus/form/1/render',
    FORM + '/infoplus/form/1/render?token=bad', 'http://form.sjtu.edu.cn/infoplus/form/1/render',
    'https://form.sjtu.edu.cn@evil.example/infoplus/form/1/render',
    FORM + '/infoplus/form/../render'])
def test_records_reject_untrusted_addresses(uri):
    assert not applications({'entities': [entry(uri=uri)]})


def test_step_metadata_ignores_attribute_order_and_secret_format():
    assert step_metadata("var formStepId = 42; <meta content='synthetic-csrf' itemscope='csrfToken'>") == ('42', 'synthetic-csrf')
    with pytest.raises(SchoolModelError):step_metadata('formStepId = 42;')
    with pytest.raises(SchoolModelError):account_revision([])
    assert account_revision(ROWS) != account_revision([dict(ROWS[0], value='other-user')])
    record = applications({'entities': [entry(entryId='opaque-application-id')]})[0]
    assert record.entry_id == 'opaque-application-id' and record.instance_id == '200'


def test_uuid_instances_use_uri_and_keep_entry_separate():
    instance = '01234567-89ab-cdef-0123-456789abcdef'
    record = applications({'entities': [entry(instance, entry='42', entryId=None)]})[0]
    assert record.instance_id == instance and record.entry_id == '42'


def test_upstream_business_error_is_never_reported_as_unapplied():
    response = httpx.Response(200, json={'errno': 1, 'error': KEY, 'entities': []})
    with pytest.raises(SchoolModelError) as failure:SchoolApplicationClient.data(response)
    assert failure.value.phase == 'failed' and KEY not in str(failure.value)


def test_fixed_protocol_paginates_and_posts_only_read_render():
    calls = []
    def handle(request):
        calls.append(request)
        if request.url.path == '/':return httpx.Response(200, text='portal')
        if request.url.path.endswith('/completed'):
            start = int(request.url.params['start'])
            return httpx.Response(200, json={'entities': [entry(str(i), i) for i in range(10)] if start == 0 else [entry('200', 200)]})
        if request.url.path.endswith('/render') and request.method == 'GET':
            return httpx.Response(200, text="formStepId = 22;<meta itemscope='csrfToken' content='synthetic-csrf'>")
        assert request.url == FORM + '/infoplus/interface/render'
        assert request.method == 'POST'
        params = parse_qs(request.content.decode())
        assert params['stepId'] == ['22'] and params['instanceId'] == ['200']
        assert params['csrfToken'] == ['synthetic-csrf'] and params['admin'] == ['false']
        return httpx.Response(200, json={'entities': [{'data': {'fieldAddBusinessApiKey': KEY}}]})
    client = SchoolApplicationClient(ROWS, transport=httpx.MockTransport(handle))
    try:
        records = client.list_applications()
        assert len(records) == 11 and records[0].instance_id == '200'
        assert client.read_key(records[0]) == KEY
        assert len(calls) == 5
    finally:client.close()


def test_redirect_never_sends_cookie_to_external_host():
    calls = []
    def handle(request):
        calls.append(request)
        return httpx.Response(302, headers={'Location': 'https://evil.example/'})
    client = SchoolApplicationClient(ROWS, transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(SchoolModelError):client.request('GET', PORTAL + '/')
        assert len(calls) == 1
    finally:client.close()


@pytest.mark.parametrize('response', [httpx.Response(401), httpx.Response(200, text='<html>login</html>')])
def test_expired_login_is_not_unapplied(response):
    client = SchoolApplicationClient(ROWS, transport=httpx.MockTransport(lambda request: response))
    try:
        with pytest.raises(SchoolModelError) as failure:client.list_applications()
        assert failure.value.phase == 'needs_login'
        assert KEY not in str(failure.value)
    finally:client.close()


def wait(binding):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        row = binding.status()
        if row['phase'] not in {'checking', 'importing'}:return row
        time.sleep(.005)
    raise AssertionError('binding did not finish')


def binding(*, config=None, rows=None, client=None, saver=None, apply=None, probe=None, activate=None):
    class FakeClient:
        def __init__(self, cookies):pass
        def close(self):pass
        def list_applications(self):return [Application('200', '200', 1)]
        def read_key(self, record):return KEY
    return SchoolModelBinding(lambda: rows if rows is not None else ROWS,
        lambda: dict(config if config is not None else CONFIG), apply or (lambda *args: True),
        saved=lambda: False, saver=saver or (lambda key: None), client_factory=client or FakeClient, activate=activate,
        probe=probe or (lambda *args: {'models': ['deepseek-chat'], 'model': 'deepseek-chat', 'text_verified': True}))


def import_checked(b, row, **overrides):
    return b.start('import', account_revision_value=row['account_revision'], settings_revision=row['settings_revision'], **overrides)


def test_check_never_saves_key_and_import_re_reads_and_checks():
    writes = []
    b = binding(saver=writes.append)
    b.start('check');row = wait(b)
    assert row['phase'] == 'ready' and row['has_key'] and not writes
    assert row['stage'] == 'done' and 'configuration' not in row
    assert KEY not in json.dumps(row) and 'synthetic-identity' not in json.dumps(row)
    import_checked(b, row);result = wait(b)
    assert writes == [KEY] and result['phase'] == 'connected' and result['active']
    assert result['text_verified'] and KEY not in json.dumps(result)


@pytest.mark.parametrize('change', ['account', 'config'])
def test_account_and_settings_changes_prevent_save(change):
    writes = [];config = dict(CONFIG);rows = [dict(r) for r in ROWS]
    b = binding(config=config, rows=rows, saver=writes.append)
    b.start('check');row = wait(b)
    if change == 'account':rows[0]['value'] = 'other-account'
    else:config['revision'] += 1
    import_checked(b, row)
    assert wait(b)['phase'] == 'conflict' and not writes


def test_other_provider_uses_independent_store_without_overwriting_active_key():
    writes = [];active = []
    b = binding(config={**CONFIG, 'base_url': 'https://other.example/v1'}, saver=writes.append,
                apply=lambda *args: active.append(args))
    b.start('check');row = wait(b);import_checked(b, row);result = wait(b)
    assert result['saved'] and result['text_verified'] and not result['active']
    assert writes == [KEY] and active == []


def test_save_error_never_reports_connected_or_leaks_exception():
    def fail(key):raise RuntimeError(KEY)
    b = binding(saver=fail);b.start('check');row = wait(b);import_checked(b, row)
    result = wait(b)
    assert result['phase'] == 'failed' and not result['saved'] and KEY not in json.dumps(result)


def test_model_failure_distinguishes_saved_from_verified():
    def fail(*args):raise SchoolModelError('密钥已保存，调用未通过', 'saved_unverified')
    b = binding(probe=fail);b.start('check');row = wait(b);import_checked(b, row);result = wait(b)
    assert result['saved'] and not result['active'] and not result['text_verified']
    assert result['phase'] == 'saved_unverified'


def test_account_change_during_probe_prevents_activation():
    rows = [dict(r) for r in ROWS];activations = []
    def probe(*args):
        rows[0]['value'] = 'other-user'
        return {'model': 'deepseek-chat', 'models': ['deepseek-chat'], 'text_verified': True}
    b = binding(rows=rows, probe=probe, apply=lambda *args: activations.append(args))
    b.start('check');row = wait(b);import_checked(b, row);result = wait(b)
    assert result['phase'] == 'conflict' and result['saved']
    assert not result['active'] and not activations


def test_key_missing_and_unapplied_are_distinct():
    class Missing:
        def __init__(self, rows):pass
        def list_applications(self):return [Application('1', '1', 1)]
        def read_key(self, record):raise SchoolModelError('missing', 'key_missing')
        def close(self):pass
    b = binding(client=Missing);b.start('check');row = wait(b)
    assert row['phase'] == 'key_missing' and row['applied'] and not row['has_key']
    Missing.list_applications = lambda self: []
    b.start('check');row = wait(b)
    assert row['phase'] == 'not_applied' and not row['applied'] and not row['has_key']


def test_clear_invalidates_inflight_check_and_old_import():
    entered = threading.Event();release = threading.Event()
    class Slow:
        def __init__(self, rows):pass
        def list_applications(self):entered.set();release.wait(2);return [Application('1', '1', 1)]
        def read_key(self, record):return KEY
        def close(self):pass
    writes = [];b = binding(client=Slow, saver=writes.append)
    b.start('check');assert entered.wait(1);b.reset();release.set();time.sleep(.03)
    assert b.status()['phase'] == 'idle' and not writes
    with pytest.raises(SchoolModelError):b.start('import', account_revision_value='x', settings_revision=0)


def test_newest_record_without_key_falls_back_to_approved_record():
    class Client:
        def __init__(self, rows):pass
        def list_applications(self):return [Application('2', '2', 2), Application('1', '1', 1)]
        def read_key(self, record):
            if record.instance_id == '2':raise SchoolModelError('missing', 'key_missing')
            return KEY
        def close(self):pass
    b = binding(client=Client);b.start('check');row = wait(b)
    assert row['selected_instance'] == '1' and row['has_key'] and len(row['records']) == 2


def test_model_probe_uses_only_school_origin_and_real_text_result():
    calls = []
    def handle(request):
        calls.append(request)
        assert str(request.url).startswith(MODEL_BASE + '/')
        assert request.headers['Authorization'] == 'Bearer ' + KEY
        if request.url.path.endswith('/models'):
            return httpx.Response(200, json={'data': [{'id': 'deepseek-chat'}, {'id': 'untrusted model'}]})
        assert json.loads(request.content)['max_tokens'] == 16
        return httpx.Response(200, json={'choices': [{'message': {'content': 'OK'}}]})
    assert probe_model(KEY, 'missing', transport=httpx.MockTransport(handle)) == {
        'models': ['deepseek-chat'], 'model': 'deepseek-chat', 'text_verified': True}
    assert len(calls) == 2


def test_reasoning_probe_retries_truncation_once_and_requires_answer_text():
    requests = []
    def handle(request):
        if request.url.path.endswith('/models'):
            return httpx.Response(200, json={'data': [{'id': 'deepseek-reasoner'}]})
        requests.append(json.loads(request.content))
        if len(requests) == 1:
            return httpx.Response(200, json={'choices': [{'finish_reason': 'length', 'message': {'content': None, 'reasoning_content': KEY}}]})
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': 'OK'}}]})
    result = probe_model(KEY, 'deepseek-reasoner', transport=httpx.MockTransport(handle))
    assert result['text_verified'] and result['model'] == 'deepseek-reasoner'
    assert [row['max_tokens'] for row in requests] == [512, 1024]
    assert all(row['model'] == 'deepseek-reasoner' for row in requests)
    assert KEY not in json.dumps(result)


@pytest.mark.parametrize('finish', ['stop', 'length'])
def test_reasoning_only_or_whitespace_is_never_verified(finish):
    attempts = []
    def handle(request):
        if request.url.path.endswith('/models'):
            return httpx.Response(200, json={'data': [{'id': 'deepseek-reasoner'}]})
        attempts.append(request)
        return httpx.Response(200, json={'choices': [{'finish_reason': finish, 'message': {'content': '  ', 'reasoning_content': KEY}}]})
    with pytest.raises(SchoolModelError) as failure:
        probe_model(KEY, 'deepseek-reasoner', transport=httpx.MockTransport(handle))
    assert failure.value.phase == 'saved_unverified' and KEY not in str(failure.value)
    assert len(attempts) == (2 if finish == 'length' else 1)


def test_private_cookie_reply_never_enters_state_or_generic_rpc(tmp_path):
    from sjtu_learning_assistant.campus_web import CampusWebService
    generic_ready = threading.Event();generic_result = {}
    class ReplyStream(io.StringIO):
        def __iter__(self):
            yield self.readline()
            # 私有回执到达后、EOF 前，通用请求仍不得取得或完成私有数据。
            assert not generic_ready.is_set()
            assert generic_result == {}
    class Process:
        returncode = None
        def __init__(self):
            self.stdout = ReplyStream(json.dumps({'type': 'school_model_cookies', 'request_id': 'private', 'cookies': ROWS}) + '\n')
        def poll(self):return None
    process = Process();ready = threading.Event();result = {}
    b = CampusWebService(tmp_path, supported=True);b.processes['default'] = process
    b.private_cookie_requests['private'] = (process, ready, result)
    b.pending['private'] = (process, generic_ready, generic_result)
    b._read_events('default', process)
    assert ready.is_set() and result['cookies'] == ROWS
    # EOF 应及时释放通用请求，但只能交付固定失败回执。
    assert generic_ready.is_set()
    assert generic_result == {'result': {
        'status': 'invalid_response', 'site': 'canvas', 'category': 'execution',
        'error': '应用内校园网页已关闭或加载失败，请重新打开官方页面。'}}
    assert 'synthetic-identity' not in json.dumps(generic_result)
    assert 'synthetic-identity' not in json.dumps(b.status())


def test_desktop_only_fixed_actions_no_arbitrary_url_or_script():
    from desktop_app import DesktopBridge
    from sjtu_learning_assistant.dashboard_service import DashboardError
    bridge = DesktopBridge.__new__(DesktopBridge)
    for operation, payload in [('check', {'url': 'https://evil.example'}),
                               ('import', {'api_key': KEY}), ('status', {'script': 'test'})]:
        with pytest.raises(DashboardError):bridge._school_model_api(operation, payload)


def dashboard(tmp_path):
    from types import SimpleNamespace
    from sjtu_learning_assistant.dashboard_service import DashboardService
    from sjtu_learning_assistant.local_settings import SettingsStore
    store = SettingsStore(tmp_path / 'settings.json')
    store.update({'ai_key_saved': True, 'ai_enabled': False})
    keys = ['synthetic-existing-model-key']
    def save(key):keys[0] = key
    service = DashboardService(SimpleNamespace(), archive_root=tmp_path / 'archive', settings_store=store,
                               ai_key_loader=lambda: keys[0], ai_key_saver=save, ai_key_saved_checker=lambda: True)
    return service, store, keys


def test_apply_preserves_existing_business_and_enablement(tmp_path):
    service, store, keys = dashboard(tmp_path)
    before = store.load().to_dict();config = service.school_model_configuration()
    assert service.apply_school_model_key(KEY, 'qwen', config)
    after = store.load().to_dict()
    assert keys == [KEY]
    assert after['ai_model'] == 'qwen' and after['ai_enabled'] is False
    assert {k: v for k, v in before.items() if k != 'ai_model'} == {k: v for k, v in after.items() if k != 'ai_model'}
    assert service._config_revision('ai') == 1


def test_apply_settings_failure_restores_existing_key_and_settings(tmp_path, monkeypatch):
    service, store, keys = dashboard(tmp_path)
    before = store.load();update = store.update;calls = []
    def fail_once(payload):
        calls.append(payload)
        if len(calls) == 1:raise OSError('synthetic-save-failure')
        return update(payload)
    monkeypatch.setattr(store, 'update', fail_once)
    with pytest.raises(SchoolModelError):service.apply_school_model_key(KEY, 'qwen', service.school_model_configuration())
    assert keys == ['synthetic-existing-model-key'] and store.load() == before


def test_apply_wrong_provider_or_revision_keeps_current_key(tmp_path):
    service, store, keys = dashboard(tmp_path)
    stale = service.school_model_configuration()
    service.update_settings({'ai_base_url': 'https://other.example/v1'})
    with pytest.raises(SchoolModelError):service.apply_school_model_key(KEY, 'qwen', stale)
    assert not service.apply_school_model_key(KEY, 'qwen', service.school_model_configuration())
    assert keys == ['synthetic-existing-model-key']


def test_explicit_school_choice_switches_provider_only_after_successful_probe():
    calls = []
    config = dict(CONFIG, base_url='https://other.example/v1')
    b = binding(config=config, activate=lambda key, model, checkpoint: calls.append((model, checkpoint)) or True)
    b.start('check');row = wait(b)
    assert not calls
    import_checked(b, row, connect_current=True)
    result = wait(b)
    assert result['phase'] == 'connected' and result['active'] and result['text_verified']
    assert calls == [('deepseek-chat', config)]
    b = binding(config=config, activate=lambda *args: calls.append('invalid'),
                probe=lambda *args: (_ for _ in ()).throw(SchoolModelError('no text', 'saved_unverified')))
    b.start('check');row = wait(b);import_checked(b, row, connect_current=True)
    assert wait(b)['phase'] == 'saved_unverified' and len(calls) == 1


def test_explicit_provider_switch_sets_official_url_and_preserves_canvas_and_enablement(tmp_path):
    service, store, keys = dashboard(tmp_path)
    service.update_settings({'ai_base_url': 'https://other.example/v1'})
    before = store.load().to_dict()
    assert service.apply_school_model_key(KEY, 'qwen', service.school_model_configuration(), switch_provider=True)
    after = store.load().to_dict()
    assert after['ai_base_url'] == MODEL_BASE and after['ai_model'] == 'qwen' and keys == [KEY]
    assert {k:v for k,v in before.items() if k not in {'ai_base_url','ai_model'}} == {k:v for k,v in after.items() if k not in {'ai_base_url','ai_model'}}


def test_failed_provider_switch_restores_original_url_model_and_key(tmp_path, monkeypatch):
    service, store, keys = dashboard(tmp_path)
    service.update_settings({'ai_base_url': 'https://other.example/v1'})
    before = store.load();update = store.update;calls = []
    def fail_once(payload):
        calls.append(payload)
        if len(calls) == 1:raise OSError('synthetic-failure')
        return update(payload)
    monkeypatch.setattr(store, 'update', fail_once)
    with pytest.raises(SchoolModelError):service.apply_school_model_key(KEY, 'qwen', service.school_model_configuration(), switch_provider=True)
    assert store.load() == before and keys == ['synthetic-existing-model-key']
