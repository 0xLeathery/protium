# SPDX-License-Identifier: GPL-3.0-or-later
import copy
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
checker = runpy.run_path(str(HERE.parent / "compat/check.py"))
evaluate = checker["evaluate"]
analyze = checker["analyze"]
SAMPLE = HERE / "compatibility-sample.json"


class Compatibility(unittest.TestCase):
    def setUp(self):
        self.run1, self.other, self.passed = json.loads(SAMPLE.read_text())

    def test_complete_requires_human_confirmation(self):
        self.assertEqual(evaluate(self.passed)["outcome"], "pass")
        self.passed["steps"][2].pop("tester_confirmed")
        with self.assertRaises(ValueError):
            evaluate(self.passed)

    def test_partial_and_blocked(self):
        self.passed["steps"].pop()
        self.assertEqual(evaluate(self.passed)["outcome"], "untested")
        self.run1["steps"][-1]["status"] = "blocked"
        result = evaluate(self.run1)
        self.assertEqual(result["outcome"], "blocked")
        self.assertIsNone(result["area"])
        self.assertEqual([s["status"] for s in result["stages"]][2:], ["untested"] * 3)

    def test_bad_order_or_after_failure(self):
        self.run1["steps"].append(self.passed["steps"][2])
        with self.assertRaises(ValueError):
            evaluate(self.run1)
        self.passed["steps"].pop(0)
        with self.assertRaises(ValueError):
            evaluate(self.passed)

    def test_signals(self):
        for note, area in [("install button disabled", "Steam"), ("wine: could not load kernel32", "Wine"),
                           ("FEXCore: unsupported opcode", "FEX"), ("VK_ERROR_DEVICE_LOST", "Graphics"),
                           ("VCRUNTIME140.dll missing", "Dependencies"), ("EA app: login failed", "External launcher"),
                           ("hang", "Unknown"), ("no missing depot", "Unknown"),
                           ("missing depot and VK_ERROR_DEVICE_LOST", "Unknown")]:
            with self.subTest(note=note):
                self.run1["steps"][-1]["observed"] = note
                self.assertEqual(evaluate(self.run1)["area"], area)

    def test_preview_respects_overrides(self):
        original = copy.deepcopy(self.run1)
        self.assertEqual(evaluate(self.run1)["preview"], {"opengl": "new"})
        self.assertEqual(original, self.run1)
        self.run1["settings"] = "custom"
        self.assertEqual(evaluate(self.run1)["preview"], {})

    def test_replay_and_comparison(self):
        runs = [self.run1, self.run1, self.other, self.passed]
        report = analyze(runs)
        self.assertEqual(report, analyze(runs))
        self.assertTrue(report["repeat_checks"][0]["same_outcome"])
        self.assertEqual(len(report["shared_candidates"]), 1)
        self.assertEqual(len(report["build_comparisons"]), 1)
        self.other["source"] = "observed"
        self.passed["game_build"] = "changed"
        self.assertFalse(analyze(runs)["shared_candidates"])
        self.assertFalse(analyze(runs)["build_comparisons"])

    def test_cli_summary_and_refusal(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "local test.json"
            def invoke():
                return subprocess.run([sys.executable, "-IB", str(HERE.parent / "steamplay"),
                                       "compatibility", str(path), "--summary"], cwd=folder,
                                      env={"HOME": folder, "STEAM_ROOT": folder}, capture_output=True, text=True)
            path.write_bytes(SAMPLE.read_bytes())
            result = invoke()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Preview only", result.stdout)
            self.assertNotIn("requires OpenGL", result.stdout)
            for invalid in ('[{"source":1,"source":2}]', '[]', 'x' * 1048577):
                path.write_text(invalid)
                self.assertNotEqual(invoke().returncode, 0)
            self.assertEqual(list(Path(folder).iterdir()), [path])

    def test_walkthrough_twice_and_stop_at_every_failure(self):
        run = runpy.run_path(str(HERE / "compatibility_walkthrough.py"))["walkthrough"]
        pair = [run(), run()]
        self.assertEqual(pair[0], pair[1])
        self.assertEqual(evaluate(pair[0])["outcome"], "pass")
        for index, stage in enumerate(checker["STAGES"]):
            record = run(stage)
            self.assertEqual(len(record["steps"]), index + 1)
            self.assertEqual(evaluate(record)["stopped"], stage)
