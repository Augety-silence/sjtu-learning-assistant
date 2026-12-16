"""原生 ASR 门禁的离线夹具；真实 FFmpeg 由 Windows CI 验收。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import wave

from scripts import verify_windows_asr_duration as gate


class WindowsASRNativeGateTests(unittest.TestCase):
    def exercise(self, *, duration=1.0, failure=None, wrong_frames=False, corrupt_chunks=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / "应用 包"
            binary = bundle / "_internal" / "ffmpeg" / "bin" / "ffmpeg.exe"
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"MZ-synthetic-ffmpeg")
            binary.chmod(0o700)
            output = root / "report.json"
            prior = {key: (hasattr(sys, key), getattr(sys, key, None)) for key in ("frozen", "_MEIPASS")}
            previous_run = subprocess.run
            calls = []

            def runner(command, **kwargs):
                self.assertEqual(Path(command[0]).resolve(), binary.resolve())
                self.assertIn("中文 音频 目录", str(command))
                self.assertEqual(kwargs["timeout"], 30)
                self.assertEqual(kwargs["creationflags"], 0x08000000)
                calls.append(command)
                if command[-2] == "-i":
                    if failure == "probe_timeout":
                        raise subprocess.TimeoutExpired("private path", 30)
                    seconds = f"{duration:05.2f}" if duration is not None else "N/A"
                    payload = b"  Duration: " + (b"00:00:" + seconds.encode() if duration is not None else b"N/A") + b", start: 0\n"
                    kwargs["stderr"].write(payload)
                    return subprocess.CompletedProcess(command, 1)
                if command[command.index("-c:a") + 1] == "aac":
                    self.assertTrue(kwargs["check"])
                    if failure == "encode_exit":
                        raise subprocess.CalledProcessError(7, "private path")
                    Path(command[-1]).write_bytes(b"synthetic-aac")
                else:
                    if failure == "convert_exit":
                        return subprocess.CompletedProcess(command, 7)
                    with wave.open(str(command[-1]), "wb") as writer:
                        writer.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                        writer.writeframes(b"\0\0" * (32000 if wrong_frames else 16000))
                return subprocess.CompletedProcess(command, 0)

            original_split = gate.asr_service._split_wav

            def changed_split(*args, **kwargs):
                paths = original_split(*args, **kwargs)
                if corrupt_chunks:
                    with wave.open(str(paths[0]), "wb") as writer:
                        writer.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                        writer.writeframes(b"\1\0" * 16000)
                return paths

            with mock.patch.object(sys, "platform", "win32"), \
                 mock.patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True), \
                 mock.patch.object(gate.asr_service, "_split_wav", side_effect=changed_split), \
                 mock.patch.object(gate.asr_service.httpx, "Client", side_effect=AssertionError("must not call API")) as client:
                success = duration is not None and 0.9 <= duration <= 1.1 and not failure and not wrong_frames and not corrupt_chunks
                if success:
                    gate.verify_asr_duration(bundle, output, runner=runner)
                else:
                    with self.assertRaises(RuntimeError) as error:
                        gate.verify_asr_duration(bundle, output, runner=runner)
                    self.assertNotIn("private", str(error.exception))
                client.assert_not_called()
            for key, expected in prior.items():
                self.assertEqual((hasattr(sys, key), getattr(sys, key, None)), expected)
            self.assertIs(subprocess.run, previous_run)
            return json.loads(output.read_text(encoding="utf-8")), calls

    def test_production_probe_uses_bundle_and_restores_runtime(self):
        report, calls = self.exercise()
        self.assertTrue(report["ok"])
        self.assertTrue(report["bundle_resolver"])
        self.assertTrue(report["duration_probe"])
        self.assertTrue(report["samples_preserved"])
        self.assertEqual(report["duration_seconds"], 1.0)
        self.assertEqual(report["chunks"], 1)
        self.assertEqual(report["chunk_sizes"], [32044])
        self.assertEqual(len(calls), 3)
        self.assertEqual([item["returncode"] for item in report["processes"]], [0, 1, 0])
        self.assertTrue(all(item["effective_timeout_seconds"] == 30 for item in report["processes"]))
        self.assertFalse(report["frozen_application_invoked"])

    def test_unknown_or_wrong_duration_blocks_conversion(self):
        for duration in (None, 0.0, 0.89, 1.11):
            with self.subTest(duration=duration):
                report, calls = self.exercise(duration=duration)
                self.assertFalse(report["ok"])
                self.assertEqual(report["failure_stage"], "duration")
                self.assertEqual(len(calls), 2)

    def test_process_failures_propagate_and_write_stage(self):
        for failure, stage in (("encode_exit", "encode_aac"), ("probe_timeout", "duration"), ("convert_exit", "convert_wav")):
            with self.subTest(failure=failure):
                report, _ = self.exercise(failure=failure)
                self.assertFalse(report["ok"])
                self.assertEqual(report["failure_stage"], stage)

    def test_wrong_decoded_sample_count_fails(self):
        report, _ = self.exercise(wrong_frames=True)
        self.assertFalse(report["ok"])
        self.assertEqual(report["failure_stage"], "convert_wav")

    def test_chunk_sample_mutation_fails(self):
        report, _ = self.exercise(corrupt_chunks=True)
        self.assertFalse(report["ok"])
        self.assertEqual(report["failure_stage"], "split_wav")

    def test_non_windows_is_refused_and_has_failure_report(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(sys, "platform", "darwin"):
            output = Path(directory) / "report.json"
            with self.assertRaises(RuntimeError):
                gate.verify_asr_duration(Path(directory), output)
            self.assertEqual(json.loads(output.read_text())["failure_stage"], "platform")

    def test_missing_bundle_binary_cannot_use_system_resolver(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(sys, "platform", "win32"):
            output = Path(directory) / "report.json"
            with mock.patch.object(gate.media_features.shutil, "which", side_effect=AssertionError("must not fall back")):
                with self.assertRaises(RuntimeError):
                    gate.verify_asr_duration(Path(directory), output)
            self.assertEqual(json.loads(output.read_text())["failure_stage"], "bundle")

    def test_audit_rejects_wrong_executable_and_unbounded_process(self):
        runner = mock.Mock()
        with gate.audited_processes(Path("expected.exe").resolve(), [], runner):
            with self.assertRaises(ValueError):
                subprocess.run(["other.exe"], timeout=30)
            with self.assertRaises(ValueError):
                subprocess.run([str(Path("expected.exe").resolve())])
        runner.assert_not_called()
