"""硬崩溃下载残留安全恢复，已完成媒体复用，无真实学校请求。"""
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from sjtu_learning_assistant import recording_audio as module

URL = "https://course.sjtu.edu.cn/example.mp4"
MP4 = b"\x00\x00\x00\x18ftypisom" + b"synthetic-media"


def install_network(monkeypatch, body=MP4):
    monkeypatch.setattr(module, "validate_media_url", lambda url: url)
    calls = []
    actual_client = httpx.Client
    def handler(request):
        calls.append(request)
        return httpx.Response(200, content=body)
    monkeypatch.setattr(module.httpx, "Client", lambda **kwargs: actual_client(
        transport=httpx.MockTransport(handler), **kwargs))
    return calls


def test_interrupted_download_is_retained_then_restarted_without_range(tmp_path, monkeypatch):
    destination = tmp_path / "source-video-00.mp4"
    partial = destination.with_suffix(".download")
    original = b"interrupted bytes"
    partial.write_bytes(original)
    older = tmp_path / "source-video-00.interrupted-older.download"
    older.write_bytes(b"older interrupted file")
    calls = install_network(monkeypatch)
    module._download(URL, destination)
    retained = tuple(tmp_path.glob("source-video-00.interrupted-*.download"))
    assert len(retained) == 2
    assert any(path.read_bytes() == original for path in retained)
    assert older.read_bytes() == b"older interrupted file"
    assert destination.read_bytes() == MP4 and not partial.exists()
    assert len(calls) == 1 and "range" not in calls[0].headers


def test_zero_byte_crash_residue_can_be_retained_and_recovered(tmp_path, monkeypatch):
    destination = tmp_path / "source-video-00.mp4"
    destination.with_suffix(".download").touch()
    install_network(monkeypatch)
    module._download(URL, destination)
    assert next(tmp_path.glob("*.interrupted-*.download")).stat().st_size == 0


def test_repeated_crashes_keep_distinct_original_residues(tmp_path, monkeypatch):
    destination = tmp_path / "source-video-00.mp4"
    partial = destination.with_suffix(".download")
    for content in (b"first crash", b"second crash"):
        partial.write_bytes(content)
        module._retain_interrupted_download(partial, destination)
    retained = tuple(path.read_bytes() for path in tmp_path.glob("*.interrupted-*.download"))
    assert len(retained) == 2 and set(retained) == {b"first crash", b"second crash"}


def test_windows_delete_requires_closed_source_handle_after_retained_link_is_verified(tmp_path, monkeypatch):
    destination = tmp_path / "source-video-00.mp4"
    partial = destination.with_suffix(".download")
    partial.write_bytes(b"interrupted original")
    actual_open, actual_close, actual_unlink = os.open, os.close, Path.unlink
    handles = set()
    events = []

    def tracked_open(path, flags, *args, **kwargs):
        descriptor = actual_open(path, flags, *args, **kwargs)
        if Path(path) == partial:
            handles.add(descriptor)
        return descriptor

    def tracked_close(descriptor):
        if descriptor in handles:
            events.append("closed_source")
            handles.remove(descriptor)
        return actual_close(descriptor)

    def windows_unlink(path, *args, **kwargs):
        if path == partial:
            if handles:
                raise PermissionError("Windows source handle does not share delete")
            retained = tuple(tmp_path.glob("*.interrupted-*.download"))
            assert len(retained) == 1 and os.path.samestat(partial.stat(), retained[0].stat())
            events.append("removed_original_name")
        return actual_unlink(path, *args, **kwargs)

    monkeypatch.setattr(module.os, "open", tracked_open)
    monkeypatch.setattr(module.os, "close", tracked_close)
    monkeypatch.setattr(Path, "unlink", windows_unlink)
    module._retain_interrupted_download(partial, destination)
    assert events == ["closed_source", "removed_original_name"]
    assert not handles and not partial.exists()
    assert next(tmp_path.glob("*.interrupted-*.download")).read_bytes() == b"interrupted original"


def test_residue_replaced_when_handle_closes_is_preserved_without_removing_replacement(tmp_path, monkeypatch):
    destination = tmp_path / "source-video-00.mp4"
    partial = destination.with_suffix(".download")
    partial.write_bytes(b"original residue")
    replacement = tmp_path / "replacement.download"
    replacement.write_bytes(b"different owner contents")
    actual_close = os.close

    def replace_on_close(descriptor):
        actual_close(descriptor)
        os.replace(replacement, partial)

    monkeypatch.setattr(module.os, "close", replace_on_close)
    with pytest.raises(module.RecordingAudioError, match="unsafe_or_existing_video_destination"):
        module._retain_interrupted_download(partial, destination)
    assert partial.read_bytes() == b"different owner contents"
    assert next(tmp_path.glob("*.interrupted-*.download")).read_bytes() == b"original residue"


def test_foreign_residue_path_is_rejected_before_any_link(tmp_path, monkeypatch):
    destination = tmp_path / "source-video-00.mp4"
    foreign = tmp_path / "foreign.download"
    foreign.write_bytes(b"user file")
    link = Mock(side_effect=AssertionError("foreign paths must never be linked"))
    monkeypatch.setattr(module.os, "link", link)
    with pytest.raises(module.RecordingAudioError, match="unsafe_or_existing_video_destination"):
        module._retain_interrupted_download(foreign, destination)
    assert foreign.read_bytes() == b"user file"
    link.assert_not_called()


