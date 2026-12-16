#!/usr/bin/env python3
"""下载并校验固定官方 Gitleaks，再按原规则扫描完整 Git 历史。"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

VERSION = "8.28.0"
ARCHIVE_URL = (
    "https://github.com/gitleaks/gitleaks/releases/download/v8.28.0/"
    "gitleaks_8.28.0_linux_x64.tar.gz"
)
# 官方 v8.28.0 checksum 文件与 release asset digest 一致。
ARCHIVE_SHA256 = "a65b5253807a68ac0cafa4414031fd740aeb55f54fb7e55f386acb52e6a840eb"
DOWNLOAD_SECONDS = 90
MAX_ARCHIVE_BYTES = 16 * 1024 * 1024
MAX_MEMBER_BYTES = 32 * 1024 * 1024
MEMBERS = frozenset(("LICENSE", "README.md", "gitleaks"))
ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(__file__).resolve()


class GateError(Exception):
    pass


class OfficialRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlsplit(newurl)
        if (parsed.scheme != "https" or parsed.username or parsed.password
                or parsed.hostname not in {"github.com", "release-assets.githubusercontent.com",
                                           "objects.githubusercontent.com"}):
            raise GateError("官方 Gitleaks 下载返回了不受支持的跳转。")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_file(destination: Path) -> None:
    request = Request(ARCHIVE_URL, headers={"User-Agent": "SJTU-Gitleaks-Gate/8.28.0"})
    opener = build_opener(OfficialRedirects())
    with opener.open(request, timeout=15) as response:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(destination, flags, 0o600), "wb") as output:
            size = 0
            while chunk := response.read(64 * 1024):
                size += len(chunk)
                if size > MAX_ARCHIVE_BYTES:
                    raise GateError("官方 Gitleaks 下载超过大小上限。")
                output.write(chunk)


def download_archive(destination: Path) -> None:
    # 独立子进程使 DNS、TLS、重定向和慢速读取共同受硬期限约束。
    try:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--download-archive", str(destination)],
            timeout=DOWNLOAD_SECONDS, check=False,
        )
    except subprocess.TimeoutExpired:
        raise GateError("官方 Gitleaks 下载超过整体期限。") from None
    if result.returncode:
        raise GateError("官方 Gitleaks 下载失败；历史扫描未启动。")


def verified_binary(archive_path: Path, directory: Path) -> Path:
    with archive_path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if digest != ARCHIVE_SHA256:
        raise GateError("官方 Gitleaks 压缩包 SHA256 校验失败；历史扫描未启动。")
    binary = directory / "gitleaks"
    with tarfile.open(archive_path, "r:gz") as archive:
        members = {}
        for member in archive:
            if (member.name not in MEMBERS or member.name in members
                    or member.type not in {tarfile.REGTYPE, tarfile.AREGTYPE} or member.sparse is not None
                    or not 0 < member.size <= MAX_MEMBER_BYTES):
                raise GateError("官方 Gitleaks 压缩包包含不允许的成员。")
            members[member.name] = member
        if set(members) != MEMBERS:
            raise GateError("官方 Gitleaks 压缩包缺少预期成员。")
        member = members["gitleaks"]
        with archive.extractfile(member) as source:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
            with os.fdopen(os.open(binary, flags, 0o700), "wb") as output:
                remaining = member.size
                while remaining:
                    chunk = source.read(min(remaining, 64 * 1024))
                    if not chunk:
                        raise GateError("官方 Gitleaks 二进制未完整读取。")
                    output.write(chunk)
                    remaining -= len(chunk)
    binary.chmod(0o700)
    return binary.resolve(strict=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-archive", type=Path, help=argparse.SUPPRESS)
    options = parser.parse_args(argv)
    try:
        if options.download_archive is not None:
            download_file(options.download_archive)
            return 0
        if sys.platform != "linux" or platform.machine().lower() not in {"x86_64", "amd64"}:
            raise GateError("固定 Gitleaks 历史扫描入口仅支持 Linux x64。")
        with tempfile.TemporaryDirectory(prefix="sjtu-gitleaks-") as temporary:
            directory = Path(temporary)
            directory.chmod(0o700)
            archive = directory / "gitleaks.tar.gz"
            download_archive(archive)
            binary = verified_binary(archive, directory)
            result = subprocess.run(
                [str(binary), "detect", f"--source={ROOT}", f"--config={ROOT / '.gitleaks.toml'}",
                 "--redact", "--no-banner", "--verbose"],
                cwd=ROOT, check=False,
            )
            # 与普通 shell 启动一致：扫描器原非零退出不得转为成功。
            return result.returncode if result.returncode >= 0 else 128 - result.returncode
    except (GateError, OSError, ValueError, tarfile.TarError) as error:
        # 网络异常可能包含上游正文，只输出自有固定文案。
        message = str(error) if isinstance(error, GateError) else "Gitleaks 下载或执行失败；历史扫描未完成。"
        print(message, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
