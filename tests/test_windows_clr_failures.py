"""事件采集的精确归属、字节预算和净化契约；模拟不代表原生事件证据。"""
from datetime import datetime, timezone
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
    assert 'SJTU_WINDOWS_JOB_STARTED_UTC=' in text


def test_hard_deadline_writes_no_false_absence_or_handle_release_claim(tmp_path, monkeypatch):
    exits = []
    monkeypatch.setattr(collector.os, '_exit', lambda code: exits.append(code))
    output = tmp_path / 'timeout.json'
    collector.hard_timeout(output)
    value = json.loads(output.read_bytes())
    assert exits == [0] and value['error_type'] == 'TimeoutError'
    assert not value['native_fault_absence_proven'] and not value['event_handles_closed']
    assert not value['query_completed'] and value['hard_budget_seconds'] == 10
