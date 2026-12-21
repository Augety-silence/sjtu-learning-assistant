"""纯网页展示指令：用户目标、普通能力调用和实际窗口状态闭环。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
import time
import uuid
from urllib.parse import urlsplit

from .campus_intent import MARKERS
from .tools import AgentToolError
from ..campus_web import SITES

DISPLAY_TOOLS=frozenset({'campus_web_open','campus_web_status'})
DISPLAY_WAIT_DELAYS=(0,.25,.5,1,2,4,4,4,4,4)
SITE_MARKERS={**MARKERS,'questionnaire':r'交大问卷|问卷|wj\.sjtu\.edu\.cn',
    'transcribe':r'交大转录|转录|translate\.sjtu\.edu\.cn',
    'library_seat':r'图书馆|座位预约系统'}
OPEN=re.compile(r'打开|开下|开一下|开着|各开|开个|开一页|开一个|开成')
WINDOW=re.compile(r'窗口|各开.{0,4}页|都.{0,4}开.{0,4}页')
NEGATIVE=re.compile(r'(?<!分)(?:不要|不用|不必|不想|不|别|勿|禁止)(?:.{0,3})(?:打开|开)|只(?:解释|说明|讨论)')
BUSINESS=re.compile(r'填写|填问卷|填一下|提交|发布|删除|保存|新建|创建|设计|生成|下载|导出|配置|设置|API|接口|Cookie|token|'
    r'开始(?:录音|转录)|停止(?:录音|转录)|录音|读取|查询|查一下|查看.{0,20}(?:内容|预约|空位|课程|题目|详情)|'
    r'预约|取消|预订|约个|约一|约下|退掉|转录.{0,10}(?:音频|视频|文件|录播)|(?:音频|视频|文件|录播).{0,10}转录',re.I)


@dataclass(frozen=True)
class BrowserDisplayRequest:
    sites: tuple[str,...]
    profile: str='default'


def browser_display_intent(messages,text):
    if not isinstance(text,str) or not OPEN.search(text) or NEGATIVE.search(text) or BUSINESS.search(text.replace('预约系统','系统')):return None
    if re.search(r'^(?:请问)?(?:怎么|如何|为什么|为啥|是否|能不能)',text.strip()):return None
    sites=tuple(site for site,pattern in SITE_MARKERS.items() if re.search(pattern,text,re.I))
    explicit_profile='secondary' if '备用账户' in text else 'default' if re.search(r'默认账户|主账户',text) else None
    if sites:
        # 多页面和显式独立窗口才使用这条纯展示路径；其它网页任务保留原流程。
        return BrowserDisplayRequest(sites,explicit_profile or 'default') if len(sites)>1 or WINDOW.search(text) else None
    if not WINDOW.search(text) or not re.search(r'都|各|这些|它们|这几个|那几个',text):return None
    history=list(messages)
    if history and history[-1].get('role')=='user' and history[-1].get('content')==text:history.pop()
    for message in reversed(history[-12:]):
        if message.get('role')!='user':continue
        previous=message.get('content')
        if not isinstance(previous,str):return None
        request=browser_display_intent([],previous)
        if request is None:return None  # 不越过用户已经切换的任务。
        if explicit_profile is not None and explicit_profile!=request.profile:return None
        return request
    return None


def observed_contexts(status,request):
    result={}
    for site in request.sites:
        matches=[row for row in status.get('contexts',[]) if isinstance(row,dict)
            and row.get('profile')==request.profile and row.get('site')==site and row.get('context')==site]
        if len(matches)==1:result[site]=matches[0]
    return result


def display_error(row):
    quality=row.get('quality')
    return bool(row.get('error') or isinstance(quality,dict) and
        (quality.get('error') or quality.get('status') in ('failed','error','blocked')))


def initial_display_address(row):
    target=SITES.get(row.get('site'))
    if target is None:return False
    host=row.get('host') or '';address=row.get('url') or ''
    # WebView可先赋值启动地址、后发导航回调；地址必须仍属本业务固定入口。
    return (isinstance(host,str) and host in ('',urlsplit(target[1]).hostname)
        and isinstance(address,str) and (not address or address.rstrip('/')==target[1].rstrip('/')))


def initial_display_pending(row,expected,navigation_seen):
    # present回执可能先于首次导航；只等待本次已显示且仍在固定启动地址的窗口。
    return (not navigation_seen and row.get('phase')=='closed' and not display_error(row)
        and initial_display_address(row) and bool(expected)
        and row.get('presentation_id')==expected and row.get('presentation_requested_id')==expected
        and row.get('surface_mode')=='window' and row.get('placement')=='detached'
        and row.get('visibility')=='visible')


def display_verified(row,expected):
    return (row.get('phase')=='loaded' and bool(row.get('host') or row.get('url'))
        and not display_error(row)
        and row.get('surface_mode')=='window' and row.get('placement')=='detached'
        and row.get('visibility')=='visible' and bool(expected)
        and row.get('presentation_id')==expected and row.get('presentation_requested_id')==expected)


def execute_browser_display(request,tools,allowed_tools,*,sleeper=time.sleep,event_callback=None,check_request=None):
    runs=[];latest={};errors={};expected={};navigation_seen=set()
    authorized=DISPLAY_TOOLS&set(allowed_tools)&set(tools.names)
    if authorized!=DISPLAY_TOOLS:
        return '当前助手没有完整的网页打开和状态查询权限，本轮未打开窗口。','failed',runs
    def execute(name,arguments):
        started=datetime.now().astimezone().isoformat();clock=time.perf_counter()
        if check_request:check_request()
        try:
            value=tools.execute(name,arguments,tuple(authorized))
            result=value.result
            summary=dict(value.result_summary)
            if name=='campus_web_status':
                summary['browser_contexts']=[{key:row[key] for key in
                    ('site','context','profile','phase','host','surface_mode','placement','visibility','auth',
                     'presentation_id','presentation_requested_id') if key in row}
                    for row in observed_contexts(result,request).values()]
            run=dict(tool_name=name,status='ok',arguments_summary=value.arguments_summary,result_summary=summary)
        except AgentToolError as error:
            result=dict(error=str(error)[:240],category=error.category)
            run=dict(tool_name=name,status='rejected',arguments_summary=dict(arguments),result_summary=result)
        run.update(phase='prefetch',call_id='browser-display-'+uuid.uuid4().hex,started_at=started,
            created_at=datetime.now().astimezone().isoformat(),duration_ms=int((time.perf_counter()-clock)*1000))
        runs.append(run)
        if event_callback:event_callback('tool',dict(run))
        return result
    for site in request.sites:
        result=execute('campus_web_open',dict(site=site,profile=request.profile,mode='window'))
        if result.get('error'):errors[site]=result['error']
        expected[site]=result.get('presentation',{}).get('presentation_id')
    # 只等待原生回执；不重复打开，不读取DOM，不提交任何业务。
    for delay in DISPLAY_WAIT_DELAYS:
        remaining=delay
        while remaining>0:
            if check_request:check_request()
            interval=min(.25,remaining);sleeper(interval);remaining-=interval
        latest=execute('campus_web_status',{})
        rows=observed_contexts(latest,request)
        navigation_seen.update(site for site,row in rows.items()
            if row.get('phase')=='loaded' and (row.get('host') or row.get('url'))
            and row.get('presentation_id')==expected.get(site)
            and row.get('presentation_requested_id')==expected.get(site))
        if all(display_verified(rows.get(site,{}),expected.get(site)) for site in request.sites):break
        if errors or latest.get('error') or any(display_error(row)
            or row.get('phase') in {'failed','blocked','cleared','clearing'}
            or row.get('phase')=='closed' and not initial_display_pending(row,expected.get(site),site in navigation_seen)
            for site,row in rows.items()):break
    rows=observed_contexts(latest,request)
    completed=[site for site in request.sites if display_verified(rows.get(site,{}),expected.get(site))]
    if len(completed)==len(request.sites) and not errors:
        labels='、'.join(SITES[site][0] for site in completed)
        content='已分别打开'+labels+'的独立窗口。' if len(completed)>1 else '已打开'+labels+'的独立窗口。'
        login=[SITES[site][0] for site in completed if rows[site].get('auth')!='signed_in']
        if login:content+='其中'+ '、'.join(login)+'的登录状态尚未核实，请以官方页面为准。'
        return content,'completed',runs
    parts=[]
    for site in request.sites:
        row=rows.get(site,{});label=SITES[site][0]
        reason=('已显示独立窗口' if site in completed else '打开失败：'+errors[site] if site in errors
            else '未收到业务页面状态' if not row else '页面尚未加载完成' if row.get('phase')=='opening'
                or initial_display_pending(row,expected.get(site),site in navigation_seen)
            else '页面加载失败' if display_error(row) or row.get('phase') in {'failed','closed','blocked'}
            else '独立窗口尚未显示或页面地址未核实')
        parts.append(label+'：'+reason)
    return '；'.join(parts)+'。本轮没有提交预约、问卷或录音操作。','failed',runs
