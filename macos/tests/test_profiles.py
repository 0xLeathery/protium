"""Local storage experiments on temporary, generated observations only."""
# SPDX-License-Identifier: GPL-3.0-or-later
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
CLI = HERE.parent / "steamplay"
STORE = runpy.run_path(str(HERE.parent / "compat/profiles.py"))
CHECK = runpy.run_path(str(HERE.parent / "compat/check.py"))


def sample(i=1):
    record = json.loads((HERE / "profile-sample.json").read_text())
    record["session_id"] = "%032x" % i
    step = record["steps"][1]
    step["log_id"] = step["run"]["log_id"] = "%d@2025-01-01 00:00:00" % i
    return record


def finding(value, evidence, confidence="high"):
    return dict(value=value, evidence=evidence, confidence=confidence)


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "compatibility.sqlite3"
        self.env = dict(HOME=tmp.name, TMPDIR=tmp.name, STEAMPLAY_HOME=tmp.name, STEAM_ROOT=str(self.root / "fake"),
                        STEAMPLAY_NO_SYSTEM_LOG="1", PROTIUM_NO_UPDATE_CHECK="1")
        self.files = [self.root / name for name in ("settings.json", "game-settings.json", "results.jsonl", "env.123")]
        for file in self.files:
            file.write_bytes(b"preserve me")
        self.before = self.snapshot()

    def snapshot(self):
        return [(f.read_bytes(), f.stat().st_ino, f.stat().st_mtime_ns) for f in self.files]

    def tearDown(self):
        self.assertEqual(self.before, self.snapshot())

    def cli(self, *args, bad=False):
        p = subprocess.run([sys.executable, "-IB", str(CLI), "compatibility", *args],
                           cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertEqual(p.returncode == 0, not bad, p.stderr + p.stdout)
        if bad:
            self.assertIn("error", json.loads(p.stderr))
            self.assertFalse(p.stdout)
        else:
            return json.loads(p.stdout)

    def save(self, record, bad=False):
        path = self.root / "input.json"
        path.write_text(json.dumps(record))
        return self.cli("import", str(path), bad=bad)

    def test_profile_restart_and_privacy(self):
        record = sample()
        record.update(processor="Apple M3", mac="Mac15,2", runtime={"wine": "10.0"},
                      configuration={"overlay": "off"}, settings="custom")
        record["steps"][0]["observed"] = "do-not-store"
        record["steps"][1]["run"]["settings"] = {"env": ["TEST=do-not-store"]}
        record["fingerprint"] = dict(
            engines=[finding("Unity", "UnityPlayer.dll", "medium")],
            graphics=[finding("d3d11", "executable direct import of d3d11.dll"),
                      finding("vulkan", "executable delayed import of vulkan-1.dll", "medium")],
            dependencies=[finding(".NET", "PE CLR directory")],
            cpu=dict(architecture=finding("x86_64", "PE machine and format"),
                     requirements={k: finding("unknown", "no conclusive evidence", "unknown")
                                   for k in STORE["FEATURES"]}))
        self.assertEqual(self.save(record)["status"], "stored")
        before = self.db.read_bytes()
        p = self.cli("profile", "123", "--json")["synthetic"][0]
        self.assertEqual(p["schema_version"], 1)
        self.assertEqual(p["configuration"]["overlay"], "off")
        self.assertEqual(p["fingerprint"]["engines"][0]["value"], "Unity")
        self.assertEqual(p["failure"]["category"], "Graphics")
        self.assertEqual(p["lifecycle"]["gameplay"], "untested")
        self.assertEqual(self.cli("evidence", "123")["synthetic"][0]["diagnostics"], p["diagnostics"])
        self.assertNotIn(b"do-not-store", before)
        self.assertEqual(self.db.read_bytes(), before)

    def test_recorder_projection(self):
        lab = self.root / "recorder"
        lab.mkdir()
        log = lab / "synthetic.log"
        log.write_text(":: 2025-01-01 00:00:00: Protium 0.7.3-beta.3, app 123, fixture\n"
                       ":: app 123: game (log: fixture)\nDXMT: device creation failed\nwine: Unhandled\n")
        env = dict(self.env, STEAMPLAY_HOME=str(lab), PROTIUM_COMPAT_DIAGNOSTICS="1")
        subprocess.run([sys.executable, "-IB", str(CLI), "record", "123", "1735689600", str(log)],
                       env=env, cwd=lab, check=True, capture_output=True)
        row = json.loads((lab / "results.jsonl").read_text())
        item = sample()
        item["steps"][1].update(log_id=row["log_id"], run=row)
        log.unlink()
        self.save(item)
        detail = self.cli("evidence", "123")["synthetic"][0]
        self.assertEqual(detail["diagnostics"]["launch"]["signals"], ["Graphics"])
        self.assertEqual(detail["failure"]["category"], "Graphics")

    def test_build_history_and_separate_sources(self):
        newer = sample(2)
        newer.update(game_build="1002", observed_at="2025-02-01T00:00:00Z", protium="0.8.0")
        newer["steps"][1]["run"]["protium"] = "0.8.0"
        self.save(newer)
        self.save(sample())
        self.save(dict(sample(), source="observed", verification="reproduced"))
        history = self.cli("history", "123")
        self.assertEqual([p["game_build"] for p in history["synthetic"]], ["1002", "1001"])
        self.assertEqual(history["observed"][0]["verification"], "reproduced")
        self.assertEqual(self.cli("profile", "123")["synthetic"], history["synthetic"][:1])
        self.assertEqual(self.cli("profile", "456")["observed"], [])

    def test_duplicate_and_conflict(self):
        self.save(sample())
        self.assertEqual(self.save(sample())["status"], "duplicate")
        self.save(dict(sample(), game_build="2000"), bad=True)
        self.save(dict(sample(), session_id="f" * 32), bad=True)
        self.assertEqual(self.cli("validate")["sessions"], 1)

    def test_invalid_associations(self):
        for key, value in (("app", 456), ("game_build", "999"), ("protium", "0.7.2"),
                           ("session_id", "f" * 32), ("log_id", "9@2024-01-01 00:00:00")):
            item = sample()
            item["steps"][1]["run"][key] = value
            self.save(item, bad=True)
        for change in (dict(schema_version=2), dict(verification="observed"), dict(fingerprint={}),
                       dict(observed_at="9999-01-01T00:00:00Z"), dict(runtime={"custom": "value"})):
            self.save(dict(sample(), **change), bad=True)
        self.assertFalse(self.db.exists())

    def test_no_automatic_gameplay_pass(self):
        item = sample()
        item["steps"][1]["run"]["end"] = "ended"
        self.save(item)
        self.assertEqual(self.cli("profile", "123")["synthetic"][0]["lifecycle"]["launch"], "untested")
        item["steps"][1].update(status="pass", observed="entered menu")
        item["steps"].append(dict(stage="gameplay", status="pass", observed="scene"))
        with self.assertRaises(ValueError):
            STORE["project"](item, CHECK)

    def test_concurrent_writers(self):
        def store(i):
            profile = STORE["project"](sample(i), CHECK)
            with STORE["database"](self.db, write=True) as db:
                return STORE["insert"](db, profile)
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(store, [1, 1, 2, 2, 3, 4, 5, 6]))
        self.assertEqual(results.count("stored"), 6)
        self.assertEqual(results.count("duplicate"), 2)
        self.assertEqual(self.cli("validate", "--json")["sessions"], 6)

    def test_rollback_and_upgrade(self):
        self.save(sample())
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("DROP INDEX history")
            db.execute("PRAGMA user_version=1")
        with self.assertRaises(RuntimeError):
            with STORE["database"](self.db, write=True) as db:
                STORE["insert"](db, STORE["project"](sample(2), CHECK))
                raise RuntimeError("interrupted")
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (1,))
            self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone(), (1,))
        self.save(sample(2))
        self.assertEqual(self.cli("validate"), dict(valid=True, sessions=2, schema_version=1, database_version=2))

    def test_corruption_and_future_schema(self):
        self.save(sample())
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("UPDATE lifecycle SET status='pass' WHERE stage='gameplay'")
            db.commit()
        self.cli("validate", bad=True)
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("PRAGMA user_version=99")
        before = self.db.read_bytes()
        self.save(sample(2), bad=True)
        self.assertEqual(self.db.read_bytes(), before)

    def test_sqlite_unavailable(self):
        script = """import runpy, sys
sys.modules["sqlite3"] = None
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
        for args, ok in ((["compatibility", "validate"], False), (["version"], True)):
            proc = subprocess.run([sys.executable, "-IB", "-c", script, str(CLI), *args],
                                  env=self.env, cwd=self.root, text=True, capture_output=True)
            self.assertEqual(proc.returncode == 0, ok, proc.stderr)
            if not ok:
                self.assertIn("SQLite", json.loads(proc.stderr)["error"])
        self.assertFalse(self.db.exists())

    def test_storage_is_optional(self):
        self.cli("validate", bad=True)
        self.assertFalse(self.db.exists())
        self.db.mkdir()
        self.save(sample(), bad=True)
        result = self.cli(str(HERE / "compatibility-sample.json"))
        self.assertTrue(result["runs"])
        self.assertFalse(list(self.db.iterdir()))
