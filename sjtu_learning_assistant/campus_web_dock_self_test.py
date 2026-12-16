"""隔离验收：真实原生挂载、同一页面重嵌和完整网页权限，不访问真实账户。"""
from __future__ import annotations
import json,os,sys,tempfile,threading,time
from pathlib import Path
from .campus_web import CampusWebService,available
from .campus_web_native_host import NativeCampusProcess
from .campus_web_automation import CampusWebBroker,CampusWebClient

def main():
    if not available():return 2
    import AppKit,Foundation,WebKit
    from PyObjCTools import AppHelper
    from .campus_web_automation_self_test import HTML
    app=AppKit.NSApplication.sharedApplication();app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyProhibited)
    parent=WebKit.WKWebView.alloc().initWithFrame_configuration_(Foundation.NSMakeRect(0,0,1280,820),WebKit.WKWebViewConfiguration.new())
    window=AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(Foundation.NSMakeRect(0,0,1280,820),AppKit.NSWindowStyleMaskTitled|AppKit.NSWindowStyleMaskResizable,AppKit.NSBackingStoreBuffered,False)
    window.setContentView_(parent);window.setReleasedWhenClosed_(False)
    checks={};error=[]
    def test():
        service=None;broker=None
        try:
            with tempfile.TemporaryDirectory(prefix='sjtu-campus-dock-test-') as temporary:
                root=Path(temporary)
                (root/'campus-web-local-test.json').write_text(json.dumps(dict(session_cache='local_test',web_access='full')))
                process=NativeCampusProcess(root,'default','questionnaire',lambda:parent)
                deadline=time.monotonic()+10
                while process.browser is None and process.poll() is None and time.monotonic()<deadline:time.sleep(.05)
                assert process.browser is not None
                browser=process.browser
                checks['controlled_host_has_no_extra_window']=browser.window is None
                service=CampusWebService(root,supported=True)
                service.processes['default']=process;service.states['default']={'site':'questionnaire','phase':'opening','host':''}
                threading.Thread(target=service._read_events,args=('default',process),daemon=True).start()
                AppHelper.callAfter(browser.web.loadHTMLString_baseURL_,HTML,Foundation.NSURL.URLWithString_('https://wj.sjtu.edu.cn/synthetic-test'))
                deadline=time.monotonic()+10
                while service.status()['states'][0]['phase']!='loaded' and time.monotonic()<deadline:time.sleep(.05)
                rect={'x':730,'y':190,'width':520,'height':590}
                service.mount('questionnaire','default',rect)
                deadline=time.monotonic()+5
                while service.status()['states'][0].get('placement')!='embedded' and time.monotonic()<deadline:time.sleep(.05)
                checks['mounted_in_host']=browser.host_container.superview()==parent and browser.host_container.documentView()==browser.web
                checks['desktop_document_width']=round(browser.web.frame().size.width)>=1024
                def horizontal_scroll():
                    clip=browser.host_container.contentView()
                    clip.scrollToPoint_(Foundation.NSMakePoint(220,0));browser.host_container.reflectScrolledClipView_(clip)
                AppHelper.callAfter(horizontal_scroll);time.sleep(.2)
                checks['horizontal_scroll_moves']=round(browser.host_container.contentView().bounds().origin.x)==220
                checks['native_bounds_match']=round(browser.host_container.frame().size.width)==520 and round(browser.host_container.frame().origin.y)==round(rect['y'] if parent.isFlipped() else parent.bounds().size.height-rect['y']-rect['height'])
                service.mount('questionnaire','default',rect,revision=20)
                service.mount('questionnaire','default',rect,visible=False,revision=19)
                time.sleep(.2)
                checks['late_hide_request_ignored']=not browser.host_container.isHidden()
                service.mount('drive','default',rect,visible=False,revision=21)
                time.sleep(.2)
                checks['current_layout_hide_survives_background_site_change']=browser.host_container.isHidden() and browser.site=='questionnaire'
                service.mount('questionnaire','default',rect,revision=22)
                time.sleep(.2)
                mode=['full'];broker=CampusWebBroker(root,lambda:service,access_provider=lambda:mode[0]).start();client=CampusWebClient(root);scope='synthetic-dock'
                page=client.call('read',{'site':'questionnaire'},scope)
                create=next(e for e in page['items'] if e['label']=='创建问卷')
                result=client.call('propose',dict(site='questionnaire',snapshot_id=page['snapshot_id'],ref=create['ref'],operation='click'),scope)
                checks['full_access_direct_click']=result['status']=='applied' and '创建入口已打开' in client.call('read',{'site':'questionnaire'},scope)['text']
                original=browser.web
                service.mount('questionnaire','default',rect,detached=True)
                time.sleep(.2)
                checks['legacy_detach_stays_embedded']=browser.web is original and browser.host_container.superview()==parent and browser.window is None
                service.mount('questionnaire','default',dict(rect,width=420,height=450))
                time.sleep(.2)
                checks['reattached_visible']=not browser.host_container.isHidden()
                checks['reattached_same_page']=browser.web is original and '创建入口已打开' in client.call('read',{'site':'questionnaire'},scope)['text']
                service.mount('questionnaire','default',rect,lease_ms=350)
                time.sleep(.6)
                checks['orphaned_panel_hides_after_lease']=browser.host_container.isHidden() and browser.web is original and process.poll() is None
                service.mount('questionnaire','default',rect,lease_ms=500)
                time.sleep(.2)
                service.mount('questionnaire','default',dict(rect,x=650),lease_ms=1000)
                time.sleep(.5)
                checks['old_lease_keeps_renewed_panel_visible']=not browser.host_container.isHidden() and round(browser.host_container.frame().origin.x)==650
                service.mount('questionnaire','default',rect)
                time.sleep(.2)
                page=client.call('read',{'site':'questionnaire'},scope);field=next(v for v in page['items'] if v['role']=='input' and v['purpose']!='search')
                mode[0]='confirm';result=client.call('propose',dict(site='questionnaire',snapshot_id=page['snapshot_id'],ref=field['ref'],operation='fill',value='确认后标题'),scope)
                checks['confirm_mode_pending']=result['status']=='pending'
                time.sleep(2.3) # 确保真实状态轮询没有废弃操作快照。
                checks['status_poll_does_not_expire_card']=client.act(result['proposal_id'],scope,'apply')['status']=='applied'
                service.mount('questionnaire','default',rect,visible=False)
                time.sleep(.2)
                checks['hidden_readable']=any(v.get('value')=='确认后标题' for v in client.call('read',{'site':'questionnaire'},scope)['items'])
                checks['hidden_keeps_host_alive']=process.poll() is None
                AppHelper.callAfter(browser.show_primary);time.sleep(.2)
                checks['background_open_does_not_show']=browser.host_container.isHidden() and browser.window is None
        except Exception as exc:error.append(type(exc).__name__)
        finally:
            if broker:broker.close()
            if service:service.close()
            checks['host_adapter_shutdown_completed']=service is not None and service.processes['default'].poll()==0
            record={'passed':bool(checks) and all(checks.values()) and not error,'checks':checks,'synthetic_only':True,'error_types':error}
            print(json.dumps(record,ensure_ascii=False),flush=True)
            os._exit(0 if record['passed'] else 1)
    threading.Thread(target=test,daemon=True).start();AppHelper.runEventLoop()
    record={'passed':bool(checks) and all(checks.values()) and not error,'checks':checks,'synthetic_only':True,'error_types':error}
    print(json.dumps(record,ensure_ascii=False),flush=True)
    return 0 if record['passed'] else 1
if __name__=='__main__':os._exit(main())
