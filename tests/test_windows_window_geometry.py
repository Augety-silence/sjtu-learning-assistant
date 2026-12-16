"""验证原生工作区约束，避免小屏窗口和最小尺寸越界。"""
from types import SimpleNamespace
import sys
from unittest.mock import Mock

import pytest
import desktop_app


@pytest.mark.parametrize('area', [(0, 0, 1366, 728), (0, 0, 1024, 728),
                                 (0, 0, 800, 560), (-1920, 40, 1920, 1000)])
def test_initial_window_and_minimum_fit_actual_work_area(area):
    size, minimum, position = desktop_app._bounded_windows_geometry((1280, 820), (960, 640), (0, 0), area)
    x, y, width, height = area
    assert 0 < minimum[0] <= size[0] <= width - 32
    assert 0 < minimum[1] <= size[1] <= height - 32
    assert x + 16 <= position[0] and position[0] + size[0] <= x + width - 16
    assert y + 16 <= position[1] and position[1] + size[1] <= y + height - 16


def test_fitting_window_preserves_usable_size_and_position():
    assert desktop_app._bounded_windows_geometry((1000, 700), (960, 640), (100, 100), (0, 0, 1920, 1040)) == (
        (1000, 700), (960, 640), (100, 100))


def test_windows_fit_queues_native_work_instead_of_blocking_ui(monkeypatch):
    native = SimpleNamespace(IsDisposed=False, BeginInvoke=Mock())
    window = SimpleNamespace(native=native)
    fit = Mock()
    monkeypatch.setattr(desktop_app, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setitem(sys.modules, 'System', SimpleNamespace(Action=lambda callback: callback))
    monkeypatch.setattr(desktop_app, '_fit_windows_native_window', fit)
    desktop_app._fit_windows_window_to_work_area(window)
    fit.assert_not_called()
    native.BeginInvoke.call_args.args[0]()
    fit.assert_called_once_with(native)


def test_disposed_native_window_does_not_queue_geometry(monkeypatch):
    native = SimpleNamespace(IsDisposed=True, BeginInvoke=Mock())
    monkeypatch.setattr(desktop_app, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setitem(sys.modules, 'System', SimpleNamespace(Action=lambda callback: callback))
    desktop_app._fit_windows_window_to_work_area(SimpleNamespace(native=native))
    native.BeginInvoke.assert_not_called()


def test_non_windows_does_not_touch_native_window(monkeypatch):
    monkeypatch.setattr(desktop_app, 'sys', SimpleNamespace(platform='darwin'))
    window = Mock()
    desktop_app._fit_windows_window_to_work_area(window)
    assert window.mock_calls == []


@pytest.mark.skipif(sys.platform != 'win32', reason='requires native WinForms working area')
def test_real_winforms_window_and_minimum_fit_current_monitor():
    from webview.platforms.winforms import WinForms
    from System.Drawing import Size
    from System.Windows.Forms import Screen
    native = WinForms.Form()
    try:
        native.Size = Size(1280, 820)
        native.MinimumSize = Size(960, 640)
        desktop_app._fit_windows_native_window(native)
        area = Screen.FromControl(native).WorkingArea
        assert native.Width <= area.Width - 32 and native.Height <= area.Height - 32
        assert native.MinimumSize.Width <= native.Width and native.MinimumSize.Height <= native.Height
        assert native.Left >= area.Left + 16 and native.Top >= area.Top + 16
        assert native.Right <= area.Right - 16 and native.Bottom <= area.Bottom - 16
    finally:
        native.Close()
        native.Dispose()
