"""为新的本机配置分配独立持久网页存储，旧主线沿用原存储。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import uuid

PROFILE_NAME = 'desktop-webview-profile.json'
_installed_root = None


def desktop_store_identity(root):
    from .local_credential_store import validated_local_root
    root = validated_local_root(root)
    marker = root / PROFILE_NAME
    if marker.is_symlink():
        raise ValueError('网页存储配置不可用，原配置已保留。')
    if marker.exists():
        if marker.stat().st_size > 512:
            raise ValueError('网页存储配置不可用，原配置已保留。')
        try:
            data = json.loads(marker.read_text())
            if type(data) is not dict or set(data) != {'version', 'store'} or data['version'] != 1:
                raise ValueError()
            identity = data['store']
            if identity != 'legacy':
                if type(identity) is not str or str(uuid.UUID(identity)) != identity:
                    raise ValueError()
            return None if identity == 'legacy' else identity
        except (ValueError, TypeError, AttributeError):
            raise ValueError('网页存储配置不可用，原配置已保留。') from None
    # 有正式历史数据库的旧安装继续使用原 WebKit 存储，不迁移或清除网页登录态。
    identity = 'legacy' if (root / 'data' / 'app.db').is_file() else str(uuid.uuid4())
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix='.desktop-webview-', dir=root)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump({'version': 1, 'store': identity}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        if marker.is_symlink():
            raise ValueError('网页存储配置不可用，原配置已保留。')
        os.replace(temporary, marker)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return None if identity == 'legacy' else identity


def install_desktop_web_storage(root):
    """必须在创建 pywebview 主窗口之前调用；不会清理默认 WebKit 存储。"""
    import sys
    if sys.platform != 'darwin':
        return False
    from .local_credential_store import validated_local_root
    root = validated_local_root(root)
    global _installed_root
    if _installed_root is not None:
        if _installed_root != root:
            raise RuntimeError('网页存储已绑定当前配置。')
        return True
    identity = desktop_store_identity(root)
    if identity is None:
        return False
    import WebKit
    if not hasattr(WebKit.WKWebsiteDataStore, 'dataStoreForIdentifier_'):
        raise RuntimeError('独立配置的网页存储需要 macOS 14 或以上。')
    import objc
    from Foundation import NSUUID
    from webview.platforms.cocoa import BrowserView
    identifier = NSUUID.alloc().initWithUUIDString_(identity)
    datastore = WebKit.WKWebsiteDataStore.dataStoreForIdentifier_(identifier)

    host = BrowserView.WebKitHost
    def initialize_host(self, frame):
        configuration = WebKit.WKWebViewConfiguration.alloc().init()
        configuration.setWebsiteDataStore_(datastore)
        return objc.super(host, self).initWithFrame_configuration_(frame, configuration)

    # 保留原类，避免库中 super(BrowserView.WebKitHost, self) 的父类链改变。
    host.initWithFrame_ = objc.selector(initialize_host, selector=b'initWithFrame:',
        signature=host.initWithFrame_.signature)

    def ensure_store(instance):
        actual = instance.webview.configuration().websiteDataStore()
        if str(actual.identifier().UUIDString()).lower() != identity:
            raise RuntimeError('独立网页存储没有正确初始化。')
        instance.datastore = actual

    original_url, original_html = BrowserView.load_url, BrowserView.load_html
    def load_url(instance, *args, **kwargs):
        ensure_store(instance)
        return original_url(instance, *args, **kwargs)
    def load_html(instance, *args, **kwargs):
        ensure_store(instance)
        return original_html(instance, *args, **kwargs)
    BrowserView.load_url, BrowserView.load_html = load_url, load_html
    _installed_root = root
    return True
