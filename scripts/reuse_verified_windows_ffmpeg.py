"""仅复用固定发行的 FFmpeg；原生验证仍由原 verify_ffmpeg.py 完整执行。"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import stat
import subprocess
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
URL = 'https://github.com/Augety-silence/sjtu-learning-assistant/releases/download/v2.1.5/SJTU-Learning-Assistant-2.1.5-Windows-x64-portable.zip'
# v2.1.5 同版本替换后重新核验：asset 893993652，82188515 bytes，
# 2026-12-17T04:32:36Z。官方资产 metadata、公开 sidecar 与两端独立下载一致；
# 仍固定完整 ZIP 摘要，不能按实时 metadata 动态信任后续替换的资产。
ARCHIVE_SHA256 = 'c8d6da5b28738adc21278b08d2d54970b04098ac8ec3bc458c02cebe1fe44f6d'
MAX_ARCHIVE = 100 * 1024 * 1024
FILES = ('build-manifest.json', 'bin/ffmpeg.exe', 'licenses/COPYING.LGPLv2.1',
         'source/FFmpeg-n7.1.3.tar.gz', 'source/build_ffmpeg.sh', 'source/verify_ffmpeg.py')


def extract_verified(archive: Path, stage: Path, *, root: Path = ROOT) -> None:
    if stage.exists() or archive.is_symlink() or not archive.is_file():
        raise ValueError('复用输入必须为新目录及普通文件。')
    if not 0 < archive.stat().st_size <= MAX_ARCHIVE:
        raise ValueError('复用归档大小无效。')
    if hashlib.sha256(archive.read_bytes()).hexdigest() != ARCHIVE_SHA256:
        raise ValueError('复用归档摘要不匹配。')
    with zipfile.ZipFile(archive) as source:
        selected = {}
        for name in FILES:
            matches = [item for item in source.infolist() if item.filename == '_internal/ffmpeg/' + name]
            if len(matches) != 1:
                raise ValueError('固定 FFmpeg 文件缺失或重复。')
            item = matches[0]
            if (item.flag_bits & 1 or stat.S_ISLNK(item.external_attr >> 16)
                    or item.is_dir() or not 0 < item.file_size <= MAX_ARCHIVE):
                raise ValueError('固定 FFmpeg 文件类型或大小无效。')
            selected[name] = source.read(item)
        for name in ('build_ffmpeg.sh', 'verify_ffmpeg.py'):
            if selected['source/' + name] != (root / 'scripts' / name).read_bytes():
                raise ValueError('当前 FFmpeg 构建配方与固定发行不一致。')
    stage.mkdir(parents=True)
    for name, data in selected.items():
        destination = stage / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', required=True, type=Path)
    parser.add_argument('--archive', required=True, type=Path)
    args = parser.parse_args(argv)
    if sys.platform != 'win32':
        parser.error('仅在 Windows 执行原生复用验证。')
    if args.archive.exists():
        parser.error('下载目标已存在。')
    args.archive.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(URL, timeout=60) as response, args.archive.open('xb') as output:
        size = 0
        while block := response.read(1024 * 1024):
            size += len(block)
            if size > MAX_ARCHIVE:
                raise ValueError('复用归档超过大小上限。')
            output.write(block)
    extract_verified(args.archive, args.stage)
    subprocess.run([sys.executable, str(ROOT / 'scripts/verify_ffmpeg.py'), '--stage', str(args.stage)], check=True)
    print('固定发行 FFmpeg 摘要、当前配方及原生完整验证通过。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
