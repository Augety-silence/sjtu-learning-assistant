"""解析 GitHub Windows 签名配置；未完整配置时拒绝选择签名 runner。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

try:
    from scripts.windows_release_signing import signing_config
except ModuleNotFoundError:
    from windows_release_signing import signing_config


def resolve(environment: dict[str, str]) -> dict:
    values = dict(environment)
    if not values.get("SJTU_WINDOWS_SIGNING_MODE"):
        values.pop("SJTU_WINDOWS_SIGNING_MODE", None)
    config = signing_config(values)
    runner = values.get("SJTU_WINDOWS_SIGNING_RUNNER") or "hosted"
    if runner not in {"hosted", "self-hosted"}:
        raise ValueError("Windows 签名 runner 只支持 hosted 或 self-hosted。")
    if config["mode"] == "required":
        if runner != "self-hosted":
            raise ValueError("required 签名需要已配置证书提供器的 sjtu-code-signing Windows runner。")
        labels = ["self-hosted", "Windows", "X64", "sjtu-code-signing"]
    else:
        if runner != "hosted":
            raise ValueError("未签名构建不能使用持有发布身份的签名 runner。")
        labels = ["windows-latest"]
    return dict(mode=config["mode"], runner=labels)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--github-output", type=Path, required=True)
    args = parser.parse_args()
    result = resolve(dict(os.environ))
    with args.github_output.open("a", encoding="utf-8") as stream:
        stream.write("windows_signing_mode=" + result["mode"] + "\n")
        stream.write("windows_signing_runner=" + json.dumps(result["runner"], separators=(",", ":")) + "\n")
    print("Windows 签名构建配置已核验：" + result["mode"])


if __name__ == "__main__":
    main()
