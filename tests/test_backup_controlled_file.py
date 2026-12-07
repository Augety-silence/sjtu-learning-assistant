"""受控备份文件在元数据/流初始化失败时释放文件描述符。"""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest

from sjtu_learning_assistant.backup_service import BackupError, _dir_fd_supported, open_controlled_file


@pytest.mark.parametrize("stage", ("verify", "inspect", "stream", "normal_verify", "normal_stream"))
def test_fallback_open_releases_descriptor_after_initialization_failure(tmp_path, stage):
    root = tmp_path.resolve()
    target = root / "synthetic.pdf"
    target.write_bytes(b"controlled-data")
    opened = list()
    real_open, real_fstat, real_close = os.open, os.fstat, os.close
    checks = 0
    supported = _dir_fd_supported() if stage.startswith("normal_") else False
    stage = stage.removeprefix("normal_")

    def track_open(path, flags, dir_fd=None):
        descriptor = real_open(path, flags) if dir_fd is None else real_open(path, flags, dir_fd=dir_fd)
        opened.append(descriptor)
        return descriptor

    def inspect_descriptor(descriptor):
        nonlocal checks
        checks += 1
        if (stage == "verify" and checks == 1) or (stage == "inspect" and checks == 2):
            raise OSError("合成元数据读取失败")
        return real_fstat(descriptor)

    with patch("sjtu_learning_assistant.backup_service._dir_fd_supported", return_value=supported), patch(
        "sjtu_learning_assistant.backup_service.os.open", side_effect=track_open
    ), patch("sjtu_learning_assistant.backup_service.os.fstat", side_effect=inspect_descriptor):
        if stage == "stream":
            with patch("sjtu_learning_assistant.backup_service.os.fdopen", side_effect=OSError("合成流初始化失败")), pytest.raises(BackupError):
                with open_controlled_file(root, str(target)):
                    pytest.fail("初始化失败后不应进入调用方")
        else:
            with pytest.raises(BackupError):
                with open_controlled_file(root, str(target)):
                    pytest.fail("初始化失败后不应进入调用方")

    assert opened
    leaked = list()
    for descriptor in opened:
        try:
            real_fstat(descriptor)
            leaked.append(descriptor)
        except OSError:
            pass
    try:
        assert not leaked, "失败的受控文件初始化仍占用描述符"
        assert target.read_bytes() == b"controlled-data"
    finally:
        # 基线失败也清理测试自己发现的描述符，不污染后续用例。
        for descriptor in leaked:
            real_close(descriptor)
