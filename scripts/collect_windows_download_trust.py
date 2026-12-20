"""将发行文件实际摘要与原生签名结果绑定，提供可核对的下载清单。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import zipfile

try:
    from sjtu_learning_assistant import __version__
except ModuleNotFoundError:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from sjtu_learning_assistant import __version__


def sha256(file: Path) -> str:
    if file.is_symlink() or not file.is_file():
        raise ValueError("下载文件缺失或不是普通文件。")
    with file.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def bind_report(file: Path, report_path: Path) -> dict:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if (report.get("schema") != 1 or report.get("file") != file.name or
        report.get("sha256") != sha256(file) or report.get("size") != file.stat().st_size or
        report.get("smartscreen_reputation") != "not-measured" or
        type(report.get("publisher_verified")) is not bool):
        raise ValueError("签名报告与最终发行文件不一致。")
    trusted = report["publisher_verified"]
    if trusted:
        if not (report.get("mode") == "required" and report.get("trust_status") == "signed-and-verified" and
                report.get("signature_status") == "Valid" and report.get("timestamp_present") is True and
                report.get("signtool_verified") is True and report.get("signer_subject") and report.get("signer_thumbprint")):
            raise ValueError("下载清单中的受信任签名声明不完整。")
    elif not ((report.get("trust_status") == "unsigned" and report.get("signature_status") == "NotSigned") or
              (report.get("trust_status") == "signed-unpinned" and report.get("signature_status") == "Valid")):
        raise ValueError("下载清单中的签名状态不一致。")
    return report


def collect(executable: Path, setup: Path, portable: Path, executable_report: Path,
            setup_report: Path, output: Path, *, signing_policy: dict | None = None) -> dict:
    if output.resolve() in {path.resolve() for path in (executable, setup, portable, executable_report, setup_report)}:
        raise ValueError("下载清单不能覆盖输入文件。")
    output.unlink(missing_ok=True)
    app_record = bind_report(executable, executable_report)
    setup_record = bind_report(setup, setup_report)
    if app_record["publisher_verified"] != setup_record["publisher_verified"]:
        raise ValueError("主程序和安装器必须使用一致的签名模式。")
    if app_record["publisher_verified"] and (
        app_record["signer_subject"] != setup_record["signer_subject"] or
        app_record["signer_thumbprint"].upper() != setup_record["signer_thumbprint"].upper()
    ):
        raise ValueError("主程序和安装器必须由同一固定发布者证书签名。")
    if signing_policy is not None and signing_policy["mode"] == "required":
        for report in (app_record, setup_record):
            if not (report["publisher_verified"] and report["signer_subject"] == signing_policy["subject"]
                    and report["signer_thumbprint"].upper() == signing_policy["thumbprint"]):
                raise ValueError("required 模式不能用未签名或其他发布者的报告生成下载清单。")
    portable_hash = sha256(portable)
    with zipfile.ZipFile(portable) as archive:
        if archive.namelist().count(executable.name) != 1:
            raise ValueError("便携包必须包含唯一主程序。")
        with archive.open(executable.name) as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != app_record["sha256"]:
                raise ValueError("便携包内主程序与签名验收结果不一致。")
    record = dict(schema=1, version=__version__,
        publisher_verified=app_record["publisher_verified"] and setup_record["publisher_verified"],
        smartscreen_reputation="not-measured", smartscreen_warning_may_remain=True,
        files={executable.name: app_record, setup.name: setup_record,
               portable.name: dict(sha256=portable_hash, size=portable.stat().st_size,
                                  embedded_executable_sha256=app_record["sha256"])})
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, output)
    return record


def main() -> None:
    try:
        from scripts.windows_release_signing import signing_config
    except ModuleNotFoundError:
        from windows_release_signing import signing_config
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("executable", "setup", "portable", "executable-report", "setup-report", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    collect(args.executable, args.setup, args.portable, args.executable_report, args.setup_report, args.output,
            signing_policy=signing_config(dict(os.environ)))
    print("Windows 下载清单已绑定最终安装器、便携包与原生签名结果。")


if __name__ == "__main__":
    main()
