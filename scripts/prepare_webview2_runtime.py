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
        if length and int(length) > MAX_BYTES:
            raise ValueError("WebView2 引导程序超过大小上限")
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
    if path.stat().st_size < 1024 or path.read_bytes()[:2] != b"MZ":
        raise ValueError("下载内容不是有效的 Windows 引导程序")


def download_bootstrapper(path: Path) -> None:
    # HTTPResponse.read 可能连续多次 recv；单次 socket timeout 不约束滴流总时长。
    # subprocess.run 在超时后只终止并回收本次子进程，再抛出 TimeoutExpired。
    subprocess.run([sys.executable, str(Path(__file__).resolve()), "--download-only", str(path)],
                   check=True, timeout=DOWNLOAD_SECONDS, capture_output=True, text=True)


def verify_signature(path: Path, installer_script: Path) -> None:
    subprocess.run([
        "powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive",
        "-ExecutionPolicy", "Bypass", "-File", str(installer_script),
        "-Mode", "Verify", "-Bootstrapper", str(path),
    ], check=True, timeout=35, capture_output=True, text=True)


def prepare_runtime(destination: Path, installer_script: Path) -> dict:
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / "MicrosoftEdgeWebview2Setup.exe"
    # 重新准备失败时不能把旧产物误当作本次验签成功的文件。
    for name in (target.name, "webview2-manifest.json", "webview2-notice.txt"):
        (destination / name).unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(prefix="webview2-", dir=destination) as staging:
        downloaded = Path(staging) / target.name
        download_bootstrapper(downloaded)
        verify_signature(downloaded, installer_script)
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
        # 最后才发布 executable，消费者不会看见尚未验签的文件。
        for name in ("webview2-manifest.json", "webview2-notice.txt", target.name):
            os.replace(Path(staging) / name, destination / name)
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
    manifest = prepare_runtime(args.destination, Path(__file__).with_name("install_webview2_runtime.ps1"))
    print(json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    main()
