"""独立冻结 hook 的原异常、导入时点、固定帧及输出边界；不代替 Windows 实测。"""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

from scripts import diagnose_windows_normal_startup as diagnostic

HOOK = Path(__file__).resolve().parents[1] / 'packaging/runtime_hooks/windows_callback_diagnostic.py'
spec = importlib.util.spec_from_file_location('windows_callback_hook_subject', HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)


def read(root):
    return [json.loads(line) for line in (root / hook.FILENAME).read_bytes().splitlines()]


def test_callback_return_and_arguments_preserved_with_enter_returned_evidence(tmp_path):
    calls, result = [], object()
    def original(*args, **kwargs):
        calls.append((args, kwargs))
        return result
    wrapped = hook.wrap_callback(original, 'winforms.on_close', hook.Recorder(tmp_path, pid=42))
    assert wrapped(1, key='private-secret') is result and calls == [((1,), dict(key='private-secret'))]
    rows = read(tmp_path)
    assert [row['event'] for row in rows] == ['enter', 'returned']
    assert all(diagnostic.valid_callback_record(row) for row in rows)
    assert 'private-secret' not in json.dumps(rows)


@pytest.mark.parametrize('error', [ValueError('private-secret'), RuntimeError('private-secret'), SystemExit('private-secret')])
def test_original_exception_identity_and_fixed_python_callback_frame_preserved(tmp_path, error):
    namespace = dict(error=error)
    exec(compile('def on_close():\n    raise error\n', r'C:\private-account\winforms.py', 'exec'), namespace)
    wrapped = hook.wrap_callback(namespace['on_close'], 'winforms.on_close', hook.Recorder(tmp_path, pid=42))
    with pytest.raises(type(error)) as caught:
        wrapped()
    assert caught.value is error
    rows = read(tmp_path)
    assert [row['event'] for row in rows] == ['enter', 'exception']
    assert rows[-1]['frames'][-1] == dict(file='winforms.py', method='on_close', line=2)
    assert rows[-1]['error_type'] == type(error).__module__ + '.' + type(error).__name__
    assert all(diagnostic.valid_callback_record(row) for row in rows)
    assert all(text not in json.dumps(rows) for text in ('private-secret', 'private-account', 'C:'))


def test_unknown_exception_and_private_python_frame_are_only_counted(tmp_path):
    class PrivateSecretException(Exception):
        pass
    namespace = dict(error=PrivateSecretException('private-secret'))
    exec(compile('def private_method():\n    raise error\n', '/private/secret.py', 'exec'), namespace)
    wrapped = hook.wrap_callback(namespace['private_method'], 'winforms.hide', hook.Recorder(tmp_path, pid=42))
    with pytest.raises(PrivateSecretException):
        wrapped()
    row = read(tmp_path)[-1]
    assert row['error_type'] == 'unknown' and row['unknown_error_type'] and row['unknown_frames'] >= 1
    assert diagnostic.valid_callback_record(row)
    assert all(text not in json.dumps(row) for text in ('PrivateSecretException', 'private_method', 'secret.py', 'private-secret'))


@pytest.mark.parametrize('fails', [False, True])
def test_recorder_failure_does_not_replace_callback_return_or_exception(fails):
    def fail(*_args):
        raise OSError('private-recorder-failure')
    error, result = RuntimeError('original-secret'), object()
    def original():
        if fails:
            raise error
        return result
    wrapped = hook.wrap_callback(original, 'winforms.on_close', SimpleNamespace(record=fail))
    if fails:
        with pytest.raises(RuntimeError) as caught:
            wrapped()
        assert caught.value is error
    else:
        assert wrapped() is result


def test_import_loader_wraps_after_real_module_execution_before_event_subscription(tmp_path):
    subscribed = []
    class OriginalLoader:
        def exec_module(self, module):
            class BrowserForm:
                def __init__(self):
                    subscribed.append(self.on_close)
                def on_close(self):
                    return 'closed'
                def on_closing(self):
                    return 'closing'
                def hide(self):
                    return 'hidden'
            module.BrowserView = SimpleNamespace(BrowserForm=BrowserForm)
    module = SimpleNamespace(__name__='webview.platforms.winforms')
    hook._CallbackLoader(OriginalLoader(), hook.Recorder(tmp_path, pid=42)).exec_module(module)
    window = module.BrowserView.BrowserForm()
    assert subscribed[0].__func__._sjtu_callback_diagnostic and subscribed[0]() == 'closed'
    rows = read(tmp_path)
    assert rows[0]['event'] == 'module_wrapped' and [row['event'] for row in rows[1:]] == ['enter', 'returned']
    assert all(diagnostic.valid_callback_record(row) for row in rows)


