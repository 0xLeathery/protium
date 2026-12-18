"""Synthetic cross-game reports. No installed games, accounts or system logs."""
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
analyze = runpy.run_path(str(MACOS / "compat/intelligence.py"))["analyze"]
fixtures = runpy.run_path(str(HERE / "test_profiles.py"))
store, checker = fixtures["STORE"], fixtures["CHECK"]


def session(app, serial=1, area="Graphics", **changes):
    record = fixtures["sample"](app * 100 + serial)
    record.update(game=str(app), source="observed", mac="Mac15,2", processor="Apple M3", os="27.0",
                  runtime={"wine": "10.0", "fex": "1.0", "dxmt": "1.1"})
    run = record["steps"][1]["run"]
    run.update(app=app, compat_signals=[area])
    row = store["project"](record, checker)
    row["fingerprint"] = dict(
        engines=[dict(value="Unity", confidence="medium")],
        graphics=[dict(value="d3d11", confidence="high")] * 2,
        dependencies=[dict(value=".NET", confidence="high")],
        cpu=dict(architecture=dict(value="x86_64", confidence="high"),
                 requirements={"avx2": dict(value="declared", confidence="medium"),
                               "avx": dict(value="unknown", confidence="unknown")}))
    row.update(changes)
    return row


def completed(app, status="pass", **changes):
    row = session(app, failure=None, diagnostics={}, **changes)
    row["lifecycle"]["launch"] = status
    return row


