from __future__ import annotations

import hashlib
import unittest
import ssl
import tempfile
import json
from pathlib import Path
from unittest.mock import patch

import httpx

from sjtu_learning_assistant.update_service import (
    ChecksumMismatchError,
    InvalidUpdateMetadataError,
    InvalidVersionError,
    UpdateService,
    UpdateServiceError,
    UnsafeUpdateURLError,
    compare_versions,
    parse_release_metadata,
    parse_sha256_metadata,
    require_sha256,
    validate_update_url,
    verify_sha256,
)


ASSET_NAME = "SJTU-Learning-Assistant-1.3.0-Windows-x64-Setup.exe"
ASSET_URL = (
    "https://github.com/Augety-silence/sjtu-learning-assistant/"
    f"releases/download/v1.3.0/{ASSET_NAME}"
)
CHECKSUM_URL = ASSET_URL + ".sha256"


def release_payload(*, version="v1.3.0", digest=None):
    name = ASSET_NAME.replace("1.3.0", version.removeprefix("v"))
    url = ASSET_URL.replace("v1.3.0", version).replace(ASSET_NAME, name)
    asset = {
        "name": name,
        "browser_download_url": url,
        "size": 1234,
        "content_type": "application/octet-stream",
    }
    if digest is not None:
        asset["digest"] = "sha256:" + digest
    return {
        "tag_name": version,
        "html_url": (
            "https://github.com/Augety-silence/sjtu-learning-assistant/"
            f"releases/tag/{version}"
        ),
        "published_at": "2026-09-29T00:00:00Z",
        "body": "安全更新",
        "draft": False,
        "prerelease": "-" in version,
        "assets": [
            asset,
            {
                "name": name + ".sha256",
                "browser_download_url": url + ".sha256",
                "size": 100,
                "content_type": "text/plain",
            },
        ],
    }


def multi_platform_release_payload(artifact_names):
    assets = []
    checksum_by_name = {}
    for name in artifact_names:
        digest = hashlib.sha256(name.encode("utf-8")).hexdigest()
        checksum_by_name[name] = digest
        url = (
            "https://github.com/Augety-silence/sjtu-learning-assistant/releases/download/"
            f"v1.7.3/{name}"
        )
        assets.extend(
            (
                {
                    "name": name,
                    "browser_download_url": url,
                    "size": 1234,
                    "content_type": "application/octet-stream",
                },
                {
                    "name": name + ".sha256",
                    "browser_download_url": url + ".sha256",
                    "size": 100,
                    "content_type": "text/plain",
                },
            )
        )
    return {
        "tag_name": "v1.7.3",
        "html_url": (
            "https://github.com/Augety-silence/sjtu-learning-assistant/"
            "releases/tag/v1.7.3"
        ),
        "published_at": "2026-10-16T00:00:00Z",
        "body": "synthetic release fixture",
        "draft": False,
        "prerelease": False,
        "assets": assets,
    }, checksum_by_name


