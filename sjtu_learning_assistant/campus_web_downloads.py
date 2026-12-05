"""WKWebView下载回执：复用本机登录态，AI下载无需保存对话框。"""
import json
import time
from .mcp_packages import SetupPackages, MAX_DOWNLOAD_BYTES
from .mcp_setup_docs import public_doc_url, public_address
from urllib.parse import urlparse


class BrowserDownloads:
    def __init__(self, owner):
        self.owner=owner
        self.library=SetupPackages(owner.support_root)
        self.items={}

    def _reply(self, request, result):
        print(json.dumps({'request_id':request,'result':result},ensure_ascii=False),file=self.owner.event_stream,flush=True)

    def begin(self, value):
        from .external_mcp import MCPClientError
        from .campus_web_macos import Foundation, AppHelper
        request=value.get('request_id');identity=value.get('download_id')
        try:
            record=self.library.record(identity)
            url=public_doc_url(value.get('url'))
            public_address(urlparse(url).hostname)
            if record['source_url']!=url or record['status']!='downloading':raise MCPClientError('下载请求与登记记录不一致。')
            if self.owner.stopping or self.owner.clearing:raise MCPClientError('浏览器已关闭或正在清理。')
        except MCPClientError as error:
            self._reply(request,{'error':str(error),'category':'download'});return
        def started(download):
            if download is None:
                self.library.fail(identity)
                self._reply(request,{'error':'浏览器未创建下载任务。','category':'download'});return
            self.items[download]=(identity,request,time.monotonic()+60)
            download.setDelegate_(self.owner.delegate)
            AppHelper.callLater(.25,self.watch,download)
        native_request=Foundation.NSURLRequest.requestWithURL_(Foundation.NSURL.URLWithString_(url))
        self.owner.web.startDownloadUsingRequest_completionHandler_(native_request,started)

    def destination(self, download, response):
        from .external_mcp import MCPClientError
        from .campus_web_macos import Foundation
        if download not in self.items:return None
        identity,_,_=self.items[download]
        if hasattr(response,'statusCode') and response.statusCode() not in (200,206):
            self.failed(download,'浏览器下载返回HTTP '+str(response.statusCode())+'，请在官方页面完成登录或检查下载链接。')
            raise MCPClientError('下载未成功。')
        if response.expectedContentLength()>MAX_DOWNLOAD_BYTES:
            self.failed(download,'下载文件超过64MB。');raise MCPClientError('下载文件超过64MB。')
        return Foundation.NSURL.fileURLWithPath_(str(self.library.target(identity)))

    def redirect_allowed(self, request):
        try:
            url=public_doc_url(str(request.URL().absoluteString()))
            public_address(urlparse(url).hostname)
            return True
        except Exception:return False

    def watch(self, download):
        from .campus_web_macos import AppHelper
        item=self.items.get(download)
        if item is None:return
        identity,_,deadline=item;target=self.library.target(identity)
        if (target.exists() and target.stat().st_size>MAX_DOWNLOAD_BYTES) or time.monotonic()>deadline:
            self.failed(download,'浏览器下载超过大小或时间限制。')
            download.cancel_(lambda _:None);return
        AppHelper.callLater(.25,self.watch,download)

    def finished(self, download):
        from .external_mcp import MCPClientError
        item=self.items.pop(download,None)
        if item is None:return False
        identity,request,_=item
        try:result=self.library.complete(identity)
        except MCPClientError as error:result={'error':str(error),'category':'download'}
        self._reply(request,result);return True

    def failed(self, download, message='浏览器下载失败，请检查登录状态、官方链接与网络。'):
        item=self.items.pop(download,None)
        if item is None:return False
        identity,request,_=item;self.library.fail(identity)
        self._reply(request,{'error':message,'category':'download'});return True
