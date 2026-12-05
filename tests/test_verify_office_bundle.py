from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("verify_office_bundle", ROOT / "scripts/verify_office_bundle.py")
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class VerifyOfficeBundleTests(unittest.TestCase):
    def report(self):
        return {"ok": True, "isolated_workspace": True, "production_writes": 0,
                "scenarios": [{"format": format, "ok": True} for format in ("docx", "pptx", "xlsx")]
                + [{"format": "xlsx", "financial": True, "ok": True}]}

    def verify_report(self, report, *, returncode=0, write_report=True):
        with tempfile.TemporaryDirectory() as directory:
            app = Path(directory) / "App.app"
            executable = app / "Contents/MacOS/SJTU Learning Assistant"
            executable.parent.mkdir(parents=True)
            executable.write_bytes(b"synthetic executable")
            def run(argv, **kwargs):
                self.assertEqual(str(executable.resolve()), argv[0])
                self.assertEqual("--office-self-test", argv[1])
                self.assertEqual("--output", argv[2])
                self.assertTrue(Path(argv[3]).is_absolute())
                if write_report:
                    Path(argv[3]).write_text(json.dumps(report))
                return CompletedProcess(argv, returncode)
            with patch.object(module.subprocess, "run", side_effect=run):
                return module.verify(app)

    def test_all_three_formats_and_financial_scenario_pass(self):
        self.assertTrue(self.verify_report(self.report()))

    def test_incomplete_or_failed_checks_are_rejected(self):
        report = self.report()
        variants = []
        missing_excel = copy.deepcopy(report)
        missing_excel["scenarios"] = missing_excel["scenarios"][:2]
        variants.append(missing_excel)
        missing_finance = copy.deepcopy(report)
        missing_finance["scenarios"].pop()
        variants.append(missing_finance)
        failed_finance = copy.deepcopy(report)
        failed_finance["scenarios"][-1]["ok"] = False
        variants.append(failed_finance)
        for field, value in (("ok", False), ("isolated_workspace", False), ("production_writes", 1)):
            changed = copy.deepcopy(report)
            changed[field] = value
            variants.append(changed)
        for index, variant in enumerate(variants):
            with self.subTest(case=index):
                self.assertFalse(self.verify_report(variant))

    def test_failed_process_and_missing_receipt_are_rejected(self):
        self.assertFalse(self.verify_report(self.report(), returncode=1))
        self.assertFalse(self.verify_report(self.report(), write_report=False))

    def test_missing_executable_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertFalse(module.verify(Path(directory) / "Missing.app"))
