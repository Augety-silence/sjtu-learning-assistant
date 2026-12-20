"""原生独立业务页面：账户复用、页面隔离及误投请求回归。"""
import ast
import io
import json
import os
import sys
import threading
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest

from sjtu_learning_assistant import campus_web_windows as windows
from sjtu_learning_assistant.campus_web import SITES, address_target, navigation_kind, store_identifier, validate_profile, validate_site


@pytest.fixture
def mac_methods(monkeypatch):
    path = Path(__file__).resolve().parents[1] / 'sjtu_learning_assistant/campus_web_macos.py'
    tree = ast.parse(path.read_text())
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'CampusBrowser')
    names = {'__init__', 'accepts_context', 'handle', 'open_site', 'emit', 'clear', 'automation', 'restore_session'}
    methods = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in names]
    stores = []
    foundation = SimpleNamespace(NSUUID=SimpleNamespace(alloc=lambda: SimpleNamespace(initWithUUIDString_=lambda value: value)),
        NSDate=SimpleNamespace(dateWithTimeIntervalSince1970_=lambda value: value))
    webkit = SimpleNamespace(WKWebsiteDataStore=SimpleNamespace(
        dataStoreForIdentifier_=lambda identity: stores.append(identity) or Mock(),
        nonPersistentDataStore=Mock(), allWebsiteDataTypes=lambda: {'all'}),
        WKContentWorld=SimpleNamespace(worldWithName_=lambda name: object()))
    fake_sso = SimpleNamespace(CampusSSOService=lambda root: SimpleNamespace(generation=lambda: 1, close=lambda: None))
    monkeypatch.setitem(sys.modules, 'sjtu_learning_assistant.campus_sso', fake_sso)
    monkeypatch.setitem(sys.modules, 'sjtu_learning_assistant.campus_web_downloads', SimpleNamespace(BrowserDownloads=lambda owner: Mock()))
    namespace = dict(__name__='sjtu_learning_assistant.native_context_test', __package__='sjtu_learning_assistant',
        __file__=str(path), json=json, os=os, sys=sys, threading=threading, Path=Path, urlsplit=urlsplit,
        SITES=SITES, address_target=address_target, navigation_kind=navigation_kind,
        store_identifier=store_identifier, validate_profile=validate_profile, validate_site=validate_site,
        Foundation=foundation, WebKit=webkit, CampusWebDelegate=Mock(), AppHelper=SimpleNamespace(callLater=Mock()))
    exec(compile(ast.Module(body=methods, type_ignores=[]), '<native-mac-context>', 'exec'), namespace)
    return namespace, stores


def test_mac_contexts_have_separate_native_storage_and_same_account_cache(mac_methods, tmp_path):
    namespace, stores = mac_methods
    cache = SimpleNamespace(local_test=False)
    first, second, alternate = SimpleNamespace(), SimpleNamespace(), SimpleNamespace()
    for owner, profile, site in ((first, 'default', 'library_seat'), (second, 'default', 'transcribe'),
                                 (alternate, 'secondary', 'library_seat')):
        namespace['__init__'](owner, tmp_path, profile, site, controlled=True, session_cache=cache, context=site)
    assert len(set(stores)) == 3
    assert first.session_cache is second.session_cache is cache
    assert first.profile == second.profile == 'default' and alternate.profile == 'secondary'
    assert first.store is not second.store and first.web is None and second.web is None
    legacy = SimpleNamespace()
    namespace['__init__'](legacy, tmp_path, 'default', 'library_seat', session_cache=cache)
    assert stores[-1] == store_identifier(tmp_path, 'default')


@pytest.mark.parametrize('platform', ['mac', 'windows'])
def test_invalid_native_context_fails_before_bootstrap(platform, mac_methods, tmp_path):
    namespace, stores = mac_methods
    init = namespace['__init__'] if platform == 'mac' else windows.WindowsCampusBrowser.__init__
    with pytest.raises(ValueError):
        init(SimpleNamespace(), tmp_path, 'default', 'library_seat', context='transcribe')
    with pytest.raises(ValueError):
        init(SimpleNamespace(), tmp_path, 'default', 'library_seat', context='../private')
    assert not stores


