"""固定r6归档复用、签后清单与同一候选的完整门禁。"""
import hashlib
import io
import json
from pathlib import Path
import stat
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest
import yaml

from scripts import reuse_verified_macos_ffmpeg as mac
from scripts import reuse_verified_windows_ffmpeg as win


ROOT = Path(__file__).resolve().parents[1]


def fixture_archive(root, module, fault=None):
    (root / 'scripts').mkdir()
    for name in ('build_ffmpeg.sh', 'verify_ffmpeg.py'):
        (root / 'scripts' / name).write_bytes((ROOT / 'scripts' / name).read_bytes())
    archive = root / 'fixture.zip'
    with zipfile.ZipFile(archive, 'w') as stream:
        for name in module.FILES:
            if module is win:
                prefix = '_internal/ffmpeg/'
            else:
                prefix = ('App.app/Contents/Frameworks/ffmpeg/' if name == 'bin/ffmpeg'
                          else 'App.app/Contents/Resources/ffmpeg/')
            info = zipfile.ZipInfo(prefix + name)
            data = b'signed-r6-binary'
            if name == 'build-manifest.json':
                data = json.dumps(dict(binary_sha256='original-stage-hash')).encode()
            elif name.startswith('source/') and name.endswith(('.sh', '.py')):
                data = (root / 'scripts' / name.split('/')[-1]).read_bytes()
                if fault == 'recipe':
                    data += b'changed'
            if fault == 'link' and name.startswith('bin/'):
                info.external_attr = stat.S_IFLNK << 16
            stream.writestr(info, data)
            if fault == 'duplicate' and name.startswith('bin/'):
                stream.writestr(info, data)
        stream.writestr('../../outside', b'ignore-unselected-data')
        if module is mac:
            # r6包将Resources的清单通过Frameworks软链接引用；只提取普通文件。
            link = zipfile.ZipInfo('App.app/Contents/Frameworks/ffmpeg/build-manifest.json')
            link.external_attr = stat.S_IFLNK << 16
            stream.writestr(link, b'../../Resources/ffmpeg/build-manifest.json')
    return archive


def test_sources_are_independently_pinned_and_old_defaults_remain():
    assert win.archive_identity('legacy') == (win.URL, win.ARCHIVE_SHA256)
    assert mac.archive_identity('legacy') == (mac.URL, mac.ARCHIVE_SHA256)
    assert '/v2.1.5/' in win.URL and '/v2.1.6/' in mac.URL
    assert win.R6_ARCHIVE_SHA256 == '4e7789a95cad0a6d14c28e7cfde4dde1ff9a5ef1a8c80319c16a33a18e6f7177'
    assert mac.R6_ARCHIVE_SHA256 == '8fe9b84b708890fb54641fa5153f8e8a02904ec32b88270b7cbe324f21a06bca'
    for module in (win, mac):
        assert f'/{module.R6_TAG}/' in module.R6_URL
        assert module.R6_COMMIT == '340891aca847c7ab7ae0c89f7051d07000f891df'
        with pytest.raises(ValueError):
            module.archive_identity('latest')


@pytest.mark.parametrize('module', [win, mac])
def test_r6_extracts_only_fixed_files_with_current_recipe(tmp_path, monkeypatch, module):
    archive = fixture_archive(tmp_path, module)
    monkeypatch.setattr(module, 'R6_ARCHIVE_SHA256', hashlib.sha256(archive.read_bytes()).hexdigest())
    stage = tmp_path / 'ffmpeg'
    module.extract_verified(archive, stage, root=tmp_path, source_release='r6')
    assert {path.relative_to(stage).as_posix() for path in stage.rglob('*') if path.is_file()} == set(module.FILES)
    assert not (tmp_path.parent / 'outside').exists()
    for name in ('build_ffmpeg.sh', 'verify_ffmpeg.py'):
        assert (stage / 'source' / name).read_bytes() == (tmp_path / 'scripts' / name).read_bytes()


@pytest.mark.parametrize('module', [win, mac])
@pytest.mark.parametrize('fault', ['hash', 'recipe', 'duplicate', 'link'])
def test_r6_invalid_archive_never_creates_stage(tmp_path, monkeypatch, module, fault):
    archive = fixture_archive(tmp_path, module, fault)
    if fault != 'hash':
        monkeypatch.setattr(module, 'R6_ARCHIVE_SHA256', hashlib.sha256(archive.read_bytes()).hexdigest())
    stage = tmp_path / 'ffmpeg'
    with pytest.raises(ValueError):
        module.extract_verified(archive, stage, root=tmp_path, source_release='r6')
    assert not stage.exists()


