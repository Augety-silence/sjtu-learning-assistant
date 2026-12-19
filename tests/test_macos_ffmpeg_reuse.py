"""固定发行复用必须拒绝错误归档和模糊的组件目录。"""
import hashlib
import os
from pathlib import Path
import zipfile

import pytest

from scripts import reuse_verified_macos_ffmpeg as reuse


def archive_fixture(root, monkeypatch, *, duplicate=False):
    (root / 'scripts').mkdir()
    for name in ('build_ffmpeg.sh','verify_ffmpeg.py'):
        (root / 'scripts' / name).write_bytes(b'fixed-recipe')
    archive = root / 'release.zip'
    with zipfile.ZipFile(archive,'w') as output:
        for name in reuse.FILES:
            data = b'fixed-recipe' if name.endswith(('.sh','.py')) else b'fixture'
            output.writestr('App.app/Contents/Resources/ffmpeg/' + name, data)
        if duplicate: output.writestr('Other.app/Contents/Resources/ffmpeg/bin/ffmpeg', b'fixture')
    monkeypatch.setattr(reuse, 'ARCHIVE_SHA256', hashlib.sha256(archive.read_bytes()).hexdigest())
    return archive


def test_verified_archive_retains_recipe_source_license_and_executable(tmp_path, monkeypatch):
    archive = archive_fixture(tmp_path, monkeypatch)
    stage = tmp_path / 'ffmpeg'
    reuse.extract_verified(archive, stage, root=tmp_path)
    # Windows 不提供 POSIX 执行位，归档内容检查仍在所有平台执行。
    if os.name == 'posix':
        assert (stage / 'bin/ffmpeg').stat().st_mode & 0o111
    assert {p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_file()} == set(reuse.FILES)


@pytest.mark.parametrize('fault', ['hash','duplicate','stage_name'])
def test_invalid_reuse_never_materializes_stage(tmp_path, monkeypatch, fault):
    archive = archive_fixture(tmp_path, monkeypatch, duplicate=fault=='duplicate')
    stage = tmp_path / ('wrong-name' if fault=='stage_name' else 'ffmpeg')
    if fault=='hash': monkeypatch.setattr(reuse,'ARCHIVE_SHA256','0'*64)
    with pytest.raises(ValueError): reuse.extract_verified(archive, stage, root=tmp_path)
    assert not stage.exists()
