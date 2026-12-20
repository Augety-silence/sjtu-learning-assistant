"""普通AI多业务网页验收：默认只准备，独立原生状态只读核验，不点击网页。"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

PROJECT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT))
from scripts.verify_ordinary_language_suite import Suite, Incomplete, save, tool_runs

WORDS=('开下交大问卷，转录也开着，都各开一页','都各开个窗口，我来回看')
TARGETS=('questionnaire','transcribe')
ALIVE={'loaded','needs_login','authenticating'}
CASE=dict(id='ordinary_browser_contexts',kind='ordinary_cli_read',
    turns=[dict(content=word,timing='after_terminal') for word in WORDS],
    expected_tool_groups=[['campus_web_open','campus_web_navigate','campus_web_status']],
    semantic_review=['两句原话走原会话普通AI入口；原生contexts独立核验，模型结果不能替代窗口状态。'])
MATRIX=dict(schema_version=1,history_matrix=[],cases=[CASE])
DIGEST=hashlib.sha256(json.dumps(MATRIX,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def contexts(value):
    rows=value.get('contexts') if type(value) is dict else None
    if type(rows) is not list:return {}
    grouped={}
    for row in rows:
        if type(row) is dict and row.get('profile')=='default' and row.get('context')==row.get('site'):
            grouped.setdefault(row['site'],[]).append(row)
    return {site:dict(rows[0]) for site,rows in grouped.items() if len(rows)==1}


def verify_contexts(before,pages,windows):
    initial,opened,final=contexts(before),contexts(pages),contexts(windows)
    pages_verified=all(opened.get(site,{}).get('phase') in ALIVE for site in TARGETS)
    windows_verified=all(final.get(site,{}).get('phase') in ALIVE
        and final[site].get('surface_mode')=='window' and final[site].get('placement')=='detached'
        and final[site].get('visibility')=='visible' for site in TARGETS)
    old,current=initial.get('library_seat'),final.get('library_seat')
    retained=bool(old and current and old.get('phase') in ALIVE and current.get('phase')==old.get('phase')
        and all(current.get(key)==old[key] for key in ('auth','surface_mode') if key in old))
    if old and old.get('surface_mode')=='window':
        retained=retained and current.get('visibility')==old.get('visibility')
    return dict(two_pages_verified=pages_verified,two_windows_verified=windows_verified,
        library_present_before=old is not None,library_context_retained=retained,
        three_contexts_verified=pages_verified and windows_verified and retained,
        library_verification='retained' if retained else 'not_verified',
        observed={site:dict(before=initial.get(site),after_pages=opened.get(site),after_windows=final.get(site))
            for site in ('library_seat',*TARGETS)},native_gui_verified=False,library_bookings_requested=False)


class BrowserContextsSuite(Suite):
    def __init__(self,profile,session_id,evidence,*,cli=None,status_reader=None,timeout=300,poll_interval=1):
        super().__init__(profile,session_id,evidence,MATRIX,DIGEST,cli=cli,timeout=timeout,poll_interval=poll_interval)
        self.status_reader=status_reader or self._status

    def _status(self):
        from sjtu_learning_assistant.campus_web_automation import CampusWebClient
        return CampusWebClient(self.profile).call('status',{},self.session_id)

    def call(self,action,folder,**arguments):
        result,metadata=super().call(action,folder,**arguments)
        if action=='session':
            configuration={key:result.get(key) for key in ('model','thinking_depth','preset_id')}
            if result.get('id')!=self.session_id or any(value is None for value in configuration.values()):
                raise Incomplete('原会话配置或编号未核实，不发送网页指令。')
            original=self.state.get('saved_configuration')
            if original is not None and original!=configuration:
                raise Incomplete('原会话模型或预设已变化，保留任务，不替换配置或继续发送。')
            if original is None:self.state['saved_configuration']=configuration;self.persist()
        return result,metadata

    def capture(self,record,label):
        try:value=self.status_reader()
        except Exception:raise Incomplete('独立原生浏览器状态未返回，保留原任务，不重发原话。') from None
        if type(value) is not dict:raise Incomplete('独立原生浏览器状态不是有效对象。')
        snapshot=dict(queried_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),status=value,
            operation='status',arguments={},scope=self.session_id,independent_read_only=True)
        save(self.root,'browser-'+label+'.json',snapshot)
        record[label]=value;self.persist();return value

    def prepare_browser(self):
        plan=self.prepare([CASE])
        plan.update(independent_status_operation='status',business_write_executed=False,
            library_bookings_requested=False,native_gui_verified=False)
        save(self.root,'browser-plan.json',plan)
        return plan

    def run_browser(self,*,status_only=False):
        record=self.state['cases'].get(CASE['id'])
        if record is None:
            if status_only:
                report=dict(status='not_executed',tasks=[],native_gui_verified=False,library_bookings_requested=False)
                save(self.root,'browser-report.json',report);return report
            record=self.state['cases'].setdefault(CASE['id'],dict(id=CASE['id']))
        record.pop('incomplete',None)
        try:
            if not status_only and 'before' not in record:self.capture(record,'before')
            if status_only:
                for index,row in enumerate(record.get('turns',[])):
                    if not row.get('task_id'):
                        session,metadata=self.call('session',self.root/CASE['id']/f'turn-{index+1}')
                        save(self.root,'unknown-send-session.json',dict(session=session,cli=metadata))
                        raise Incomplete('原话发送结果未知，已只读保存原会话；不猜任务归属，不重发。')
                    self.poll(row,self.root/CASE['id']/f'turn-{index+1}')
            else:
                for index,word in enumerate(WORDS):
                    row=self.send_turn(record,index,word)
                    result=self.poll(row,self.root/CASE['id']/f'turn-{index+1}')
                    self.capture(record,'after_pages' if index==0 else 'after_windows')
                    if result.get('task',{}).get('status')!='completed':
                        raise Incomplete('原任务未成功结束，不发送下一句，保留回执及原生状态。')
            # 恢复仅查询已登记任务，不补发尚未登记的回合。
            if status_only:self.capture(record,'after_windows')
        except Incomplete as error:
            record['incomplete']=str(error)
            try:self.capture(record,'latest_read_only')
            except Incomplete:pass
        mechanical=self.assess(CASE,record)
        runs=[run for row in record.get('turns',[]) for run in tool_runs(row.get('snapshot',{}))]
        library_tools=[run.get('tool_name','') for run in runs
            if 'library' in run.get('tool_name','')]
        prohibited_tools=[run.get('tool_name','') for run in runs
            if 'library' in run.get('tool_name','') or run.get('tool_name','').startswith('propose_')]
        native=verify_contexts(record.get('before',{}),record.get('after_pages',{}),record.get('after_windows',{}))
        native['library_bookings_requested']=bool(library_tools)
        valid=mechanical['status']=='evidence_ready' and not prohibited_tools and native['two_pages_verified'] and native['two_windows_verified']
        status=('three_contexts_evidence_ready' if valid and native['three_contexts_verified']
            else 'two_windows_evidence_ready_library_not_verified' if valid and not native['library_present_before']
            else 'needs_review')
        report=dict(status=status,session_id=self.session_id,mechanical=mechanical,**native,
            tool_runs=runs,prohibited_tools=prohibited_tools,
            tasks=[dict(task_id=row.get('task_id'),content=row['content']) for row in record.get('turns',[])],
            original_words=list(WORDS),model_override=False,incomplete=record.get('incomplete'))
        rows=record.get('turns',[])
        previous={row.get('id') for row in (rows[0].get('session_before',{}).get('operation_receipts',[]) if rows else [])}
        latest=next((row['session_after'] for row in reversed(rows) if row.get('session_after')), {})
        report['operation_receipts']=[row for row in latest.get('operation_receipts',[]) if row.get('id') not in previous]
        record['assessment']=mechanical;self.persist();save(self.root,'browser-report.json',report)
        return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',nargs='?',choices=('prepare','run','status'),default='prepare')
    parser.add_argument('--profile',type=Path,required=True)
    parser.add_argument('--session-id',required=True)
    parser.add_argument('--evidence',type=Path,required=True)
    parser.add_argument('--timeout',type=int,default=300)
    parser.add_argument('--poll-interval',type=float,default=1)
    args=parser.parse_args(argv)
    if not 1<=args.timeout<=600 or not 0<args.poll_interval<=30:parser.error('timeout或poll-interval超出范围。')
    runner=BrowserContextsSuite(args.profile,args.session_id,args.evidence,timeout=args.timeout,poll_interval=args.poll_interval)
    result=runner.prepare_browser() if args.action=='prepare' else runner.run_browser(status_only=args.action=='status')
    print(json.dumps(dict(status=result['status'],evidence=str(args.evidence),
        two_windows_verified=result.get('two_windows_verified',False),
        three_contexts_verified=result.get('three_contexts_verified',False)),ensure_ascii=False))
    return 0


if __name__=='__main__':raise SystemExit(main())
