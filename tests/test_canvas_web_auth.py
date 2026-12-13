import json
import httpx
import pytest
from sjtu_learning_assistant.canvas_web_auth import (
    CANVAS_ORIGIN, CANVAS_SETTINGS, CanvasWebAuth, CanvasWebAuthError,
    CanvasWebConnection, safe_canvas_address, validate_session_url,
)


def auth_for(handler, token='synthetic-api-token'):
    return CanvasWebAuth(token_loader=lambda: token,
        client_factory=lambda value: httpx.Client(base_url=CANVAS_ORIGIN,
            headers={'Authorization': 'Bearer ' + value},
            transport=httpx.MockTransport(handler), follow_redirects=False))


def test_official_exchange_keeps_token_in_header_and_fixed_return_target():
    seen=[]
    def handler(request):
        seen.append(request)
        return httpx.Response(200,json={'session_url': CANVAS_ORIGIN+'/opaque-session?ticket=synthetic-ticket'})
    result=auth_for(handler).session_url()
    assert result.endswith('ticket=synthetic-ticket')
    request=seen[0]
    assert request.method=='GET' and request.url.path=='/login/session_token'
    assert dict(request.url.params)=={'return_to': CANVAS_SETTINGS}
    assert request.headers['Authorization']=='Bearer synthetic-api-token'
    assert 'synthetic-api-token' not in str(request.url) and request.content==b''


@pytest.mark.parametrize('status,expected', [(401,'invalid_token'),(403,'forbidden'),(429,'server_error'),(500,'server_error'),(302,'invalid_response')])
def test_server_failures_never_expose_response_or_request(status,expected):
    auth=auth_for(lambda request:httpx.Response(status,text='synthetic-private-body',headers={'Location':CANVAS_ORIGIN+'/private-ticket'}))
    with pytest.raises(CanvasWebAuthError) as error: auth.session_url()
    assert error.value.status==expected
    assert 'synthetic' not in str(error.value) and 'private-ticket' not in str(error.value)
    assert error.value.__cause__ is None


@pytest.mark.parametrize('token', [None,'','bad\nvalue','bad\u200bvalue'])
def test_missing_or_malformed_token_does_not_request(token):
    def forbidden(request): pytest.fail('must not request')
    with pytest.raises(CanvasWebAuthError) as error: auth_for(forbidden,token).session_url()
    assert error.value.status in {'missing_token','invalid_token'}


def test_exception_never_exposes_secret_bearing_url():
    def fail(request): raise httpx.ReadTimeout('https://oc.sjtu.edu.cn/opaque?ticket=synthetic-private')
    with pytest.raises(CanvasWebAuthError) as error: auth_for(fail).session_url()
    assert error.value.status=='network_error' and 'synthetic' not in str(error.value)


@pytest.mark.parametrize('url', ['http://oc.sjtu.edu.cn/x','https://oc.sjtu.edu.cn.evil.org/x','https://user@oc.sjtu.edu.cn/x','https://oc.sjtu.edu.cn:444/x','https://jaccount.sjtu.edu.cn/x','https://oc.sjtu.edu.cn/\\evil','https://oc.sjtu.edu.cn/x\n','//oc.sjtu.edu.cn/x',None])
def test_only_official_https_session_url_is_accepted(url):
    with pytest.raises(CanvasWebAuthError): validate_session_url(url)


def test_opaque_path_and_query_never_enter_address_status():
    for url in (CANVAS_ORIGIN+'/opaque-synthetic-ticket?token=x', CANVAS_ORIGIN+'/login/session_token?x=y', CANVAS_ORIGIN+'/profile/settings?ticket=x'):
        safe=safe_canvas_address(url)
        assert 'synthetic' not in safe and '?' not in safe and 'token' not in safe
    assert safe_canvas_address(CANVAS_SETTINGS)==CANVAS_SETTINGS
    assert safe_canvas_address('https://jaccount.sjtu.edu.cn/opaque-private',private=True)=='https://jaccount.sjtu.edu.cn/'


