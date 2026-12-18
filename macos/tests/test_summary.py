"""Generated observations in a temporary home. No real game, account or settings."""
# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import runpy
import unittest

HERE = Path(__file__).resolve().parent
fixtures = runpy.run_path(str(HERE / "test_profiles.py"))
store, checker = fixtures["STORE"], fixtures["CHECK"]


def observation(index, app=123, version="0.7.3-beta.3", passed=None, **changes):
    data = fixtures["sample"](index)
    data.update(source="observed", game=str(app), protium=version, mac="Mac15,2", os="27.0",
                processor="Apple M3", observed_at="2025-01-%02dT00:00:00Z" % index)
    data["steps"][1]["run"].update(app=app, protium=version)
    if passed is not None:
        data["steps"] = [dict(stage=s, status="pass", observed="private-sentinel", tester_confirmed=True)
                         for s in store["STAGES"][:passed]]
    data.update(changes)
    return data


class Summary(unittest.TestCase):
    # Borrow the CLI sandbox without inheriting the entire storage suite.
    sandbox = fixtures["Profiles"]
    setUp, tearDown, snapshot = sandbox.setUp, sandbox.tearDown, sandbox.snapshot
    cli, save = sandbox.cli, sandbox.save

    def report(self):
        before = self.db.read_bytes() if self.db.exists() else None
        report = self.cli("summary", "123", "--json")
        self.assertEqual(before, self.db.read_bytes() if self.db.exists() else None)
        self.assertEqual(report["app_id"], "123")
        self.assertEqual(report["source"], "observed")
        for private in ("session_id", "log_id", "scenario_id", "private-sentinel", str(self.root)):
            self.assertNotIn(private, json.dumps(report))
        return report

    def add(self, *records):
        with store["database"](self.db, write=True) as db:
            for data in records:
                store["insert"](db, store["project"](data, checker))

    def test_absent_and_synthetic(self):
        self.assertEqual(self.report()["status"], "Untested")
        self.assertFalse(self.db.exists())
        self.save(observation(2, passed=5, source="synthetic"))
        self.assertIsNone(self.report()["last_test"])
        self.add(observation(1))
        self.assertEqual(self.report()["status"], "Needs attention")
        self.cli("summary", "123", "--synthetic", bad=True)
        self.cli("summary", "../123", bad=True)

    def test_lifecycle_and_conflicts(self):
        for i, status in [(1, "Inconclusive"), (2, "Launches"), (5, "Verified playable")]:
            self.add(observation(i, passed=i))
            self.assertEqual(self.report()["status"], status)
        bad = observation(6, passed=5)
        del bad["steps"][2]["tester_confirmed"]
        self.save(bad, bad=True)
        self.add(observation(7))
        self.assertEqual(self.report()["status"], "Inconclusive")

    def test_regression_and_repeats(self):
        self.add(observation(1, version="0.7.2", passed=2), observation(2), observation(3),
                 observation(4, app=456), observation(5, app=456), observation(6, app=789, source="synthetic"))
        report = self.report()
        self.assertEqual(report["status"], "Possible regression")
        self.assertEqual(report["comparison"]["previous"], "pass")
        self.assertEqual(report["failure"]["category"], "Graphics")
        self.assertEqual(report["similar_games"], 1)
        self.assertEqual(report["consecutive_failures"], 2)
        self.add(observation(7, app=456, passed=5, version="0.7.4"))
        self.assertEqual(self.report()["similar_games"], 0)

    def test_mismatches_and_downgrade(self):
        for change in (dict(game_build="99"), dict(scenario="Other"), dict(os="26.0"),
                       dict(settings="custom"), dict(version="0.7.3"), dict(version="0.7.3-rc.1")):
            with self.subTest(change=change):
                before = observation(1, passed=2, **dict({"version": "0.7.2"}, **change))
                rows = [store["project"](r, checker) for r in (observation(2), before)]
                summary = runpy.run_path(str(HERE.parent / "compat/summary.py"))["summary"]
                self.assertIsNone(summary("123", rows, rows, checker)["comparison"])

    def test_fingerprint_and_blocked(self):
        finding = fixtures["finding"]
        fp = dict(engines=[finding("Unity", "UnityPlayer.dll")], dependencies=[],
                  graphics=[finding("d3d11", "executable direct import of d3d11.dll")],
                  cpu=dict(architecture=finding("x86_64", "PE machine and format"),
                           requirements={k: finding("unknown", "no conclusive evidence", "unknown")
                                         for k in store["FEATURES"]}))
        self.save(observation(1, fingerprint=fp))
        self.assertEqual(self.report()["fingerprint"]["graphics"], ["d3d11"])
        blocked = observation(2, passed=1, game_build="1002")
        blocked["steps"][0]["status"] = "blocked"
        self.add(blocked)
        result = self.report()
        self.assertEqual(result["status"], "Inconclusive")
        self.assertIsNone(result["fingerprint"])

    def test_corrupt_store(self):
        self.add(observation(1))
        with store["database"](self.db, write=True) as db:
            db.execute("UPDATE lifecycle SET status='pass' WHERE stage='launch'")
        self.cli("summary", "123", bad=True)
        self.db.write_bytes(b"private-sentinel")
        self.cli("summary", "123", bad=True)

    def test_large_library(self):
        with store["database"](self.db, write=True) as db:
            for app in range(1000, 2000):
                for index in (1, 2):
                    record = observation(index, app=app)
                    record["session_id"] = "%032x" % (app * 10 + index)
                    log = "%d@2025-01-01 00:00:00" % (app * 10 + index)
                    step = record["steps"][1]
                    step["log_id"] = step["run"]["log_id"] = log
                    store["insert"](db, store["project"](record, checker))
        self.add(observation(3))
        result = self.report()
        self.assertEqual(result["similar_games"], 1000)
        self.assertLess(len(json.dumps(result)), 2048)