@pytest.mark.parametrize('module', [win, mac])
def test_r6_cli_runs_native_checks_before_recording_verified_origin(tmp_path, monkeypatch, module):
    archive = fixture_archive(tmp_path, module)
    data = archive.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(module, 'R6_ARCHIVE_SHA256', digest)
    monkeypatch.setattr(module, 'ROOT', tmp_path)
    monkeypatch.setattr(module.sys, 'platform', 'win32' if module is win else 'darwin')
    stage = tmp_path / 'ffmpeg'
    events = []

    def fetch(url, timeout):
        assert url == module.R6_URL and timeout == 60
        events.append('download')
        return io.BytesIO(data)

    def packaged_verify(value, *, packaged):
        assert value == stage and packaged is True
        assert json.loads((stage / 'build-manifest.json').read_text())['binary_sha256'] == 'original-stage-hash'
        events.append('signed_package_verified')
        return dict(binary_sha256=hashlib.sha256(b'signed-r6-binary').hexdigest())

    def native(command, *, check):
        assert check is True
        assert command == [module.sys.executable, str(tmp_path / 'scripts/verify_ffmpeg.py'), '--stage', str(stage)]
        events.append('native_stage_verified')

    monkeypatch.setattr(module.urllib.request, 'urlopen', fetch)
    monkeypatch.setattr(module.subprocess, 'run', native)
    monkeypatch.setitem(sys.modules, 'verify_ffmpeg', SimpleNamespace(verify=packaged_verify,
        verify_no_vendor_binaries=lambda value: events.append('vendor_check')))
    assert module.main(['--source-release', 'r6', '--archive', str(tmp_path / 'download.zip'), '--stage', str(stage)]) == 0
    manifest = json.loads((stage / 'build-manifest.json').read_text())
    assert manifest['reuse_archive_sha256'] == digest
    assert manifest['reuse_release_tag'] == module.R6_TAG
    assert manifest['reuse_release_commit'] == module.R6_COMMIT
    if module is mac:
        assert events == ['download', 'vendor_check', 'signed_package_verified', 'native_stage_verified']
        assert manifest['reuse_original_binary_sha256'] == 'original-stage-hash'
        assert manifest['binary_sha256'] == hashlib.sha256(b'signed-r6-binary').hexdigest()
    else:
        assert events == ['download', 'native_stage_verified']
        assert manifest['binary_sha256'] == 'original-stage-hash'


@pytest.mark.parametrize('module', [win, mac])
def test_r6_native_rejection_blocks_success_and_keeps_original_manifest(tmp_path, monkeypatch, module):
    archive = fixture_archive(tmp_path, module)
    data = archive.read_bytes()
    monkeypatch.setattr(module, 'R6_ARCHIVE_SHA256', hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(module.sys, 'platform', 'win32' if module is win else 'darwin')
    monkeypatch.setattr(module.urllib.request, 'urlopen', lambda url, timeout: io.BytesIO(data))
    def rejected(*args, **kwargs):
        raise subprocess.CalledProcessError(1, 'native gate')
    monkeypatch.setattr(module.subprocess, 'run', rejected)
    monkeypatch.setitem(sys.modules, 'verify_ffmpeg', SimpleNamespace(verify=rejected,
        verify_no_vendor_binaries=lambda value: None))
    stage = tmp_path / 'ffmpeg'
    with pytest.raises(subprocess.CalledProcessError):
        module.main(['--source-release', 'r6', '--archive', str(tmp_path / 'download.zip'), '--stage', str(stage)])
    assert json.loads((stage / 'build-manifest.json').read_text()) == dict(binary_sha256='original-stage-hash')


@pytest.mark.parametrize('module', [win, mac])
def test_r6_cli_wrong_download_cannot_fall_back_or_reach_native_gate(tmp_path, monkeypatch, module):
    urls = []
    monkeypatch.setattr(module.sys, 'platform', 'win32' if module is win else 'darwin')
    def fetch(url, timeout):
        urls.append(url)
        return io.BytesIO(b'unknown replacement')
    monkeypatch.setattr(module.urllib.request, 'urlopen', fetch)
    monkeypatch.setattr(module.subprocess, 'run', lambda *args, **kwargs: pytest.fail('摘要错误不能到达原生门禁'))
    stage = tmp_path / 'ffmpeg'
    with pytest.raises(ValueError, match='摘要'):
        module.main(['--source-release', 'r6', '--archive', str(tmp_path / 'download.zip'), '--stage', str(stage)])
    assert urls == [module.R6_URL] and not stage.exists()


def test_release_reuse_keeps_stage_and_all_native_publication_gates():
    source = (ROOT / '.github/workflows/release.yml').read_text()
    workflow = yaml.safe_load(source)
    for job in ('windows-release', 'macos-release'):
        steps = workflow['jobs'][job]['steps']
        restore = next(step for step in steps if 'Reuse the fixed r6' in step.get('name', ''))
        assert '--source-release r6' in restore['run']
        assert 'GITHUB_WORKSPACE/dist/ffmpeg' in restore['run']
    windows = source.split('  windows-release:\n', 1)[1].split('  macos-release:\n', 1)[0]
    macos = source.split('  macos-release:\n', 1)[1].split('  publish-release:\n', 1)[0]
    for section, platform, build in ((windows, 'windows', 'Build self-contained Windows app'),
                                     (macos, 'macos', 'Build and natively verify app')):
        assert section.index(f'scripts/reuse_verified_{platform}_ffmpeg.py --source-release r6') < section.index(build)
        assert 'SJTU_FFMPEG_SKIP_BUILD=1' in section
        assert 'GITHUB_WORKSPACE/dist/ffmpeg' in section and '--stage dist/ffmpeg' in section
        assert 'scripts/prepare_release_evidence.py --platform' in section
        assert 'continue-on-error' not in section
    for gate in ('Verify no-argument EXE under a restricted Medium token',
                 'Verify real EXE recovery from an unwritable old WebView2 directory',
                 'Verify frozen MCP discovery', 'Verify frozen Office generation',
                 'Execute native evidence gates and produce all checksum sidecars'):
        assert gate in windows
    assert 'scripts/check_packaged_mcp.py' in macos and 'scripts/build_macos_dmg.sh' in macos
    publisher = source.split('  publish-release:\n', 1)[1].split('  publish-macos-zip:\n', 1)[0]
    for job in ('release-checks', 'windows-preflight', 'windows-release', 'macos-release'):
        assert f"needs.{job}.result == 'success'" in publisher
