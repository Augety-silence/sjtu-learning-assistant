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


def test_stream_close_failure_still_releases_directory_descriptors(tmp_path):
    from sjtu_learning_assistant import backup_service

    root = tmp_path.resolve()
    directory = root / "nested"
    directory.mkdir()
    target = directory / "synthetic.pdf"
    target.write_bytes(b"controlled-data")
    opened = list()
    real_open, real_fdopen, real_fstat, real_close = os.open, os.fdopen, os.fstat, os.close
    supported = _dir_fd_supported()
    caller_error = OSError("合成调用方读取失败")
    close_error = RuntimeError("合成流关闭失败")

    def track_open(path, flags, dir_fd=None):
        descriptor = real_open(path, flags) if dir_fd is None else real_open(path, flags, dir_fd=dir_fd)
        opened.append(descriptor)
        return descriptor

    class FailingCloseStream:
        def __init__(self, stream):
            self.stream = stream

        def read(self):
            return self.stream.read()

        def close(self):
            self.stream.close()
            raise close_error

    def wrap_stream(descriptor, mode):
        return FailingCloseStream(real_fdopen(descriptor, mode))

    with patch("sjtu_learning_assistant.backup_service._dir_fd_supported", return_value=supported), patch(
        "sjtu_learning_assistant.backup_service.os.open", side_effect=track_open
    ), patch("sjtu_learning_assistant.backup_service.os.fdopen", side_effect=wrap_stream):
        with pytest.raises(RuntimeError) as caught:
            with backup_service.open_controlled_file(root, str(target)) as (stream, size):
                assert size == len(b"controlled-data")
                assert stream.read() == b"controlled-data"
                raise caller_error

    assert caught.value is close_error
    assert caught.value.__context__ is caller_error
    # POSIX 使用真实根目录、子目录和文件 fd；Windows 使用原 fallback 文件 fd。
    assert len(opened) == (3 if supported else 1)
    leaked = list()
    for descriptor in opened:
        try:
            real_fstat(descriptor)
            leaked.append(descriptor)
        except OSError:
            pass
    try:
        assert not leaked, "流关闭异常跳过了目录描述符释放"
        assert target.read_bytes() == b"controlled-data"
    finally:
        for descriptor in leaked:
            real_close(descriptor)