def test_real_import_error_is_preserved_and_unrelated_imports_are_ignored(tmp_path):
    error = ImportError('private-original-import')
    class Loader:
        def exec_module(self, module):
            raise error
    with pytest.raises(ImportError) as caught:
        hook._CallbackLoader(Loader(), hook.Recorder(tmp_path)).exec_module(object())
    assert caught.value is error
    finder = hook.CallbackFinder(hook.Recorder(tmp_path))
    assert finder.find_spec('private.unrelated.module') is None
    assert not (tmp_path / hook.FILENAME).exists()


def test_finder_preserves_normal_import_loader_without_eager_vendor_import(tmp_path, monkeypatch):
    calls = []
    loader = object()
    existing_spec = SimpleNamespace(loader=loader)
    class Finder:
        def find_spec(self, name, path, target):
            calls.append((name, path, target))
            return existing_spec
    finder = hook.CallbackFinder(hook.Recorder(tmp_path))
    monkeypatch.setattr(sys, 'meta_path', [finder, Finder()])
    result = finder.find_spec('webview.platforms.winforms', ['normal-path'], None)
    assert result is existing_spec and result.loader.loader is loader
    assert calls == [('webview.platforms.winforms', ['normal-path'], None)]
    assert not (tmp_path / hook.FILENAME).exists()


def test_record_budget_and_symlink_do_not_touch_other_files(tmp_path):
    recorder = hook.Recorder(tmp_path, pid=42)
    for _ in range(100):
        recorder.record('winforms.hide', 'enter')
    rows = read(tmp_path)
    assert len(rows) == hook.MAX_RECORDS and (tmp_path / hook.FILENAME).stat().st_size <= hook.MAX_BYTES
    assert [row['sequence'] for row in rows] == list(range(69, 101))
    assert all(row['omitted_before'] == 68 and diagnostic.valid_callback_record(row) for row in rows)
    collected = diagnostic.read_callback_records(tmp_path, 42)
    assert collected['omitted_records'] == 92 and [row['sequence'] for row in collected['records']] == list(range(93, 101))
    (tmp_path / hook.FILENAME).unlink()
    sentinel = tmp_path / 'preserved'
    sentinel.write_bytes(b'preserve')
    try:
        (tmp_path / hook.FILENAME).symlink_to(sentinel)
    except OSError:
        pytest.skip('当前平台不允许创建符号链接')
    hook.Recorder(tmp_path, pid=42).record('winforms.hide', 'enter')
    assert sentinel.read_bytes() == b'preserve'


def test_callback_collection_filters_pid_and_rejects_raw_fields(tmp_path):
    recorder = hook.Recorder(tmp_path, pid=42)
    recorder.record('winforms', 'module_wrapped')
    hook.Recorder(tmp_path, pid=43).record('winforms.hide', 'enter')
    with (tmp_path / hook.FILENAME).open('ab') as stream:
        stream.write(b'{"raw_message":"private-secret"}\ninvalid-json\n')
    value = diagnostic.read_callback_records(tmp_path, 42)
    assert value['collection_status'] == 'partial' and value['records_examined'] == 4
    assert value['mismatched_pid_records'] == 1 and value['invalid_records'] == 2
    assert value['instrumented_records_present'] and len(value['records']) == 1
    assert 'private-secret' not in json.dumps(value)
    trace = diagnostic.Trace()
    trace.record('clean', 1, 'callback_diagnostic', value)
    assert diagnostic.valid_event(trace.events[0])


def test_callback_collection_retains_latest_bounded_records_and_handles_missing_pid(tmp_path):
    recorder = hook.Recorder(tmp_path, pid=42)
    for _ in range(32):
        recorder.record('winforms.hide', 'enter')
    value = diagnostic.read_callback_records(tmp_path, 42)
    assert value['records_examined'] == 32 and value['omitted_records'] == 24
    assert value['collection_status'] == 'partial' and [row['sequence'] for row in value['records']] == list(range(25, 33))
    assert diagnostic.read_callback_records(tmp_path, None)['collection_status'] == 'unavailable'


