"""将明确选择的课件流式打包，保留目录结构并原子保存。"""

from __future__ import annotations

import os
import re
import shutil
import stat
import tempfile
from pathlib import Path
from typing import Callable
from zipfile import ZIP_DEFLATED, ZipFile


class MaterialBundleError(ValueError):
    pass


def validate_source_ids(source_ids: object) -> list[str]:
    if not isinstance(source_ids, list) or not source_ids or len(source_ids) > 20000:
        raise MaterialBundleError("请选择需要打包的课件。")
    if any(type(value) is not str or not value.strip() or len(value) > 255
           or "\x00" in value for value in source_ids):
        raise MaterialBundleError("课件标识不正确。")
    return list(dict.fromkeys(source_ids))


def _portable_part(value: str) -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).rstrip(" .") or "文件"
    if re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", value, re.I):
        value = "_" + value
    return value


def export_material_bundle(source_ids: object, destination: str, *,
                           archive_root: Path, resolve_file: Callable[[str], Path]) -> dict:
    identities = validate_source_ids(source_ids)
    # 首次批量下载时目录可能尚未创建；由现有归档下载服务创建并验证它。
    root = archive_root.expanduser().resolve()
    selected = Path(destination).expanduser()
    target = selected.parent.resolve(strict=True) / selected.name
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise MaterialBundleError("保存位置不是普通文件，请重新选择。")
    descriptor, temporary = tempfile.mkstemp(prefix=".课件打包-", suffix=".zip", dir=target.parent)
    os.close(descriptor)
    temp_path = Path(temporary)
    count = 0
    names: set[str] = set()
    paths: set[Path] = set()
    try:
        with ZipFile(temp_path, "w", compression=ZIP_DEFLATED, compresslevel=6) as bundle:
            for source_id in identities:
                # 复用课件服务的路径验证；仅缺失的课件走现有归档下载。
                path = resolve_file(source_id)
                relative = path.relative_to(root)
                if path in paths:
                    continue
                if path == target or path == temp_path:
                    raise MaterialBundleError("打包目标不能覆盖所选课件，请选择其他保存位置。")
                portable = Path(*(_portable_part(part) for part in relative.parts)).as_posix()
                name = portable
                index = 2
                while name.casefold() in names:
                    original = Path(portable)
                    name = original.with_name(f"{original.stem} ({index}){original.suffix}").as_posix()
                    index += 1
                with path.open("rb") as source:
                    before = os.fstat(source.fileno())
                    current = path.stat(follow_symlinks=False)
                    if not stat.S_ISREG(before.st_mode) or (current.st_dev, current.st_ino) != (before.st_dev, before.st_ino):
                        raise MaterialBundleError("课件在打包过程中发生变化，请重试。")
                    with bundle.open(name, "w", force_zip64=True) as output:
                        shutil.copyfileobj(source, output, length=1024 * 1024)
                    after = os.fstat(source.fileno())
                    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                        raise MaterialBundleError("课件在打包过程中发生变化，请重试。")
                paths.add(path)
                names.add(name.casefold())
                count += 1
        # 部分文件失败时不生成半成品，也不覆盖已有下载。
        if target.is_symlink():
            raise MaterialBundleError("保存位置已变化，请重新选择。")
        os.replace(temp_path, target)
        return dict(status="saved", filename=target.name, file_count=count, size=target.stat().st_size)
    finally:
        temp_path.unlink(missing_ok=True)
