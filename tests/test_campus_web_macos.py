"""在受控对象上执行原 Mac 方法，核对只读核验与自动续跳的时序。"""
import ast
import io
import json
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest

from sjtu_learning_assistant.campus_web import SITES


@pytest.fixture
def library_browser():
    tree=ast.parse((Path(__file__).resolve().parents[1]/'sjtu_learning_assistant/campus_web_macos.py').read_text())
    cls=next(node for node in tree.body if isinstance(node,ast.ClassDef) and node.name=='CampusBrowser')
    methods=[node for node in cls.body if isinstance(node,ast.FunctionDef) and node.name in {'resume_sso','probe_status','automation'}]
    namespace=dict(__name__='sjtu_learning_assistant.campus_web_macos_test',__package__='sjtu_learning_assistant',
        json=json,Path=Path,urlsplit=urlsplit,SITES=SITES,AppHelper=SimpleNamespace(callLater=Mock()),
        Foundation=SimpleNamespace(NSURLRequest=SimpleNamespace(requestWithURL_=lambda url:url),
            NSURL=SimpleNamespace(URLWithString_=lambda url:url)))
    exec(compile(ast.Module(body=methods,type_ignores=[]),'<native-mac-library-sso>','exec'),namespace)
    pending=[]
    view=SimpleNamespace(URL=lambda:SimpleNamespace(absoluteString=lambda:'https://libseat.sjtu.edu.cn/'),
        loadRequest_=Mock(),callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_=lambda source,args,frame,world,completed:pending.append((args['request'],completed)))
    owner=SimpleNamespace(web=view,site='library_seat',phase='loaded',auth='unknown',stopping=False,clearing=False,
        rpc_busy=False,session_generation=0,navigation_generation=0,sso_revision=0,sso_attempts={},
        automation_world=object(),emit=Mock())
    namespace['__file__']=str(Path(__file__).resolve().parents[1]/'sjtu_learning_assistant/campus_web_macos.py')
    owner.event_stream=io.StringIO()
    for name in ['resume_sso','probe_status','automation']:setattr(owner,name,MethodType(namespace[name],owner))
    return owner,view,pending


@pytest.mark.parametrize('readonly_state', ['needs_login', 'network_error'])
def test_library_readonly_then_auto_resumes_once_after_pending_probe(library_browser,readonly_state):
    owner,view,pending=library_browser
    owner.probe_status();owner.resume_sso(view);owner.resume_sso(view)
    assert len(pending)==1 and pending[0][0]=={'allow_login':False}
    result=json.dumps({'state':'needs_login'}) if readonly_state=='needs_login' else None
    error=None if readonly_state=='needs_login' else RuntimeError('synthetic-network')
    pending[0][1](result,error)
    assert len(pending)==2 and pending[1][0]=={'allow_login':True}
    assert not owner.sso_attempts and getattr(owner,'library_auth_probe_url',None) is None
    view.loadRequest_.assert_not_called()
    owner.probe_status();owner.resume_sso(view)
    pending[1][1](json.dumps({'state':'continuing','address':'https://libseat.sjtu.edu.cn/authcenter/toLoginPage'}),None)
    assert len(pending)==2 and owner.sso_attempts['library_seat']==1
    view.loadRequest_.assert_called_once_with('https://libseat.sjtu.edu.cn/authcenter/toLoginPage')


@pytest.mark.parametrize('changed', [None, 'session_generation', 'navigation_generation'])
def test_library_recovery_native_callback_preserves_newer_page(library_browser, changed):
    owner,view,pending=library_browser
    owner.auth='needs_login'
    owner.automation(dict(request_id='a'*32,site='library_seat',
                          arguments=dict(operation='facilities_booking_request',action='find')))
    if changed:setattr(owner,changed,getattr(owner,changed)+1)
    pending[0][1](json.dumps(dict(status='monitoring',auth_verified=True)),None)
    result=json.loads(owner.event_stream.getvalue())['result']
    assert owner.auth==('needs_login' if changed else 'signed_in')
    assert result.get('category')==('cancelled' if changed else None)


def test_library_readonly_needs_login_does_not_cache_before_later_auto(library_browser):
    owner,view,pending=library_browser
    owner.probe_status();pending[0][1](json.dumps({'state':'needs_login'}),None)
    assert owner.auth=='needs_login' and getattr(owner,'library_auth_probe_url',None) is None
    owner.resume_sso(view)
    assert len(pending)==2 and pending[1][0]=={'allow_login':True} and not owner.sso_attempts


def test_library_readonly_signed_in_discards_waiting_auto(library_browser):
    owner,view,pending=library_browser
    owner.probe_status();owner.resume_sso(view);pending[0][1](json.dumps({'state':'signed_in'}),None)
    owner.resume_sso(view)
    assert len(pending)==1 and owner.auth=='signed_in' and owner.library_sso_auto_pending is None
    view.loadRequest_.assert_not_called()


@pytest.mark.parametrize('generation_field', ['session_generation', 'navigation_generation', 'sso_revision'])
def test_library_waiting_auto_is_discarded_after_generation_changes(library_browser,generation_field):
    owner,view,pending=library_browser
    owner.probe_status();owner.resume_sso(view)
    setattr(owner,generation_field,getattr(owner,generation_field)+1)
    pending[0][1](json.dumps({'state':'needs_login'}),None)
    assert len(pending)==1 and owner.auth=='unknown' and owner.library_sso_auto_pending is None
    view.loadRequest_.assert_not_called()
