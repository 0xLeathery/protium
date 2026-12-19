import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest

TOOL = Path(__file__).with_name("recorder_baseline.py")
SAMPLE = runpy.run_path(str(TOOL.with_name("test_comparison_matrix.py")))["SAMPLE"]


def fixture():
    # Exercise the observed branch with invented data only.
    return [[dict(conditions=dict(SAMPLE, monitoring=mode, session=f"{i}-{mode}"),
                  measurements=dict(frames=6000, missing_intervals=0, median_ms=10 + i,
                                    p95_ms=16, p99_ms=25, worst_ms=50 + i * 5 + (mode == "on"),
                                    cpu_seconds=40 + i + 2 * (mode == "on"),
                                    peak_memory_mb=900 - 10 * (mode == "on")))
             for mode in ("on", "off")] for i in range(3)]


class RecorderBaseline(unittest.TestCase):
    def report(self, pairs, expected=1):
        p = subprocess.run([sys.executable, "-IB", str(TOOL)], input=json.dumps(pairs),
                           text=True, capture_output=True)
        self.assertEqual(p.returncode, expected, p.stderr)
        self.assertNotIn("private", p.stdout + p.stderr)
        result = json.loads(p.stdout)
        if expected:
            self.assertNotIn("metrics", result)
        return result

    def test_order_independent_signed_deltas_and_noise(self):
        pairs = fixture()
        pairs[1].reverse()
        report = self.report(pairs, 0)
        metrics = report["metrics"]
        self.assertEqual(report["status"], "baseline_only")
        self.assertEqual(metrics["median_ms"]["normal"]["range"], 2)
        self.assertEqual(metrics["worst_ms"]["normal"]["maximum"], 61)
        self.assertEqual(metrics["worst_ms"]["minimum_change"], 11)
        self.assertEqual(metrics["cpu_seconds"]["overhead"]["median"], 2)
        self.assertEqual(metrics["peak_memory_mb"]["overhead"]["median"], -10)

    def test_no_partial_baseline(self):
        self.report(fixture()[:2])
        self.report(fixture() + [[]])
        for key, value in dict(source="synthetic", controls_verified=False, mode="debug",
                               monitoring="on", seconds=110, session="0-off").items():
            with self.subTest(key=key):
                pairs = fixture()
                pairs[-1][1]["conditions"][key] = value
                self.report(pairs)
        pairs = fixture()
        for r in pairs[1]:
            r["conditions"]["scene"] = "private"
        self.report(pairs)

    def test_invalid_or_missing_samples(self):
        for key, value in dict(frames=True, missing_intervals=1, p99_ms=100,
                               peak_memory_mb=None, cpu_seconds=float("inf"), median_ms=0).items():
            with self.subTest(key=key):
                pairs = fixture()
                pairs[1][0]["measurements"][key] = value
                self.report(pairs)
