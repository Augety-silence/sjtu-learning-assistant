"""临时下载失败的描述符回收与原始错误保护，仅使用合成 HTTP。"""
import os
import tempfile
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest

from sjtu_learning_assistant import archive_service


@pytest.mark.parametrize('phase', ('fdopen', 'client', 'stream'))
def test_temporary_download_failure_releases_descriptors_before_removing_file(tmp_path, monkeypatch, phase):
    opened = []
    real_mkstemp, real_fstat, real_close = tempfile.mkstemp, os.fstat, os.close
    failure = OSError('合成临时下载失败')
    def track_mkstemp(*args, **kwargs):
        descriptor, name = real_mkstemp(*args, **kwargs)
        opened.append((descriptor, Path(name)))
        return descriptor, name
    monkeypatch.setattr(archive_service.tempfile, 'mkstemp', track_mkstemp)
    service = archive_service.ArchiveService.__new__(archive_service.ArchiveService)
    if phase == 'fdopen':
        monkeypatch.setattr(archive_service.os, 'fdopen', Mock(side_effect=failure))
        service.download_client_factory = Mock(side_effect=AssertionError('流未就绪时不得创建网络客户端'))
    elif phase == 'client':
        service.download_client_factory = Mock(side_effect=failure)
    else:
        def fail_request(request):
            raise failure
        service.download_client_factory = lambda: httpx.Client(transport=httpx.MockTransport(fail_request))
    with pytest.raises(OSError) as caught:
        service._stream_to_temporary('https://objects.example.edu/synthetic', tmp_path)
    assert caught.value is failure
    leaked = []
    for descriptor, path in opened:
        try:
            real_fstat(descriptor)
            leaked.append(descriptor)
        except OSError:
            pass
    try:
        assert opened and not leaked, '下载初始化失败后仍占用临时文件描述符'
        assert all(not path.exists() for _, path in opened)
    finally:
        for descriptor in leaked:
            real_close(descriptor)
        for _, path in opened:
            path.unlink(missing_ok=True)
