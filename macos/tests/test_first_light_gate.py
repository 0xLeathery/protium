import json
from pathlib import Path
import subprocess
import sys
import unittest

from test_comparison_matrix import SAMPLE

TOOL = Path(__file__).with_name("first_light_gate.py")


def frames(gap):
    # Every interval following the initial gap is <= 100 ms.
    return ([0] if gap else []) + list(range(gap, 90_000_000, 100_000)) + [90_000_000]


def trials(count=3):
    data = {}
    for cache in ("first", "repeat"):
        pairs = []
        for index in range(count):
            pair = []
            for arm in ("baseline", "candidate"):
                baseline = arm == "baseline"
                pair.append(dict(SAMPLE, app=5283790, cache=cache, arm=arm, runtime=arm,
                                 session=f"{cache}-{index}-{arm}", power="AC",
                                 menu_ms=10000 if baseline else 8000, responsive_menu=True,
                                 quality_preserved=True, complete_timing=True,
                                 frames_us=frames(200000 if baseline else 140000)))
            pairs.append(pair[::-1] if index % 2 else pair)
        data[cache] = pairs
    return data


class Gate(unittest.TestCase):
    def cli(self, data, code):
        run = subprocess.run([sys.executable, "-IB", str(TOOL)], text=True,
                             input=data if isinstance(data, str) else json.dumps(data),
                             capture_output=True)
        self.assertEqual(run.returncode, code, run.stderr or run.stdout)
        self.assertNotIn("personal", run.stdout + run.stderr)
        result = json.loads(run.stdout)
        self.assertIs(result["passed"], code == 0)
        return result

    def test_exact_threshold_and_outlier(self):
        data = trials()
        data["first"][0][1].update(menu_ms=15000, frames_us=frames(500000))
        result = self.cli(data, 0)
        self.assertEqual(result["states"]["first"],
                         dict(pairs=3, menu_reduction_pct=20, gap_reduction_pct=30, passed=True))
        self.cli(trials(4), 0)

    def test_boundary_and_paired_reductions(self):
        data = trials()
        for pair, (a, b) in zip(data["first"], [(10000, 8000), (5000, 4100), (15000, 1000)]):
            for row in pair:
                if row["arm"] == "baseline":
                    row["menu_ms"] = a
                else:
                    row["menu_ms"] = b
                    # 140 ms inside the window, with 110 ms outside it.
                    row["frames_us"] = [*range(0, 89_860_000, 100_000), 89_860_000, 90_110_000]
        first = self.cli(data, 0)["states"]["first"]
        self.assertEqual(first["menu_reduction_pct"], 20)
        self.assertEqual(first["gap_reduction_pct"], 30)

    def test_each_threshold_each_state(self):
        for state in ("first", "repeat"):
            for key, value in (("menu_ms", 8001), ("frames_us", frames(140001))):
                data = trials()
                for pair in data[state]:
                    for row in pair:
                        if row["arm"] == "candidate":
                            row[key] = value
                self.assertFalse(self.cli(data, 1)["states"][state]["passed"])

    def test_order_count_and_identity(self):
        self.cli(trials(2), 2)
        self.cli({"first": trials()["first"]}, 2)
        data = trials()
        data["repeat"][1].reverse()
        self.cli(data, 2)
        data = trials()
        data["repeat"][1].pop()
        self.cli(data, 2)
        data = trials()
        for pairs in data.values():
            for pair in pairs:
                for row in pair:
                    row["runtime"] = "same"
        self.cli(data, 2)

    def test_bad_evidence(self):
        for key, value in dict(app=1, game_build=2, mac="other", chip="other", settings="low",
                               timing_method="other", scene="other", monitoring="off", power="battery",
                               runtime="other", arm="candidate", session="first-0-candidate",
                               cache="first", quality_preserved=False, controls_verified=False,
                               visible_output=False, responsive_menu=1, source="synthetic", mode="debug",
                               outcome="failed", complete_timing=False, frames_us=frames(0),
                               seconds=95, menu_ms=0, unexpected="personal").items():
            with self.subTest(key=key):
                data = trials()
                data["repeat"][0][0][key] = value
                self.cli(data, 2)

    def test_invalid_values_and_missing_data(self):
        for value in (None, 300001, True, 1.5, float("nan")):
            data = trials()
            data["first"][0][1].update(menu_ms=value, seconds=500)
            self.cli(data, 2)
        for value in ([], [0, 89_999_999], [0, 0, 90_000_000], [0, True, 90_000_000],
                      [0, 90_000_000, 90_000_001], [0, 100_000_000_000]):
            data = trials()
            data["first"][0][1]["frames_us"] = value
            self.cli(data, 2)
        data = trials()
        del data["first"][0][0]["frames_us"]
        self.cli(data, 2)
        self.cli('{"first": [], "first": []}', 2)
        self.cli('personal', 2)
