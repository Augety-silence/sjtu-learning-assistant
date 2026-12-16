"""Windows 手选压缩音频的时长与分段回归；不发送真实付费请求。"""
import hashlib
import io
import struct
import subprocess
import wave
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from sjtu_learning_assistant import asr_service, media_features


@pytest.fixture
def compressed(tmp_path):
    path = tmp_path / "中文 长音频.mp3"
    path.write_bytes(b"synthetic compressed audio")
    return path


@pytest.fixture
def windows_probe(monkeypatch):
    resolver = Mock(return_value="C:/应用/ffmpeg/bin/ffmpeg.exe")
    monkeypatch.setattr(media_features, "_ffmpeg_executable", resolver)
    monkeypatch.setattr(asr_service.sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    return resolver


def probe_output(monkeypatch, payload):
    def run(command, **kwargs):
        assert command[0] == "C:/应用/ffmpeg/bin/ffmpeg.exe"
        assert command[1:3] == ["-nostdin", "-hide_banner"]
        assert "-protocol_whitelist" in command
        assert command[command.index("-protocol_whitelist") + 1] == "file"
        assert kwargs["stdin"] == kwargs["stdout"] == subprocess.DEVNULL
        assert kwargs["timeout"] == 30
        assert kwargs["creationflags"] == 0x08000000
        kwargs["stderr"].write(payload)
        # FFmpeg metadata-only invocation exits 1 without an output file.
        return SimpleNamespace(returncode=1)
    runner = Mock(side_effect=run)
    monkeypatch.setattr(asr_service.subprocess, "run", runner)
    return runner


def chunked(path, handler):
    return asr_service.transcribe_audio_chunked(
        path, endpoint="https://api.siliconflow.cn/v1/audio/transcriptions",
        model="Qwen/Qwen3-ASR-1.7B", api_key="synthetic-key",
        transport=httpx.MockTransport(handler),
    )


def write_wav(path, seconds):
    with wave.open(str(path), "wb") as writer:
        writer.setparams((1, 2, 1, 0, "NONE", "not compressed"))
        writer.writeframes(b"\0\0" * seconds)


@pytest.mark.parametrize("duration, expected", [
    (b"00:01:02.50", 62.5), (b"01:00:00.00", 3600),
    (b"01:00:00.01", 3600.01), (b"12:34:56.125", 45296.125),
])
def test_windows_duration_uses_existing_ffmpeg(compressed, windows_probe, monkeypatch, duration, expected):
    runner = probe_output(monkeypatch, b"\xff\xfe " + "中文 metadata\n  Duration: ".encode("utf-8") + duration + b", bitrate: 16 kb/s\n")
    assert asr_service._duration_seconds(compressed) == expected
    windows_probe.assert_called_once_with()
    runner.assert_called_once()
    assert runner.call_args.args[0][-1] == str(compressed)


@pytest.mark.parametrize("payload, expected", [
    (b"  Metadata:\n    title : Duration: 00:00:01.00\n  Duration: 01:00:01.00, bitrate: 16 kb/s\n", 3601),
    (b"  Duration: 00:00:01.00, bitrate: 16 kb/s\n    title : Duration: 02:00:00.00\n", 1),
    (b"  Metadata:\n    title : Duration: 00:00:01.00\n    comment : Duration: 02:00:00.00\n", 0),
])
def test_windows_metadata_duration_text_is_not_container_duration(compressed, windows_probe, monkeypatch, payload, expected):
    probe_output(monkeypatch, payload)
    assert asr_service._duration_seconds(compressed) == expected


@pytest.mark.parametrize("seconds", [1, 3600])
def test_windows_short_compressed_keeps_direct_upload(compressed, windows_probe, monkeypatch, seconds):
    payload = b"  Duration: 01:00:00.00" if seconds == 3600 else b"  Duration: 00:00:01.00"
    probe_output(monkeypatch, payload)
    converter = Mock(side_effect=AssertionError("short file must not be converted"))
    monkeypatch.setattr(asr_service, "_convert_to_wav", converter)
    requests = []
    def handler(request):
        requests.append(request)
        assert b'filename="audio.mp3"' in request.content
        return httpx.Response(200, json={"text": "短音频"})
    assert chunked(compressed, handler)["text"] == "短音频"
    assert len(requests) == 1
    converter.assert_not_called()


@pytest.mark.parametrize("probe_payload", [b"  Duration: 01:00:01.00", b"  Duration: N/A"])
def test_windows_long_or_unknown_compressed_splits_before_upload(compressed, windows_probe, monkeypatch, probe_payload):
    probe_output(monkeypatch, probe_payload)
    destinations = []
    def convert(source, destination):
        assert source == compressed
        destinations.append(destination)
        write_wav(destination, 3601)
    monkeypatch.setattr(asr_service, "_convert_to_wav", convert)
    requests = []
    def handler(request):
        requests.append(request)
        assert b'filename="audio.wav"' in request.content
        assert b"synthetic compressed audio" not in request.content
        return httpx.Response(200, json={"text": "片段" + str(len(requests))})
    result = chunked(compressed, handler)
    assert result == {"ok": True, "model": "Qwen/Qwen3-ASR-1.7B", "text": "片段1\n片段2", "chunks": 2}
    assert len(requests) == 2
    assert len(destinations) == 1 and not destinations[0].parent.exists()
    assert not asr_service._chunk_lock.locked()


@pytest.mark.parametrize("failure", [OSError("private path"), subprocess.TimeoutExpired("private command", 30)])
def test_windows_probe_failure_cannot_direct_upload(compressed, windows_probe, monkeypatch, failure):
    monkeypatch.setattr(asr_service.subprocess, "run", Mock(side_effect=failure))
    converter = Mock(side_effect=asr_service.ASRError("音频无法转换为可切分的 WAV。"))
    monkeypatch.setattr(asr_service, "_convert_to_wav", converter)
    handler = Mock()
    with pytest.raises(asr_service.ASRError) as error:
        chunked(compressed, handler)
    assert "private" not in str(error.value)
    converter.assert_called_once()
    handler.assert_not_called()
    assert not asr_service._chunk_lock.locked()


@pytest.mark.parametrize("failure", [None, media_features.MediaFeatureError("private executable")])
def test_windows_missing_converter_has_safe_failure(compressed, windows_probe, monkeypatch, failure):
    windows_probe.return_value = None
    if failure is not None:
        windows_probe.side_effect = failure
    runner = Mock(side_effect=AssertionError("missing executable must not run"))
    monkeypatch.setattr(asr_service.subprocess, "run", runner)
    handler = Mock()
    with pytest.raises(asr_service.ASRError) as error:
        chunked(compressed, handler)
    assert "private" not in str(error.value)
    runner.assert_not_called()
    handler.assert_not_called()
    assert not asr_service._chunk_lock.locked()


def test_windows_probe_read_is_bounded(compressed, windows_probe, monkeypatch):
    probe_output(monkeypatch, b"x" * (64 * 1024) + b"\n  Duration: 00:00:01.00")
    assert asr_service._duration_seconds(compressed) == 0


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_other_platforms_keep_existing_afinfo_and_unknown_behavior(compressed, monkeypatch, platform):
    monkeypatch.setattr(asr_service.sys, "platform", platform)
    resolver = Mock(side_effect=AssertionError("must not resolve FFmpeg"))
    monkeypatch.setattr(media_features, "_ffmpeg_executable", resolver)
    runner = Mock(return_value=SimpleNamespace(stdout="estimated duration: 62.5"))
    monkeypatch.setattr(asr_service.subprocess, "run", runner)
    assert asr_service._duration_seconds(compressed) == 62.5
    runner.assert_called_once_with(["/usr/bin/afinfo", str(compressed)], capture_output=True, text=True, timeout=30)
    resolver.assert_not_called()
    runner.return_value.stdout = "unknown duration"
    converter = Mock(side_effect=AssertionError("existing unknown path remains direct"))
    monkeypatch.setattr(asr_service, "_convert_to_wav", converter)
    assert chunked(compressed, lambda _: httpx.Response(200, json={"text": "ok"}))["text"] == "ok"
    converter.assert_not_called()


def test_windows_wav_retains_native_duration(tmp_path, windows_probe, monkeypatch):
    path = tmp_path / "long.wav"
    write_wav(path, 3601)
    runner = Mock(side_effect=AssertionError("WAV does not need FFmpeg"))
    monkeypatch.setattr(asr_service.subprocess, "run", runner)
    assert asr_service._duration_seconds(path) == 3601
    windows_probe.assert_not_called()
    runner.assert_not_called()


def test_windows_oversize_still_splits(compressed, windows_probe, monkeypatch):
    with compressed.open("wb") as stream:
        stream.truncate(asr_service.MAX_AUDIO_BYTES + 1)
    probe_output(monkeypatch, b"  Duration: 00:00:01.00")
    converter = Mock(side_effect=lambda source, destination: write_wav(destination, 1))
    monkeypatch.setattr(asr_service, "_convert_to_wav", converter)
    result = chunked(compressed, lambda request: httpx.Response(200, json={"text": "ok"}))
    assert result["chunks"] == 1
    converter.assert_called_once()


@pytest.fixture
def long_pcm(tmp_path):
    path = tmp_path / "long-16k-mono.wav"
    digest = hashlib.sha256()
    seconds = 4000
    with wave.open(str(path), "wb") as writer:
        writer.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        for index in range(seconds):
            samples = struct.pack("<h", index) * 16000
            writer.writeframesraw(samples)
            digest.update(samples)
    return path, seconds * 16000, digest.hexdigest()


def digest_wav(reader, digest):
    while samples := reader.readframes(32768):
        digest.update(samples)


def test_real_long_pcm_chunks_include_header_and_preserve_every_sample(long_pcm, tmp_path):
    source, expected_frames, expected_digest = long_pcm
    directory = tmp_path / "chunks"
    directory.mkdir()
    chunks = asr_service._split_wav(source, directory,
                                   max_seconds=asr_service.MAX_AUDIO_SECONDS,
                                   max_bytes=asr_service.MAX_AUDIO_BYTES)
    assert len(chunks) == 3
    assert chunks[0].stat().st_size == asr_service.MAX_AUDIO_BYTES
    digest = hashlib.sha256()
    total_frames = 0
    for path in chunks:
        assert path.stat().st_size <= asr_service.MAX_AUDIO_BYTES
        with wave.open(str(path), "rb") as reader:
            assert (reader.getnchannels(), reader.getsampwidth(), reader.getframerate()) == (1, 2, 16000)
            assert reader.getnframes() / reader.getframerate() <= asr_service.MAX_AUDIO_SECONDS
            total_frames += reader.getnframes()
            digest_wav(reader, digest)
    assert total_frames == expected_frames
    assert digest.hexdigest() == expected_digest


def test_real_long_pcm_multipart_flow_uploads_all_samples(long_pcm, windows_probe):
    source, expected_frames, expected_digest = long_pcm
    digest = hashlib.sha256()
    sizes = []
    frames = []
    def handler(request):
        body = request.content
        boundary = request.headers["content-type"].split("boundary=", 1)[1].strip('"').encode("ascii")
        header = body.index(b'filename="audio.wav"')
        start = body.index(b"\r\n\r\n", header) + 4
        end = body.rfind(b"\r\n--" + boundary)
        sizes.append(end - start)
        assert 44 < sizes[-1] <= asr_service.MAX_AUDIO_BYTES
        with wave.open(io.BytesIO(body[start:end]), "rb") as reader:
            assert (reader.getnchannels(), reader.getsampwidth(), reader.getframerate()) == (1, 2, 16000)
            frames.append(reader.getnframes())
            assert frames[-1] / reader.getframerate() <= asr_service.MAX_AUDIO_SECONDS
            digest_wav(reader, digest)
        return httpx.Response(200, json={"text": "片段" + str(len(sizes))})
    result = chunked(source, handler)
    assert result == {"ok": True, "model": "Qwen/Qwen3-ASR-1.7B", "text": "片段1\n片段2\n片段3", "chunks": 3}
    assert sizes[0] == asr_service.MAX_AUDIO_BYTES
    assert sum(frames) == expected_frames
    assert digest.hexdigest() == expected_digest
    windows_probe.assert_not_called()
    assert not asr_service._chunk_lock.locked()
    assert not asr_service._request_lock.locked()


@pytest.mark.parametrize("max_bytes", [0, 44, 45])
def test_wav_chunk_budget_must_fit_header_and_complete_frame(tmp_path, max_bytes):
    source = tmp_path / "short.wav"
    write_wav(source, 1)
    directory = tmp_path / "chunks"
    directory.mkdir()
    with pytest.raises(asr_service.ASRError, match="完整采样帧"):
        asr_service._split_wav(source, directory, max_seconds=3600, max_bytes=max_bytes)
    assert not list(directory.iterdir())


def test_wav_chunk_minimum_budget_stays_frame_aligned(tmp_path):
    source = tmp_path / "short.wav"
    write_wav(source, 3)
    directory = tmp_path / "chunks"
    directory.mkdir()
    chunks = asr_service._split_wav(source, directory, max_seconds=3600, max_bytes=47)
    assert len(chunks) == 3
    assert all(path.stat().st_size == 46 for path in chunks)
    for path in chunks:
        with wave.open(str(path), "rb") as reader:
            assert reader.getnframes() == 1
