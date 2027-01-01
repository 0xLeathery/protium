"""Launch a disposable native game with a framework link missing from the Steam install.

SPDX-License-Identifier: GPL-3.0-or-later
"""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest


MACOS = Path(__file__).resolve().parents[1]


class NativePrelaunch(unittest.TestCase):
    def test_restore_framework_before_launch(self):
        for verb, logging in (("run", True), ("run", False), ("waitforexitandrun", False)):
            with self.subTest(verb=verb), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp)
                apps = home / "steamapps"
                game = apps / "common" / "Test Game"
                versions = "Game.app/Contents/Frameworks/Kit.framework/Versions"
                (game / versions / "A").mkdir(parents=True)
                (game / versions / "A" / "Kit").write_text("ready")
                (apps / "libraryfolders.vdf").write_text(f'"path" "{home}"\n')
                (apps / "appmanifest_42.acf").write_text(
                    '"AppState" { "installdir" "Test Game" "InstalledDepots" { "7" { "manifest" "9" } } }'
                )
                # One depot file: field 1 names the link, field 7 names its target.
                name = (versions + "/Current").encode()
                entry = bytes([10, len(name)]) + name + b"\x3a\x01A"
                payload = bytes([10, len(entry)]) + entry
                (home / "depotcache").mkdir()
                (home / "depotcache" / "7_9.manifest").write_bytes(
                    struct.pack("<II", 0x71F617D0, len(payload)) + payload
                )
                log = home / "Logs" / "steamplay-tools.log"
                if logging:
                    log.parent.mkdir()
                env = dict(HOME=tmp, STEAM_ROOT=tmp, SteamAppId="42", PROTIUM_PYTHON=sys.executable,
                           STEAMPLAY=str(MACOS / "steamplay"), STEAMPLAY_TOOL_LOG=str(log))
                result = subprocess.run(
                    [MACOS / "steamplay-tools/macos-native/run", verb, "/bin/sh", "-c",
                     'test "$SteamAppId" = 42 && cat "$1"', "game", versions + "/Current/Kit"],
                    env=env, cwd=game, capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "ready")
                self.assertEqual(result.stderr, "")
                if logging:
                    self.assertIn("42: 1 link(s) made", log.read_text())
