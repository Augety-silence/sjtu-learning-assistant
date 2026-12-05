"""隔离验证真实WKWebView下载、Cookie鉴权和腾讯文档官方ZIP；不打开第二份应用。"""
from pathlib import Path
import argparse
import io
import json
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if sys.platform!='darwin':parser.error('需要macOS原生WebKit。')
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    import AppKit
    import Foundation
    from sjtu_learning_assistant.mcp_packages import SetupPackages
    from sjtu_learning_assistant.mcp_setup_docs import public_doc_url
    from sjtu_learning_assistant.campus_web_macos import CampusBrowser
    from sjtu_learning_assistant.local_credential_store import LocalCredentialStore
    from sjtu_learning_assistant.unified_keychain import UnifiedKeychain
    body=io.BytesIO()
    with zipfile.ZipFile(body,'w') as z:z.writestr('fixture/README.md','authenticated-native-download')
    cookie_received=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_GET(self):
            if self.path=='/login':
                data=b'<title>Native login fixture</title><p>Logged in</p>'
                self.send_response(200);self.send_header('Content-Type','text/html')
                self.send_header('Set-Cookie','SESSION_FIXTURE=native-cookie-fixture; Path=/; HttpOnly; SameSite=Lax')
                self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
                return
            authenticated='SESSION_FIXTURE=native-cookie-fixture' in self.headers.get('Cookie','')
            cookie_received.append(authenticated)
            if not authenticated:self.send_response(401);self.end_headers();return
            self.send_response(200)
            self.send_header('Content-Type','application/zip')
            self.send_header('Content-Disposition','attachment; filename=fixture.zip')
            self.send_header('Content-Length',str(len(body.getvalue())))
            self.end_headers();self.wfile.write(body.getvalue())
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    fixture='http://127.0.0.1:'+str(server.server_port)+'/fixture.zip'
    def validate(url):return url if url==fixture else public_doc_url(url)
    report=dict(production_credentials_accessed=False,second_application_launched=False)
    app=AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyProhibited)
    browser=None
    try:
        with tempfile.TemporaryDirectory(prefix='sjtu-native-download-test-') as tmp:
            root=Path(tmp)
            (root/'campus-web-local-test.json').write_text(json.dumps({'session_cache':'local_test','web_access':'full'}))
            backend=UnifiedKeychain(native=LocalCredentialStore(root))
            with patch('sjtu_learning_assistant.unified_keychain.unified_backend',return_value=backend), \
                 patch('sjtu_learning_assistant.mcp_packages.public_doc_url',side_effect=validate), \
                 patch('sjtu_learning_assistant.campus_web_downloads.public_doc_url',side_effect=validate), \
                 patch('sjtu_learning_assistant.campus_web_downloads.public_address',side_effect=lambda host: '127.0.0.1' if host=='127.0.0.1' else __import__('sjtu_learning_assistant.mcp_setup_docs',fromlist=['public_address']).public_address(host)):
                browser=CampusBrowser(root,'default','web',controlled=True)
                browser.create_window(show=False)
                browser.event_stream=io.StringIO()
                login_url=fixture.rsplit('/',1)[0]+'/login'
                browser.web.loadRequest_(Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_(login_url)))
                def pump():Foundation.NSRunLoop.currentRunLoop().runUntilDate_(Foundation.NSDate.dateWithTimeIntervalSinceNow_(.05))
                deadline=time.monotonic()+5
                while browser.phase!='loaded' and time.monotonic()<deadline:pump()
                library=SetupPackages(root)
                def download(url):
                    row=library.create(url,'fixture-session');request=uuid.uuid4().hex
                    browser.downloads.begin(dict(request_id=request,download_id=row['download_id'],url=url))
                    deadline=time.monotonic()+65
                    while time.monotonic()<deadline:
                        pump()
                        for line in browser.event_stream.getvalue().splitlines():
                            try:value=json.loads(line)
                            except ValueError:continue
                            if value.get('request_id')==request:
                                result=value['result']
                                if result.get('error'):raise RuntimeError(result['error'])
                                return result
                    raise RuntimeError('原生下载没有完成回执。')
                local=download(fixture)
                report['native_cookie_authenticated']=bool(cookie_received and all(cookie_received))
                report['native_download_receipt']=local.get('status')=='downloaded' and local.get('bytes')==len(body.getvalue())
                report['downloaded_original_bytes']=library.downloaded(local['download_id'],'fixture-session').read_bytes()==body.getvalue()
                official=download('https://cdn.addon.tencentsuite.com/static/tencent-docs.zip')
                report['official_tencent_zip_downloaded']=official['package_kind']=='skill' and official['entry_files']==['tencent-docs/SKILL.md']
                report['official_archive_sha256']=official['sha256']
                report['no_save_dialog']=not bool(browser.download_paths)
                report['existing_page_not_replaced']=str(browser.web.URL().absoluteString())==login_url
                report['ok']=all(report[k] for k in ('native_cookie_authenticated','native_download_receipt','downloaded_original_bytes','official_tencent_zip_downloaded','no_save_dialog','existing_page_not_replaced'))
    finally:
        if browser:
            browser.stopping=True
            for window,_,_ in tuple(browser.views.values()):window.close()
            for view in tuple(browser.views):view.setNavigationDelegate_(None);view.setUIDelegate_(None)
        server.shutdown();server.server_close()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False))
    return 0 if report['ok'] else 1


if __name__=='__main__':raise SystemExit(main())