@pytest.mark.parametrize('platform', ['mac', 'windows'])
def test_foreign_business_commands_preserve_native_page_and_busy_request(platform, mac_methods):
    namespace, _ = mac_methods
    owner = SimpleNamespace(context='library_seat', site='library_seat', rpc_busy=True,
        event_stream=io.StringIO(), core=Mock(), web=Mock(), cancel_canvas_connection=Mock())
    if platform == 'mac':
        owner.accepts_context = MethodType(namespace['accepts_context'], owner)
        handle = MethodType(namespace['handle'], owner)
    else:
        owner.accepts_context = MethodType(windows.WindowsCampusBrowser.accepts_context, owner)
        owner._reply = lambda identity, result: print(json.dumps(dict(request_id=identity, result=result)), file=owner.event_stream)
        handle = MethodType(windows.WindowsCampusBrowser._handle, owner)
    for command in (
        dict(command='open', site='transcribe'),
        dict(command='automation', site='transcribe'),
        dict(command='navigate', site='library_seat', action='url', url=SITES['transcribe'][1]),
        dict(command='canvas_connect'),
    ):
        handle(dict(command, request_id='a' * 32))
    results = [json.loads(line)['result'] for line in owner.event_stream.getvalue().splitlines()]
    assert len(results) == 4 and all(row['category'] == 'conflict' and row['submitted'] is False for row in results)
    assert owner.site == 'library_seat' and owner.rpc_busy
    owner.cancel_canvas_connection.assert_not_called()
    assert not owner.web.mock_calls and not owner.core.mock_calls


@pytest.mark.parametrize('platform', ['mac', 'windows'])
def test_generic_context_allows_valid_public_urls_without_retargeting_business(platform, mac_methods):
    namespace, _ = mac_methods
    accepts = namespace['accepts_context'] if platform == 'mac' else windows.WindowsCampusBrowser.accepts_context
    owner = SimpleNamespace(context='web', site='web')
    for url in ('https://example.org/form', SITES['library_seat'][1]):
        assert accepts(owner, dict(command='navigate', site='web', action='url', url=url))
    assert not accepts(owner, dict(command='navigate', site='web', action='url', url='file:///private'))
    assert not accepts(owner, dict(command='automation', site='library_seat'))
    assert owner.context == owner.site == 'web'


def test_mac_background_context_survives_other_business_navigation(mac_methods):
    namespace, _ = mac_methods
    current = Mock()
    current.URL.return_value.absoluteString.return_value = SITES['transcribe'][1]
    owner = SimpleNamespace(context='library_seat', site='library_seat', web=current, views={},
        clearing=False, profile='default', controlled=False, cloud_cookie_polling=False)
    namespace['emit'](owner, 'loaded', current)
    assert owner.site == 'library_seat'


def test_mac_context_clear_removes_its_store_without_clearing_shared_cache_again(mac_methods):
    namespace, _ = mac_methods
    store, view, cache = Mock(), Mock(), Mock()
    owner = SimpleNamespace(cancel_canvas_connection=Mock(), clearing=False, sso_revision=0,
        sso_scan_pending=False, session_generation=0, session_cache=cache, emit=Mock(), web=view,
        views={view: (None, None, None)}, store=store, shutdown=Mock())
    namespace['clear'](owner, clear_account_session=False)
    cache.clear.assert_not_called()
    view.stopLoading.assert_called_once()
    view.loadHTMLString_baseURL_.assert_called_once_with('', None)
    assert owner.clearing and owner.session_generation == 1
    completed = store.removeDataOfTypes_modifiedSince_completionHandler_.call_args.args[-1]
    completed()
    owner.shutdown.assert_called_once()