class UpdateServiceTests(unittest.TestCase):
    def test_historical_stable_build_tag_selects_mac_zip_and_never_downgrades(self):
        tag = 'v2.1.0-build-20261203'
        names = ['SJTU-Learning-Assistant-2.1.0-macOS-arm64.dmg',
                 'SJTU-Learning-Assistant-2.1.0-macOS-arm64.zip']
        payload = dict(tag_name=tag, html_url=f'https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/{tag}',
                       prerelease=False, draft=False, assets=[dict(name=name, size=42,
                       digest='sha256:' + 'a' * 64,
                       browser_download_url=f'https://github.com/Augety-silence/sjtu-learning-assistant/releases/download/{tag}/{name}')
                       for name in names])
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
        for current in ('1.0.0', '2.0.3'):
            result = UpdateService(current, transport=transport).check(system='Darwin', machine='arm64')
            self.assertTrue(result.update_available)
            self.assertEqual('2.1.0', result.latest_version)
            self.assertEqual(names[1], result.download_plan.asset_name)
            self.assertIn(tag, result.download_plan.download_url)
        for current in ('2.1.0', '2.1.1', '2.1.2'):
            result = UpdateService(current, transport=transport).check(system='Darwin', machine='arm64')
            self.assertFalse(result.update_available)
            self.assertIsNone(result.download_plan)
        payload['prerelease'] = True
        self.assertFalse(UpdateService('2.0.3', transport=transport).check().update_available)

    def test_mac_duplicate_zips_are_rejected_and_explicit_dmg_is_supported(self):
        names = ['SJTU-Learning-Assistant-1.7.3-macOS-arm64.zip',
                 'SJTU-Learning-Assistant-1.7.3-macOS-arm64-Backup.zip',
                 'SJTU-Learning-Assistant-1.7.3-macOS-arm64.dmg']
        payload, _ = multi_platform_release_payload(names)
        service = UpdateService('1.7.2', transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)))
        with self.assertRaises(InvalidUpdateMetadataError):
            service.check(system='Darwin', machine='arm64', fetch_checksum=False)
        result = service.check(system='Darwin', machine='arm64', asset_name=names[2], fetch_checksum=False)
        self.assertEqual(names[2], result.download_plan.asset_name)

    def test_rejects_release_assets_and_page_pointing_to_an_old_version(self):
        cases = []
        old_url = release_payload()
        old_url['assets'][0]['browser_download_url'] = ASSET_URL.replace('v1.3.0', 'v1.2.1')
        cases.append(old_url)
        old_name = release_payload()
        old_name['assets'][0]['name'] = ASSET_NAME.replace('1.3.0', '1.2.1')
        old_name['assets'][0]['browser_download_url'] = ASSET_URL.replace(ASSET_NAME, old_name['assets'][0]['name'])
        cases.append(old_name)
        old_sidecar = release_payload()
        old_sidecar['assets'][1]['browser_download_url'] = CHECKSUM_URL.replace('v1.3.0', 'v1.2.1')
        cases.append(old_sidecar)
        old_page = release_payload()
        old_page['html_url'] = old_page['html_url'].replace('v1.3.0', 'v1.2.1')
        cases.append(old_page)
        for payload in cases:
            with self.subTest(payload=payload), self.assertRaises(InvalidUpdateMetadataError):
                parse_release_metadata(payload)

    def test_historical_build_tag_web_fallback_is_stable(self):
        from sjtu_learning_assistant.update_service import DEFAULT_RELEASE_API_URL, DEFAULT_RELEASE_WEB_URL
        page = DEFAULT_RELEASE_WEB_URL.replace('latest', 'tag/v2.1.0-build-20261203')
        def handler(request):
            if str(request.url) == DEFAULT_RELEASE_API_URL:
                return httpx.Response(403)
            if str(request.url) == DEFAULT_RELEASE_WEB_URL:
                return httpx.Response(302, headers={'Location': page})
            return httpx.Response(200, text=f'<meta property="og:url" content="{page}"><a href="{DEFAULT_RELEASE_WEB_URL}">Latest</a>')
        result = UpdateService('2.0.3', transport=httpx.MockTransport(handler)).check()
        self.assertTrue(result.update_available)
        self.assertEqual('2.1.0', result.latest_version)
        self.assertIsNone(result.download_plan)

    def test_true_release_candidates_do_not_reach_stable_users(self):
        for tag in ('v2.1.2-rc.1', 'v2.1.2-beta.1', 'v2.1.2-build-other'):
            payload = release_payload(version=tag)
            payload['prerelease'] = False
            result = UpdateService('2.1.1', transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload))).check()
            self.assertFalse(result.update_available)
            self.assertIsNone(result.download_plan)

    def test_api_rate_limit_uses_official_latest_page_without_guessing_assets(self):
        from sjtu_learning_assistant.update_service import DEFAULT_RELEASE_API_URL, DEFAULT_RELEASE_WEB_URL
        page = "https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v1.8.9"
        for status in (403, 429):
            requests = []
            def handler(request):
                requests.append(str(request.url))
                if str(request.url) == DEFAULT_RELEASE_API_URL:
                    return httpx.Response(status)
                if str(request.url) == DEFAULT_RELEASE_WEB_URL:
                    return httpx.Response(302, headers={"Location": page})
                return httpx.Response(200, text=f'<meta property="og:url" content="{httpx.URL(page).path}"><a href="/Augety-silence/sjtu-learning-assistant/releases/latest">Latest</a>')
            with self.subTest(status=status):
                result = UpdateService("1.8.8", transport=httpx.MockTransport(handler)).check()
                self.assertTrue(result.update_available)
                self.assertEqual("1.8.9", result.latest_version)
                self.assertIsNone(result.download_plan)
                self.assertEqual((), result.release.assets)
                self.assertEqual([DEFAULT_RELEASE_API_URL, DEFAULT_RELEASE_WEB_URL, page], requests)

    def test_web_fallback_rejects_untrusted_redirects_and_unconfirmed_html(self):
        from sjtu_learning_assistant.update_service import DEFAULT_RELEASE_API_URL, DEFAULT_RELEASE_WEB_URL, MAX_METADATA_BYTES
        page = "https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v1.8.9"
        cases = (
            ("http://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v1.8.9", "", {}),
            ("https://github.com/evil/repo/releases/tag/v1.8.9", "", {}),
            ("https://evil.test/tag/v1.8.9", "", {}),
            (page, "<p>login or changed markup</p>", {}),
            (page, '<meta property="og:url" content="https://evil.test"><a href="/Augety-silence/sjtu-learning-assistant/releases/latest">Latest</a>', {}),
            (page, "", {"Content-Length": str(MAX_METADATA_BYTES + 1)}),
        )
        for redirect, html, headers in cases:
            visited = []
            def handler(request):
                visited.append(str(request.url))
                if str(request.url) == DEFAULT_RELEASE_API_URL:
                    return httpx.Response(403)
                if str(request.url) == DEFAULT_RELEASE_WEB_URL:
                    return httpx.Response(302, headers={"Location": redirect})
                return httpx.Response(200, text=html, headers=headers)
            with self.subTest(redirect=redirect, html=html), self.assertRaises(UpdateServiceError):
                UpdateService("1.8.8", transport=httpx.MockTransport(handler)).fetch_release()
            self.assertTrue(all(url.startswith("https://github.com/Augety-silence/") or url == DEFAULT_RELEASE_API_URL for url in visited))

    def test_successful_fallback_keeps_api_failure_in_safe_diagnostics(self):
        from sjtu_learning_assistant.sync_diagnostics import diagnostic_run
        from sjtu_learning_assistant.update_service import DEFAULT_RELEASE_API_URL, DEFAULT_RELEASE_WEB_URL
        page = DEFAULT_RELEASE_WEB_URL.replace("latest", "tag/v1.8.9")
        def handler(request):
            if str(request.url) == DEFAULT_RELEASE_API_URL:
                return httpx.Response(403, text="private network payload")
            if str(request.url) == DEFAULT_RELEASE_WEB_URL:
                return httpx.Response(302, headers={"Location": page})
            return httpx.Response(200, text=f'<meta property="og:url" content="{page}"><a href="{DEFAULT_RELEASE_WEB_URL}">Latest</a>')
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "stage.jsonl"
            with diagnostic_run(log, source="update"):
                UpdateService("1.8.9", transport=httpx.MockTransport(handler)).check()
            content = log.read_text()
            records = [json.loads(row) for row in content.splitlines()]
            self.assertTrue(any(row["stage"] == "github_api" and row["event"] == "failed" for row in records))
            self.assertTrue(any(row["stage"] == "github_web_fallback" and row["event"] == "succeeded" for row in records))
            self.assertNotIn("private", content)

    def test_network_failures_are_actionable_and_do_not_echo_remote_payload(self):
        cases = ((httpx.ConnectTimeout, "超时"), (httpx.ReadTimeout, "超时"), (httpx.ConnectError, "网络"), (httpx.InvalidURL, "网络"))
        for kind, expected in cases:
            with self.subTest(kind=kind):
                def handler(request):
                    raise kind("private network payload")
                service = UpdateService("1.8.8", transport=httpx.MockTransport(handler))
                with self.assertRaises(UpdateServiceError) as caught:
                    service.fetch_release()
                self.assertIn(expected, str(caught.exception))
                self.assertNotIn("private", str(caught.exception))

    def test_http_status_has_safe_diagnostic_evidence(self):
        from sjtu_learning_assistant.sync_diagnostics import diagnostic_run, diagnostic_stage
        from sjtu_learning_assistant.diagnostic_bundle import DiagnosticBundleService
        for status in (403, 429, 404, 500):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                log = Path(directory) / "stages.jsonl"
                service = UpdateService("1.8.8", transport=httpx.MockTransport(lambda request: httpx.Response(status, text="private server payload")))
                with self.assertRaises(UpdateServiceError) as caught, diagnostic_run(log, source="update"), diagnostic_stage("update", "release_metadata"):
                    service.fetch_release()
                self.assertIn(str(status), str(caught.exception))
                exported = DiagnosticBundleService._stage_metadata(log.read_text())
                rows = [json.loads(line) for line in exported.splitlines()]
                failed = next(row for row in rows if row["stage"] == "release_metadata" and row["event"] == "failed")
                self.assertEqual("update", failed["source"])
                self.assertIn({"type": "HTTPStatusError", "status_code": status}, failed["exception_chain"])
                self.assertNotIn("private", exported)

    def test_tls_failure_is_not_bypassed(self):
        def handler(request):
            try:
                raise ssl.SSLCertVerificationError(1, "private certificate payload")
            except ssl.SSLError as exc:
                raise httpx.ConnectError("private network payload") from exc
        with self.assertRaisesRegex(UpdateServiceError, "不会跳过 TLS"):
            UpdateService("1.8.8", transport=httpx.MockTransport(handler)).fetch_release()

    def test_packaged_ca_is_loaded_on_top_of_system_trust(self):
        context = ssl.create_default_context()
        with patch("sjtu_learning_assistant.update_service.ssl.create_default_context", return_value=context), patch.object(context, "load_verify_locations", wraps=context.load_verify_locations) as load:
            UpdateService("1.8.8", transport=httpx.MockTransport(lambda request: httpx.Response(200, json=release_payload()))).fetch_release()
        load.assert_called_once()
        self.assertTrue(context.check_hostname)
        self.assertEqual(ssl.CERT_REQUIRED, context.verify_mode)

    def test_deep_release_json_is_a_controlled_metadata_error(self) -> None:
        service = UpdateService(
            "1.8.7",
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, text="[" * 50000 + "0" + "]" * 50000)
            ),
        )
        with self.assertRaisesRegex(InvalidUpdateMetadataError, "嵌套过深"):
            service.fetch_release()

    def test_strict_semver_comparison(self) -> None:
        self.assertEqual(1, compare_versions("v1.10.0", "1.9.9"))
        self.assertEqual(-1, compare_versions("1.0.0-alpha.2", "1.0.0-alpha.10"))
        self.assertEqual(0, compare_versions("1.0.0+build.1", "1.0.0+build.2"))
        with self.assertRaises(InvalidVersionError):
            compare_versions("1.0", "1.0.0")
        with self.assertRaises(InvalidVersionError):
            compare_versions("1.0.0-01", "1.0.0")

    def test_https_allowlist_rejects_credentials_ports_and_other_repositories(self) -> None:
        self.assertEqual(ASSET_URL, validate_update_url(ASSET_URL))
        for unsafe in (
            "http://github.com/Augety-silence/sjtu-learning-assistant/releases/download/v1/x",
            "https://evil.example/update.exe",
            "https://user:password@github.com/Augety-silence/sjtu-learning-assistant/releases/download/v1/x",
            "https://github.com:444/Augety-silence/sjtu-learning-assistant/releases/download/v1/x",
            "https://github.com/other/repo/releases/download/v1/x",
        ):
            with self.subTest(url=unsafe), self.assertRaises(UnsafeUpdateURLError):
                validate_update_url(unsafe)

    def test_parse_release_assets_and_sha256_metadata(self) -> None:
        digest = hashlib.sha256(b"payload").hexdigest()
        release = parse_release_metadata(release_payload(digest=digest))
        self.assertEqual("1.3.0", release.version)
        self.assertEqual(digest, release.assets[0].sha256)
        self.assertEqual(
            digest,
            parse_sha256_metadata(f"{digest}  *{ASSET_NAME}\n", ASSET_NAME),
        )

    def test_check_uses_fake_transport_strict_timeout_and_returns_plan_only(self) -> None:
        payload = b"installer bytes"
        digest = hashlib.sha256(payload).hexdigest()
        seen = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            self.assertTrue(all(value <= 5.0 for value in request.extensions["timeout"].values()))
            if request.url.host == "api.github.com":
                return httpx.Response(200, json=release_payload())
            if str(request.url) == CHECKSUM_URL:
                return httpx.Response(200, text=f"{digest}  {ASSET_NAME}\n")
            raise AssertionError(f"发生了未计划的网络请求：{request.url}")

        service = UpdateService(
            "1.2.1",
            transport=httpx.MockTransport(handler),
            timeout=httpx.Timeout(5.0),
        )
        result = service.check(system="Windows", machine="x86_64")
        self.assertTrue(result.update_available)
        self.assertEqual(2, len(seen))
        self.assertEqual(ASSET_URL, result.download_plan.download_url)
        self.assertEqual(digest, result.download_plan.sha256)
        self.assertTrue(result.download_plan.requires_sha256_verification)
        # 服务只生成计划：不会请求二进制资产，也不会覆盖正在运行的应用。
        self.assertNotIn(ASSET_URL, [str(request.url) for request in seen])

    def test_windows_release_prefers_unique_setup_and_resolves_its_sidecar(self):
        names = [
            "SJTU-Learning-Assistant-1.7.3-macOS-arm64.dmg",
            "SJTU-Learning-Assistant-1.7.3-Windows-x64-portable.zip",
            "SJTU-Learning-Assistant-1.7.3-Windows-x64-Setup.exe",
        ]
        payload, checksums = multi_platform_release_payload(names)
        seen = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(str(request.url))
            if request.url.host == "api.github.com":
                return httpx.Response(200, json=payload)
            for name, digest in checksums.items():
                if str(request.url).endswith("/" + name + ".sha256"):
                    return httpx.Response(200, text=f"{digest}  {name}\n")
            raise AssertionError(f"unexpected synthetic request: {request.url}")

        result = UpdateService("1.7.2", transport=httpx.MockTransport(handler)).check(
            system="Windows", machine="x64"
        )

        self.assertTrue(result.update_available)
        self.assertEqual(names[2], result.download_plan.asset_name)
        self.assertEqual(checksums[names[2]], result.download_plan.sha256)
        self.assertTrue(result.download_plan.requires_sha256_verification)
        self.assertEqual(2, len(seen))
        explicitly_portable = UpdateService(
            "1.7.2", transport=httpx.MockTransport(handler)
        ).check(system="Windows", machine="x64", asset_name=names[1])
        self.assertEqual(names[1], explicitly_portable.download_plan.asset_name)
        self.assertEqual(checksums[names[1]], explicitly_portable.download_plan.sha256)
        mac_release = UpdateService("1.7.2", transport=httpx.MockTransport(handler)).check(
            system="Darwin", machine="arm64", fetch_checksum=False
        )
        self.assertEqual(names[0], mac_release.download_plan.asset_name)

    def test_windows_release_selects_portable_when_it_is_the_only_windows_asset(self):
        portable = "SJTU-Learning-Assistant-1.7.3-Windows-x64-portable.zip"
        payload, checksums = multi_platform_release_payload([portable])

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "api.github.com":
                return httpx.Response(200, json=payload)
            return httpx.Response(200, text=f"{checksums[portable]}  {portable}\n")

        result = UpdateService("1.7.2", transport=httpx.MockTransport(handler)).check(
            system="Windows", machine="x64"
        )
        self.assertEqual(portable, result.download_plan.asset_name)
        explicit = UpdateService("1.7.2", transport=httpx.MockTransport(handler)).check(
            system="Windows", machine="x64", asset_name=portable
        )
        self.assertEqual(portable, explicit.download_plan.asset_name)
        self.assertEqual(checksums[portable], explicit.download_plan.sha256)

    def test_windows_release_still_rejects_duplicate_setup_or_portable_assets(self):
        cases = {
            "duplicate setup": [
                "SJTU-Learning-Assistant-1.7.3-Windows-x64-Setup.exe",
                "SJTU-Learning-Assistant-1.7.3-Windows-x64-Full-Setup.exe",
            ],
            "duplicate portable": [
                "SJTU-Learning-Assistant-1.7.3-Windows-x64-portable.zip",
                "SJTU-Learning-Assistant-1.7.3-Windows-x64-Backup-portable.zip",
            ],
            "portable plus unknown windows asset": [
                "SJTU-Learning-Assistant-1.7.3-Windows-x64-portable.zip",
                "SJTU-Learning-Assistant-1.7.3-Windows-x64-debug.tar",
            ],
            "unique setup plus duplicate portable": [
                "SJTU-Learning-Assistant-1.7.3-Windows-x64-Setup.exe",
                "SJTU-Learning-Assistant-1.7.3-Windows-x64-portable.zip",
                "SJTU-Learning-Assistant-1.7.3-Windows-x64-Backup-portable.zip",
            ],
        }
        for label, names in cases.items():
            with self.subTest(label=label):
                payload, _checksums = multi_platform_release_payload(names)
                transport = httpx.MockTransport(
                    lambda request, payload=payload: httpx.Response(200, json=payload)
                )
                with self.assertRaisesRegex(
                    InvalidUpdateMetadataError, "无法唯一确定"
                ):
                    UpdateService("1.7.2", transport=transport).check(
                        system="Windows", machine="x64", fetch_checksum=False
                    )

    def test_newer_release_without_matching_platform_asset_uses_release_page(self):
        windows_asset = "SJTU-Learning-Assistant-1.7.3-Windows-x64-Setup.exe"
        payload, _checksums = multi_platform_release_payload([windows_asset])
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json=payload)
        )

        result = UpdateService("1.7.2", transport=transport).check(
            system="Darwin", machine="arm64", fetch_checksum=False
        )

        self.assertTrue(result.update_available)
        self.assertIsNone(result.download_plan)
        self.assertEqual(payload["html_url"], result.release.page_url)

    def test_no_update_does_not_resolve_or_download_asset(self) -> None:
        calls = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(str(request.url))
            return httpx.Response(200, json=release_payload(version="v1.2.1"))

        result = UpdateService(
            "1.2.1", transport=httpx.MockTransport(handler)
        ).check(system="Windows", machine="x64")
        self.assertFalse(result.update_available)
        self.assertIsNone(result.download_plan)
        self.assertEqual(1, len(calls))

    def test_explicit_sha256_verification(self) -> None:
        content = b"verified package"
        digest = hashlib.sha256(content).hexdigest()
        self.assertTrue(verify_sha256(content, digest.upper()))
        self.assertEqual(digest, require_sha256(content, digest))
        with self.assertRaises(ChecksumMismatchError):
            require_sha256(content + b"tampered", digest)


if __name__ == "__main__":
    unittest.main()
