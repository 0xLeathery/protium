# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise a disposable launcher up to the runtime decision. Never run Wine."""
from pathlib import Path
import json
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

MACOS = Path(__file__).resolve().parent.parent
SCRIPT = (MACOS / "steamplay-run.sh").read_text()
signals = runpy.run_path(str(MACOS / "compat/check.py"))["preflight_signals"]


class Prelaunch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lab = d = Path(tmp.name).resolve()
        app = d / "Protium.app/Contents"
        self.script = app / "Resources/steamplay/steamplay-run.sh"
        self.runtime = app / "SharedSupport/runtime"
        self.prefix = d / "compat/pfx"
        self.settings = d / "state/game-settings.json"
        self.override = d / "state/env.123"
        self.manifest = d / "lib/steamapps/appmanifest_123.acf"
        self.dialogs = d / "dialogs"
        self.choice = d / "choice"
        for directory in ("home", "state", "bin", "steam/Steam.AppBundle/Steam/Contents/MacOS",
                          "steam/steamapps", "lib/steamapps/common/Game", self.script.parent, self.runtime / "bin"):
            (d / directory).mkdir(parents=True)
        (d / "steam/Steam.AppBundle/Steam/Contents/MacOS/steamclient.dylib").touch()
        (d / "steam/steamapps/libraryfolders.vdf").write_text('"path" "%s/lib"\n' % d)
        self.manifest.write_text('"installdir" "Game"\n')
        (d / "lib/steamapps/common/Game/game.exe").touch()
        self.settings.write_text('{"123":{"debuglog":"once","overlay":"off"},"456":{"hud":"on"}}')
        self.override.write_text('WINE_INSTALL="$LAB/unavailable"\n')
        self.env = dict(HOME=str(d / "home"), TMPDIR=str(d), LAB=str(d), STEAM_ROOT=str(d / "steam"),
                        STEAMPLAY_HOME=str(d / "state"), STEAM_COMPAT_DATA_PATH=str(d / "compat"),
                        PATH=str(d / "bin") + ":/usr/bin:/bin:/usr/sbin", GAME_EXE="game.exe",
                        PROTIUM_PYTHON=sys.executable, PROTIUM_PREFLIGHT_RECOVERY="1",
                        STEAMPLAY_FAKE_STEAM="1", STEAMPLAY_NO_SYSTEM_LOG="1", PROTIUM_NO_UPDATE_CHECK="1")
        shutil.copy(MACOS / "steamplay", self.script.parent)
        self.assertEqual(SCRIPT.count("/usr/bin/osascript"), 1)
        source = SCRIPT.replace("/usr/bin/osascript", '"$LAB/bin/dialog"')
        self.assertIn("\nmono_support=", source)
        self.script.write_text(source.split("\nmono_support=", 1)[0] + '''
printf '%s\\n' "$WINE_INSTALL" "$PROTIUM_OVERLAY" "${WINEDEBUG:-none}" > "$LAB/choice"
exit 0
''')
        target = "lib/wine/aarch64-unix/wine.app/Contents/MacOS/wine"
        self.stub(self.runtime / target, "exit 99")
        self.link = self.runtime / "bin/wine"
        self.link.symlink_to("../" + target)
        if sys.platform.startswith("linux"):
            self.stub(d / "bin/stat", 'exec /usr/bin/stat -c %i "$3"')
        self.stub(d / "bin/pgrep", '''
echo check >> "$LAB/checks"
case "$STEAM" in
    absent) exit 1 ;;
    later) [ -f "$LAB/dialogs" ] ;;
    *) exit 0 ;;
esac''')
        self.stub(d / "bin/dialog", '''
cat >/dev/null
echo "$2" >> "$LAB/dialogs"
case "$ANSWER" in
    yes) echo "$2" ;;
    race) mkdir "$LAB/compat/pfx"; echo "$2" ;;
    replace) mv "$LAB/Protium.app" "$LAB/moved.app"; echo "$2" ;;
    error) echo "$2"; exit 1 ;;
    *) echo Cancel ;;
esac''')

    def stub(self, path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)

    def launch(self, expected=1, **env):
        def snapshot():
            return [(f.read_bytes(), f.stat().st_ino, f.stat().st_mtime_ns) for f in (self.settings, self.override)]

        before = snapshot()
        proc = subprocess.run(["/bin/bash", str(self.script), "123"], cwd=self.lab,
                              env=dict(self.env, **env), capture_output=True, text=True)
        log = (self.lab / "compat/steamplay-run.log").read_text()
        self.assertEqual(proc.returncode, expected, proc.stderr + log)
        self.assertEqual(snapshot(), before)
        return log

    def test_invalid_settings_stop_both_launch_modes(self):
        self.override.write_text("# use default\n")
        for mode in ("0", "1"):
            for raw in ('{', '[]', '{"123":null}', '{"123":{"hud":"maybe"}}',
                        '{"123":{"overlay":"off","extra":"WINE_INSTALL=/missing"}}',
                        '{"123":{"extra":["A=1","WINE_INSTALL"]}}',
                        '{"123":{"extra":["A=1",7]}}', '{"123":{"extra":["A=\\u0000"]}}'):
                with self.subTest(mode=mode, raw=raw):
                    self.settings.write_text(raw)
                    log = self.launch(PROTIUM_PREFLIGHT_RECOVERY=mode, ANSWER="yes")
                    self.assertIn("preflight failed (Settings)", log)
                    self.assertFalse(self.prefix.exists())
                    self.assertFalse(self.dialogs.exists())
                    self.assertFalse(self.choice.exists())

    def test_valid_launch_preserves_other_games_and_consumes_log_once(self):
        self.override.write_text("# use default\n")
        saved = {"123": {"debuglog": "once", "overlay": "off"}, "456": {"extra": "invalid"}}
        self.settings.write_text(json.dumps(saved))
        self.launch(0)
        self.assertEqual(self.choice.read_text().splitlines()[2], "none")
        for expected in ("+loaddll,+msgbox,+seh,+process", "none"):
            subprocess.run(["/bin/bash", str(self.script), "123"], cwd=self.lab,
                           env=dict(self.env, PROTIUM_PREFLIGHT_RECOVERY="0"), check=True)
            self.assertEqual(self.choice.read_text().splitlines()[2], expected)
        del saved["123"]["debuglog"]
        self.assertEqual(json.loads(self.settings.read_text()), saved)

    def test_persistent_debug_survives_recovery_and_relaunch_until_disabled(self):
        def game(app, *args):
            return subprocess.run([sys.executable, '-B', str(MACOS / 'steamplay'), 'game', app, *args],
                                  env=self.env, capture_output=True, text=True)

        result = game('123', 'set', 'debuglog', 'always')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('WINEDEBUG', game('456', '--env').stdout)
        self.launch(0, ANSWER='yes')
        self.assertEqual(self.choice.read_text().splitlines()[2], '+loaddll,+msgbox,+seh,+process')
        self.override.write_text('# use default\n')
        for _ in range(2):
            self.launch(0, PROTIUM_PREFLIGHT_RECOVERY='0')
            self.assertEqual(self.choice.read_text().splitlines()[2], '+loaddll,+msgbox,+seh,+process')
        game('123', 'set', 'debuglog', 'default').check_returncode()
        self.launch(0, PROTIUM_PREFLIGHT_RECOVERY='0')
        self.assertEqual(self.choice.read_text().splitlines()[2], 'none')
        self.assertEqual(json.loads(self.settings.read_text()), {'123': {'overlay': 'off'}, '456': {'hud': 'on'}})

    def test_missing_settings_are_valid_for_both_modes(self):
        self.settings.unlink()
        for mode in ("--env", "--peek-env"):
            subprocess.run([sys.executable, "-B", str(MACOS / "steamplay"), "game", "123", mode],
                           env=self.env, capture_output=True, check=True)
            self.assertFalse(self.settings.exists())

    def test_no_opt_in(self):
        self.settings.write_text('{}')
        self.assertEqual(signals(self.launch(PROTIUM_PREFLIGHT_RECOVERY="0", ANSWER="yes")), ["Wine"])
        self.assertFalse(self.dialogs.exists())

    def test_ordinary_failure_leaves_a_fresh_retry_for_approved_recovery(self):
        self.settings.write_text('{"123":{"overlay":"off"}}')
        self.assertEqual(signals(self.launch(PROTIUM_PREFLIGHT_RECOVERY="0")), ["Wine"])
        self.assertFalse(self.prefix.exists())
        self.assertFalse(self.dialogs.exists())
        self.launch(ANSWER="cancel")
        self.assertFalse(self.prefix.exists())
        self.launch(0, ANSWER="yes")
        self.assertTrue(self.prefix.is_dir())
        self.assertEqual(self.choice.read_text().splitlines()[0], str(self.runtime))
        self.assertEqual(self.dialogs.read_text().splitlines(), ["Use Bundled Wine Once"] * 2)

    def test_cancel_and_failed_dialog(self):
        for answer in ("cancel", "error"):
            self.assertIn("preflight failed (Wine)", self.launch(ANSWER=answer))
            self.assertFalse(self.prefix.exists())
            self.assertFalse(self.choice.exists())

    def test_one_launch_only(self):
        self.launch(0, ANSWER="yes")
        self.assertEqual(self.choice.read_text().splitlines(), [str(self.runtime), "0", "none"])
        self.assertEqual(self.dialogs.read_text().splitlines(), ["Use Bundled Wine Once"])
        self.prefix.rmdir()
        self.choice.unlink()
        self.launch(ANSWER="cancel")
        self.assertFalse(self.choice.exists())
        self.assertEqual(len(self.dialogs.read_text().splitlines()), 2)

    def test_existing_prefix_or_link(self):
        self.prefix.mkdir(parents=True)
        self.launch(ANSWER="yes")
        self.prefix.rmdir()
        self.prefix.symlink_to("missing")
        self.launch(ANSWER="yes")
        self.assertTrue(self.prefix.is_symlink())
        self.assertFalse(self.dialogs.exists())

    def test_prefix_appears_or_runtime_disappears(self):
        self.assertIn("changed during approval", self.launch(ANSWER="race"))
        self.prefix.rmdir()
        self.assertIn("changed during approval", self.launch(ANSWER="replace"))
        self.assertFalse(self.choice.exists())

    def test_invalid_settings_or_redirect(self):
        self.settings.write_text("{")
        self.assertIn("preflight failed (Settings)", self.launch(ANSWER="yes"))
        self.settings.write_text("{}")
        self.link.unlink()
        self.link.symlink_to("/bin/sh")
        self.launch(ANSWER="yes")
        self.assertFalse(self.dialogs.exists())

    def test_steam_recheck_only_after_consent(self):
        self.override.write_text("# use default\n")
        self.launch(STEAM="later", ANSWER="cancel")
        self.assertEqual(len((self.lab / "checks").read_text().splitlines()), 1)
        self.dialogs.unlink()
        self.launch(0, STEAM="later", ANSWER="yes")
        self.assertEqual(self.dialogs.read_text().splitlines(), ["Check Steam Once"])
        self.assertEqual(len((self.lab / "checks").read_text().splitlines()), 3)
        self.assertEqual(signals(self.launch(STEAM="absent", ANSWER="yes")), ["Steam"])
        self.assertEqual(len((self.lab / "checks").read_text().splitlines()), 5)

    def test_unreadable_settings_reach_the_offline_reader(self):
        self.settings.unlink()
        self.settings.mkdir()  # Opening a directory as a settings file fails even as root.
        (self.script.parent / "VERSION").write_text("0.7.2")
        for mode in ("0", "1"):
            result = subprocess.run(["/bin/bash", str(self.script), "123"], cwd=self.lab,
                                    env=dict(self.env, PROTIUM_PREFLIGHT_RECOVERY=mode))
            self.assertEqual(result.returncode, 1)
            self.assertFalse(self.dialogs.exists())
            self.assertFalse(self.prefix.exists())
            log = self.lab / "compat/steamplay-run.log"
            report = subprocess.run([sys.executable, "-B", str(MACOS / "steamplay"), "compatibility",
                                     "--preflight", "123", str(log)], env=self.env, capture_output=True,
                                    text=True, check=True)
            self.assertEqual(json.loads(report.stdout)["compat_signals"], ["Settings"])

    def test_missing_manifest(self):
        self.manifest.unlink()
        self.assertEqual(signals(self.launch(ANSWER="yes")), ["Steam"])
        self.assertFalse(self.dialogs.exists())

    @unittest.skipUnless(sys.platform == "darwin", "requires AppleScript compiler")
    def test_prompt_compiles_without_displaying(self):
        prompt = SCRIPT.split("<<'APPLESCRIPT'\n", 1)[1].split("\nAPPLESCRIPT", 1)[0]
        subprocess.run(["/usr/bin/osacompile", "-o", str(self.lab / "approval.scpt"), "-"],
                       env=self.env, input=prompt, text=True, check=True)
