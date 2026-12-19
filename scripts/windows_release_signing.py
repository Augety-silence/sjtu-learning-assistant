"""签名并核对 Windows 最终发行文件，明确区分未签名与受信任发布者。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import urlsplit


SIGNATURE_STATUSES = {
    "Valid", "NotSigned", "HashMismatch", "NotTrusted", "UnknownError",
    "NotSupportedFileFormat", "Incompatible",
}
CONFIG_KEYS = (
    "SJTU_WINDOWS_CERTIFICATE_SHA1", "SJTU_WINDOWS_PUBLISHER_SUBJECT",
    "SJTU_WINDOWS_TIMESTAMP_URL", "SJTU_WINDOWS_SIGNTOOL_PATH",
)


def signing_config(environment: dict[str, str]) -> dict:
    mode = environment.get("SJTU_WINDOWS_SIGNING_MODE", "unsigned")
    if mode not in {"unsigned", "required"}:
        raise ValueError("Windows 签名模式仅支持 unsigned 或 required。")
    configured = any(environment.get(key) for key in CONFIG_KEYS)
    if mode == "unsigned":
        if configured:
            raise ValueError("已配置签名参数，必须明确设置 required；拒绝静默降级为未签名。")
        return {"mode": mode}
    thumbprint = environment.get(CONFIG_KEYS[0], "").replace(" ", "").upper()
    subject = environment.get(CONFIG_KEYS[1], "")
    if not re.fullmatch(r"[0-9A-F]{40}", thumbprint):
        raise ValueError("required 模式需要代码签名证书的完整 SHA-1 指纹。")
    if not subject or len(subject) > 1024 or any(char in subject for char in "\r\n\0"):
        raise ValueError("required 模式需要证书的完整发布者 Subject。")
    timestamp = environment.get(CONFIG_KEYS[2], "http://timestamp.digicert.com")
    parsed = urlsplit(timestamp)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname or
            parsed.username or parsed.password or parsed.fragment or
            any(char in timestamp for char in "\r\n\0")):
        raise ValueError("时间戳地址必须是无凭据的 HTTP/HTTPS URL。")
    tool = environment.get(CONFIG_KEYS[3], "")
    if tool and (Path(tool.replace("\\", "/")).name.lower() != "signtool.exe" or
                 any(char in tool for char in "\r\n\0")):
        raise ValueError("签名工具必须指定 signtool.exe 的文件路径。")
    return dict(mode=mode, thumbprint=thumbprint, subject=subject,
                timestamp_url=timestamp, signtool=tool)


def native_command(file: Path, config: dict) -> list[str]:
    shell = shutil.which("pwsh.exe") or shutil.which("pwsh") or shutil.which("powershell.exe")
    if not shell:
        raise RuntimeError("Windows 签名验证需要 PowerShell。")
    command = [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
               "-File", str(Path(__file__).with_suffix(".ps1")),
               "-TargetFile", str(file), "-Mode", config["mode"]]
    if config["mode"] == "required":
        command.extend(["-Thumbprint", config["thumbprint"],
                        "-PublisherSubject", config["subject"],
                        "-TimestampUrl", config["timestamp_url"]])
        if config["signtool"]:
            command.extend(["-SignToolPath", config["signtool"]])
    return command


def validate_native_record(record: dict, config: dict, digest: str) -> dict:
    expected = {"schema", "sha256", "signature_status", "signer_subject",
                "signer_thumbprint", "timestamp_present", "signtool_verified"}
    if not isinstance(record, dict) or set(record) != expected or record["schema"] != 1:
        raise ValueError("Windows 原生签名验证未返回有效报告。")
    if record["sha256"] != digest or record["signature_status"] not in SIGNATURE_STATUSES:
        raise ValueError("Windows 签名报告与最终文件内容不一致。")
    for key in ("timestamp_present", "signtool_verified"):
        if type(record[key]) is not bool:
            raise ValueError("Windows 原生签名报告字段类型无效。")
    for key in ("signer_subject", "signer_thumbprint"):
        if not isinstance(record[key], str):
            raise ValueError("Windows 原生签名报告发布者字段无效。")
    if record["signature_status"] == "Valid" and (
        not record["signer_subject"] or not re.fullmatch(r"[0-9A-Fa-f]{40}", record["signer_thumbprint"])
    ):
        raise ValueError("有效签名报告缺少发布者或证书指纹。")
    if record["signature_status"] == "NotSigned" and (
        record["signer_subject"] or record["signer_thumbprint"] or
        record["timestamp_present"] or record["signtool_verified"]
    ):
        raise ValueError("未签名报告包含不一致的证书信息。")
    pinned = config["mode"] == "required"
    if pinned and not (
        record["signature_status"] == "Valid" and record["timestamp_present"] and
        record["signtool_verified"] and record["signer_subject"] == config["subject"] and
        record["signer_thumbprint"].upper() == config["thumbprint"]
    ):
        raise ValueError("Windows 受信任签名、发布者、证书指纹或时间戳验证失败。")
    if not pinned and record["signature_status"] not in {"NotSigned", "Valid"}:
        raise ValueError("Windows 文件存在损坏或不可信签名，拒绝生成下载信任报告。")
    return dict(record, mode=config["mode"], publisher_verified=pinned,
                trust_status="signed-and-verified" if pinned else (
                    "unsigned" if record["signature_status"] == "NotSigned" else "signed-unpinned"),
                smartscreen_reputation="not-measured")


def verify_file(file: Path, output: Path, environment: dict[str, str] | None = None) -> dict:
    if output.resolve() == file.resolve():
        raise ValueError("签名报告不能覆盖发行文件。")
    output.unlink(missing_ok=True)
    if sys.platform != "win32":
        raise RuntimeError("Windows 签名和验签只能在 Windows 上执行。")
    config = signing_config(dict(os.environ) if environment is None else environment)
    if file.is_symlink() or not file.is_file():
        raise ValueError("Windows 发行文件缺失或不是普通文件。")
    file = file.resolve(strict=True)
    try:
        result = subprocess.run(native_command(file, config), check=True, capture_output=True,
                                text=True, encoding="utf-8-sig", timeout=180)
    except (subprocess.SubprocessError, OSError):
        raise RuntimeError("Windows 原生签名或验签失败，未生成通过报告。") from None
    try:
        native = json.loads(result.stdout)
    except (ValueError, TypeError):
        raise ValueError("Windows 原生签名未返回 JSON 验证结果。") from None
    with file.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    report = validate_native_record(native, config, digest)
    report.update(file=file.name, size=file.stat().st_size)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, output)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = verify_file(args.file, args.output)
    if report["publisher_verified"]:
        print("Windows 最终文件受信任签名、发布者和时间戳检查通过。")
    else:
        print("Windows 文件未验证受信任发布者；SmartScreen 下载信誉提示仍可能出现。")


if __name__ == "__main__":
    main()