@pytest.mark.parametrize('platform', ['mac', 'windows'])
def test_native_business_requests_can_both_be_in_flight_and_finish_independently(platform, mac_methods):
    namespace, _ = mac_methods
    pending, owners = [], []
    for site in ('library_seat', 'library_space'):
        owner = SimpleNamespace(context=site, site=site, rpc_busy=False, clearing=False, stopping=False,
            phase='loaded', session_generation=0, navigation_generation=0, event_stream=io.StringIO(),
            canvas_private_navigation=False, automation_world=object())
        if platform == 'mac':
            owner.web = Mock()
            owner.web.URL.return_value.absoluteString.return_value = SITES[site][1]
            owner.web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_ = (
                lambda source, args, frame, world, completed: pending.append(completed))
            owner.automation = MethodType(namespace['automation'], owner)
        else:
            owner._valid_identity = windows.WindowsCampusBrowser._valid_identity
            owner.current_url = lambda site=site: SITES[site][1]
            owner._reply = lambda identity, result, stream=owner.event_stream: print(
                json.dumps(dict(request_id=identity, result=result)), file=stream)
            owner.evaluate_fixed = lambda source, args, completed, **kwargs: pending.append(completed)
            owner.automation = MethodType(windows.WindowsCampusBrowser.automation, owner)
        operation = 'library_request' if site == 'library_seat' else 'facilities_request'
        owner.automation(dict(request_id=str(len(owners)) * 32, site=site,
            arguments=dict(operation=operation, action='bookings')))
        owners.append(owner)
    assert len(pending) == 2 and all(owner.rpc_busy for owner in owners)
    owners[0].automation(dict(request_id='c' * 32, site='library_seat',
        arguments=dict(operation='library_request', action='bookings')))
    assert len(pending) == 2 and all(owner.rpc_busy for owner in owners)
    pending[1](json.dumps(dict(status='ready')), None)
    assert owners[0].rpc_busy and not owners[1].rpc_busy
    pending[0](json.dumps(dict(status='ready')), None)
    assert not any(owner.rpc_busy for owner in owners)
    assert len(owners[0].event_stream.getvalue().splitlines()) == 2
    assert len(owners[1].event_stream.getvalue().splitlines()) == 1


def test_mac_unopened_store_is_cleared_before_account_session_restore(mac_methods, tmp_path):
    from sjtu_learning_assistant.campus_web_storage_epoch import NativeStorageEpoch
    namespace, _ = mac_methods
    account = {'epoch': 1}
    cache = SimpleNamespace(load=lambda: [], account_epoch=lambda: account['epoch'])
    guard = NativeStorageEpoch(tmp_path, store_identifier(tmp_path, 'secondary', context='library_seat'), cache)
    steps = []
    store = SimpleNamespace(httpCookieStore=lambda: SimpleNamespace(getAllCookies_=lambda callback: callback([])),
        removeDataOfTypes_modifiedSince_completionHandler_=lambda types, date, completed: (steps.append('clear'), completed()))
    owner = SimpleNamespace(storage_epoch=guard, session_generation=0, session_cache=cache,
        support_root=tmp_path, profile='secondary', campus_login_generation=0, stopping=False, clearing=False,
        store=store, cookie_rows=lambda cookies: [], session_ready=False, session_pending_site=None,
        session_pending_navigation=None, checkpoint_session=lambda: steps.append('ready'), emit=Mock(), web=Mock())
    namespace['threading'] = SimpleNamespace(Thread=lambda target, **kwargs: SimpleNamespace(start=target))
    namespace['AppHelper'] = SimpleNamespace(callAfter=lambda callback, *args: callback(*args))
    namespace['restore_session'](owner)
    assert steps == ['clear', 'ready'] and owner.session_ready
    assert guard.path.read_bytes() == b'1'
    steps.clear()
    namespace['restore_session'](owner)
    assert steps == ['ready']