@pytest.mark.parametrize('field,value', [('message', 'private-secret'), ('error_type', 'Private.SecretException'),
    ('unknown_error_type', 'true'), ('pid', True), ('release_proof', True), ('instrumented', False),
    ('callback', 'private-method'), ('schema_version', True), ('unknown_frames', 65)])
def test_reader_schema_rejects_unapproved_values_and_extra_fields(tmp_path, field, value):
    error = RuntimeError('private-secret')
    wrapped = hook.wrap_callback(lambda: (_ for _ in ()).throw(error), 'winforms.on_close', hook.Recorder(tmp_path, pid=42))
    with pytest.raises(RuntimeError):
        wrapped()
    row = read(tmp_path)[-1]
    assert diagnostic.valid_callback_record(row)
    row[field] = value
    assert not diagnostic.valid_callback_record(row)


def test_canonical_spec_has_no_callback_hook_and_diagnostic_copy_only_appends_runtime_hook():
    root = HOOK.parents[2]
    original = (root / 'packaging/windows.spec').read_bytes()
    marker = b'runtime_hooks=['
    assert original.count(marker) == 1 and b'windows_callback_diagnostic' not in original
    addition = repr(HOOK.as_posix()).encode() + b','
    temporary = original.replace(marker, marker + addition, 1)
    assert temporary.replace(marker + addition, marker, 1) == original
    assert b'ROOT = Path(SPECPATH).parent' in temporary


def exit_code():
    namespace = {}
    exec(compile('def create_window():\n    thread.Join()\n    return None\n',
                 'webview/platforms/winforms.py', 'exec'), namespace)
    return namespace['create_window'].__code__


def test_exit_trace_records_only_confirmed_call_lines_after_close_and_no_values(tmp_path):
    monitor = hook.ExitMonitor(hook.Recorder(tmp_path, pid=42))
    frame = SimpleNamespace(f_code=exit_code(), f_lineno=2)
    monitor.trace(frame, 'line', None)
    assert not (tmp_path / hook.FILENAME).exists()
    monitor.after = True
    monitor.trace(frame, 'line', None)
    monitor.trace(frame, 'line', None)
    frame.f_lineno = 3
    monitor.trace(frame, 'line', None)
    monitor.trace(frame, 'return', 'private-return-value')
    rows = read(tmp_path)
    assert len(rows) == 2 and [row['phase'] for row in rows] == ['before_call', 'returned']
    assert rows[0]['frames'] == [dict(file='winforms.py', method='create_window', line=2)]
    assert all(diagnostic.valid_callback_record(row) for row in rows)
    assert 'private-return-value' not in json.dumps(rows)


def test_exit_snapshot_has_only_fixed_frames_and_no_thread_names(tmp_path, monkeypatch):
    monitor = hook.ExitMonitor(hook.Recorder(tmp_path, pid=42))
    approved = SimpleNamespace(f_code=exit_code(), f_lineno=2, f_back=None)
    private = SimpleNamespace(f_code=SimpleNamespace(co_filename='/private/secret.py', co_qualname='private_method'),
                              f_lineno=9, f_back=approved)
    monkeypatch.setattr(sys, '_current_frames', lambda: {1234: private})
    monitor.snapshot()
    row = read(tmp_path)[0]
    assert row['threads'] == [dict(kind='other', frames=[dict(file='winforms.py', method='create_window', line=2)])]
    assert diagnostic.valid_callback_record(row) and 'private' not in json.dumps(row) and '1234' not in json.dumps(row)


def test_exit_arm_uses_all_thread_trace_without_observer_thread_and_forwards_exception_handler(tmp_path, monkeypatch):
    forwarded, installed = [], []
    monkeypatch.setattr(sys, 'gettrace', lambda: None)
    monkeypatch.setattr(hook.threading, 'gettrace', lambda: None)
    monkeypatch.setattr(sys, '_current_frames', lambda: {})
    monkeypatch.setattr(hook.threading, 'settrace_all_threads', lambda trace: installed.append(trace), raising=False)
    monkeypatch.setattr(hook.threading, 'excepthook', lambda args: forwarded.append(args))
    monitor = hook.ExitMonitor(hook.Recorder(tmp_path, pid=42))
    monitor.arm()
    monitor.arm()
    assert installed == [monitor.trace] and monitor.active
    args = SimpleNamespace(exc_value=RuntimeError('private-exception'))
    hook.threading.excepthook(args)
    assert forwarded == [args]
    monitor.completed_close()
    rows = read(tmp_path)
    assert sum(row['event'] == 'snapshot' for row in rows) == 2
    assert all(diagnostic.valid_callback_record(row) for row in rows)
    assert 'private-exception' not in json.dumps(rows)


