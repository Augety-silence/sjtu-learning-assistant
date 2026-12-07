"""HTTP 授权错误与异常校园响应的受控回归，不访问真实账户。"""
import httpx
import pytest

from sjtu_learning_assistant.campus_sso import CampusSSOError
from sjtu_learning_assistant.jaccount import JAccountError
from tests import test_campus_sso as sso_fixtures
from tests import test_jaccount as oauth_fixtures
from tests import test_official_campus_queries as query_fixtures


@pytest.fixture
def oauth():
    case = oauth_fixtures.JAccountFixture(methodName="runTest")
    case.setUp()
    try:
        case.authorize()
        yield case
    finally:
        case.tearDown()


@pytest.fixture
def sso():
    case = sso_fixtures.ProtocolTests(methodName="runTest")
    case.setUp()
    try:
        yield case
    finally:
        case.tearDown()


@pytest.fixture
def official():
    case = query_fixtures.OfficialQueriesTest(methodName="runTest")
    case.setUp()
    try:
        yield case
    finally:
        case.tearDown()


def test_oauth_html_401_refreshes_once_and_returns_content(oauth):
    reads = []
    def handler(request):
        if request.url.host == "api.sjtu.edu.cn":
            reads.append(request)
            if len(reads) == 1:
                return httpx.Response(401, text="synthetic expired session")
        return oauth.reply(request)
    oauth.handler = handler
    result = oauth.service.read("profile")
    assert result["entities"][0]["account"] == "test-user"
    assert len(reads) == 2
    assert sum(request.method == "POST" for request in oauth.requests) == 2
    assert oauth.service.status()["authorized"]


def test_oauth_html_401_is_bounded_and_marks_reauthorization(oauth):
    oauth.handler = lambda request: (
        oauth.reply(request) if request.method == "POST"
        else httpx.Response(401, text="synthetic expired session")
    )
    with pytest.raises(JAccountError) as error:
        oauth.service.read("profile")
    assert error.value.code == "authorization_required"
    assert sum(request.method == "GET" for request in oauth.requests) == 2
    assert not oauth.service.status()["authorized"]
    count = len(oauth.requests)
    with pytest.raises(JAccountError):
        oauth.service.read("profile")
    assert len(oauth.requests) == count


def test_oauth_html_403_preserves_login_and_does_not_refresh(oauth):
    oauth.handler = lambda request: httpx.Response(403, text="synthetic denied")
    count = len(oauth.requests)
    with pytest.raises(JAccountError) as error:
        oauth.service.read("profile")
    assert error.value.code == "scope_denied"
    assert len(oauth.requests) == count + 1
    assert oauth.service.status()["authorized"]


@pytest.mark.parametrize("status", (401, 403))
def test_official_html_denial_does_not_return_stale_public_cache(official, status):
    official.query.query({"capability": "organizations"})
    official.now += 86401
    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(status, text="synthetic denial")
    ))
    official.query.client = client
    try:
        with pytest.raises(JAccountError) as error:
            official.query.query({"capability": "organizations"})
        expected = "authorization_required" if status == 401 else "scope_denied"
        assert error.value.code == expected
    finally:
        official.query.client = official.client
        client.close()


@pytest.mark.parametrize("status", (401, 403))
def test_cloud_verification_html_denial_is_login_error(sso, status):
    def handler(request):
        if "verify-account-login" in request.url.path:
            return httpx.Response(status, text="synthetic denial")
        return sso.reply(request)
    sso.handler = handler
    with pytest.raises(CampusSSOError) as error:
        sso.sso.cloud_user_token()
    assert error.value.code == "needs_login"
    assert not sso.sso.status()["cloud_connected"]
    assert sum("verify-account-login" in request.url.path for request in sso.calls) == 1


@pytest.mark.parametrize("payload", (
    {"Body": []},
    {"Body": {"Fault": []}},
    {"Body": {"Fault": {"Detail": []}}},
    {"Body": {"Fault": {"Detail": {"Error": []}}}},
    {"Body": {"Fault": {"Detail": {"Error": {"Code": ["service.AUTH_REQUIRED"]}}}}},
))
def test_malformed_soap_envelope_returns_structured_error_without_retry(sso, payload):
    def handler(request):
        if request.url.path == "/service/soap":
            return httpx.Response(500, json=payload)
        return sso.reply(request)
    sso.handler = handler
    with pytest.raises(CampusSSOError) as error:
        sso.sso.soap("GetFolderRequest", {})
    assert error.value.code == "invalid_response"
    assert sum(request.url.path == "/service/soap" for request in sso.calls) == 1
