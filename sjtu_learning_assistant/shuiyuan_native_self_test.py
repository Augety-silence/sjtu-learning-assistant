"""水源生产传输的隔离WebKit验证；所有数据与认证均为合成值。"""
from pathlib import Path
import json
import os
import tempfile
import threading
import time


def run():
    from .campus_web import available, CampusWebService, CampusWebError
    if not available(): return 2
    import AppKit, Foundation
    from PyObjCTools import AppHelper
    from cryptography.fernet import Fernet
    from .campus_web_session import CampusSessionCache
    from .campus_web_macos import CampusBrowser
    from .campus_web_native_host import NativeCampusProcess, CommandPipe, EventPipe

    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyProhibited)
    result = {'passed': False, 'synthetic_only': True, 'checks': {}}
    checks = result['checks']

    def main(fn):
        ready = threading.Event(); values = []
        def call():
            try: values.append(fn())
            except Exception as exc: values.append(exc)
            ready.set()
        AppHelper.callAfter(call)
        if not ready.wait(15): raise AssertionError('main_thread_timeout')
        if isinstance(values[0], Exception): raise values[0]
        return values[0]

    def test():
        web = None
        try:
            with tempfile.TemporaryDirectory(prefix='sjtu-shuiyuan-webkit-', dir='/private/tmp') as temp:
                root = Path(temp); key = Fernet.generate_key()
                process = NativeCampusProcess.__new__(NativeCampusProcess)
                process.returncode = None; process.closing = False; process.done = threading.Event()
                process.stdout = EventPipe(); process.stdin = CommandPipe(process)
                def create():
                    cache = CampusSessionCache(root, 'default', key_provider=lambda _: key)
                    cache.local_test = True
                    browser = CampusBrowser(root, 'default', 'community', controlled=True, session_cache=cache)
                    browser.event_stream = process.stdout
                    browser.on_host_shutdown = process.complete
                    browser.create_window(show=False)
                    process.browser = browser
                    return browser
                browser = main(create)
                web = CampusWebService(root, supported=True)
                web.processes['default'] = process
                threading.Thread(target=web._read_events, args=('default', process), daemon=True).start()
                deadline = time.monotonic() + 15
                while not browser.session_ready:
                    if time.monotonic() > deadline: raise AssertionError('session_ready_timeout')
                    time.sleep(.03)
                main(lambda: browser.web.loadHTMLString_baseURL_(
                    '<!doctype html><meta charset="utf-8"><body>合成水源页面</body>',
                    Foundation.NSURL.URLWithString_('https://shuiyuan.sjtu.edu.cn/')))
                deadline = time.monotonic() + 15
                while web.states.get('default', {}).get('phase') != 'loaded':
                    if time.monotonic() > deadline: raise AssertionError('page_load_timeout')
                    time.sleep(.03)

                def evaluate(source):
                    ready = threading.Event(); values = []
                    def completed(value, error):
                        values.append((value, error)); ready.set()
                    main(lambda: browser.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_(
                        source, {}, None, browser.automation_world, completed))
                    if not ready.wait(15) or values[0][1] is not None: raise AssertionError('evaluation_failed')
                    return values[0][0]
                setup = """
globalThis.__syntheticPaths=[];
globalThis.__syntheticCredential=crypto.randomUUID();
globalThis.fetch=async(path,options)=>{
  __syntheticPaths.push(path);
  if(options.method!=='GET'||options.credentials!=='same-origin')throw Error('write_forbidden');
  if(globalThis.__syntheticPending&&path!=='/session/current.json')
    return await new Promise((resolve,reject)=>options.signal.addEventListener('abort',()=>reject(Error('aborted'))));
  let data=path==='/session/current.json'?{current_user:{id:7,username:'synthetic-private-account'},user_api_key:globalThis.__syntheticCredential}:
    path.startsWith('/latest.json')?{topic_list:{topics:Array.from({length:30},(_,i)=>({id:i+1,title:'合成课程'+(i+1),posters:[{user_id:7}],created_at:'2026-12-08T00:00:00Z'})),more_topics_url:'/latest?page=1'},users:[{id:7,username:'student'}]}:
    path.startsWith('/search.json')?{topics:[{id:3,title:'合成课程'}],posts:[{topic_id:3,username:'student',blurb:'合成搜索结果'}],grouped_search_result:{more_full_page_results:false}}:
    path==='/t/3.json'?{id:3,title:'合成课程',created_at:'2026-12-08T00:00:00Z',post_stream:{stream:[1,1,2,3],posts:[{id:1,topic_id:3,post_number:1,username:'student',cooked:'<p>合成正文</p>',created_at:'2026-12-08T00:00:00Z'}]}}:
    {post_stream:{posts:[{id:2,topic_id:3,post_number:2,username:'student',cooked:'隐藏',hidden:true},{id:3,topic_id:3,post_number:3,username:'student',cooked:'<p>合成回复</p>',created_at:'2026-12-08T00:00:00Z'}]}};
  return new Response(JSON.stringify(data),{headers:{'Content-Type':'application/json','Set-Cookie':'synthetic-private-token'}});
};
return true;
"""
                evaluate(setup)
                synthetic_credential = str(evaluate('return globalThis.__syntheticCredential;'))
                status = web.rpc('community', 'default', {'operation': 'shuiyuan_request', 'action': 'status'})
                checks['native_authorization_is_structured'] = status == {'status': 'ok', 'authorized': True}
                first = web.rpc('community', 'default', {'operation': 'shuiyuan_request', 'action': 'list', 'page': 0, 'offset': 0, 'limit': 20})
                last = web.rpc('community', 'default', {'operation': 'shuiyuan_request', 'action': 'list', 'page': 0, 'offset': first['next_offset'], 'limit': 20})
                checks['native_pagination_retains_all_30'] = len(first['topics']) == 20 and len(last['topics']) == 10 and last['next_page'] == 1
                search = web.rpc('community', 'default', {'operation': 'shuiyuan_request', 'action': 'search', 'query': '课程', 'page': 1, 'offset': 0, 'limit': 20})
                checks['native_search_preserves_source'] = search['topics'][0]['author'] == 'student' and search['topics'][0]['url'].endswith('/3')
                read = web.rpc('community', 'default', {'operation': 'shuiyuan_request', 'action': 'read', 'topic_id': 3, 'offset': 0, 'limit': 20})
                checks['native_stream_deduplicates_and_hides'] = [p['post_id'] for p in read['posts']] == [1, 3] and read['missing_posts'] == 1
                checks['native_result_excludes_credentials'] = 'synthetic-private' not in json.dumps([status, first, last, search, read]) and synthetic_credential not in json.dumps([status, first, last, search, read])
                evaluate('globalThis.__syntheticPending=true;return true;')
                cancel = threading.Event(); threading.Timer(.4, cancel.set).start()
                try:
                    web.rpc('community', 'default', {'operation': 'shuiyuan_request', 'action': 'list', 'page': 0, 'offset': 0, 'limit': 20}, cancel_check=cancel.is_set)
                    checks['native_cancel_returns_cancelled'] = False
                except CampusWebError as exc:
                    checks['native_cancel_returns_cancelled'] = exc.category == 'cancelled'
                time.sleep(.3)
                checks['native_cancel_releases_pending_and_controller'] = not web.pending and evaluate('return globalThis.__sjtuShuiyuanReads.size;') == 0
                checks['native_window_remained_hidden'] = browser.placement == 'hidden'
                main(lambda: web.close())
                checks['native_shutdown_releases_process'] = process.poll() == 0
            result['passed'] = bool(checks) and all(checks.values())
        except Exception as exc:
            result['error_type'] = type(exc).__name__
            import traceback
            result['synthetic_traceback'] = traceback.format_exc()
        finally:
            print(json.dumps(result, ensure_ascii=False), flush=True)
            os._exit(0 if result['passed'] else 1)

    threading.Thread(target=test, daemon=True).start()
    AppHelper.runEventLoop()
    return 0 if result['passed'] else 1


if __name__ == '__main__': os._exit(run())
