"""仅供独立 instrumented 冻结诊断；不进入正式 spec，不改变回调异常。"""
from __future__ import annotations

import functools
from collections import deque
import dis
import importlib.abc
import json
import ntpath
import os
from pathlib import Path
import stat
import sys
import threading

FILENAME = 'windows-python-callbacks.ndjson'
MAX_BYTES, MAX_RECORDS, MAX_FRAMES = 65536, 32, 8
CALLBACKS = frozenset({'winforms', 'edgechromium', 'winforms.on_close', 'winforms.on_closing',
                      'winforms.hide', 'edgechromium.clear_user_data', 'exit.trace', 'exit.snapshot', 'exit.thread_exception'})
ERROR_TYPES = frozenset({'builtins.RuntimeError', 'builtins.ValueError', 'builtins.TypeError',
    'builtins.KeyError', 'builtins.AttributeError', 'builtins.OSError', 'builtins.SystemExit',
    'builtins.KeyboardInterrupt', 'System.NullReferenceException', 'System.InvalidOperationException',
    'System.ObjectDisposedException', 'System.Reflection.TargetInvocationException',
    'Python.Runtime.PythonException', 'Python.Runtime.FinalizationException', 'Python.Runtime.RuntimeShutdownException',
    'Python.Runtime.InternalPythonnetException', 'System.ComponentModel.InvalidAsynchronousStateException'})
FRAME_METHODS = {'winforms.py': frozenset({'on_close', 'on_closing', '_shutdown', 'hide'}),
                 'edgechromium.py': frozenset({'clear_user_data', 'evaluate_js'}),
                 'util.py': frozenset({'_call'}), 'window.py': frozenset({'evaluate_js'}),
                 'desktop_app.py': frozenset({'run_desktop_app', '_close_quietly', 'close'}),
                 '__init__.py': frozenset({'start'}),
                 'windows_callback_diagnostic.py': frozenset({'invoke'})}
FRAME_METHODS['winforms.py'] |= {'create', 'create_window'}
EXIT_FUNCTIONS = {
    'webview/platforms/winforms.py': {'create_window': {'Join'}, 'create_window.<locals>.create': {'Run'}},
    'webview/util.py': {'js_bridge_call.<locals>._call': {'evaluate_js'}},
    'webview/window.py': {'Window.evaluate_js': {'evaluate_js'}},
    'webview/platforms/edgechromium.py': {'EdgeChrome.evaluate_js': {'Invoke'}},
    'webview/__init__.py': {'start': {'create_window'}},
    'desktop_app.py': {'run_desktop_app': {'_close_quietly'},
                      'run_desktop_app.<locals>._close_quietly': {'closer'},
                      '_WindowsDropScriptBridge.close': {'FormClosing'}},
}


def exception_flags(error):
    kind = type(error)
    name = kind.__module__ + '.' + kind.__name__
    frames, unknown, examined = [], 0, 0
    current = error.__traceback__
    while current is not None and examined < 64:
        examined += 1
        code = current.tb_frame.f_code
        filename, method = ntpath.basename(code.co_filename), code.co_name
        if filename in FRAME_METHODS and method in FRAME_METHODS[filename]:
            if len(frames) < MAX_FRAMES:
                frames.append(dict(file=filename, method=method, line=current.tb_lineno))
            else:
                unknown += 1
        else:
            unknown += 1
        current = current.tb_next
    return dict(error_type=name if name in ERROR_TYPES else 'unknown', unknown_error_type=name not in ERROR_TYPES,
                frames=frames, unknown_frames=unknown, frames_truncated=current is not None)


