"""回归 Windows 音频子进程的窗口、编码和失败边界。"""
from types import SimpleNamespace
import subprocess

import pytest
from sjtu_learning_assistant import asr_service, recording_audio, media_features


@pytest.mark.parametrize("platform, expected", [("win32", 0x08000000), ("darwin", 0), ("linux", 0)])
def test_conversion_preserves_unicode_paths_and_hides_only_windows_console(tmp_path, monkeypatch, platform, expected):
    source, destination = tmp_path / "课程 录音.m4a", tmp_path / "课程 转换.wav"
    calls = []
    monkeypatch.setattr(asr_service, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(media_features, "_ffmpeg_executable", lambda: "C:/应用 程序/ffmpeg.exe")

    def run(command, **options):
        calls.append((command, options))
        destination.write_bytes(b"converted")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(subprocess, "run", run)
    asr_service._convert_to_wav(source, destination)
    command, options = calls[0]
    assert str(source) in command and str(destination) in command
    assert options["creationflags"] == expected
    assert options["encoding"] == "utf-8" and options["errors"] == "replace"
    assert options["timeout"] == 600 and options["capture_output"]
    assert len(calls) == 1


@pytest.mark.parametrize("platform, expected", [("win32", 0x08000000), ("darwin", 0), ("linux", 0)])
def test_recording_ffmpeg_keeps_bounded_stdio_without_console(monkeypatch, platform, expected):
    calls = []
    monkeypatch.setattr(recording_audio, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(recording_audio, "ffmpeg_executable", lambda: "C:/应用 程序/ffmpeg.exe")
    result = SimpleNamespace(returncode=0, stderr=b"")

    def run(command, **options):
        calls.append((command, options))
        return result

    monkeypatch.setattr(subprocess, "run", run)
    assert recording_audio._run(["-i", "C:/课程 录播/video.mp4"], timeout=7) is result
    command, options = calls[0]
    assert command[-1] == "C:/课程 录播/video.mp4"
    assert options["creationflags"] == expected and options["timeout"] == 7
    assert options["stdin"] == subprocess.DEVNULL and options["stdout"] == subprocess.DEVNULL
    assert options["stderr"] == subprocess.PIPE
    assert len(calls) == 1


@pytest.mark.parametrize("error", [OSError("private path"), subprocess.TimeoutExpired("private path", 7)])
def test_recording_failure_is_bounded_and_does_not_echo_child_output(monkeypatch, error):
    monkeypatch.setattr(recording_audio, "ffmpeg_executable", lambda: "ffmpeg.exe")
    def run(*args, **kwargs):
        raise error
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(recording_audio.RecordingAudioError, match="^ffmpeg_failed_or_timed_out$"):
        recording_audio._run(["-i", "private path"], timeout=7)