def test_existing_trace_is_preserved_and_not_replaced(tmp_path, monkeypatch):
    existing, installed = object(), []
    monkeypatch.setattr(sys, 'gettrace', lambda: existing)
    monkeypatch.setattr(hook.threading, 'gettrace', lambda: None)
    monkeypatch.setattr(sys, '_current_frames', lambda: {})
    monkeypatch.setattr(hook.threading, 'settrace_all_threads', lambda trace: installed.append(trace), raising=False)
    monkeypatch.setattr(hook.threading, 'excepthook', lambda args: None)
    monitor = hook.ExitMonitor(hook.Recorder(tmp_path, pid=42))
    monitor.arm()
    assert installed == [] and not monitor.active and monitor.existing_trace_preserved
    assert diagnostic.valid_callback_record(read(tmp_path)[0])


def test_context_keeps_two_snapshots_and_nonmain_positions_while_full_evidence_keeps_32(tmp_path):
    rows = []
    for seq in range(1, 33):
        row = dict(schema_version=1, check='windows_python_callback_diagnostic', release_proof=False,
                   instrumented=True, pid=42, sequence=seq, omitted_before=0)
        if seq <= 2:
            row.update(callback='exit.snapshot', event='snapshot', threads=[], omitted_threads=0,
                       trace_active=True, existing_trace_preserved=False)
        else:
            row.update(callback='exit.trace', event='position', phase='before_call',
                       thread_kind='other' if seq <= 8 else 'main',
                       frames=[dict(file='util.py' if seq <= 8 else 'desktop_app.py',
                                    method='_call' if seq <= 8 else 'run_desktop_app', line=253)])
        rows.append(row)
    (tmp_path / hook.FILENAME).write_bytes(b''.join(json.dumps(row).encode() + b'\n' for row in rows))
    context = diagnostic.read_callback_records(tmp_path, 42)
    full = diagnostic.read_callback_records(tmp_path, 42, full=True)
    assert [row['sequence'] for row in context['records']] == list(range(1, 9))
    assert context['omitted_records'] == 24 and len(full['records']) == 32 and full['omitted_records'] == 0
    folder = tmp_path / 'independent'
    diagnostic.Trace(folder).callback_evidence('clean', 1, full)
    evidence = json.loads((folder / 'windows-python-callback-evidence-clean-1.json').read_bytes())
    assert diagnostic.valid_callback_evidence(evidence, 'clean', 1) and len(evidence['data']['records']) == 32
    assert (folder / 'windows-python-callback-evidence-clean-1.json').stat().st_size <= 65536


def test_supervisor_preserves_validated_independent_evidence_before_private_directory_cleanup(tmp_path):
    recorder = hook.Recorder(tmp_path, pid=42)
    recorder.record('winforms.on_close', 'returned')
    value = diagnostic.read_callback_records(tmp_path, 42, full=True)
    folder = tmp_path / 'preserved'
    def supervisor(command, _normal_output):
        private = Path(command[command.index('--callback-directory') + 1])
        diagnostic.Trace(private).callback_evidence('clean', 1, value)
        return diagnostic.normal.failure_report('close', 'normal_close_failed')
    result = diagnostic.supervise(tmp_path / 'bundle', supervisor=supervisor, callback_directory=folder)
    assert not result['ok']
    evidence = json.loads((folder / 'windows-python-callback-evidence-clean-1.json').read_bytes())
    assert diagnostic.valid_callback_evidence(evidence, 'clean', 1) and evidence['data']['records'] == value['records']


def test_duplicate_sequences_are_rejected_instead_of_exceeding_context_budget(tmp_path):
    recorder = hook.Recorder(tmp_path, pid=42)
    recorder.record('winforms.on_close', 'returned')
    value = (tmp_path / hook.FILENAME).read_bytes()
    (tmp_path / hook.FILENAME).write_bytes(value * 32)
    result = diagnostic.read_callback_records(tmp_path, 42)
    assert len(result['records']) == 1 and result['invalid_records'] == 31
