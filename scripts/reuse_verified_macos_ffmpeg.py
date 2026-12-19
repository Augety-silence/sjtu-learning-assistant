"""复用固定 Mac 发行的媒体组件，保留当前配方和完整原生验证。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
URL = 'https://github.com/Augety-silence/sjtu-learning-assistant/releases/download/v2.1.6/SJTU-Learning-Assistant-2.1.6-macOS-arm64.zip'
# GitHub asset digest 与公开 SHA-256 sidecar 均已独立核对。
ARCHIVE_SHA256 = 'a1330cc98a43a8add0e9b829d968c549be8657845e1508a87d036822cdec78d4'
R6_TAG = 'v2.1.7-library-interface-20261220-r6'
R6_COMMIT = '340891aca847c7ab7ae0c89f7051d07000f891df'
R6_URL = f'https://github.com/Augety-silence/sjtu-learning-assistant/releases/download/{R6_TAG}/SJTU-Learning-Assistant-2.1.7-macOS-arm64.zip'
R6_ARCHIVE_SHA256 = '8fe9b84b708890fb54641fa5153f8e8a02904ec32b88270b7cbe324f21a06bca'
MAX_ARCHIVE = 100 * 1024 * 1024
FILES = ('build-manifest.json', 'bin/ffmpeg', 'licenses/COPYING.LGPLv2.1',
         'source/FFmpeg-n7.1.3.tar.gz', 'source/build_ffmpeg.sh', 'source/verify_ffmpeg.py')


def archive_identity(source_release):
    if source_release == 'legacy':
        return URL, ARCHIVE_SHA256
    if source_release == 'r6':
        return R6_URL, R6_ARCHIVE_SHA256
    raise ValueError('仅支持已固定摘要的 legacy 或 r6 发行。')


def extract_verified(archive, stage, *, root=ROOT, source_release='legacy'):
    _, expected_sha256 = archive_identity(source_release)
    if stage.name != 'ffmpeg' or stage.exists() or archive.is_symlink() or not archive.is_file():
        raise ValueError('复用输入必须为新目录及普通文件。')
    if not 0 < archive.stat().st_size <= MAX_ARCHIVE or hashlib.sha256(archive.read_bytes()).hexdigest() != expected_sha256:
        raise ValueError('固定 Mac 发行摘要不匹配。')
    selected = {}
    with zipfile.ZipFile(archive) as source:
        for name in FILES:
            matches = [item for item in source.infolist() if item.filename.endswith('/ffmpeg/' + name)
                and not stat.S_ISLNK(item.external_attr >> 16) and not item.is_dir()]
            if len(matches) != 1 or matches[0].flag_bits & 1 or not 0 < matches[0].file_size <= MAX_ARCHIVE:
                raise ValueError('固定媒体组件缺失或重复。')
            selected[name] = source.read(matches[0])
    for name in ('build_ffmpeg.sh', 'verify_ffmpeg.py'):
        if selected['source/' + name] != (root / 'scripts' / name).read_bytes():
            raise ValueError('当前配方与固定发行不一致。')
    stage.mkdir(parents=True)
    for name, data in selected.items():
        target = stage / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (stage / 'bin/ffmpeg').chmod(0o755)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', type=Path, required=True)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--source-release', choices=('legacy', 'r6'), default='legacy')
    args = parser.parse_args(argv)
    if sys.platform != 'darwin' or args.archive.exists():
        parser.error('仅在原生 Mac 使用新的下载目标。')
    args.archive.parent.mkdir(parents=True, exist_ok=True)
    url, archive_sha256 = archive_identity(args.source_release)
    with urllib.request.urlopen(url, timeout=60) as response, args.archive.open('xb') as output:
        size = 0
        while block := response.read(1024 * 1024):
            size += len(block)
            if size > MAX_ARCHIVE: raise ValueError('复用归档超过大小上限。')
            output.write(block)
    if args.source_release == 'legacy':
        extract_verified(args.archive, args.stage)
    else:
        extract_verified(args.archive, args.stage, source_release=args.source_release)
    # 固定发行经过codesign，保留原清单作出处；先执行完整包内验证，
    # 再为新构建的原样stage记录真实摘要。ZIP固定摘要绑定已签名的实际字节。
    from verify_ffmpeg import verify, verify_no_vendor_binaries
    verify_no_vendor_binaries(args.stage)
    manifest = verify(args.stage, packaged=True)
    original = json.loads((args.stage / 'build-manifest.json').read_text())
    manifest['reuse_archive_sha256'] = archive_sha256
    manifest['reuse_original_binary_sha256'] = original['binary_sha256']
    if args.source_release == 'r6':
        manifest.update(reuse_release_tag=R6_TAG, reuse_release_commit=R6_COMMIT)
    (args.stage / 'build-manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    subprocess.run([sys.executable, str(ROOT / 'scripts/verify_ffmpeg.py'), '--stage', str(args.stage)], check=True)
    return 0


if __name__ == '__main__':
    main()
