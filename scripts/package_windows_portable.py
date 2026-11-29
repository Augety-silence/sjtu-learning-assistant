"""完整打包 Windows 便携目录，包含隐藏资源并回读核对每个文件。"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import zipfile


def package_portable(bundle: Path, output: Path) -> int:
    bundle = bundle.resolve(strict=True)
    output = output.resolve()
    if output.is_relative_to(bundle):
        raise ValueError("ZIP 输出不能位于应用目录内。")
    if not (bundle / "SJTU Learning Assistant.exe").is_file():
        raise ValueError("缺少 Windows 主程序。")
    files = {}
    for directory, folders, names in os.walk(bundle):
        for name in sorted(folders + names):
            path = Path(directory) / name
            if path.is_symlink():
                raise ValueError("便携目录不允许符号链接：" + name)
        folders.sort()
        for name in sorted(names):
            path = Path(directory) / name
            files[path.relative_to(bundle).as_posix()] = path
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for name, path in files.items():
                archive.write(path, name)
        with zipfile.ZipFile(temporary) as archive:
            if set(archive.namelist()) != set(files) or archive.testzip() is not None:
                raise ValueError("便携 ZIP 文件清单或 CRC 校验失败。")
            for name, path in files.items():
                with archive.open(name) as reader, path.open("rb") as source:
                    if hashlib.file_digest(reader, "sha256").digest() != hashlib.file_digest(source, "sha256").digest():
                        raise ValueError("便携 ZIP 内容不一致：" + name)
        os.replace(temporary, output)
        return len(files)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(f"Windows 便携 ZIP 回读通过：{package_portable(args.bundle, args.output)} 个文件")
