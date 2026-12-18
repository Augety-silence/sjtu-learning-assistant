"""制作失败必须保留已有发行包；仅明确的 busy 故障允许有限重试。"""
from pathlib import Path
import subprocess
from unittest.mock import Mock

import pytest

from scripts import create_macos_dmg as dmg


@pytest.fixture
def inputs(tmp_path):
    source = tmp_path / '中文 空格 源'
    source.mkdir()
    (source / 'original').write_bytes(b'learning materials')
    output = tmp_path / '中文 空格 包.dmg'
    output.write_bytes(b'previous verified package')
    return source, output


def install_runner(monkeypatch, errors, *, verification=0):
    calls = []

    def run(command, **kwargs):
        assert command[0] == dmg.HDIUTIL
        assert kwargs == dict(stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=dmg.COMMAND_TIMEOUT, check=False)
        calls.append(command)
        if command[1] == 'verify':
            assert Path(command[-1]).read_bytes() == b'new dmg'
            return subprocess.CompletedProcess(command, verification, b'', b'')
        error = errors.pop(0)
        Path(command[-1]).write_bytes(b'partial dmg' if error else b'new dmg')
        return subprocess.CompletedProcess(command, int(bool(error)), b'', error)

    monkeypatch.setattr(dmg.subprocess, 'run', run)
    sleeper = Mock()
    monkeypatch.setattr(dmg.time, 'sleep', sleeper)
    return calls, sleeper


def test_busy_then_success_verifies_and_atomically_replaces(monkeypatch, inputs):
    source, output = inputs
    calls, sleeper = install_runner(monkeypatch, [dmg.BUSY_ERROR + b'\n', b''])
    assert dmg.create_dmg(source, output, 'SJTU 2.1.6') == 2
    assert [call[1] for call in calls] == ['create', 'create', 'verify']
    assert all(call[call.index('-srcfolder') + 1] == str(source)
               for call in calls if call[1] == 'create')
    assert output.read_bytes() == b'new dmg'
    assert (source / 'original').read_bytes() == b'learning materials'
    assert not list(output.parent.glob('.sjtu-dmg-*'))
    sleeper.assert_called_once_with(1)


def test_busy_is_limited_to_three_attempts_and_preserves_old_package(monkeypatch, inputs):
    source, output = inputs
    calls, sleeper = install_runner(monkeypatch, [dmg.BUSY_ERROR] * 3)
    with pytest.raises(ValueError, match='创建失败'):
        dmg.create_dmg(source, output, 'SJTU 2.1.6')
    assert len(calls) == 3
    assert [call.args for call in sleeper.call_args_list] == [(1,), (2,)]
    assert output.read_bytes() == b'previous verified package'
    assert not list(output.parent.glob('.sjtu-dmg-*'))


@pytest.mark.parametrize('error', [b'hdiutil: create failed - Permission denied',
                                  dmg.BUSY_ERROR + b'\nfatal unrelated error'])
def test_other_errors_are_not_retried(monkeypatch, inputs, error):
    source, output = inputs
    calls, sleeper = install_runner(monkeypatch, [error])
    with pytest.raises(ValueError, match='创建失败'):
        dmg.create_dmg(source, output, 'SJTU 2.1.6')
    assert len(calls) == 1
    sleeper.assert_not_called()
    assert output.read_bytes() == b'previous verified package'


def test_invalid_image_does_not_replace_or_retry(monkeypatch, inputs):
    source, output = inputs
    calls, sleeper = install_runner(monkeypatch, [b''], verification=1)
    with pytest.raises(ValueError, match='完整性校验失败'):
        dmg.create_dmg(source, output, 'SJTU 2.1.6')
    assert [call[1] for call in calls] == ['create', 'verify']
    sleeper.assert_not_called()
    assert output.read_bytes() == b'previous verified package'
    assert not list(output.parent.glob('.sjtu-dmg-*'))


def test_timeout_preserves_old_package_without_retry(monkeypatch, inputs):
    source, output = inputs
    runner = Mock(side_effect=subprocess.TimeoutExpired('private command', dmg.COMMAND_TIMEOUT))
    sleeper = Mock()
    monkeypatch.setattr(dmg.subprocess, 'run', runner)
    monkeypatch.setattr(dmg.time, 'sleep', sleeper)
    with pytest.raises(ValueError, match='创建超时') as caught:
        dmg.create_dmg(source, output, 'SJTU 2.1.6')
    assert 'private command' not in str(caught.value)
    runner.assert_called_once()
    sleeper.assert_not_called()
    assert output.read_bytes() == b'previous verified package'
    assert not list(output.parent.glob('.sjtu-dmg-*'))