class Driver:
    def __init__(self, answers, exchange=None):
        self.answers=list(answers); self.queue=[]; self.visits=[]; self.results=[]; self.current=True; self.time=0
        self.auth=exchange or auth_for(lambda request:httpx.Response(200,json={'session_url':CANVAS_ORIGIN+'/opaque-synthetic-ticket'}))
        self.connection=CanvasWebConnection(auth=self.auth, probe=self.probe,
            navigate=lambda url, private:self.visits.append((url,private)),
            schedule=lambda delay, callback:self.queue.append((delay,callback)),
            background=lambda work, callback:callback(work()),
            current=lambda:self.current, publish=self.results.append, clock=lambda:self.time)
    def probe(self, callback): callback(self.answers.pop(0) if self.answers else None)
    def run(self):
        for _ in range(200):
            if not self.queue: break
            delay,callback=self.queue.pop(0); self.time+=delay; callback()


def test_existing_authenticated_cookie_session_is_reused_without_token_read():
    auth=CanvasWebAuth(token_loader=lambda:pytest.fail('must not read token'))
    driver=Driver([True],auth);driver.connection.start();driver.run()
    assert driver.visits==[(CANVAS_SETTINGS,False)]
    assert driver.results[-1]=={'status':'signed_in','site':'canvas','url':CANVAS_SETTINGS,'reused':True}


def test_saved_token_bootstrap_requires_authenticated_web_evidence():
    driver=Driver([False,None,True]);driver.connection.start();driver.run()
    assert driver.visits[1][1] is True
    assert driver.results[-1]['status']=='signed_in' and driver.results[-1]['reused'] is False
    assert 'synthetic' not in json.dumps(driver.results)


def test_token_exchange_success_alone_is_not_web_login_success():
    driver=Driver([False,False]);driver.connection.start();driver.run()
    assert driver.results[-1]['status']=='needs_login'


def test_missing_saved_token_reports_actionable_status():
    driver=Driver([False],auth_for(lambda request:pytest.fail('no request'),None))
    driver.connection.start();driver.run()
    assert driver.results[-1]['status']=='missing_token' and len(driver.visits)==1


def test_duplicate_connect_is_busy_and_does_not_duplicate_exchange():
    driver=Driver([None,True]);driver.connection.start()
    assert driver.connection.start()=={'status':'busy','site':'canvas'}
    driver.run();assert len(driver.visits)==1


@pytest.mark.parametrize('cancel', [True,False])
def test_cancel_clear_profile_change_discards_late_private_exchange(cancel):
    driver=Driver([False]); pending=[]
    driver.connection.background=lambda work,callback:pending.append((work,callback))
    driver.connection.start()
    if cancel:driver.connection.cancel()
    else:driver.current=False
    work,callback=pending[0];callback(work());driver.run()
    assert len(driver.visits)==1 and driver.results[-1]['status']=='cancelled'


def test_loading_timeout_is_not_signed_in_and_has_no_ticket():
    driver=Driver([False]);driver.connection.start();driver.run()
    assert driver.results[-1]['status']=='needs_login'
    assert 'synthetic' not in json.dumps(driver.results)


def test_one_click_waits_for_false_then_redirect_then_authenticated_session():
    driver=Driver([False,False,False,None,True])
    driver.connection.start();driver.run()
    assert len(driver.visits)==2
    assert driver.results==[{'status':'signed_in','site':'canvas','url':CANVAS_SETTINGS,'reused':False}]


def test_persistent_false_after_exchange_expires_without_extending_deadline():
    driver=Driver([False]*300)
    driver.connection.start();driver.run()
    assert driver.results==[{'status':'needs_login','site':'canvas'}]
    assert 15 <= driver.time < 15.5
    assert len(driver.visits)==2


def test_cancel_during_post_exchange_false_retry_ignores_late_true():
    driver=Driver([False,False,True])
    driver.connection.start()
    delay,callback=driver.queue.pop(0);driver.time+=delay;callback()
    assert driver.results==[]
    driver.connection.cancel();driver.run()
    assert driver.results==[{'status':'cancelled','site':'canvas'}]
