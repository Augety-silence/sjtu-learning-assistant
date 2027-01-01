"""Batch 2 only, isolated course catalogue evidence and material dependency gates."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, re, time
from unittest.mock import patch
from .offline_batch_acceptance import make, check, reply, summary

QUESTION='请列出本地登记的课程列表'
PREFIX='本地登记的课程如下。'
END='线性代数，课程代码 MA101。'


def evidence(root, mode):
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from .models import Course, AITask
    from .agent_runtime.tools import ReadOnlyToolRegistry
    from .chat_steering import ChatSteeringControl,create_chat_task
    from .sensitive_config import SensitiveConfigVault
    from .dashboard_service import DashboardError
    base=root/mode;base.mkdir(mode=0o700);calls=[]
    class Fake:
        def chat_completion(self,messages,**kw):
            check(not kw.get('tools') and any(m.get('role')=='assistant' and m.get('content')==PREFIX for m in messages),'missing prefix or tools supplied');check('MA101' in json.dumps(messages,ensure_ascii=False),'no revalidated course evidence in actual request');calls.append(kw['max_tokens']);return reply(END,25,False)
        def close(self):pass
    svc=make(base,Fake(),fresh=True);ledger=svc.ai_tasks
    try:
        with Session(svc.engine) as s,s.begin(): s.add(Course(source_id='course-101',name='线性代数',course_code='MA101',term_name='2026秋',raw_data={}))
        sid=svc.ai_chat_new('deepseek-chat','standard','general')['id'];task,mid=create_chat_task(ledger,{'page_id':'ai-chat'},sid,QUESTION,'deepseek-chat',[]);tid=task['task']['id']
        with Session(svc.engine) as s,s.begin():s.get(AITask,tid).output_token_budget=1700
        ledger.claim_execution(tid);ledger.start(tid);owner=ledger.execution_owner(tid)
        ctrl=ChatSteeringControl(ledger,tid,sid,mid);ctrl.configure_output_checkpoint(execution_id=owner['execution_id'],model='deepseek-chat',depth='standard',vault=SensitiveConfigVault())
        rows=ReadOnlyToolRegistry(svc.engine).execute('list_courses',{'limit':50},('list_courses',)).result
        runs=[dict(tool_name='list_courses',phase='prefetch',status='ok',result_summary=dict(context_included=True,context_truncated=False))];payload=dict(tool='list_courses',arguments={'limit':50},result=rows)
        if mode=='incomplete':payload['result']={**rows,'truncated':True}
        if mode=='unknown':payload['result']={**rows,'scope':'unknown'}
        accepted=ctrl.commit_course_catalog(runs,payload)
        if mode in ('incomplete','unknown'):check(not accepted,'invalid tool receipt promoted')
        else:check(accepted,'valid tool receipt not promoted')
        if accepted:ctrl.save_output_checkpoint(PREFIX,continuations=1)
        i,m=ledger.reserve_call(tid,350);ledger.record_call(tid,i,model='deepseek-chat',requested_output_tokens=m,response=reply('已收',90,False));ledger.reserve_call(tid,500);ledger.release_execution(tid)
        with patch.object(ReadOnlyToolRegistry,'execute',side_effect=RuntimeError('tool replay')) as spy:
            svc.ai_task_status(tid)  # Recover the dead test owner before measuring an explicit POST.
            initial=svc.ai_chat_session(sid);rev=initial.get('resumable_output_revision');before=summary(svc,tid)
            if mode=='changed':
                check(bool(rev),'missing pre-change revision')
                with Session(svc.engine) as s,s.begin():s.scalar(select(Course)).course_code='MA102'
            current=svc.ai_chat_session(sid)
            with Session(svc.engine) as s:funds=ledger.output_budget_snapshot(s,s.get(AITask,tid))
            check(funds['output_limit']==1700 and funds['output_charged']==90 and funds['output_pending_reserved']==500 and funds['output_remaining']==1110 and funds['input_estimate'] is None,'unknown or remaining accounting mismatch')
            if mode=='display':
                check(current.get('resumable_output_mode')=='verified_read_only' and current.get('resumable_output_usage')==funds,'missing native-window evidence source')
                return dict(session=sid,task=tid,mode=current['resumable_output_mode'],usage=funds)
            if mode!='valid':
                check(not current.get('resumable_output_task_id'),'exposed invalid candidate')
                try:svc.ai_chat_stream_start(sid,'继续',resume_task_id=tid,resume_revision=rev or 'a'*64)
                except DashboardError:pass
                else:raise RuntimeError('invalid evidence claimed')
                check(not calls and not spy.call_count and summary(svc,tid)==before,'invalid dispatch or changed reservation')
                return dict(outcome='refused',initial_tool_calls=1,new_model_requests=0,new_reservations=0,replayed_tools=0)
            check(current['resumable_output_mode']=='verified_read_only' and current['resumable_output_usage']==funds,'visible mode/usage snapshot mismatch')
            check(current['resumable_output_task_id']==tid and re.fullmatch('[0-9a-f]{64}',rev),'missing valid candidate');snap=svc.ai_chat_stream_start(sid,'继续',resume_task_id=tid,resume_revision=rev);check(snap['task']['id']==tid,'new task created')
            for _ in range(350):
                status=svc.ai_task_status(tid)['task']['status'];
                if status not in ('running','queued'):break
                time.sleep(.03)
            check(status=='completed' and calls==[1110] and spy.call_count==0,'recovery did not complete');check([m['content'] for m in svc.ai_chat_session(sid)['messages']]==[QUESTION,PREFIX+END],'text mismatch')
            return dict(outcome='completed',initial_tool_calls=1,replayed_tools=0,new_model_requests=1,output_tokens_granted=1110,ledger=funds,same_task=True,prefix_and_course_evidence_in_request=True)
    finally:svc.close();svc.engine.dispose()


def queue(root):
    from sqlalchemy import create_engine,event,select
    from sqlalchemy.orm import Session
    from .models import Base,Course,CourseFile
    from .current_term_markdown import CurrentTermMarkdown,file_fingerprint
    from .local_settings import LocalSettings
    from .document_text import DocumentTextError
    from .current_term_md_conversion import convert_local
    from . import current_term_markdown as mod
    base=root/'queue';base.mkdir();archive=base/'archive';archive.mkdir();eng=create_engine('sqlite:///'+str(base/'queue.db'));Base.metadata.create_all(eng);now=datetime.now(timezone.utc);files={'bad.txt':b'original-bad','healthy.txt':b'original-good'}
    with Session(eng) as s,s.begin():
        s.add(Course(id=1,source_id='course-id',name='离线验证',term_name='2026-2027 Fall',raw_data={}));s.flush()
        for i,(name,data) in enumerate(files.items(),1):s.add(CourseFile(id=i,course_id=1,source_id=name,display_name=name,size=len(data),is_active=True,last_seen_at=now,source_updated_at=now))
    opts=LocalSettings(archive_root=str(archive),current_term_md_enabled=True,material_scope='all_unfinished',original_policy='local');transfers=[];converts=[];writes=[];links=[];fixed=[False]
    def download(sid,directory,size,cancelled):
        transfers.append(sid);d=files[sid];h=hashlib.sha256(d).hexdigest();p=directory/'source.bin';p.write_bytes(d);(directory/'download.json').write_text(json.dumps(dict(source_id=sid,size=len(d),sha256=h)));return p,len(d),h
    def converter(source,name,destination,cancelled):
        converts.append(name)
        if name=='bad.txt' and not fixed[0]: raise DocumentTextError('synthetic unreadable')
        return convert_local(source,name,destination,cancelled)
    def counted(conn,cursor,sql,*args):
        if sql.lstrip().split(' ',1)[0].upper() in {'INSERT','UPDATE','DELETE','REPLACE'}:writes.append(1)
    event.listen(eng,'before_cursor_execute',counted);worker=CurrentTermMarkdown(eng,lambda:opts,download,converter=converter)
    try:
        r=worker.run_once();states={m['name']:m for m in r['material_states']};b,g=states['bad.txt'],states['healthy.txt'];check(b['original_status']=='local' and b['md_status']=='failed' and b['failure_code']=='content_unreadable' and 'converter_revision' in b['wake_on'],'wrong failure states');check(g['original_status']=='local' and g['md_status']=='ready','wrong complete states')
        with Session(eng) as s:
            for row in s.scalars(select(CourseFile)):
                p=Path(row.local_path);p=p if p.is_absolute() else archive/p;check(p.read_bytes()==files[row.display_name],'original bytes differ');links.append((p,file_fingerprint(p)))
        writes.clear();transfers.clear();converts.clear();same=worker.run_once();check(not writes and not transfers and not converts and same['material_states']==r['material_states'],'unchanged scan wrote, converted or downloaded')
        fixed[0]=True
        with patch.object(mod,'CONVERSION_REVISION',mod.CONVERSION_REVISION+'-synthetic-v2'):
            changed=worker.run_once();s2={m['name']:m for m in changed['material_states']};check(converts==['bad.txt'] and not transfers,'unrelated source woken');check(s2['bad.txt']['md_status']=='ready' and s2['bad.txt']['original_status']=='local' and s2['healthy.txt']==g,'new states incorrect');check(all(file_fingerprint(p)==f for p,f in links),'changed archived bytes')
        from .offline_batch_acceptance import save
        save(root/'display-queue-snapshot.json',{'enabled':True,**r})
        return dict(initial={'failed':b,'healthy':g},unchanged={'writes':0,'downloads':0,'conversions':0},dependency_change={'conversions':converts,'downloads':0,'original':s2['bad.txt']['original_status'],'markdown':s2['bad.txt']['md_status'],'healthy_unmodified':True})
    finally:event.remove(eng,'before_cursor_execute',counted);eng.dispose()


def run(root):
    from .offline_batch_acceptance import save
    save(root/'display-evidence-id.json', evidence(root,'display'))
    return dict(ok=True,evidence={case:evidence(root,case) for case in ('changed','incomplete','unknown','valid')},queue=queue(root),real_models=0,real_downloads=0,scope='isolated package backend; not native click proof')
