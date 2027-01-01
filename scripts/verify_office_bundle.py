"""原生冻结包门禁：隔离生成真实 DOCX/XLSX/PPTX 及金融规范表格，不调用模型或生产数据。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def verify(bundle: Path) -> bool:
    executable = bundle / "Contents/MacOS/SJTU Learning Assistant" if bundle.suffix == ".app" else bundle
    if not executable.is_file():
        print(f"未找到可执行文件：{executable}", file=sys.stderr)
        return False
    with tempfile.TemporaryDirectory(prefix="sjtu-office-bundle-") as directory:
        output = Path(directory).resolve() / "result.json"
        result = subprocess.run([str(executable.resolve()), "--office-self-test", "--output", str(output)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
        if result.returncode or not output.is_file():
            detail = (result.stderr or result.stdout or "").strip()
            print(
                f"Office 自检进程失败：returncode={result.returncode}, output_exists={output.is_file()}"
                + (f", output={detail[:240]}" if detail else ""),
                file=sys.stderr,
            )
            return False
        report = json.loads(output.read_text(encoding="utf-8"))
        formats = {row.get("format") for row in report.get("scenarios", []) if row.get("ok") is True}
        financial = any(row.get("format") == "xlsx" and row.get("financial") is True
                        and row.get("ok") is True for row in report.get("scenarios", []))
        passed = (report.get("ok") is True and report.get("isolated_workspace") is True
                  and report.get("production_writes") == 0
                  and formats == {"docx", "pptx", "xlsx"} and financial)
        if not passed:
            print(
                f"Office 自检报告未通过：ok={report.get('ok')}, formats={sorted(formats)}, financial={financial}",
                file=sys.stderr,
            )
        return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    failure_detail = ""
    try:
        passed = verify(args.bundle)
    except Exception as exc:
        passed = False
        failure_detail = f"（{type(exc).__name__}: {exc}）"
        print(f"冻结包 Office 自检异常：{type(exc).__name__}: {exc}", file=sys.stderr)
    print("冻结包 Office 生成与回读检查" + ("通过。" if passed else f"失败{failure_detail}。"))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
