"""网页表单多步执行的有界上下文；持久事件保留完整证据。"""
from __future__ import annotations
import json

WEB_ACTION = 'propose_campus_web_action'
WEB_READ = 'campus_web_read'


def compact_campus_pages(messages, *, keep_latest=True):
    pages=[]
    for message in messages:
        if message.get('role')!='tool' or message.get('name') not in {WEB_READ,WEB_ACTION}:continue
        try:value=json.loads(message['content'])
        except (ValueError,TypeError,KeyError):continue
        if not isinstance(value,dict):continue
        page=value if message['name']==WEB_READ else value.get('execution',{}).get('page')
        if isinstance(page,dict) and page.get('snapshot_id'):pages.append((message,value,page))
    for message,value,page in pages[:-1] if keep_latest else pages:
        call_id=message.get('tool_call_id')
        if call_id:
            for assistant in messages:
                if assistant.get('role')=='assistant' and any(call.get('id')==call_id for call in assistant.get('tool_calls',[])):
                    assistant['content']=''
        summary={key:page[key] for key in ('status','url','title') if key in page}
        summary.update(historical=True,instruction='历史页面已压缩，不能用作当前操作引用；使用最新页面或重新读取。')
        if message['name']==WEB_READ:value=summary
        else:
            value=dict(value,execution={k:v for k,v in value.get('execution',{}).items() if k!='page'})
            value['execution']['historical_page']=summary
        message['content']=json.dumps(value,ensure_ascii=False,separators=(',',':'))
    # 请求数量也有上限；只折叠完整且已返回的调用组，保留用户目标及最新控件。
    while len(messages)>50:
        index=next((i for i,m in enumerate(messages[:-6]) if m.get('role')=='assistant' and m.get('tool_calls') and all(x.get('role')=='tool' for x in messages[i+1:i+1+len(m['tool_calls'])])),None)
        if index is None:break
        count=len(messages[index]['tool_calls']);lines=[]
        for reply in messages[index+1:index+1+count]:
            try:value=json.loads(reply.get('content','{}'))
            except ValueError:value={}
            lines.append({'tool':reply.get('name'),'status':value.get('status','error' if value.get('error') else 'read'),'title':value.get('title',''),'error':value.get('error','')})
        del messages[index:index+count+1]
        marker='本机网页历史执行摘要（仅记录已返回结果，最新状态须回读）：'
        summary=next((m for m in messages if m.get('role')=='assistant' and str(m.get('content','')).startswith(marker)),None)
        text=json.dumps(lines,ensure_ascii=False,separators=(',',':'))
        if summary:summary['content']=marker+'\n'+(summary['content'][len(marker):]+'\n'+text)[-10000:]
        else:messages.insert(index,{'role':'assistant','content':marker+'\n'+text})