class Intelligence(unittest.TestCase):
    def test_distinct_games_and_compatible_conditions(self):
        a = session(1)
        self.assertFalse(analyze([a, a, session(1, 2)])["candidates"])
        self.assertEqual(len(analyze([a, session(2)])["candidates"]), 1)
        other_stage = session(2)
        other_stage["failure"]["stage"] = "gameplay"
        other_stage["lifecycle"].update(launch="pass", gameplay="fail")
        other_end = session(2)
        other_end["diagnostics"]["launch"]["end"] = "abort"
        for b in (other_stage, other_end, session(2, area="Wine"), session(2, runtime={"wine": "9"}),
                  session(2, configuration={"baseline": "custom"}), session(2, protium_version="0.8.0"),
                  session(2, source="synthetic"), session(2, environment={"mac": "Mac15,2", "processor": "Apple M3", "os": "26"})):
            self.assertFalse(analyze([a, b])["candidates"])

    def test_latest_outcome_retires_previous_failure(self):
        for status in ("pass", "blocked", "untested"):
            newer = completed(1, status, game_build="1002")
            self.assertFalse(analyze([newer, session(1, 2), session(2)])["candidates"])

    def test_repeats_must_be_consecutive_and_comparable(self):
        for prior in (completed(1), session(1, game_build="1000"), session(1, scenario_id="different"),
                      session(1, area="FEX"), session(1, configuration={"baseline": "custom"}),
                      session(1, environment={"mac": "Mac15,2", "processor": "Apple M3", "os": "26"}), session(1, runtime={})):
            rows = [session(1, 3), prior, session(1, 2), session(2)]
            self.assertEqual(analyze(rows)["candidates"][0]["repeat_count"], 0)

    def test_unknown_conflicting_signals_and_long_wait(self):
        unknown = session(1)
        unknown["failure"].update(category="Unknown", signals=["Graphics", "Wine"])
        wait = session(2)
        wait["diagnostics"]["launch"]["end"] = "hang"
        result = analyze([unknown, wait])
        self.assertEqual(result["summary"]["unclassified"], 2)
        self.assertFalse(result["candidates"])

    def test_traits_coverage_and_successful_controls(self):
        rows = [session(1), session(2), session(3, fingerprint=None), completed(4),
                completed(5, runtime={}), completed(6, "untested"), completed(7, fingerprint=None)]
        saved = deepcopy(rows)
        item = analyze(rows)["candidates"][0]
        self.assertEqual(rows, saved)
        self.assertEqual(item["fingerprint_count"], 2)
        self.assertEqual(item["counterexamples"], ["4"])
        self.assertEqual(item["stage_passes"], 2)
        shared = item["shared_characteristics"]
        self.assertEqual({t["value"] for t in shared}, {"Unity", "d3d11", ".NET", "x86_64", "avx2"})
        for trait in shared:
            self.assertEqual(trait["games"], 2)
            self.assertEqual(trait["counterexamples"], ["4"])

    def test_confidence(self):
        rows = [session(1, 2), session(2, 2), session(1), session(2)]
        self.assertEqual(analyze(rows)["candidates"][0]["confidence"], "medium")
        for row in rows:
            row["verification"] = "independently confirmed"
        self.assertEqual(analyze(rows)["candidates"][0]["confidence"], "high")
        for row in rows:
            row["runtime"] = {}
        self.assertEqual(analyze(rows)["candidates"][0]["confidence"], "low")

    def test_default_aliases_and_missing_support(self):
        rows = [session(1, 2), session(2, 2), session(1), session(2)]
        rows[0]["configuration"]["overlay"] = "default"
        rows[0]["environment"]["mac"] = "Mac15.2"
        self.assertEqual(analyze(rows)["candidates"][0]["confidence"], "medium")
        for kind in ("empty", "runtime", "uncorroborated"):
            altered = deepcopy(rows)
            for row in altered:
                if kind == "runtime":
                    del row["runtime"]["dxmt"]
                elif kind == "uncorroborated":
                    row["diagnostics"]["launch"]["signals"] = []
                else:
                    fp = row["fingerprint"]
                    fp.update(graphics=[], dependencies=[], engines=[])
                    fp["cpu"]["architecture"]["value"] = "unknown"
                    fp["cpu"]["requirements"]["avx2"]["value"] = "unknown"
            result = analyze(altered)["candidates"][0]
            self.assertEqual(result["confidence"], "low")
            if kind == "empty":
                self.assertEqual(result["fingerprint_count"], 0)

    def test_order_does_not_reward_noisy_titles(self):
        rows = [session(1, i, "Wine") for i in range(20)] + [session(2, area="Wine")]
        rows += [session(i, area="Graphics") for i in (3, 4, 5)]
        rows += [session(i, area="FEX") for i in (6, 7)]
        rows += [session(i, area="Dependencies") for i in (8, 9)]
        for order in (rows, list(reversed(rows))):
            items = analyze(order)["candidates"]
            self.assertEqual([i["signature"]["category"] for i in items],
                             ["Graphics", "Wine", "Dependencies", "FEX"])
            self.assertEqual(items[1]["repeat_count"], 1)
        self.assertEqual(analyze(rows, app="2")["candidates"][0]["affected_games"], ["1", "2"])

    def test_cli_is_read_only_and_separates_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "compatibility.sqlite3"
            settings = root / "settings.json"
            settings.write_text("private")
            env = dict(HOME=tmp, TMPDIR=tmp, STEAMPLAY_HOME=tmp, STEAM_ROOT=str(root / "fake"),
                       PROTIUM_NO_UPDATE_CHECK="1", STEAMPLAY_NO_SYSTEM_LOG="1")

            def cli(*args, bad=False):
                p = subprocess.run([sys.executable, "-IB", str(MACOS / "steamplay"), "compatibility",
                                    "intelligence", *args], cwd=tmp, env=env, capture_output=True, text=True)
                self.assertEqual(p.returncode == 0, not bad, p.stderr)
                self.assertNotIn("Traceback", p.stderr)
                self.assertNotIn("private", p.stdout)
                self.assertNotIn("session_id", p.stdout)
                self.assertNotIn("identity", p.stdout)
                self.assertNotIn(tmp, p.stdout)
                return p.stdout

            cli(bad=True)
            self.assertFalse(path.exists())
            with store["database"](path, write=True) as db:
                for i in (1, 2):
                    row = session(i, source="synthetic", verification="synthetic")
                    store["insert"](db, row)
                    older = completed(i, source="synthetic", verification="synthetic",
                                      observed_at="2024-01-01T00:00:00Z", session_id="a" * 31 + str(i))
                    store["insert"](db, older)

            def snapshot():
                return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.iterdir()}

            before = snapshot()
            self.assertFalse(json.loads(cli("--json"))["candidates"])
            result = json.loads(cli("--json", "--synthetic", "--app", "1", "--version", "0.7.3-beta.3"))
            self.assertEqual(result["candidates"][0]["affected_games"], ["1", "2"])
            self.assertIn("Real-world compatibility unverified", cli("--synthetic"))
            for args in (("--app", "9"), ("--version", "0.8.0")):
                self.assertFalse(json.loads(cli("--synthetic", "--json", *args))["candidates"])
            for args in (("--app", "x"), ("--version", "bad"), ("--unknown",)):
                cli(*args, bad=True)
            self.assertEqual(snapshot(), before)
            with closing(sqlite3.connect(path)) as db:
                db.execute("UPDATE lifecycle SET status='pass' WHERE stage='launch'")
                db.commit()
            cli("--json", bad=True)
