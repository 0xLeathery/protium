# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic policy, CLI and Steam wrapper tests. Never run Wine or show a dialog."""
import fcntl
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

MAC = Path(__file__).resolve().parents[1]
CONTROLS = MAC / "compat/shader_controls.py"
policy = runpy.run_path(str(CONTROLS))
launch = policy["launch"]
pending = policy["checked"](dict(state="pending", pending=3, completed=1))
done = policy["checked"](dict(state="complete", pending=0, completed=4))


class Decisions(unittest.TestCase):
    def scenario(self, pref, results, actions, answers=(), on_ac=False):
        commands = mock.Mock(side_effect=results)
        ask = mock.Mock(side_effect=answers)
        with mock.patch.dict(launch.__globals__, ask=ask, external_power=lambda: on_ac):
            result = launch(5283790, pref, commands)
        self.assertEqual(commands.call_args_list, [mock.call(a) for a in actions])
        self.assertEqual(ask.call_count, len(answers))
        return result

    def test_precedence_and_no_pending(self):
        resolve = policy["choices"]
        self.assertEqual(resolve({}, 1)["launch"], "ask")
        self.assertFalse(resolve({}, 1)["automatic"])
        data = {"global": ["on", "wait"], "1": ["off", "play"]}
        self.assertEqual(resolve(data, 1)["launch"], "play")
        self.assertFalse(resolve(data, 1)["automatic"])
        self.assertTrue(resolve(data, 2)["automatic"])
        self.assertEqual(resolve(data, 2)["launch"], "wait")
        for status in (done, policy["unavailable"]()):
            self.scenario("ask", [status], ["status"])
        self.scenario("play", [pending, pending], ["status", "pause"])

    def test_manual_wait_and_saved_battery_choice(self):
        for pref in ("wait", "ask"):
            self.scenario(pref, [pending, done], ["status", "manual"], ["Wait for Preparation"])
            for choice in ("Play Now", None, "timeout"):
                self.scenario(pref, [pending, pending], ["status", "pause"], [choice])
        self.scenario("wait", [pending, done], ["status", "manual"], on_ac=True)

    def test_resume_play_now_and_stale_inputs(self):
        paused = dict(pending, state="paused", resume_required=True)
        self.scenario("wait", [pending, paused, done], ["status", "manual", "resume"], ["Resume"], True)
        self.scenario("wait", [pending, paused, paused, pending], ["status", "manual", "auto", "pause"],
                      ["timeout", "Play Now"], True)
        self.scenario("wait", [pending, pending, pending], ["status", "manual", "pause"], [None], True)
        self.scenario("wait", [pending, policy["unavailable"]()], ["status", "manual"], on_ac=True)

    def test_only_stalled_work_times_out(self):
        with mock.patch.object(policy["time"], "monotonic", side_effect=[0, 61]):
            self.scenario("wait", [pending, pending, pending], ["status", "manual", "pause"], ["timeout"], True)
        with mock.patch.object(policy["time"], "monotonic", side_effect=[0, 61, 61, 122, 122]):
            self.scenario("wait", [pending, dict(pending, completed=2), dict(pending, completed=3), done],
                          ["status", "manual", "auto", "auto"], ["timeout", "timeout"], True)

    def test_advance_while_play_now_is_available(self):
        commands = mock.Mock(side_effect=[pending, pending, done])
        dialog = mock.MagicMock()
        dialog.poll.return_value = None
        with mock.patch.dict(launch.__globals__, external_power=lambda: True), \
                mock.patch.object(subprocess, "Popen") as popup:
            popup.return_value.__enter__.return_value = dialog
            self.assertIn("finished", launch(123, "wait", commands))
            dialog.kill.assert_called_once()
        self.assertEqual(commands.call_args_list, [mock.call("status"), mock.call("manual"), mock.call("auto")])

    def test_worker_failure_and_invalid_status(self):
        with mock.patch.object(Path, "is_file", return_value=True), \
                mock.patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("worker", 3)):
            self.assertEqual(policy["request"](1, "game", "status")["pending"], 0)
        for job in (dict(done, pending=1), dict(pending, pending=True), dict(pending, resume_required="no")):
            with self.assertRaises(ValueError):
                policy["checked"](job)


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.home = root / "state"
        self.home.mkdir()
        self.steam = root / "steam"
        self.env = dict(os.environ, STEAMPLAY_HOME=str(self.home), STEAM_ROOT=str(self.steam),
                        HOME=str(root), PROTIUM_NO_UPDATE_CHECK="1", STEAMPLAY_NO_SYSTEM_LOG="1")
        apps = self.steam / "steamapps"
        (apps / "common/Game").mkdir(parents=True)
        (apps / "libraryfolders.vdf").write_text(f'"path" "{self.steam}"\n')
        (apps / "appmanifest_123.acf").write_text('"AppState"\n{\n"installdir" "Game"\n}\n')
        self.tool = root / "steamplay"
        shutil.copy(MAC / "steamplay", self.tool)
        (root / "compat").mkdir()
        shutil.copy(CONTROLS, root / "compat")
        self.calls = root / "calls"
        (root / "shader_worker.py").write_text("""
from pathlib import Path
SUPPORTED_APPS = (123,)
def inventory(app, install):
    return dict(state="pending", pending=1, completed=0)
def command(app, install, action):
    assert app == 123 and Path(install).name == 'Game'
    with Path(__file__).with_name("calls").open('a') as out:
        print(action, file=out)
    return inventory(app, install)
""")
        self.file = self.home / "shader-settings.json"

    def cli(self, *args, expected=0):
        run = subprocess.run([sys.executable, "-IB", str(self.tool), "shaders", "123", *args],
                             env=self.env, capture_output=True, text=True, timeout=8)
        self.assertEqual(run.returncode, expected, run.stderr)
        return run.stdout

    def test_manual_and_saved_play(self):
        self.cli("save", "on", "wait", "off", "play")
        original = self.file.read_bytes()
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.cli("manual")
        self.cli("auto")
        self.assertIn("Playing now", self.cli("launch"))
        self.assertEqual(self.calls.read_text().splitlines(), ["manual", "status", "status", "pause"])
        self.assertEqual(self.file.read_bytes(), original)
        self.cli("save", "on", "wait", "inherit", "inherit")
        self.assertEqual(json.loads(self.file.read_text()), {"global": ["on", "wait"]})

    def test_duplicate_waiter_and_broken_settings(self):
        with (self.home / "shader-launch-123.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.cli("launch").strip(), "launch-already-pending")
        self.file.write_text("broken")
        self.cli("save", "on", "wait", "off", "play", expected=1)
        self.assertEqual(self.file.read_text(), "broken")
        self.assertFalse(self.calls.exists())

    def test_status_does_not_start_work(self):
        local = runpy.run_path(str(self.tool.parent / "compat/shader_controls.py"))
        host = dict(HOME_DIR=str(self.home), private_file=open,
                    app_state=lambda app: (str(self.steam), [("installdir", "Game")]))
        games = [dict(app=123, runs_as="windows"), dict(app=2, runs_as="mac")]
        local["annotate"](host, games)
        self.assertEqual(games[0]["shaders"]["pending"], 1)
        self.assertNotIn("shaders", games[1])
        self.assertFalse(self.calls.exists())

    def test_wrapper_uses_only_packaged_apps_and_falls_back(self):
        # Reuse the preflight lab. The script ends before Wine is invoked.
        import test_prelaunch_recovery
        lab = test_prelaunch_recovery.Prelaunch()
        lab.setUp()
        self.addCleanup(lab.doCleanups)
        lab.override.write_text("# default\n")
        lab.manifest.write_text('"AppState"\n{\n"installdir" "Game"\n}\n')
        bundle = lab.script.parent
        (bundle / "compat").mkdir()
        shutil.copy(CONTROLS, bundle / "compat")
        worker = bundle / "shader_worker.py"
        shutil.copy(self.tool.parent / "shader_worker.py", worker)
        (lab.lab / "state/shader-settings.json").write_text('{"global":["off","play"]}')
        index = bundle / "shader-apps.txt"
        index.write_text("1234\n")
        lab.launch(0)
        self.assertFalse((bundle / "calls").exists())
        index.write_text("123\n")
        self.assertIn("Playing now", lab.launch(0))
        self.assertEqual((bundle / "calls").read_text().splitlines(), ["status", "pause"])
        worker.write_text("raise RuntimeError()\n")
        self.assertIn("unavailable", lab.launch(0))
        self.assertFalse(lab.dialogs.exists())
