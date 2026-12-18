"""Exercise launch analysis without opening installed games or user settings."""
# SPDX-License-Identifier: GPL-3.0-or-later
import copy
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest import mock

MACOS = Path(__file__).resolve().parents[1]
analyze = runpy.run_path(str(MACOS / "compat/check.py"))["launch_insights"]


def launch(app, serial, **overrides):
    row = dict(app=app, by="run", end="crash", seconds=11, protium="0.7.2",
               log_id="%d@2026-12-17 11:22:33" % serial, loaded=["d3d11", "dotnet"],
               settings={"env": ["SECRET=private"]}, compat_signals=["Graphics"])
    row.update(overrides)
    return row


class LaunchIntelligence(unittest.TestCase):
    def test_unique_repeats_and_shared_evidence(self):
        first, second = launch(1, 1), launch(1, 2)
        histories = {1: [first, second, second], 2: [launch(2, 3)],
                     3: [launch(3, 4, settings={"env": []})],
                     4: [launch(4, 5, loaded=["vulkan"])]}
        original = copy.deepcopy(histories)
        result = analyze(histories, "0.7.2")
        self.assertIn("2 recorded sessions", result[1]["message"])
        self.assertIn("across 2 games", result[2]["message"])
        self.assertNotIn("across", result[3]["message"])
        self.assertNotIn("across", result[4]["message"])
        self.assertEqual(result[1]["modules"], ["D3D11", ".NET"])
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertNotIn("2026", json.dumps(result))
        self.assertEqual(histories, original)

    def test_stale_malformed_or_superseded(self):
        earlier = launch(1, 1)
        for last in (launch(1, 2, end="ended"), launch(1, 2, protium="old"),
                     launch(1, 2, log_id=None), launch(1, 2, loaded="d3d11"),
                     launch(2, 2), launch(1, 2, compat_signals=["untrusted"]),
                     {"by": "user", "verdict": "works"}, None):
            self.assertEqual(analyze({1: [earlier, last]}, "0.7.2"), {})
            current = analyze({1: [earlier, last, launch(1, 3)]}, "0.7.2")
            self.assertNotIn("recorded sessions", current[1]["message"])
        self.assertEqual(analyze({1: [earlier]}, None), {})

    def test_uncertainty_and_preflight(self):
        rows = {1: [launch(1, 1, compat_signals=["Graphics", "FEX"])],
                2: [launch(2, 2, end="hang")], 3: [launch(3, 3, compat_signals=[])],
                4: [launch(4, 4, end="ended", compat_preflight=True, compat_signals=["Wine"], loaded=[])]}
        result = analyze(rows, "0.7.2")
        for app in (1, 2, 3):
            self.assertEqual(result[app]["area"], "Unknown")
            self.assertNotIn("across", result[app]["message"])
        self.assertIn("long wait", result[2]["message"])
        self.assertEqual(result[4]["area"], "Wine")
        self.assertIn("before the game", result[4]["message"])

    def test_recorder_through_app_state(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {
                "HOME": folder, "STEAM_ROOT": folder, "STEAMPLAY_HOME": folder,
                "STEAMPLAY_NO_SYSTEM_LOG": "1", "STEAMPLAY_FAKE_STEAM": "1",
                "PROTIUM_NO_UPDATE_CHECK": "1", "PROTIUM_VERSION": "0.7.2",
                "PROTIUM_COMPAT_DIAGNOSTICS": "1"}, clear=True):
            loader = importlib.machinery.SourceFileLoader("synthetic_launcher", str(MACOS / "steamplay"))
            sp = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
            loader.exec_module(sp)
            log = Path(folder) / "example.log"
            log.write_text(':: 2026-12-17 11:22:33: Protium 0.7.2, app 10, fixture\n'
                           ':: app 10: game (log: fixture)\n'
                           r'Loaded "C:\\game\\d3d11.dll" at 1' '\nDXMT: device creation failed\nwine: Unhandled\n')
            sp.cmd_record(10, 1795665000, str(log))
            log.unlink()  # Window refresh must not depend on rereading the log.
            mapping = {10: sp.PROTON}
            running = []
            sp.steam_ready = lambda: None
            sp.installed_apps = lambda: [(10, "Test", folder, [])]
            sp.app_cache = lambda: {}
            sp.current_mapping = lambda: mapping
            sp.running_games = lambda: running
            sp.protium_version = lambda: "0.7.2"
            sp.cached_newer_release = lambda: None
            def snapshot():
                return {p.name: p.read_bytes() for p in Path(folder).iterdir() if p.is_file()}
            original = snapshot()
            game = sp.window_state()["games"][0]
            self.assertEqual(game["launch_diagnostic"]["area"], "Graphics")
            self.assertEqual(game["launch_diagnostic"]["modules"], ["D3D11"])
            running.append({"app": 10, "log": "", "start": 0})
            self.assertNotIn("launch_diagnostic", sp.window_state()["games"][0])
            running.clear()
            mapping[10] = sp.NATIVE
            self.assertNotIn("launch_diagnostic", sp.window_state()["games"][0])
            self.assertEqual(snapshot(), original)
