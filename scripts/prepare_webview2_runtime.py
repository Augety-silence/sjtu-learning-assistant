"""从微软获取并验证可随安装器分发的 Evergreen 引导程序。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

DOWNLOAD_URL = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
MAX_BYTES = 8 * 1024 * 1024
DOWNLOAD_SECONDS = 90
SIGNATURE_STATUSES = frozenset({"Valid", "UnknownError", "NotSigned", "HashMismatch",
                               "NotTrusted", "NotSupportedFileFormat", "Incompatible", "Unknown"})
SIGNATURE_API_ERRORS = frozenset({"api_file_error", "api_lookup_error", "api_status_error",
                                  "api_publisher_error", "api_timestamp_error"})
SIGNATURE_OUTCOMES = frozenset({"valid", "file_missing", "rejected"}) | SIGNATURE_API_ERRORS
SIGNATURE_EXCEPTION_TYPES = frozenset({"PSArgumentException", "RuntimeException", "MethodInvocationException",
    "ParameterBindingException", "PSInvalidOperationException", "PropertyNotFoundException",
    "UnauthorizedAccessException", "IOException", "Win32Exception", "CryptographicException",
    "ArgumentException", "InvalidOperationException", "unknown"})
NOTICE = """Microsoft Edge WebView2 Runtime
本应用需要 WebView2 显示界面。缺少运行时时，安装器将安装从微软取得的运行时。
运行时受微软许可条款约束，并会自动更新；SmartScreen 可能向微软发送安全检查信息。
分发说明：https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution
许可条款：https://developer.microsoft.com/en-us/microsoft-edge/webview2/#download
隐私声明：https://aka.ms/privacy
SmartScreen：https://learn.microsoft.com/en-us/microsoft-edge/privacy-whitepaper#smartscreen
"""


class HTTPSRedirectHandler(urllib.request.HTTPRedirectHandler):
    max_redirections = 5
    max_repeats = 2

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme.lower() != "https":
            raise ValueError("拒绝非 HTTPS 重定向")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download_bootstrapper(path: Path) -> None:
    deadline = time.monotonic() + DOWNLOAD_SECONDS
    opener = urllib.request.build_opener(HTTPSRedirectHandler())
    with opener.open(DOWNLOAD_URL, timeout=15) as response, path.open("wb") as output:
        if urllib.parse.urlsplit(response.geturl()).scheme.lower() != "https":
            raise ValueError("下载响应不是 HTTPS")
        length = response.headers.get("Content-Length")
        declared = None
        if length is not None:
            if not isinstance(length, str) or not length.isascii() or not length.isdecimal():
                raise ValueError("WebView2 引导程序声明大小无效")
            declared = int(length)
            if not 1024 <= declared <= MAX_BYTES:
                raise ValueError("WebView2 引导程序声明大小不在允许范围")
        total = 0
        while True:
            if time.monotonic() >= deadline:
                raise TimeoutError("WebView2 下载超时")
            chunk = response.read(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_BYTES:
                raise ValueError("WebView2 引导程序超过大小上限")
            output.write(chunk)
        if declared is not None and total != declared:
            raise ValueError("WebView2 引导程序下载大小与声明不一致")
    if path.stat().st_size < 1024 or path.read_bytes()[:2] != b"MZ":
        raise ValueError("下载内容不是有效的 Windows 引导程序")


def download_bootstrapper(path: Path) -> None:
    # HTTPResponse.read 可能连续多次 recv；单次 socket timeout 不约束滴流总时长。
    # subprocess.run 在超时后只终止并回收本次子进程，再抛出 TimeoutExpired。
    subprocess.run([sys.executable, str(Path(__file__).resolve()), "--download-only", str(path)],
                   check=True, timeout=DOWNLOAD_SECONDS, capture_output=True, text=True)


class SignatureVerificationError(RuntimeError):
    def __init__(self, diagnostic: dict):
        self.diagnostic = diagnostic
        # 不引用子进程命令、原始输出、异常或证书内容。
        super().__init__("WebView2 签名验证失败：" + diagnostic["outcome"])


def _signature_failure(outcome: str) -> dict:
    return dict(schema=1, stage="signature", outcome=outcome, file_present=None,
                signature_status=None, microsoft_publisher=None, timestamp_present=None, exception_chain=[])


def _signature_diagnostic(output: str | None) -> dict | None:
    if not isinstance(output, str) or len(output) > 8192:
        return None
    try:
        value = json.loads(output.lstrip("\ufeff"))
    except (ValueError, TypeError, RecursionError):
        return None
    keys = {"schema", "stage", "outcome", "file_present", "signature_status",
            "microsoft_publisher", "timestamp_present", "exception_chain"}
    if type(value) is not dict or set(value) != keys or type(value["schema"]) is not int or value["schema"] != 1:
        return None
    if value["stage"] != "signature" or type(value["outcome"]) is not str or value["outcome"] not in SIGNATURE_OUTCOMES:
        return None
    if value["signature_status"] is not None and (type(value["signature_status"]) is not str or value["signature_status"] not in SIGNATURE_STATUSES):
        return None
    for key in ("file_present", "microsoft_publisher", "timestamp_present"):
        if value[key] is not None and type(value[key]) is not bool:
            return None
    chain = value["exception_chain"]
    if type(chain) is not list or len(chain) > 3 or value["outcome"] != "api_lookup_error" and chain:
        return None
    for error in chain:
        if (type(error) is not dict or set(error) != {"type", "hresult"} or type(error["type"]) is not str or
                error["type"] not in SIGNATURE_EXCEPTION_TYPES or type(error["hresult"]) is not int or
                not -2147483648 <= error["hresult"] <= 2147483647):
            return None
    if value["outcome"] == "valid" and not (value["file_present"] is True and
            value["signature_status"] == "Valid" and value["microsoft_publisher"] is True and
            type(value["timestamp_present"]) is bool):
        return None
    if value["outcome"] == "file_missing" and not (value["file_present"] is False and
            all(value[key] is None for key in ("signature_status", "microsoft_publisher", "timestamp_present"))):
        return None
    if value["outcome"] == "rejected" and not (value["file_present"] is True and
            value["signature_status"] in SIGNATURE_STATUSES and
            type(value["microsoft_publisher"]) is bool and type(value["timestamp_present"]) is bool and
            (value["signature_status"] != "Valid" or value["microsoft_publisher"] is False)):
        return None
    if value["outcome"] in SIGNATURE_API_ERRORS:
        if any(value[key] is not None for key in ("signature_status", "microsoft_publisher", "timestamp_present")):
            return None
        if value["outcome"] == "api_file_error" and value["file_present"] is not None:
            return None
        if value["outcome"] != "api_file_error" and value["file_present"] is not True:
            return None
    return value


def verify_signature(path: Path, installer_script: Path) -> dict:
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    # pwsh 的模块路径不交给 Windows PowerShell 5.1；只隔离本次验签子进程。
    environment = {key: value for key, value in os.environ.items() if key.casefold() != "psmodulepath"}
    environment["PSModulePath"] = str(powershell.parent / "Modules")
    try:
        result = subprocess.run([
            str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive",
            "-ExecutionPolicy", "Bypass", "-File", str(installer_script.resolve()),
            "-Mode", "Verify", "-Bootstrapper", str(path.resolve()),
        ], check=True, timeout=35, capture_output=True, text=True, encoding="utf-8", errors="replace", env=environment)
    except subprocess.CalledProcessError as error:
        diagnostic = _signature_diagnostic(error.stdout)
        if diagnostic is None or diagnostic["outcome"] == "valid":
            diagnostic = _signature_failure("invalid_response")
        raise SignatureVerificationError(diagnostic) from None
    except subprocess.TimeoutExpired:
        raise SignatureVerificationError(_signature_failure("timeout")) from None
    except OSError:
        raise SignatureVerificationError(_signature_failure("process_error")) from None
    diagnostic = _signature_diagnostic(result.stdout)
    if diagnostic is None or diagnostic["outcome"] != "valid":
        raise SignatureVerificationError(diagnostic or _signature_failure("invalid_response"))
    return diagnostic


def _download_metadata(path: Path) -> dict:
    try:
        size = path.stat().st_size
        digest = hashlib.sha256(path.read_bytes()).hexdigest() if 0 <= size <= MAX_BYTES else None
        return dict(size=size, sha256=digest)
    except OSError:
        return dict(size=None, sha256=None)


def prepare_runtime(destination: Path, installer_script: Path) -> dict:
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / "MicrosoftEdgeWebview2Setup.exe"
    # 重新准备失败时不能把旧产物误当作本次验签成功的文件。
    for name in (target.name, "webview2-manifest.json", "webview2-notice.txt"):
        (destination / name).unlink(missing_ok=True)
    diagnostic_path = destination / "webview2-diagnostic.json"
    diagnostic_path.unlink(missing_ok=True)
    diagnostic = dict(schema=1, source=DOWNLOAD_URL, result="failed", stage="download",
                      size=None, sha256=None, signature=None)
    with tempfile.TemporaryDirectory(prefix="webview2-", dir=destination) as staging:
        downloaded = Path(staging) / target.name
        try:
            download_bootstrapper(downloaded)
            diagnostic.update(_download_metadata(downloaded))
            diagnostic["stage"] = "signature"
            diagnostic["signature"] = verify_signature(downloaded, installer_script)
            manifest = {
                "source": DOWNLOAD_URL,
                "sha256": hashlib.sha256(downloaded.read_bytes()).hexdigest(),
                "signature": "Valid Microsoft Corporation Authenticode",
                "distribution": "https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution",
                "license": "https://developer.microsoft.com/en-us/microsoft-edge/webview2/#download",
            }
            (Path(staging) / "webview2-manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            (Path(staging) / "webview2-notice.txt").write_text(NOTICE, encoding="utf-8-sig")
            diagnostic["stage"] = "publish"
            # 最后才发布 executable，消费者不会看见尚未验签的文件。
            for name in ("webview2-manifest.json", "webview2-notice.txt", target.name):
                os.replace(Path(staging) / name, destination / name)
            diagnostic["result"] = "prepared"
        except Exception as error:
            diagnostic.update(_download_metadata(downloaded))
            if isinstance(error, SignatureVerificationError):
                diagnostic["signature"] = error.diagnostic
            for name in (target.name, "webview2-manifest.json", "webview2-notice.txt"):
                (destination / name).unlink(missing_ok=True)
            raise
        finally:
            diagnostic_path.write_text(json.dumps(diagnostic, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--destination", type=Path)
    group.add_argument("--download-only", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.download_only is not None:
        _download_bootstrapper(args.download_only)
        return
    try:
        manifest = prepare_runtime(args.destination, Path(__file__).with_name("install_webview2_runtime.ps1"))
    except Exception:
        print("WebView2 准备失败；请查看 webview2-diagnostic.json 中的安全诊断。", file=sys.stderr)
        raise SystemExit(1) from None
    print(json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    main()
