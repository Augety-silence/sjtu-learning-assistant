"""统一授权、续期、官方内容适配与消融的隔离回归测试。"""
import json
import os
import ssl
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit
from unittest.mock import patch

import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from sjtu_learning_assistant.jaccount import JAccountService, JAccountError, SERVICE, ACCOUNT
from sjtu_learning_assistant.jaccount_content import JAccountContent, adapt_official_lessons, compare_snapshots
from sjtu_learning_assistant.local_credential_store import LocalCredentialStore
from sjtu_learning_assistant.models import Base, Email, TimetableCourse, TimetableSession
from sjtu_learning_assistant.timetable import TimetableService, TimetableError, parse_sjtu_lessons


def lessons():
    return {"errno": 0, "entities": [{"id": "meaningless", "bsid": "123", "course": {
        "code": "CS101", "name": "计算机基础"}, "classes": [{"schedule": {
        "week": 0, "day": 0, "period": "0", "last": 2,
        "start": 1796169600, "finish": 1796175600}, "classroom": {"name": "东上院101"}}]}]}


class JAccountProxyConstructionTests(unittest.TestCase):
    def environment(self, root, key, value):
        excluded = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}
        result = {name: content for name, content in os.environ.items() if name.upper() not in excluded}
        result.update(SJTU_VERSION_ROOT=str(root), SJTU_APP_SUPPORT_DIR=str(root), NO_PROXY="")
        result[key] = value
        return result

    def test_real_proxy_parser_reports_bad_port_and_unsupported_scheme_without_secrets(self):
        authority = "proxy-user" + ":" + "proxy-secret" + "@synthetic-proxy.invalid"
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            for value in ("http://" + authority + ":bad", "unsupported://" + authority):
                with self.subTest(key=key, scheme=value.split(":")[0]), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    original = root / "settings.json"
                    original.write_bytes(b'{"synthetic":"preserved"}')
                    with patch.dict(os.environ, self.environment(root, key, value), clear=True), \
                         patch.object(httpx.HTTPTransport, "handle_request", side_effect=AssertionError("network must not run")) as network:
                        with self.assertRaises(JAccountError) as caught:
                            JAccountService(root)
                    self.assertEqual(caught.exception.code, "invalid_proxy_configuration")
                    self.assertIn("HTTP_PROXY", str(caught.exception))
                    for sensitive in ("proxy-user", "proxy-secret", "synthetic-proxy.invalid", directory):
                        self.assertNotIn(sensitive, str(caught.exception))
                    self.assertEqual(original.read_bytes(), b'{"synthetic":"preserved"}')
                    network.assert_not_called()

    def test_valid_proxy_url_constructs_client_without_network_or_environment_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict(os.environ, self.environment(root, "HTTPS_PROXY", "http://127.0.0.1:9"), clear=True), \
                 patch.object(httpx.HTTPTransport, "handle_request", side_effect=AssertionError("network must not run")) as network:
                before = dict(os.environ)
                service = JAccountService(root)
                try:
                    self.assertIsInstance(service.client, httpx.Client)
                    self.assertEqual(dict(os.environ), before)
                finally:
                    service.client.close()
            network.assert_not_called()

    def test_unrelated_client_value_error_is_not_reported_as_proxy_configuration(self):
        error = ValueError("unrelated client configuration")
        with tempfile.TemporaryDirectory() as directory, patch.object(httpx, "Client", side_effect=error):
            with self.assertRaises(ValueError) as caught:
                JAccountService(Path(directory))
        self.assertIs(caught.exception, error)


