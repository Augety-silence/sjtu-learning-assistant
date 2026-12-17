"""事件采集的精确归属、字节预算和净化契约；模拟不代表原生事件证据。"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import ctypes

import pytest

from scripts import collect_windows_clr_failures as collector

SINCE = datetime(2026, 12, 18, 0, 0, tzinfo=timezone.utc)


def event(*, provider='.NET Runtime', event_id=1026, application='SJTU Learning Assistant.exe', pid='42',
          stamp='2026-12-18T00:00:01.000Z'):
    if provider == 'Application Error':
        data = f'<Data Name="AppName">{application}</Data><Data Name="ProcessId">{pid}</Data><Data Name="ExceptionCode">e0434352</Data>'
    else:
        data = f'''<Data>Application: {application}
Exception Info: System.InvalidOperationException
HRESULT: 0x8007139F
 at Microsoft.Web.WebView2.WinForms.WebView2.Dispose(Boolean disposing) in C:\\private-account\\secret
 at Untrusted.PrivateLearningMethod.Run(api-key-secret)
 File "/private-account/webview/platforms/winforms.py", line 293, in on_close
password=private-account-secret
</Data>'''
    return f'''<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event"><System>
<Provider Name="{provider}"/><EventID>{event_id}</EventID><TimeCreated SystemTime="{stamp}"/>
<Execution ProcessID="{pid}"/></System><EventData>{data}</EventData></Event>'''


def test_exact_app_event_keeps_only_allowed_methods_exception_and_pid_relationship():
    value = collector.parse_event(event(), SINCE, {'normal': {42}})
    assert value['pid_matches_current_startup'] and value['startup_kinds'] == ['normal']
    assert value['exception_types'] == ['System.InvalidOperationException'] and value['hresults'] == [0x8007139F]
    assert value['frames'] == [dict(module='WebView2.WinForms', method='Dispose'),
                               dict(module='pywebview.winforms', method='on_close')]
    assert value['unrecognized_frames'] == 1 and value['elapsed_ms'] == 1000
    assert all(text not in json.dumps(value) for text in ('private-account', 'api-key', 'password', 'disposing', 'Learning'))


@pytest.mark.parametrize('kwargs', [dict(application='Other.exe'), dict(application='Other SJTU Learning Assistant.exe'),
    dict(application='SJTU Learning Assistant.exe extra'), dict(provider='OtherProvider'), dict(event_id=1000),
    dict(stamp='2026-12-17T23:59:59Z')])
def test_wrong_app_provider_id_or_job_time_is_excluded(kwargs):
    assert collector.parse_event(event(**kwargs), SINCE, {}) is None


def test_application_error_uses_faulting_process_id_and_preserves_unknown_pid_as_unknown():
    value = collector.parse_event(event(provider='Application Error', event_id=1000, pid='0x2a'), SINCE, {'medium': {42}})
    assert value['pid_matches_current_startup'] and value['hresults'] == [0xE0434352]
    unknown = collector.parse_event(event(pid='0'), SINCE, {'normal': {42}})
    assert not unknown['pid_present'] and not unknown['pid_matches_current_startup']


class Reader:
    def __init__(self, values):
        self.values, self.closed, self.timeouts = iter(values), False, []
    def next(self, timeout):
        self.timeouts.append(timeout)
        return next(self.values, None)
    def close(self): self.closed = True


def test_no_event_does_not_prove_no_native_failure_and_query_handle_is_closed():
    reader = Reader([])
    result = collector.collect(SINCE, {}, reader_factory=lambda _since: reader)
    assert result['query_completed'] and result['collection_status'] == 'completed' and reader.closed
    assert not result['matching_events_found'] and result['native_fault_absence_proven'] is False
    assert all(0 < value <= 250 for value in reader.timeouts)


def test_record_cap_and_invalid_xml_produce_bounded_safe_partial_result():
    reader = Reader(['<bad'] + [event()] * 100)
    result = collector.collect(SINCE, {}, reader_factory=lambda _since: reader)
    assert result['records_examined'] == collector.MAX_EVENTS and result['invalid_records'] == 1
    assert result['collection_status'] == 'partial' and not result['query_completed'] and reader.closed
    assert len(json.dumps(result).encode()) <= collector.MAX_OUTPUT_BYTES
    assert 'private-account' not in json.dumps(result)


def test_query_failure_keeps_fixed_error_and_no_original_message():
    def fail(_since): raise OSError(5, 'private-account-secret')
    result = collector.collect(SINCE, {}, reader_factory=fail)
    assert result['collection_status'] == 'unavailable' and result['error_type'] == 'OSError' and result['winerror'] == 5
    assert not result['query_completed'] and 'private-account' not in json.dumps(result)


@pytest.mark.parametrize('large', [False, True])
def test_native_reader_releases_event_and_query_handles_even_when_render_fails(monkeypatch, large):
    closed, errors, calls = [], [0], [0]
    xml = event()
    def next_event(_query, size, handles, timeout, _flags, count):
        assert size == 1 and 0 < timeout <= 250
        calls[0] += 1
        if calls[0] > 1:
            errors[0] = 259
            return False
        handles[0], count._obj.value = 80, 1
        return True
    def render(_context, handle, flags, size, buffer, used, _props):
        assert handle == 80 and flags == 1
        if buffer is None:
            used._obj.value = collector.MAX_XML_BYTES + 1 if large else (len(xml) + 1) * ctypes.sizeof(ctypes.c_wchar)
            errors[0] = 122
            return False
        buffer.value = xml
        return True
    api = SimpleNamespace(EvtQuery=lambda *_args: 90, EvtNext=next_event, EvtRender=render,
                          EvtClose=lambda handle: closed.append(handle) or True)
    monkeypatch.setattr(collector.ctypes, 'WinDLL', lambda *_args, **_kwargs: api, raising=False)
    monkeypatch.setattr(collector.ctypes, 'get_last_error', lambda: errors[0], raising=False)
    value = collector.collect(SINCE, {})
    assert closed == [80, 90] and value['event_handles_closed']
    assert value['query_completed'] == (not large)
    if large: assert value['error_type'] == 'ValueError'


def test_normal_and_medium_startup_cross_check_only_known_pid_fields(tmp_path):
    normal = tmp_path / 'normal.json'
    normal.write_text(json.dumps(dict(check='windows_normal_startup', cases={'clean': dict(executable_pid=42,
        close_process_exit_code=0xE0434352, raw_exception='private-account')})))
    medium = tmp_path / 'medium.json'
    medium.write_text(json.dumps(dict(check='windows_medium_experiment', exe_tokens=[dict(pid=43)],
        native_proof=dict(check='windows_normal_startup', cases={}))))
    reader = Reader([event()])
    result = collector.collect(SINCE, {'normal': normal, 'medium': medium}, reader_factory=lambda _since: reader)
    assert result['known_pid_count'] == 2 and result['startup_clr_failure_found']
    assert result['events'][0]['startup_kinds'] == ['normal']
    assert 'private-account' not in json.dumps(result)


def test_release_collection_is_always_read_only_and_keeps_native_gates():
    text = (Path(__file__).resolve().parents[1] / '.github/workflows/release.yml').read_text()
    start = text.index('- name: Collect bounded exact-app CLR failures')
    assert 'if: always()' in text[start:text.index('- name:', start + 8)]
    assert 'build/windows-clr-failures.json' in text[text.index('- name: Preserve isolated Windows'):]
    assert 'scripts/verify_windows_medium_startup.py --bundle' in text
    # 作业的 GITHUB_ENV 不共享：必须在 windows-release 自己初始化，而非前置作业。
    release = text[text.index('\n  windows-release:'):text.index('\n  macos-release:')]
    assert release.index('SJTU_WINDOWS_JOB_STARTED_UTC=') < release.index('actions/checkout@')
    assert release.index('SJTU_WINDOWS_JOB_STARTED_UTC=') < release.index('Build self-contained Windows')
    assert '--since "$env:SJTU_WINDOWS_JOB_STARTED_UTC"' in release


def test_hard_deadline_writes_no_false_absence_or_handle_release_claim(tmp_path, monkeypatch):
    exits = []
    monkeypatch.setattr(collector.os, '_exit', lambda code: exits.append(code))
    output = tmp_path / 'timeout.json'
    collector.hard_timeout(output)
    value = json.loads(output.read_bytes())
    assert exits == [0] and value['error_type'] == 'TimeoutError'
    assert not value['native_fault_absence_proven'] and not value['event_handles_closed']
    assert not value['query_completed'] and value['hard_budget_seconds'] == 10


@pytest.mark.parametrize('value, platform, reason, present, valid, supported', [
    ('', 'win32', 'missing_job_start', False, False, True),
    (None, 'win32', 'missing_job_start', False, False, True),
    ('private-account-invalid', 'win32', 'invalid_job_start', True, False, True),
    ('2026-12-18T01:00:01Z', 'win32', 'job_start_in_future', True, True, True),
    ('2026-12-17T22:59:59Z', 'win32', 'job_start_too_old', True, True, True),
    ('2026-12-18T00:00:00Z', 'darwin', 'unsupported_platform', True, True, False),
])
def test_invalid_context_has_fixed_reason_and_boolean_evidence(value, platform, reason, present, valid, supported):
    with pytest.raises(collector.ContextError) as caught:
        collector.validate_context(value, now=SINCE + timedelta(hours=1), platform=platform)
    assert caught.value.reason == reason
    assert caught.value.flags == dict(job_start_present=present, job_start_valid=valid,
                                     platform_supported=supported, job_window_valid=False)
    assert 'private-account' not in str(caught.value)


@pytest.mark.parametrize('age', [0, 1, 2 * 3600])
def test_valid_job_window_includes_exact_boundaries(age):
    since, flags = collector.validate_context('2026-12-18T00:00:00Z',
                                             now=SINCE + timedelta(seconds=age), platform='win32')
    assert since == SINCE and all(flags.values())


def test_missing_context_skips_event_reader_but_retains_known_clr_failure(tmp_path, monkeypatch, capsys):
    normal = tmp_path / 'normal.json'
    normal.write_bytes(json.dumps(dict(check='windows_normal_startup', cases={'clean': dict(
        executable_pid=42, close_process_exit_code=0xE0434352, raw_exception='private-account')})).encode('utf-8'))
    monkeypatch.setattr(collector, 'collect', lambda *_args: pytest.fail('invalid context must not query EventLog'))
    monkeypatch.setattr(collector.sys, 'platform', 'win32')
    output = tmp_path / 'nested/report.json'
    assert collector.main(['--since', '', '--normal-report', str(normal), '--output', str(output)]) == 0
    value = json.loads(output.read_bytes())
    assert value['failure_reason'] == 'missing_job_start' and value['error_type'] == 'ContextError'
    assert not value['job_start_present'] and not value['job_start_valid']
    assert value['known_pid_count'] == 1 and value['startup_clr_failure_found']
    assert value['collection_status'] == 'unavailable' and not value['query_completed']
    assert not value['release_proof'] and not value['native_fault_absence_proven']
    assert 'private-account' not in json.dumps(value) + capsys.readouterr().out


@pytest.mark.parametrize('error, kind', [(OSError('private-account-secret'), 'OSError'),
    (ValueError('private-account-secret'), 'ValueError'), (RuntimeError('private-account-secret'), 'Exception')])
def test_unexpected_collection_failure_is_distinct_from_context_and_remains_safe(tmp_path, monkeypatch, capsys, error, kind):
    monkeypatch.setattr(collector, 'validate_context', lambda _value: (SINCE, {}))
    def fail(*_args):
        raise error
    monkeypatch.setattr(collector, 'collect', fail)
    output = tmp_path / 'report.json'
    assert collector.main(['--since', '2026-12-18T00:00:00Z', '--output', str(output)]) == 0
    value = json.loads(output.read_bytes())
    assert value['failure_reason'] == 'collection_failed' and value['error_type'] == kind
    assert value['collection_status'] == 'unavailable' and not value['query_completed']
    assert 'private-account' not in json.dumps(value) + capsys.readouterr().out
    assert 'unsupported_context' not in json.dumps(value)


def test_independent_diagnostic_wrapper_associates_only_known_startup_fields(tmp_path):
    normal = tmp_path / 'normal.json'
    normal.write_bytes(json.dumps(dict(check='windows_normal_startup_diagnostic',
        trace=[dict(pid=99, raw_exception='private-account')], normal_report=dict(
        check='windows_normal_startup', cases={'clean': dict(executable_pid=42,
            close_process_exit_code=0xE0434352), 'corrupt-cache': dict(bootstrap=dict(executable_pid=43))}))).encode('utf-8'))
    reader = Reader([event(pid='42'), event(pid='43'), event(pid='99')])
    result = collector.collect(SINCE, {'normal': normal}, reader_factory=lambda _since: reader)
    assert result['known_pid_count'] == 2 and result['startup_clr_failure_found']
    assert [value['pid_matches_current_startup'] for value in result['events']] == [True, True, False]
    assert 'private-account' not in json.dumps(result)


def test_finalization_whitelist_keeps_only_exact_modules_methods_and_exception_types():
    xml = event().replace('System.InvalidOperationException', 'Python.Runtime.RuntimeShutdownException').replace(
        ' at Untrusted.PrivateLearningMethod.Run(api-key-secret)',
        'Exception Info: Python.Runtime.FinalizationException\n'
        ' at Python.Runtime.Runtime.Shutdown() in private-account\n'
        ' at Python.Runtime.Finalizer.DisposeAll()\n'
        ' at System.GC.WaitForPendingFinalizers()\n'
        ' at System.GC.PrivateSecret()\n'
        ' at Private.GC.WaitForPendingFinalizers()')
    result = collector.parse_event(xml, SINCE, {})
    assert result['exception_types'] == ['Python.Runtime.FinalizationException', 'Python.Runtime.RuntimeShutdownException']
    assert result['frames'][1:4] == [dict(module='Python.Runtime.Runtime', method='Shutdown'),
        dict(module='Python.Runtime.Finalizer', method='DisposeAll'), dict(module='DotNet', method='WaitForPendingFinalizers')]
    assert result['unrecognized_frames'] == 2
    assert 'private-account' not in json.dumps(result) and 'PrivateSecret' not in json.dumps(result)


def test_managed_binding_callback_and_finalizer_classes_are_distinct_without_signature_or_path():
    owners = [('Python.Runtime.MethodBinder', 'Invoke'), ('Python.Runtime.MethodObject', 'Invoke'),
        ('Python.Runtime.MethodBinding', 'tp_call'), ('Python.Runtime.Dispatcher', 'TrueDispatch'),
        ('Python.Runtime.Dispatcher', 'Dispatch'), ('Python.Runtime.Finalizer', 'DisposeAll'),
        ('Python.Runtime.PyObject', 'Finalize'), ('Python.Runtime.Runtime', 'TryCollectingGarbage'),
        ('System.Reflection.RuntimeMethodInfo', 'UnsafeInvokeInternal'), ('System.RuntimeMethodHandle', 'InvokeMethod'),
        ('System.Windows.Forms.Control', 'Hide'), ('System.Windows.Forms.Control', 'SetVisibleCore'),
        ('System.Windows.Forms.Control', 'set_Visible'), ('System.Windows.Forms.Control', 'get_IsDisposed'),
        ('System.Windows.Forms.Control', 'BeginInvoke'), ('System.Windows.Forms.Form', 'OnFormClosed'),
        ('__System.Windows.Forms.FormClosedEventHandlerDispatcher', 'Invoke')]
    text = '\n'.join(' at ' + owner + '.' + method + '(System.Type private-secret) in C:\\private-account\\secret'
                     for owner, method in owners)
    frames, unknown = collector.safe_frames(text)
    assert unknown == 0 and frames == [dict(module=owner, method=method) for owner, method in owners]
    assert all(value not in json.dumps(frames) for value in ('private', 'secret', 'System.Type', 'C:'))


@pytest.mark.parametrize('frame', [
    'Python.Runtime.PrivateSecret.Invoke()', 'Python.Runtime.MethodBinderExtra.Invoke()',
    'Python.Runtime.MethodBinder.PrivateSecret()', 'Python.Runtime.MethodBinder+PrivateSecret.Invoke()',
    'Private.Python.Runtime.MethodBinder.Invoke()', 'System.Reflection.PrivateSecret.Invoke()',
    'System.Reflection.RuntimeMethodInfo.PrivateSecret()',
    '__System.Windows.Forms.FormClosedEventHandlerDispatcherExtra.Invoke()',
    '__System.Func`1[[Private.Secret, PrivateAssembly]]Dispatcher.Invoke()',
])
def test_unknown_class_method_or_generated_delegate_never_inherits_managed_whitelist(frame):
    frames, unknown = collector.safe_frames(' at ' + frame)
    assert frames == [] and unknown == 1


def test_reflection_wrapper_and_inner_null_reference_preserve_only_fixed_exception_names():
    xml = event().replace('Exception Info: System.InvalidOperationException',
        'Exception Info: System.Reflection.TargetInvocationException\n'
        'Exception Info: System.NullReferenceException\n'
        'Exception Info: Private.SecretException').replace(
        ' at Untrusted.PrivateLearningMethod.Run(api-key-secret)',
        ' at Python.Runtime.MethodBinder.Invoke(private-secret)\n'
        ' at Python.Runtime.MethodObject.Invoke(private-secret)\n'
        ' at System.Reflection.RuntimeMethodInfo.Invoke(private-secret)')
    result = collector.parse_event(xml, SINCE, {'normal': {42}})
    assert result['exception_types'] == ['System.NullReferenceException', 'System.Reflection.TargetInvocationException']
    assert result['unrecognized_exception_types'] == 1 and result['pid_matches_current_startup']
    assert result['frames'][1:4] == [dict(module='Python.Runtime.MethodBinder', method='Invoke'),
        dict(module='Python.Runtime.MethodObject', method='Invoke'), dict(module='System.Reflection.RuntimeMethodInfo', method='Invoke')]
    assert all(value not in json.dumps(result) for value in ('Private.SecretException', 'private-secret', 'private-account'))


def test_shutdown_exception_conversion_keeps_only_fixed_types_and_vendor_methods():
    xml = event().replace('Exception Info: System.InvalidOperationException',
        'Exception Info: Python.Runtime.InternalPythonnetException\n'
        'Exception Info: System.ComponentModel.InvalidAsynchronousStateException\n'
        'Exception Info: System.NullReferenceException').replace(
        ' at Untrusted.PrivateLearningMethod.Run(api-key-secret)',
        ' at Python.Runtime.Exceptions.SetError(private-secret)\n'
        ' at Python.Runtime.TypeManager.CreateType(private-secret)\n'
        ' at Python.Runtime.ReflectedClrType.GetOrCreate(private-secret)')
    result = collector.parse_event(xml, SINCE, {'normal': {42}})
    assert result['exception_types'] == ['Python.Runtime.InternalPythonnetException',
        'System.ComponentModel.InvalidAsynchronousStateException', 'System.NullReferenceException']
    assert result['unrecognized_exception_types'] == 0
    assert result['frames'][1:4] == [dict(module='Python.Runtime.Exceptions', method='SetError'),
        dict(module='Python.Runtime.TypeManager', method='CreateType'), dict(module='Python.Runtime.ReflectedClrType', method='GetOrCreate')]
    assert 'private-secret' not in json.dumps(result)


@pytest.mark.parametrize('name,expected', [('System.ComponentModel.InvalidAsynchronousStateException', 'invalid_asynchronous_state'),
    ('System.ComponentModel.InvalidAsynchronousStateExceptionExtra', 'not_observed'), ('Private.SecretType', 'not_observed')])
def test_conversion_marker_recognizes_only_exact_fixed_original_exception_target(name, expected):
    xml = event().replace('password=private-account-secret', 'Failed to create Python type for ' + name + '\nprivate-secret-message')
    result = collector.parse_event(xml, SINCE, {'normal': {42}})
    assert result['managed_conversion_target'] == expected
    assert 'Private.SecretType' not in json.dumps(result) and 'private-secret-message' not in json.dumps(result)


def test_independent_workflow_keeps_native_recipe_collects_always_and_preserves_real_frozen_directory():
    text = (Path(__file__).resolve().parents[1] / '.github/workflows/windows-startup-diagnostic.yml').read_text()
    assert text.index('SJTU_WINDOWS_JOB_STARTED_UTC=') < text.index('actions/checkout@')
    assert "Path('packaging/windows.spec').read_bytes()" in text
    assert 'PyInstaller --noconfirm --clean packaging/windows-callback-diagnostic.spec' in text
    assert 'original.count(marker)==1' in text and 'original.replace(marker' in text
    assert 'packaging/runtime_hooks/windows_callback_diagnostic.py' in text
    assert 'scripts/diagnose_windows_normal_startup.py --bundle "dist/SJTU Learning Assistant"' in text
    start, end = text.index('- name: 只读采集本次冻结进程的 CLR 事件'), text.index('- name: 标明独立冻结诊断范围')
    collect_step = text[start:end]
    assert 'if: always()' in collect_step and 'timeout-minutes: 1' in collect_step
    assert '--since "$env:SJTU_WINDOWS_JOB_STARTED_UTC"' in collect_step
    assert '--normal-report "dist/windows-normal-diagnostic.json"' in collect_step
    assert '--output "dist/windows-clr-failures.json"' in collect_step
    scope = text[end:text.index('- name: 保存独立诊断回执')]
    assert 'if: always()' in scope and 'New-Item -ItemType Directory -Path "dist" -Force' in scope
    assert '"release_proof":false' in scope and '"real_user_account":false' in scope
    assert '"instrumented_diagnostic":true' in scope and 'instrumented_frozen_diagnostic' in scope
    artifact = text[text.index('- name: 保存独立诊断回执'):]
    assert 'if: always()' in artifact
    assert 'dist/SJTU Learning Assistant' in artifact and 'dist/windows-clr-failures.json' in artifact
    assert 'dist/windows-diagnostic-scope.json' in artifact and 'actions/upload-artifact@v4' in artifact
    assert 'dist/windows-python-callback-evidence-*.json' in artifact
