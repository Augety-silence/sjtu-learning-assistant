"""引导验证元数据在平台编码差异及句柄失败时保留原文件。"""
import os

import pytest

from sjtu_learning_assistant.onboarding import OnboardingError, OnboardingService


def test_onboarding_metadata_uses_explicit_utf8_under_legacy_locale(tmp_path, monkeypatch):
    original = os.fdopen

    def legacy_fdopen(fd, mode, **kwargs):
        if 'b' not in mode and 'encoding' not in kwargs:
            kwargs['encoding'] = 'cp1252'
        return original(fd, mode, **kwargs)

    monkeypatch.setattr(os, 'fdopen', legacy_fdopen)
    service = OnboardingService(tmp_path, identity=lambda _: 'configured',
        probe=lambda _: {'verified': True, 'details': {'model': '模型-测试', 'text_verified': True}})
    result = service.verify({'target': 'ai'})
    assert result['checks']['ai']['verified']
    payload = service.path.read_bytes()
    assert '模型-测试'.encode('utf-8') in payload
    assert b'\r\n' not in payload
    restarted = OnboardingService(tmp_path, identity=lambda _: 'configured', probe=lambda _: None)
    assert restarted.status()['checks']['ai']['details']['model'] == '模型-测试'


def test_fdopen_failure_closes_owned_descriptor_and_preserves_old_metadata(tmp_path, monkeypatch):
    service = OnboardingService(tmp_path, identity=lambda _: 'configured',
        probe=lambda _: {'verified': True, 'details': {}})
    assert service.verify({'target': 'browser'})['checks']['browser']['verified']
    before = service.path.read_bytes()
    descriptors = []

    def fail(fd, *args, **kwargs):
        descriptors.append(fd)
        raise OSError('synthetic stream construction failure')

    monkeypatch.setattr(os, 'fdopen', fail)
    with pytest.raises(OnboardingError):
        service.verify({'target': 'browser'})
    assert len(descriptors) == 1
    with pytest.raises(OSError):
        os.fstat(descriptors[0])
    assert service.path.read_bytes() == before
    assert not list(tmp_path.glob('.onboarding-*'))