class JAccountTLSConstructionTests(unittest.TestCase):
    def environment(self, root, key=None, value=None):
        excluded = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}
        result = {name: content for name, content in os.environ.items() if name.upper() not in excluded}
        result.update(SJTU_VERSION_ROOT=str(root), SJTU_APP_SUPPORT_DIR=str(root), NO_PROXY="")
        if key is not None:
            result[key] = value
        return result

    def test_real_certificate_parser_reports_missing_malformed_and_directory_without_network(self):
        for case in ("missing", "malformed", "directory"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                certificate = root / "private-synthetic-certificate.pem"
                if case == "malformed":
                    certificate.write_bytes(b"synthetic non-certificate bytes")
                elif case == "directory":
                    certificate.mkdir()
                settings = root / "settings.json"
                settings.write_bytes(b'{"synthetic":"preserved"}')
                with patch.dict(os.environ, self.environment(root, "SSL_CERT_FILE", str(certificate)), clear=True), \
                     patch.object(httpx.HTTPTransport, "handle_request", side_effect=AssertionError("network must not run")) as network:
                    before = dict(os.environ)
                    with self.assertRaises(JAccountError) as caught:
                        JAccountService(root)
                    self.assertEqual(dict(os.environ), before)
                self.assertEqual(caught.exception.code, "invalid_tls_configuration")
                self.assertIn("TLS 初始化失败", str(caught.exception))
                self.assertIn("SSL_CERT_FILE", str(caught.exception))
                self.assertNotIn(directory, str(caught.exception))
                self.assertNotIn(certificate.name, str(caught.exception))
                self.assertEqual(settings.read_bytes(), b'{"synthetic":"preserved"}')
                if case == "malformed":
                    self.assertEqual(certificate.read_bytes(), b"synthetic non-certificate bytes")
                elif case == "directory":
                    self.assertTrue(certificate.is_dir())
                else:
                    self.assertFalse(certificate.exists())
                network.assert_not_called()

    def test_certificate_permission_error_matches_environment_and_keeps_original_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            certificate = root / "private-synthetic-certificate.pem"
            certificate.write_bytes(b"synthetic preserved certificate bytes")
            with patch.dict(os.environ, self.environment(root, "SSL_CERT_FILE", str(certificate)), clear=True), \
                 patch("ssl.create_default_context", side_effect=PermissionError(13, "synthetic certificate denied", str(certificate))) as parser, \
                 patch.object(httpx.HTTPTransport, "handle_request", side_effect=AssertionError("network must not run")) as network:
                before = dict(os.environ)
                with self.assertRaises(JAccountError) as caught:
                    JAccountService(root)
                self.assertEqual(dict(os.environ), before)
            parser.assert_called_once_with(cafile=str(certificate))
            self.assertEqual(caught.exception.code, "invalid_tls_configuration")
            self.assertNotIn(directory, str(caught.exception))
            self.assertEqual(certificate.read_bytes(), b"synthetic preserved certificate bytes")
            network.assert_not_called()

    def test_valid_file_directory_and_default_preserve_certificate_and_hostname_verification(self):
        import certifi

        for key in (None, "SSL_CERT_FILE", "SSL_CERT_DIR"):
            with self.subTest(variable=key), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                certificate = root / "public-certificate.pem"
                certificate.write_bytes(Path(certifi.where()).read_bytes())
                value = str(root) if key == "SSL_CERT_DIR" else str(certificate)
                with patch.dict(os.environ, self.environment(root, key, value), clear=True), \
                     patch.object(httpx, "create_ssl_context", wraps=httpx.create_ssl_context) as context_factory, \
                     patch.object(httpx.HTTPTransport, "handle_request", side_effect=AssertionError("network must not run")) as network:
                    before = dict(os.environ)
                    service = JAccountService(root)
                    try:
                        context_factory.assert_called_once_with(verify=True, trust_env=True)
                        context = service.client._transport._pool._ssl_context
                        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
                        self.assertTrue(context.check_hostname)
                        self.assertTrue(service.client._trust_env)
                        self.assertFalse(service.client.follow_redirects)
                        self.assertEqual(service.client.timeout, httpx.Timeout(15))
                        self.assertEqual(dict(os.environ), before)
                    finally:
                        service.client.close()
                self.assertEqual(certificate.read_bytes(), Path(certifi.where()).read_bytes())
                network.assert_not_called()

    def test_injected_client_skips_tls_construction_entirely(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(httpx, "create_ssl_context", side_effect=AssertionError("injected client must skip TLS")) as context_factory:
            client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200)))
            try:
                service = JAccountService(Path(directory), client=client)
                self.assertIs(service.client, client)
            finally:
                client.close()
            context_factory.assert_not_called()

    def test_real_default_client_request_keeps_timeout_and_does_not_follow_redirects(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict(os.environ, self.environment(root), clear=True), \
                 patch.object(httpx.HTTPTransport, "handle_request", return_value=httpx.Response(
                     302, headers={"Location": "https://synthetic-contract.invalid/next"})) as transport:
                service = JAccountService(root)
                try:
                    response = service.client.get("https://synthetic-contract.invalid/start")
                    self.assertEqual(response.status_code, 302)
                    transport.assert_called_once()
                    request = transport.call_args.args[0]
                    self.assertEqual(str(request.url), "https://synthetic-contract.invalid/start")
                    self.assertEqual(request.extensions["timeout"], dict(connect=15, read=15, write=15, pool=15))
                finally:
                    service.client.close()

    def test_unrelated_client_io_errors_and_non_io_context_errors_propagate(self):
        client_errors = (
            FileNotFoundError(2, "unrelated client file", "other-synthetic-file"),
            PermissionError(13, "unrelated client permission", "other-synthetic-file"),
            IsADirectoryError(21, "unrelated client directory"),
            OSError("unrelated client IO"),
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict(os.environ, self.environment(root), clear=True):
                for error in client_errors:
                    with self.subTest(source="client", error_type=type(error).__name__), patch.object(httpx, "Client", side_effect=error):
                        with self.assertRaises(type(error)) as caught:
                            JAccountService(root)
                        self.assertIs(caught.exception, error)
                for error in (ValueError("unrelated TLS value"), RuntimeError("unrelated TLS runtime")):
                    with self.subTest(source="context", error_type=type(error).__name__), patch.object(httpx, "create_ssl_context", side_effect=error):
                        with self.assertRaises(type(error)) as caught:
                            JAccountService(root)
                        self.assertIs(caught.exception, error)


class JAccountFixture(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.now = 1000
        self.requests = []
        self.handler = self.reply
        self.client = httpx.Client(transport=httpx.MockTransport(self.transport))
        self.service = JAccountService(self.root, client=self.client, clock=lambda: self.now)
        self.service.configure(client_id="test-client", client_secret="test-secret",
            redirect_uri="https://example.org/callback")

    def tearDown(self):
        self.service.close_callback()
        self.client.close()
        self.directory.cleanup()

    def transport(self, request):
        self.requests.append(request)
        return self.handler(request)

    def reply(self, request):
        if request.url.host == "jaccount.sjtu.edu.cn":
            return httpx.Response(200, json={"access_token": "test-access", "refresh_token": "test-refresh",
                "expires_in": 3600, "token_type": "Bearer", "scope": "basic lessons read_mails"})
        if request.url.path == "/v1/me/profile":
            return httpx.Response(200, json={"errno": 0, "entities": [{"account": "test-user", "name": "测试"}]})
        if request.url.path == "/v1/me/lessons":
            return httpx.Response(200, json=lessons())
        return httpx.Response(200, json={"errno": 0, "entities": [{"id": "mail-1", "name": "测试邮件", "from": "demo@example.org"}]})

    def authorize(self):
        query = parse_qs(urlsplit(self.service.begin_authorization()["url"]).query)
        callback = "https://example.org/callback?" + urlencode({"state": query["state"][0], "code": "test-code"})
        self.service.complete_authorization(callback)
        return callback


class JAccountTests(JAccountFixture):
    def test_authorization_and_reads_reuse_one_user_token(self):
        self.authorize()
        self.service.read("profile")
        self.service.read("lessons")
        self.assertEqual(1, sum(r.method == "POST" for r in self.requests))
        self.assertEqual(1, self.service.status()["manual_login_count"])
        fields = parse_qs(self.requests[0].content.decode())
        self.assertEqual(["https://example.org/callback"], fields["redirect_uri"])
        self.assertEqual("Basic", self.requests[0].headers["Authorization"].split()[0])
        self.assertNotIn("client_secret", fields)

    def test_multiscope_request_has_one_state_and_one_authorization(self):
        url = self.service.begin_authorization()["url"]
        query = parse_qs(urlsplit(url).query)
        self.assertEqual({"basic", "lessons", "read_mails"}, set(query["scope"][0].split()))
        self.assertGreaterEqual(len(query["state"][0]), 32)

    def test_client_credentials_are_not_user_authorization(self):
        status = self.service.validate_client()
        self.assertFalse(status["client_validated"])
        self.assertFalse(status["authorized"])
        with self.assertRaises(JAccountError):
            self.service.read("profile")
        self.assertEqual(0, len(self.requests))

    def test_wrong_state_wrong_redirect_and_replay_are_rejected(self):
        callback = self.authorize()
        with self.assertRaises(JAccountError):
            self.service.complete_authorization(callback)
        query = parse_qs(urlsplit(self.service.begin_authorization()["url"]).query)
        before = len(self.requests)
        for url in ("https://example.org/callback?state=wrong&code=test-code",
                    "https://other.example/callback?" + urlencode({"state": query["state"][0], "code": "test-code"}),
                    "https://example.org/callback?" + urlencode({"state": query["state"][0], "code": ["a", "b"]}, doseq=True)):
            with self.assertRaises(JAccountError): self.service.complete_authorization(url)
        self.assertEqual(before, len(self.requests))

    def test_expired_state_and_denial_do_not_exchange_code(self):
        pending = self.service.begin_authorization()
        query = parse_qs(urlsplit(pending["url"]).query)
        callback = "https://example.org/callback?" + urlencode({"state": query["state"][0], "code": "test-code"})
        self.now += 601
        with self.assertRaises(JAccountError): self.service.complete_authorization(callback)
        query = parse_qs(urlsplit(self.service.begin_authorization()["url"]).query)
        with self.assertRaises(JAccountError): self.service.complete_authorization(
            "https://example.org/callback?" + urlencode({"state": query["state"][0], "error": "access_denied"}))
        self.assertFalse(self.requests)

    def test_refresh_is_shared_across_service_instances_and_threads(self):
        self.authorize()
        self.now += 3601
        services = [JAccountService(self.root, client=self.client, clock=lambda: self.now) for _ in range(4)]
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda s: s.read("profile"), services))
        self.assertEqual(4, len(results))
        posts = [r for r in self.requests if r.method == "POST"]
        self.assertEqual(2, len(posts))
        self.assertEqual(["refresh_token"], parse_qs(posts[-1].content.decode())["grant_type"])

    def test_refresh_rotation_and_omitted_refresh_token(self):
        self.authorize()
        self.now += 3601
        self.handler = lambda r: httpx.Response(200, json={"access_token": "new-access", "expires_in": 3600,
            "scope": "basic"}) if r.method == "POST" else self.reply(r)
        self.service.read("profile")
        saved = json.loads(self.service.store.get_password(SERVICE, ACCOUNT))
        self.assertEqual("test-refresh", saved["user_token"]["refresh_token"])
        self.assertEqual(["basic"], self.service.status()["granted_scopes"])
        with self.assertRaises(JAccountError): self.service.read("lessons")

    def test_revoked_refresh_stops_background_retries(self):
        self.authorize()
        self.now += 3601
        self.handler = lambda r: httpx.Response(400, json={"error": "invalid_grant", "error_description": "test-secret"})
        with self.assertRaises(JAccountError) as caught: self.service.read("profile")
        self.assertNotIn("test-secret", str(caught.exception))
        count = len(self.requests)
        with self.assertRaises(JAccountError): self.service.read("profile")
        self.assertEqual(count, len(self.requests))
        self.assertFalse(self.service.status()["authorized"])

    def test_api_errno_scope_denied_is_not_success_and_no_retry(self):
        self.authorize()
        self.handler = lambda r: httpx.Response(200, json={"errno": 10010, "entities": []})
        before = len(self.requests)
        with self.assertRaises(JAccountError) as caught: self.service.read("lessons")
        self.assertEqual("scope_denied", caught.exception.code)
        self.assertEqual(before + 1, len(self.requests))

    def test_401_refresh_is_bounded_and_never_follows_foreign_redirect(self):
        self.authorize()
        self.handler = lambda r: self.reply(r) if r.method == "POST" else httpx.Response(401, json={})
        with self.assertRaises(JAccountError): self.service.read("profile")
        self.assertEqual(4, len(self.requests))
        self.assertFalse(self.service.status()["authorized"])
        self.assertTrue(all(r.url.host in {"jaccount.sjtu.edu.cn", "api.sjtu.edu.cn"} for r in self.requests))
        self.authorize()
        self.handler = lambda r: httpx.Response(302, headers={"Location": "https://other.example/"})
        before = len(self.requests)
        with self.assertRaises(JAccountError): self.service.read("profile")
        self.assertEqual(before + 1, len(self.requests))
        with self.assertRaises(JAccountError): self.service.read("https://oc.sjtu.edu.cn")

    def test_invalid_token_response_not_saved_as_user_login(self):
        self.handler = lambda r: httpx.Response(200, json={"access_token": "bad-access", "expires_in": "nan"})
        with self.assertRaises(JAccountError): self.authorize()
        self.assertFalse(self.service.status()["authorized"])

    def test_without_refresh_token_expired_login_needs_one_new_authorization(self):
        self.handler = lambda r: httpx.Response(200, json={"access_token": "test-access", "expires_in": 10,
            "scope": "basic"})
        self.authorize()
        self.now += 11
        count = len(self.requests)
        with self.assertRaises(JAccountError): self.service.read("profile")
        self.assertEqual(count, len(self.requests))
        self.assertFalse(self.service.status()["authorized"])

    def test_disconnect_preserves_client_and_unrelated_credentials(self):
        self.authorize()
        self.service.store.set_password("old-service", "old-account", "old-value")
        result = self.service.disconnect()
        self.assertTrue(result["configured"])
        self.assertFalse(result["authorized"])
        self.assertEqual("old-value", self.service.store.get_password("old-service", "old-account"))

    def test_pagination_and_cycle_stop_before_commit(self):
        self.authorize()
        self.handler = lambda r: httpx.Response(200, json={"errno": 0, "entities": [{"id": "1"}], "nextToken": "next"})
        with self.assertRaises(JAccountError) as caught: self.service.read_all("mail")
        self.assertEqual("incomplete_content", caught.exception.code)
        self.assertEqual("next", self.requests[-1].url.params["pageToken"])

    def test_local_storage_preserves_old_credentials_and_never_calls_keyring(self):
        store = LocalCredentialStore(self.root)
        store.set_password("old-service", "old-account", "old-value")
        with patch("keyring.get_password", side_effect=AssertionError("system keyring called")):
            self.authorize()
            restarted = JAccountService(self.root, client=self.client, clock=lambda: self.now)
            restarted.read("profile")
        self.assertEqual("old-value", store.get_password("old-service", "old-account"))
        binary = (self.root / "local-config" / "credentials-v1.bin").read_bytes()
        self.assertNotIn(b"test-secret", binary)
        self.assertNotIn("test-secret", json.dumps(restarted.status()))
        self.assertNotIn("test-access", json.dumps(restarted.status()))

    def test_configuration_change_invalidates_tokens_but_empty_secret_reuses(self):
        self.authorize()
        self.service.configure(client_id="test-client", redirect_uri="https://example.org/callback")
        self.assertTrue(self.service.status()["authorized"])
        self.service.configure(client_id="test-client", redirect_uri="https://example.org/new-callback")
        self.assertFalse(self.service.status()["authorized"])
        with self.assertRaises(JAccountError): self.service.configure(client_id="other-client")

    def test_unregistered_callback_is_never_guessed(self):
        self.service.configure(client_id="test-client", redirect_uri="")
        self.assertEqual("callback_required", self.service.status()["state"])
        with self.assertRaises(JAccountError): self.service.begin_authorization()
        for uri in ("http://example.org/callback", "https://user:secret@example.org/callback", "http://127.0.0.1:80/callback"):
            with self.assertRaises(JAccountError): self.service.configure(client_id="test-client", redirect_uri=uri)

    def test_loopback_callback_completes_login_without_exposing_codes_in_logs(self):
        import socket
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        uri = f"http://127.0.0.1:{port}/oauth/callback"
        self.service.configure(client_id="test-client", redirect_uri=uri)
        pending = self.service.begin_authorization()
        self.assertTrue(pending["automatic_callback"])
        query = parse_qs(urlsplit(pending["url"]).query)
        response = httpx.get(uri + "?" + urlencode({"code": "test-code", "state": query["state"][0]}), trust_env=False)
        self.assertEqual(200, response.status_code)
        self.assertNotIn("test-code", response.text)
        self.assertEqual("no-store", response.headers["Cache-Control"])
        self.assertTrue(self.service.status()["authorized"])


class ContentTests(JAccountFixture):
    def setUp(self):
        super().setUp()
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.timetable = TimetableService(self.engine, jaccount=self.service)
        self.content = JAccountContent(self.service, self.timetable, self.engine)

    def tearDown(self):
        self.engine.dispose()
        super().tearDown()

    def test_zero_based_schedule_and_bsid_are_adapted(self):
        courses, schedules, _ = parse_sjtu_lessons(adapt_official_lessons(lessons()))
        self.assertEqual("123", courses[0].source_id)
        self.assertEqual((1, 1, 1, 2), (schedules[0].week, schedules[0].day, schedules[0].period, schedules[0].duration))
        self.assertEqual("东上院101", schedules[0].classroom)
        direct, _, _ = parse_sjtu_lessons(lessons())
        self.assertEqual("123", direct[0].source_id)

    def test_incomplete_timetable_never_cleans_previous_snapshot(self):
        self.timetable.sync_official(lessons())
        payload = lessons()
        del payload["entities"][0]["classes"][0]["schedule"]["start"]
        with self.assertRaises(TimetableError): self.timetable.sync_official(payload)
        with Session(self.engine) as db:
            self.assertEqual(1, len(list(db.scalars(select(TimetableSession)))))

    def test_oauth_snapshot_is_isolated_from_local_import_and_idempotent(self):
        adapted = adapt_official_lessons(lessons())
        preview = self.timetable._preview_bytes(json.dumps(adapted).encode(), ".json")
        self.timetable.commit_preview(preview["previewId"])
        self.timetable.sync_official(lessons())
        repeat = self.timetable.sync_official(lessons())
        self.assertEqual(0, repeat["importedSessions"])
        from datetime import datetime, timezone
        displayed = self.timetable.schedule(datetime(2026, 1, 1, tzinfo=timezone.utc), datetime(2027, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(1, len(displayed["events"]))
        self.assertEqual("jaccount", displayed["events"][0]["source"])
        with self.assertRaises(TimetableError):
            self.timetable.sync_official({"errno": 0, "entities": []})
        with Session(self.engine) as db:
            self.assertEqual({"local", "jaccount"}, set(db.scalars(select(TimetableCourse.source))))

    def test_content_reads_do_not_need_legacy_passwords_or_overwrite_mail(self):
        with Session(self.engine) as db, db.begin():
            db.add(Email(source_id="legacy", subject="测试邮件", body_text="完整正文"))
        self.authorize()
        with patch("keyring.get_password", side_effect=AssertionError("legacy credential read")):
            result = self.content.sync()
        self.assertEqual("verified", result["capabilities"]["lessons"]["state"])
        self.assertEqual("metadata_only", result["capabilities"]["mail"]["state"])
        self.assertEqual(1, len(self.content.mail_metadata()["items"]))
        with Session(self.engine) as db:
            self.assertEqual("完整正文", db.scalar(select(Email.body_text)))

    def test_read_only_ablation_does_not_change_content_and_detects_body_loss(self):
        self.authorize()
        adapted = adapt_official_lessons(lessons())
        preview = self.timetable._preview_bytes(json.dumps(adapted).encode(), ".json")
        self.timetable.commit_preview(preview["previewId"])
        with Session(self.engine) as db, db.begin():
            db.add(Email(source_id="legacy", subject="测试邮件", sender_address="demo@example.org", body_text="正文"))
        report = self.content.ablation()
        self.assertTrue(report["comparisons"]["lessons"]["can_merge_manual_authorization"])
        self.assertFalse(report["comparisons"]["mail"]["can_merge_manual_authorization"])
        self.assertEqual(0, report["legacy_credentials_read_in_oauth_arm"])
        with Session(self.engine) as db:
            self.assertEqual(["local"], list(db.scalars(select(TimetableCourse.source))))
            self.assertEqual("正文", db.scalar(select(Email.body_text)))
        encoded = json.dumps(report, ensure_ascii=False)
        self.assertNotIn("demo@example.org", encoded)
        self.assertNotIn("测试邮件", encoded)

    def test_missing_empty_and_duplicate_baselines_never_allow_merge(self):
        self.assertFalse(compare_snapshots([], [], complete=True)["can_merge_manual_authorization"])
        self.assertFalse(compare_snapshots([1, 1], [1], complete=True)["can_merge_manual_authorization"])
        self.assertFalse(compare_snapshots([1], [1], complete=False)["can_merge_manual_authorization"])
        self.assertFalse(compare_snapshots([1], [1], complete=True, baseline_available=False)["can_merge_manual_authorization"])
