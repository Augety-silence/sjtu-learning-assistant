"""只读核对已安装学习助手的原生窗口；可选仅截指定本应用窗口。"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import math
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sjtu_learning_assistant.evidence_privacy import private_evidence_directory, private_evidence_file

DEFAULT_APP=Path('/Applications/SJTU Learning Assistant.app')


def matching_pid(app_path,applications,expected_pid=None):
    target=Path(app_path).resolve()
    pids={int(app.processIdentifier()) for app in applications
        if not app.isTerminated() and app.bundleURL()
        and Path(str(app.bundleURL().path())).resolve()==target}
    if len(pids)!=1:raise ValueError('已安装应用没有唯一运行实例；没有截图或改动窗口。')
    pid=pids.pop()
    if pid<=0 or expected_pid is not None and pid!=expected_pid:
        raise ValueError('已安装应用PID与本轮要求不一致；没有截图。')
    return pid


def visible_windows(rows,pid):
    if rows is None:raise ValueError('Quartz没有返回窗口列表，不能推断不存在窗口。')
    result=[]
    for row in rows:
        if row.get('kCGWindowOwnerPID')!=pid or row.get('kCGWindowLayer')!=0:
            continue
        if row.get('kCGWindowIsOnscreen') is not True or row.get('kCGWindowAlpha',0)<=0:
            continue
        bounds=row.get('kCGWindowBounds',{})
        if not all(isinstance(bounds.get(k),(int,float)) and math.isfinite(bounds[k])
            for k in ('X','Y','Width','Height')) or bounds['Width']<=0 or bounds['Height']<=0:
            continue
        identity=row.get('kCGWindowNumber')
        if not isinstance(identity,int) or identity<=0:continue
        title=row.get('kCGWindowName')
        result.append(dict(window_id=identity,owner_pid=pid,bounds=dict(bounds),
            title=title if isinstance(title,str) else None,title_available=isinstance(title,str),
            on_screen=True,layer=0))
    return sorted(result,key=lambda row:row['window_id'])


def native_snapshot(app_path,expected_pid=None):
    from AppKit import NSWorkspace
    from Foundation import NSDate,NSRunLoop
    import Quartz
    NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(.1))
    pid=matching_pid(app_path,NSWorkspace.sharedWorkspace().runningApplications(),expected_pid)
    options=Quartz.kCGWindowListOptionOnScreenOnly|Quartz.kCGWindowListExcludeDesktopElements
    rows=Quartz.CGWindowListCopyWindowInfo(options,Quartz.kCGNullWindowID)
    return pid,visible_windows(rows,pid)


def capture_selected(app_path,pid,requested,directory,*,snapshot=native_snapshot,run=subprocess.run):
    captures=[]
    for identity in dict.fromkeys(requested):
        path=directory/f'window-{identity}.png'
        try:
            current_pid,windows=snapshot(app_path,pid)
            if current_pid!=pid or not any(row['window_id']==identity for row in windows):
                raise ValueError('指定窗口不再属于该应用的可见窗口；没有截图该窗口。')
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            os.close(fd)
            completed=run(('/usr/sbin/screencapture','-x','-o','-l',str(identity),str(path)),
                capture_output=True,timeout=15,check=False)
            ok=completed.returncode==0 and path.is_file() and path.stat().st_size>0
            private_evidence_file(path)
            captures.append(dict(window_id=identity,status='captured' if ok else 'capture_failed',
                path=str(path),returncode=completed.returncode))
        except subprocess.TimeoutExpired:
            captures.append(dict(window_id=identity,status='capture_timeout',path=str(path)))
        except (ValueError,OSError) as error:
            captures.append(dict(window_id=identity,status='capture_refused',error_type=type(error).__name__))
    return captures


def inspect(app_path,output,expected_pid=None,requested=(),*,snapshot=native_snapshot,run=subprocess.run):
    output=Path(output)
    if output.exists() or output.is_symlink():raise ValueError('证据文件已存在；保留原证据。')
    directory=private_evidence_directory(Path(output).parent)
    report=dict(queried_at=datetime.now().astimezone().isoformat(),app_path=str(Path(app_path).resolve()),
        source='NSWorkspace_and_Quartz',read_only=True,business_requests_executed=False,
        native_gui_verified=False,login_verified=False,form_content_verified=False,
        screenshot_scope='selected_app_window_only',screenshots=[])
    try:
        pid,windows=snapshot(app_path,expected_pid)
        report.update(status='window_metadata_collected',pid=pid,visible_window_count=len(windows),windows=windows)
        report['screenshots']=capture_selected(app_path,pid,requested,directory,snapshot=snapshot,run=run)
        report['requested_screenshots_complete']=all(row['status']=='captured' for row in report['screenshots'])
        if not report['requested_screenshots_complete']:report['status']='needs_review'
    except (ValueError,ImportError,OSError) as error:
        report.update(status='needs_review',error_type=type(error).__name__)
        if isinstance(error,ValueError):report['reason']=str(error)
    fd=os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as stream:
        json.dump(report,stream,ensure_ascii=False,indent=2);stream.write('\n')
    private_evidence_file(output)
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app',type=Path,default=DEFAULT_APP)
    parser.add_argument('--pid',type=int)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--capture-window-id',type=int,action='append',default=[])
    args=parser.parse_args(argv)
    if sys.platform!='darwin':parser.error('需要在原生macOS读取NSWorkspace/Quartz。')
    if not args.app.is_dir() or args.app.name!='SJTU Learning Assistant.app':parser.error('已安装学习助手.app路径无效。')
    if args.output.exists() or args.output.is_symlink():parser.error('证据文件已存在；使用新文件，保留原证据。')
    if args.pid is not None and args.pid<=0 or any(value<=0 for value in args.capture_window_id):
        parser.error('PID及窗口编号必须为正整数。')
    report=inspect(args.app,args.output,args.pid,args.capture_window_id)
    print(json.dumps(dict(status=report['status'],pid=report.get('pid'),
        visible_window_count=report.get('visible_window_count'),output=str(args.output)),ensure_ascii=False))
    return 0 if report['status']=='window_metadata_collected' else 1


if __name__=='__main__':raise SystemExit(main())
