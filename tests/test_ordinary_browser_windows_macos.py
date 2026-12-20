"""原生窗口证据的PID归属与只截本窗口边界；无需校园账户或真实GUI。"""
from pathlib import Path
from types import SimpleNamespace
import json
import os
import subprocess

import pytest

from scripts import inspect_ordinary_browser_windows_macos as inspection


def application(path,pid=42,terminated=False):
    return SimpleNamespace(processIdentifier=lambda:pid,isTerminated=lambda:terminated,
        bundleURL=lambda:SimpleNamespace(path=lambda:str(path)))


def window(identity=10,pid=42,**changes):
    row=dict(kCGWindowOwnerPID=pid,kCGWindowLayer=0,kCGWindowIsOnscreen=True,kCGWindowAlpha=1,
        kCGWindowBounds=dict(X=50,Y=50,Width=640,Height=480),kCGWindowNumber=identity,
        kCGWindowName='问卷')
    row.update(changes);return row


def test_installed_bundle_exactly_matches_and_terminated_or_other_apps_are_excluded(tmp_path):
    app=tmp_path/'SJTU Learning Assistant.app'
    assert inspection.matching_pid(app,[application(app),application(tmp_path/'other.app',99),
        application(app,101,True)],42)==42


@pytest.mark.parametrize('pids',[[],[43],[42,43]])
def test_unknown_changed_or_ambiguous_pid_refuses(tmp_path,pids):
    app=tmp_path/'SJTU Learning Assistant.app'
    with pytest.raises(ValueError):inspection.matching_pid(app,[application(app,pid) for pid in pids],42)


def test_only_target_pid_visible_regular_windows_are_reported_and_title_can_be_unavailable():
    rows=[window(),window(11,kCGWindowName=None),window(12,pid=999,kCGWindowName='其他应用私人标题'),
        window(13,kCGWindowLayer=1),window(14,kCGWindowIsOnscreen=False),window(15,kCGWindowAlpha=0),
        window(16,kCGWindowBounds=dict(X=0,Y=0,Width=float('nan'),Height=480))]
    result=inspection.visible_windows(rows,42)
    assert [row['window_id'] for row in result]==[10,11]
    assert result[1]['title'] is None and not result[1]['title_available']
    assert '其他应用' not in json.dumps(result,ensure_ascii=False)
    with pytest.raises(ValueError):inspection.visible_windows(None,42)


def test_default_snapshot_collects_only_metadata_without_capture_or_business_claim(tmp_path):
    output=tmp_path/'evidence'/'windows.json';calls=[]
    def snapshot(app,pid):calls.append((app,pid));return 42,inspection.visible_windows([window()],42)
    def forbidden(*args,**kwargs):raise AssertionError('默认不得截图')
    report=inspection.inspect(tmp_path/'SJTU Learning Assistant.app',output,42,snapshot=snapshot,run=forbidden)
    assert len(calls)==1 and report['visible_window_count']==1 and report['screenshots']==[]
    assert not any(report[key] for key in ('business_requests_executed','native_gui_verified','login_verified','form_content_verified'))
    assert json.loads(output.read_text())['windows'][0]['bounds']['Width']==640
    if os.name!='nt':
        assert output.stat().st_mode&0o777==0o600
        assert output.parent.stat().st_mode&0o777==0o700


def test_selected_app_window_capture_revalidates_owner_and_uses_only_window_id(tmp_path):
    output=tmp_path/'evidence'/'windows.json';calls=[];reads=[]
    def snapshot(app,pid):reads.append(pid);return 42,inspection.visible_windows([window()],42)
    def capture(command,**options):
        calls.append(command)
        Path(command[-1]).write_bytes(b'\x89PNG\r\n\x1a\nsynthetic image')
        return SimpleNamespace(returncode=0)
    report=inspection.inspect(tmp_path/'app.app',output,42,[10,10],snapshot=snapshot,run=capture)
    assert reads==[42,42] and len(calls)==1
    assert calls[0][:-1]==('/usr/sbin/screencapture','-x','-o','-l','10')
    assert report['screenshots'][0]['status']=='captured' and report['requested_screenshots_complete']
    assert report['screenshot_scope']=='selected_app_window_only' and not report['native_gui_verified']


@pytest.mark.parametrize('replacement_pid,identity',[(42,999),(43,10)])
def test_foreign_window_or_changed_owner_never_runs_capture(tmp_path,replacement_pid,identity):
    values=iter([(42,inspection.visible_windows([window()],42)),
        (replacement_pid,inspection.visible_windows([window()],42))])
    def forbidden(*args,**kwargs):raise AssertionError('外部或PID变化窗口不得截图')
    report=inspection.inspect(tmp_path/'app.app',tmp_path/'proof'/'windows.json',42,[identity],
        snapshot=lambda *args:next(values),run=forbidden)
    assert report['status']=='needs_review' and report['screenshots'][0]['status']=='capture_refused'
    assert not list((tmp_path/'proof').glob('*.png'))


@pytest.mark.parametrize('failure',['denied','timeout'])
def test_capture_failure_is_evidence_failure_and_never_retries(tmp_path,failure):
    calls=[]
    def capture(*args,**kwargs):
        calls.append(args)
        if failure=='timeout':raise subprocess.TimeoutExpired(args[0],15)
        return SimpleNamespace(returncode=1)
    report=inspection.inspect(tmp_path/'app.app',tmp_path/'proof'/'windows.json',42,[10],
        snapshot=lambda *args:(42,inspection.visible_windows([window()],42)),run=capture)
    assert len(calls)==1 and report['status']=='needs_review' and not report['requested_screenshots_complete']


def test_existing_evidence_is_preserved_before_any_native_request(tmp_path):
    output=tmp_path/'windows.json';output.write_text('original')
    def forbidden(*args):raise AssertionError('不得再读取或截图')
    with pytest.raises(ValueError):inspection.inspect(tmp_path/'app.app',output,snapshot=forbidden)
    assert output.read_text()=='original'


def test_existing_screenshot_is_preserved_without_running_capture(tmp_path):
    folder=tmp_path/'proof';folder.mkdir();image=folder/'window-10.png';image.write_bytes(b'original')
    def forbidden(*args,**kwargs):raise AssertionError('已有截图不覆盖')
    report=inspection.inspect(tmp_path/'app.app',folder/'windows.json',42,[10],
        snapshot=lambda *args:(42,inspection.visible_windows([window()],42)),run=forbidden)
    assert report['status']=='needs_review' and image.read_bytes()==b'original'


def test_unavailable_native_snapshot_is_not_reported_as_zero_windows(tmp_path):
    def unavailable(*args):raise ImportError('synthetic no Quartz')
    report=inspection.inspect(tmp_path/'app.app',tmp_path/'proof'/'windows.json',snapshot=unavailable)
    assert report['status']=='needs_review' and 'visible_window_count' not in report