class Recorder:
    def __init__(self, root, *, pid=None):
        self.root, self.pid = Path(root), os.getpid() if pid is None else pid
        self.sequence, self.lock = 0, threading.Lock()
        self.rows, self.monitor = deque(maxlen=MAX_RECORDS), None

    def record(self, callback, event, flags=None):
        try:
            if callback not in CALLBACKS or event not in {'module_wrapped', 'enter', 'returned', 'exception', 'position', 'snapshot'}:
                return
            with self.lock:
                if self.root.is_symlink() or not self.root.is_dir():
                    return
                target = self.root / FILENAME
                if target.is_symlink():
                    return
                self.sequence += 1
                value = dict(schema_version=1, check='windows_python_callback_diagnostic', release_proof=False,
                             instrumented=True, pid=self.pid, sequence=self.sequence, omitted_before=max(0, self.sequence - MAX_RECORDS),
                             callback=callback, event=event)
                if flags is not None:
                    value.update(flags)
                payload = json.dumps(value, ensure_ascii=True, sort_keys=True).encode('utf-8') + b'\n'
                if len(payload) > 4096:
                    return
                self.rows.append(value)
                if self.sequence > MAX_RECORDS:
                    omitted = self.sequence - len(self.rows)
                    retained = [dict(row, omitted_before=omitted) for row in self.rows]
                    data = b''.join(json.dumps(row, ensure_ascii=True, sort_keys=True).encode() + b'\n' for row in retained)
                    if len(data) <= MAX_BYTES:
                        temporary = self.root / ('.windows-python-callbacks-' + str(self.pid) + '.tmp')
                        if temporary.is_symlink():
                            return
                        with temporary.open('wb') as stream:
                            stream.write(data)
                        os.replace(temporary, target)
                    return
                handle = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, 'O_NOFOLLOW', 0), 0o600)
                try:
                    info = os.fstat(handle)
                    if stat.S_ISREG(info.st_mode) and info.st_size + len(payload) <= MAX_BYTES:
                        os.write(handle, payload)
                finally:
                    os.close(handle)
        except Exception:
            pass  # 只读行为取证失败不改变原调用、异常或退出流程。


def exit_identity(code):
    filename = code.co_filename.replace('\\', '/')
    for suffix, methods in EXIT_FUNCTIONS.items():
        if filename.endswith(suffix) and code.co_qualname in methods:
            return ntpath.basename(suffix), methods[code.co_qualname]
    return None


class ExitMonitor:
    """仅关窗后固定位置 trace；无观察线程，不读取 locals 或返回值。"""
    def __init__(self, recorder):
        self.recorder, self.armed, self.after, self.active = recorder, False, False, False
        self.lines, self.seen = {}, set()
        self.existing_trace_preserved = False

    def snapshot(self):
        threads, omitted = [], 0
        items = list(sys._current_frames().items())
        omitted = max(0, len(items) - 32)
        for ident, frame in items[:32]:
            frames, examined = [], 0
            while frame is not None and examined < 64:
                examined += 1
                identity = exit_identity(frame.f_code)
                if identity and len(frames) < MAX_FRAMES:
                    frames.append(dict(file=identity[0], method=frame.f_code.co_name, line=frame.f_lineno))
                    if self.active:
                        frame.f_trace = self.trace
                frame = frame.f_back
            if frames:
                if len(threads) < 4:
                    threads.append(dict(kind='main' if ident == threading.main_thread().ident else 'other', frames=frames))
                else:
                    omitted += 1
        self.recorder.record('exit.snapshot', 'snapshot', dict(threads=threads, omitted_threads=omitted,
            trace_active=self.active, existing_trace_preserved=self.existing_trace_preserved))

    def arm(self):
        if self.armed:
            return
        self.armed = True
        previous = threading.excepthook
        def exception_hook(args):
            try:
                self.recorder.record('exit.thread_exception', 'exception', exception_flags(args.exc_value))
            except Exception:
                pass
            previous(args)
        threading.excepthook = exception_hook
        self.existing_trace_preserved = sys.gettrace() is not None or threading.gettrace() is not None
        if hasattr(threading, 'settrace_all_threads') and not self.existing_trace_preserved:
            threading.settrace_all_threads(self.trace)
            self.active = True
        self.snapshot()

    def completed_close(self):
        self.after = True
        self.snapshot()

    def trace(self, frame, event, arg):
        try:
            identity = exit_identity(frame.f_code)
            if identity is None:
                return None
            if not self.after or event not in {'line', 'return', 'exception'}:
                return self.trace
            code = frame.f_code
            if code not in self.lines:
                current, approved = code.co_firstlineno, set()
                for instruction in dis.get_instructions(code):
                    if instruction.starts_line is not None:
                        current = instruction.starts_line
                    if type(instruction.argval) is str and instruction.argval in identity[1]:
                        approved.add(current)
                self.lines[code] = approved
            if event == 'line' and frame.f_lineno not in self.lines[code]:
                return self.trace
            key = (threading.get_ident(), code, event, frame.f_lineno)
            if key in self.seen:
                return self.trace
            self.seen.add(key)
            if event == 'exception':
                self.recorder.record('exit.trace', 'exception', exception_flags(arg[1]))
            else:
                self.recorder.record('exit.trace', 'position', dict(phase='returned' if event == 'return' else 'before_call',
                    thread_kind='main' if threading.get_ident() == threading.main_thread().ident else 'other',
                    frames=[dict(file=identity[0], method=code.co_name, line=frame.f_lineno)]))
        except Exception:
            pass
        return self.trace


