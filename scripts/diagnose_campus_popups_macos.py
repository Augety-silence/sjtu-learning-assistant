"""仅用于临时合成页面的Mac弹窗失败阶段诊断。"""
from pathlib import Path
import sys

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
source=root/'sjtu_learning_assistant/campus_web_macos_popup_selftest.py'
text=source.read_text()
text=text.replace("                report['checks']['script_popup_blocked'] =", "                report['popup_diagnostics']=dict(probe=repr(evaluate(primary,'window.syntheticProbe')),view_count=len(browser.views),paths=list(navigation_received),preference=primary.configuration().preferences().javaScriptCanOpenWindowsAutomatically())\n                report['checks']['script_popup_blocked'] =")
text=text.replace("                click(primary, 'popup')\n                wait(lambda: len(browser.views) == 2)", "                evaluate(primary, \"window.testEvents=[];['mousedown','mouseup','click'].forEach(kind=>document.addEventListener(kind,event=>window.testEvents.push({kind:kind,trusted:event.isTrusted,target:event.target.id,x:event.clientX,y:event.clientY,active:navigator.userActivation.isActive})));true\")\n                click(primary, 'popup')\n                report['click_diagnostics']=dict(events=str(evaluate(primary,'JSON.stringify(window.testEvents)')),views=len(browser.views),paths=list(navigation_received))\n                wait(lambda: len(browser.views) == 2)")
text=text.replace("        window = view.window()\n", "        window = view.window()\n        hit=window.contentView().hitTest_(location)\n        report['native_event_diagnostics']=dict(flipped=bool(view.isFlipped()),width=float(view.bounds().size.width),height=float(view.bounds().size.height),dom_point=point,native_point=dict(x=float(location.x),y=float(location.y)),hit_class=str(hit.className()) if hit is not None else 'none',active=bool(app.isActive()))\n")
namespace=dict(__name__='campus_popup_debug',__file__=str(source))
exec(compile(text,str(source),'exec'),namespace)
raise SystemExit(namespace['main'](sys.argv[1:]))
