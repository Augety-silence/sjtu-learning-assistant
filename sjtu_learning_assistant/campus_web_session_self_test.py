"""隔离的真机 WebKit 会话缓存原理测试，全部使用合成会话。"""
from pathlib import Path
import json
import os
import tempfile
import threading
import time


def require(condition):
    if not condition:raise AssertionError('原生会话验证失败')


def run():
    from .campus_web import available
    if not available():return 2
    import AppKit,Foundation
    from PyObjCTools import AppHelper
    from cryptography.fernet import Fernet
    from .campus_web_session import CampusSessionCache
    from .campus_web_macos import CampusBrowser
    app=AppKit.NSApplication.sharedApplication();app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyProhibited)
    result={'passed':False,'synthetic_only':True,'checks':{}};checks=result['checks']
    def test():
        try:
            with tempfile.TemporaryDirectory(prefix='sjtu-campus-session-test-') as temporary:
                root=Path(temporary);key=Fernet.generate_key();calls=[];browsers=[]
                def key_provider(account):calls.append(account);return key
                def main(fn):
                    event=threading.Event();value=[]
                    def apply():
                        try:value.append(fn())
                        except Exception as e:value.append(e)
                        event.set()
                    AppHelper.callAfter(apply);require(event.wait(12))
                    if isinstance(value[0],Exception):raise value[0]
                    return value[0]
                def ready(b):
                    deadline=time.monotonic()+12
                    while not b.session_ready:
                        require(time.monotonic()<deadline);time.sleep(.03)
                def create():
                    cache=CampusSessionCache(root,'default',key_provider=key_provider)
                    cache.local_test=True  # 验证测试模式的新原生Store，凭据仍为合成值。
                    b=CampusBrowser(root,'default','questionnaire',controlled=True,session_cache=cache)
                    b.event_stream=open(os.devnull,'w');b.on_host_shutdown=lambda:None;b.create_window(show=False)
                    browsers.append(b);return b
                first=main(create);ready(first)
                events=[threading.Event(),threading.Event()]
                def set_cookies():
                    for index,(domain,name,value,http_only) in enumerate([('wj.sjtu.edu.cn','SYNTHETIC_SESSION','synthetic-native-session',True),('pan.sjtu.edu.cn','USER_TOKEN','synthetic-native-cloud',False)]):
                        props={Foundation.NSHTTPCookieDomain:domain,Foundation.NSHTTPCookiePath:'/',Foundation.NSHTTPCookieName:name,Foundation.NSHTTPCookieValue:value,Foundation.NSHTTPCookieSecure:'TRUE'}
                        if http_only:props['HttpOnly']='TRUE'
                        cookie=Foundation.NSHTTPCookie.cookieWithProperties_(props);require(cookie is not None)
                        first.store.httpCookieStore().setCookie_completionHandler_(cookie,events[index].set)
                main(set_cookies);require(all(e.wait(10) for e in events))
                saved=threading.Event();main(lambda:first.checkpoint_session(saved.set));require(saved.wait(12))
                checks['real_webkit_cookies_saved']=len(first.session_cache.rows)==2
                checks['cache_ciphertext_excludes_credentials']=all(token not in first.session_cache.path.read_bytes() for token in (b'synthetic-native-session',b'synthetic-native-cloud'))
                checks['one_key_authorization_for_repeated_checkpoints']=len(calls)==1
                main(first.hide_primary);checks['hidden_browser_keeps_session']=first.placement=='hidden' and not first.stopping
                from .campus_web_native_host import NativeCampusProcess,EventPipe
                process=NativeCampusProcess.__new__(NativeCampusProcess)
                process.browser=first;process.returncode=None;process.closing=False;process.done=threading.Event();process.stdout=EventPipe()
                first.on_host_shutdown=process.complete
                def close_and_wait():
                    process.finish()
                    return process.wait(timeout=10)
                checks['main_thread_shutdown_wait_allows_cookie_flush']=main(close_and_wait)==0
                checks['shutdown_finishes_after_cache_flush']=first.session_cache.state=='saved'
                # 删除WebKit中的会话，验证第二个实例确实从加密缓存恢复，而非残留Store。
                deleted=threading.Event()
                def erase(cookies):
                    count=[len(cookies)]
                    if not cookies:deleted.set();return
                    def done():
                        count[0]-=1
                        if count[0]==0:deleted.set()
                    for cookie in cookies:first.store.httpCookieStore().deleteCookie_completionHandler_(cookie,done)
                main(lambda:first.store.httpCookieStore().getAllCookies_(erase));require(deleted.wait(12))
                second=main(create);ready(second)
                checks['private_store_avoids_system_cookie_keychain']=not first.store.isPersistent() and not second.store.isPersistent()
                received=threading.Event();current=[]
                def inspect(cookies):current.extend(cookies);received.set()
                main(lambda:second.store.httpCookieStore().getAllCookies_(inspect));require(received.wait(12))
                values={str(c.name()):c for c in current}
                checks['session_only_cookie_recovered_after_webkit_loss']='SYNTHETIC_SESSION' in values and str(values['SYNTHETIC_SESSION'].value())=='synthetic-native-session'
                checks['http_only_and_secure_preserved']=bool(values['SYNTHETIC_SESSION'].isHTTPOnly()) and bool(values['SYNTHETIC_SESSION'].isSecure())
                checks['cloud_cookie_recovered_without_copying_token']=str(values['USER_TOKEN'].value())=='synthetic-native-cloud'
                checks['no_cookie_values_in_status']='synthetic-native' not in json.dumps(second.session_cache.status())
                def evaluate(script):
                    event=threading.Event();value=[]
                    def completed(result,error):value.append((result,error));event.set()
                    main(lambda:second.web.evaluateJavaScript_inFrame_inContentWorld_completionHandler_('JSON.stringify('+script.rstrip(';')+')',None,second.automation_world,completed))
                    require(event.wait(12));require(value[0][1] is None)
                    return json.loads(str(value[0][0]))
                # 真正的 WebKit SPA 延迟渲染，校验固定登录入口只执行一次。
                html="""<!doctype html><meta charset='utf-8'><input type='password' value='synthetic-do-not-touch'><script>
                document.body.dataset.syntheticLoginClicks='0';setTimeout(()=>{const e=document.createElement('div');e.innerText='开始使用';e.style.cursor='pointer';e.onclick=()=>document.body.dataset.syntheticLoginClicks=String(Number(document.body.dataset.syntheticLoginClicks)+1);document.body.append(e)},700);
                </script>"""
                main(lambda:second.web.loadHTMLString_baseURL_(html,Foundation.NSURL.URLWithString_('https://wj.sjtu.edu.cn/user/login')))
                deadline=time.monotonic()+12;clicks=0
                while clicks==0 and time.monotonic()<deadline:
                    time.sleep(.1);clicks=evaluate('Number(document.body.dataset.syntheticLoginClicks||0)')
                checks['delayed_spa_login_entry_resumed']=clicks==1
                result['synthetic_login_diagnostic']={'clicks':int(clicks),'attempts':sum(second.sso_attempts.values()),'pending':second.sso_scan_pending,'phase':second.phase}
                main(lambda:second.resume_sso(second.web));time.sleep(.6)
                checks['login_resume_does_not_repeat_or_touch_password']=bool(evaluate("Number(document.body.dataset.syntheticLoginClicks)===1&&document.querySelector('input').value==='synthetic-do-not-touch'"))
                main(lambda:second.web.loadHTMLString_baseURL_('<!doctype html><body></body>',Foundation.NSURL.URLWithString_('https://wj.sjtu.edu.cn/questionnaire/list')))
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    if bool(evaluate("location.pathname==='/questionnaire/list'&&document.readyState==='complete'")):break
                    time.sleep(.1)
                source=second.automation_source.replace('CAMPUS_ARGS',json.dumps({'operation':'read'}))
                empty=json.loads(str(evaluate(source)))
                checks['empty_protected_route_is_loading_not_ready']=empty['status']=='loading' and not empty['items']
                cleared=threading.Event();second.on_host_shutdown=cleared.set;main(second.clear);require(cleared.wait(12))
                checks['explicit_clear_removes_encrypted_cache']=not second.session_cache.path.exists()
                for b in browsers:b.event_stream.close()
            result['passed']=bool(checks) and all(checks.values())
        except Exception as error:
            import traceback
            result['error_type']=type(error).__name__
            result['synthetic_test_traceback']=traceback.format_exc()
        finally:
            print(json.dumps(result,ensure_ascii=False),flush=True)
            os._exit(0 if result['passed'] else 1)
    threading.Thread(target=test,daemon=True).start();AppHelper.runEventLoop()
    print(json.dumps(result,ensure_ascii=False),flush=True);return 0 if result['passed'] else 1

if __name__=='__main__':os._exit(run())
