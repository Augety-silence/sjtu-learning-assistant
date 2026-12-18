"""有界重试 hdiutil 的明确 busy 故障，验证成功后才替换目标 DMG。"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

HDIUTIL = '/usr/bin/hdiutil'
BUSY_ERROR = b'hdiutil: create failed - Resource busy'
MAX_ATTEMPTS = 3
COMMAND_TIMEOUT = 120


def create_dmg(source: Path, output: Path, volume: str) -> int:
    if not source.is_dir() or output.suffix != '.dmg' or output.is_symlink():
        raise ValueError('DMG 输入或目标无效。')
    if not output.parent.is_dir() or (output.exists() and not output.is_file()):
        raise ValueError('DMG 目标目录无效。')
    for attempt in range(1, MAX_ATTEMPTS + 1):
        # 每次只清理自己创建的临时目录；不卸载其他磁盘或覆盖已有包。
        with tempfile.TemporaryDirectory(prefix='.sjtu-dmg-', dir=output.parent) as directory:
            candidate = Path(directory) / output.name
            try:
                result = subprocess.run(
                    [HDIUTIL, 'create', '-volname', volume, '-srcfolder', str(source),
                     '-ov', '-format', 'UDZO', str(candidate)],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=COMMAND_TIMEOUT,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                raise ValueError('DMG 创建超时，原目标保留。') from None
            if result.returncode != 0:
                if result.stderr.strip() != BUSY_ERROR or attempt == MAX_ATTEMPTS:
                    raise ValueError('DMG 创建失败，原目标保留。')
            else:
                if candidate.is_symlink() or not candidate.is_file() or candidate.stat().st_size == 0:
                    raise ValueError('DMG 创建未产生有效文件，原目标保留。')
                try:
                    verified = subprocess.run(
                        [HDIUTIL, 'verify', str(candidate)], stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE, timeout=COMMAND_TIMEOUT, check=False,
                    )
                except subprocess.TimeoutExpired:
                    raise ValueError('DMG 完整性校验超时，原目标保留。') from None
                if verified.returncode != 0:
                    raise ValueError('DMG 完整性校验失败，原目标保留。')
                os.replace(candidate, output)
                return attempt
        print(f'hdiutil 暂时忙，准备第 {attempt + 1}/{MAX_ATTEMPTS} 次创建。', flush=True)
        time.sleep(attempt)
    raise ValueError('DMG 创建未完成。')


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--volume', required=True)
    args = parser.parse_args(argv)
    if sys.platform != 'darwin':
        parser.error('DMG 只能在 macOS 创建。')
    attempts = create_dmg(args.source, args.output, args.volume)
    print(f'DMG 创建与完整性验证通过，尝试次数：{attempts}。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