def wrap_callback(original, callback, recorder):
    def record(event, flags=None):
        try:
            recorder.record(callback, event, flags)
        except Exception:
            pass
    @functools.wraps(original)
    def invoke(*args, **kwargs):
        monitor = getattr(recorder, 'monitor', None)
        if monitor is not None and callback == 'winforms.on_closing':
            try:
                monitor.arm()
            except Exception:
                pass
        record('enter')
        try:
            result = original(*args, **kwargs)
        except BaseException as error:
            try:
                record('exception', exception_flags(error))
            except Exception:
                pass
            raise
        record('returned')
        if monitor is not None and callback == 'winforms.on_close':
            try:
                monitor.completed_close()
            except Exception:
                pass
        return result
    return invoke


def patch_module(module, recorder):
    if module.__name__ == 'webview.platforms.winforms':
        owner, kind, methods = module.BrowserView.BrowserForm, 'winforms', ('on_close', 'on_closing', 'hide')
    elif module.__name__ == 'webview.platforms.edgechromium':
        owner, kind, methods = module.EdgeChrome, 'edgechromium', ('clear_user_data',)
    else:
        return
    for method in methods:
        original = getattr(owner, method)
        if not getattr(original, '_sjtu_callback_diagnostic', False):
            wrapped = wrap_callback(original, kind + '.' + method, recorder)
            wrapped._sjtu_callback_diagnostic = True
            setattr(owner, method, wrapped)
    recorder.record(kind, 'module_wrapped')


class _CallbackLoader:
    def __init__(self, loader, recorder):
        self.loader, self.recorder = loader, recorder

    def __getattr__(self, name):
        return getattr(self.loader, name)

    def create_module(self, spec):
        create = getattr(self.loader, 'create_module', None)
        return None if create is None else create(spec)

    def exec_module(self, module):
        self.loader.exec_module(module)
        try:
            patch_module(module, self.recorder)
        except Exception:
            pass


class CallbackFinder(importlib.abc.MetaPathFinder):
    def __init__(self, recorder):
        self.recorder = recorder

    def find_spec(self, fullname, path=None, target=None):
        if fullname not in {'webview.platforms.winforms', 'webview.platforms.edgechromium'}:
            return None
        for finder in tuple(sys.meta_path):
            if finder is self:
                continue
            find = getattr(finder, 'find_spec', None)
            spec = None if find is None else find(fullname, path, target)
            if spec is not None:
                if spec.loader is not None:
                    spec.loader = _CallbackLoader(spec.loader, self.recorder)
                return spec
        return None


def install(root):
    recorder = Recorder(root)
    recorder.monitor = ExitMonitor(recorder)
    finder = CallbackFinder(recorder)
    sys.meta_path.insert(0, finder)
    for name in ('webview.platforms.winforms', 'webview.platforms.edgechromium'):
        if name in sys.modules:
            try:
                patch_module(sys.modules[name], recorder)
            except Exception:
                pass
    return finder


if sys.platform == 'win32' and getattr(sys, 'frozen', False) and os.environ.get('SJTU_VERSION_ROOT'):
    try:
        install(os.environ['SJTU_VERSION_ROOT'])
    except Exception:
        pass
