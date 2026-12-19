"""只收集同一次双平台原生构建通过的临时验证包。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil

VERSION = '2.1.7'
ASSETS = (
    f'SJTU-Learning-Assistant-{VERSION}-Windows-x64-Setup.exe',
    f'SJTU-Learning-Assistant-{VERSION}-Windows-x64-portable.zip',
    f'SJTU-Learning-Assistant-{VERSION}-macOS-arm64.dmg',
)


def unique(directory, name):
    matches = list(directory.rglob(name))
    if len(matches) != 1 or not matches[0].is_file() or matches[0].is_symlink():
        raise ValueError('候选产物缺失、重复或不是普通文件：' + name)
    return matches[0]


def collect(directory, output):
    reports = {}
    for name in ('campus-popup-source.json', 'campus-popup-frozen.json',
                 'windows-campus-source-result.json', 'windows-campus-native-report.json',
                 'windows-normal-startup.json', 'windows-setup-native.json'):
        report = json.loads(unique(directory, name).read_text(encoding='utf-8'))
        native = report.get('native', report)
        if name.startswith('windows-campus'):
            if native.get('result') != 'passed' or not native.get('checks') or not all(value is True for value in native['checks'].values()):
                raise ValueError('Windows 原生网页验收未通过。')
        elif report.get('ok') is not True:
            raise ValueError('原生或安装验收未通过：' + name)
        if name.startswith('campus-popup') and (not report.get('checks') or not all(value is True for value in report['checks'].values())):
            raise ValueError('Mac 独立页面验收未通过。')
        reports[name] = report
    selected = []
    for name in ASSETS:
        asset = unique(directory, name)
        sidecar = unique(directory, name + '.sha256')
        digest = hashlib.sha256(asset.read_bytes()).hexdigest()
        fields = sidecar.read_text(encoding='utf-8-sig').strip().split()
        if asset.stat().st_size < 1_000_000 or len(fields) != 2 or fields[0] != digest or fields[1].lstrip('*') != name:
            raise ValueError('候选安装包摘要无效：' + name)
        selected.append((asset, sidecar))
    trust_path = unique(directory, 'windows-download-trust.json')
    trust = json.loads(trust_path.read_text(encoding='utf-8'))
    if (trust.get('schema') != 1 or trust.get('version') != VERSION or
            trust.get('smartscreen_reputation') != 'not-measured' or
            trust.get('smartscreen_warning_may_remain') is not True or
            type(trust.get('publisher_verified')) is not bool or type(trust.get('files')) is not dict):
        raise ValueError('Windows 下载信任清单无效。')
    signature_reports = []
    for name in ('windows-executable-authenticode.json', 'windows-setup-authenticode.json'):
        report = json.loads(unique(directory, name).read_text(encoding='utf-8'))
        if (report.get('schema') != 1 or type(report.get('publisher_verified')) is not bool or
                trust['files'].get(report.get('file')) != report or
                report.get('smartscreen_reputation') != 'not-measured'):
            raise ValueError('Windows 签名证据与下载清单不一致。')
        if report['publisher_verified']:
            if (report.get('trust_status') != 'signed-and-verified' or report.get('mode') != 'required' or
                    report.get('signature_status') != 'Valid' or report.get('timestamp_present') is not True or
                    report.get('signtool_verified') is not True or not report.get('signer_subject') or not report.get('signer_thumbprint')):
                raise ValueError('Windows 受信任发布者证据不完整。')
        elif report.get('trust_status') not in {'unsigned', 'signed-unpinned'}:
            raise ValueError('Windows 发布者证据状态无效。')
        signature_reports.append(report)
    if trust['publisher_verified'] != all(report['publisher_verified'] for report in signature_reports):
        raise ValueError('Windows 下载清单发布者声明不一致。')
    for asset, _ in selected[:2]:
        bound = trust['files'].get(asset.name, {})
        if bound.get('sha256') != hashlib.sha256(asset.read_bytes()).hexdigest() or bound.get('size') != asset.stat().st_size:
            raise ValueError('Windows 下载信任清单与最终发行字节不一致。')
    if trust['files'][ASSETS[1]].get('embedded_executable_sha256') != signature_reports[0].get('sha256'):
        raise ValueError('Windows 便携包与原生主程序证据不一致。')
    output.mkdir(parents=True, exist_ok=False)
    for asset, sidecar in selected:
        shutil.copyfile(asset, output / asset.name)
        shutil.copyfile(sidecar, output / sidecar.name)
    (output / 'native-verification.json').write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding='utf-8')
    shutil.copyfile(trust_path, output / trust_path.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    collect(args.directory, args.output)


if __name__ == '__main__':
    main()
