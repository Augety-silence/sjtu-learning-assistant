"""用 frozen bundle 内 FFmpeg 离线验收 Windows ASR 时长与 WAV 路径。"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant import asr_service, media_features

PROCESS_SECONDS = 30
INPUT_RATE = 16000
INPUT_FRAMES = INPUT_RATE


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


@contextmanager
def bundled_runtime(internal: Path):
    """仅本验收进程临时启用生产 resolver 的 frozen 分支。"""
    previous = {name: (hasattr(sys, name), getattr(sys, name, None)) for name in ("frozen", "_MEIPASS")}
    sys.frozen = True
    sys._MEIPASS = str(internal)
    try:
        yield
    finally:
        for name, (exists, value) in previous.items():
            if exists:
                setattr(sys, name, value)
            else:
                delattr(sys, name)


@contextmanager
def audited_processes(expected: Path, calls: list[dict], runner):
    """记录实际 executable；所有验收子进程最多 30 秒，原始参数不进报告。"""
    previous = subprocess.run

    def run(command, *args, **kwargs):
        require(isinstance(command, (list, tuple)) and bool(command), "FFmpeg argv 无效。")
        require(Path(command[0]).resolve() == expected, "ASR 未使用 bundle 内 FFmpeg。")
        require(not kwargs.get("shell"), "ASR 验收不能通过 shell 启动。")
        requested_timeout = kwargs.get("timeout")
        require(isinstance(requested_timeout, (int, float)) and requested_timeout > 0,
                "ASR 进程缺少超时。")
        is_probe = (len(command) >= 2 and command[-2] == "-i"
                    and str(command[-1]).lower().endswith(".m4a"))
        if is_probe:
            require(requested_timeout == 30, "生产时长探测上限必须保持 30 秒。")
            require(command[command.index("-protocol_whitelist") + 1] == "file", "时长探测只能读取本地文件。")
        kwargs["timeout"] = min(requested_timeout, PROCESS_SECONDS)
        hidden = bool(kwargs.get("creationflags", 0) & getattr(subprocess, "CREATE_NO_WINDOW", 0))
        require(hidden, "FFmpeg 验收不能创建控制台窗口。")
        call = {"kind": "duration_probe" if is_probe else "media_conversion",
                "bundle_binary": True, "no_console": hidden,
                "requested_timeout_seconds": requested_timeout,
                "effective_timeout_seconds": kwargs["timeout"]}
        calls.append(call)
        completed = runner(command, *args, **kwargs)
        call["returncode"] = completed.returncode
        return completed

    subprocess.run = run
    try:
        yield
    finally:
        subprocess.run = previous


def pcm_fingerprint(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    with wave.open(str(path), "rb") as reader:
        require((reader.getnchannels(), reader.getsampwidth(), reader.getframerate()) == (1, 2, INPUT_RATE),
                "转换后的 WAV 不是 16k 单声道 PCM。")
        frames = reader.getnframes()
        while samples := reader.readframes(32768):
            digest.update(samples)
    return frames, digest.hexdigest()


def verify_asr_duration(bundle: Path, output: Path, *, runner=None) -> dict:
    report = {"schema_version": 1, "ok": False, "platform": "windows",
              "scope": "production_source_python_with_bundled_ffmpeg",
              "frozen_application_invoked": False, "synthetic_only": True,
              "failure_stage": "none", "error_type": "none", "bundle_resolver": False,
              "aac_encoded": False, "duration_probe": False, "duration_seconds": None,
              "converted_wav": False, "converted_frames": 0, "chunks": 0,
              "chunk_sizes": [], "samples_preserved": False, "processes": []}
    stage = "platform"
    actual_runner = runner if runner is not None else subprocess.run
    try:
        require(sys.platform == "win32", "Windows ASR 原生验收需要 Windows。")
        stage = "bundle"
        bundle = bundle.resolve()
        internal = bundle / "_internal"
        expected = (internal / "ffmpeg" / "bin" / "ffmpeg.exe").resolve()
        require(expected.is_file(), "bundle 内缺少 FFmpeg。")
        with bundled_runtime(internal), audited_processes(expected, report["processes"], actual_runner):
            resolved = media_features._ffmpeg_executable()
            require(resolved is not None and Path(resolved).resolve() == expected, "frozen resolver 没有选中 bundle FFmpeg。")
            report["bundle_resolver"] = True
            report["bundle_ffmpeg_sha256"] = hashlib.sha256(expected.read_bytes()).hexdigest()
            with tempfile.TemporaryDirectory(prefix="sjtu-windows-asr-") as temporary:
                work = Path(temporary) / "中文 音频 目录"
                work.mkdir()
                source = work / "一秒 输入.wav"
                encoded = work / "压缩 音频.m4a"
                converted = work / "转换 输出.wav"
                with wave.open(str(source), "wb") as writer:
                    writer.setparams((1, 2, INPUT_RATE, 0, "NONE", "not compressed"))
                    writer.writeframes(b"\0\0" * INPUT_FRAMES)
                report["input_frames"] = INPUT_FRAMES
                report["unicode_space_directory"] = True
                stage = "encode_aac"
                subprocess.run([str(expected), "-nostdin", "-hide_banner", "-loglevel", "error",
                                "-protocol_whitelist", "file", "-i", str(source), "-c:a", "aac", "-y", str(encoded)],
                               check=True, capture_output=True, timeout=PROCESS_SECONDS,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                require(encoded.is_file() and encoded.stat().st_size > 0, "没有生成 AAC/M4A。")
                report["aac_encoded"] = True
                stage = "duration"
                duration = asr_service._duration_seconds(encoded)
                require(math.isfinite(duration) and 0.9 <= duration <= 1.1, "生产探测没有得到一秒音频的有效时长。")
                probes = [call for call in report["processes"] if call["kind"] == "duration_probe"]
                require(len(probes) == 1, "没有执行唯一的生产 Windows 时长探测。")
                report.update(duration_probe=True, duration_seconds=duration)
                stage = "convert_wav"
                asr_service._convert_to_wav(encoded, converted)
                frames, fingerprint = pcm_fingerprint(converted)
                # AAC 以 1024 个采样为一帧，解码可保留最后一帧填充；不把有损音频当作原 PCM。
                require(INPUT_FRAMES - 1024 <= frames <= INPUT_FRAMES + 1024,
                        "AAC 转 WAV 的采样数量异常。")
                report.update(converted_wav=True, converted_frames=frames)
                stage = "split_wav"
                chunks = asr_service._split_wav(converted, work,
                                              max_seconds=asr_service.MAX_AUDIO_SECONDS,
                                              max_bytes=asr_service.MAX_AUDIO_BYTES)
                require(bool(chunks), "WAV 没有生成可用分段。")
                digest = hashlib.sha256()
                total_frames = 0
                for chunk in chunks:
                    size = chunk.stat().st_size
                    require(44 < size <= asr_service.MAX_AUDIO_BYTES, "WAV 分段含文件头的大小越界。")
                    with wave.open(str(chunk), "rb") as reader:
                        require((reader.getnchannels(), reader.getsampwidth(), reader.getframerate()) == (1, 2, INPUT_RATE),
                                "WAV 分段采样参数异常。")
                        count = reader.getnframes()
                        require(count / INPUT_RATE <= asr_service.MAX_AUDIO_SECONDS, "WAV 分段时长越界。")
                        total_frames += count
                        while samples := reader.readframes(32768):
                            digest.update(samples)
                    report["chunk_sizes"].append(size)
                require(total_frames == frames and digest.hexdigest() == fingerprint, "WAV 分段丢失或改变采样。")
                report.update(chunks=len(chunks), samples_preserved=True, ok=True)
        return report
    except Exception as error:
        report.update(ok=False, failure_stage=stage,
                      error_type=type(error).__name__ if type(error).__name__ in {
                          "ValueError", "RuntimeError", "OSError", "ASRError", "TimeoutExpired",
                          "CalledProcessError", "Error", "EOFError"} else "unknown")
        raise RuntimeError(f"Windows ASR 离线验收失败（{stage}）。") from None
    finally:
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, sort_keys=True)
            stream.write("\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        verify_asr_duration(args.bundle, args.output)
    except (RuntimeError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print("Windows ASR：bundle FFmpeg、中文路径 AAC 时长、WAV 采样与分段验收通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
