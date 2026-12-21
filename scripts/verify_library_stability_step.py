"""通过已安装桌面软件普通AI入口进行逐步实机验收，写结果未知时停止。"""
from pathlib import Path
from datetime import datetime
import argparse, json, time, uuid, sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant.campus_web_automation import CampusWebClient
from inspect_library_stability import save, task_summary

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--profile',type=Path,required=True)
    p.add_argument('--session-id',required=True)
    p.add_argument('--stage',required=True)
    p.add_argument('--content',required=True)
    p.add_argument('--expect',choices=['reserve','cancel','no_write','read'],required=True)
    p.add_argument('--booking-id')
    p.add_argument('--start',default='19:35')
    p.add_argument('--end',default='20:35')
    p.add_argument('--evidence',type=Path,required=True)
    a=p.parse_args()
    c=CampusWebClient(a.profile)
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    folder=a.evidence/a.stage
    session=c.call('assistant_chat_session',dict(session_id=a.session_id),a.session_id)
    save(folder/(stamp+'-session-before.json'),session)
    active=session.get('active_task') or {}
    if active.get('status') in {'queued','running'}:raise RuntimeError('原会话任务尚在执行，禁止重复发送')
    payload=dict(session_id=a.session_id,content=a.content)
    save(folder/(stamp+'-intent.json'),dict(operation='assistant_chat_stream_start',arguments=payload))
    value=c.call('assistant_chat_stream_start',payload,a.session_id)
    save(folder/(stamp+'-result.json'),value)
    task=value.get('task') or {}
    identity=task.get('id') or value.get('task_id')
    if not identity:raise RuntimeError('原请求编号未知，停止写入并只读恢复')
    deadline=time.monotonic()+115
    while task.get('status') in {'queued','running'} and time.monotonic()<deadline:
        time.sleep(.75)
        value=c.call('assistant_task_status',dict(task_id=identity,after_sequence=0),a.session_id)
        task=value.get('task') or {}
    save(folder/(stamp+'-terminal.json'),value)
    report=task_summary(value)
    official=c.call('library_query',dict(action='bookings',date='2026-12-21'),a.session_id)
    save(a.evidence/'independent'/(stamp+'-bookings.json'),official)
    if official.get('source')!='library_platform_api' or official.get('has_more') is not False or any(official.get(k) is not True for k in ('verified','auth_verified','complete_verified')):raise RuntimeError('官网核验不完整，停止写入')
    items=official.get('items') or []
    protected=[x for x in items if x.get('booking_id')=='5053766']
    if len(protected)!=1 or any(protected[0].get(k)!=v for k,v in dict(seat='LB2-M-030',date='2026-12-21',start_time='20:44',end_time='23:30',ended=False).items()):raise RuntimeError('正式预约发生变化，停止写入')
    live=[x for x in items if x.get('seat')=='LB2-M-030' and x.get('start_time')==a.start and x.get('end_time')==a.end and x.get('ended') is False]
    writes=[x for x in report['tools'] if x['name'] in {'propose_campus_library_reserve','propose_campus_library_cancel'}]
    bid=a.booking_id
    if a.expect=='reserve':
        rs=[x for x in writes if x['name']=='propose_campus_library_reserve' and x['status']=='ok' and x['result'].get('reserved') is True and x['result'].get('verified') is True]
        if len(rs)==1:bid=rs[0]['result'].get('booking_id')
        good=len(rs)==1 and len(writes)==1 and len(live)==1 and live[0].get('booking_id')==bid
    elif a.expect=='cancel':
        rs=[x for x in writes if x['name']=='propose_campus_library_cancel' and x['status']=='ok' and x['result'].get('cancelled') is True and x['result'].get('verified') is True and x['result'].get('booking_id')==bid]
        good=bool(bid) and len(rs)==1 and len(writes)==1 and not live
    else:
        queries=[x for x in report['tools'] if x['name']=='campus_library_query' and x['status']=='ok'
                 and x['result'].get('verified') is True and x['result'].get('complete_verified') is True]
        good=bool(queries) and not writes and (not bid or bid in (report.get('reply') or ''))
    good=good and report['status']=='completed' and (not bid or bid in (report.get('reply') or ''))
    if a.expect in {'read','cancel'} and live:good=False
    report.update(stage=a.stage,content=a.content,passed=good,booking_id=bid,protected_preserved=True,active_test_ids=[x['booking_id'] for x in live])
    save(a.evidence/'acceptance'/(stamp+'-'+a.stage+'.json'),report)
    print(json.dumps(report,ensure_ascii=False),flush=True)
    if not good:raise SystemExit(2)
if __name__=='__main__':main()
