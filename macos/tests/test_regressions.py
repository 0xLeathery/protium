"""Release comparisons using synthetic records and a disposable SQLite store."""
# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
MACOS = HERE.parent
engine = runpy.run_path(str(MACOS / "compat/regressions.py"))
fixtures = runpy.run_path(str(HERE / "test_intelligence.py"))
store = fixtures["store"]
STAGES = store["STAGES"]
ARGS = ["--baseline", "0.7.2", "--candidate", "0.7.3-beta.3"]


def row(app, side, status, n=0, **changes):
    record = fixtures["session"](app, side * 10 + n)
    record.update(protium_version=ARGS[1 + side * 2], runtime=dict(
        wine="10.0", fex="1.0", dxmt="1.%d" % side, mesa="1.0", **{"vkd3d-proton": "2.0"}))
    if status != "fail":
        record.update(diagnostics={}, failure=None)
    record["lifecycle"]["launch"] = status
    record.update(changes)
    return record


def compare(rows, *args):
    return engine["analyze"](rows, engine["options"](ARGS + list(args)), STAGES)


def stage(report, name="launch"):
    return next(i for i in report["comparisons"] if i["stage"] == name)


class Compare(unittest.TestCase):
    def test_matrix(self):
        for before, after, expected in (
                ("pass", "fail", "regression"), ("fail", "pass", "improvement"),
                ("pass", "pass", "maintained"), ("fail", "fail", "existing_failure"),
                ("pass", "untested", "verification_gap"), ("fail", "untested", "verification_gap"),
                ("untested", "pass", "newly_verified"), ("untested", "fail", "new_failure"),
                ("blocked", "pass", "unblocked"), ("pass", "blocked", "verification_gap"),
                ("blocked", "blocked", "still_blocked")):
            report = compare([row(1, 0, before), row(1, 1, after)])
            self.assertEqual(stage(report)["classification"], expected)
            self.assertEqual(stage(report, "gameplay")["classification"], "verification_gap")
        self.assertEqual(len(compare([row(1, 0, "pass"), row(1, 1, "fail")])["regressions"]), 1)

    def test_no_cross_condition_matches(self):
        a, b = row(1, 0, "pass"), row(1, 1, "fail")
        for changes in (dict(game_build="1002"), dict(scenario_id="different"),
                        dict(environment=dict(b["environment"], processor="Apple M4")),
                        dict(environment=dict(b["environment"], os="27.1")),
                        dict(configuration={"baseline": "custom"})):
            result = compare([a, dict(b, **changes)])
            self.assertFalse(result["regressions"])
            self.assertTrue(result["inconclusive"])
        for missing in (dict(b, app_id="2"), dict(b, source="synthetic")):
            report = compare([a, missing])
            self.assertFalse(report["regressions"])
            self.assertTrue(report["verification_gaps"])
        for key, value in (("configuration", {"baseline": "custom"}), ("environment", dict(a["environment"], os="unknown"))):
            self.assertTrue(compare([dict(r, **{key: value}) for r in (a, b)])["inconclusive"])
        b["configuration"]["overlay"] = "default"
        b["environment"]["mac"] = "Mac15.2"
        self.assertTrue(compare([a, b])["regressions"])

    def test_confidence_duplicates_and_mixed(self):
        a, b = row(1, 0, "pass"), row(1, 1, "fail")
        rows = [a, b, a, b]
        launch = stage(compare(rows))
        self.assertEqual(launch["confidence"], "low")
        self.assertEqual(launch["baseline"]["counts"]["pass"], 1)
        rows.extend([row(1, 0, "pass", 1), row(1, 1, "fail", 1)])
        self.assertEqual(stage(compare(rows))["confidence"], "medium")
        a["verification"] = b["verification"] = "independently confirmed"
        self.assertEqual(stage(compare(rows))["confidence"], "high")
        for side, outcome in ((1, "pass"), (0, "fail")):
            result = compare(rows + [row(1, side, outcome, 2)])
            self.assertEqual(stage(result)["classification"], "inconclusive")
        for r in rows:
            r["runtime"].pop("mesa", None)
        self.assertEqual(stage(compare(rows))["confidence"], "low")

    def test_components_and_changed_failures(self):
        a, b = row(1, 0, "fail"), row(1, 1, "fail")
        b["failure"].update(category="Wine", signals=["Wine"])
        b["diagnostics"]["launch"]["end"] = "abort"
        del a["runtime"]["wine"], b["runtime"]["mesa"]
        for r in (a, b):
            del r["runtime"]["fex"]
        report = compare([a, b])
        self.assertTrue(stage(report)["failure_changed"])
        self.assertEqual({k: v["status"] for k, v in report["runtime_changes"][0]["components"].items()},
                         {"dxmt": "changed", "wine": "missing_baseline", "mesa": "missing_candidate",
                          "fex": "unavailable", "vkd3d-proton": "unchanged"})
        b["diagnostics"]["launch"]["end"] = "hang"
        self.assertEqual(stage(compare([a, b]))["classification"], "inconclusive")

    def test_distinct_scenarios_and_games(self):
        rows = [row(1, 0, "pass"), row(1, 1, "fail"),
                row(1, 0, "fail", 2, scenario_id="other"), row(1, 1, "pass", 2, scenario_id="other")]
        report = compare(rows)
        self.assertEqual(report["summary"]["games_evaluated"], 1)
        self.assertEqual(len(report["regressions"]), 1)
        self.assertEqual(len(report["improvements"]), 1)
        self.assertFalse(report["shared_regressions"])

    def test_groups_and_controls(self):
        rows = [row(app, side, "fail" if side and app < 3 else "pass") for app in (1, 2, 3) for side in (0, 1)]
        rows += [row(4, 1, "pass"), row(5, 0, "fail"), row(5, 1, "pass")]
        saved = deepcopy(rows)
        result = compare(rows, "--regressions")
        self.assertEqual(result, compare(reversed(rows), "--regressions"))
        self.assertEqual(rows, saved)
        group, = result["shared_regressions"]
        self.assertEqual(group["affected_games"], ["1", "2"])
        for trait in group["shared_characteristics"]:
            self.assertEqual(trait["counterexamples"], ["3"])
        filtered = compare(rows, "--app", "1")
        self.assertEqual(filtered["shared_regressions"], [group])
        self.assertEqual({r["app_id"] for r in filtered["comparisons"]}, {"1"})
        self.assertFalse(compare(rows, "--app", "3")["shared_regressions"])
        self.assertFalse(compare(rows, "--improvements")["regressions"])
        self.assertFalse(compare(rows, "--synthetic")["comparisons"])

    def test_incomplete_evidence(self):
        rows = [row(app, side, "fail" if side else "pass", n, fingerprint=None, diagnostics={})
                for app in (1, 2) for side in (0, 1) for n in range(2)]
        group, = compare(rows)["shared_regressions"]
        self.assertEqual(group["confidence"], "low")
        self.assertEqual(len(group["limitations"]), 2)
        rows.append(row(1, 1, "blocked", 2))
        self.assertEqual(stage(compare(rows, "--app", "1"))["classification"], "inconclusive")
        sample = fixtures["fixtures"]["sample"]()
        sample["steps"][1]["run"]["settings"] = {"env": ["CUSTOM=1"]}
        with self.assertRaises(ValueError):
            store["project"](sample, fixtures["checker"])

    def test_ranking(self):
        rows = []
        for game in range(1, 8):
            for n in range(2 if game <= 2 else 1):
                a, b = row(game, 0, "pass", n), row(game, 1, "fail", n)
                category = "Wine" if game <= 2 else "FEX" if game <= 4 else "Graphics"
                b["failure"].update(category=category, signals=[category])
                b["diagnostics"]["launch"]["signals"] = [category]
                rows.extend((a, b))
        groups = compare(rows)["shared_regressions"]
        self.assertEqual([g["signature"]["category"] for g in groups], ["Graphics", "Wine", "FEX"])
        self.assertEqual(groups[1]["repeat_count"], 2)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "compatibility.sqlite3"
            (root / "settings.json").write_text("private")
            env = dict(HOME=tmp, TMPDIR=tmp, STEAMPLAY_HOME=tmp, STEAM_ROOT=str(root / "fake"),
                       STEAMPLAY_NO_SYSTEM_LOG="1", PROTIUM_NO_UPDATE_CHECK="1")

            def cli(*args, bad=False):
                proc = subprocess.run([sys.executable, "-IB", str(MACOS / "steamplay"), "compatibility",
                                       "compare", *args], env=env, cwd=tmp, capture_output=True, text=True)
                self.assertEqual(proc.returncode == 0, not bad, proc.stderr)
                for forbidden in ("private", tmp, "session_id", "Traceback"):
                    self.assertNotIn(forbidden, proc.stdout + proc.stderr)
                return proc.stdout

            cli(*ARGS, bad=True)
            self.assertFalse(db.exists())
            with store["database"](db, write=True) as conn:
                for side, status in enumerate(("pass", "fail")):
                    store["insert"](conn, row(1, side, status, source="synthetic", verification="synthetic"))

            def snapshot():
                return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.iterdir()}
            before = snapshot()
            self.assertFalse(json.loads(cli(*ARGS, "--json"))["comparisons"])
            out = cli(*ARGS, "--synthetic", "--json", "--app", "1", "--regressions")
            self.assertEqual(len(json.loads(out)["regressions"]), 1)
            reverse = ["--baseline", ARGS[3], "--candidate", ARGS[1]]
            self.assertIn("improvement candidate", cli(*reverse, "--synthetic", "--improvements"))
            for args in ([], ARGS + ["--app", "bad"], ARGS + ["--improvements", "--regressions"],
                         ["--baseline", "a", "--candidate", "1"], ["--baseline", "1", "--candidate", "1"]):
                cli(*args, bad=True)
            self.assertEqual(snapshot(), before)
            with closing(sqlite3.connect(db)) as conn:
                conn.execute("UPDATE lifecycle SET status='fail' WHERE stage='install'")
                conn.commit()
            cli(*ARGS, bad=True)
