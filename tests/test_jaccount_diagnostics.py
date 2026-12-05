"""覆盖真实拒绝分支、凭据传递差异、诊断隔离和打开窗口前的失败处理。"""
import json
from urllib.parse import parse_qs

import httpx
import pytest

from sjtu_learning_assistant.jaccount import JAccountService, JAccountError


@pytest.fixture
def configured(tmp_path):
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(401, json={"error": "invalid_client", "error_description": "synthetic-secret"})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    service = JAccountService(tmp_path, client=client)
    service.configure(client_id="synthetic-client", client_secret="synthetic-secret",
                      redirect_uri="https://example.org/callback", scopes="classes exams scores")
    yield service, requests
    client.close()


def test_diagnostic_uses_named_and_numeric_scopes_and_two_documented_auth_methods(configured):
    service, requests = configured
    result = service.diagnose()
    assert result["state"] == "client_rejected"
    assert requests[0].url.params["scope"] == "classes exams scores"
    assert int(requests[1].url.params["scope"]) == sum(1 << bit for bit in (35, 36, 37))
    assert requests[2].headers["authorization"].startswith("Basic ")
    assert "client_secret" not in parse_qs(requests[2].content.decode())
    assert "authorization" not in requests[3].headers
    assert parse_qs(requests[3].content.decode())["client_secret"] == ["synthetic-secret"]
    serialized = json.dumps(result)
    assert "synthetic-secret" not in serialized and "synthetic-client" not in serialized
    assert not service.status()["client_validated"] and not service.status()["authorized"]


def test_accepted_credentials_are_not_mistaken_for_user_authorization(configured):
    service, _ = configured
    service.client = httpx.Client(transport=httpx.MockTransport(lambda request:
        httpx.Response(302, headers={"location": "https://jaccount.sjtu.edu.cn/jaccount/jalogin"})
        if request.method == "GET" else httpx.Response(400, json={"error": "invalid_grant"})))
    try:
        result = service.diagnose()
        assert result["state"] == "login_ready"
        assert result["steps"][-1]["state"] == "credentials_recognized"
        assert not service.status()["authorized"]
        assert not service.status()["client_validated"]
    finally:
        service.client.close()


def test_diagnostics_preserve_active_pending_and_existing_tokens(configured):
    service, _ = configured
    service.begin_authorization(embedded=True)
    service.record_result(user_token={"access_token": "synthetic-access", "expires_at": 9999999999})
    before = service._read()
    service.diagnose()
    after = service._read()
    assert before["pending"] == after["pending"]
    assert before["user_token"] == after["user_token"]
    assert before["client_secret"] == after["client_secret"]


def test_preflight_rejection_does_not_create_pending_or_listening_port(configured):
    service, _ = configured
    service.begin_authorization(embedded=True)
    with pytest.raises(JAccountError, match="应用凭据"):
        service.check_authorization_entry()
    assert "pending" not in service._read()
    assert service._callback_server is None
    assert service.status()["state"] == "authorization_required"
    assert service.status()["authorization_error"]


def test_network_error_is_reported_without_url_credentials_or_traceback(configured):
    service, _ = configured
    def timeout(request):
        raise httpx.ConnectTimeout("synthetic-secret", request=request)
    service.client = httpx.Client(transport=httpx.MockTransport(timeout))
    try:
        report = service.diagnose()
        assert report["state"] == "network_error"
        assert "synthetic-secret" not in json.dumps(report)
    finally:
        service.client.close()


def test_diagnostic_never_follows_redirect_or_stores_unexpected_tokens(configured):
    service, requests = configured
    def reply(request):
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(302, headers={"location": "https://example.org/callback?code=synthetic-code"})
        return httpx.Response(200, json={"access_token": "synthetic-unexpected-token"})
    service.client = httpx.Client(transport=httpx.MockTransport(reply))
    try:
        result = service.diagnose()
        assert all(r.url.host == "jaccount.sjtu.edu.cn" for r in requests)
        assert "synthetic-code" not in json.dumps(result)
        assert "synthetic-unexpected-token" not in json.dumps(service._read())
        assert not service.status()["authorized"]
    finally:
        service.client.close()
