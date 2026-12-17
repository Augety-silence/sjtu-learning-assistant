"""只读采集本次 Windows 作业中精确应用的 CLR 事件；不证明应用无故障。"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET

APPLICATION = 'SJTU Learning Assistant.exe'
NS = {'e': 'http://schemas.microsoft.com/win/2004/08/events/event'}
MAX_EVENTS, MAX_XML_BYTES, MAX_TOTAL_BYTES, MAX_OUTPUT_BYTES = 64, 65536, 512 * 1024, 65536
BUDGET_SECONDS = 8
HARD_BUDGET_SECONDS = 10
PROVIDERS = {'Application Error': 1000, '.NET Runtime': 1026}
EXCEPTIONS = frozenset({'System.InvalidOperationException', 'System.ObjectDisposedException',
    'System.NullReferenceException', 'System.ArgumentException', 'System.AggregateException',
    'System.AccessViolationException', 'System.TypeInitializationException', 'System.NotSupportedException',
    'System.Threading.ThreadAbortException', 'System.Runtime.InteropServices.COMException',
    'Python.Runtime.PythonException', 'Python.Runtime.FinalizationException',
    'Python.Runtime.RuntimeShutdownException', 'System.Reflection.TargetInvocationException',
    'System.Reflection.TargetException', 'System.Reflection.TargetParameterCountException',
    'System.Reflection.AmbiguousMatchException', 'Python.Runtime.InternalPythonnetException',
    'System.ComponentModel.InvalidAsynchronousStateException'})
METHODS = {
    'WebView2.Core': {'EnsureCoreWebView2Async', 'CreateAsync', 'Dispose', 'ExecuteScriptAsync',
        'CallDevToolsProtocolMethodAsync', 'add_CoreWebView2InitializationCompleted'},
    'WebView2.WinForms': {'EnsureCoreWebView2Async', 'OnCoreWebView2InitializationCompleted',
        'Dispose', 'OnHandleCreated', 'OnHandleDestroyed', 'WndProc'},
    'WindowsForms': {'Invoke', 'BeginInvoke', 'MarshaledInvoke', 'InvokeMarshaledCallbacks', 'WndProc',
        'OnFormClosed', 'OnFormClosing', 'WmClose', 'Dispose', 'Run', 'RunMessageLoop', 'Exit', 'Post', 'Send'},
    'DotNet': {'Throw', 'ThrowExceptionForHR', 'Execute', 'InnerInvoke', 'ExecuteWithThreadLocal',
        'FinishContinuations', 'Wait', 'GetResultCore', 'Run', 'RunInternal', 'WaitForPendingFinalizers'},
    'pywebview.winforms': {'on_close', 'on_closing', 'create_window', 'create', '_shutdown'},
    'pywebview.edgechromium': {'on_webview_ready', 'clear_user_data', 'setup_webview2_environment',
                             '_callback', 'evaluate_js'},
}
PREFIXES = (('Microsoft.Web.WebView2.Core.', 'WebView2.Core'),
    ('Microsoft.Web.WebView2.WinForms.', 'WebView2.WinForms'), ('System.Windows.Forms.', 'WindowsForms'),
    ('System.Threading.', 'DotNet'), ('System.Runtime.ExceptionServices.', 'DotNet'),
    ('System.Runtime.InteropServices.', 'DotNet'), ('System.GC.', 'DotNet'))
# 按 pythonnet v3.2.1 的固定 vendor class/method 区分绑定、回调及终结；
# 未知类即使有 Invoke/Shutdown 等同名方法也只计数，不输出原始类名。
EXACT_CLASSES = {
    'Python.Runtime.MethodBinder': {'Invoke', 'Bind'},
    'Python.Runtime.MethodObject': {'Invoke'},
    'Python.Runtime.MethodBinding': {'tp_call'},
    'Python.Runtime.Dispatcher': {'Dispatch', 'TrueDispatch'},
    'Python.Runtime.DelegateManager': {'GetDelegate', 'GetDispatcher', 'BuildDispatcher'},
    'Python.Runtime.Finalizer': {'Collect', 'DisposeAll', 'Shutdown', 'HandleFinalizationException'},
    'Python.Runtime.Runtime': {'Shutdown', 'TryCollectingGarbage', 'Py_Finalize'},
    'Python.Runtime.PyObject': {'Dispose', 'Finalize'},
    'Python.Runtime.PythonEngine': {'Shutdown', 'BeginAllowThreads', 'EndAllowThreads', 'AcquireLock', 'ReleaseLock'},
    'Python.Runtime.PythonException': {'ThrowLastAsClrException'},
    'Python.Runtime.ManagedType': {'GetManagedObject'},
    'Python.Runtime.Loader': {'Shutdown'},
    'Python.Runtime.Exceptions': {'SetError'},
    'Python.Runtime.TypeManager': {'CreateType'},
    'Python.Runtime.ReflectedClrType': {'GetOrCreate'},
    'System.Reflection.RuntimeMethodInfo': {'Invoke', 'UnsafeInvokeInternal'},
    'System.Reflection.MethodBase': {'Invoke'},
    'System.RuntimeMethodHandle': {'InvokeMethod'},
    'System.Windows.Forms.Control': {'Hide', 'SetVisibleCore', 'set_Visible', 'get_Visible', 'get_IsDisposed',
        'get_IsHandleCreated', 'Invoke', 'BeginInvoke', 'MarshaledInvoke', 'InvokeMarshaledCallbacks',
        'Dispose', 'OnHandleDestroyed', 'OnHandleCreated', 'WndProc'},
    'System.Windows.Forms.Form': {'SetVisibleCore', 'OnFormClosed', 'OnFormClosing', 'WmClose', 'Dispose'},
    'System.Windows.Forms.Application': {'Exit', 'ExitInternal', 'Run'},
    '__System.EventHandlerDispatcher': {'Invoke'},
    '__System.Windows.Forms.FormClosedEventHandlerDispatcher': {'Invoke'},
    '__System.Windows.Forms.FormClosingEventHandlerDispatcher': {'Invoke'},
}
METHODS.update(EXACT_CLASSES)


def parse_time(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,7})?Z', value):
        raise ValueError('invalid_time')
    return datetime.fromisoformat(value[:-1] + '+00:00')


def safe_frames(text):
    frames, unknown = [], 0
    for line in text.splitlines()[:2048]:
        module = method = None
        match = re.match(r'^\s*(?:at|在)\s+([A-Za-z0-9_.+`<>]+)\s*\(', line)
        if match:
            name = match[1]
            owner, _, method = name.rpartition('.')
            module = owner if owner in EXACT_CLASSES else next((group for prefix, group in PREFIXES if name.startswith(prefix)), None)
        else:
            match = re.match(r'^\s*File "[^"\r\n]*[/\\]webview[/\\]platforms[/\\](winforms|edgechromium)\.py",'
                             r'\s*line \d+,\s*in ([A-Za-z_]\w*)\s*$', line)
            if match:
                module, method = 'pywebview.' + match[1], match[2]
        if match:
            if module in METHODS and method in METHODS[module]:
                if len(frames) < 32:
                    frames.append(dict(module=module, method=method))
            else:
                unknown += 1
        elif re.match(r'^\s*(?:at|在)\s+', line):
            unknown += 1
    return frames, unknown


def pid_value(value):
    if not isinstance(value, str) or not re.fullmatch(r'(?:0x[0-9a-fA-F]+|[0-9]+)', value.strip()):
        return None
    number = int(value, 16 if value.strip().startswith('0x') else 10)
    return number if 0 < number <= 0xFFFFFFFF else None


def parse_event(xml, since, known_pids):
    if len(xml.encode('utf-8')) > MAX_XML_BYTES or '<!DOCTYPE' in xml or '<!ENTITY' in xml:
        raise ValueError('invalid_xml')
    root = ET.fromstring(xml)
    provider = root.find('e:System/e:Provider', NS)
    event_id = root.findtext('e:System/e:EventID', namespaces=NS)
    stamp = root.find('e:System/e:TimeCreated', NS)
    if provider is None or stamp is None or not event_id:
        raise ValueError('invalid_event')
    provider = provider.attrib.get('Name')
    if provider not in PROVIDERS or event_id != str(PROVIDERS[provider]):
        return None
    timestamp = parse_time(stamp.attrib.get('SystemTime'))
    if timestamp < since:
        return None
    data = root.findall('e:EventData/e:Data', NS)
    fields = {item.attrib['Name']: item.text or '' for item in data if 'Name' in item.attrib}
    text = '\n'.join(item.text or '' for item in data)
    if provider == 'Application Error':
        if fields.get('AppName', '').casefold() != APPLICATION.casefold():
            return None
        pid = pid_value(fields.get('ProcessId'))
    else:
        if not re.search(r'^\s*(?:Application|应用程序):\s*SJTU Learning Assistant\.exe\s*$', text, re.M | re.I):
            return None
        execution = root.find('e:System/e:Execution', NS)
        pid = pid_value(execution.attrib.get('ProcessID')) if execution is not None else None
    exceptions = sorted({name for name in EXCEPTIONS if re.search(r'(?<![\w.])' + re.escape(name) + r'(?![\w.])', text)})
    unknown_exceptions = sum(name not in EXCEPTIONS for name in
        re.findall(r'^\s*Exception Info:\s*([A-Za-z_][\w.]+)', text, re.M))
    hresults = set()
    if re.fullmatch(r'(?:0x)?[0-9a-fA-F]{8}', fields.get('ExceptionCode', '')):
        hresults.add(int(fields['ExceptionCode'].removeprefix('0x'), 16))
    for match in re.finditer(r'\b(?:HRESULT|HResult|exception code)\s*[:=]\s*(?:0x)?([0-9a-fA-F]{8})\b', text, re.I):
        hresults.add(int(match[1], 16))
    frames, unknown = safe_frames(text)
    conversion_target = ('invalid_asynchronous_state' if re.search(
        r'Failed to create Python type for System\.ComponentModel\.InvalidAsynchronousStateException(?![\w.])', text)
        else 'not_observed')
    kinds = sorted(kind for kind, pids in known_pids.items() if pid in pids)
    return dict(provider=provider, event_id=int(event_id), exact_application=True, event_after_job_start=True,
        elapsed_ms=max(0, round((timestamp - since).total_seconds() * 1000)), exception_types=exceptions[:8],
        hresults=sorted(hresults)[:4], pid_present=pid is not None, pid_matches_current_startup=bool(kinds),
        startup_kinds=kinds, frames=frames, unrecognized_frames=unknown,
        unrecognized_exception_types=unknown_exceptions, managed_conversion_target=conversion_target)


def startup_pids(paths):
    result, clr_found = {}, False
    for kind, path in paths.items():
        pids = set()
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 256 * 1024:
                continue
            value = json.loads(path.read_bytes().decode('utf-8'))
            if type(value) is not dict:
                continue
            if kind == 'normal' and value.get('check') == 'windows_normal_startup_diagnostic':
                value = value.get('normal_report', {})
            if kind == 'medium' and value.get('check') == 'windows_medium_experiment':
                for item in value.get('exe_tokens', [])[:6]:
                    if type(item) is dict and type(item.get('pid')) is int and 0 < item['pid'] <= 0xFFFFFFFF:
                        pids.add(item['pid'])
                value = value.get('native_proof', {})
            if type(value) is not dict or value.get('check') != 'windows_normal_startup':
                continue
            cases = value.get('cases', {})
            if type(cases) is not dict:
                continue
            for name in ('clean', 'corrupt-cache'):
                item = cases.get(name, {})
                if type(item) is dict:
                    for row in (item, item.get('bootstrap', {})):
                        if type(row) is dict:
                            pid = row.get('executable_pid')
                            if type(pid) is int and 0 < pid <= 0xFFFFFFFF:
                                pids.add(pid)
                            clr_found |= type(row.get('close_process_exit_code')) is int and row['close_process_exit_code'] == 0xE0434352
            result[kind] = pids
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return result, clr_found


class EventReader:
    """原生只读 EventLog 查询；逐条限制大小并释放每个 Evt 句柄。"""
    def __init__(self, since):
        self.event_handles_closed = True
        self.api = ctypes.WinDLL('wevtapi', use_last_error=True)
        for name, args, result in (
            ('EvtQuery', [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD], wintypes.HANDLE),
            ('EvtNext', [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD,
                         wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
            ('EvtRender', [wintypes.HANDLE, wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                           ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
            ('EvtClose', [wintypes.HANDLE], wintypes.BOOL)):
            function = getattr(self.api, name)
            function.argtypes, function.restype = args, result
        stamp = since.isoformat(timespec='milliseconds').replace('+00:00', 'Z')
        query = "*[System[(EventID=1000 or EventID=1026) and (Provider[@Name='Application Error'] or " \
                "Provider[@Name='.NET Runtime']) and TimeCreated[@SystemTime>='" + stamp + "']]]"
        self.query = self.api.EvtQuery(None, 'Application', query, 0x1 | 0x200)
        if not self.query:
            raise OSError(ctypes.get_last_error(), 'event_query_failed')

    def next(self, timeout_ms):
        handles, count = (wintypes.HANDLE * 1)(), wintypes.DWORD()
        if not self.api.EvtNext(self.query, 1, handles, timeout_ms, 0, ctypes.byref(count)):
            code = ctypes.get_last_error()
            if code == 259:
                return None
            raise OSError(code, 'event_next_failed')
        handle = handles[0]
        if count.value != 1 or not handle:
            raise ValueError('invalid_event_handle')
        try:
            used, properties = wintypes.DWORD(), wintypes.DWORD()
            self.api.EvtRender(None, handle, 1, 0, None, ctypes.byref(used), ctypes.byref(properties))
            if ctypes.get_last_error() != 122 or not 0 < used.value <= MAX_XML_BYTES:
                raise ValueError('event_too_large')
            buffer = ctypes.create_unicode_buffer((used.value + ctypes.sizeof(ctypes.c_wchar) - 1) // ctypes.sizeof(ctypes.c_wchar))
            if not self.api.EvtRender(None, handle, 1, ctypes.sizeof(buffer), buffer,
                                      ctypes.byref(used), ctypes.byref(properties)):
                raise OSError(ctypes.get_last_error(), 'event_render_failed')
            return buffer.value
        finally:
            if not self.api.EvtClose(handle):
                self.event_handles_closed = False
                raise OSError(ctypes.get_last_error(), 'event_handle_close_failed')

    def close(self):
        if self.query:
            handle, self.query = self.query, None
            if not self.api.EvtClose(handle):
                raise OSError(ctypes.get_last_error(), 'query_handle_close_failed')


def collect(since, paths, *, reader_factory=EventReader):
    known, clr_found = startup_pids(paths)
    report = dict(schema_version=1, check='windows_clr_failure_diagnostic', release_proof=False,
        native_fault_absence_proven=False, collection_status='unavailable', query_completed=False,
        events=[], records_examined=0, invalid_records=0, budget_seconds=BUDGET_SECONDS,
        known_pids_available=any(known.values()), known_pid_count=len(set().union(*known.values())) if known else 0,
        startup_clr_failure_found=clr_found, event_handles_closed=True)
    reader, total = None, 0
    deadline = time.monotonic() + BUDGET_SECONDS
    try:
        reader = reader_factory(since)
        report['collection_status'] = 'partial'
        for _ in range(MAX_EVENTS):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            xml = reader.next(max(1, min(250, int(remaining * 1000))))
            if xml is None:
                report.update(query_completed=True, collection_status='completed')
                break
            report['records_examined'] += 1
            total += len(xml.encode('utf-8'))
            if total > MAX_TOTAL_BYTES:
                break
            try:
                item = parse_event(xml, since, known)
                if item is not None:
                    report['events'].append(item)
            except (ValueError, ET.ParseError):
                report['invalid_records'] += 1
    except Exception as error:
        report['error_type'] = type(error).__name__ if type(error).__name__ in {'OSError', 'ValueError'} else 'Exception'
        if type(getattr(error, 'errno', None)) is int:
            report['winerror'] = error.errno
    finally:
        if reader is not None:
            try:
                reader.close()
            except Exception:
                report.update(event_handles_closed=False, collection_status='partial', query_completed=False)
            report['event_handles_closed'] &= getattr(reader, 'event_handles_closed', True)
    report['matching_events_found'] = bool(report['events'])
    while len(json.dumps(report).encode('utf-8')) > MAX_OUTPUT_BYTES and report['events']:
        report['events'].pop()
        report.update(collection_status='partial', query_completed=False)
    report['matching_events_found'] = bool(report['events'])
    return report


def hard_timeout(output):
    # 本进程仅持有只读事件句柄；硬退出由系统回收，不触碰任何应用进程。
    value = dict(schema_version=1, check='windows_clr_failure_diagnostic', release_proof=False,
        native_fault_absence_proven=False, collection_status='unavailable', query_completed=False,
        matching_events_found=False, event_handles_closed=False, events=[], error_type='TimeoutError',
        budget_seconds=BUDGET_SECONDS, hard_budget_seconds=HARD_BUDGET_SECONDS)
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open('xb') as stream:
            stream.write(json.dumps(value, ensure_ascii=True).encode('utf-8') + b'\n')
    except OSError:
        pass
    os._exit(0)


class ContextError(ValueError):
    def __init__(self, reason, flags):
        self.reason, self.flags = reason, flags
        super().__init__(reason)


def validate_context(value, *, now=None, platform=None):
    flags = dict(job_start_present=isinstance(value, str) and bool(value.strip()), job_start_valid=False,
                 platform_supported=(sys.platform if platform is None else platform) == 'win32', job_window_valid=False)
    if not flags['job_start_present']:
        raise ContextError('missing_job_start', flags)
    try:
        since = parse_time(value)
    except ValueError:
        raise ContextError('invalid_job_start', flags) from None
    flags['job_start_valid'] = True
    if not flags['platform_supported']:
        raise ContextError('unsupported_platform', flags)
    age = ((datetime.now(timezone.utc) if now is None else now) - since).total_seconds()
    if age < 0:
        raise ContextError('job_start_in_future', flags)
    if age > 2 * 3600:
        raise ContextError('job_start_too_old', flags)
    flags['job_window_valid'] = True
    return since, flags


def unavailable_report(reason, paths):
    known, clr_found = startup_pids(paths)
    return dict(schema_version=1, check='windows_clr_failure_diagnostic', release_proof=False,
        native_fault_absence_proven=False, collection_status='unavailable', query_completed=False, events=[],
        matching_events_found=False, failure_reason=reason,
        known_pids_available=any(known.values()), known_pid_count=len(set().union(*known.values())) if known else 0,
        startup_clr_failure_found=clr_found)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--since', required=True)
    parser.add_argument('--normal-report', type=Path)
    parser.add_argument('--medium-report', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    if args.output.exists() or args.output.is_symlink():
        return 2
    watchdog = None
    paths = {kind: path for kind, path in (('normal', args.normal_report), ('medium', args.medium_report)) if path is not None}
    try:
        since, context = validate_context(args.since)
        watchdog = threading.Timer(HARD_BUDGET_SECONDS, hard_timeout, (args.output,))
        watchdog.daemon = True
        watchdog.start()
        report = collect(since, paths)
        report.update(context)
    except ContextError as error:
        report = unavailable_report(error.reason, paths)
        report.update(error.flags, error_type='ContextError')
    except Exception as error:
        report = unavailable_report('collection_failed', paths)
        report['error_type'] = type(error).__name__ if type(error).__name__ in {'OSError', 'ValueError'} else 'Exception'
    finally:
        if watchdog is not None:
            watchdog.cancel()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('xb') as stream:
        stream.write(json.dumps(report, ensure_ascii=True, sort_keys=True).encode('utf-8') + b'\n')
    print(json.dumps(dict(check=report['check'], collection_status=report['collection_status'],
                         matching_events_found=report['matching_events_found'], native_fault_absence_proven=False)))
    return 0  # 只读诊断完成，不影响既有原生成功谓词。


if __name__ == '__main__':
    raise SystemExit(main())
