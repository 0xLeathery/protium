"""Test the actual record and compatibility commands with disposable inputs."""
# SPDX-License-Identifier: GPL-3.0-or-later
import copy
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

MACOS = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(MACOS / "compat/check.py"))
HEADER = ":: 2026-12-17 11:22:33: Protium 0.7.2, app 77, fixture\n"
START = ":: app 77: fake.exe (log: fixture)\n"


class Diagnostics(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.env = dict(HOME=folder.name, STEAM_ROOT=str(self.root / "client"),
                        STEAMPLAY_HOME=str(self.root / "state"), TMPDIR=folder.name,
                        PROTIUM_VERSION="0.7.2", STEAMPLAY_NO_SYSTEM_LOG="1",
                        PROTIUM_NO_UPDATE_CHECK="1")
        self.record = dict(source="synthetic", game="77", game_build="1", protium="0.7.2",
                           mac="fixture", os="fixture", settings="default", scenario="menu",
                           steps=[dict(stage="install", status="pass", observed="Installed")])

    def cli(self, *args, enabled=False):
        env = self.env.copy()
        if enabled:
            env["PROTIUM_COMPAT_DIAGNOSTICS"] = "1"
        return subprocess.run([sys.executable, "-IB", str(MACOS / "steamplay"), *args],
                              cwd=self.root, env=env, capture_output=True, text=True)

    def capture(self, body, enabled=True):
        log = self.root / "fixture.log"
        log.write_text(HEADER + body)
        result = self.cli("record", "77", "1795665000", str(log), enabled=enabled)
        self.assertEqual(result.returncode, 0, result.stderr)
        run = json.loads((self.root / "state/results.jsonl").read_text().splitlines()[-1])
        self.assertNotIn("secret-value", json.dumps(run))
        return run

    def attach(self, run):
        record = copy.deepcopy(self.record)
        record["steps"].append(dict(stage="launch", status="auto", log_id=run["log_id"], run=run))
        return record

    def test_recorder_to_trial(self):
        run = self.capture("EA app: login failed\n" + START + "requires OpenGL 4.5 secret-value\nwine: Unhandled exception")
        self.assertEqual(run["compat_signals"], ["Graphics", "modern-gl"])
        run["settings"]["winedebug"] = "secret-value"
        record = self.attach(run)
        path = self.root / "input.json"
        path.write_text(json.dumps([record]))
        before = {f: f.read_bytes() for f in self.root.rglob("*") if f.is_file()}
        result = self.cli("compatibility", str(path), "--trial")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("secret-value", result.stdout)
        output = json.loads(result.stdout)["runs"][0]
        self.assertEqual((output["outcome"], output["stopped"], output["area"]), ("fail", "launch", "Graphics"))
        self.assertEqual(output["trial"], {"applied": {"WINE_USE_EGL": "1"}, "restored": True})
        self.assertEqual(before, {f: f.read_bytes() for f in self.root.rglob("*") if f.is_file()})
        self.assertIn("Graphics", self.cli("compatibility", str(path), "--summary").stdout)
        record["source"] = "observed"
        path.write_text(json.dumps([record]))
        self.assertNotEqual(self.cli("compatibility", str(path), "--trial").returncode, 0)

    def test_recorded_overrides_suppress_trials(self):
        run = self.capture(START + "requires OpenGL 4.5\nwine: Unhandled")
        for settings in (None, {}, {"env": ["WINE_USE_EGL=0"]}, {"env": ["OTHER=secret-value"]}):
            result = CHECK["evaluate"](self.attach(dict(run, settings=settings)))
            self.assertFalse(result["preview"])
            self.assertNotIn("secret-value", json.dumps(result))

    def test_legacy_and_wrong_app(self):
        run = self.capture(START + "FEX: fatal\nwine: Unhandled", enabled=False)
        self.assertNotIn("compat_signals", run)
        self.assertEqual(CHECK["evaluate"](self.attach(run))["area"], "Unknown")
        wrong = self.capture(START.replace("77", "88") + "FEX: fatal")
        self.assertNotIn("compat_signals", wrong)
        ended = self.capture(START + "VK_ERROR_DEVICE_LOST")
        result = CHECK["evaluate"](self.attach(ended))
        self.assertEqual(result["outcome"], "untested")
        self.assertFalse(result["preview"])

    def test_ended_relaunch_is_not_a_pass(self):
        run = self.capture(START + "normal exit")
        record = self.attach(run)
        final = record["steps"].pop()
        final["stage"] = "relaunch"
        for stage in ("launch", "gameplay", "exit"):
            record["steps"].append(dict(stage=stage, status="pass", observed="fixture", tester_confirmed=True))
        record["steps"].append(final)
        result = CHECK["evaluate"](record)
        self.assertEqual(result["stages"][-1]["status"], "untested")
        self.assertEqual(result["outcome"], "untested")

    def test_optional_analyzer_absent(self):
        old = self.root / "steamplay"
        old.write_bytes((MACOS / "steamplay").read_bytes())
        path = self.root / "input.log"
        path.write_text(HEADER + START + "wine: Unhandled")
        subprocess.run([sys.executable, "-IB", str(old), "record", "77", "1795665000", str(path)],
                       cwd=self.root, env=dict(self.env, PROTIUM_COMPAT_DIAGNOSTICS="1"), check=True)
        row = json.loads((self.root / "state/results.jsonl").read_text())
        self.assertEqual(row["end"], "crash")
        self.assertNotIn("compat_signals", row)

    def test_reject_unbound_or_malformed(self):
        run = self.capture(START + "wine: abort() in native code")
        for key, value in [("by", "player"), ("app", 78), ("protium", "other"), ("log_id", "other"),
                           ("end", "other"), ("compat_signals", ["modern-gl"]), ("compat_signals", ["private"])]:
            record = self.attach(run)
            record["steps"][-1]["run"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                CHECK["evaluate"](record)
        record = self.attach(run)
        record["steps"][-1].update(status="pass", observed="ok")
        with self.assertRaises(ValueError):
            CHECK["evaluate"](record)

    def test_classifier(self):
        for text, expected in [("No subscription", "Steam"), ("wine: version mismatch", "Wine"),
                               ("FEXCore: fatal", "FEX"), ("VK_ERROR_DEVICE_LOST", "Graphics"),
                               ("err:module:import_dll Library test.dll (needed by game) not found", "Dependencies"),
                               ("EA app: login failed", "External launcher"),
                               ("FEX: fatal\nmissing depot", "Unknown"), ("missing depot resolved", "Unknown")]:
            self.assertEqual(CHECK["classify"](text), expected)
        run = self.capture(START + "FEX: fatal\nRtlpWaitForCriticalSection wait timed out")
        record = self.attach(run)
        self.assertEqual(CHECK["evaluate"](record)["area"], "FEX")
        record["steps"][-1].update(status="fail", observed="missing depot")
        self.assertEqual(CHECK["evaluate"](record)["area"], "Unknown")

    def test_rollback_on_exception_and_override(self):
        result = dict(source="synthetic", settings="default", preview={"opengl": "new"})
        base = {"KEEP": "value"}
        def export(app, settings):
            return [("WINE_USE_EGL", "1")]
        with self.assertRaises(RuntimeError):
            with CHECK["runtime_trial"](result, base, export) as sandbox:
                self.assertEqual(sandbox["WINE_USE_EGL"], "1")
                raise RuntimeError("simulated failure")
        self.assertEqual(sandbox, base)
        self.assertEqual(base, {"KEEP": "value"})
        for env in ({"WINE_USE_EGL": "0"}, os.environ):
            with self.assertRaises(ValueError), CHECK["runtime_trial"](result, env, export):
                self.fail("entered unsafe trial")
        with self.assertRaises(ValueError), CHECK["runtime_trial"](result, {}, lambda *_: [("OTHER", "1")]):
            self.fail("unexpected export")