def test_parent_reparse_point_is_rejected_before_network_or_link(tmp_path, monkeypatch):
    destination = tmp_path / "source-video-00.mp4"
    partial = destination.with_suffix(".download")
    partial.write_bytes(b"original residue")
    actual_lstat = Path.lstat

    def reparse_parent(path, *args, **kwargs):
        info = actual_lstat(path, *args, **kwargs)
        if path == tmp_path:
            return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400)
        return info

    monkeypatch.setattr(Path, "lstat", reparse_parent)
    link = Mock(side_effect=AssertionError("reparse parents must never be linked"))
    monkeypatch.setattr(module.os, "link", link)
    calls = install_network(monkeypatch)
    with pytest.raises(module.RecordingAudioError, match="unsafe_or_existing_video_destination"):
        module._download(URL, destination)
    assert calls == [] and partial.read_bytes() == b"original residue"
    link.assert_not_called()


def test_parent_changed_to_reparse_point_after_handle_close_preserves_both_names(tmp_path, monkeypatch):
    destination = tmp_path / "source-video-00.mp4"
    partial = destination.with_suffix(".download")
    partial.write_bytes(b"original residue")
    actual_lstat, actual_close = Path.lstat, os.close
    closed = False

    def reparse_after_close(path, *args, **kwargs):
        info = actual_lstat(path, *args, **kwargs)
        if path == tmp_path and closed:
            return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400)
        return info

    def close_source(descriptor):
        nonlocal closed
        actual_close(descriptor)
        closed = True

    monkeypatch.setattr(Path, "lstat", reparse_after_close)
    monkeypatch.setattr(module.os, "close", close_source)
    with pytest.raises(module.RecordingAudioError, match="unsafe_or_existing_video_destination"):
        module._retain_interrupted_download(partial, destination)
    assert partial.read_bytes() == b"original residue"
    assert next(tmp_path.glob("*.interrupted-*.download")).read_bytes() == b"original residue"


def test_invalid_new_media_keeps_original_interrupted_file(tmp_path, monkeypatch):
    destination = tmp_path / "source-video-00.mp4"
    destination.with_suffix(".download").write_bytes(b"keep partial")
    install_network(monkeypatch, body=b"not a video")
    with pytest.raises(module.RecordingAudioError, match="recording_not_mp4"):
        module._download(URL, destination)
    assert next(tmp_path.glob("*.interrupted-*.download")).read_bytes() == b"keep partial"
    assert not destination.exists()


@pytest.mark.parametrize("kind", ["symlink", "directory", "large", "foreign_name"])
def test_unsafe_residue_is_preserved_and_never_requested(tmp_path, monkeypatch, kind):
    destination = tmp_path / ("personal.mp4" if kind == "foreign_name" else "source-video-00.mp4")
    partial = destination.with_suffix(".download")
    target = tmp_path / "user-file"
    target.write_bytes(b"user content")
    if kind == "symlink": partial.symlink_to(target)
    elif kind == "directory": partial.mkdir()
    elif kind == "large":
        partial.write_bytes(b"too large")
        monkeypatch.setattr(module, "MAX_SOURCE_BYTES", 2)
    else: partial.write_bytes(b"personal incomplete file")
    calls = install_network(monkeypatch)
    with pytest.raises(module.RecordingAudioError, match="unsafe_or_existing_video_destination"):
        module._download(URL, destination)
    assert partial.exists() and target.read_bytes() == b"user content"
    assert calls == [] and not tuple(tmp_path.glob("*.interrupted-*.download"))


def test_existing_completed_video_is_never_overwritten(tmp_path, monkeypatch):
    destination = tmp_path / "source-video-00.mp4"
    destination.write_bytes(b"completed source")
    partial = destination.with_suffix(".download")
    partial.write_bytes(b"separate residue")
    calls = install_network(monkeypatch)
    with pytest.raises(module.RecordingAudioError): module._download(URL, destination)
    assert destination.read_bytes() == b"completed source"
    assert partial.read_bytes() == b"separate residue" and calls == []


def test_completed_audio_is_reused_without_download_or_conversion(tmp_path, monkeypatch):
    source = tmp_path / "source-audio.m4a"
    source.write_bytes(b"already extracted")
    monkeypatch.setattr(module, "probe_audio", lambda path: (120.0, "aac"))
    download = Mock(side_effect=AssertionError("should reuse audio"))
    convert = Mock(side_effect=AssertionError("should reuse audio"))
    monkeypatch.setattr(module, "_download", download)
    monkeypatch.setattr(module, "_convert", convert)
    result = module.prepare_recording_audio({}, tmp_path)
    assert result["chunks"][0]["sha256"] == result["audio"]["sha256"]
    assert source.read_bytes() == b"already extracted"
    download.assert_not_called()
    convert.assert_not_called()


def test_completed_video_and_chunks_are_reused(tmp_path, monkeypatch):
    video = tmp_path / "source-video-00.mp4"
    video.write_bytes(MP4)
    chunk0, chunk1 = tmp_path / "chunk-000.m4a", tmp_path / "chunk-001.m4a"
    chunk0.write_bytes(b"first completed chunk")
    chunk1.write_bytes(b"second completed chunk")
    monkeypatch.setattr(module, "validate_media_url", lambda url: url)
    monkeypatch.setattr(module, "probe_audio", lambda path: (
        (3500.0 if path.name == "chunk-000.m4a" else 500.0 if path.name == "chunk-001.m4a" else 4000.0), "aac"))
    download = Mock(side_effect=AssertionError("should reuse video"))
    monkeypatch.setattr(module, "_download", download)
    def convert(source, destination, **kwargs):
        assert source == video and destination.name == "source-audio.m4a"
        destination.write_bytes(b"extracted source")
        return 4000.0
    monkeypatch.setattr(module, "_convert", convert)
    result = module.prepare_recording_audio(dict(url=URL), tmp_path)
    assert len(result["chunks"]) == 2
    assert chunk0.read_bytes() == b"first completed chunk"
    assert chunk1.read_bytes() == b"second completed chunk"
    download.assert_not_called()
