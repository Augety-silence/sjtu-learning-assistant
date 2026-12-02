"""隐藏的 WKWebView 全页面几何验收；使用合成数据，不显示额外浏览器。"""
from pathlib import Path
import argparse,json,time,threading
import webview

SCAN = r"""(()=>{
 const expected=e=>parseFloat(getComputedStyle(e).getPropertyValue('--ui-control-size'))||parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--control-height'));
 const multiline='.compiled-knowledge-item,.compiled-knowledge-folders button,.v2-content-row,.drive-picker-list li>button,.v2-message-row,.v2-assignment-row,.theme-option';
 const rows=[];
 for(const e of document.querySelectorAll('select,input,button,.v2-button')){
  const r=e.getBoundingClientRect(),s=getComputedStyle(e);if(!r.width||!r.height||s.visibility==='hidden')continue;
  const native=(e.tagName==='SELECT'&&!e.multiple&&(!e.size||e.size===1))||(e.tagName==='INPUT'&&!['checkbox','radio','range','file','hidden'].includes(e.type));
  const action=e.classList.contains('v2-button')&&!e.matches(multiline)&&!e.closest('.v2-month-grid,.v2-calendar-main');
  const contained=e.closest('.content-search-bar,.mail-body-search,.v2-date-input');
  const embedded=e.matches('.content-search-clear,.v2-date-input>button')||e.closest('.ai-browser-address')||(native&&e.tagName==='INPUT'&&e.closest('.search-control,.v2-search,.drive-search,.v2-settings-search'));
  const row={tag:e.tagName,className:e.className,type:e.type,label:e.getAttribute('aria-label')||e.textContent.trim().slice(0,32),height:r.height,width:r.width,expected:expected(e),native,action,embedded:!!embedded,disabled:e.disabled,loading:e.getAttribute('aria-busy')==='true'};
  if(e.matches('.v2-button-size-icon')&&!embedded)row.square=Math.abs(r.width-r.height)<.5;
  const before={w:r.width,h:r.height};e.focus({preventScroll:true});const after=e.getBoundingClientRect();row.focusStable=Math.abs(before.w-after.width)<.5&&Math.abs(before.h-after.height)<.5;e.blur();
  rows.push(row);
 }
 const groups=[];for(const g of document.querySelectorAll('[data-control-group],.course-scope-picker,.ai-source-switch,.video-courseware-controls,.drive-pagination')){
  const entries=[...g.querySelectorAll('select,input,button')].filter(e=>!e.matches('.v2-button-size-icon,.info-tooltip-trigger,input[type=checkbox],input[type=range]')).map(e=>{const r=e.getBoundingClientRect();return {h:r.height,y:r.y+r.height/2}}).filter(r=>r.h);
  groups.push({name:g.className||g.getAttribute('data-control-group'),entries});
 }
 return {rows,groups,overflow:document.documentElement.scrollWidth>innerWidth+1,errors:window.__v2Errors||[]};
})()"""

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('html',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--screenshots',type=Path,required=True);a=p.parse_args()
 w=webview.create_window('控件尺寸验收 · 合成数据',a.html.resolve().as_uri()+'#/overview',width=1280,height=900,hidden=True)
 report={'ok':False,'native':'WKWebView','hidden_window':True,'synthetic':True,'reduced_motion_stub':True,'production_writes':0,'checks':[],'defects':[]}
 def js(source):return w.evaluate_js(source)
 def wait(source):
  deadline=time.monotonic()+15
  while not js('Boolean('+source+')'):
   if time.monotonic()>deadline:raise RuntimeError('界面未就绪：'+source)
   threading.Event().wait(.08)
 def capture(name):
  from AppKit import NSBitmapImageRep,NSJPEGFileType,NSImageCompressionFactor
  from PyObjCTools import AppHelper
  from webview.platforms.cocoa import BrowserView
  done=threading.Event();a.screenshots.mkdir(parents=True,exist_ok=True)
  def take():
   def completed(image,error):
    if image is not None and error is None:
     bitmap=NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation());bitmap.representationUsingType_properties_(NSJPEGFileType,{NSImageCompressionFactor:.85}).writeToFile_atomically_(str(a.screenshots/(name+'.jpg')),True)
    done.set()
   BrowserView.instances[w.uid].webview.takeSnapshotWithConfiguration_completionHandler_(None,completed)
  AppHelper.callAfter(take)
  if not done.wait(10):raise RuntimeError('原生截图未完成')
 def scan(surface,width,theme):
  state=js(SCAN);report['checks'].append(dict(surface=surface,width=width,theme=theme,**state))
  if state['overflow'] or state['errors']:report['defects'].append(dict(surface=surface,width=width,theme=theme,reason='overflow_or_render_error',errors=state['errors']))
  for row in state['rows']:
   if not row['focusStable']:report['defects'].append(dict(surface=surface,reason='focus_changes_size',control=row))
   if row.get('square') is False:report['defects'].append(dict(surface=surface,reason='icon_not_square',control=row))
   if (row['native'] or row['action']) and not row['embedded'] and abs(row['height']-row['expected'])>.5:
    report['defects'].append(dict(surface=surface,width=width,theme=theme,reason='inconsistent_height',control=row))
  for group in state['groups']:
   for i,left in enumerate(group['entries']):
    for right in group['entries'][i+1:]:
     if abs(left['y']-right['y'])<2 and abs(left['h']-right['h'])>.5:report['defects'].append(dict(surface=surface,reason='mixed_row_heights',group=group))
 def run():
  try:
   wait("document.querySelector('.v2-sidebar')")
   for width in (1280,640):
    w.resize(width,900);threading.Event().wait(.12)
    for theme in ('light','dark'):
     js('document.documentElement.dataset.theme='+json.dumps(theme))
     for surface in ('overview','calendar','messages','assignments','materials','videos','backup','knowledge','settings','ai-chat'):
      js('location.hash='+json.dumps('/'+surface));threading.Event().wait(.22)
      if surface=='assignments':js("document.querySelector('.v2-assignment-row')?.click()")
      if surface=='settings':
       js("[...document.querySelectorAll('.v2-settings-workspace nav button')].find(e=>e.textContent.trim()==='账户与连接')?.click()")
      scan(surface,width,theme)
      if surface=='settings':
       for index,kind in ((0,'canvas'),(1,'mail'),(2,'cloud'),(3,'ai')):
        js('document.querySelectorAll(".configuration-edit-button")['+str(index)+'].click()');wait("document.querySelector('.config-dialog')")
        scan('config-'+kind,width,theme)
        if kind=='ai':
         js("document.querySelector('#school-source-choice').dispatchEvent(new MouseEvent('mousedown',{bubbles:true,button:0}))");wait("document.querySelector('.school-model-connection')");scan('config-school',width,theme)
         capture('ai-config-'+str(width)+'-'+theme)
        js("document.querySelector('[aria-label=关闭配置窗口]').click()");threading.Event().wait(.18)
     js("document.getElementById('control-samples').hidden=false");scan('shared-states',width,theme);capture('shared-'+str(width)+'-'+theme);js("document.getElementById('control-samples').hidden=true")
   report['ok']=not report['defects']
  except Exception as error:report['error']=str(error)
  finally:
   a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({'ok':report['ok'],'cases':len(report['checks']),'controls':sum(len(c['rows']) for c in report['checks']),'defects':report['defects'],'error':report.get('error')},ensure_ascii=False));w.destroy()
 webview.start(run,gui='cocoa',private_mode=True)
 return 0 if report['ok'] else 1
if __name__=='__main__':raise SystemExit(main())
