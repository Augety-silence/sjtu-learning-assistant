"""使用 WKWebView 验证共享控件焦点，无生产读写。"""
import argparse,json,threading,time
from pathlib import Path
import webview

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('html',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--screenshots',type=Path,required=True);a=p.parse_args()
 w=webview.create_window('全局控件焦点验收',a.html.resolve().as_uri(),width=1280,height=900)
 report=dict(ok=False,synthetic=True,production_writes=0,checks=[])
 def js(x):return w.evaluate_js(x)
 def wait(x):
  deadline=time.monotonic()+15
  while time.monotonic()<deadline:
   if js('Boolean('+x+')'):return
   threading.Event().wait(.05)
  raise RuntimeError('等待超时：'+x)
 def snap(name):
  from AppKit import NSBitmapImageRep,NSJPEGFileType,NSImageCompressionFactor
  from PyObjCTools import AppHelper
  from webview.platforms.cocoa import BrowserView
  e=threading.Event();a.screenshots.mkdir(parents=True,exist_ok=True)
  def capture():
   def done(i,err):
    if i is not None and err is None:
     b=NSBitmapImageRep.imageRepWithData_(i.TIFFRepresentation());b.representationUsingType_properties_(NSJPEGFileType,{NSImageCompressionFactor:.8}).writeToFile_atomically_(str(a.screenshots/(name+'.jpg')),True)
    e.set()
   BrowserView.instances[w.uid].webview.takeSnapshotWithConfiguration_completionHandler_(None,done)
  AppHelper.callAfter(capture)
  if not e.wait(10):raise RuntimeError('截图超时')
 def scan(name,theme,width):
  from AppKit import NSApplication
  from PyObjCTools import AppHelper
  w.show();AppHelper.callAfter(NSApplication.sharedApplication().activateIgnoringOtherApps_,True)
  wait('document.hasFocus()')
  result=js("""(()=>{const rows=[];const measure=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return {width:r.width,height:r.height,outline:s.outlineStyle,shadow:s.boxShadow,borders:[s.borderTopWidth,s.borderRightWidth,s.borderBottomWidth,s.borderLeftWidth],color:s.borderColor,background:s.backgroundColor,value:e.value,weight:s.fontWeight,appearance:s.webkitAppearance,decoration:s.textDecorationLine,keyboard:e.matches(':focus-visible'),focus:e.matches(':focus')}};for(const e of document.querySelectorAll('input,textarea,select,button,a[href],[tabindex="0"]')){const s=getComputedStyle(e),r=e.getBoundingClientRect();if(e.disabled||r.width===0||r.height===0||s.visibility==='hidden'||s.display==='none')continue;e.blur();const before=measure(e);e.focus({preventScroll:true});if(document.activeElement!==e)continue;const focused=measure(e);const wraps=[];for(let p=e.parentElement;p;p=p.parentElement){if(p.matches('label,.v2-settings-search,.content-search-field,.ai-composer-box,.theme-option'))wraps.push({name:p.className,within:p.matches(':focus-within'),...measure(p)})}rows.push({name:e.getAttribute('aria-label')||e.textContent.trim().slice(0,30)||e.className,tag:e.tagName,type:e.type,before,focused,wraps});e.blur()}return {rows,overflow:document.documentElement.scrollWidth>innerWidth+1,previewOutlines:Array.from(document.querySelectorAll('.theme-preview-image')).map(e=>getComputedStyle(e).outlineWidth)}})()""")
  if result['overflow']:raise RuntimeError(name+' 横向溢出')
  for row in result['rows']:
   b,f=row['before'],row['focused']
   if not f['focus']:continue
   if f['outline']!='none' or f['shadow']!='none':raise RuntimeError(name+' 仍有聚焦外框：'+str(row))
   if b['width']!=f['width'] or b['height']!=f['height'] or b['borders']!=f['borders']:raise RuntimeError(name+' 聚焦尺寸变化：'+row['name'])
   if b.get('value')!=f.get('value') or b['weight']!=f['weight']:raise RuntimeError('输入内容或字重变化')
   for wrap in row['wraps']:
    if wrap['within'] and (wrap['outline']!='none' or wrap['shadow']!='none'):raise RuntimeError('包装层仍有外框：'+str(wrap))
   if row['tag'] in ('INPUT','TEXTAREA') and row['type'] not in ('checkbox','radio','range','file'):
    if f['appearance']!='none':raise RuntimeError('仍有原生输入外观')
    if any(float(x.removesuffix('px'))>0 for x in b['borders']) and b['color']!=f['color']:raise RuntimeError('聚焦边框仍变黑：'+row['name'])
  if any(float(x.removesuffix('px'))>1 for x in result['previewOutlines']):raise RuntimeError('主题选项仍有粗框')
  report['checks'].append(dict(surface=name,theme=theme,width=width,**result))
 def click_text(selector,text):js('Array.from(document.querySelectorAll('+json.dumps(selector)+')).find(e=>e.textContent.trim()==='+json.dumps(text)+').click()')
 def run():
  try:
   from AppKit import NSApplication
   from PyObjCTools import AppHelper
   w.show();AppHelper.callAfter(NSApplication.sharedApplication().activateIgnoringOtherApps_,True)
   wait("document.querySelector('[aria-label=课程知识库]')")
   for theme in ('light','dark'):
    for width in (1280,600):
     w.resize(width,900);threading.Event().wait(.2)
     js("document.documentElement.dataset.theme="+json.dumps(theme))
     js("document.querySelector('[aria-label=课程知识库]').click()")
     wait("document.querySelector('.compiled-knowledge-searchbar input')")
     js("window.__field=document.querySelector('.compiled-knowledge-searchbar input');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(window.__field,'模型');window.__field.dispatchEvent(new Event('input',{bubbles:true}))")
     scan('knowledge',theme,width);js('window.__field.focus()');snap('knowledge-'+theme+'-'+str(width))
     js("document.querySelector('.v2-sidebar-footer button').click()")
     wait("document.querySelector('.v2-settings-search input')")
     for section in ('通用','外观','AI 偏好','账户与连接','MCP 服务'):
      click_text('.v2-settings-workspace nav button',section);scan('settings-'+section,theme,width)
     js("document.querySelector('[aria-label=课程知识库服务配置]').click()")
     wait("document.querySelector('[aria-label=\"课程知识库 MCP 配置\"]')")
     scan('mcp-modal',theme,width);js("document.querySelector('[aria-label=\"课程知识库 MCP 配置\"]').focus()");snap('mcp-'+theme+'-'+str(width))
     js("document.querySelector('[aria-label=关闭配置窗口]').click()")
     js("document.querySelector('[aria-label=\"AI 助手\"]').click()")
     wait("document.querySelector('.ai-composer-input')")
     scan('ai-navigation-composer',theme,width)
     js("document.querySelector('.ai-composer-input').focus()");snap('ai-'+theme+'-'+str(width))
     button=js("(()=>{const b=document.querySelector('.ai-composer button[type=submit]'),s=getComputedStyle(b);return {color:s.color,background:s.backgroundColor}})()")
     
     if button['color']==button['background']:raise RuntimeError('主按钮文字与背景相同')
     report.setdefault('primary_buttons',[]).append(dict(theme=theme,width=width,**button))
     js("document.querySelector('[aria-label=返回工作台]').click()")
     wait("document.querySelector('.v2-messages-page')")
     scan('messages-search',theme,width)
     js("document.querySelector('[aria-label=课程视频]').click()")
     wait("document.querySelector('[aria-label=\"播放 连续播放验收\"]')")
     js("document.querySelector('[aria-label=\"播放 连续播放验收\"]').click()")
     wait("document.querySelector('video')?.readyState>=2")
     js("document.querySelector('video').pause()")
     scan('video-search-controls',theme,width)

   report['ok']=True
  except Exception as exc:report['error']=str(exc);snap('failed')
  finally:a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({'ok':report['ok'],'cases':len(report['checks']),'controls':sum(sum(r['focused']['focus'] for r in c['rows']) for c in report['checks']),'error':report.get('error')},ensure_ascii=False));w.destroy()
 webview.start(run,gui='cocoa',private_mode=True)
 return 0 if report['ok'] else 1
if __name__=='__main__':raise SystemExit(main())
