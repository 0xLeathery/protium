"""Generated recorder inputs and a disposable Steam layout. No client or game."""
# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
import json
from pathlib import Path
import runpy
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
fixtures = runpy.run_path(str(HERE / "test_summary.py"))
store, checker = fixtures["store"], fixtures["checker"]
summary = runpy.run_path(str(HERE.parent / "compat/summary.py"))["summary"]


def failure(index, stage="launch", version="0.7.3-beta.3", **changes):
    record = fixtures["observation"](index, version=version, runtime={"wine": "10.0", "mesa": "25.0"})
    step = record["steps"][1]
    run = step["run"]
    run.update(settings={"env": []}, compat_signals=checker["signals"]("Game requires OpenGL 4.5"))
    step["stage"] = stage
    record["steps"] = fixtures["observation"](index, passed=store["STAGES"].index(stage))["steps"] + [step]
    record.update(changes)
    return record


def layout(root):
    steam = root / "steam"
    apps = steam / "steamapps"
    apps.mkdir(parents=True)
    (steam / "config").mkdir()
    (steam / "config/config.vdf").write_text(
        '"InstallConfigStore" { "Software" { "Valve" { "Steam" { "CompatToolMapping" { '
        '"123" { "name" "proton-macos" } } } } } }')
    (apps / "libraryfolders.vdf").write_text('"libraryfolders" { "0" { "path" "%s" } }' % steam)
    (apps / "appmanifest_123.acf").write_text('"AppState" { "appid" "123" "buildid" "1001" }')
    return steam


class Recommendations(unittest.TestCase):
    cli = fixtures["Summary"].cli
    add = fixtures["Summary"].add
    save = fixtures["Summary"].save
    report = fixtures["Summary"].report

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = self.root / "compatibility.sqlite3"
        self.steam = layout(self.root)
        self.env = dict(HOME=folder.name, TMPDIR=folder.name, STEAMPLAY_HOME=folder.name,
                        STEAM_ROOT=str(self.steam), PROTIUM_NO_UPDATE_CHECK="1", STEAMPLAY_NO_SYSTEM_LOG="1",
                        PROTIUM_APP=str(self.root / "fake.app"))
        self.version = Path(self.env["PROTIUM_APP"], "Contents/Resources/steamplay/VERSION")
        self.version.parent.mkdir(parents=True)
        self.version.write_text("0.7.3-beta.3")

    def test_streak(self):
        self.save(failure(1))
        self.assertEqual(self.save(failure(1))["status"], "duplicate")
        self.assertIsNone(self.report()["recommendation"])
        self.add(failure(2))
        report = self.report()
        rule = report["recommendation"]
        self.assertIsNone(report["suppression_reason"])
        self.assertEqual(rule["rule_id"], "graphics.modern_opengl.v1")
        self.assertEqual(rule["matching_failures"], 2)
        self.assertEqual(rule["execution"], "recommendation_only")
        self.assertEqual(rule["suggested"], "new")
        self.add(failure(3))
        self.assertEqual(self.report()["recommendation"]["matching_failures"], 3)
        self.add(fixtures["observation"](4, passed=5))
        self.assertIsNone(self.report()["recommendation"])

    def test_stages_and_conflicts(self):
        for stage in ("launch", "gameplay", "relaunch"):
            rows = [store["project"](failure(i, stage), checker) for i in (2, 1)]
            def check(history):
                return summary("123", history, history, checker, lambda *_: None)["recommendation"]
            self.assertIsNotNone(check(rows))
            self.assertIsNone(check([rows[0], rows[0]]))
            for key, value in (("game_build", "101"), ("protium_version", "1.0"), ("scenario_id", "different"),
                               ("app_id", "456"), ("source", "synthetic"), ("runtime", {}),
                               ("configuration", {"baseline": "custom"})):
                self.assertIsNone(check([rows[0], dict(rows[1], **{key: value})]), key)
            other = deepcopy(rows[1])
            other["environment"]["os"] = "28.0"
            self.assertIsNone(check([rows[0], other]))
            passed = store["project"](fixtures["observation"](3, passed=5, runtime=rows[0]["runtime"]), checker)
            self.assertIsNone(check(rows + [passed]))
            for key, value in (("empty_env", False), ("end", "ended"), ("end", "hang"), ("signals", []),
                               ("signals", ["Graphics"]), ("signals", ["Graphics", "modern-gl", "Wine"]),
                               ("identity", rows[0]["diagnostics"][stage]["identity"])):
                other = deepcopy(rows[1])
                other["diagnostics"][stage][key] = value
                self.assertIsNone(check([rows[0], other]), key)

    def test_preserve_choices(self):
        self.add(failure(1), failure(2))
        controls = {"env.123": "private-sentinel", "game-settings.json": '{"123":{"opengl":"new"}}',
                    "unconfirmed-choice-123": "", "unconfirmed-config": "", "running/123.json": "stale",
                    "choices.json": '{"123":"native"}', "steam/steamapps/appmanifest_123.acf":
                    '"AppState" { "appid" "123" "buildid" "999" }',
                    "steam/config/config.vdf": (self.steam / "config/config.vdf").read_text().replace(
                        "proton-macos", "macos-native")}
        for file, value in list(controls.items()) + [("game-settings.json", "{"),
                                                     ("game-settings.json", '{"123":{"extra":["KEY=value"]}}'),
                                                     (self.version, "1.0"), ("steam/config/config.vdf", "bad")]:
            with self.subTest(file=file):
                path = self.root / file
                path.parent.mkdir(parents=True, exist_ok=True)
                original = path.read_bytes() if path.exists() else None
                path.write_text(value)
                before = {p: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_ino)
                          for p in self.root.rglob("*") if p.is_file() and p != self.root / "input.json"}
                report = self.report()
                self.assertIsNone(report["recommendation"])
                self.assertTrue(report["suppression_reason"])
                self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_ino)
                                          for p in self.root.rglob("*") if p.is_file()})
                if original is None:
                    path.unlink()
                else:
                    path.write_bytes(original)
        self.assertIsNotNone(self.report()["recommendation"])
        self.env["WINE_USE_EGL"] = "0"
        self.assertIsNone(self.report()["recommendation"])

    def test_old_projection(self):
        legacy = store["project"](failure(1), checker)
        del legacy["diagnostics"]["launch"]["empty_env"]
        with store["database"](self.db, write=True) as db:
            store["insert"](db, legacy)
        self.assertEqual(self.save(failure(1))["status"], "duplicate")
        self.save(failure(1, game_build="999"), bad=True)
        self.add(failure(2))
        self.assertIsNone(self.report()["recommendation"])
        missing = failure(3)
        del missing["steps"][1]["run"]["settings"]
        self.add(missing)
        self.assertIsNone(self.report()["recommendation"])
        self.assertEqual(self.cli("validate")["sessions"], 3)
        self.save(failure(3), bad=True)
        self.add(failure(4, source="synthetic"), failure(5, source="synthetic"))
        self.assertIsNone(self.report()["recommendation"])

    def test_recovered_or_optional(self):
        required = "Game requires OpenGL 4.5"
        for message in ("Optional plugin requires OpenGL 4.5", "Never requires OpenGL 4.5",
                        required + "\nRetry succeeded. Rendering normally.",
                        required + "\nOpenGL initialized successfully", "OpenGL 4.5", "VK_ERROR_DEVICE_LOST"):
            self.assertNotIn("modern-gl", checker["signals"](message))
        self.assertIn("modern-gl", checker["signals"]("OpenGL initialized successfully\n" + required))
