#!/usr/bin/env python3
"""Unit tests for the parts of macos/steamplay that work on text and numbers alone: Steam's VDF
files as it reads and writes them, version numbers, what a game's runs say, the judgement of
"discover", the guard's warnings, and the clean-up of a game's Wine session (with stand-ins for
wine). Nothing here touches Steam, its folder or the network.

    /usr/bin/python3 -B -m unittest macos/tests/test_steamplay.py

Copyright (C) 2026 Ethan Hurst. GPL-3.0-or-later, see LICENSE.protium.
"""
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import select
import plistlib
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TEMP = tempfile.mkdtemp(prefix="steamplay-test-")
# the script reads these once, as it is loaded
os.environ.update({"STEAMPLAY_HOME": os.path.join(TEMP, "home"), "STEAM_ROOT": os.path.join(TEMP, "steam"),
                   "STEAMPLAY_GUARD_LOG": os.path.join(TEMP, "logs", "guard.log"),
                   "STEAMPLAY_TOOLS_DIR": os.path.join(TEMP, "tools"), "STEAMPLAY_FAKE_STEAM": "1",
                   "STEAMPLAY_NO_SYSTEM_LOG": "1"})
_loader = importlib.machinery.SourceFileLoader("steamplay", os.path.join(HERE, "..", "steamplay"))
_spec = importlib.util.spec_from_loader("steamplay", _loader)
sp = importlib.util.module_from_spec(_spec)
_loader.exec_module(sp)


def quiet(test):
    """Keeps what the script prints for the player out of the test's output."""
    patch = mock.patch("builtins.print")
    patch.start()
    test.addCleanup(patch.stop)


def tearDownModule():
    shutil.rmtree(TEMP, ignore_errors=True)


# as Steam writes localconfig.vdf: a key or a brace a line, tabs, two tabs before a value
LOCALCONFIG = "\n".join([
    '"UserLocalConfigStore"',
    '{',
    '\t"Software"',
    '\t{',
    '\t\t"Valve"',
    '\t\t{',
    '\t\t\t"Steam"',
    '\t\t\t{',
    '\t\t\t\t"apps"',
    '\t\t\t\t{',
    '\t\t\t\t\t"500"',
    '\t\t\t\t\t{',
    '\t\t\t\t\t\t"LastPlayed"\t\t"1763000000"',
    '\t\t\t\t\t\t"LaunchOptions"\t\t"-novid"',
    '\t\t\t\t\t}',
    '\t\t\t\t\t"620"',
    '\t\t\t\t\t{',
    '\t\t\t\t\t\t"LastPlayed"\t\t"1763000001"',
    '\t\t\t\t\t}',
    '\t\t\t\t}',
    '\t\t\t}',
    '\t\t}',
    '\t}',
    '}',
    ''])
APPS = ["UserLocalConfigStore", "Software", "Valve", "Steam", "apps"]


class TextVdf(unittest.TestCase):
    def test_parse_gives_pairs_in_order(self):
        apps = sp.vdf_block(sp.vdf_parse(LOCALCONFIG), APPS)
        self.assertEqual([k for k, _ in apps], ["500", "620"])
        self.assertEqual(apps[0][1], [["LastPlayed", "1763000000"], ["LaunchOptions", "-novid"]])

    def test_dump_writes_back_what_was_read(self):
        self.assertEqual("\n".join(sp.vdf_dump(sp.vdf_parse(LOCALCONFIG))) + "\n", LOCALCONFIG)

    def test_quotes_and_backslashes_come_back(self):
        text = '"a"\n{\n\t"path"\t\t"C:\\\\Games\\\\x"\n\t"say"\t\t"a \\"word\\""\n}\n'
        tree = sp.vdf_parse(text)
        self.assertEqual(tree[0][1], [["path", "C:\\Games\\x"], ["say", 'a "word"']])
        self.assertEqual("\n".join(sp.vdf_dump(tree)) + "\n", text)

    def test_newline_and_tab_escapes_come_back(self):
        text = '"a"\n{\n\t"note"\t\t"one\\ntwo\\tthree"\n}\n'
        tree = sp.vdf_parse(text)
        self.assertEqual(tree[0][1], [["note", "one\ntwo\tthree"]])
        self.assertEqual("\n".join(sp.vdf_dump(tree)) + "\n", text)

    def test_comments_and_braces_in_values(self):
        tree = sp.vdf_parse('// a note\n"a"\n{\n\t"k"\t\t"{ not a block } // nor a comment"\n}\n')
        self.assertEqual(tree, [["a", [["k", "{ not a block } // nor a comment"]]]])

    def test_block_is_found_without_case_and_made_when_missing(self):
        tree = sp.vdf_parse(LOCALCONFIG)
        self.assertIs(sp.vdf_block(tree, [k.upper() for k in APPS]), sp.vdf_block(tree, APPS))
        made = sp.vdf_block(tree, APPS[:4] + ["CompatToolMapping"])
        self.assertEqual(made, [])
        made.append(["0", [["name", "proton-macos"]]])
        self.assertIn('"CompatToolMapping"', "\n".join(sp.vdf_dump(tree)))


class AppSetting(unittest.TestCase):
    def test_changes_a_setting_and_nothing_else(self):
        text, old, new = sp.app_setting(LOCALCONFIG, 500, "LaunchOptions", lambda v: v + " -console")
        self.assertEqual((old, new), ("-novid", "-novid -console"))
        self.assertEqual(text, LOCALCONFIG.replace('"-novid"', '"-novid -console"'))

    def test_removes_a_setting(self):
        text, old, new = sp.app_setting(LOCALCONFIG, 500, "LaunchOptions", lambda v: None)
        self.assertEqual((old, new), ("-novid", None))
        self.assertNotIn("LaunchOptions", text)
        self.assertEqual(sp.vdf_block(sp.vdf_parse(text), APPS)[0][1], [["LastPlayed", "1763000000"]])

    def test_adds_a_setting_to_an_app_without_it(self):
        text, old, new = sp.app_setting(LOCALCONFIG, 620, "LaunchOptions", lambda v: 'say "hi"')
        self.assertIsNone(old)
        apps = dict((k, dict(v)) for k, v in sp.vdf_block(sp.vdf_parse(text), APPS))
        self.assertEqual(apps["620"], {"LastPlayed": "1763000001", "LaunchOptions": 'say "hi"'})
        self.assertEqual(apps["500"]["LaunchOptions"], "-novid")

    def test_adds_an_app_that_is_not_there(self):
        text, old, new = sp.app_setting(LOCALCONFIG, 730, "LaunchOptions", lambda v: "-x")
        apps = dict((k, dict(v)) for k, v in sp.vdf_block(sp.vdf_parse(text), APPS))
        self.assertEqual(apps["730"], {"LaunchOptions": "-x"})
        self.assertEqual(len(apps), 3)

    def test_leaves_the_text_alone_when_nothing_is_wanted(self):
        text, old, new = sp.app_setting(LOCALCONFIG, 730, "LaunchOptions", lambda v: None)
        self.assertEqual(text, LOCALCONFIG)


class Unhook(unittest.TestCase):
    def setUp(self):
        self.config = os.path.join(sp.STEAM_ROOT, "userdata", "1234", "config")
        os.makedirs(self.config)
        self.path = os.path.join(self.config, "localconfig.vdf")
        quiet(self)

    def tearDown(self):
        shutil.rmtree(sp.STEAM_ROOT)

    def options(self):
        with open(self.path) as f:
            apps = sp.vdf_block(sp.vdf_parse(f.read()), APPS)
        return {k: dict(v).get("LaunchOptions") for k, v in apps}

    def test_takes_out_the_old_option_and_keeps_the_players_own(self):
        hooked = LOCALCONFIG.replace('"-novid"', '"\\"/x/macos/steamplay-launch\\" %command% -novid"')
        hooked = hooked.replace('\t\t\t\t\t\t"LastPlayed"\t\t"1763000001"',
                                '\t\t\t\t\t\t"LastPlayed"\t\t"1763000001"\n'
                                '\t\t\t\t\t\t"LaunchOptions"\t\t"\\"/x/macos/steamplay-launch\\" %command%"')
        with open(self.path, "w") as f:
            f.write(hooked)
        self.assertEqual(sorted(sp.hooked_apps()), [500, 620])
        sp.unhook([500, 620])
        self.assertEqual(self.options(), {"500": "-novid", "620": None})
        self.assertEqual(sp.hooked_apps(), [])
        self.assertEqual(len(list(Path(sp.BACKUPS).glob("previous-localconfig.vdf.*"))), 1)
        self.assertEqual(next(Path(sp.BACKUPS).glob("previous-localconfig.vdf.*")).read_text(), hooked)

    def test_leaves_another_wrapper_alone(self):
        other = LOCALCONFIG.replace('"-novid"', '"mangohud %command%"')
        with open(self.path, "w") as f:
            f.write(other)
        sp.unhook([500])
        with open(self.path) as f:
            self.assertEqual(f.read(), other)


class Versions(unittest.TestCase):
    def test_numbers_compare_as_numbers(self):
        self.assertLess(sp.version_key("0.3.1"), sp.version_key("0.10.0"))
        ordered = ["0.7.2", "0.7.3-beta.1", "0.7.3-beta.10", "0.7.3-beta.255", "0.7.3", "0.8.0-beta.1"]
        self.assertEqual(sorted(reversed(ordered), key=sp.version_key), ordered)
        for invalid in ("0.3.1-rc2", "0.7.3-beta.0", "0.7.3-beta.256", "0.7.3-beta.01", "../1.0.1", None):
            self.assertFalse(sp.version_key(invalid))

    def test_newer_releases_are_the_ones_above_this_version(self):
        known, version = sp.known_releases, sp.protium_version
        sp.known_releases = lambda now=False: [{"version": v} for v in ("0.4.0", "0.3.1", "0.3.0", "0.10.0")]
        try:
            sp.protium_version = lambda: "0.3.1"
            self.assertEqual([r["version"] for r in sp.newer_releases()], ["0.4.0", "0.10.0"])
            sp.protium_version = lambda: ""          # a checkout without a VERSION file
            self.assertEqual(sp.newer_releases(), [])
        finally:
            sp.known_releases, sp.protium_version = known, version


class BetaUpdates(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.feed = self.root / "feed"
        for patch in (mock.patch.multiple(sp, SETTINGS=str(self.root / "settings"), RELEASES_API=str(self.feed),
                                          UPDATE_CHECK=str(self.root / "cache"), HOME_DIR=tmp.name,
                                          protium_version=lambda: "0.7.2"),
                      mock.patch.dict(os.environ, PROTIUM_NO_UPDATE_CHECK="0"), mock.patch("builtins.print")):
            patch.start()
            self.addCleanup(patch.stop)

    @staticmethod
    def release(version, **fields):
        url = sp.RELEASES_DOWNLOAD + "v%s/Protium-%s.dmg" % (version, version)
        return {"tag_name": "v" + version, "prerelease": "-beta." in version,
                "assets": [{"browser_download_url": url}], **fields}

    def test_only_published_betas_with_our_disk_image_are_eligible(self):
        self.feed.write_text(json.dumps([
            self.release("0.7.3-beta.2"), self.release("0.7.3-beta.10"), self.release("0.7.2"),
            self.release("0.7.3-beta.11", draft=True), self.release("0.7.3-beta.12", prerelease=False),
            self.release("0.7.3-beta.13", assets=[]), self.release("0.7.3-rc.1", prerelease=True),
            self.release("0.7.4", prerelease=True), self.release("0.7.5-beta.1",
                         assets=[{"browser_download_url": "https://example.com/Protium-0.7.5-beta.1.dmg"}])]))
        self.assertEqual([r["version"] for r in sp.known_releases()], ["0.7.2"])
        sp.cmd_updates("on", beta=True)
        self.assertEqual([r["version"] for r in sp.newer_releases()], ["0.7.3-beta.10", "0.7.3-beta.2"])
        self.assertEqual(sp.cached_newer_release()["version"], "0.7.3-beta.10")
        self.assertFalse(Path(sp.UPDATE_CHECK).exists())
        sp.cmd_updates("off", beta=True)
        self.assertIsNone(sp.cached_newer_release())
        self.assertEqual(sp.newer_releases(), [])

    def test_no_network_when_disabled_even_with_betas_enabled(self):
        sp.cmd_updates("on", beta=True)
        sp.cmd_updates("off")
        with mock.patch.object(sp, "fetch_releases") as fetch:
            self.assertEqual(sp.known_releases(now=True), [])
            fetch.assert_not_called()
        self.assertTrue(sp.beta_updates_wanted())

    def test_fetch_requires_a_fresh_offer_matching_the_clicked_version(self):
        sp.cmd_updates("on", beta=True)
        self.feed.write_text(json.dumps([self.release("0.7.3-beta.3")]))
        self.assertTrue(sp.newer_releases())
        with mock.patch.object(sp, "this_app", return_value="app"), mock.patch.object(sp, "curl") as download:
            self.assertEqual(sp.cmd_update_fetch("0.7.3-beta.2"), 1)
            self.feed.write_text("offline")
            self.assertEqual(sp.cmd_update_fetch("0.7.3-beta.3"), 1)
            download.assert_not_called()
            sp.cmd_updates("off", beta=True)
            self.assertEqual(sp.cmd_update_install("ignored", "0.7.3-beta.3", 0), 1)
            self.assertEqual(sp.cmd_update_install("ignored", "../0.7.3", 0), 1)

    def test_beta_requires_signer_gatekeeper_and_matching_signed_metadata(self):
        app = self.root / "Protium.app"
        contents = app / "Contents"
        marker = contents / "Resources/steamplay/VERSION"
        marker.parent.mkdir(parents=True)
        marker.write_text("0.7.3-beta.2\n")
        info = {"CFBundleIdentifier": sp.BUNDLE_ID, "CFBundleShortVersionString": "0.7.3",
                "CFBundleVersion": "0.7.3b2"}
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
        def problem(version="0.7.3-beta.2", current="0.7.2"):
            return sp.app_problem(str(app), version, current)
        ok = mock.Mock(returncode=0)
        rejected = mock.Mock(returncode=1, stderr=b"rejected")
        with mock.patch.object(sp.subprocess, "run", return_value=ok) as run:
            self.assertIn("turned off", problem())
            sp.cmd_updates("on", beta=True)
            self.assertIsNone(problem())
            self.assertIn("-R=" + sp.APP_REQUIREMENT, run.call_args_list[-2][0][0])
            self.assertIn("/usr/sbin/spctl", run.call_args_list[-1][0][0])
            self.assertIn("not newer", problem(current="0.7.3"))
            self.assertIn("not the", problem("0.7.3"))
            marker.write_text("0.7.3-beta.3")
            self.assertIn("build number", problem("0.7.3-beta.3"))
            marker.write_text("0.7.3")
            info["CFBundleVersion"] = "0.7.3"
            (contents / "Info.plist").write_bytes(plistlib.dumps(info))
            sp.cmd_updates("off", beta=True)
            self.assertIsNone(problem("0.7.3", "0.7.3-beta.255"))
            run.side_effect = [rejected, ok, rejected]
            self.assertIn("not signed", problem())
            self.assertIn("does not accept", problem())


def ran(end, seconds):
    return {"by": "run", "end": end, "seconds": seconds}


class Outcome(unittest.TestCase):
    def test_nothing_known(self):
        self.assertEqual(sp.outcome([]), (None, ""))

    def test_what_the_player_said_counts_before_any_run(self):
        runs = [ran("crash", 5), {"by": "user", "verdict": "works", "note": "fine"}, ran("crash", 5)]
        self.assertEqual(sp.outcome(runs), (True, "you said: works (fine)"))
        self.assertIs(sp.outcome([{"by": "user", "verdict": "plays-with-problems"}])[0], True)
        self.assertIs(sp.outcome([{"by": "user", "verdict": "menu-only"}])[0], False)
        self.assertIs(sp.outcome([ran("ended", 3000), {"by": "user", "verdict": "broken"}])[0], False)

    def test_the_newest_verdict_of_the_player_wins(self):
        runs = [{"by": "user", "verdict": "broken"}, {"by": "user", "verdict": "works"}]
        self.assertIs(sp.outcome(runs)[0], True)

    def test_a_crash_after_a_short_run_is_bad(self):
        self.assertIs(sp.outcome([ran("crash", 40)])[0], False)
        self.assertIs(sp.outcome([ran("abort", 40)])[0], False)

    def test_a_long_run_is_good_whatever_ended_a_later_one(self):
        self.assertIs(sp.outcome([ran("ended", sp.GOOD_RUN_SECONDS)])[0], True)
        self.assertIs(sp.outcome([ran("ended", 1200), ran("crash", 30)])[0], True)

    def test_a_lock_wait_says_nothing(self):
        self.assertIsNone(sp.outcome([ran("hang", 200)])[0])

    def test_a_session_over_within_ninety_seconds_is_bad(self):
        self.assertIs(sp.outcome([ran("ended", 89)])[0], False)
        self.assertIsNone(sp.outcome([ran("ended", 90)])[0])


with open(os.path.join(HERE, "..", "compat", "capabilities.json")) as _f:
    CAPS = json.load(_f)


def game(**kw):
    app = {"name": "A Game", "type": "game", "oslist": ["windows"], "osextended": [], "deck": 0, "deck_tests": []}
    app.update(kw)
    return app


def judge(app, scan=None, anticheat=None, protondb=None, runs=(), peers=(0, 0, "")):
    return sp.judge(10, app, scan, CAPS, anticheat or {}, protondb or {}, list(runs), peers)


class Judge(unittest.TestCase):
    def test_a_game_with_a_mac_build_for_this_mac_is_native(self):
        verdict, _, reasons = judge(game(oslist=["windows", "macos"], osextended=["macosapplesilicon"]))
        self.assertEqual(verdict, "Native")

    def test_kernel_anti_cheat_blocks(self):
        self.assertEqual(judge(game(), anticheat={10: ["Vanguard"]})[0], "Blocked")
        self.assertEqual(judge(game(deck_tests=[(1, "UnsupportedAntiCheat_Other")]))[0], "Blocked")

    def test_a_player_who_says_it_works_is_believed_over_the_anti_cheat_list(self):
        runs = [{"by": "user", "verdict": "works"}]
        self.assertEqual(judge(game(), anticheat={10: ["Vanguard"]}, runs=runs)[0], "Works")

    def test_vr_blocks(self):
        self.assertEqual(judge(game(deck_tests=[(1, "SteamOSDoesNotSupport_VR")]))[0], "Blocked")

    def test_the_players_verdict_ends_the_judgement(self):
        scan = {"apis": ["opengl"], "dotnet": True}
        self.assertEqual(judge(game(), scan, runs=[{"by": "user", "verdict": "works"}])[0], "Works")
        self.assertEqual(judge(game(), runs=[{"by": "user", "verdict": "broken"}])[0], "Broken")

    def test_a_run_that_went_well_beats_a_low_score(self):
        self.assertEqual(judge(game(), {"apis": ["opengl"]}, runs=[ran("ended", 3000)])[0], "Works")

    def test_a_run_that_went_badly_beats_a_high_score(self):
        verdict, score, _ = judge(game(deck=3), {"apis": ["d3d11"]}, runs=[ran("crash", 20)])
        self.assertEqual((verdict, score), ("Unlikely", 3))

    def test_the_score_sets_likely_maybe_and_unlikely(self):
        self.assertEqual(judge(game(deck=3), {"apis": ["d3d11"]})[:2], ("Likely", 3))
        self.assertEqual(judge(game(), {"apis": ["d3d11"]})[:2], ("Maybe", 1))
        self.assertEqual(judge(game(), {"apis": ["d3d12"]})[:2], ("Unlikely", 0))
        self.assertEqual(judge(game(), {"apis": ["opengl"]})[0], "Unlikely")

    def test_mono_is_bundled_but_does_not_supply_modern_dotnet(self):
        verdict, score, reasons = judge(game(deck=3), {"apis": ["d3d11"], "dotnet": True})
        self.assertEqual((verdict, score), ("Likely", 3))
        self.assertIn("Wine Mono", " ".join(reasons))
        folder = tempfile.mkdtemp(dir=TEMP)
        open(os.path.join(folder, "Game.runtimeconfig.json"), "w").close()
        with mock.patch.object(sp, "DATA_DIR", folder):
            with open(os.path.join(folder, "scan.json"), "w") as f:
                json.dump({"10": {"build": "1", "folder": folder, "dotnet": True}}, f)
            scan = sp.scans({10: {}}, {10: (folder, "1")})[10]
        self.assertTrue(scan["dotnet_runtime"])
        reasons = " ".join(judge(game(), scan)[2])
        self.assertIn("runtimeconfig.json", reasons)
        self.assertNotIn("Wine Mono", reasons)

    def test_what_a_game_needs_and_lacks_lowers_its_score(self):
        plain = judge(game(), {"apis": ["d3d11"]})[1]
        self.assertEqual(judge(game(), {"apis": ["d3d11"], "anticheat": ["EasyAntiCheat"]})[1],
                         plain + CAPS["features"]["anticheat_files"]["score"])

    def test_protondb_counts_from_five_reports_on(self):
        plain = judge(game(), {"apis": ["d3d11"]})[1]
        self.assertEqual(judge(game(), {"apis": ["d3d11"]}, protondb={"10": [4, 4, 0, 0]})[1], plain)
        self.assertEqual(judge(game(), {"apis": ["d3d11"]}, protondb={"10": [10, 9, 0, 0]})[1], plain + 1)
        self.assertEqual(judge(game(), {"apis": ["d3d11"]}, protondb={"10": [10, 3, 0, 0]})[1], plain - 2)

    def test_games_built_alike_count_twice_at_most(self):
        plain = judge(game(), {"apis": ["d3d11"]})[1]
        self.assertEqual(judge(game(), {"apis": ["d3d11"]}, peers=(5, 0, "unity/d3d11"))[1], plain + 2)
        self.assertEqual(judge(game(), {"apis": ["d3d11"]}, peers=(1, 5, "unity/d3d11"))[1], plain - 1)

    def test_every_feature_the_judgement_names_is_in_the_table(self):
        for name in ("d3d9", "d3d10", "d3d11", "d3d12", "vulkan", "opengl", "dotnet", "dotnet_runtime", "unreal5", "x86_32",
                     "launcher", "embedded_browser", "anticheat_files", "anticheat_kernel", "vr", "heavy"):
            self.assertIn("note", CAPS["features"][name], name)


class GuardLimit(unittest.TestCase):
    """Repeat a warning only after the user has acknowledged it with Repair."""
    def setUp(self):
        quiet(self)
        patch = mock.patch.object(sp, "HOME_DIR", tempfile.mkdtemp(dir=TEMP))
        patch.start()
        self.addCleanup(patch.stop)

    def test_repeated_checks_latch_one_warning_without_storing_log_lines(self):
        with mock.patch.object(sp, "guard_log") as log:
            for _ in range(4):
                sp.warn_startup("unverified")
            log.assert_called_once()
        self.assertEqual(Path(sp.warning_path()).read_bytes(), b"")
        self.assertIn("Quit Steam normally", sp.guard_warning())

    def test_failed_repair_does_not_clear_a_warning(self):
        sp.warn_startup("rejected")
        with mock.patch.object(sp, "steam_ready", return_value="unavailable"), self.assertRaises(SystemExit):
            sp.cmd_setup(False)
        self.assertIn("Repair", sp.guard_warning())


def parity(**row):
    full = {"feature": "A feature", "linux": "as Linux does it", "status": "works", "here": "a game", "takes": ""}
    full.update(row)
    return {"reviewed": "2026-11-25", "sections": [{"title": "A section", "rows": [full],
            "columns": ["Feature", "How Linux does it", "Here", "What bringing it in takes"]}]}


class Docs(unittest.TestCase):
    """The README and PARITY.md are written from compat/games.json and compat/parity.json. This
    is the test that fails when a document was edited by hand, or a data file was changed and
    "macos/steamplay docs" was not run."""

    def test_the_documents_are_what_the_data_files_say(self):
        texts, problems = sp.docs()
        self.assertEqual(problems, [])
        self.assertEqual(sorted(os.path.basename(p) for p in texts), ["PARITY.md", "README.md"])
        for path, (text, new) in texts.items():
            self.assertEqual(text, new, "%s differs from its data: run macos/steamplay docs" % path)

    def test_a_row_is_written_with_its_status_and_a_dash_for_nothing(self):
        lines = sp.parity_tables(parity()).split("\n")
        self.assertEqual(lines[0], "Last reviewed 2026-11-25.")
        self.assertEqual(lines[-1], "| A feature | as Linux does it | **works**<br>a game | — |")
        self.assertEqual(sp.parity_tables(parity(status="untested", here="")).split("\n")[-1],
                         "| A feature | as Linux does it | **untested** | — |")

    def test_what_is_wrong_in_the_data_is_said(self):
        self.assertEqual(sp.parity_problems(parity(), CAPS), [])
        for row in ({"status": "done"}, {"status": "works", "here": ""},
                    {"status": "works", "readme_missing": "the feature"},
                    {"status": "works", "capability": "dotnet"}, {"capability": "no-such-feature"}):
            self.assertEqual(len(sp.parity_problems(parity(**row), CAPS)), 1, row)
        self.assertEqual(sp.parity_problems(parity(status="partial", capability="dotnet", readme_missing="it"), CAPS), [])

    def test_each_limitation_ends_with_a_full_stop(self):
        data = parity(status="missing", readme_missing="one thing")
        data["sections"][0]["rows"].append(dict(data["sections"][0]["rows"][0], readme_missing="another"))
        self.assertEqual(sp.missing_list(data), "- one thing.\n- another.")

    def test_the_games_table_keeps_graphics_and_date_with_the_game(self):
        games = [{"name": "B", "verdict": "broken", "tested": "2026-11"},
                 {"name": "A", "verdict": "works", "graphics": "Vulkan", "tested": "2026-12-01", "note": "a|b"}]
        with mock.patch.object(sp, "read_json", return_value={"games": games}):
            self.assertEqual(sp.games_table().splitlines()[2:], [
                "| A<br><sub>Vulkan · 2026-12-01</sub> | **Works** | a/b |",
                "| B<br><sub>2026-11</sub> | **Does not run** |  |"])

    def test_a_document_without_its_marker_lines_is_left_alone(self):
        self.assertIsNone(sp.between("no markers here", sp.PARITY_START, sp.PARITY_END, "x"))
        self.assertEqual(sp.between("a\n<s>\nold\n<e>\nb", "<s>", "<e>", "new"), "a\n<s>\nnew\n<e>\nb")


class GuardJob(unittest.TestCase):
    """macOS names a background job by its program, and the guard's is /bin/sh: the job has to
    say that it is Protium's."""

    def app(self):
        contents = os.path.join(TEMP, "Protium.app", "Contents")
        os.makedirs(contents, exist_ok=True)
        import plistlib
        with open(os.path.join(contents, "Info.plist"), "wb") as f:
            plistlib.dump({"CFBundleIdentifier": "com.example.protium"}, f)
        patch = mock.patch.object(sp, "app_contents", lambda: contents)
        patch.start()
        self.addCleanup(patch.stop)

    def test_from_the_app_the_job_names_the_app(self):
        self.app()
        job = sp.guard_job_plist()
        self.assertEqual(job["AssociatedBundleIdentifiers"], ["com.example.protium"])
        self.assertEqual(job["ProgramArguments"][0], "/bin/sh")

    def test_from_a_checkout_it_names_none(self):
        self.assertNotIn("AssociatedBundleIdentifiers", sp.guard_job_plist())

class GuardUpgrade(unittest.TestCase):
    """Private bundle, helper files and launchd transcript. No service runs."""
    def setUp(self):
        quiet(self)
        self.root = Path(tempfile.mkdtemp(dir=TEMP))
        self.home = self.root / "Protium Home"
        self.home.mkdir()
        self.contents = self.root / "Protium.app/Contents"
        self.bundle = self.contents / "Resources/steamplay/steamplay"
        self.bundle.parent.mkdir(parents=True)
        self.bundle.write_bytes(Path(sp.__file__).read_bytes())
        runtime = self.contents / "SharedSupport/runtime/bin/wine"
        runtime.parent.mkdir(parents=True)
        runtime.touch(mode=0o700)
        (self.contents / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "org.example.Protium"}))
        self.plist = self.root / (sp.GUARD_LABEL + ".plist")
        self.wrapper = self.home / "guard-run.sh"
        self.script = self.home / "steamplay"
        self.tools = self.bundle.parent / "steamplay-tools"
        shutil.copytree(sp.TOOLS_SRC, self.tools)
        self.prior = b"known test copy\n"
        self.pid = 400
        self.disabled = ""
        self.calls = []
        self.active = False
        self.began = 10
        self.job_status = 0
        self.job_path = self.plist
        self.patches = contextlib.ExitStack()
        self.addCleanup(self.patches.close)
        for patch in (
            mock.patch.dict(os.environ, {"STEAMPLAY_FAKE_STEAM": "", "STEAMPLAY_FAKE_RUNNING_PID": ""}),
            mock.patch.multiple(sp, __file__=str(self.bundle), HOME_DIR=str(self.home), GUARD_PLIST=str(self.plist),
                                GUARD_WRAPPER=str(self.wrapper), GUARD_LOG=str(self.root / "logs/guard.log"),
                                CHOICES=str(self.home / "choices.json"), BACKUPS=str(self.home / "backups"),
                                STEAM_ROOT=str(self.root / "steam"), TOOLS_SRC=str(self.tools),
                                TOOLS_DIR=str(self.root / "local-tools"), steam_running=lambda: self.active,
                                PREVIOUS_GUARDS={hashlib.sha256(self.prior).hexdigest()},
                                client_start=lambda pid: self.began,
                                install_tools=mock.Mock(side_effect=AssertionError("unexpected tool installation"))),
            mock.patch.object(sp.subprocess, "run", self.launchctl),
            mock.patch.object(sp.os, "kill", side_effect=AssertionError("unexpected signal")),
            mock.patch.object(sp.os, "getpid", return_value=400),
        ):
            self.patches.enter_context(patch)
        self.assertEqual(sp.app_contents(), str(self.contents))
        self.choices = Path(sp.CHOICES)
        self.choices.write_text('{"42":"native"}')
        self.marker = Path(sp.choice_marker(42))
        self.marker.write_text("legacy hold")

    def launchctl(self, cmd, **kwargs):
        self.calls.append(cmd)
        if cmd[0] != "/bin/launchctl":
            raise AssertionError(cmd)
        if cmd[1] == "print-disabled":
            return sp.subprocess.CompletedProcess(cmd, 0, "disabled services = {\n%s\n}\n" % self.disabled)
        if cmd[1] == "print":
            return sp.subprocess.CompletedProcess(cmd, self.job_status if self.pid else 113,
                                                  "job = {\n path = %s\n pid = %s\n}\n" % (self.job_path, self.pid))
        raise AssertionError("no launchctl mutations allowed: %r" % cmd)

    def registered(self, old=True):
        self.script.write_bytes(self.prior if old else self.bundle.read_bytes())
        self.script.chmod(0o750)
        shutil.copytree(self.tools, self.home / "steamplay-tools")
        sp.write_guard_wrapper(sys.executable, str(self.script))
        self.plist.write_bytes(plistlib.dumps(sp.guard_job_plist()))

    @contextlib.contextmanager
    def login(self):
        with contextlib.ExitStack() as stack:
            with mock.patch.object(sp, "__file__", str(self.script)):
                stack.enter_context(sp.running_guard())
            yield

    def tearDown(self):
        self.assertEqual(self.choices.read_text(), '{"42":"native"}')
        self.assertEqual(self.marker.read_text(), "legacy hold")
        self.assertTrue(all(call[1] in ("print-disabled", "print") for call in self.calls))

    def test_absent_or_disabled_does_not_register_or_copy(self):
        self.pid = None
        self.assertEqual(sp.cmd_tools_refresh(), 0)
        self.assertEqual(sp.guard_state(), "absent")
        self.assertFalse(self.script.exists())
        self.assertFalse(self.plist.exists())
        self.registered()
        self.disabled = '"%s" => disabled' % sp.GUARD_LABEL
        self.assertEqual(sp.cmd_guard_refresh(), 0)
        self.assertEqual(sp.guard_state(), "disabled")
        sp.cmd_guard_install()
        self.assertEqual(self.script.read_bytes(), self.prior)

    def test_only_explicit_clean_setup_creates_the_simulated_registration(self):
        self.fresh_setup()

    def test_known_leftovers_after_uninstall_allow_explicit_reinstallation(self):
        self.registered()
        self.plist.unlink()
        self.wrapper.unlink()
        self.fresh_setup()
        self.assertEqual(next(Path(sp.BACKUPS).glob("previous-steamplay.*")).read_bytes(), self.prior)

    def fresh_setup(self):
        self.pid = None
        self.assertEqual(sp.cmd_guard_refresh(), 0)
        self.assertFalse(self.plist.exists())
        bootstrap = []
        def register(cmd, **kwargs):
            if cmd[1] == "bootstrap":
                self.assertEqual(cmd[-1], str(self.plist))
                bootstrap.append(cmd)
                self.pid = 400
                self.patches.enter_context(self.login())
                return sp.subprocess.CompletedProcess(cmd, 0)
            return self.launchctl(cmd, **kwargs)
        with mock.patch.object(sp.subprocess, "run", register), mock.patch.object(sp, "tools_installed", return_value=True):
            sp.cmd_guard_install()
            sp.cmd_guard_install()
        self.assertEqual(len(bootstrap), 1)
        self.assertEqual(sp.guard_state(), "current")
        self.assertEqual(self.script.read_bytes(), self.bundle.read_bytes())

    def test_failed_simulated_bootstrap_preserves_files_and_requires_proof_of_login(self):
        self.pid = None
        def fail(cmd, **kwargs):
            if cmd[1] == "bootstrap":
                return sp.subprocess.CompletedProcess(cmd, 5)
            return self.launchctl(cmd, **kwargs)
        with mock.patch.object(sp.subprocess, "run", fail), mock.patch.object(sp, "tools_installed", return_value=True), \
                self.assertRaisesRegex(SystemExit, "couldn't start"):
            sp.cmd_guard_install()
        self.assertEqual(sp.cmd_guard_refresh(), 1)
        self.assertTrue(self.plist.exists())
        self.pid = 400
        with self.login():
            self.assertEqual(sp.cmd_guard_refresh(), 0)

    def test_explicit_setup_never_replaces_foreign_residue(self):
        self.pid = None
        self.script.write_bytes(b"leave this alone")
        with mock.patch.object(sp, "tools_installed", return_value=True), self.assertRaises(OSError):
            sp.cmd_guard_install()
        self.assertEqual(self.script.read_bytes(), b"leave this alone")
        self.assertFalse(self.plist.exists())

    def test_foreign_private_tool_file_rejected_before_setup_or_registration(self):
        self.pid = None
        extra = self.home / "steamplay-tools" / sp.PROTON / "personal-extra"
        extra.parent.mkdir(parents=True)
        extra.write_bytes(b"keep this")
        with self.assertRaisesRegex(OSError, "helper files"):
            sp.cmd_guard_install()
        sp.install_tools.assert_not_called()
        self.assertFalse(self.plist.exists())
        self.assertFalse(self.script.exists())
        self.assertEqual(extra.read_bytes(), b"keep this")
        self.assertNotIn(sp.GUARD_LOGIN, sp.guard_problem())

    def test_helper_changes_before_registration_leave_no_plist(self):
        self.pid = None
        create = sp.create_guard_file
        def change(path, *args):
            create(path, *args)
            if path == str(self.wrapper):
                self.script.write_text("a later edit")
        with mock.patch.object(sp, "tools_installed", return_value=True), \
                mock.patch.object(sp, "create_guard_file", change), self.assertRaises(OSError):
            sp.cmd_guard_install()
        self.assertEqual(self.script.read_text(), "a later edit")
        self.assertFalse(self.plist.exists())

    def test_unloaded_or_changed_definition_never_suggests_a_login(self):
        self.registered()
        self.pid = None
        self.assertIn("unloaded", sp.guard_problem(refresh=True))
        self.assertEqual(self.script.read_bytes(), self.prior)
        for path, data in ((self.script, b"an unknown version"), (self.wrapper, None),
                           (self.plist, plistlib.dumps({"Label": "foreign"}))):
            original = path.read_bytes()
            if data is None:
                path.unlink()
            else:
                path.write_bytes(data)
            message = sp.guard_problem(refresh=True)
            self.assertIn(sp.GUARD_UNKNOWN, message)
            self.assertNotIn(sp.GUARD_LOGIN, message)
            self.assertEqual(path.read_bytes() if path.exists() else None, data)
            path.write_bytes(original)

    def test_changed_helper_after_bootstrap_does_not_get_login_advice(self):
        self.pid = None
        def replaced(cmd, **kwargs):
            if cmd[1] == "bootstrap":
                self.pid = 400
                self.script.write_bytes(b"changed after launch")
                return sp.subprocess.CompletedProcess(cmd, 0)
            return self.launchctl(cmd, **kwargs)
        with mock.patch.object(sp.subprocess, "run", replaced), mock.patch.object(sp.time, "sleep"), \
                mock.patch.object(sp, "tools_installed", return_value=True), self.assertRaises(SystemExit) as exc:
            sp.cmd_guard_install()
        self.assertIn(sp.GUARD_UNKNOWN, str(exc.exception))
        self.assertEqual(self.script.read_bytes(), b"changed after launch")

    def test_incomplete_tool_set_prevents_bootstrap_even_if_restore_returns_success(self):
        self.pid = None
        with mock.patch.object(sp, "install_tools", return_value={}) as repair, \
                self.assertRaisesRegex(SystemExit, "not registered"):
            sp.cmd_guard_install()
        repair.assert_called_once_with(missing_only=True)
        self.assertFalse(self.plist.exists())

    def test_each_installed_tool_needs_its_launcher_manifests_and_config(self):
        local = Path(sp.TOOLS_DIR)
        for tool in sp.TOOLS:
            folder = local / tool
            folder.mkdir(parents=True)
            for name in ("run", "compatibilitytool.vdf", "toolmanifest.vdf", "protium.conf"):
                (folder / name).write_text("inert fixture")
            (folder / "run").chmod(0o700)
        self.assertTrue(sp.tools_installed())
        with mock.patch.object(sp, "install_tools", return_value=None) as repair, \
                mock.patch.object(sp, "switch_state", return_value=["linux", "linux"]):
            for file in sorted(local.glob("*/*")):
                for empty in (False, True):
                    with self.subTest(file=file, empty=empty):
                        if empty:
                            file.write_bytes(b"")
                        else:
                            file.unlink()
                        self.assertFalse(sp.tools_installed())
                        with self.assertRaisesRegex(OSError, "missing"):
                            sp.guard_steam()
                        repair.assert_called_once_with(missing_only=True, running=mock.ANY)
                        repair.reset_mock()
                        file.write_text("inert fixture")
                        if file.name == "run":
                            file.chmod(0o700)
                        self.assertTrue(sp.tools_installed())

    def test_automatic_refresh_does_not_replace_custom_tool_or_extra_files(self):
        self.pid = None
        local = Path(sp.TOOLS_DIR)
        shutil.copytree(self.tools, local)
        for tool in sp.TOOLS:
            (local / tool / "protium.conf").write_text("inert setting")
        extra = local / sp.PROTON / "extra"
        extra.write_text("preserve")
        self.assertEqual(sp.cmd_tools_refresh(), 0)
        run = local / sp.PROTON / "run"
        run.write_text("local custom version")
        self.assertEqual(sp.cmd_tools_refresh(), 1)
        sp.install_tools.assert_not_called()
        self.assertEqual(run.read_text(), "local custom version")
        self.assertEqual(extra.read_text(), "preserve")
        run.unlink()
        self.active = True
        self.assertEqual(sp.cmd_tools_refresh(), 1)
        sp.install_tools.assert_not_called()
        self.active = False
        with mock.patch.object(sp, "install_tools", return_value=None) as repair:
            self.assertEqual(sp.cmd_tools_refresh(), 1)
            repair.assert_called_once_with(missing_only=True)
        self.assertEqual(extra.read_text(), "preserve")

    def test_outdated_copy_updates_only_offline_and_needs_positive_proof_of_login(self):
        self.registered()
        before = (self.wrapper.read_bytes(), self.plist.read_bytes())
        self.active = True
        self.assertEqual(sp.cmd_tools_refresh(), 1)
        self.assertEqual(self.script.read_bytes(), self.prior)
        self.active = False
        self.assertEqual(sp.cmd_tools_refresh(), 1)
        self.assertEqual(self.script.read_bytes(), self.bundle.read_bytes())
        self.assertEqual(self.script.stat().st_mode & 0o777, 0o750)
        self.assertEqual((self.wrapper.read_bytes(), self.plist.read_bytes()), before)
        self.assertIn("Sign out", sp.guard_problem())
        stamp = sp.file_stamp(self.script)
        with self.assertRaisesRegex(SystemExit, "helper"):
            sp.main(["prefer", "42", "proton"])
        with self.login():
            self.assertEqual(sp.cmd_guard_refresh(), 0)
            self.assertEqual(sp.guard_state(), "current")
            self.assertEqual(sp.file_stamp(self.script), stamp)
            self.assertEqual(sp.cmd_tools_refresh(), 0)
            sp.cmd_guard_install()  # idempotent, never a second bootstrap
        self.assertEqual(sp.cmd_guard_refresh(), 1)  # same pid, lease released
        self.assertEqual(next(Path(sp.BACKUPS).glob("previous-steamplay.*")).read_bytes(), self.prior)

    def test_refreshed_standalone_helper_reads_both_cache_layouts(self):
        import runpy
        fixtures = runpy.run_path(os.path.join(HERE, "test_appinfo.py"))
        self.registered()
        self.assertEqual(sp.cmd_guard_refresh(), 1)
        self.assertEqual(self.script.read_bytes(), self.bundle.read_bytes())
        root = Path(sp.STEAM_ROOT)
        part = fixtures["layout"](root)
        with mock.patch.dict(os.environ, STEAM_ROOT=str(root)):
            helper = fixtures["load"](self.script)
            games = helper.app_cache()
            self.assertEqual(games[42]["name"], "Test Game")
            part.parent.rename(self.root / "split")
            (root / "appcache/appinfo.vdf").write_bytes(fixtures["legacy"]())
            self.assertEqual(helper.app_cache(), games)

    def test_pid_reuse_and_competing_watcher_cannot_certify_a_stale_receipt(self):
        self.registered(old=False)
        with self.login():
            with self.assertRaises(BlockingIOError), self.login():
                self.fail("a duplicate watcher acquired the lease")
            self.pid = 401
            self.assertEqual(sp.cmd_guard_refresh(), 1)
            self.pid = 400
            self.assertEqual(sp.cmd_guard_refresh(), 0)
        self.assertEqual(sp.cmd_guard_refresh(), 1)

    def test_unloaded_job_is_not_authorization_and_absent_helper_is_visible(self):
        self.registered()
        self.pid = None
        self.assertEqual(sp.cmd_guard_refresh(), 1)
        self.assertEqual(self.script.read_bytes(), self.prior)
        self.plist.unlink()
        self.wrapper.unlink()
        self.assertEqual(sp.guard_problem(configured=True), sp.NO_HELPER)
        self.assertFalse(sp.guard_problem(configured=False))

    def test_nested_pid_does_not_identify_the_service(self):
        self.registered(old=False)
        def nested(cmd, **kw):
            result = self.launchctl(cmd, **kw)
            if cmd[1] == "print":
                result.stdout = "job = {\n path = %s\n child = {\n pid = 400\n }\n}\n" % self.plist
            return result
        with self.login(), mock.patch.object(sp.subprocess, "run", nested):
            self.assertEqual(sp.cmd_guard_refresh(), 1)
            self.assertIn(sp.GUARD_UNKNOWN, sp.guard_problem())
            self.assertNotIn(sp.GUARD_LOGIN, sp.guard_problem())

    def test_lease_checks_start_time_path_and_runtime_identity(self):
        self.registered(old=False)
        with self.login():
            self.began += 1
            self.assertEqual(sp.cmd_guard_refresh(), 1)
            self.began -= 1
            self.assertEqual(sp.cmd_guard_refresh(), 0)
        with open(sp.guard_receipt(), "r+") as other:
            sp.fcntl.flock(other, sp.fcntl.LOCK_EX | sp.fcntl.LOCK_NB)
            self.assertEqual(sp.cmd_guard_refresh(), 1)
        runtime = self.root / "python"
        runtime.write_text("runtime")
        with mock.patch.object(sys, "executable", str(runtime)):
            sp.write_guard_wrapper(sys.executable, str(self.script))
            with self.login():
                self.assertEqual(sp.cmd_guard_refresh(), 0)
                saved = self.root / "previous-python"
                runtime.rename(saved)
                runtime.write_text("runtime")
                self.assertEqual(sp.cmd_guard_refresh(), 1)

    def test_pipe_or_link_is_not_a_receipt_or_lock(self):
        self.registered(old=False)
        os.mkfifo(sp.guard_receipt())
        self.assertEqual(sp.cmd_guard_refresh(), 1)
        with self.assertRaises(OSError), self.login():
            self.fail("a FIFO became a receipt")
        other = self.home / "other"
        other.write_bytes(b"untouched")
        (self.home / "mappings.lock").symlink_to(other)
        with self.assertRaises(OSError), sp.mapping_lock():
            self.fail("followed a symlink")
        self.assertEqual(other.read_bytes(), b"untouched")

    def test_missing_runtime_and_late_script_replacement_never_report_current(self):
        self.registered(old=False)
        with self.login():
            loaded = sp.guard_loaded
            def race(pid, source):
                self.script.write_bytes(b"competing edit")
                return loaded(pid, source)
            with mock.patch.object(sp, "guard_loaded", race):
                self.assertEqual(sp.cmd_guard_refresh(), 1)
            self.assertEqual(self.script.read_bytes(), b"competing edit")
            (self.contents / "SharedSupport/runtime/bin/wine").unlink()
            self.assertEqual(sp.cmd_guard_refresh(), 1)

    def test_failed_helper_rollback_requires_review_even_after_login(self):
        self.registered()
        swap = sp.exchange_files
        backups = []
        def edit(stage, path):
            if backups:
                raise PermissionError("restore denied")
            backups.append(Path(stage))
            self.script.write_bytes(b"competing copy")
            swap(stage, path)
        with mock.patch.object(sp, "exchange_files", edit):
            self.assertEqual(sp.cmd_guard_refresh(), 1)
        marker = Path(sp.replacement_marker("helper"))
        receipt = marker.read_bytes()
        self.assertIn(backups[0].name, receipt.decode())
        self.assertIn("keep-helper", sp.guard_problem())
        with self.login():
            self.assertEqual(sp.cmd_guard_refresh(), 1)
            self.active = True
            with self.assertRaises(SystemExit):
                sp.main(["recover", "--keep-helper"])
            self.active = False
            self.assertEqual(marker.read_bytes(), receipt)
            sp.main(["recover", "--keep-helper"])
            self.assertFalse(marker.exists())
            self.assertEqual(sp.cmd_guard_refresh(), 0)
        self.assertEqual(backups[0].read_bytes(), b"competing copy")
        self.assertEqual(next(Path(sp.BACKUPS).glob("unresolved-helper.*")).read_bytes(), receipt)

    def test_keep_helper_never_trusts_a_foreign_backup_or_active_script(self):
        self.registered()
        marker = Path(sp.replacement_marker("helper"))
        marker.write_bytes(b"unverified")
        self.script.write_bytes(b"foreign")
        with self.assertRaises(SystemExit):
            sp.main(["recover", "--keep-helper"])
        self.assertTrue(marker.exists())
        self.assertEqual(self.script.read_bytes(), b"foreign")

    def test_code_changed_during_start_cannot_write_a_receipt(self):
        self.registered(old=False)
        self.script.write_bytes(self.script.read_bytes() + b"\nforeign = True\n")
        with self.assertRaisesRegex(OSError, "changed while starting"), self.login():
            self.fail("certified the wrong code")
        self.assertFalse(Path(sp.guard_receipt()).exists())

    def test_file_matching_does_not_prove_a_matching_runtime(self):
        self.registered(old=False)
        with self.login(), mock.patch.object(sys, "executable", "/other/python"):
            self.assertFalse(sp.guard_loaded(self.pid, self.bundle.read_bytes()))
        self.pid = None
        self.assertEqual(sp.cmd_guard_refresh(), 1)

    def test_bad_job_or_unknown_disabled_output_blocks_automatic_changes(self):
        self.registered()
        for text in ('"%s" => maybe', '"%s" => disabled'):
            self.disabled = text % sp.GUARD_LABEL
            self.assertEqual(sp.cmd_guard_refresh(), 1)
        self.disabled = ""
        self.job_status = 1
        self.assertEqual(sp.cmd_guard_refresh(), 1)
        self.job_status = 0
        self.job_path = self.root / "different.plist"
        self.assertEqual(sp.cmd_guard_refresh(), 1)
        self.assertEqual(self.script.read_bytes(), self.prior)

    def test_job_without_the_app_name_and_foreign_or_missing_files_are_preserved(self):
        self.registered()
        job = sp.guard_job_plist()
        del job["AssociatedBundleIdentifiers"]
        for path, content in ((self.plist, plistlib.dumps(job)), (self.wrapper, b"#!/bin/sh\n"),
                              (self.script, b"custom or newer script\n"),
                              (self.home / "steamplay-tools" / sp.PROTON / "run", b"custom run")):
            original = path.read_bytes()
            path.write_bytes(content)
            self.assertEqual(sp.cmd_guard_refresh(), 1)
            self.assertEqual(path.read_bytes(), content)
            path.write_bytes(original)
        self.script.unlink()
        self.assertEqual(sp.cmd_guard_refresh(), 1)
        self.assertFalse(self.script.exists())

    def test_migration_rechecks_the_job_and_preserves_a_late_edit(self):
        self.registered()
        swap = sp.exchange_files
        def edit(stage, path):
            if self.script.read_bytes() == self.prior:
                self.script.write_bytes(b"other")
            swap(stage, path)
        with mock.patch.object(sp, "exchange_files", edit):
            self.assertEqual(sp.cmd_guard_refresh(), 1)
        self.assertEqual(self.script.read_bytes(), b"other")

    def test_failed_stage_and_swap_never_report_success_and_retry_after_access_returns(self):
        self.registered()
        for name in ("stage_settings", "exchange_files"):
            with mock.patch.object(sp, name, side_effect=PermissionError("denied")):
                self.assertEqual(sp.cmd_guard_refresh(), 1)
            self.assertEqual(self.script.read_bytes(), self.prior)
        self.assertEqual(sp.cmd_guard_refresh(), 1)
        with self.login():
            self.assertEqual(sp.cmd_guard_refresh(), 0)

    def test_disabling_or_replacing_the_service_during_staging_aborts_the_swap(self):
        self.registered()
        stage = sp.stage_settings
        def change(name, text):
            self.pid = 401
            return stage(name, text)
        with mock.patch.object(sp, "stage_settings", change):
            self.assertEqual(sp.cmd_guard_refresh(), 1)
        self.assertEqual(self.script.read_bytes(), self.prior)

    def test_rollback_to_unrecognized_bundle_cannot_downgrade_or_certify_a_newer_helper(self):
        self.registered(old=False)
        current = self.script.read_bytes()
        with self.login():
            self.bundle.write_bytes(self.prior)
            self.assertEqual(sp.cmd_guard_refresh(), 1)
            self.assertEqual(self.script.read_bytes(), current)
            self.bundle.write_bytes(current)
            self.assertEqual(sp.cmd_guard_refresh(), 0)


class FrameTimes(unittest.TestCase):
    LINE = "info:  DXGI: frame times: %d frames in %d s, median 16.5 ms, 95%% 17.0 ms, 99%% 33.5 ms, worst 412.0 ms, %d over 50 ms\n"

    def test_the_last_line_of_the_log_is_the_runs(self):
        log = "0024:trace:loaddll x\n" + self.LINE % (1800, 30, 2) + "other\n" + self.LINE % (3600, 60, 7)
        self.assertEqual(sp.frame_times(log), {"count": 3600, "seconds": 60, "median": 16.5, "p95": 17.0,
                                               "p99": 33.5, "worst": 412.0, "slow": 7, "api": "dxgi"})

    def test_a_swap_chain_made_at_the_end_does_not_stand_for_the_run(self):
        # Red Dead Redemption 2's last DXGI line was a new swap chain's 137 frames in 2 s
        log = self.LINE % (215000, 3400, 70) + self.LINE % (137, 2, 0)
        self.assertEqual(sp.frame_times(log)["count"], 215000)

    def test_a_log_without_the_line_has_none(self):
        self.assertIsNone(sp.frame_times("0024:trace:loaddll x\n"))

    VULKAN = ("Vulkan: frame times (%s): %d frames in %d s, median 25.0 ms, 95%% 36.5 ms, 99%% 60.0 ms, "
              "worst 900.0 ms, %d over 50 ms\n")

    def test_a_vulkan_programs_frames_come_before_a_launchers_dxgi_ones(self):
        # Red Dead Redemption 2: its launcher draws with Direct3D 11 at up to 90 fps, the game with Vulkan
        log = (self.LINE % (2700, 30, 40) + self.VULKAN % ("RDR2.exe", 750, 30, 3) + "other\n"
               + self.LINE % (5400, 60, 80) + self.VULKAN % ("RDR2.exe", 1500, 60, 5))
        self.assertEqual(sp.frame_times(log), {"count": 1500, "seconds": 60, "median": 25.0, "p95": 36.5,
                                               "p99": 60.0, "worst": 900.0, "slow": 5,
                                               "api": "vulkan", "program": "RDR2.exe"})

    def test_an_opengl_games_frames_are_read_like_the_others(self):
        # The Red Solstice on the OpenGL trial, as win32u wrote it
        log = ("OpenGL: context (Game.exe, 15:30:00): the program asked for OpenGL 3.3, compatibility profile: made\n"
               "OpenGL: frame times (Game.exe, 15:30:30): 1800 frames in 30 s, median 16.5 ms, 95% 17.0 ms, 99% 21.0 ms, "
               "worst 48.0 ms, 0 over 50 ms\n"
               "OpenGL: the last 30 s (Game.exe, 15:30:30): 1800 frames, 0 over 50 ms\n"
               "OpenGL: a frame of the last 30 s (Game.exe, 15:30:30): swap 0.42 ms\n")
        self.assertEqual(sp.frame_times(log), {"count": 1800, "seconds": 30, "median": 16.5, "p95": 17.0, "p99": 21.0,
                                               "worst": 48.0, "slow": 0, "api": "opengl", "program": "Game.exe"})
        row, = sp.recorder_rows(log)
        self.assertEqual((row["window"]["frames"], row["calls"]), (1800, {"swap_ms": 0.42}))

    def test_of_two_vulkan_programs_the_one_that_drew_most_frames_is_the_game(self):
        log = (self.VULKAN % ("Game.exe", 1500, 60, 5) + self.VULKAN % ("Helper.exe", 40, 60, 0)
               + self.VULKAN % ("Helper.exe", 45, 70, 0))
        frames = sp.frame_times(log)
        self.assertEqual((frames["program"], frames["count"]), ("Game.exe", 1500))


class PreferNative(unittest.TestCase):
    """"prefer <app> native" is refused for a game whose Mac build this macOS cannot run."""
    CACHE = {50300: {"name": "Spec Ops: The Line", "type": "game", "oslist": ["windows", "macos"], "osextended": []},
             203160: {"name": "Tomb Raider", "type": "game", "oslist": ["windows", "macos"], "osextended": ["macos64"]},
             379720: {"name": "DOOM", "type": "game", "oslist": ["windows"], "osextended": []}}

    def prefer(self, appid, choice):
        with mock.patch.object(sp, "steam_running", return_value=False), mock.patch.object(sp, "app_cache", return_value=self.CACHE), \
                mock.patch.object(sp, "cmd_map") as mapped, mock.patch.object(sp, "CHOICES", os.path.join(TEMP, "prefer-choices.json")), \
                mock.patch.object(sp, "BACKUPS", os.path.join(TEMP, "prefer-backups")), mock.patch("builtins.print"):
            sp.cmd_prefer(appid, choice)
            return mapped.call_args[0][0], sp.read_choices()

    def test_a_32_bit_mac_build_cannot_be_chosen(self):
        with self.assertRaises(SystemExit) as stopped:
            self.prefer(50300, "native")
        self.assertIn("only a 32-bit Mac build", str(stopped.exception))

    def test_a_game_without_a_mac_build_cannot_be_chosen(self):
        with self.assertRaises(SystemExit) as stopped:
            self.prefer(379720, "native")
        self.assertIn("has no Mac build", str(stopped.exception))

    def test_a_64_bit_mac_build_can_and_so_can_its_windows_build(self):
        mapped, choices = self.prefer(203160, "proton")
        self.assertEqual((mapped, choices), ({203160: sp.PROTON}, {203160: "proton"}))
        mapped, choices = self.prefer(203160, "native")
        self.assertEqual((mapped, choices), ({203160: sp.NATIVE}, {203160: "native"}))
        # the Windows build of a game with a 32-bit Mac build is the rule's own choice and may be stated
        mapped, choices = self.prefer(50300, "proton")
        self.assertEqual(choices[50300], "proton")


class WantedMapping(unittest.TestCase):
    """Which games get an entry of their own in Steam's list of tools."""
    CACHE = {379720: {"name": "DOOM", "type": "game", "oslist": ["windows"], "osextended": []},
             203160: {"name": "Tomb Raider", "type": "game", "oslist": ["windows", "macos"], "osextended": ["macos64"]},
             730: {"name": "Counter-Strike 2", "type": "game", "oslist": ["windows", "linux"], "osextended": []},
             228980: {"name": "Steamworks Common Redistributables", "type": "tool", "oslist": ["windows"], "osextended": []},
             1234: {"name": "A game without a list of systems", "type": "game", "oslist": [], "osextended": []}}

    def wanted(self, choices=None):
        with mock.patch.object(sp, "app_cache", return_value=self.CACHE), \
                mock.patch.object(sp, "read_choices", return_value=choices or {}):
            return sp.wanted_mapping()

    def test_a_windows_only_game_has_an_entry_of_its_own(self):
        # issue 16: Steam greyed out Install for one such game while only the default named the tool
        self.assertEqual(self.wanted()[379720], (sp.PROTON, "Windows only"))

    def test_the_default_and_the_games_with_other_builds_are_there_as_before(self):
        wanted = self.wanted()
        self.assertEqual((wanted[0][0], wanted[203160][0], wanted[730][0]), (sp.PROTON, sp.NATIVE, sp.PROTON))

    def test_what_is_not_a_game_or_names_no_system_has_none(self):
        self.assertEqual(sorted(self.wanted()), [0, 730, 203160, 379720])

    def test_the_players_choice_wins(self):
        self.assertEqual(self.wanted({203160: "proton"})[203160], (sp.PROTON, "your choice"))


real_switch_state = sp.switch_state
real_tools_installed = sp.tools_installed


class GuardMapping(unittest.TestCase):
    """Real config/choice files and loop, simulated clock, cache and client processes."""
    def setUp(self):
        quiet(self)
        self.root = Path(tempfile.mkdtemp(dir=TEMP))
        self.config = self.root / "config/config.vdf"
        self.choices = self.root / "choices.json"
        self.cache = self.root / "appcache/appinfo.vdf"
        self.log = self.root / "logs/compat_log.txt"
        for p in (self.config, self.cache, self.log):
            p.parent.mkdir()
        self.original = ('"InstallConfigStore" { "Software" { "Valve" { "Steam" { "Keep" "original" '
                         '"CompatToolMapping" { "0" { "name" "proton-macos" } '
                         '"42" { "name" "other" "config" "keep" } } } } } }')
        self.config.write_text(self.original)
        self.cache.write_bytes(b"fixture")
        self.games = {3259780: {"type": "game", "oslist": ["windows"], "osextended": []}}
        self.clients = [100]
        self.starts = {100: "Wed Dec 16 23:59:59 2026", 200: "Thu Dec 17 00:00:02 2026"}
        self.header = "[2026-12-17 00:00:00] Client version: 7\n"
        self.good = self.header + "".join("[x] Registering tool %s, x\n" % t for t in sp.TOOLS)
        self.bad = self.header + "[x] Ignoring tool proton-macos because of platform\n"
        self.log.write_text(self.good)
        self.now = 0
        self.scans, self.signals, self.opens, self.errors = [], [], [], []
        self.snapshots = {}
        self.on_tick = lambda: None
        self.notifications = []
        self.scan_error = None
        epoch = sp.time.mktime(sp.time.strptime("2026-12-17", "%Y-%m-%d"))
        self.read = mock.Mock(side_effect=lambda: self.games.copy())
        for patch in (
            mock.patch.dict(os.environ, {"STEAMPLAY_FAKE_STEAM": "", "STEAMPLAY_FAKE_RUNNING_PID": ""}),
            mock.patch.multiple(sp, STEAM_ROOT=str(self.root), HOME_DIR=str(self.root), BACKUPS=str(self.root / "backups"),
                                CHOICES=str(self.choices), app_cache=self.read,
                                tools_installed=lambda: True, switch_state=lambda: ["linux", "linux"],
                                guard_log=lambda s: self.errors.append(s) if "PROBLEM" in s else None),
            mock.patch.object(sp.os, "kill", self.kill),
            mock.patch.object(sp.subprocess, "run", self.run_client),
            mock.patch.multiple(sp.time, time=lambda: epoch + self.now, monotonic=lambda: self.now, sleep=self.tick),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def run_client(self, cmd, **kwargs):
        if cmd == ["pgrep", "-x", "steam_osx"]:
            self.scans.append(self.now)
            code, out = self.scan_error or (0 if self.clients else 1, "".join("%s\n" % pid for pid in self.clients))
        elif cmd[0] == "/bin/ps":
            out = self.starts.get(int(cmd[2]), "")
            code = 0 if out else 1
        elif cmd[0] in (sp.OPEN, "/usr/bin/osascript"):
            if cmd[0] == sp.OPEN:
                self.opens.append(self.now)
                self.clients[:] = [200]
            else:
                self.notifications.append(self.now)
            code, out = 0, ""
        else:
            raise AssertionError(cmd)
        return sp.subprocess.CompletedProcess(cmd, code, stdout=out)

    def kill(self, pid, sig):
        # Include signal 0. Safety mustn't depend on a PID probe, permission,
        # the accuracy of the log timestamp, or a writable history file.
        self.signals.append((self.now, pid, sig))
        raise AssertionError("no signals allowed")

    def tearDown(self):
        self.assertEqual((self.signals, self.opens), ([], []))

    class Finished(BaseException):
        pass

    def tick(self, seconds):
        self.snapshots[self.now] = self.config.read_text()
        if self.now + seconds > self.until:
            raise self.Finished
        self.now += seconds
        self.on_tick()

    def watch(self, until, events=None):
        self.until = until
        self.on_tick = lambda: (events or {}).get(self.now, lambda: None)()
        with self.assertRaises(self.Finished):
            sp.cmd_guard_watch()

    def mapping(self, when):
        path = ["InstallConfigStore", "Software", "Valve", "Steam", "CompatToolMapping"]
        return {int(k): dict(v) for k, v in sp.vdf_block(sp.vdf_parse(self.snapshots[when]), path)}

    def test_quit_without_a_write_and_replacement_client(self):
        self.watch(8, {4: lambda: self.clients.__setitem__(0, 200), 6: self.clients.clear})
        self.assertEqual([self.snapshots[t] for t in (0, 2, 4)], [self.original] * 3)
        self.assertEqual(self.mapping(6)[3259780], {"name": sp.PROTON, "priority": "250", "config": ""})
        self.assertEqual(self.mapping(6)[42], {"name": "other", "config": "keep"})
        self.assertEqual(self.snapshots[6], self.snapshots[8])
        self.assertIn(2, self.scans)
        self.assertNotIn(8, self.scans)
        self.read.assert_called_once_with()
        # The replacement exited with only the stale first client's log.
        self.assertEqual(self.notifications, [6])
        self.assertIn(sp.INCOMPLETE_START, self.errors[0])

    def test_confirmed_handoff_and_quit_without_a_write_remain_quiet(self):
        def handoff():
            self.clients[:] = [200]
            with self.log.open("a") as f:
                f.write(self.good.replace("00:00:00", "00:00:04"))
        self.watch(8, {4: handoff, 6: self.clients.clear})
        self.assertEqual(self.snapshots[4], self.original)
        self.assertIn(3259780, self.mapping(6))
        self.assertEqual((self.notifications, self.errors), ([], []))

    def test_reused_pid_defers_until_the_replacement_also_exits(self):
        self.watch(12, {2: lambda: self.starts.update({100: self.starts[200]}), 10: self.clients.clear})
        self.assertEqual(self.snapshots[8], self.original)
        self.assertEqual(self.mapping(10)[3259780]["name"], sp.PROTON)

    def test_eperm_does_not_mean_exit(self):
        def denied(cmd, **kwargs):
            if cmd[0] == "pgrep" and 2 <= self.now < 20:
                raise PermissionError("cannot inspect Steam")
            return self.run_client(cmd, **kwargs)
        with mock.patch.object(sp.subprocess, "run", denied):
            self.watch(20, {12: self.clients.clear})
        self.assertEqual(self.snapshots[18], self.original)
        self.assertEqual(self.mapping(20)[3259780]["name"], sp.PROTON)
        self.assertIn("cannot inspect Steam", self.errors[0])

    def test_pgrep_errors_and_malformed_output_never_mean_no_client(self):
        for failure in ((2, ""), (3, ""), (0, ""), (0, "0\n"), (0, "1\n?\n"), (1, "123\n")):
            self.scan_error = failure
            with self.assertRaises(OSError):
                sp.steam_pids()
        self.clients.append(200)
        self.scan_error = None

        def fail():
            self.clients.pop()
            self.scan_error = (3, "")

        self.watch(10, {2: fail, 6: lambda: setattr(self, "scan_error", None), 10: self.clients.clear})
        self.assertEqual(self.snapshots[8], self.original)
        self.assertIn(3259780, self.mapping(10))
        self.assertEqual(len(self.errors), 2)
        self.assertIn("More than one Steam client", self.errors[0])
        self.assertIn("pgrep exit 3", self.errors[1])

    def test_five_minute_fallback_even_if_there_were_no_watched_changes(self):
        self.clients.clear()
        self.watch(300)
        self.assertEqual(self.read.call_count, 2)
        self.assertEqual(set(self.scans), set(range(0, 301, 10)))
        self.assertEqual(len(list(Path(sp.BACKUPS).glob("config.vdf.*"))), 1)

    def test_stale_rejection_does_not_stop_replacement_even_if_old_log_grows(self):
        self.log.write_text(self.bad)

        def replace():
            self.clients[:] = [300]
            self.starts[300] = "Thu Dec 17 00:00:00 2026"

        self.watch(8, {2: replace, 4: lambda: self.log.write_text(self.bad + "[x] more\n"),
                       6: lambda: self.log.write_text(self.good.replace("00:00:00", "00:00:06"))})
        self.assertEqual((self.signals, self.opens), ([], []))
        self.assertEqual(self.snapshots[8], self.original)
        self.assertEqual(self.notifications, [0])
        self.assertIn("Repair", sp.guard_warning())  # a later good log cannot acknowledge a problem

    def test_old_log_at_watcher_start_or_unknown_process_never_authorizes_stop(self):
        self.log.write_text(self.bad)
        self.starts[400] = "invalid"
        for self.clients in ([200], [300], [400], [100, 200]):
            self.assertEqual(sp.cmd_guard(), 1)
        self.assertEqual(self.notifications, [0])
        self.assertIn("writing client is unknown", self.errors[0])

    def unseen_writer(self, restart):
        # At t=0 no client. B starts just after the scan. A starts too,
        # rejects its tools at t=1 and exits. Only B survives to t=2.
        self.clients.clear()
        self.log.write_text("")
        self.starts[200] = "Thu Dec 17 00:00:00 2026"
        def leave():
            self.log.write_text(self.bad.replace("00:00:00", "00:00:01").replace("[x]", "[2026-12-17 00:00:01]"))
            self.clients[:] = [200]
        if restart:
            self.watch(0)
            self.now = 2
            leave()
            self.watch(24)
        else:
            self.watch(24, {2: leave})
        self.assertEqual(self.clients, [200])
        self.assertEqual(self.notifications, [2])
        self.assertIn("Repair", sp.guard_warning())
        self.assertEqual(self.snapshots[24], self.snapshots[0])

    def test_unseen_log_writer_and_surviving_silent_client(self):
        self.unseen_writer(False)

    def test_unseen_log_writer_and_surviving_silent_client_after_restart(self):
        self.unseen_writer(True)

    def test_rejection_after_a_large_burst_beats_early_success(self):
        def late():
            with self.log.open("a") as f:
                f.write("x" * 75000 + "\n[x] Ignoring tool proton-macos because of platform\n")
        self.watch(18, {2: late})
        self.assertEqual(sp.session_state(), "ignored")
        self.assertEqual(self.notifications, [2])
        self.assertEqual(sp.cmd_guard(), 1)

    def test_log_rollover_followed_by_success_does_not_hide_the_replacement(self):
        self.clients.clear()
        self.log.write_text("")
        def two_starts():
            fresh = self.log.with_suffix(".new")
            fresh.write_text(self.bad.replace("00:00:00", "00:00:01") +
                             self.good.replace("00:00:00", "00:00:02"))
            fresh.replace(self.log)
            self.clients[:] = [200]
        self.watch(16, {2: two_starts})
        self.assertEqual(self.notifications, [2])
        self.assertEqual(sp.cmd_guard(), 1)

    def test_truncated_log_regrown_in_place_cannot_hide_a_rejection_before_old_end(self):
        for surviving in (False, True):
            self.clients.clear()
            self.now = 0
            self.log.write_text(self.good + "[x] previous observations\n" * 12)
            inode, size = self.log.stat().st_ino, self.log.stat().st_size
            def replace():
                next_client = self.good.replace("00:00:00", "00:00:02") if surviving else ""
                self.log.write_text(self.bad.replace("00:00:00", "00:00:01") + next_client +
                                    "[x] new observations\n" * 30)
                if surviving:
                    self.clients.append(200)
            self.watch(18, {2: replace})
            self.assertEqual(self.log.stat().st_ino, inode)
            self.assertLess(self.log.read_text().index("Ignoring tool"), size)
            self.assertGreater(self.log.stat().st_size, size)
            self.assertEqual(sp.cmd_guard(), 1)
            self.assertTrue(sp.guard_warning())
            Path(sp.warning_path()).unlink()
        self.assertEqual(self.notifications, [2, 2])

    def test_append_after_repair_does_not_replay_an_acknowledged_rejection(self):
        self.clients[:] = [200]
        self.now = 2
        self.log.write_text(self.bad)
        def register():
            with self.log.open("a") as f:
                f.write(self.good.replace("00:00:00", "00:00:03"))
        self.watch(16, {4: register})
        self.assertFalse(sp.guard_warning())

    def test_rejected_writer_exits_before_any_pid_can_be_observed(self):
        self.clients.clear()
        self.log.write_text("")
        self.watch(14, {2: lambda: self.log.write_text(self.bad)})
        self.assertEqual(self.notifications, [2])
        self.assertTrue(sp.guard_warning())
        self.assertIn(3259780, self.mapping(2))

    def test_ambiguous_headers_beyond_four_mib_warn_and_incomplete_history_is_unknown(self):
        self.now = 2
        self.log.write_text(self.bad + "x" * (5 << 20) + "\n" + self.good.replace("00:00:00", "00:00:02"))
        self.watch(8)
        self.assertEqual(self.notifications, [2])
        # A bounded scan cannot certify an earlier header it never reached.
        self.log.write_text("x" * 401 + "\n" + self.good.replace("00:00:00", "00:00:02"))
        with mock.patch.object(sp, "LOG_LIMIT", 400):
            self.assertTrue(sp.startup_problem(self.clients, False))

    def test_record_split_across_blocks_and_first_new_byte(self):
        bad = "Ignoring tool macos-native because platform\n"
        self.log.write_text(self.good + "x" * ((1 << 20) - len(self.good) - 5) + bad[:9])
        def complete():
            with self.log.open("a") as f:
                f.write(bad[9:])
        self.watch(12, {2: complete})
        self.assertEqual(sp.session_state(), "ignored")
        self.assertEqual(self.notifications, [2])

    def test_one_shot_same_pid_rechecks_a_changed_log_after_maintenance(self):
        with mock.patch.object(sp, "guard_steam", side_effect=lambda: self.log.write_text(self.bad)):
            self.assertEqual(sp.cmd_guard(), 1)
        self.assertEqual(self.notifications, [0])

    def test_unavailable_discovery_blocks_writes_and_warns_even_without_a_log(self):
        self.scan_error = (3, "")
        self.log.unlink()
        self.watch(14)
        self.assertEqual(self.config.read_text(), self.original)
        self.assertEqual(self.notifications, [6])
        self.assertEqual(sp.cmd_guard(), 1)
        with self.repair_fixture():
            self.assertEqual(sp.cmd_status(), 1)
            self.assertTrue(sp.window_state()["guard_warning"])

    def test_missing_private_tools_never_register_by_default(self):
        self.log.write_text(self.bad)
        with mock.patch.object(sp, "TOOLS", []):
            self.assertEqual(sp.cmd_guard(), 1)
            self.assertEqual(sp.session_state(), "ignored")
            self.clients.clear()
            self.assertEqual(sp.cmd_guard(), 1)
        self.assertEqual(self.config.read_text(), self.original)
        self.assertTrue(sp.guard_warning())

    def test_realistic_single_rejection_is_indistinguishable_and_nonzero(self):
        self.log.write_text(self.bad)
        with self.assertRaises(SystemExit) as result:
            sp.main(["guard"])
        self.assertEqual(result.exception.code, 1)
        self.assertIn("Windows installs may be at risk", self.errors[0])
        self.assertIn("Quit Steam normally", self.errors[0])
        self.assertEqual(self.notifications, [0])
        self.read.assert_not_called()

    def test_exit_after_rejection_still_retries_mapping(self):
        self.log.write_text(self.bad)
        self.watch(16, {14: self.clients.clear})
        self.assertEqual(self.snapshots[12], self.original)
        self.assertIn(3259780, self.mapping(14))
        self.assertTrue(sp.guard_warning())

    def test_rapid_restarts_and_same_second_pid_reuse(self):
        def bounce():
            self.log.write_text(self.bad)
            self.clients[:] = [100]  # even ps would report the same start second
        self.watch(18, {2: bounce, 4: lambda: self.clients.append(200), 6: lambda: self.clients.pop(0),
                        8: lambda: self.log.write_text(self.good), 10: bounce, 16: self.clients.clear})
        self.assertEqual(self.notifications, [2])
        self.assertEqual(self.snapshots[14], self.original)
        self.assertIn(3259780, self.mapping(16))

    def test_late_healthy_registration_within_grace_is_quiet(self):
        self.log.unlink()
        self.watch(22, {4: lambda: self.log.write_text(self.good)})
        self.assertFalse(self.errors)
        self.assertFalse(sp.guard_warning())

    def test_new_header_without_tools_after_an_unseen_exit_warns(self):
        self.clients.clear()
        self.log.write_text("")
        self.watch(20, {2: lambda: self.log.write_text(self.header)})
        self.assertEqual(sp.session_state(), "no-tools")
        self.assertTrue(sp.guard_warning())
        self.assertEqual(len(self.notifications), 1)
        self.assertEqual(sp.cmd_guard(), 1)

    def test_incomplete_start_during_grace_does_not_disappear_on_exit(self):
        for header in (False, True):
            self.now = 0
            self.clients.clear()
            self.log.write_text("")
            def start():
                if header:
                    self.log.write_text(self.header)
                else:
                    self.log.unlink()
                self.clients[:] = [100]
            self.watch(20, {2: start, 4: self.clients.clear})
            self.assertTrue(sp.guard_warning())
            self.assertIn(3259780, self.mapping(4))
            Path(sp.warning_path()).unlink()
        self.assertEqual(len(self.notifications), 2)

    def short_handoff(self, first, reuse):
        self.clients.clear()
        self.log.write_text("")
        def start():
            self.clients[:] = [200]
            if first == "missing":
                self.log.unlink()
            else:
                text = self.good if first == "confirmed" else self.header
                self.log.write_text(text.replace("00:00:00", "00:00:02"))
        def handoff():
            next_pid = 200 if reuse else 300
            del self.starts[200]
            self.clients[:] = [next_pid]
            self.starts[next_pid] = "Thu Dec 17 00:00:04 2026"
            with self.log.open("a") as f:
                f.write(self.good.replace("00:00:00", "00:00:04"))
        self.watch(306, {2: start, 4: handoff, 16: self.clients.clear})
        self.assertEqual(sp.session_state(), "ok")
        self.assertEqual(self.snapshots[0], self.snapshots[14])
        self.assertEqual(self.notifications, [] if first == "confirmed" else [4])
        self.assertEqual(bool(sp.guard_warning()), first != "confirmed")

    def test_no_empty_scan_between_two_confirmed_starts(self):
        self.short_handoff("confirmed", False)

    def test_handoff_cannot_erase_an_incomplete_header(self):
        self.short_handoff("header", False)

    def test_handoff_cannot_erase_a_missing_registration(self):
        self.short_handoff("missing", False)

    def test_observable_pid_reuse_cannot_erase_an_incomplete_start(self):
        self.short_handoff("header", True)

    def mapping_start(self, after, end):
        # Start after the idle scan, during the cache read, just before
        # publication or during the exchange. The only positive scan may
        # be nested in the write that it prevented or interrupted.
        self.clients.clear()
        self.log.write_text("")
        swap = sp.exchange_files
        prepare = sp.stage_settings
        query = sp.steam_pids
        seen = []
        def start(point):
            if point == after and not self.now:
                self.clients[:] = [100]
        def read():
            start("cache")
            return self.games.copy()
        def stage(name, text):
            result = prepare(name, text)
            if name == "config.vdf":
                start("stage")
            return result
        def exchange(left, right):
            swap(left, right)
            start("exchange")
        def observe():
            pids = query()
            if pids == [100]:
                seen.append(self.now)
            if len(self.scans) == 1:
                start("idle")
            return pids
        def transition():
            self.assertIn(0, seen)
            if end == "exit":
                self.clients.clear()
            elif end == "replaced":
                self.clients[:] = [200]
                self.log.write_text(self.good.replace("00:00:00", "00:00:02"))
            else:
                self.log.write_text(self.good)
        self.read.side_effect = read
        with mock.patch.object(sp, "steam_pids", observe), mock.patch.object(sp, "stage_settings", stage), \
                mock.patch.object(sp, "exchange_files", exchange):
            self.watch(18, {2: transition, 14: self.clients.clear})
        if after != "exchange":
            self.assertEqual(self.snapshots[0], self.original)
        else:
            # The client first appeared in the unclosable interval
            # around exchange. Do not attempt a live rollback.
            self.assertIn(3259780, self.mapping(0))
        if end != "exit":
            self.assertEqual(self.snapshots[12], self.snapshots[0])
        self.assertIn(3259780, self.mapping(2 if end == "exit" else 14))
        self.assertFalse(sp.pending_builds())
        self.assertEqual(self.notifications, [] if end == "late" else [2])
        self.assertEqual(bool(sp.guard_warning()), end != "late")

    def test_short_client_first_seen_in_mapping_check(self):
        self.mapping_start("idle", "exit")

    def test_handoff_after_client_appears_in_cache_read(self):
        self.mapping_start("cache", "replaced")

    def test_handoff_after_mapping_staged(self):
        self.mapping_start("stage", "replaced")

    def test_short_client_detected_after_publication(self):
        self.mapping_start("exchange", "exit")

    def test_late_registration_of_client_seen_in_mapping_is_quiet(self):
        self.mapping_start("cache", "late")

    def burst(self, first):
        self.clients.clear()
        self.log.write_text("")
        def starts():
            self.clients[:] = [200]
            self.log.write_text(first + self.good.replace("00:00:00", "00:00:01")
                                + self.good.replace("00:00:00", "00:00:02"))
        self.watch(20, {2: starts, 16: self.clients.clear})
        self.assertEqual(self.snapshots[14], self.snapshots[0])
        self.assertEqual(sp.session_state(), "ok")

    def test_three_starts_in_one_poll_cannot_hide_first_incomplete_start(self):
        self.burst(self.header)
        self.assertEqual(self.notifications, [2])
        self.assertTrue(sp.guard_warning())

    def test_three_fully_registered_starts_in_one_poll_stay_quiet(self):
        self.burst(self.good)
        self.assertFalse(self.notifications)
        self.assertFalse(sp.guard_warning())

    def test_excessive_burst_fails_closed_even_with_positive_last_headers(self):
        self.burst(self.good * 31)
        self.assertEqual(self.notifications, [2])
        self.assertIn("too many starts", self.errors[0])

    def test_short_start_during_rollback_check(self):
        self.clients.clear()
        self.log.write_text("")
        swap = sp.exchange_files
        def race(left, right):
            if not self.now:
                self.config.write_text(self.original.replace("original", "newer"))
                self.clients[:] = [100]
            swap(left, right)
        with mock.patch.object(sp, "exchange_files", race):
            self.watch(16, {2: self.clients.clear})
        self.assertIn("newer", self.snapshots[2])
        self.assertFalse(sp.pending_builds())
        self.assertIn(3259780, self.mapping(2))
        self.assertEqual(self.notifications, [2])
        self.assertIn(sp.INCOMPLETE_START, self.errors[-1])

    def test_only_tool_repair_check_observes_short_start(self):
        self.log.write_text("")
        query = sp.steam_pids
        def observe():
            result = query()
            self.clients.clear()
            return result
        with mock.patch.object(sp, "steam_pids", observe), mock.patch.object(
                sp, "tools_installed", side_effect=lambda: bool(self.scans)):
            self.watch(10)
        self.assertEqual(self.notifications, [0])
        self.assertTrue(sp.guard_warning())
        self.assertIn(3259780, self.mapping(0))

    def test_one_shot_client_appearing_during_cache_read(self):
        self.clients.clear()
        self.log.write_text("")
        def start():
            self.clients[:] = [100]
            return self.games.copy()
        self.read.side_effect = start
        self.assertEqual(sp.cmd_guard(), 1)
        self.assertEqual(self.config.read_text(), self.original)
        self.assertEqual(self.notifications, [0])
        self.assertTrue(sp.guard_warning())

    def test_same_pid_with_new_start_and_no_log_after_a_healthy_client(self):
        self.watch(18, {2: lambda: self.starts.update({100: self.starts[200]}), 6: self.clients.clear})
        self.assertEqual(self.notifications, [6])
        self.assertTrue(sp.guard_warning())
        self.assertEqual(self.snapshots[4], self.original)
        self.assertIn(3259780, self.mapping(6))

    def test_replacement_after_a_long_healthy_session_gets_its_own_registration_grace(self):
        def handoff():
            self.clients[:] = [200]
            self.starts[200] = "Thu Dec 17 00:00:10 2026"
        self.watch(24, {10: handoff, 14: lambda: self.log.write_text(self.good.replace("00:00:00", "00:00:10")),
                        20: self.clients.clear})
        self.assertFalse(self.notifications)
        self.assertFalse(sp.guard_warning())
        self.assertEqual(self.snapshots[18], self.original)
        self.assertIn(3259780, self.mapping(20))

    def reused_during_discovery(self, empty):
        self.log.write_text(self.header)
        query, birth = sp.steam_pids, sp.client_start
        lookups = []
        def observed():
            pids = query()
            if self.now == 2 and self.starts[100] != self.starts[200]:
                self.starts[100] = self.starts[200]
                with self.log.open("a") as f:
                    f.write(self.good.replace("00:00:00", "00:00:02"))
                if empty:
                    return []  # old scan, new PID holder before the status check
            return pids
        def identity(pid):
            if not empty and self.now == 2 and 2 not in lookups:
                lookups.append(2)
                raise PermissionError("start unavailable on first lookup")
            lookups.append(self.now)
            return birth(pid)
        with mock.patch.object(sp, "steam_pids", observed), mock.patch.object(sp, "client_start", identity):
            self.watch(18, {14: self.clients.clear})
        self.assertEqual(self.snapshots[12], self.original)
        self.assertIn(3259780, self.mapping(14))
        self.assertEqual(self.notifications, [2 if empty else 4])
        self.assertTrue(sp.guard_warning())

    def test_no_second_birth_lookup_can_override_an_unconfirmed_handoff(self):
        self.reused_during_discovery(False)

    def test_empty_scan_never_rechecks_a_departed_clients_pid_against_a_successor(self):
        self.reused_during_discovery(True)

    def interrupted_switch(self, once, observation):
        self.clients.clear()
        self.log.write_text("")
        first, second = self.root / "root-switch", self.root / "bundle-switch"
        first.write_text("keep this line" + chr(10))
        second.write_text(sp.SWITCH + " linux" + chr(10))
        query = sp.steam_pids
        def scan():
            query()
            return [100] if len(self.scans) == observation else []
        with mock.patch.object(sp, "SWITCH_FILES", [str(first), str(second)]), mock.patch.object(
                sp, "switch_state", real_switch_state), mock.patch.object(sp, "steam_pids", scan):
            if once:
                self.assertEqual(sp.cmd_guard(), 1)
            else:
                self.watch(0)
            self.assertTrue(first.read_text().startswith("keep this line"))
            self.assertEqual(self.notifications, [0])
            self.assertTrue(sp.guard_warning())

    def test_only_second_one_shot_scan_sees_unprotected_start(self):
        self.interrupted_switch(True, 2)

    def test_only_inner_platform_check_sees_unprotected_start(self):
        self.interrupted_switch(False, 2)

    def test_only_platform_prepublication_scan_sees_unprotected_start(self):
        self.interrupted_switch(False, 3)

    def test_only_platform_postpublication_scan_sees_unprotected_start(self):
        self.interrupted_switch(False, 4)

    def split_start(self, mode):
        self.clients.clear()
        self.log.write_text("")
        query = sp.steam_pids
        def start():
            self.log.write_text(self.header.replace("00:00:00", "00:00:01"))
        def inspect():
            if self.now == 2 and not self.clients:
                # One header in the checkpoint. More bytes are visible
                # in registration() during this same discovery call.
                if mode == "late":
                    self.clients[:] = [100]
                    with self.log.open("a") as f:
                        f.write(self.good[len(self.header):])
                else:
                    self.clients[:] = [200]
                    with self.log.open("a" if mode == "append" else "w") as f:
                        f.write(self.good.replace("00:00:00", "00:00:02"))
            return query()
        with mock.patch.object(sp, "steam_pids", inspect):
            self.watch(20, {2: start, 14: self.clients.clear})
        self.assertEqual(self.snapshots[12], self.snapshots[0])
        self.assertEqual(self.notifications, [] if mode == "late" else [4])
        self.assertEqual(bool(sp.guard_warning()), mode != "late")

    def test_incomplete_header_then_new_registration_during_process_scan(self):
        self.split_start("append")

    def test_incomplete_header_then_log_rewritten_during_process_scan(self):
        self.split_start("overwrite")

    def test_registration_completes_during_process_scan(self):
        self.split_start("late")

    def test_only_tool_file_check_observes_unprotected_client(self):
        self.clients.clear()
        self.log.write_text("")
        query = sp.steam_pids
        def scan():
            query()
            return [100] if len(self.scans) == 2 else []
        def simulate_repair(missing_only, running=None):
            self.assertTrue(missing_only)
            self.assertTrue((running or sp.steam_running)())
            return None
        with mock.patch.object(sp, "steam_pids", scan), mock.patch.object(
                sp, "tools_installed", return_value=False), mock.patch.object(sp, "install_tools", simulate_repair):
            self.watch(0)
        self.assertEqual(self.notifications, [0])
        self.assertTrue(sp.guard_warning())

    def test_repaired_incomplete_start_stays_acknowledged_at_the_next_healthy_start(self):
        self.clients.clear()
        self.log.write_text("")
        def repair():
            self.assertTrue(sp.guard_warning())
            with self.repair_fixture():
                sp.cmd_setup(False)
            self.assertFalse(sp.guard_warning())
        def healthy():
            self.starts[200] = "Thu Dec 17 00:00:06 2026"
            self.clients[:] = [200]
            with self.log.open("a") as f:
                f.write(self.good.replace("00:00:00", "00:00:06"))
        self.watch(18, {2: lambda: self.log.write_text(self.header), 4: repair, 6: healthy, 14: self.clients.clear})
        self.assertEqual(self.notifications, [2])
        self.assertFalse(sp.guard_warning())

    def test_nested_repair_warning_retries_even_when_the_client_looked_healthy(self):
        self.clients.clear()
        first, second = self.root / "root-switch", self.root / "bundle-switch"
        complete = sp.SWITCH + " linux" + chr(10)
        first.write_text("fixture" + chr(10))
        second.write_text(complete)
        query, warn = sp.steam_pids, sp.warn_startup
        def scan():
            query()
            return [100] if len(self.scans) == 2 else []
        def denied(reason):
            if not self.now:
                raise PermissionError("blocked marker")
            warn(reason)
        with mock.patch.object(sp, "SWITCH_FILES", [str(first), str(second)]), mock.patch.object(
                sp, "switch_state", real_switch_state), mock.patch.object(
                sp, "steam_pids", scan), mock.patch.object(sp, "warn_startup", denied):
            # Outside correction removes the reason for any further
            # maintenance. The original warning must still be delivered.
            self.watch(12, {2: lambda: first.write_text(complete)})
        self.assertEqual(self.notifications, [2])
        self.assertTrue(sp.guard_warning())
        self.assertTrue(any("blocked marker" in e for e in self.errors))
        self.assertIn(3259780, self.mapping(2))

    def test_stale_header_while_idle_does_not_raise_a_new_warning(self):
        self.clients.clear()
        self.log.write_text(self.header)
        def append():
            with self.log.open("a") as f:
                f.write("[x] ordinary unrelated line\\n")
        self.watch(20, {2: append})
        self.assertFalse(self.notifications)
        self.assertFalse(sp.guard_warning())

    def test_silent_start_without_a_file_event_is_reported_and_defers_mapping(self):
        self.log.unlink()
        self.clients.clear()
        self.watch(20, {2: lambda: self.clients.append(100)})
        self.assertEqual(self.notifications, [16])
        self.assertTrue(sp.guard_warning())

    def test_missing_log_and_late_rejection_survive_restart(self):
        self.log.unlink()
        self.watch(6)
        self.assertEqual(self.notifications, [6])
        self.watch(22, {10: lambda: self.log.write_text(self.bad)})
        self.assertEqual(self.notifications, [6])
        self.assertTrue(sp.guard_warning())

    def test_offline_repair_clears_warning_only_after_success(self):
        self.log.write_text(self.bad)
        self.assertEqual(sp.cmd_guard(), 1)
        self.clients.clear()
        self.games[3259780]["name"] = "fixture"
        with mock.patch.multiple(sp, steam_ready=lambda: None, cmd_tools=mock.DEFAULT, installed_apps=lambda: [],
                                 write_switch=mock.DEFAULT, hooked_apps=lambda: []):
            sp.cmd_setup(False)
        self.assertFalse(sp.guard_warning())
        self.clients[:] = [200]
        self.now = 2
        self.log.write_text(self.bad.replace("00:00:00", "00:00:02"))
        self.watch(4)
        self.assertEqual(self.notifications, [0, 2])

    def test_repaired_client_with_stale_rejection_gets_time_to_register(self):
        self.clients[:] = [200]
        self.log.write_text(self.bad)
        self.now = 2
        self.watch(20, {4: lambda: self.log.write_text(self.good.replace("00:00:00", "00:00:03"))})
        self.assertFalse(sp.guard_warning())

    def test_new_rejection_and_registration_in_one_poll_still_warn(self):
        self.log.write_text("")
        self.watch(14, {2: lambda: self.log.write_text(self.bad + self.good.replace("00:00:00", "00:00:01"))})
        self.assertEqual(self.notifications, [2])
        self.assertTrue(sp.guard_warning())

    def test_rejection_during_failed_discovery_does_not_disappear(self):
        self.log.write_text(self.bad)
        self.scan_error = (3, "")
        def next_start():
            self.log.write_text(self.good)
            self.scan_error = None
        self.watch(16, {2: next_start})
        self.assertEqual(self.notifications, [0])
        self.assertTrue(sp.guard_warning())

    def test_one_shot_rechecks_a_new_client_and_reports_unavailable_tools(self):
        self.clients.clear()
        self.log.write_text(self.bad)
        def start(cmd, **kwargs):
            if cmd[0] == "pgrep" and len(self.scans) == 1:
                self.clients[:] = [100]
            return self.run_client(cmd, **kwargs)
        with mock.patch.object(sp.subprocess, "run", start):
            self.assertEqual(sp.cmd_guard(), 1)
        self.assertEqual(self.notifications, [0])
        Path(sp.warning_path()).unlink()
        self.clients.clear()
        with mock.patch.multiple(sp, tools_installed=lambda: False, install_tools=lambda **kw: None):
            self.assertEqual(sp.cmd_guard(), 1)
        self.assertIn("tools are missing", self.errors[-1])

    def test_one_shot_warns_on_rejection_even_when_switch_repair_fails(self):
        self.log.write_text(self.bad)
        with mock.patch.object(sp, "switch_state", return_value=[None, None]), \
                mock.patch.object(sp, "write_switch", side_effect=PermissionError):
            self.assertEqual(sp.cmd_guard(), 1)
        self.assertTrue(sp.guard_warning())
        self.assertEqual(self.notifications, [0])

    def test_repair_does_not_acknowledge_a_concurrent_config_or_preference_edit(self):
        self.clients.clear()
        self.games[3259780]["name"] = "fixture"
        sp.warn_startup("unverified")
        for path in (self.config, self.choices):
            def change():
                if path == self.config:
                    path.write_text(self.original.replace("original", "concurrent"))
                else:
                    path.write_text('{"42":"native"}')
            with mock.patch.multiple(sp, steam_ready=lambda: None, cmd_tools=change, installed_apps=lambda: [],
                                     write_switch=mock.DEFAULT, hooked_apps=lambda: []), self.assertRaises(SystemExit):
                sp.main(["setup"])
            self.assertTrue(sp.guard_warning())
            self.assertIn("concurrent", self.config.read_text())
        self.assertEqual(sp.read_choices(), {42: "native"})

    @contextlib.contextmanager
    def repair_fixture(self):
        self.clients.clear()
        self.games[3259780]["name"] = "new title"
        with mock.patch.multiple(sp, steam_ready=lambda: None, cmd_tools=mock.DEFAULT, installed_apps=lambda: [],
                                 write_switch=mock.DEFAULT, hooked_apps=lambda: [], running_games=lambda: []), \
                mock.patch.object(sp.os, "access", return_value=True):
            yield

    def test_repair_twice_and_status_preserve_foreign_mapping_and_options(self):
        with self.repair_fixture():
            self.games[42] = dict(self.games[3259780], name="old title")
            custom = '"custom" "config" "keep" "priority" "922"'
            self.config.write_text(self.original.replace('"other" "config" "keep"', custom))
            sp.warn_startup("unverified")
            for _ in range(2):
                sp.main(["setup"])
                self.assertFalse(sp.guard_warning())
                self.assertIn(custom, self.config.read_text())
                self.assertEqual(sp.current_mapping()[42], "custom")
                self.assertEqual(sp.cmd_status(), 0)

    def test_status_agrees_with_setup_on_missing_manifest_switch_and_custom_default(self):
        tools = self.root / "local-tools"
        for t in sp.TOOLS:
            folder = tools / t
            folder.mkdir(parents=True)
            for name in ("run", "toolmanifest.vdf", "compatibilitytool.vdf"):
                (folder / name).write_text("inert marker")
            (folder / "run").chmod(0o700)
        with self.repair_fixture(), mock.patch.multiple(sp, TOOLS_DIR=str(tools), tools_installed=real_tools_installed):
            self.config.write_text(self.original.replace('"proton-macos"', '"custom" "config" "user"'))
            for _ in range(2):
                sp.main(["setup"])
                self.assertEqual(sp.current_mapping()[0], "custom")
                self.assertEqual(sp.cmd_status(), 0)
                self.assertTrue(sp.window_state()["set_up"])
            with mock.patch.object(sp, "switch_state", return_value=[None, "linux"]):
                self.assertEqual(sp.cmd_status(), 1)
                self.assertFalse(sp.window_state()["set_up"])
                self.assertIn("incomplete", sp.window_state()["guard_warning"])
            (tools / sp.PROTON / "toolmanifest.vdf").unlink()
            with mock.patch.object(sp, "install_tools", return_value=None) as repair:
                self.assertEqual(sp.cmd_guard(), 1)
                repair.assert_called_once_with(missing_only=True, running=mock.ANY)
            self.assertEqual(sp.cmd_status(), 1)
            self.assertFalse(sp.window_state()["set_up"])
            self.assertIn("incomplete", sp.window_state()["guard_warning"])

    def test_custom_mapping_appearing_after_preflight_is_preserved(self):
        mapper = sp.cmd_map
        changed = self.original.replace('"42"', '"3259780" { "name" "racing-tool" "config" "private" } "42"')
        def race(*args, **kwargs):
            self.config.write_text(changed)
            return mapper(*args, **kwargs)
        with self.repair_fixture(), mock.patch.object(sp, "cmd_map", race):
            sp.main(["setup"])
        self.assertEqual(self.config.read_text(), changed)

    def test_new_warning_during_repair_survives_exit_before_the_final_check(self):
        def startup():
            self.clients.append(100)
            self.log.write_text(self.bad)
            self.assertEqual(sp.cmd_guard(), 1)
            self.clients.clear()
        with self.repair_fixture():
            sp.warn_startup("earlier")
            with mock.patch.object(sp, "cmd_tools", startup), self.assertRaises(SystemExit):
                sp.main(["setup"])
            self.assertEqual(self.notifications, [0, 0])
            self.assertTrue(sp.guard_warning())
            self.assertEqual(sp.cmd_status(), 1)
            sp.main(["setup"])
            self.assertFalse(sp.guard_warning())

    def test_broken_choices_and_rejection_without_latch_are_visible(self):
        with self.repair_fixture():
            self.choices.write_text('{"3259780":')
            self.assertEqual(sp.cmd_status(), 1)
            self.assertEqual(sp.window_state()["guard_warning"], sp.BAD_CHOICES)
            self.choices.unlink()
            self.clients.append(100)
            self.log.write_text(self.bad)
            self.assertFalse(sp.guard_warning())
            self.assertEqual(sp.cmd_status(), 1)
            self.assertEqual(sp.window_state()["guard_warning"], sp.GUARD_WARNING)

    def test_repeated_or_distant_headers_during_one_client_lifetime_are_ambiguous(self):
        self.now = 2
        for middle in (self.good.replace("00:00:00", "00:00:01"), "f" * (1 << 20) + "\n"):
            self.log.write_text(self.bad + middle + self.good.replace("00:00:00", "00:00:02"))
            self.watch(16)
            self.assertTrue(sp.guard_warning())
            Path(sp.warning_path()).unlink()
            self.now = 2
        self.assertEqual(self.notifications, [2, 2])

    def test_legacy_hook_race_keeps_the_new_edit(self):
        self.clients.clear()
        cfg = self.root / "userdata/123/config/localconfig.vdf"
        cfg.parent.mkdir(parents=True)
        original = LOCALCONFIG.replace("-novid", "steamplay-launch %command% -novid")
        cfg.write_text(original)
        raced = original.replace("1763000000", "later setting")
        swap = sp.exchange_files
        def change(stage, path):
            if cfg.read_text() == original:
                cfg.write_text(raced)
                self.clients.append(100)
            swap(stage, path)
        with mock.patch.object(sp, "exchange_files", change), self.assertRaises(OSError):
            sp.unhook([500])
        self.assertIn("keep-launch-options", sp.pending_builds())
        backup = next(Path(sp.BACKUPS).glob("previous-localconfig.vdf.*"))
        self.assertEqual(backup.read_text(), raced)
        self.clients.clear()
        marker = Path(sp.replacement_marker("launch-options"))
        other = self.root / "userdata/456/config/localconfig.vdf"
        other.parent.mkdir(parents=True)
        other.write_text(LOCALCONFIG)
        later = cfg.stat().st_mtime_ns + 3_000_000_000
        os.utime(other, ns=(later, later))
        with self.assertRaisesRegex(SystemExit, "affected Steam user"):
            sp.main(["recover", "--keep-launch-options"])
        self.assertTrue(marker.exists())
        self.assertEqual(other.read_text(), LOCALCONFIG)
        cfg.write_text('"UserLocalConfigStore" { "apps" { "42"')
        later += 3_000_000_000
        os.utime(cfg, ns=(later, later))
        with self.assertRaisesRegex(SystemExit, "Check localconfig"):
            sp.main(["recover", "--keep-launch-options"])
        self.assertTrue(marker.exists())
        self.assertEqual(backup.read_text(), raced)
        other.unlink()
        cfg.write_bytes(backup.read_bytes())
        parse = sp.vdf_parse
        def changing(text, spans):
            tree = parse(text, spans)
            cfg.write_text("changed after validation")
            return tree
        with mock.patch.object(sp, "vdf_parse", changing), self.assertRaisesRegex(SystemExit, "file changed"):
            sp.main(["recover", "--keep-launch-options"])
        self.assertTrue(marker.exists())
        cfg.write_bytes(backup.read_bytes())  # explicit offline selection
        sp.main(["recover", "--keep-launch-options"])
        sp.unhook([500])
        self.assertEqual(cfg.read_text(), raced.replace("steamplay-launch %command% ", ""))

    def test_legacy_hook_dispute_requires_manual_review_after_failed_rollback(self):
        self.clients.clear()
        cfg = self.root / "userdata/123/config/localconfig.vdf"
        cfg.parent.mkdir(parents=True)
        original = LOCALCONFIG.replace("-novid", "steamplay-launch %command% -novid")
        cfg.write_text(original)
        swap = sp.exchange_files
        def change(stage, path):
            if cfg.read_text() != original:
                raise PermissionError("restore denied")
            cfg.write_text(original.replace("1763000000", "user edit"))
            swap(stage, path)
        with mock.patch.object(sp, "exchange_files", change), self.assertRaises(OSError):
            sp.unhook([500])
        backup = next(Path(sp.BACKUPS).glob("previous-localconfig.vdf.*"))
        self.assertIn("user edit", backup.read_text())
        self.assertIn("keep-launch-options", sp.pending_builds())
        cfg.write_text(backup.read_text())
        sp.main(["recover", "--keep-launch-options"])
        self.assertFalse(sp.pending_builds())
        self.assertEqual(cfg.read_text(), backup.read_text())

    def test_prefer_succeeds_during_cache_read_and_wins(self):
        self.games[900] = WantedMapping.CACHE[203160]
        self.config.write_text(self.original.replace('"42"', '"900" { "name" "macos-native" } "42"'))

        def choose():
            self.read.side_effect = lambda: self.games.copy()
            sp.cmd_prefer(900, "proton")
            return self.games.copy()

        self.read.side_effect = choose
        self.watch(6, {2: self.clients.clear, 4: lambda: self.clients.append(200)})
        self.assertEqual(sp.read_choices(), {900: "proton"})
        self.assertEqual(self.mapping(2)[900]["name"], sp.PROTON)
        self.assertEqual(self.mapping(6)[900]["name"], sp.PROTON)
        self.assertIn(3259780, self.mapping(2))
        self.assertFalse(self.errors)

    def test_guard_preserves_custom_default_tool_options_and_priorities(self):
        self.games[900] = WantedMapping.CACHE[203160]
        self.choices.write_text('{"900":"proton"}')
        self.config.write_text(self.original.replace('"proton-macos"', '"other" "config" "preset"')
                               .replace('"42"', '"3259780" { "name" "custom" "config" "x" "priority" "900" } "42"'))
        self.watch(302, {2: self.clients.clear})
        self.assertEqual(self.mapping(302)[0], {"name": "other", "config": "preset"})
        self.assertEqual(self.mapping(302)[3259780], {"name": "custom", "config": "x", "priority": "900"})
        self.assertEqual(self.mapping(302)[900]["name"], sp.PROTON)

    def test_cache_replaced_mid_read_and_choice_changed_mid_swap(self):
        swap = sp.exchange_files
        self.games[900] = WantedMapping.CACHE[203160]

        def add_game():
            old = self.games.copy()
            self.games[123] = self.games[3259780]
            self.cache.write_bytes(b"new cache")
            self.read.side_effect = lambda: self.games.copy()
            return old

        def choose(stage, path):
            if not self.choices.exists():
                self.choices.write_text('{"900":"proton"}')
            swap(stage, path)

        self.read.side_effect = add_game
        with mock.patch.object(sp, "exchange_files", choose):
            self.watch(8, {2: self.clients.clear})
        self.assertEqual(self.snapshots[2], self.original)
        self.assertEqual(self.snapshots[4], self.original)
        self.assertIn(123, self.mapping(6))
        self.assertEqual(self.mapping(6)[900]["name"], sp.PROTON)
        self.assertEqual(len(self.errors), 2)

    def test_reopen_during_read_then_exit_without_further_file_changes(self):
        def reopen():
            self.clients.append(200)
            self.read.side_effect = lambda: self.games.copy()
            return self.games.copy()

        self.read.side_effect = reopen
        self.watch(6, {2: self.clients.clear, 4: self.clients.clear})
        self.assertEqual(self.snapshots[2], self.original)
        self.assertIn(3259780, self.mapping(4))
        self.assertFalse(self.signals)

    def test_read_denial_is_not_a_missing_platform_setting(self):
        self.clients.clear()
        first, second = self.root / "a.cfg", self.root / "b.cfg"
        original = b"user setting\r\n@sSteamCmdForcePlatformType windows\n"
        first.write_bytes(original)
        second.write_bytes(b"user option\n")
        real = open
        def denied(path, *args, **kwargs):
            if isinstance(path, (str, Path)) and Path(path) == first:
                raise PermissionError("unreadable, writable parent")
            return real(path, *args, **kwargs)
        with mock.patch.object(sp, "SWITCH_FILES", [str(first), str(second)]), \
                mock.patch.object(sp, "switch_state", real_switch_state):
            with mock.patch("builtins.open", denied):
                self.assertEqual(sp.cmd_guard(), 1)
            self.assertEqual(first.read_bytes(), original)
            self.assertEqual(second.read_bytes(), b"user option\n")
            self.assertEqual(sp.cmd_guard(), 0)
            self.assertEqual(sp.switch_state(), ["linux", "linux"])
            self.assertEqual(first.read_bytes(), original.replace(b"windows", b"linux"))
            self.assertEqual(second.read_bytes(), b"user option\n@sSteamCmdForcePlatformType linux\n")

    def test_intervening_switch_edit_survives_repair_and_retry(self):
        self.clients.clear()
        first, second = self.root / "a.cfg", self.root / "b.cfg"
        first.write_text("original\n")
        swap = sp.exchange_files
        def collision(stage, path):
            if first.read_text() == "original\n":
                first.write_text("newer\n")
            swap(stage, path)
        with mock.patch.object(sp, "SWITCH_FILES", [str(first), str(second)]), \
                mock.patch.object(sp, "switch_state", real_switch_state):
            with mock.patch.object(sp, "exchange_files", collision):
                self.assertEqual(sp.cmd_guard(), 1)
            self.assertEqual(first.read_text(), "newer\n")
            self.assertIn("keep-switch", sp.pending_builds())
            second.write_text("other\n")
            sp.main(["recover", "--keep-switch"])
            self.assertEqual(sp.cmd_guard(), 0)
            self.assertIn("newer", first.read_text())
            self.assertIn("other", second.read_text())
            self.assertEqual(sp.switch_state(), ["linux", "linux"])

    def test_simultaneous_external_config_edit_survives_swap_and_retry(self):
        swap = sp.exchange_files
        edited = self.original.replace("original", "concurrent")

        def race(stage, path):
            if self.now == 2 and not self.clients:
                self.clients.append(200)
                self.config.write_text(edited)
            swap(stage, path)

        with mock.patch.object(sp, "exchange_files", race):
            self.watch(8, {2: self.clients.clear, 6: self.clients.clear})
        # The competing edit was displaced *inside* the exchange. No
        # further writes while the new client is active. Recover on exit.
        self.assertEqual(self.snapshots[2], self.snapshots[4])
        self.assertIn('"concurrent"', self.snapshots[6])
        self.assertIn(3259780, self.mapping(6))
        self.assertFalse(sp.pending_builds())
        self.assertIn(edited, [p.read_text() for p in Path(sp.BACKUPS).glob("config.vdf.*")])
        self.assertIn(edited, [p.read_text() for p in Path(sp.BACKUPS).glob("previous-config.vdf.*")])
        self.assertEqual(len(self.errors), 2)
        self.assertIn("Quit Steam before retrying build recovery", self.errors[0])
        # The replacement never registered its tools. Preserve that
        # warning separately from the successful settings recovery.
        self.assertIn(sp.INCOMPLETE_START, self.errors[1])
        self.assertEqual(self.notifications, [6])

    def test_same_size_same_mtime_content_change_is_not_rolled_back(self):
        self.clients.clear()
        swap = sp.exchange_files

        def change(stage, path):
            swap(stage, path)
            stamp = self.config.stat().st_mtime_ns
            self.config.write_text(self.config.read_text().replace("original", "newvalue"))
            os.utime(self.config, ns=(stamp, stamp))

        with mock.patch.object(sp, "exchange_files", change):
            self.assertEqual(sp.cmd_guard(), 1)
        self.assertIn('"newvalue"', self.config.read_text())

    def test_another_writer_after_the_swap_is_not_rolled_back(self):
        swap = sp.exchange_files
        first = self.original.replace("original", "first")
        last = self.original.replace("original", "last")

        def race(stage, path):
            self.config.write_text(first)
            swap(stage, path)
            self.config.write_text(last)

        self.clients.clear()
        with mock.patch.object(sp, "exchange_files", race):
            self.assertEqual(sp.cmd_guard(), 1)
        self.assertEqual(self.config.read_text(), last)
        self.assertCountEqual([p.read_text() for p in Path(sp.BACKUPS).iterdir()], [first, self.original])
        self.assertTrue(sp.config_held())

    def test_busy_writer_and_transient_failure_retry_without_new_file_events(self):
        self.clients.clear()
        swap = sp.exchange_files

        def unavailable(stage, path):
            if self.now < 6:
                raise PermissionError("exchange refused")
            swap(stage, path)

        with mock.patch.object(sp, "exchange_files", unavailable):
            with sp.mapping_lock():
                self.assertEqual(sp.cmd_guard(), 1)  # non-blocking, no write
            self.watch(8)
        self.assertEqual(self.snapshots[4], self.original)
        self.assertIn(3259780, self.mapping(6))
        self.assertEqual(len(self.errors), 2)  # lock busy and one copy of the repeated failure
        self.assertEqual(len(list(Path(sp.BACKUPS).glob("previous-config.vdf.*"))), 1)
        self.assertEqual(len(list(Path(sp.BACKUPS).glob("config.vdf.*"))), 1)

    def test_retries_back_off_and_new_cache_bypasses_the_delay(self):
        self.clients.clear()
        attempts = []

        def unavailable():
            attempts.append(self.now)
            if self.now < 62:
                raise PermissionError("temporarily unreadable")
            return self.games.copy()

        self.read.side_effect = unavailable
        self.watch(64, {62: lambda: self.cache.write_bytes(b"ready")})
        self.assertEqual(attempts, [0, 2, 6, 14, 30, 60, 62])
        self.assertEqual(len(self.errors), 1)
        self.assertEqual(self.snapshots[60], self.original)
        self.assertIn(3259780, self.mapping(62))

    def test_invalid_stop_history_blocks_signals_but_allows_exit_mapping(self):
        self.log.write_text(self.bad)
        (self.root / "guard-stops.json").write_text("[]")
        self.watch(8, {4: self.clients.clear})
        self.assertEqual((self.signals, self.opens), ([], []))
        self.assertEqual((self.root / "guard-stops.json").read_text(), "[]")
        self.assertIn(3259780, self.mapping(4))

    def test_bad_choices_or_truncated_config_do_not_get_replaced(self):
        self.clients.clear()
        for bad in ('{"900":', '[]', '{"900":"oops"}', '{"900":"native","900":"proton"}',
                    '{"900":"native","0900":"proton"}'):
            self.choices.write_text(bad)
            self.assertEqual(sp.cmd_guard(), 1)
            self.assertEqual(self.config.read_text(), self.original)
            self.assertEqual(self.choices.read_text(), bad)
        self.choices.unlink()
        for bad in ("", self.original[:-2], self.original + ' "unfinished"', '"key" }', '"InstallConfigStore" "bad"'):
            self.config.write_text(bad)
            self.assertEqual(sp.cmd_guard(), 1)
            self.assertEqual(self.config.read_text(), bad)

    def test_ambiguous_start_second_and_later_rejection_cannot_authorize_stop(self):
        self.starts[100] = "Thu Dec 17 00:00:00 2026"
        self.log.write_text(self.bad.replace("[x]", "[2026-12-17 00:00:00]"))

        def append_rejection():
            with self.log.open("a") as f:
                f.write("[2026-12-17 00:00:01] Ignoring tool macos-native because of platform\n")

        self.watch(4, {2: append_rejection})
        self.assertEqual(self.notifications, [0])
        self.assertTrue(sp.guard_warning())

    def test_ambiguous_overlap_remains_ambiguous_after_exit_and_watch_restart(self):
        self.now = 2
        self.clients.append(200)
        self.starts[200] = "Wed Dec 16 23:59:58 2026"
        self.log.write_text(self.bad.replace("[x]", "[2026-12-17 00:00:01]"))
        self.watch(6, {4: lambda: self.clients.pop(0)})
        self.watch(308)
        self.assertEqual((self.signals, self.opens), ([], []))
        self.log.write_text(self.bad.replace("00:00:00", "00:05:08"))
        self.watch(310)
        self.assertEqual(self.notifications, [2])
        self.assertTrue(sp.guard_warning())

    def test_notification_unavailable_still_leaves_a_visible_warning(self):
        self.log.write_text(self.bad)
        def deny(cmd, **kwargs):
            if cmd[0] == "/usr/bin/osascript":
                raise PermissionError("no notification")
            return self.run_client(cmd, **kwargs)
        with mock.patch.object(sp.subprocess, "run", deny):
            self.watch(18)
        self.assertIn("Repair", sp.guard_warning())
        self.assertEqual(len(self.errors), 1)

    def test_overlap_before_any_status_survives_the_whole_heartbeat(self):
        self.clients.append(200)
        self.starts[200] = self.starts[100]
        self.log.write_text(self.header)
        self.watch(314, {2: lambda: self.clients.pop(0)})
        self.assertFalse(self.signals)
        self.assertFalse(self.opens)
        self.assertEqual(self.snapshots[314], self.original)

    def handoff_between_polls(self, early, restart=False):
        self.clients.append(200)
        self.starts[200] = "Wed Dec 16 23:59:58 2026"
        self.log.write_text(early)

        def leave():
            with self.log.open("a") as out:
                out.write(self.bad.replace("00:00:00", "00:00:01").replace("[x]", "[2026-12-17 00:00:01]"))
            self.clients.pop(0)  # the writer exits before the watcher can see the new header

        if restart:
            self.watch(0)
            leave()
            self.now = 2
            self.watch(306)
        else:
            self.watch(306, {2: leave})
        self.assertEqual((self.signals, self.opens), ([], []))
        self.assertEqual(self.clients, [200])
        self.log.write_text(self.bad.replace("00:00:00", "00:05:06"))
        self.watch(308)
        self.assertTrue(sp.guard_warning())
        self.assertEqual(self.notifications, [0])  # overlap itself deserves a warning

    def test_overlap_first_header_arrives_after_writer_exits(self):
        self.handoff_between_polls("")

    def test_overlap_with_older_session_and_rejection_between_polls(self):
        self.handoff_between_polls(self.good.replace("2026-12-17 00:00:00", "2026-12-16 23:59:50"))

    def test_watcher_restarted_before_first_observation_of_survivor(self):
        self.handoff_between_polls("", restart=True)

    def change_client_before_poll(self, reuse, restart=False):
        self.log.write_text("")

        def change():
            self.log.write_text(self.bad.replace("00:00:00", "00:00:01"))
            pid = 100 if reuse else 200
            self.clients[:] = [pid]
            self.starts[pid] = "Thu Dec 17 00:00:00 2026"

        if restart:
            self.watch(0)
            self.now = 2
            change()
            self.watch(306)
        else:
            self.watch(306, {2: change})
        self.assertEqual((self.signals, self.opens), ([], []))

    def test_new_header_and_replacement_between_polls_are_not_enough_to_stop(self):
        self.change_client_before_poll(False)

    def test_new_header_and_reused_pid_between_polls_are_not_enough_to_stop(self):
        self.change_client_before_poll(True)

    def test_sole_client_handoff_after_a_watcher_restart(self):
        self.change_client_before_poll(False, restart=True)

    def test_reused_pid_after_a_watcher_restart(self):
        self.change_client_before_poll(True, restart=True)

    def test_rejection_after_clean_exit_and_watcher_restart_still_warns(self):
        self.watch(2, {2: self.clients.clear})
        self.clients[:] = [200]
        self.now = 6
        self.log.write_text(self.bad.replace("00:00:00", "00:00:05"))
        self.watch(8)
        self.assertEqual(self.notifications, [6])
        self.assertTrue(sp.guard_warning())

    def overlap_during_mapping(self, where):
        self.clients.clear()
        self.starts[200] = self.starts[100]
        self.log.write_text("")
        stage, swap = sp.stage_settings, sp.exchange_files

        def start(at):
            if where == at and not self.now:
                self.clients[:] = [100, 200]

        def read():
            start("read")
            return self.games.copy()

        def prepare(name, text):
            result = stage(name, text)
            if name == "config.vdf":
                start("stage")
            return result

        def exchange(left, right):
            swap(left, right)
            start("swap")

        def leave():
            self.assertEqual(self.clients, [100, 200])
            self.log.write_text(self.bad.replace("00:00:00", "00:00:01"))
            self.clients.pop(0)

        self.read.side_effect = read
        with mock.patch.object(sp, "stage_settings", prepare), mock.patch.object(sp, "exchange_files", exchange):
            self.watch(306, {2: leave, 304: self.clients.clear})
        self.assertEqual((self.signals, self.opens), ([], []))
        if where == "swap":
            # Already published at the instant of overlap. No second
            # exchange until all clients close and the receipt matches.
            self.assertEqual(self.snapshots[302], self.snapshots[0])
            self.assertIn(3259780, self.mapping(302))
            self.assertFalse(sp.pending_builds())
        else:
            self.assertEqual(self.snapshots[302], self.original)
        self.assertIn(3259780, self.mapping(304))

    def test_overlap_seen_during_cache_read(self):
        self.overlap_during_mapping("read")

    def test_overlap_seen_in_pre_exchange_check(self):
        self.overlap_during_mapping("stage")

    def test_overlap_seen_in_post_exchange_check(self):
        self.overlap_during_mapping("swap")

    def test_healthy_overlap_and_failed_marker_write_cannot_authorize_a_later_stop(self):
        self.clients.append(200)
        self.starts[200] = self.starts[100]
        real_open = open
        def deny(path, *args, **kw):
            if path == sp.warning_path() and self.now < 10:
                raise PermissionError("cannot save warning")
            return real_open(path, *args, **kw)
        with mock.patch("builtins.open", deny):
            self.watch(18, {2: lambda: self.clients.pop(0), 6: lambda: self.log.write_text(self.bad),
                            8: self.clients.clear})
        self.assertEqual(self.notifications, [10])
        self.assertTrue(sp.guard_warning())
        self.assertIn(3259780, self.mapping(8))

    def test_missing_tools_and_switch_are_repaired_only_after_exit(self):
        self.log.write_text(self.header)
        with mock.patch.object(sp, "switch_state", side_effect=[[None, None], [None, None], ["linux", "linux"]]), \
                mock.patch.object(sp, "tools_installed", side_effect=[False, False, True]), \
                mock.patch.object(sp, "write_switch") as switch, mock.patch.object(sp, "install_tools") as tools:
            self.assertEqual(sp.cmd_guard(), 1)
            tools.assert_not_called()
            switch.assert_not_called()
            self.assertEqual(self.config.read_text(), self.original)
            self.clients.clear()
            self.assertEqual(sp.cmd_guard(), 1)  # the warning still needs Repair
        switch.assert_called_once_with("linux", running=mock.ANY)
        tools.assert_called_once_with(missing_only=True, running=mock.ANY)
        self.assertTrue(sp.guard_warning())
        self.assertIn(3259780, sp.current_mapping())

    def test_stale_success_cannot_clear_a_warning(self):
        sp.warn_startup("unverified")
        self.clients[:] = [200]
        self.watch(12)
        self.assertTrue(sp.guard_warning())

    def test_natural_exit_during_notification_does_not_relaunch(self):
        self.log.write_text(self.bad)
        def natural_exit(cmd, **kwargs):
            if cmd[0] == "/usr/bin/osascript":
                self.clients.clear()
            return self.run_client(cmd, **kwargs)
        with mock.patch.object(sp.subprocess, "run", natural_exit):
            self.assertEqual(sp.cmd_guard(), 1)
        self.assertEqual(self.notifications, [0])

    def test_transient_identity_error_and_late_healthy_status(self):
        started = self.starts.pop(100)
        self.watch(16, {4: lambda: self.starts.update({100: started})})
        self.assertFalse(self.notifications)
        self.assertFalse(self.errors)

    def test_replacement_during_notification_is_not_targeted(self):
        self.log.write_text(self.bad)
        def change(cmd, **kwargs):
            if cmd[0] == "/usr/bin/osascript":
                self.clients[:] = [200]
                self.log.write_text(self.good)
            return self.run_client(cmd, **kwargs)
        with mock.patch.object(sp.subprocess, "run", change):
            self.watch(12)
        self.assertEqual(self.clients, [200])
        self.assertTrue(sp.guard_warning())

    def test_log_stat_denial_does_not_block_repair_or_mapping(self):
        self.clients.clear()
        stamp = sp.file_stamp

        def denied(path):
            if Path(path) == self.log:
                raise PermissionError
            return stamp(path)

        with mock.patch.object(sp, "file_stamp", denied), \
                mock.patch.object(sp, "switch_state", return_value=["linux", None]), \
                mock.patch.object(sp, "write_switch") as repair:
            self.watch(0)
        repair.assert_called_once_with("linux", running=mock.ANY)
        self.assertIn(3259780, self.mapping(0))

    def test_edit_only_the_requested_blocks_and_restore_an_explicit_preference(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        self.choices.write_text('{"900":"proton"}')
        untouched = '"Keep" "sample\\r\\q" // comment\r\n'
        self.config.write_text(self.original.replace('"Keep" "original"', untouched)
                               .replace('"42"', '"3259780" {} "900" { "name" "macos-native" "priority" "250" } "42"'))
        self.assertEqual(sp.cmd_guard(), 0)
        self.assertIn(untouched.encode(), self.config.read_bytes())
        self.assertEqual(sp.current_mapping()[900], sp.PROTON)
        self.assertEqual(sp.current_mapping()[3259780], sp.PROTON)
        self.assertEqual(sp.cmd_guard(), 0)
        self.assertEqual(len(list(Path(sp.BACKUPS).glob("config.vdf.*"))), 1)

    def test_missing_branch_prefer_auto_and_remove_are_reversible(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        self.config.write_text('"InstallConfigStore" { "Keep" "unchanged" }')
        sp.cmd_prefer(900, "proton")
        self.assertEqual((sp.current_mapping(), sp.read_choices()), ({900: sp.PROTON}, {900: "proton"}))
        sp.cmd_prefer(900, "auto")
        self.assertEqual((sp.current_mapping(), sp.read_choices()), ({900: sp.NATIVE}, {}))
        with sp.mapping_lock():
            sp.cmd_map({900: None}, quiet=True)
        self.assertEqual(sp.current_mapping(), {})
        self.assertIn('"Keep" "unchanged"', self.config.read_text())

    def test_malformed_cache_is_retried_even_without_a_stamp_change(self):
        self.clients.clear()
        self.read.side_effect = [struct.error("short cache"), self.games]
        self.watch(4)
        self.assertEqual(self.snapshots[0], self.original)
        self.assertIn(3259780, self.mapping(2))
        self.assertEqual(len(self.errors), 1)

    def test_interrupted_auto_keeps_a_recoverable_preference(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        sp.cmd_prefer(900, "proton")
        swap = sp.exchange_files
        boundary = []

        def capture(stage, path):
            if Path(path) == self.choices:
                boundary.append((self.config.read_bytes(), self.choices.read_bytes(), sp.unconfirmed_choices()))
                raise OSError("interrupted before removing the preference")
            swap(stage, path)

        with mock.patch.object(sp, "exchange_files", capture), self.assertRaises(OSError):
            sp.cmd_prefer(900, "auto")
        self.assertEqual(sp.current_mapping()[900], sp.PROTON)
        # Replay the exact disk state between the two swaps, without killing a process.
        config, choice, held = boundary[0]
        self.assertEqual(held, {900})
        self.config.write_bytes(config)
        self.choices.write_bytes(choice)
        (self.root / "unconfirmed-choice-900").touch()
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)
        self.watch(2)
        self.assertEqual(sp.read_choices(), {900: "proton"})
        self.assertEqual(self.mapping(0)[900]["name"], sp.NATIVE)
        sp.cmd_prefer(900, "proton")
        self.assertEqual(sp.current_mapping()[900], sp.PROTON)
        self.assertFalse(sp.unconfirmed_choices())

    def test_failed_preference_and_backup_writes_leave_both_files_alone(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        prior = self.original.replace('"42"', '"900" { "name" "macos-native" } "42"')
        self.config.write_text(prior)
        self.choices.write_text('{"900":"native"}')
        stage = sp.stage_settings
        for failing in ("previous-choices.json", "previous-config.vdf", "config.vdf"):
            def full(name, text):
                if name == failing:
                    raise OSError("disk full")
                return stage(name, text)
            with mock.patch.object(sp, "stage_settings", full), self.assertRaises(OSError):
                sp.cmd_prefer(900, "proton")
            self.assertEqual(self.config.read_text(), prior)
            self.assertEqual(sp.read_choices(), {900: "native"})
        self.choices.unlink()
        with mock.patch.object(sp, "exchange_files", side_effect=PermissionError), self.assertRaises(PermissionError):
            sp.cmd_prefer(900, "proton")
        self.assertFalse(self.choices.exists())
        self.assertEqual(self.config.read_text(), prior)

    def test_external_choice_edit_wins_at_the_swap_boundary(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        self.choices.write_text('{"900":"native"}')
        swap = sp.exchange_files

        def race(stage, path):
            if Path(path) == self.choices and self.choices.read_text() == '{"900":"native"}':
                self.choices.write_text('{"900":"native","42":"proton"}')
            swap(stage, path)

        with mock.patch.object(sp, "exchange_files", race), self.assertRaises(OSError):
            sp.cmd_prefer(900, "proton")
        self.assertEqual(sp.read_choices(), {900: "native", 42: "proton"})
        self.assertEqual(self.config.read_text(), self.original)

    def test_external_first_choice_save_while_rolling_back_is_restored(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        replace = sp.os.replace

        def race(path, failed):
            if Path(path) == self.choices:
                other = self.root / "other.json"
                other.write_text('{"42":"proton"}')
                replace(other, path)
            replace(path, failed)

        with mock.patch.object(sp, "exchange_files", side_effect=PermissionError), \
                mock.patch.object(sp.os, "replace", race), self.assertRaisesRegex(OSError, "Choose the build"):
            sp.cmd_prefer(900, "proton")
        self.assertEqual(sp.unconfirmed_choices(), {900})
        self.assertEqual(sp.read_choices(), {42: "proton"})
        self.assertEqual(self.config.read_text(), self.original)

    def test_recheck_after_last_scan_catches_a_custom_edit(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        self.choices.write_text('{"900":"native"}')

        def scan(cmd, **kwargs):
            if cmd[0] == "pgrep" and sp.current_mapping().get(900) == sp.PROTON:
                self.config.write_text(self.original.replace('"42"', '"900" { "name" "user-tool" } "42"'))
            return self.run_client(cmd, **kwargs)

        with mock.patch.object(sp.subprocess, "run", scan), self.assertRaises(OSError):
            sp.cmd_prefer(900, "proton")
        self.watch(300)
        self.assertEqual(sp.current_mapping()[900], "user-tool")
        self.assertEqual(sp.read_choices(), {900: "native"})

    def test_no_op_still_verifies_the_user_setting(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        sp.cmd_prefer(900, "proton")
        self.choices.write_text('{"900":"native"}')
        edits = sp.mapping_edits

        def custom(text, choices, guard):
            result = edits(text, choices, guard)
            self.assertEqual(result[1], text)
            self.config.write_text(text.replace(sp.PROTON, "user-tool"))
            return result

        with mock.patch.object(sp, "mapping_edits", custom), self.assertRaises(OSError):
            sp.cmd_prefer(900, "proton")
        self.assertEqual(sp.read_choices(), {900: "native"})
        self.assertEqual(sp.current_mapping()[900], "user-tool")

    def test_first_preference_rollback_retries_a_denied_rename(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        replace = sp.os.replace
        attempts = []

        def deny_once(src, dst):
            attempts.append(src)
            if len(attempts) == 1:
                raise PermissionError
            replace(src, dst)

        with mock.patch.object(sp, "exchange_files", side_effect=OSError("config failed")), \
                mock.patch.object(sp.os, "replace", deny_once), self.assertRaisesRegex(OSError, "config failed"):
            sp.cmd_prefer(900, "proton")
        self.assertEqual(attempts, [str(self.choices)] * 2)
        self.assertFalse(self.choices.exists())
        self.assertEqual(self.config.read_text(), self.original)

    def test_transient_rollback_error_after_restart_is_retried_for_either_file(self):
        self.games[900] = WantedMapping.CACHE[203160]
        self.choices.write_text('{"900":"native"}')
        swap = sp.exchange_files
        for blocked in (self.config, self.choices):
            self.clients.clear()
            attempts = []

            def fail_once(stage, path):
                attempts.append(Path(path))
                if Path(path) == blocked and attempts.count(blocked) == 2:
                    raise PermissionError
                self.assertFalse(self.clients)
                swap(stage, path)
                if Path(path) == self.config and attempts.count(self.config) == 1:
                    self.clients[:] = [200]

            with mock.patch.object(sp, "exchange_files", fail_once):
                with self.assertRaises(OSError):
                    sp.cmd_prefer(900, "proton")
                self.assertEqual(attempts, [self.choices, self.config])
                self.assertEqual(sp.unconfirmed_choices(), {900})
                self.clients.clear()
                sp.cmd_recover()
            self.assertEqual(attempts.count(blocked), 3)
            self.assertEqual(self.config.read_text(), self.original)
            self.assertEqual(sp.read_choices(), {900: "native"})

    def test_a_client_that_rewrites_a_failed_preference_on_exit_cannot_clear_its_hold(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        self.assertEqual(sp.cmd_guard(), 0)
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)
        swap = sp.exchange_files
        captured = []
        def start(stage, path):
            self.assertFalse(self.clients)
            swap(stage, path)
            if Path(path) == self.config:
                captured.append(self.config.read_bytes())
                self.clients.append(100)
        with mock.patch.object(sp, "exchange_files", start), self.assertRaises(OSError):
            sp.cmd_prefer(900, "proton")
        self.assertEqual(len(captured), 1)
        self.assertEqual(sp.unconfirmed_choices(), {900})
        def exit_save():
            # Different file identity, identical provisional bytes.
            fresh = self.config.with_suffix(".new")
            fresh.write_bytes(captured[0])
            fresh.replace(self.config)
            self.clients.clear()
        self.watch(304, {2: exit_save})
        self.assertEqual(sp.cmd_guard(), 1)
        self.assertIn("900", sp.pending_builds())
        self.assertEqual(self.config.read_bytes(), captured[0])
        sp.cmd_prefer(900, "auto")
        self.assertFalse(sp.pending_builds())
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)
        self.assertEqual(sp.read_choices(), {})

    def test_immediate_rollback_never_promotes_a_late_incomplete_displaced_save(self):
        self.clients.clear()
        swap = sp.exchange_files
        calls = []
        competing = self.original.replace("original", "editor")
        with self.config.open("r+") as old:
            def race(stage, path):
                calls.append(bool(self.clients))
                if len(calls) == 1:
                    self.config.write_text(competing)
                else:
                    old.seek(0)
                    old.write("incomplete")
                    old.truncate()
                    old.flush()
                swap(stage, path)
            with mock.patch.object(sp, "exchange_files", race):
                self.assertEqual(sp.cmd_guard(), 1)
        self.assertEqual(calls, [False, False])
        self.assertEqual(self.config.read_text(), competing)
        backups = [p.read_text() for p in Path(sp.BACKUPS).iterdir()]
        self.assertIn(self.original, backups)
        self.assertIn("incomplete", backups)
        self.assertTrue(sp.config_held())
        self.watch(304)
        self.assertEqual(self.config.read_text(), competing)
        self.assertTrue(sp.config_held())

    def test_late_save_into_the_provisional_config_after_recovery_stays_in_backups(self):
        before = self.deny_restore()
        self.clients.clear()
        late = self.config.read_text().replace("original", "editor_after_rollback")
        with self.config.open("r+") as editor:
            sp.cmd_recover()
            editor.seek(0)
            editor.write(late)
            editor.truncate()
        self.assertEqual(self.config.read_bytes(), before[0])
        self.assertIn(late, [p.read_text() for p in Path(sp.BACKUPS).iterdir()])
        self.assertFalse(sp.pending_builds())

    def test_late_save_through_a_withdrawn_first_choice_is_not_unlinked(self):
        self.deny_restore("choices", saved=False)
        self.clients.clear()
        with self.choices.open("r+") as editor:
            sp.cmd_recover()
            editor.seek(0)
            editor.write('{"42":"native"}')
            editor.truncate()
        self.assertFalse(self.choices.exists())
        self.assertIn('{"42":"native"}', [p.read_text() for p in Path(sp.BACKUPS).glob("*.failed")])

    def test_displaced_fd_after_restart_never_replaces_the_valid_snapshot(self):
        self.clients.clear()
        swap = sp.exchange_files
        observed = []
        with self.config.open("r+") as old:
            def race(stage, path):
                observed.append(bool(self.clients))
                swap(stage, path)
                self.clients[:] = [100]
            with mock.patch.object(sp, "exchange_files", race):
                self.assertEqual(sp.cmd_guard(), 1)
            old.seek(0)
            old.write("incomplete")
            old.truncate()
        self.assertEqual(observed, [False])
        self.clients.clear()
        self.watch(304)
        self.assertTrue(sp.config_held())
        self.assertNotEqual(self.config.read_text(), "incomplete")
        self.assertIn(self.original, [p.read_text() for p in Path(sp.BACKUPS).iterdir()])
        self.assertEqual(sp.cmd_guard(), 1)

    def test_edit_at_rollback_and_late_save_through_an_open_descriptor(self):
        self.clients.clear()
        swap = sp.exchange_files
        first = self.original.replace("original", "first")
        last = self.original.replace("original", "last")
        edits = iter((first, last, None))

        def race(stage, path):
            edit = next(edits)
            if edit:
                self.config.write_text(edit)
            swap(stage, path)

        with mock.patch.object(sp, "exchange_files", race):
            self.assertEqual(sp.cmd_guard(), 1)
        self.assertTrue(sp.config_held())
        self.assertIn(last, [p.read_text() for p in Path(sp.BACKUPS).glob("restore-config.vdf.*")])
        sp.cmd_recover()
        self.assertEqual(self.config.read_text(), last)
        self.assertFalse(sp.config_held())
        with self.config.open("r+") as editor:
            self.assertEqual(sp.cmd_guard(), 0)
            editor.seek(0)
            editor.write("late save")
            editor.truncate()
        self.assertIn(3259780, sp.current_mapping())
        self.assertIn(last, [p.read_text() for p in Path(sp.BACKUPS).glob("config.vdf.*")])
        self.assertIn("late save", [p.read_text() for p in Path(sp.BACKUPS).glob("previous-config.vdf.*")])

    def test_persistent_choice_rollback_denial_holds_only_that_game_until_reconfirmed(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        self.choices.write_text('{"900":"native"}')
        self.config.write_text(self.original.replace('"42"', '"900" { "name" "macos-native" } "42"'))
        swap = sp.exchange_files

        def deny_restore(stage, path):
            if Path(path) == self.config:
                self.clients[:] = [200]
            if Path(path) == self.choices and self.clients:
                raise PermissionError
            swap(stage, path)

        with mock.patch.object(sp, "exchange_files", deny_restore), self.assertRaisesRegex(OSError, "Choose the build"):
            sp.cmd_prefer(900, "proton")
        self.assertEqual(sp.unconfirmed_choices(), {900})
        self.clients.clear()
        with mock.patch.object(sp, "stage_settings", side_effect=PermissionError), self.assertRaises(PermissionError):
            sp.cmd_prefer(900, "native")
        self.assertEqual(sp.unconfirmed_choices(), {900})
        self.watch(300)
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)
        self.assertEqual(sp.current_mapping()[3259780], sp.PROTON)
        sp.cmd_prefer(900, "proton")
        self.assertEqual(sp.current_mapping()[900], sp.PROTON)
        self.assertFalse(sp.unconfirmed_choices())

    def test_denied_hold_prevents_first_or_existing_choice_being_published(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        real_open = open

        def refuse_marker(path, *args, **kwargs):
            if isinstance(path, str) and path.endswith("unconfirmed-choice-900"):
                raise PermissionError("cannot reserve marker")
            return real_open(path, *args, **kwargs)

        for saved in ({}, {900: "native"}):
            if saved:
                self.choices.write_text(json.dumps(saved))
            with mock.patch("builtins.open", refuse_marker), self.assertRaisesRegex(PermissionError, "reserve marker"):
                sp.cmd_prefer(900, "proton")
            self.assertEqual(sp.read_choices(), saved)
            self.assertEqual(self.config.read_text(), self.original)
        self.watch(302)
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)
        self.assertFalse(sp.unconfirmed_choices())

    def interrupted_preference(self, saved, edit):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        if saved:
            self.choices.write_text('{"900":"native"}')
        self.config.write_text(self.original.replace('"42"', '"900" { "name" "macos-native" } "42"'))
        swap = sp.exchange_files
        attempts = []

        def race(stage, path):
            if Path(path) == self.config:
                attempts.append(1)
                if edit == "config":
                    if len(attempts) > 1:
                        raise PermissionError("restore denied")
                    self.clients.append(200)
                elif len(attempts) == 1:
                    stamp = self.choices.stat().st_mtime_ns
                    if edit == "other":
                        self.choices.write_text(json.dumps({"900": "proton", "42": "native"}))
                    elif edit == "touch":
                        os.utime(self.choices, ns=(stamp, stamp + 1_000_000))
                    else:
                        self.choices.write_text(self.choices.read_text().replace("proton", "native"))
                        os.utime(self.choices, ns=(stamp, stamp))
            swap(stage, path)

        with mock.patch.object(sp, "exchange_files", race), self.assertRaisesRegex(OSError, "Choose the build"):
            sp.cmd_prefer(900, "proton")
        self.assertEqual(sp.unconfirmed_choices(), {900})
        if edit == "config":
            self.assertEqual(sp.current_mapping()[900], sp.PROTON)  # held while the client runs
            self.assertEqual(len(attempts), 1)
        self.clients.clear()
        self.watch(306)
        self.assertEqual(sp.unconfirmed_choices(), set() if edit == "config" else {900})
        self.assertEqual(sp.current_mapping()[3259780], sp.PROTON)
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)
        if edit == "other":
            self.assertEqual(sp.read_choices()[42], "native")
        if edit == "same stamp":
            self.assertEqual(sp.read_choices()[900], "native")
        sp.cmd_prefer(900, "native")
        self.assertFalse(sp.unconfirmed_choices())
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)

    def test_extra_choice_at_first_publication_survives_without_activating_failed_request(self):
        self.interrupted_preference(False, "other")

    def test_touched_preference_cannot_activate_a_failed_change(self):
        self.interrupted_preference(True, "touch")

    def test_rewritten_preference_with_same_size_and_mtime_prevents_false_success(self):
        self.interrupted_preference(True, "same stamp")

    def test_persistent_config_rollback_denial_recovers_on_exit_without_a_prior_choice(self):
        self.interrupted_preference(False, "config")

    def test_persistent_config_rollback_denial_recovers_on_exit_with_a_prior_choice(self):
        self.interrupted_preference(True, "config")

    def deny_restore(self, blocked="config", saved=True, auto=False):
        """Simulate an interrupted command without killing a test process."""
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        if saved:
            self.choices.write_text('{"900":"proton"}' if auto else '{"900":"native"}')
        tool = sp.PROTON if auto else sp.NATIVE
        self.config.write_text(self.original.replace('"42"', '"900" { "name" "%s" } "42"' % tool))
        before = self.config.read_bytes(), self.choices.read_bytes() if saved else None
        swap, rename = sp.exchange_files, sp.os.replace
        attempts = []
        published = False

        def exchange(stage, path):
            nonlocal published
            if published and (blocked == "both" or Path(path) == getattr(self, blocked)):
                attempts.append(path)
                raise PermissionError("restore refused")
            swap(stage, path)
            if Path(path) == (self.choices if auto else self.config):
                published = True

        def move(src, dst):
            if Path(src) == self.choices and published and blocked == "choices":
                attempts.append(src)
                raise PermissionError("withdrawal refused")
            rename(src, dst)

        # Simulate a settings conflict while still offline. With Steam
        # running, no rollback syscall is permitted, even on a retry.
        with mock.patch.object(sp, "exchange_files", exchange), mock.patch.object(sp.os, "replace", move), \
                mock.patch.object(sp, "mapping_inputs_changed", side_effect=lambda inputs: published), \
                self.assertRaisesRegex(OSError, "Keep Steam closed"):
            sp.cmd_prefer(900, "auto" if auto else "proton")
        self.clients[:] = [200]
        self.assertEqual(len(attempts), 6 if blocked == "both" else 3)
        self.assertEqual(sp.unconfirmed_choices(), {900})
        self.assertIn("900", sp.pending_builds())
        return before

    def test_persistent_denial_then_retry_and_service_restart(self):
        before = self.deny_restore()
        with self.assertRaises(SystemExit):
            sp.cmd_recover()
        self.assertEqual(sp.current_mapping()[900], sp.PROTON)
        with mock.patch.object(sp, "exchange_files", side_effect=PermissionError("still refused")):
            self.watch(6, {2: self.clients.clear})
        self.assertTrue(sp.pending_builds())
        self.assertEqual(sp.current_mapping()[900], sp.PROTON)
        sp.cmd_recover()
        self.assertEqual((self.config.read_bytes(), self.choices.read_bytes()), before)
        self.assertFalse(sp.pending_builds())
        sp.cmd_recover()  # already completed
        self.watch(10)
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)
        self.assertIn(3259780, sp.current_mapping())

    def test_watcher_retries_config_rollback_without_file_events(self):
        self.deny_restore()
        self.clients.clear()
        swap = sp.exchange_files
        attempts = []
        def unavailable(stage, path):
            if self.now < 6:
                attempts.append(self.now)
                raise PermissionError("still refused")
            swap(stage, path)
        with mock.patch.object(sp, "exchange_files", unavailable):
            self.watch(10)
        self.assertEqual(attempts, [0] * 3 + [2] * 3)
        self.assertEqual(self.mapping(4)[900]["name"], sp.PROTON)
        self.assertEqual(self.mapping(6)[900]["name"], sp.NATIVE)
        self.assertFalse(sp.pending_builds())

    def test_first_choice_withdrawal_can_resume_after_denial(self):
        before = self.deny_restore("choices", saved=False)
        self.clients.clear()
        sp.cmd_recover()
        self.assertFalse(self.choices.exists())
        self.assertEqual(self.config.read_bytes(), before[0])
        self.assertFalse(sp.pending_builds())

    def test_both_files_can_resume_after_another_partial_restore_of_auto(self):
        before = self.deny_restore("both", auto=True)
        self.clients.clear()
        swap = sp.exchange_files
        def denied(stage, path):
            if Path(path) == self.config:
                raise PermissionError("only choices writable")
            swap(stage, path)
        with mock.patch.object(sp, "exchange_files", denied), self.assertRaises(OSError):
            sp.cmd_recover()
        self.assertEqual(self.choices.read_bytes(), before[1])
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)
        self.assertIn("900", sp.pending_builds())
        sp.cmd_recover()
        self.assertEqual((self.config.read_bytes(), self.choices.read_bytes()), before)
        self.assertFalse(sp.pending_builds())

    def test_recovery_refuses_changed_active_file_even_at_identical_size_and_mtime(self):
        self.deny_restore()
        self.clients.clear()
        stamp = self.config.stat()
        edited = self.config.read_bytes().replace(b"original", b"external")
        self.config.write_bytes(edited)
        os.utime(self.config, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        with self.assertRaises(SystemExit):
            sp.cmd_recover()
        self.assertEqual(self.config.read_bytes(), edited)
        self.assertEqual(sp.unconfirmed_choices(), {900})
        self.watch(6)
        self.assertIn(3259780, sp.current_mapping())
        self.assertIn("external", self.config.read_text())
        sp.cmd_prefer(900, "native")
        self.assertFalse(sp.pending_builds())
        self.assertIn("external", self.config.read_text())

    def test_recovery_refuses_edited_backup(self):
        self.deny_restore()
        self.clients.clear()
        backup = next(Path(sp.BACKUPS).glob("previous-config.vdf.*"))
        backup.write_text("late save")
        active = self.config.read_bytes()
        with self.assertRaises(SystemExit):
            sp.cmd_recover()
        self.assertEqual(self.config.read_bytes(), active)
        self.assertEqual(backup.read_text(), "late save")
        self.assertIn("900", sp.pending_builds())

    def test_recovery_refuses_malformed_legacy_and_path_escaping_holds(self):
        self.deny_restore()
        self.clients.clear()
        marker = Path(sp.choice_marker(900))
        journal = marker.read_text()
        active = self.config.read_bytes()
        for broken in ("", "not json", "[]", journal[:-5], journal.replace("previous-config", "../previous-config")):
            marker.write_text(broken)
            with self.assertRaises(SystemExit):
                sp.cmd_recover()
            self.assertEqual(self.config.read_bytes(), active)
            self.assertTrue(marker.exists())
        sp.cmd_prefer(900, "native")
        self.assertFalse(marker.exists())

    def test_a_concurrent_choice_during_pending_recovery_survives(self):
        self.deny_restore("both")
        self.clients.clear()
        self.choices.write_text('{"900":"proton","42":"native"}')
        with self.assertRaises(SystemExit):
            sp.cmd_recover()
        self.assertEqual(sp.read_choices(), {900: "proton", 42: "native"})
        self.assertTrue(sp.pending_builds())
        sp.cmd_prefer(900, "native")
        self.assertEqual(sp.read_choices(), {900: "native", 42: "native"})

    def test_recovery_observes_a_restart_during_the_second_exchange(self):
        self.deny_restore("both")
        self.clients.clear()
        swap = sp.exchange_files
        def start(stage, path):
            swap(stage, path)
            self.clients[:] = [200]
        with mock.patch.object(sp, "exchange_files", start), self.assertRaises(OSError):
            sp.cmd_recover()
        self.assertIn("900", sp.pending_builds())
        self.assertEqual(sp.read_choices()[900], "proton")
        self.clients.clear()
        sp.cmd_recover()
        self.assertEqual(sp.read_choices()[900], "native")
        self.assertFalse(sp.pending_builds())

    def test_busy_mapping_lock_times_out_without_unlinking_or_forcing_a_write(self):
        before = self.deny_restore()
        self.clients.clear()
        self.until = 4
        with sp.mapping_lock():
            lock = self.root / "mappings.lock"
            inode = lock.stat().st_ino
            with self.assertRaisesRegex(BlockingIOError, "Try again"):
                sp.cmd_recover()
            self.assertGreaterEqual(self.now, 2)
            self.assertLess(self.now, 2.1)
            self.assertEqual(lock.stat().st_ino, inode)
            self.assertTrue(sp.pending_builds())
        sp.cmd_recover()
        self.assertEqual((self.config.read_bytes(), self.choices.read_bytes()), before)
        self.assertFalse(sp.pending_builds())

    def test_flock_refusal_leaves_evidence_untouched_and_retries(self):
        before = self.deny_restore()
        self.clients.clear()
        marker = Path(sp.choice_marker(900))
        journal = marker.read_bytes()
        with mock.patch.object(sp.fcntl, "flock", side_effect=PermissionError("lock unavailable")):
            with self.assertRaises(PermissionError):
                sp.cmd_recover()
            self.watch(4)
        self.assertEqual(marker.read_bytes(), journal)
        self.assertEqual(sp.current_mapping()[900], sp.PROTON)
        sp.cmd_recover()
        self.assertEqual((self.config.read_bytes(), self.choices.read_bytes()), before)


    def test_interruption_at_first_link_cannot_commit_an_unsuccessful_change(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        link = sp.os.link
        def interrupt(stage, path):
            link(stage, path)
            raise self.Finished()
        with mock.patch.object(sp.os, "link", interrupt), self.assertRaises(self.Finished):
            sp.cmd_prefer(900, "proton")
        self.assertEqual(sp.unconfirmed_choices(), {900})
        self.watch(4)
        self.assertFalse(sp.pending_builds())
        self.assertEqual(sp.read_choices(), {})
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)

    def test_interruption_at_second_exchange_preserves_the_auto_request_boundary(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        sp.cmd_prefer(900, "proton")
        swap = sp.exchange_files
        def interrupt(stage, path):
            swap(stage, path)
            if Path(path) == self.choices:
                raise self.Finished()
        with mock.patch.object(sp, "exchange_files", interrupt), self.assertRaises(self.Finished):
            sp.cmd_prefer(900, "auto")
        self.assertEqual(sp.unconfirmed_choices(), {900})
        self.watch(4)
        self.assertFalse(sp.pending_builds())
        self.assertEqual(sp.read_choices(), {900: "proton"})
        self.assertEqual(sp.current_mapping()[900], sp.PROTON)

    def test_first_preference_stranded_by_interrupted_withdrawal_is_relinked_exclusively(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        replace = sp.os.replace
        def interrupt(src, dst):
            other = self.root / "other.json"
            other.write_text('{"42":"proton"}')
            replace(other, src)
            replace(src, dst)
            raise self.Finished()
        with mock.patch.object(sp.os, "replace", interrupt), mock.patch.object(sp, "exchange_files", side_effect=OSError), \
                self.assertRaises(self.Finished):
            sp.cmd_prefer(900, "proton")
        self.assertFalse(self.choices.exists())
        self.assertTrue(sp.pending_builds())
        with self.assertRaises(SystemExit):
            sp.cmd_recover()
        self.assertEqual(sp.read_choices(), {42: "proton"})
        self.assertTrue(sp.pending_builds())
        sp.cmd_prefer(900, "native")
        self.assertEqual(sp.read_choices(), {42: "proton", 900: "native"})

    def test_detect_missing_whole_record_of_paired_recovery(self):
        self.deny_restore("both")
        self.clients.clear()
        marker = Path(sp.choice_marker(900))
        marker.write_text(marker.read_text().splitlines()[0] + "\n")
        with self.assertRaises(SystemExit):
            sp.cmd_recover()
        self.assertEqual(sp.unconfirmed_choices(), {900})
        self.assertEqual(sp.read_choices(), {900: "proton"})

    def test_late_write_through_a_displaced_descriptor_cannot_become_active(self):
        self.deny_restore()
        self.clients.clear()
        swap = sp.exchange_files
        backup = next(Path(sp.BACKUPS).glob("previous-config.vdf.*"))
        with backup.open("r+") as editor:
            def late(stage, path):
                editor.write("partial")
                editor.truncate()
                editor.flush()
                swap(stage, path)
            with mock.patch.object(sp, "exchange_files", late), self.assertRaises(SystemExit):
                sp.cmd_recover()
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)
        self.assertEqual(backup.read_text(), "partial")

    def test_start_during_recovery_retry_is_seen_before_the_next_exchange(self):
        self.deny_restore()
        self.clients.clear()
        attempts = []
        def refuse(stage, path):
            attempts.append(bool(self.clients))
            self.clients.append(200)
            raise PermissionError("denied")
        with mock.patch.object(sp, "exchange_files", refuse), self.assertRaisesRegex(OSError, "Steam started"):
            sp.cmd_recover()
        self.assertEqual(attempts, [False])
        self.assertTrue(sp.pending_builds())

    def test_backup_change_during_retry_is_seen_before_the_next_exchange(self):
        self.deny_restore()
        self.clients.clear()
        attempts = []
        def edit(stage, path):
            attempts.append(path)
            Path(stage).write_text("incomplete")
            raise PermissionError("denied")
        with mock.patch.object(sp, "exchange_files", edit), self.assertRaisesRegex(OSError, "backup changed"):
            sp.cmd_recover()
        self.assertEqual(len(attempts), 1)
        self.assertTrue(sp.pending_builds())
        self.assertEqual(sp.current_mapping()[900], sp.PROTON)

    def test_persistent_choice_denial_does_not_delay_unrelated_games(self):
        self.deny_restore("choices")
        self.clients.clear()
        swap = sp.exchange_files
        def reject(stage, path):
            if Path(path) == self.choices:
                raise PermissionError("choices unavailable")
            swap(stage, path)
        with mock.patch.object(sp, "exchange_files", reject):
            self.watch(16)
        self.assertTrue(sp.pending_builds())
        self.assertIn(3259780, sp.current_mapping())
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)
        self.watch(20)
        self.assertFalse(sp.pending_builds())
        self.assertEqual(sp.read_choices(), {900: "native"})

    def test_failed_guard_restore_recovers_the_competing_file_before_reading_a_bad_cache(self):
        self.clients.clear()
        swap = sp.exchange_files
        competing = self.original.replace('"42"', '"3259780" { "name" "user-tool" } "42"')
        calls = []
        def reject(stage, path):
            calls.append(path)
            if len(calls) == 1:
                self.config.write_text(competing)
                return swap(stage, path)
            raise PermissionError("restore refused")
        with mock.patch.object(sp, "exchange_files", reject):
            self.assertEqual(sp.cmd_guard(), 1)
        self.assertTrue(sp.config_held())
        self.assertEqual(len(calls), 4)
        self.read.side_effect = ValueError("bad cache")
        self.watch(4)
        self.assertEqual(self.config.read_text(), competing)
        self.assertFalse(sp.pending_builds())

    def test_keep_config_preserves_active_bytes_through_overlapping_game_rollback(self):
        self.deny_restore()
        self.clients.clear()
        Path(sp.choice_marker(None)).write_text("torn")
        receipt = Path(sp.choice_marker(900)).read_bytes()
        selected = self.config.read_bytes()
        with self.assertRaisesRegex(SystemExit, "900"):
            sp.cmd_recover(keep_config=True)
        self.assertEqual(self.config.read_bytes(), selected)
        self.assertFalse(sp.config_held())
        self.assertEqual(sp.unconfirmed_choices(), {900})
        self.assertEqual(next(Path(sp.BACKUPS).glob("unresolved-choice-900.*")).read_bytes(), receipt)
        self.watch(304)
        self.assertEqual(sp.current_mapping()[900], sp.PROTON)
        self.assertIn("900", sp.pending_builds())
        sp.cmd_prefer(900, "proton")
        self.assertFalse(sp.pending_builds())
        self.assertEqual(sp.read_choices()[900], "proton")

    def test_new_client_during_recovery_collision_forces_a_new_offline_pass(self):
        self.deny_restore()
        self.clients.clear()
        active = []
        swap = sp.exchange_files
        latest = self.original.replace("original", "concurrent")
        def start(stage, path):
            active.append(bool(self.clients))
            if len(active) == 1:
                self.config.write_text(latest)
                self.clients.append(100)
            swap(stage, path)
        with mock.patch.object(sp, "exchange_files", start), self.assertRaises(OSError):
            sp.cmd_recover()
        self.assertEqual(active, [False])
        self.assertIn("900", sp.pending_builds())
        self.assertTrue(any(p.read_text() == latest for p in Path(sp.BACKUPS).glob("restore-config.vdf.*")))
        self.clients.clear()
        sp.cmd_recover()
        self.assertEqual(self.config.read_text(), latest)
        self.assertFalse(sp.pending_builds())

    def interrupted_recovery(self, reason):
        before, _ = self.deny_restore()
        self.clients.clear()
        latest = before.decode().replace("original", "won-by-other-editor")
        swap, receipt = sp.exchange_files, sp.current_receipt
        displaced = []
        def race(stage, path):
            self.assertEqual(Path(path), self.config)
            self.config.write_text(latest)
            swap(stage, path)
            displaced.append(Path(stage))
            if reason == "interrupt":
                raise self.Finished()
        def deny(path):
            if displaced and Path(path) == displaced[0]:
                raise PermissionError("read after exchange refused")
            return receipt(path)
        error = self.Finished if reason == "interrupt" else PermissionError
        with mock.patch.object(sp, "exchange_files", race), mock.patch.object(sp, "current_receipt", deny), \
                self.assertRaises(error):
            sp.cmd_recover()
        marker = Path(sp.choice_marker(900))
        self.assertIn(displaced[0].name, marker.read_text())
        self.assertEqual(displaced[0].read_text(), latest)
        self.assertEqual(self.config.read_bytes(), before)
        for _ in range(2):
            with self.assertRaises(SystemExit):
                sp.cmd_recover()
        self.assertTrue(sp.pending_builds())
        self.assertEqual(sp.cmd_guard(), 1)
        self.assertEqual(displaced[0].read_text(), latest)
        self.config.write_text(latest)  # explicitly selected after comparing the backups
        sp.cmd_prefer(900, "native")
        self.assertIn("won-by-other-editor", self.config.read_text())
        self.assertFalse(sp.pending_builds())

    def test_interruption_during_recovery_exchange_keeps_the_conflicting_save_named(self):
        self.interrupted_recovery("interrupt")

    def test_post_exchange_read_denial_cannot_hide_a_newer_save(self):
        self.interrupted_recovery("denied")

    def test_interruption_after_an_uncontested_restore_can_complete(self):
        before = self.deny_restore()
        self.clients.clear()
        swap = sp.exchange_files
        def interrupt(stage, path):
            swap(stage, path)
            raise self.Finished()
        with mock.patch.object(sp, "exchange_files", interrupt), self.assertRaises(self.Finished):
            sp.cmd_recover()
        sp.cmd_recover()
        self.assertEqual((self.config.read_bytes(), self.choices.read_bytes()), before)
        self.assertFalse(sp.pending_builds())

    def test_transient_post_exchange_denial_without_a_collision_can_resume(self):
        before = self.deny_restore()
        self.clients.clear()
        swap, receipt = sp.exchange_files, sp.current_receipt
        files = []
        def restore(stage, path):
            swap(stage, path)
            files.append(stage)
        def denied(path):
            if path in files:
                raise PermissionError("denied verifying displaced file")
            return receipt(path)
        with mock.patch.object(sp, "exchange_files", restore), mock.patch.object(sp, "current_receipt", denied), \
                self.assertRaises(PermissionError):
            sp.cmd_recover()
        self.assertTrue(sp.pending_builds())
        sp.cmd_recover()
        self.assertEqual((self.config.read_bytes(), self.choices.read_bytes()), before)
        self.assertFalse(sp.pending_builds())

    def test_second_failed_request_cannot_be_acknowledged_by_a_choices_only_journal(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        initial = self.original.replace('"42"', '"900" { "name" "foreign" "config" "custom" } "42"')
        self.config.write_text(initial)
        stage = sp.stage_settings
        def no_space(name, text):
            if name == "previous-config.vdf":
                raise PermissionError("out of space")
            return stage(name, text)
        with mock.patch.object(sp, "stage_settings", no_space), \
                mock.patch.object(sp.os, "replace", side_effect=PermissionError), self.assertRaises(OSError):
            sp.cmd_prefer(900, "proton")
        marker = sp.choice_marker(900)
        self.assertEqual(set(sp.read_journal(marker)), {"choices.json"})
        self.assertEqual(sp.read_choices(), {900: "proton"})
        swap = sp.exchange_files
        def start(stage, path):
            self.assertEqual(Path(path), self.config)
            swap(stage, path)
            self.clients.append(200)
        with mock.patch.object(sp, "exchange_files", start), self.assertRaises(OSError):
            sp.cmd_prefer(900, "auto")
        self.assertIn("config.vdf", sp.read_journal(marker))
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)
        self.clients.clear()
        sp.cmd_recover()
        self.assertFalse(sp.pending_builds())
        self.assertEqual(self.config.read_text(), initial)
        self.assertEqual(sp.read_choices(), {})

    def two_interrupted_choices(self, first, retry):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        custom = '"900" { "name" "foreign" "config" "custom" }'
        self.config.write_text(self.original.replace('"42"', custom + ' "42"'))
        link, swap = sp.os.link, sp.exchange_files
        def client_after_link(stage, path):
            link(stage, path)
            if Path(path) == self.choices:
                self.clients.append(100)
        def client_after_swap(stage, path):
            self.assertEqual(Path(path), self.config)
            swap(stage, path)
            self.clients.append(200)
        for requested in (first, retry):
            hook = (mock.patch.object(sp.os, "link", client_after_link) if requested == "proton"
                    else mock.patch.object(sp, "exchange_files", client_after_swap))
            with hook, self.assertRaises(OSError):
                sp.cmd_prefer(900, requested)
            self.assertEqual(self.clients, [100] if requested == "proton" else [200])
            entry = "choices.json" if requested == "proton" else "config.vdf"
            self.assertEqual(set(sp.read_journal(sp.choice_marker(900))), {entry})
            self.clients.clear()
        self.watch(304)
        self.assertFalse(sp.pending_builds())
        self.assertEqual(sp.read_choices(), {})
        self.assertEqual(sp.current_mapping()[900], "foreign")
        self.assertIn(custom, self.config.read_text())
        self.assertIn(3259780, self.mapping(2))
        sp.cmd_prefer(900, "proton")
        self.assertEqual(sp.current_mapping()[900], sp.PROTON)

    def test_client_after_first_link_then_after_retry_config(self):
        self.two_interrupted_choices("proton", "auto")

    def test_client_after_first_config_then_after_retry_link(self):
        self.two_interrupted_choices("auto", "proton")

    def test_failed_retry_on_a_damaged_hold_keeps_prior_evidence_and_requires_a_decision(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        marker = Path(sp.choice_marker(900))
        marker.write_text("previous disputed operation")
        swap = sp.exchange_files
        def start(stage, path):
            swap(stage, path)
            self.clients.append(200)
        with mock.patch.object(sp, "exchange_files", start), self.assertRaises(OSError):
            sp.cmd_prefer(900, "proton")
        self.assertTrue(any(p.read_text() == "previous disputed operation" for p in Path(sp.BACKUPS).iterdir()))
        self.clients.clear()
        with self.assertRaises(SystemExit):
            sp.cmd_recover()
        self.assertTrue(marker.exists())
        self.assertEqual(self.config.read_text(), self.original)
        self.assertFalse(self.choices.exists())
        sp.cmd_prefer(900, "native")
        self.assertFalse(marker.exists())
        self.assertEqual(sp.current_mapping()[900], sp.NATIVE)

    def test_late_save_through_backup_fd_during_recovery_stays_disputed(self):
        self.deny_restore()
        self.clients.clear()
        swap = sp.exchange_files
        displaced = next(Path(sp.BACKUPS).glob("previous-config.vdf.*"))
        def late(stage, path):
            displaced.write_text("later save")
            swap(stage, path)
        with mock.patch.object(sp, "exchange_files", late), self.assertRaises(SystemExit):
            sp.cmd_recover()
        with self.assertRaises(SystemExit):
            sp.cmd_recover()
        self.assertIn("900", sp.pending_builds())
        self.assertEqual(displaced.read_text(), "later save")

    def test_uninstall_cannot_discard_pending_recovery(self):
        self.deny_restore()
        self.clients.clear()
        before = self.config.read_bytes(), self.choices.read_bytes()
        with mock.patch.object(sp, "cmd_guard_remove") as remove, self.assertRaisesRegex(SystemExit, "900"):
            sp.cmd_uninstall(False)
        remove.assert_not_called()
        self.assertEqual((self.config.read_bytes(), self.choices.read_bytes()), before)
        self.assertTrue(sp.pending_builds())

    def test_guard_hold_needs_an_explicit_decision_if_the_config_changed_again(self):
        self.clients.clear()
        marker = Path(sp.choice_marker(None))
        marker.write_text("torn")
        with self.assertRaisesRegex(OSError, "Unconfirmed Steam configuration"):
            sp.cmd_recover()
        self.assertEqual(sp.cmd_guard(), 1)
        self.assertTrue(marker.exists())
        self.clients.append(100)
        with self.assertRaises(SystemExit):
            sp.cmd_recover(keep_config=True)
        self.clients.clear()
        sp.cmd_recover(keep_config=True)
        self.assertFalse(marker.exists())
        self.assertEqual(self.config.read_text(), self.original)
        self.assertEqual(next(Path(sp.BACKUPS).glob("unresolved-config.*")).read_text(), "torn")

    def test_prefer_auto_rechecks_the_cache_even_when_it_changes_at_publication(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        sp.cmd_prefer(900, "proton")
        swap = sp.exchange_files

        def change(stage, path):
            if Path(path) == self.choices:
                self.cache.write_bytes(b"new metadata")
            swap(stage, path)

        with mock.patch.object(sp, "exchange_files", change), self.assertRaises(OSError):
            sp.cmd_prefer(900, "auto")
        self.assertEqual(sp.read_choices(), {900: "proton"})
        self.assertEqual(sp.current_mapping()[900], sp.PROTON)
        self.assertFalse(sp.unconfirmed_choices())

    def test_auto_cannot_report_success_over_a_concurrent_first_preference(self):
        self.clients.clear()
        self.games[900] = WantedMapping.CACHE[203160]
        swap = sp.exchange_files

        def save(stage, path):
            if Path(path) == self.config and not self.choices.exists():
                self.choices.write_text('{"900":"proton"}')
            swap(stage, path)

        with mock.patch.object(sp, "exchange_files", save), self.assertRaises(OSError):
            sp.cmd_prefer(900, "auto")
        self.assertEqual(self.config.read_text(), self.original)
        self.watch(2)
        self.assertEqual(sp.read_choices(), {900: "proton"})
        self.assertEqual(sp.current_mapping()[900], sp.PROTON)


class FrameCauses(unittest.TestCase):
    """DXMT's lines about compiles, the GPU and each slow frame (patches 0013 to 0015), as
    macos/tests/frame_cause_test.c got them on 28 November."""
    HEAD = "(frame_cause_test.exe, 15:06:%s)"
    SLOW = ("info:  DXGI: slow frame " + HEAD % "22.5" + ": 119.8 ms: 119.7 ms for an earlier frame, 0 waits for the GPU "
            "(0.0 ms), 0 query flushes, commit 0.0 ms, rest 0.0 ms; 1 new pipeline, 1 shader compiled; the frame 4 before: "
            "encoding 112.9 ms (112.8 ms of it for 1 pipeline, 0.0 ms for a drawable), GPU 1.8 ms\n"
            "info:  DXGI: slow frame " + HEAD % "24.6" + ": 104.1 ms: 7.8 ms for an earlier frame, 1 wait for the GPU "
            "(95.5 ms), 0 query flushes, commit 0.0 ms, rest 0.8 ms; 0 new pipelines, 0 shaders compiled; the frame 4 "
            "before: encoding 7.9 ms (0.0 ms of it for 0 pipelines, 7.7 ms for a drawable), GPU 1.7 ms\n"
            "info:  DXGI: slow frame " + HEAD % "26.8" + ": 100.1 ms: 9.0 ms for an earlier frame, 0 waits for the GPU "
            "(0.0 ms), 281782 query flushes, commit 0.0 ms, rest 91.1 ms; 0 new pipelines, 0 shaders compiled\n")
    END = ("info:  DXGI: frame times " + HEAD % "30" + ": 1499 frames in 12 s, median 8.0 ms, 95% 10.0 ms, 99% 15.5 ms, "
           "worst 160.3 ms, 4 over 50 ms\n"
           "info:  DXGI: compiles of the last 14 s " + HEAD % "30" + ": 4 shaders compiled (33 ms), 0 from the shader cache "
           "(0 ms), 2 pipelines (131 ms), 2 draws waited for a pipeline (150.7 ms); so far 4 shaders compiled, 0 from the "
           "shader cache, 2 pipelines, draws waited 150.7 ms\n"
           "info:  DXGI: the GPU in the last 13 s " + HEAD % "30" + ": busy 2.94 s of 12.85 s (23%), 1.96 ms a frame, 1.0 "
           "command buffers a frame\n")

    def test_a_slow_frame_is_a_row_of_its_own_with_what_it_waited_for(self):
        rows = sp.recorder_rows("0024:trace:loaddll x\n" + self.SLOW)
        self.assertEqual([(r["at"], r["log_line"], sorted(r)) for r in rows],
                         [("15:06:22.5", 2, ["api", "at", "log_line", "program", "slow_frame"]),
                          ("15:06:24.6", 3, ["api", "at", "log_line", "program", "slow_frame"]),
                          ("15:06:26.8", 4, ["api", "at", "log_line", "program", "slow_frame"])])
        pipeline, mapped, query = (r["slow_frame"] for r in rows)
        self.assertEqual((pipeline["ms"], pipeline["earlier_frame_ms"], pipeline["frames_before"], pipeline["encoding_ms"],
                          pipeline["pipeline_wait_ms"], pipeline["pipeline_waits"], pipeline["gpu_ms"]),
                         (119.8, 119.7, 4, 112.9, 112.8, 1, 1.8))
        self.assertEqual((pipeline["new_pipelines"], pipeline["shaders_compiled"]), (1, 1))
        self.assertEqual((mapped["gpu_waits"], mapped["gpu_wait_ms"], mapped["rest_ms"]), (1, 95.5, 0.8))
        self.assertEqual((query["query_flushes"], query["rest_ms"]), (281782, 91.1))
        # a frame near the start has no frame before it that is known to be done
        self.assertNotIn("frames_before", query)

    def test_a_slow_vulkan_frame_has_what_was_spent_in_the_driver(self):
        log = ("Vulkan: slow frame (vk_pacing_test.exe, 15:18:54.3): 152.1 ms: 1 submit of 1 command buffer, 0.06 ms in "
               "the driver's submit, 1 acquire 0.56 ms, present 0.17 ms (the driver's 0.13 ms)\n"
               "Vulkan: slow frame (RDR2.exe, 15:18:55.0): 84.0 ms: 2 submits of 117 command buffers, 6.10 ms in the "
               "driver's submit, 2 acquires 0.05 ms, present 0.80 ms (the driver's 0.71 ms)\n"
               # no such lines from a Vulkan program: they are not rows
               "Vulkan: compiles of the last 30 s (RDR2.exe, 15:19:00): 1 shader compiled (1 ms)\n")
        one, many = sp.recorder_rows(log)
        self.assertEqual((one["api"], one["program"], one["at"]), ("vulkan", "vk_pacing_test.exe", "15:18:54.3"))
        self.assertEqual(one["slow_frame"], {"ms": 152.1, "submits": 1, "buffers": 1, "submit_ms": 0.06, "acquires": 1,
                                             "acquire_ms": 0.56, "present_ms": 0.17, "driver_present_ms": 0.13})
        self.assertEqual((many["slow_frame"]["submits"], many["slow_frame"]["buffers"], many["slow_frame"]["acquires"]),
                         (2, 117, 2))

    def test_a_frame_whose_place_was_taken_has_no_numbers_for_it(self):
        line = self.SLOW.splitlines(True)[2].rstrip("\n") + "; the frame 16 before: not kept\n"
        row, = sp.recorder_rows(line)
        self.assertEqual(row["slow_frame"]["frames_before"], 16)
        self.assertNotIn("encoding_ms", row["slow_frame"])

    def test_the_compile_and_gpu_lines_join_the_row_of_their_half_minute(self):
        row, = sp.recorder_rows(self.END)
        self.assertEqual(sorted(row), ["api", "at", "compiles", "gpu", "log_line", "program", "run"])
        self.assertEqual(row["compiles"], {"shaders": 4, "shader_ms": 33, "cached": 0, "cached_ms": 0, "pipelines": 2,
                                           "pipeline_ms": 131, "draw_waits": 2, "draw_wait_ms": 150.7, "total_shaders": 4,
                                           "total_cached": 0, "total_pipelines": 2, "total_draw_wait_ms": 150.7})
        self.assertEqual(row["gpu"], {"busy_s": 2.94, "seconds": 12.85, "percent": 23, "ms_a_frame": 1.96,
                                      "command_buffers": 1.0})

    def test_one_shader_and_one_draw_are_read_as_many_are(self):
        line = self.END.splitlines(True)[1].replace("4 shaders compiled (33 ms)", "1 shader compiled (33 ms)") \
            .replace("2 pipelines (131 ms)", "1 pipeline (131 ms)").replace("2 draws waited", "1 draw waited") \
            .replace("so far 4 shaders compiled", "so far 1 shader compiled").replace("cache, 2 pipelines", "cache, 1 pipeline")
        row, = sp.recorder_rows(line)
        self.assertEqual([row["compiles"][k] for k in ("shaders", "pipelines", "draw_waits", "total_shaders", "total_pipelines")],
                         [1, 1, 1, 1, 1])

    def test_a_compile_line_alone_is_a_row(self):
        # a swap chain that never presented says no frame times when it goes
        row, = sp.recorder_rows(self.END.splitlines(True)[1])
        self.assertEqual(sorted(row), ["api", "at", "compiles", "log_line", "program"])

    def test_a_runs_speed_has_only_what_was_measured(self):
        rows = sp.recorder_rows(self.SLOW + self.END)
        frames = sp.frame_times("", rows)
        self.assertEqual(sp.run_perf(frames, rows), {"frames": 1499, "p99_ms": 15.5, "long_frames": 4,
                                                     "shaders_compiled": 4, "shader_wait_ms": 150.7})
        long_run = dict(frames, count=120000, seconds=1000)
        self.assertEqual(sp.run_perf(long_run, rows)["avg_ms"], 8.3)
        # a Vulkan game has frame times and no compile line
        vulkan = dict(frames, api="vulkan", program="RDR2.exe")
        self.assertEqual(sorted(sp.run_perf(vulkan, rows)), ["frames", "long_frames", "p99_ms"])
        self.assertIsNone(sp.run_perf(None, rows))

    def test_the_reports_speed_says_what_there_is(self):
        report = {"game": {"name": "G", "app": 1, "graphics": ["d3d11"]}, "run": {"verdict": "works", "end": "ended", "seconds": 9},
                  "protium": "0.5.0", "mac": {"model": "Mac16,8", "chip": "Apple M4 Pro", "memory_gb": 24, "macos": "27.2"},
                  "id": "00", "perf": {"frames": 1499, "p99_ms": 15.5, "long_frames": 4}}
        self.assertIn("Speed: 1499 frames, 15.5 ms for the slowest in a hundred, 4 longer than 50 ms\n", sp.report_words(report))
        report["perf"].update(avg_ms=8.3, shaders_compiled=4, shader_wait_ms=150.7)
        self.assertIn("Speed: 1499 frames, 8.3 ms on average, 15.5 ms for the slowest in a hundred, 4 longer than 50 ms; "
                      "4 shaders compiled, 151 ms waited for them\n", sp.report_words(report))
        del report["perf"]
        self.assertIn("Speed: not measured\n", sp.report_words(report))

    def test_record_keeps_the_speed_with_the_run(self):
        log = os.path.join(TEMP, "record-causes.log")
        with open(log, "w") as f:
            f.write("0024:trace:loaddll x\n" + self.SLOW + self.END)
        sp.cmd_record(434343, int(time.time()) - 13, log)
        entry = [r for r in sp.results()[434343] if r.get("by") == "run"][-1]
        self.assertEqual(entry["perf"], {"frames": 1499, "p99_ms": 15.5, "long_frames": 4, "shaders_compiled": 4,
                                         "shader_wait_ms": 150.7})
        with open(os.path.join(sp.HOME_DIR, entry["rows"])) as f:
            kept = [json.loads(l) for l in f]
        self.assertEqual([sorted(k for k in r if k in ("slow_frame", "compiles", "gpu", "run")) for r in kept],
                         [["slow_frame"], ["slow_frame"], ["slow_frame"], ["compiles", "gpu", "run"]])


class RecorderRows(unittest.TestCase):
    """The frame recorder's lines, in the three forms they have had."""
    OLD_DXGI = ("info:  DXGI: frame times: 54000 frames in 900 s, median 16.5 ms, 95% 17.0 ms, 99% 33.5 ms, "
                "worst 412.0 ms, 31 over 50 ms\n"
                "info:  DXGI: the last 30 s: 1650 frames, 3 over 50 ms: at 3.4 s (52 ms), 13.9 s (61 ms), 24.4 s (55 ms)\n"
                "info:  DXGI: a frame of the last 30 s: 4.6 command buffers, 0.00 waits for the GPU (0.00 ms), "
                "2.00 query flushes, 7.63 ms for an earlier frame, 0.05 ms for a drawable, commit 0.00 ms, encoding 7.85 ms\n")
    VULKAN = ("Vulkan: frame times (%s): 3370 frames in 60 s, median 16.5 ms, 95%% 31.0 ms, 99%% 34.0 ms, "
              "worst 801.7 ms, 15 over 50 ms\n"
              "Vulkan: the last 30 s (%s): 1804 frames, 0 over 50 ms\n"
              "Vulkan: a frame of the last 30 s (%s): 2.0 submits of 2.8 command buffers, 0.11 ms in the driver's "
              "submit, 1.0 acquires 0.13 ms, present 0.15 ms (the driver's 0.13 ms)\n")

    def test_an_old_dxgi_half_minute_is_one_row(self):
        row, = sp.recorder_rows("0024:trace:loaddll x\n" + self.OLD_DXGI)
        self.assertEqual((row["api"], row["program"], row["at"], row["log_line"]), ("dxgi", None, None, 2))
        self.assertEqual(row["run"]["count"], 54000)
        self.assertEqual(row["window"], {"frames": 1650, "slow": 3, "slow_at": [[3.4, 52], [13.9, 61], [24.4, 55]]})
        self.assertEqual(row["waits"]["query_flushes"], 2.0)
        self.assertEqual(row["waits"]["encoding_ms"], 7.85)

    def test_two_programs_lines_are_kept_apart_and_timed(self):
        named = self.VULKAN % (("RDR2.exe, 10:39:12",) * 3)
        launcher = self.OLD_DXGI.replace("DXGI: frame times:", "DXGI: frame times (Launcher.exe, 10:39:10):") \
            .replace("DXGI: the last 30 s:", "DXGI: the last 30 s (Launcher.exe, 10:39:10):") \
            .replace("DXGI: a frame of the last 30 s:", "DXGI: a frame of the last 30 s (Launcher.exe, 10:39:10):")
        # the two programs' lines can come between each other's
        lines = launcher.splitlines(True)
        log = lines[0] + named.splitlines(True)[0] + lines[1] + "".join(named.splitlines(True)[1:]) + lines[2]
        rows = sp.recorder_rows(log)
        self.assertEqual([(r["api"], r["program"], r["at"]) for r in rows],
                         [("dxgi", "Launcher.exe", "10:39:10"), ("vulkan", "RDR2.exe", "10:39:12")])
        self.assertEqual(rows[0]["waits"]["command_buffers"], 4.6)
        self.assertEqual(rows[1]["window"], {"frames": 1804, "slow": 0, "slow_at": []})
        self.assertEqual(rows[1]["calls"]["driver_present_ms"], 0.13)
        self.assertEqual(sp.frame_times(log, rows)["program"], "RDR2.exe")

    def test_the_lines_of_26_november_name_the_program_only(self):
        row, = sp.recorder_rows(self.VULKAN % (("RDR2.exe",) * 3))
        self.assertEqual((row["program"], row["at"], row["calls"]["submits"]), ("RDR2.exe", None, 2.0))

    def test_a_program_name_may_hold_brackets(self):
        row, = sp.recorder_rows(self.VULKAN % (("Game (x64).exe, 09:00:00",) * 3))
        self.assertEqual((row["program"], row["at"]), ("Game (x64).exe", "09:00:00"))

    def test_a_decimal_comma_is_read(self):
        log = self.OLD_DXGI.replace("16.5", "16,5").replace("3.4 s", "3,4 s")
        row, = sp.recorder_rows(log)
        self.assertEqual((row["run"]["median"], row["window"]["slow_at"][0]), (16.5, [3.4, 52]))

    def test_a_half_minute_without_its_frame_times_line_does_not_join_the_row_before(self):
        # a swap chain goes (its closing line), and a new one has counted no frame when its first
        # half minute is said: DXMT then writes the window line alone
        log = ("info:  DXGI: frame times (G.exe, 10:00:05): 1220 frames in 17 s, median 13.5 ms, 95% 21.5 ms, "
               "99% 33.0 ms, worst 52.0 ms, 1 over 50 ms\n"
               "info:  DXGI: the last 30 s (G.exe, 10:00:40): 0 frames, 0 over 50 ms\n")
        rows = sp.recorder_rows(log)
        self.assertEqual([sorted(r) for r in rows], [["api", "at", "log_line", "program", "run"],
                                                     ["api", "at", "log_line", "program", "window"]])

    def test_a_closing_line_is_a_row_of_its_own(self):
        log = self.OLD_DXGI + self.OLD_DXGI.splitlines(True)[0].replace("54000", "54100")
        rows = sp.recorder_rows(log)
        self.assertEqual([sorted(r) for r in rows][1], ["api", "at", "log_line", "program", "run"])

    def test_record_keeps_the_rows_with_the_run(self):
        log = os.path.join(TEMP, "record-rows.log")
        with open(log, "w") as f:
            f.write("0024:trace:loaddll x\n" + self.OLD_DXGI + self.VULKAN % (("Game.exe, 10:00:30",) * 3))
        folder = os.path.join(sp.HOME_DIR, "runs", "424242")
        os.makedirs(folder, exist_ok=True)
        for i in range(sp.RUNS_KEPT):                    # a game that already has a full folder
            open(os.path.join(folder, "20260101-%06d.jsonl" % i), "w").close()
        start = 1795665000
        with mock.patch.dict(os.environ, {"PROTIUM_VERSION": "0.0.0-test"}):
            sp.cmd_record(424242, start, log)
        with open(sp.RESULTS) as f:
            entry = json.loads(f.read().splitlines()[-1])
        name = time.strftime("%Y%m%d-%H%M%S", time.localtime(start)) + ".jsonl"
        self.assertEqual(entry["rows"], os.path.join("runs", "424242", name))
        self.assertEqual((entry["frames"]["api"], entry["frames"]["program"]), ("vulkan", "Game.exe"))
        with open(os.path.join(sp.HOME_DIR, entry["rows"])) as f:
            kept = [json.loads(line) for line in f]
        self.assertEqual([r["api"] for r in kept], ["dxgi", "vulkan"])
        names = sorted(os.listdir(folder))
        self.assertEqual(len(names), sp.RUNS_KEPT)
        self.assertNotIn("20260101-000000.jsonl", names)
        self.assertIn(name, names)

    def test_a_run_reads_its_own_log_after_a_later_start_moved_it_aside(self):
        # the Rockstar launcher was still closing when the game was started again: that start moved
        # this run's log to .prev.log, and the name held the new run's, which had no frames yet
        folder = tempfile.mkdtemp(dir=TEMP)
        log = os.path.join(folder, "steamplay-run.log")
        with open(log, "w") as f:
            f.write(self.OLD_DXGI)
        inode = os.stat(log).st_ino
        os.rename(log, os.path.join(folder, "steamplay-run.prev.log"))
        with open(log, "w") as f:
            f.write("fsync: up and running.\n")
        self.assertEqual(sp.own_log(log, str(inode)), os.path.join(folder, "steamplay-run.prev.log"))
        self.assertEqual(sp.own_log(log, None), log)
        with mock.patch.dict(os.environ, {"PROTIUM_VERSION": "0.0.0-test", "STEAMPLAY_LOG_INODE": str(inode)}):
            sp.cmd_record(434343, 1795665000, log)
        with open(sp.RESULTS) as f:
            entry = json.loads(f.read().splitlines()[-1])
        self.assertEqual(entry["frames"]["count"], 54000)
        os.remove(os.path.join(folder, "steamplay-run.prev.log"))      # gone: no frames, not the new run's
        self.assertIsNone(sp.own_log(log, str(inode)))

    def test_a_run_records_what_it_started_with(self):
        env = {"STEAMPLAY_GAME_ENV": "# 2026-11-24: a note\nFEX_HARDWARE_TSO_OFF=none\n\n  FEX_SMCCHECKS=none  \n",
               "MTL_HUD_ENABLED": "1", "WINEDEBUG": "+loaddll,+msgbox", "WINE_MAC_RETINA": "auto"}
        self.assertEqual(sp.run_settings(env), {"env": ["FEX_HARDWARE_TSO_OFF=none", "FEX_SMCCHECKS=none"],
                                                "hud": True, "winedebug": "+loaddll,+msgbox", "retina": "auto"})
        self.assertEqual(sp.run_settings({}), {"env": [], "hud": False, "winedebug": "", "retina": ""})


class ProcessLines(unittest.TestCase):
    """Wine's process line and winecoreaudio's audio line, as check-wave5 items 22 and 23 saw them."""
    GAME = ("Process: the last 5 s (process_stats_test_x86_64.exe, pid 50348, 16:15:15): cpu 15.81 s, P cores 72%, "
            "waiting for a core 19.39 s, ipc 5.65, threads 27, switches 15218, faults 1722, syscalls 3896, mach calls 844; "
            "memory: 15 MB, compressed 0 MB, graphics 0 MB, page-ins 0, read 0 MB, pressure 1, thermal 0; wineserver: "
            "calls 148 0.269 s (select 24 0.122 s, init_thread 24 0.062 s, new_thread 24 0.046 s), waits 0 0.00 s, its cpu "
            "0.01 s; waits: fsync 100 2.09 s, by address 70 1.12 s, sleeps 25 0.50 s, yields 0 0.000 s; FEX: threads 25, jit "
            "0.00 s, lock 0.00 s, blocks 14, smc 0, l1 misses 54, disk-cache misses 14; recorder 25 us\n")
    HELPER = ("Process: the last 5 s (services.exe, pid 50289, 16:15:15): cpu 0.03 s, P cores 100%, waiting for a core 0.00 s, "
              "ipc 1.87, threads 11, switches 3377, faults 4164, syscalls 18455, mach calls 583; memory: 4 MB, compressed 0 MB, "
              "graphics 0 MB, page-ins 1, read 0 MB, pressure 2, thermal 1; wineserver: calls 3098 0.031 s (get_key_value 894 "
              "0.007 s, select 441 0.004 s, create_file 93 0.004 s), waits 0 0.00 s, its cpu 0.20 s; waits: fsync 100 0.62 s, "
              "by address 72 0.24 s, sleeps 0 0.00 s, yields 0 0.000 s; recorder 62 us\n")
    AUDIO = ("Audio: the last 5 s (audio_underrun_test.exe, pid 51349, 16:18:35): callbacks 469, short 1, empty 76, "
             "silence 813 ms, lock busy 0\n")

    def test_a_process_line_is_read_whole(self):
        game, helper = sp.process_rows("x\n" + self.GAME + self.HELPER)
        self.assertEqual((game["program"], game["pid"], game["at"], game["seconds"], game["log_line"]),
                         ("process_stats_test_x86_64.exe", 50348, "16:15:15", 5, 2))
        self.assertEqual((game["cpu"], game["p_cores"], game["waiting"], game["threads"], game["memory_mb"]), (15.81, 72, 19.39, 27, 15))
        self.assertEqual(game["server_top"][0], ["select", 24, 0.122])
        self.assertEqual((game["server_calls"], game["server_cpu"]), (148, 0.01))
        self.assertEqual(game["waits"], {"fsync": [100, 2.09], "address": [70, 1.12], "sleeps": [25, 0.5], "yields": [0, 0.0]})
        self.assertEqual((game["fex"]["blocks"], game["recorder_us"]), (14, 25))
        self.assertNotIn("fex", helper)
        self.assertEqual((helper["pressure"], helper["thermal"]), (2, 1))

    def test_an_exit_line_is_marked(self):
        row, = sp.process_rows(self.GAME.replace("16:15:15)", "16:15:15, exit)"))
        self.assertTrue(row["exit"])

    def test_the_summary_is_of_the_game_and_its_helpers(self):
        rows = sp.process_rows(self.GAME + self.HELPER)
        s = sp.process_summary(rows, "process_stats_test_x86_64.exe")
        self.assertEqual((s["program"], s["lines"], s["cores"], s["waiting_per_s"], s["p_cores"]),
                         ("process_stats_test_x86_64.exe", 1, 3.162, 3.878, 72))
        self.assertEqual((s["helpers_cores_most"], s["server_cores_most"], s["pressure_most"], s["thermal_most"], s["fex_jit_s"]),
                         (0.006, 0.04, 2, 1, 0.0))
        # without the frames' program, the one that used the most processor time
        self.assertEqual(sp.process_summary(rows)["program"], "process_stats_test_x86_64.exe")
        self.assertIsNone(sp.process_summary([]))

    def test_audio_lines_add_up(self):
        rows = sp.process_rows(self.AUDIO + self.AUDIO.replace("16:18:35", "16:19:05"))
        self.assertEqual(sp.audio_summary(rows), {"lines": 2, "short": 2, "empty": 152, "silence_ms": 1626, "lock_busy": 0})
        self.assertIsNone(sp.audio_summary(sp.process_rows(self.GAME)))

    def test_macos_overloads_are_counted_by_cause_and_half_minute(self):
        events = [{"timestamp": "2026-11-26 09:25:06.%06d+1000" % i, "eventMessage":
                   "        HALS_OverloadMessage.cpp:213   HALS_OverloadMessage: Overload possibly due to client timeout."}
                  for i in range(3)]
        events.append({"timestamp": "2026-11-26 09:25:31.000000+1000", "eventMessage":
                       "HALS_OverloadMessage: Overload possibly due to io cycle budget."})
        events.append({"timestamp": "2026-11-26 09:25:32.000000+1000", "eventMessage": "Audio IO Overload thread: 4a84cb"})
        text = "\n".join(json.dumps(e) for e in events) + "\nnot json\n"
        self.assertEqual(sp.count_overloads(text), {"total": 4, "causes": {"client timeout": 3, "io cycle budget": 1},
                                                    "half_minutes": [["09:25:00", 3], ["09:25:30", 1]]})

    def test_record_keeps_them_with_the_frames(self):
        log = os.path.join(TEMP, "record-process.log")
        with open(log, "w") as f:
            f.write(RecorderRows.OLD_DXGI + self.GAME + self.HELPER + self.AUDIO)
        with mock.patch.dict(os.environ, {"PROTIUM_VERSION": "0.0.0-test"}):
            sp.cmd_record(454545, 1795665000, log)
        with open(sp.RESULTS) as f:
            entry = json.loads(f.read().splitlines()[-1])
        self.assertEqual(entry["process"]["program"], "process_stats_test_x86_64.exe")
        self.assertEqual(entry["audio"]["silence_ms"], 813)
        with open(os.path.join(sp.HOME_DIR, entry["rows"])) as f:
            kept = [json.loads(line) for line in f]
        self.assertEqual([r.get("source", r.get("api")) for r in kept], ["dxgi", "process", "process", "audio"])


class RunScriptLog(unittest.TestCase):
    """steamplay-run.sh, as Steam starts it (its output going nowhere): what it says before the
    game starts, and why it stopped, goes into the game's log. Run with a fake Wine, a fake Steam
    folder and a pgrep that finds Steam, so that nothing of Steam's or Wine's runs."""
    SCRIPT = os.path.join(HERE, "..", "steamplay-run.sh")

    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=TEMP)
        d = self.dir
        for sub in ("wine/bin", "nowine", "bin", "steam/Steam.AppBundle/Steam/Contents/MacOS", "steam/steamapps",
                    "lib/steamapps/common/Game", "home", "dlls"):
            os.makedirs(os.path.join(d, sub))
        for path, text in (("wine/bin/wine", "#!/bin/sh\nexit 0\n"), ("bin/pgrep", "#!/bin/sh\nexit 0\n")):
            with open(os.path.join(d, path), "w") as f:
                f.write(text)
            os.chmod(os.path.join(d, path), 0o755)
        # The launcher asks BSD stat for file sizes and inodes. Translate just those
        # formats for the Linux test fixture without changing what ships on macOS.
        if sys.platform.startswith("linux"):
            path = os.path.join(d, "bin/stat")
            with open(path, "w") as f:
                f.write("""#!/bin/sh
case "$2" in
    '%z %N') format='%s %n' ;;
    '%z') format='%s' ;;
    '%i') format='%i' ;;
    *) exit 1 ;;
esac
shift 2
exec /usr/bin/stat -c "$format" "$@"
""")
            os.chmod(path, 0o755)
        open(os.path.join(d, "steam/Steam.AppBundle/Steam/Contents/MacOS/steamclient.dylib"), "w").close()
        open(os.path.join(d, "lib/steamapps/common/Game/game.exe"), "w").close()
        with open(os.path.join(d, "steam/steamapps/libraryfolders.vdf"), "w") as f:
            f.write('"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n}\n' % os.path.join(d, "lib"))
        with open(os.path.join(d, "lib/steamapps/appmanifest_123.acf"), "w") as f:
            f.write('"AppState"\n{\n\t"appid"\t\t"123"\n\t"installdir"\t\t"Game"\n}\n')
        self.compat = os.path.join(d, "lib/steamapps/compatdata/123")
        self.log = os.path.join(self.compat, "steamplay-run.log")

    def start(self, wine="wine", **more):
        import subprocess
        env = dict(os.environ, STEAM_COMPAT_DATA_PATH=self.compat, WINE_INSTALL=os.path.join(self.dir, wine),
                   STEAM_ROOT=os.path.join(self.dir, "steam"), STEAMPLAY_HOME=os.path.join(self.dir, "home"),
                   WIN_STEAM_DLLS=os.path.join(self.dir, "dlls"), PATH=os.path.join(self.dir, "bin") + ":/usr/bin:/bin:/usr/sbin",
                   **more)
        r = subprocess.run(["/bin/bash", self.SCRIPT, "123"], env=env, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not os.path.exists(self.log):
            return r.returncode, None
        with open(self.log) as f:
            return r.returncode, f.read()

    def test_an_error_before_the_game_goes_into_its_log(self):
        status, log = self.start(wine="nowine")
        self.assertEqual(status, 1)
        self.assertRegex(log.splitlines()[0], r"^:: \d{4}-\d\d-\d\d \d\d:\d\d:\d\d: Protium .*, app 123, on .*, macOS ")
        self.assertIn("steamplay-run.sh: error: no Wine in", log)

    def test_classify_early_launcher_failures(self):
        classify = sp.compatibility_module()["classify"]
        for fault, expected in (("steam", "Steam"), ("wine", "Wine"), ("boot", "Wine"), ("dll", "Dependencies")):
            with self.subTest(fault=fault):
                for program, failure in (("bin/pgrep", "steam"), ("wine/bin/wine", "boot")):
                    Path(self.dir, program).write_text("#!/bin/sh\nexit %d\n" % int(fault == failure))
                status, log = self.start(wine="nowine" if fault == "wine" else "wine")
                self.assertEqual(status, 1)
                self.assertEqual(classify(log), expected)

    def font_launch(self):
        for dll in ("steamclient.dll", "steamclient64.dll", "GameOverlayRenderer.dll", "GameOverlayRenderer64.dll"):
            Path(self.dir, "dlls", dll).touch()
        status, log = self.start(PROTIUM_NO_UPDATE_CHECK="1")
        self.assertEqual(status, 0, log)

    def install_font_fixture(self):
        resources = Path(self.dir, "Protium Test.app/Contents/Resources/steamplay")
        (resources / "fonts").mkdir(parents=True)
        for script in ("steamplay-run.sh", "steamplay"):
            shutil.copy(Path(HERE).parent / script, resources)
        self.SCRIPT = str(resources / "steamplay-run.sh")
        font = resources / "fonts/msgothic.ttc"
        font.write_bytes(b"bundled")
        return font, Path(self.compat, "pfx/drive_c/windows/Fonts/msgothic.ttc")

    def test_japanese_fonts_follow_the_app_and_selected_runtime(self):
        font, linked = self.install_font_fixture()
        self.font_launch()
        self.assertTrue(linked.is_symlink())
        self.assertTrue(linked.samefile(font))
        Path(self.compat, "pfx/system.reg").touch()  # already initialized
        moved = Path(self.dir, "Moved.app")
        font.parents[4].rename(moved)
        resources = moved / "Contents/Resources/steamplay"
        self.SCRIPT = str(resources / "steamplay-run.sh")
        self.font_launch()
        self.assertTrue(linked.samefile(resources / "fonts/msgothic.ttc"))
        runtime = Path(self.dir, "wine/share/fonts/msgothic.ttc")
        runtime.parent.mkdir(parents=True)
        runtime.write_bytes(b"runtime")
        self.font_launch()
        self.assertTrue(linked.samefile(runtime))
        Path(self.dir, "wine").rename(Path(self.dir, "old-wine"))
        shutil.copytree(Path(self.dir, "old-wine/bin"), Path(self.dir, "wine/bin"))
        self.font_launch()
        self.assertTrue(linked.samefile(resources / "fonts/msgothic.ttc"))

    def test_chinese_and_korean_fonts_in_new_and_existing_prefixes(self):
        font, linked = self.install_font_fixture()
        names = ("simsun.ttc", "msyh.ttf", "malgun.ttf")
        for name in names:
            font.with_name(name).write_bytes(b"bundled")
        self.font_launch()
        for name in names:
            self.assertTrue(linked.with_name(name).samefile(font.with_name(name)))
        Path(self.compat, "pfx/system.reg").touch()
        installed, private, selected = [linked.with_name(name) for name in names]
        installed.unlink()
        installed.write_bytes(b"player")
        private.unlink()
        player = Path(self.dir, ".local/share/fonts/msyh.ttf")
        player.parent.mkdir(parents=True)
        player.write_bytes(b"player")
        private.symlink_to(player)
        runtime = Path(self.dir, "wine/share/fonts/malgun.ttf")
        runtime.parent.mkdir(parents=True)
        runtime.write_bytes(b"runtime")
        self.font_launch()
        self.assertEqual(installed.read_bytes(), b"player")
        self.assertTrue(private.samefile(player))
        self.assertTrue(selected.samefile(runtime))

    def test_player_font_links_to_macos_survive_cjk_installation(self):
        font, linked = self.install_font_fixture()
        linked.parent.mkdir(parents=True)
        overrides = {"simsun.ttc": "Songti.ttc", "msyh.ttf": "Arial Unicode.ttf", "malgun.ttf": "AppleGothic.ttf"}
        for name, family in overrides.items():
            font.with_name(name).write_bytes(b"bundled")
            linked.with_name(name).symlink_to("/System/Library/Fonts/Supplemental/" + family)
        self.font_launch()
        for name, family in overrides.items():
            self.assertEqual(os.readlink(linked.with_name(name)), "/System/Library/Fonts/Supplemental/" + family)

    def test_font_links_preserve_installed_files_and_private_links(self):
        _, linked = self.install_font_fixture()
        linked.parent.mkdir(parents=True)
        linked.write_bytes(b"installed")
        runtime = Path(self.dir, "wine/share/wine/fonts")
        runtime.mkdir(parents=True)
        (runtime / "custom.ttf").write_bytes(b"Wine")
        (linked.parent / "custom.ttf").write_bytes(b"player")
        self.font_launch()
        self.assertEqual(linked.read_bytes(), b"installed")
        self.assertEqual((linked.parent / "custom.ttf").read_bytes(), b"player")
        linked.unlink()
        linked.symlink_to(Path(self.dir, "my font.ttc"))
        self.font_launch()
        self.assertEqual(os.readlink(linked), str(Path(self.dir, "my font.ttc")))

    def test_the_games_selected_wine_supplies_mono_and_the_dll_defaults(self):
        for dll in ("steamclient.dll", "steamclient64.dll", "GameOverlayRenderer.dll", "GameOverlayRenderer64.dll"):
            open(os.path.join(self.dir, "dlls", dll), "w").close()
        for name in ("plain", "mono", "new"):
            root = os.path.join(self.dir, name)
            os.makedirs(os.path.join(root, "bin"))
            wine = os.path.join(root, "bin", "wine")
            with open(wine, "w") as f:
                f.write('#!/bin/sh\nprintf "%%s\\n" "WINE %s overrides=$WINEDLLOVERRIDES args=$*"\n' % name)
            os.chmod(wine, 0o755)
            if name != "plain":
                folder = os.path.join(root, "share/wine/mono/wine-mono/support")
                os.makedirs(folder)
                with open(os.path.join(folder, "winemono-support.msi"), "w") as f:
                    f.write(name)

        def launch(default, selected, overrides=None, hand=False):
            lines = ["WINE_INSTALL=" + os.path.join(self.dir, selected)]
            if overrides is not None:
                lines.append("WINEDLLOVERRIDES=" + overrides)
            with open(os.path.join(self.dir, "home/game-settings.json"), "w") as f:
                settings = ["WINE_INSTALL=" + os.path.join(self.dir, "mono")] if hand else lines
                json.dump({"123": {"extra": settings}}, f)
            if hand:
                with open(os.path.join(self.dir, "home/env.123"), "w") as f:
                    f.write("\n".join(lines) + "\n")
            status, log = self.start(wine=default, PROTIUM_NO_UPDATE_CHECK="1")
            self.assertEqual(status, 0, log)
            return log

        log = launch("plain", "mono")
        self.assertIn("WINE mono overrides=mshtml= args=msiexec /i ", log)
        self.assertIn(r"\mono\share\wine\mono\wine-mono\support\winemono-support.msi /qn", log)
        self.assertNotIn("msiexec", launch("plain", "mono"))  # already installed
        self.assertNotIn("msiexec", launch("mono", "new", "mscoree="))
        log = launch("mono", "new", "d3d11=b")
        self.assertIn("WINE new overrides=d3d11=b args=msiexec /i ", log)
        self.assertIn(r"\new\share\wine\mono\wine-mono\support\winemono-support.msi /qn", log)
        log = launch("mono", "plain", hand=True)
        self.assertIn("WINE plain overrides=mscoree,mshtml= args=", log)
        self.assertNotIn("msiexec", log)
        self.assertIn("WINE plain overrides= args=", launch("nowine", "plain", "", hand=True))

    def test_a_game_started_through_another_stores_app_gets_its_address(self):
        # issue 1: Steam starts Titanfall 2 with an address for the EA app, not with a program
        for dll in ("steamclient.dll", "steamclient64.dll", "GameOverlayRenderer.dll", "GameOverlayRenderer64.dll"):
            open(os.path.join(self.dir, "dlls", dll), "w").close()
        with open(os.path.join(self.dir, "wine/bin/wine"), "w") as f:
            f.write('#!/bin/sh\n[ "$1" = wineboot ] && exit 0\necho "GAME cwd=$(pwd) args=$*"\n')
        url = "link2ea://launchgame/123?platform=steam&theme=tf2"
        status, log = self.start(PROTIUM_NO_UPDATE_CHECK="1", GAME_EXE=url)
        self.assertEqual(status, 0)
        self.assertNotIn("executable is missing", log)
        self.assertIn("app 123: %s (log:" % url, log)
        game_dir = os.path.join(self.dir, "lib/steamapps/common/Game")
        self.assertIn("GAME cwd=%s args=c:\\windows\\system32\\steam.exe %s\n" % (game_dir, url), log)
        # a program that is not there still stops the start
        status, log = self.start(PROTIUM_NO_UPDATE_CHECK="1", GAME_EXE="nothere.exe")
        self.assertEqual(status, 1)
        self.assertIn("the game's executable is missing", log)

    def test_an_ea_install_retries_once_from_the_games_manifest(self):
        apps = os.path.join(self.dir, "lib/steamapps")
        for dll in ("steamclient.dll", "steamclient64.dll", "GameOverlayRenderer.dll", "GameOverlayRenderer64.dll"):
            open(os.path.join(self.dir, "dlls", dll), "w").close()
        with open(os.path.join(apps, "appmanifest_123.acf"), "w") as f:
            f.write('"AppState"\n{\n"appid" "123"\n"installdir" "Game"\n"InstallScripts"\n{\n"1" "setup.vdf"\n}\n}\n')
        open(os.path.join(apps, "common/Game/EAappInstaller.exe"), "w").close()
        with open(os.path.join(apps, "common/Game/setup.vdf"), "w") as f:
            f.write('"InstallScript" { "Run Process" { "EA" { "process 1" "%INSTALLDIR%\\\\EAappInstaller.exe" } } }')
        with open(os.path.join(self.dir, "wine/bin/wine"), "w") as f:
            f.write("""#!/bin/sh
case "$1" in
    *EAappInstaller.exe)
        [ "$2" = /quiet ] || exit 2
        if [ ! -e "$WINEPREFIX/attempt" ]; then touch "$WINEPREFIX/attempt"; exit 1; fi
        ea="$WINEPREFIX/drive_c/Program Files/Electronic Arts/EA Desktop/EA Desktop"
        mkdir -p "$ea" && touch "$ea/Link2EA.exe" ;;
    reg) echo "registered $5" ;;
    *steam.exe) echo "game started" ;;
esac
""")
        def start():
            status, log = self.start(PROTIUM_NO_UPDATE_CHECK="1", GAME_EXE="link2ea://launchgame/123")
            self.assertEqual(status, 0, log)
            self.assertIn("game started", log)
            return log
        first = start()
        self.assertIn("install script: EA: exit 1", first)
        self.assertNotIn("registered EA", first)
        second = start()
        self.assertIn("install script: EA: exit 0", second)
        self.assertEqual(second.count("registered EA"), 2)
        self.assertNotIn("install script: EA:", start())

    def test_the_run_before_keeps_its_log(self):
        os.makedirs(self.compat)
        with open(self.log, "w") as f:
            f.write("the run before\n")
        self.start(wine="nowine")
        with open(os.path.join(self.compat, "steamplay-run.prev.log")) as f:
            self.assertEqual(f.read(), "the run before\n")

    def test_wine_writes_to_this_runs_log_when_a_second_start_moved_it(self):
        for dll in ("steamclient.dll", "steamclient64.dll", "GameOverlayRenderer.dll", "GameOverlayRenderer64.dll"):
            open(os.path.join(self.dir, "dlls", dll), "w").close()
        moved = os.path.join(self.compat, "moved.log")
        with open(os.path.join(self.dir, "wine/bin/wine"), "w") as f:     # wineboot: another start rotates the log
            f.write('#!/bin/sh\nif [ "$1" = wineboot ]; then mv "%s" "%s"; echo wineboot; else echo GAME; fi\n' % (self.log, moved))
        status, _ = self.start()
        with open(moved) as f:
            log = f.read()
        self.assertEqual(status, 0)
        self.assertRegex(log, r"wineboot\n(.|\n)*:: app 123: .*game\.exe \(log: .*\)\nGAME\n$")

    def test_a_step_that_fails_says_which(self):
        os.makedirs(self.compat)
        open(os.path.join(self.compat, "pfx"), "w").close()     # mkdir -p of the prefix fails
        status, log = self.start()
        self.assertEqual(status, 1)
        self.assertRegex(log, r'the game was not started: a step failed \(status 1, line \d+: mkdir -p "\$prefix"\)')

    @unittest.skipUnless(hasattr(select, "kqueue"), "record --after needs kqueue")
    def test_the_games_own_settings_reach_the_game_and_its_record(self):
        import time
        for dll in ("steamclient.dll", "steamclient64.dll", "GameOverlayRenderer.dll", "GameOverlayRenderer64.dll"):
            open(os.path.join(self.dir, "dlls", dll), "w").close()
        home = os.path.join(self.dir, "home")
        with open(os.path.join(home, "game-settings.json"), "w") as f:
            json.dump({"123": {"hud": "off", "fsync": "off", "extra": ["MY_EXTRA=a b's"]}, "124": {"overlay": "on"}}, f)
        open(os.path.join(home, "hud"), "w").close()        # on for every game; off for this one
        with open(os.path.join(home, "env.123"), "w") as f:  # the file written by hand still counts
            f.write("BY_HAND=1\n")
        with open(os.path.join(self.dir, "wine/bin/wine"), "w") as f:
            f.write('#!/bin/sh\n[ "$1" = wineboot ] && exit 0\n'
                    'echo "GAME hud=${MTL_HUD_ENABLED:-unset} fsync=$WINEFSYNC extra=$MY_EXTRA hand=$BY_HAND '
                    'overlay=${PROTIUM_OVERLAY:-unset} retina=$WINE_MAC_RETINA"\n')
        status, log = self.start(PROTIUM_NO_UPDATE_CHECK="1")
        self.assertEqual(status, 0)
        self.assertIn("GAME hud=unset fsync=0 extra=a b's hand=1 overlay=unset retina=auto\n", log)
        results = os.path.join(home, "results.jsonl")
        for _ in range(100):
            if os.path.exists(results) and os.path.getsize(results):
                break
            time.sleep(0.1)
        with open(results) as f:
            entry = json.loads(f.read().splitlines()[-1])
        self.assertEqual(entry["settings"]["env"], ["MTL_HUD_ENABLED=0", "PROTON_NO_FSYNC=1", "MY_EXTRA='a b'\"'\"'s'", "BY_HAND=1"])
        self.assertEqual(os.listdir(os.path.join(home, "running")), [])     # its "running" file is gone again

    def test_a_game_keeps_the_memory_ordering_unless_its_settings_say_otherwise(self):
        for dll in ("steamclient.dll", "steamclient64.dll", "GameOverlayRenderer.dll", "GameOverlayRenderer64.dll"):
            open(os.path.join(self.dir, "dlls", dll), "w").close()
        home = os.path.join(self.dir, "home")
        with open(os.path.join(self.dir, "wine/bin/wine"), "w") as f:
            f.write('#!/bin/sh\n[ "$1" = wineboot ] && exit 0\necho "GAME tso=${FEX_HARDWARE_TSO_OFF:-unset}"\n')
        status, log = self.start(PROTIUM_NO_UPDATE_CHECK="1")
        self.assertEqual(status, 0)
        self.assertIn("GAME tso=none\n", log)
        with open(os.path.join(home, "game-settings.json"), "w") as f:
            json.dump({"123": {"tso": "all"}}, f)
        status, log = self.start(PROTIUM_NO_UPDATE_CHECK="1")
        self.assertEqual(status, 0)
        self.assertIn("GAME tso=all\n", log)

    def test_the_steam_overlay_is_on_unless_a_game_turns_it_off(self):
        for dll in ("steamclient.dll", "steamclient64.dll", "GameOverlayRenderer.dll", "GameOverlayRenderer64.dll"):
            open(os.path.join(self.dir, "dlls", dll), "w").close()
        library = os.path.join(self.dir, "steam", "gameoverlayrenderer.dylib")
        open(library, "w").close()
        with open(os.path.join(self.dir, "wine/bin/wine"), "w") as f:
            f.write('#!/bin/sh\n[ "$1" = wineboot ] && exit 0\n'
                    'echo "GAME overlay=${WINE_STEAM_OVERLAY:-none} dir=${WINE_STEAM_OVERLAY_DIR:+set} mtld3d=${MTLD3D_CONFIG:-unset}"\n')
        steam_list = "/usr/lib/other.dylib:" + library
        status, log = self.start(PROTIUM_NO_UPDATE_CHECK="1", STEAM_DYLD_INSERT_LIBRARIES=steam_list)
        self.assertEqual(status, 0)
        self.assertIn("GAME overlay=%s dir=set mtld3d=color.space=accurate\n" % library, log)
        for provided, expected in (("other=1", "color.space=accurate;other=1"),
                                   ("color.space=passthrough", "color.space=passthrough"),
                                   ("other=1; color.space = passthrough", "other=1; color.space = passthrough")):
            status, log = self.start(PROTIUM_NO_UPDATE_CHECK="1", STEAM_DYLD_INSERT_LIBRARIES=steam_list,
                                     MTLD3D_CONFIG=provided)
            self.assertEqual(status, 0)
            self.assertIn("mtld3d=%s\n" % expected, log)
        with open(os.path.join(self.dir, "home", "game-settings.json"), "w") as f:
            json.dump({"123": {"overlay": "off"}}, f)
        status, log = self.start(PROTIUM_NO_UPDATE_CHECK="1", STEAM_DYLD_INSERT_LIBRARIES=steam_list)
        self.assertEqual(status, 0)
        self.assertIn("GAME overlay=none dir= mtld3d=unset\n", log)
        self.assertNotIn("Steam passed no overlay library", log)
        # no overlay library in Steam's list: nothing loaded, and nothing to say about it
        os.remove(os.path.join(self.dir, "home", "game-settings.json"))
        status, log = self.start(PROTIUM_NO_UPDATE_CHECK="1", STEAM_DYLD_INSERT_LIBRARIES="/usr/lib/other.dylib")
        self.assertIn("GAME overlay=none dir= mtld3d=unset\n", log)
        self.assertNotIn("Steam passed no overlay library", log)

    def test_fex_keeps_its_code_cache_and_prunes_stale_ones(self):
        for dll in ("steamclient.dll", "steamclient64.dll", "GameOverlayRenderer.dll", "GameOverlayRenderer64.dll"):
            open(os.path.join(self.dir, "dlls", dll), "w").close()
        with open(os.path.join(self.dir, "wine/bin/wine"), "w") as f:
            f.write('#!/bin/sh\n[ "$1" = wineboot ] && exit 0\n'
                    'echo "GAME cache=${FEX_DISKCACHE:-unset} prune=${FEX_DISKCACHEPRUNESTALEENTRIES:-unset}"\n')
        status, log = self.start(PROTIUM_NO_UPDATE_CHECK="1")
        self.assertEqual(status, 0)
        self.assertIn("GAME cache=1 prune=unset\n", log)     # FEX's own default: pruning on


class DiagnoseGames(unittest.TestCase):
    """What Diagnostics says of the last games, from Steam's gameprocess_log as Steam writes it
    (lines from this Mac's, 26 Nov) and Protium's records."""
    TOOL = "'/usr/local/share/steam/compatibilitytools.d/%s/.'/run waitforexitandrun  '%s'"
    LINES = [
        # a run that ended: the tool's process (Steam's child) with 0, the game's own with -1
        '[2026-11-26 15:42:02] AppID 476600 adding PID 39702 as a tracked process "%s"'
        % (TOOL % ("proton-macos", "/Games/steamapps/common/Call of Duty WWII/s2_sp64_ship.exe")),
        "[2026-11-26 15:42:12] AppID 476600 adding PID 39814 as a tracked process",
        "[2026-11-26 15:48:06] AppID 476600 no longer tracking PID 39814, exit code -1",
        "[2026-11-26 15:48:06] AppID 476600 no longer tracking PID 39702, exit code 0",
        "[2026-11-26 15:48:06] Remove 476600 from running list",
        # one Steam stopped following while its tool's process still ran (a launcher left behind)
        '[2026-11-26 14:53:17] AppID 1174180 adding PID 17225 as a tracked process "%s"'
        % (TOOL % ("proton-macos", "/Games/steamapps/common/Red Dead Redemption 2/PlayRDR2.exe")),
        "[2026-11-26 14:56:17] AppID 1174180 adding PID 18187 as a tracked process",
        "[2026-11-26 14:57:29] AppID 1174180 no longer tracking PID 18187, exit code -1",
        "[2026-11-26 14:57:29] Game 1174180 going away; no longer tracking PID 17225",
        "[2026-11-26 14:57:29] Remove 1174180 from running list",
        # one Steam's quit ended, with launch options, and Protium's record lost
        '[2026-11-26 15:23:42] AppID 379720 adding PID 31892 as a tracked process "%s +r_renderAPI 1"'
        % (TOOL % ("proton-macos", "/Games/steamapps/common/DOOM/DOOMx64.exe")),
        "[2026-11-26 15:24:20] AppID 379720 adding PID 32431 as a tracked process",
        "[2026-11-26 15:27:24] AppID 379720 no longer tracking PID 31892, exit code -1",
        "[2026-11-26 15:27:24] Game 379720 going away; no longer tracking PID 32431",
        # the game's own Mac version, and one Steam started without a tool
        '[2026-11-26 16:00:00] AppID 203160 adding PID 50000 as a tracked process "%s"'
        % (TOOL % ("macos-native", "/Games/steamapps/common/Tomb Raider/Tomb Raider.app")),
        '[2026-11-26 16:10:00] AppID 570 adding PID 50100 as a tracked process ""/Games/steamapps/common/dota 2 beta/game/dota.sh""',
        "[2026-11-26 16:20:00] SSGL: InternalUpdateClientGame indicates change to games list",
    ]
    CACHE = {476600: {"name": "Call of Duty: WWII"}, 1174180: {"name": "Red Dead Redemption 2"}, 379720: {"name": "DOOM"},
             203160: {"name": "Tomb Raider"}, 570: {"name": "Dota 2"}}
    RECORDS = {476600: [{"app": 476600, "by": "run", "end": "ended", "seconds": 364, "time": "2026-11-26T15:48:07"}],
               1174180: [{"app": 1174180, "by": "run", "end": "ended", "seconds": 81, "time": "2026-11-26T14:58:54"},   # a later run's
                         {"app": 1174180, "by": "run", "end": "ended", "seconds": 347, "time": "2026-11-26T14:59:04"}]}

    def test_each_run_says_what_ran_how_it_ended_and_its_record(self):
        runs = sp.steam_game_runs(self.LINES)
        self.assertEqual([r["app"] for r in runs], [476600, 1174180, 379720, 203160, 570])
        cod, rdr2, doom, tomb, dota = sp.recent_games(self.CACHE, self.RECORDS, runs).splitlines()
        self.assertIn("Protium ran its Windows version, s2_sp64_ship.exe; ended 15:48:06, exit code 0; "
                      "Protium's record: ended after 364 s", cod)
        self.assertIn("Steam stopped following it at 14:57:29 while it still ran; Protium's record: ended after 347 s", rdr2)
        self.assertIn("DOOMx64.exe, with the options +r_renderAPI 1; ended 15:27:24, exit code not known; no record from Protium", doom)
        self.assertIn("its own Mac version ran (Tomb Raider.app), unchanged; Steam has no end of it; Protium keeps no record of it", tomb)
        self.assertIn("Steam started it itself, without Protium: dota.sh", dota)

    def test_the_logs_of_the_last_games(self):
        library = tempfile.mkdtemp(dir=TEMP)
        compat = os.path.join(library, "steamapps", "compatdata", "379720")
        os.makedirs(compat)
        with open(os.path.join(compat, "steamplay-run.log"), "w") as f:
            f.write(":: 2026-11-26 15:23:42: Protium 0.4.2, app 379720\n" + "0134:fixme:bcrypt:BCryptDuplicateHash ignoring object buffer\n"
                    + "0138:fixme:bcrypt:BCryptDuplicateHash ignoring object buffer\n" * 500 + "the last line\n")
        open(os.path.join(compat, "steamplay-run.prev.log"), "w").close()
        lines = [l.replace("/Games", library) for l in self.LINES]
        text = sp.recent_game_logs(self.CACHE, sp.steam_game_runs(lines))
        self.assertIn("-- 379720 DOOM, started 2026-11-26 15:23:42: %s/steamplay-run.log" % compat, text)
        self.assertIn("fixme:bcrypt:BCryptDuplicateHash ignoring object buffer\n    (and 500 more like it)\nthe last line\n", text)
        self.assertIn("next to it: steamplay-run.prev.log", text)
        self.assertIn("-- 476600 Call of Duty: WWII", text)     # the log it cannot read is named, with why
        self.assertIn("(it cannot be read: No such file or directory)", text)

    def test_long_logs_keep_their_start_and_their_end(self):
        path = os.path.join(tempfile.mkdtemp(dir=TEMP), "big.log")
        with open(path, "w") as f:
            f.write("".join("line %d\n" % i for i in range(5000)))
        text = sp.log_excerpt(path, head=3, tail=2)
        self.assertEqual(text, "line 0\nline 1\nline 2\n[...]\nline 4998\nline 4999\n")
        self.assertTrue(sp.compact_lines(["x" * 400])[0].endswith(" [...]"))

    def test_the_home_folder_is_left_out_in_every_form(self):
        text = sp.scrub_private('/Users/someone/Library L"Z:\\\\Users\\\\someone\\\\Library" Z:\\Users\\someone\\x 76561197960287930',
                                home="/Users/someone")
        self.assertEqual(text, '~/Library L"Z:~\\\\Library" Z:~\\x <id>')


class InstallScripts(unittest.TestCase):
    """A game's install scripts come from its manifest's InstallScripts block and any regular
    root-level installscript.vdf inside the game's folder."""

    def make_game(self, appid=22380, installdir="Game", manifest_scripts=None, create_dir=True):
        lib = tempfile.mkdtemp(dir=TEMP)
        apps = os.path.join(lib, "steamapps")
        os.makedirs(apps)
        game = os.path.join(apps, "common", installdir)
        if create_dir:
            os.makedirs(game)
        block = ""
        if manifest_scripts is not None:
            entries = "".join('\t\t"%d"\t\t"%s"\n' % (i, rel) for i, rel in enumerate(manifest_scripts, 1))
            block = '\t"InstallScripts"\n\t{\n%s\t}\n' % entries
        with open(os.path.join(apps, "appmanifest_%d.acf" % appid), "w") as f:
            f.write('"AppState"\n{\n\t"appid"\t\t"%d"\n\t"installdir"\t\t"%s"\n%s}\n' % (appid, installdir, block))
        return lib, os.path.realpath(game)

    def test_discovers_root_installscript_when_manifest_omits_block(self):
        lib, game = self.make_game(22380, "Fallout New Vegas")
        script = os.path.join(game, "InstallScript.vdf")
        with open(script, "w") as f:
            f.write('"installscript"\n{\n\t"Registry"\n\t{\n'
                    '\t\t"hkey_local_machine\\\\software\\\\bethesda softworks\\\\falloutnv"\n\t\t{\n'
                    '\t\t\t"string"\n\t\t\t{\n\t\t\t\t"installed path"\t\t"%INSTALLDIR%\\\\"\n\t\t\t}\n'
                    '\t\t}\n\t}\n}\n')
        with mock.patch.object(sp, "libraries", return_value=[lib]):
            root, scripts = sp.install_scripts(22380)
            self.assertEqual((root, scripts), (game, [script]))
            out, status = said(sp.cmd_installscript, 22380, True, False, False)
        self.assertEqual(status, 0)
        self.assertIn("22380: 1 step(s) in 1 install script(s)", out)
        self.assertIn("installed path", out)

    def test_matches_root_installscript_case_insensitively(self):
        for name in ("installscript.vdf", "InstallScript.vdf", "INSTALLSCRIPT.VDF"):
            lib, game = self.make_game(101, "Game")
            script = os.path.join(game, name)
            open(script, "w").close()
            open(os.path.join(game, "InstallScript.vdf.bak"), "w").close()
            os.makedirs(os.path.join(game, "sub"))
            open(os.path.join(game, "sub", "InstallScript.vdf"), "w").close()
            with mock.patch.object(sp, "libraries", return_value=[lib]):
                _, scripts = sp.install_scripts(101)
            self.assertEqual(scripts, [script])

    def test_deduplicates_manifest_and_root_script(self):
        for listed in (["InstallScript.vdf", ".\\\\InstallScript.vdf"], ["installscript.vdf"]):
            lib, game = self.make_game(102, "Game", manifest_scripts=listed)
            script = os.path.join(game, "InstallScript.vdf")
            open(script, "w").close()
            with mock.patch.object(sp, "libraries", return_value=[lib]):
                _, scripts = sp.install_scripts(102)
            self.assertEqual(len(scripts), 1)
            self.assertTrue(os.path.samefile(scripts[0], script))

    def test_keeps_manifest_scripts_alongside_root_fallback(self):
        lib, game = self.make_game(103, "Game", manifest_scripts=["setup.vdf"])
        setup = os.path.join(game, "setup.vdf")
        root_script = os.path.join(game, "InstallScript.vdf")
        open(setup, "w").close()
        open(root_script, "w").close()
        with mock.patch.object(sp, "libraries", return_value=[lib]):
            _, scripts = sp.install_scripts(103)
        self.assertEqual(scripts, [setup, root_script])

    def test_ignores_symlinks_non_regular_files_and_path_escapes(self):
        outside = os.path.join(tempfile.mkdtemp(dir=TEMP), "outside.vdf")
        open(outside, "w").close()

        # Root symlink pointing outside the game folder.
        lib, game = self.make_game(201, "Game")
        os.symlink(outside, os.path.join(game, "InstallScript.vdf"))
        with mock.patch.object(sp, "libraries", return_value=[lib]):
            self.assertEqual(sp.install_scripts(201), (game, []))

        # Root directory and FIFO are ignored.
        lib, game = self.make_game(202, "Game")
        os.mkdir(os.path.join(game, "InstallScript.vdf"))
        with mock.patch.object(sp, "libraries", return_value=[lib]):
            self.assertEqual(sp.install_scripts(202), (game, []))
        if hasattr(os, "mkfifo"):
            lib, game = self.make_game(203, "Game")
            os.mkfifo(os.path.join(game, "InstallScript.vdf"))
            with mock.patch.object(sp, "libraries", return_value=[lib]):
                self.assertEqual(sp.install_scripts(203), (game, []))

        # Manifest traversal, symlinked file, and symlinked parent directory escaping root.
        lib, game = self.make_game(204, "Game", manifest_scripts=["../outside.vdf", "link.vdf", "escape/outside.vdf"])
        open(os.path.join(os.path.dirname(game), "outside.vdf"), "w").close()
        os.symlink(outside, os.path.join(game, "link.vdf"))
        os.symlink(os.path.dirname(outside), os.path.join(game, "escape"))
        with mock.patch.object(sp, "libraries", return_value=[lib]):
            self.assertEqual(sp.install_scripts(204), (game, []))

        # Missing game folder does not fail.
        lib, game = self.make_game(205, "Missing", create_dir=False)
        with mock.patch.object(sp, "libraries", return_value=[lib]):
            self.assertEqual(sp.install_scripts(205), (game, []))


class SharedInstallScripts(unittest.TestCase):
    """A game's shared depots (Steam's common redistributables, app 228980) give the install
    scripts that their depot manifests name, from the redistributables' folder."""

    @staticmethod
    def manifest(names):
        def varint(n):
            out = b""
            while True:
                out += bytes([(n & 0x7f) | (0x80 if n > 0x7f else 0)])
                n >>= 7
                if not n:
                    return out

        def field(number, data):
            return varint(number << 3 | 2) + varint(len(data)) + data
        payload = b"".join(field(1, field(1, n.encode())) for n in names)
        return struct.pack("<II", 0x71F617D0, len(payload)) + payload

    def test_the_redistributables_scripts_come_first(self):
        steam = sp.STEAM_ROOT
        apps = os.path.join(steam, "steamapps")
        redist = os.path.join(apps, "common", "Steamworks Shared", "_CommonRedist", "vcredist", "2015")
        os.makedirs(redist, exist_ok=True)
        os.makedirs(os.path.join(apps, "common", "Game"), exist_ok=True)
        os.makedirs(os.path.join(steam, "depotcache"), exist_ok=True)
        with open(os.path.join(redist, "installscript.vdf"), "w") as f:
            f.write('"installscript"\n{\n\t"Run Process"\n\t{\n\t\t"x64"\n\t\t{\n\t\t\t"hasrunkey"\t\t"HKEY_LOCAL_MACHINE\\\\Software'
                    '\\\\Valve\\\\Steam\\\\Apps\\\\CommonRedist\\\\vcredist\\\\2015"\n\t\t\t"process 1"\t\t'
                    '"%INSTALLDIR%\\\\_CommonRedist\\\\vcredist\\\\2015\\\\x64.cmd"\n\t\t}\n\t}\n}\n')
        with open(os.path.join(steam, "depotcache", "228986_42.manifest"), "wb") as f:
            f.write(self.manifest(["_CommonRedist\\vcredist\\2015\\x64.cmd", "_CommonRedist\\vcredist\\2015\\installscript.vdf"]))
        with open(os.path.join(apps, "appmanifest_228980.acf"), "w") as f:
            f.write('"AppState"\n{\n\t"installdir"\t\t"Steamworks Shared"\n\t"InstalledDepots"\n\t{\n\t\t"228986"\n\t\t{\n'
                    '\t\t\t"manifest"\t\t"42"\n\t\t}\n\t}\n}\n')
        with open(os.path.join(apps, "appmanifest_454549.acf"), "w") as f:
            f.write('"AppState"\n{\n\t"installdir"\t\t"Game"\n\t"SharedDepots"\n\t{\n\t\t"228986"\t\t"228980"\n'
                    '\t\t"228990"\t\t"228980"\n\t}\n}\n')
        with mock.patch.object(sp, "libraries", return_value=[steam]):
            shared = sp.shared_install_scripts(454549)
            self.assertEqual(shared, [(os.path.realpath(os.path.join(apps, "common", "Steamworks Shared")),
                                       [os.path.realpath(os.path.join(redist, "installscript.vdf"))])])
            steps = sp.install_script_steps(*shared[0])
        self.assertEqual(steps[0][1], "HKEY_LOCAL_MACHINE\\Software\\Valve\\Steam\\Apps\\CommonRedist\\vcredist\\2015")
        self.assertTrue(steps[0][4].endswith("\\Steamworks Shared\\_CommonRedist\\vcredist\\2015\\x64.cmd"))


class RegistryViews(unittest.TestCase):
    """An install script's registry key goes to the view it names, under a name reg.exe knows."""

    def test_views(self):
        self.assertEqual(sp.registry_views("HKEY_LOCAL_MACHINE_WOW64_32\\SOFTWARE\\Respawn\\Jedi Survivor"),
                         [("HKEY_LOCAL_MACHINE\\SOFTWARE\\Respawn\\Jedi Survivor", "/reg:32")])
        self.assertEqual(sp.registry_views("HKEY_LOCAL_MACHINE_WOW64_64\\SOFTWARE\\Respawn"),
                         [("HKEY_LOCAL_MACHINE\\SOFTWARE\\Respawn", "/reg:64")])
        self.assertEqual(sp.registry_views("HKEY_LOCAL_MACHINE\\SOFTWARE\\Origin Games\\198300"),
                         [("HKEY_LOCAL_MACHINE\\SOFTWARE\\Origin Games\\198300", "/reg:64"),
                          ("HKEY_LOCAL_MACHINE\\SOFTWARE\\Origin Games\\198300", "/reg:32")])


class QuietInstaller(unittest.TestCase):
    """The EA app's installer runs with no window that waits for a click; other programs as asked."""

    def test_quiet(self):
        ea = "Z:\\Games\\Jedi Survivor\\Origin\\redist\\internal\\EAappInstaller.exe"
        self.assertEqual(sp.quiet_installer(ea, ["EAX_LAUNCH_CLIENT=0", "IGNORE_INSTALLED=1"]),
                         ["/quiet", "EAX_LAUNCH_CLIENT=0", "IGNORE_INSTALLED=1"])
        self.assertEqual(sp.quiet_installer(ea, ["/passive"]), ["/passive"])
        self.assertEqual(sp.quiet_installer("Z:\\x\\DXSETUP.exe", ["/silent"]), ["/silent"])


class InstallRecovery(unittest.TestCase):
    def setUp(self):
        self.compat = tempfile.mkdtemp(dir=TEMP)
        self.prefix = os.path.join(self.compat, "pfx")
        os.mkdir(self.prefix)
        self.stamps = os.path.join(self.prefix, sp.INSTALLSCRIPT_DONE)
        self.steps = [("run", "HKLM\\Software\\Game", "Setup", "1", "setup.exe", [])]
        self.calls = []
        self.codes = []

    def launch(self, again=False, mark_done=False):
        def run(args, **kw):
            self.calls.append(args[1:])
            code = self.codes.pop(0) if self.codes else 0
            if code is None:
                raise sp.subprocess.TimeoutExpired(args, kw["timeout"])
            return sp.subprocess.CompletedProcess(args, code)

        with mock.patch.dict(os.environ, WINEPREFIX=self.prefix, STEAMPLAY_WINE=sys.executable), \
                mock.patch.object(sp, "install_scripts", return_value=(self.compat, [])), \
                mock.patch.object(sp, "shared_install_scripts", return_value=[]), \
                mock.patch.object(sp, "install_script_steps", return_value=self.steps), \
                mock.patch.object(sp.subprocess, "run", side_effect=run):
            self.output, status = said(sp.cmd_installscript, 10, False, again, mark_done)
            return status

    def test_timeout_leaves_no_done_key_and_retries_only_the_failed_step(self):
        self.steps.append(("run", "HKLM\\Software\\Game", "Other", "1", "other.exe", []))
        self.codes = [None]
        self.assertEqual(self.launch(), 1)
        self.assertEqual(sp.compatibility_module()["classify"](self.output), "Dependencies")
        self.assertEqual([c[0] for c in self.calls], ["setup.exe", "other.exe", "reg", "reg"])
        self.assertEqual(self.launch(), 0)
        self.assertEqual(self.launch(), 0)
        self.assertEqual([c[0] for c in self.calls[4:]], ["setup.exe", "reg", "reg"])

    def test_repeated_failure_stops_retrying_until_components_are_requested(self):
        self.codes = [1, 1]
        self.assertEqual([self.launch() for _ in range(3)], [1, 1, 1])
        self.assertEqual(self.calls, [["setup.exe"], ["setup.exe"]])
        self.assertFalse(os.path.exists(self.stamps))
        with mock.patch.object(sp, "compat_folder", return_value=self.compat), mock.patch.object(sp, "running_games", return_value=[]):
            said(sp.game_components, 10)
        self.assertEqual(self.launch(), 0)
        self.assertEqual(len(self.calls), 5)
        self.codes = [1]
        self.assertEqual(self.launch(again=True), 1)
        self.assertEqual(self.launch(), 0)
        self.assertEqual(self.calls[5:7], [["setup.exe"], ["setup.exe"]])

    def test_reboot_is_success_including_the_status_wine_returns_on_unix(self):
        for code in (3010, 1641, 194, 105):
            self.codes = [code]
            self.assertEqual(self.launch(again=True), 0)
            self.assertEqual(self.calls[-1][-1], "/reg:32")

    def test_both_registry_views_must_succeed_without_reinstalling(self):
        self.codes = [0, 0, 1]
        self.assertEqual(self.launch(), 1)
        self.assertFalse(os.path.exists(self.stamps))
        self.assertEqual(self.launch(), 0)
        self.assertEqual([c[0] for c in self.calls], ["setup.exe", "reg", "reg", "reg", "reg"])
        self.steps = [("reg", "HKLM\\Game", "Folder", "REG_SZ", "Here")]
        self.codes = [None]
        self.assertEqual(self.launch(), 1)
        self.assertEqual(self.launch(), 0)

    def test_ea_needs_its_launcher_even_after_an_old_success_stamp(self):
        self.steps[0] = self.steps[0][:4] + ("EAappInstaller.exe", ["/quiet"])
        with open(self.stamps, "w") as f:
            f.write("\t".join(self.steps[0][:4]) + "\n")
        self.assertEqual(self.launch(), 1)
        self.assertEqual(self.calls, [["EAappInstaller.exe", "/quiet"]])
        self.assertEqual(self.launch(), 1)
        # An asynchronous setup finished after the last automatic attempt.
        folder = os.path.join(self.prefix, "drive_c/Program Files/Electronic Arts/EA Desktop/1.0/EA Desktop")
        os.makedirs(folder)
        open(os.path.join(folder, "Link2EA.exe"), "w").close()
        self.assertEqual(self.launch(), 0)
        self.assertEqual(self.launch(), 0)
        self.assertEqual([c[0] for c in self.calls], ["EAappInstaller.exe", "EAappInstaller.exe", "reg", "reg"])

    def test_an_old_ea_launcher_does_not_turn_a_failed_update_into_success(self):
        self.steps[0] = self.steps[0][:4] + ("EAappInstaller.exe", [])
        folder = os.path.join(self.prefix, "drive_c/Program Files/Electronic Arts/EA Desktop/EA Desktop")
        os.makedirs(folder)
        open(os.path.join(folder, "Link2EA.exe"), "w").close()
        self.codes = [1, 0]
        self.assertEqual(self.launch(), 1)
        self.assertEqual(sp.compatibility_module()["classify"](self.output), "External launcher")
        self.assertEqual(self.launch(), 0)
        self.assertEqual([c[0] for c in self.calls], ["EAappInstaller.exe", "EAappInstaller.exe", "reg", "reg"])

    def test_explicit_mark_done_still_skips_the_program(self):
        self.steps[0] = self.steps[0][:4] + ("EAappInstaller.exe", [])
        self.assertEqual(self.launch(mark_done=True), 0)
        self.assertEqual(self.launch(), 0)
        self.assertEqual([c[0] for c in self.calls], ["reg", "reg"])


class RecordEnd(unittest.TestCase):
    """How a run ended is the game's: a crash of an install step before it started is not."""

    def end(self, text):
        log = os.path.join(tempfile.mkdtemp(dir=TEMP), "steamplay-run.log")
        with open(log, "w") as f:
            f.write(text)
        with mock.patch.dict(os.environ, {"PROTIUM_VERSION": "0.0.0-test"}):
            sp.cmd_record(454548, 1795665000, log)
        with open(sp.RESULTS) as f:
            return json.loads(f.read().splitlines()[-1])["end"]

    def test_only_what_follows_the_games_start_counts(self):
        installer = "wine: Unhandled page fault on read access to 0000000000000000 at address 0x1 (thread 0024), starting debugger...\n"
        start = ":: app 454548: /Games/game.exe -windowed (log: /Games/steamplay-run.log)\n"
        self.assertEqual(self.end(installer + start + "fsync: up and running.\n"), "ended")
        self.assertEqual(self.end(start + installer), "crash")
        self.assertEqual(self.end(installer), "crash")      # a log of before 27 Nov has no such line


class NewestRelease(unittest.TestCase):
    """Diagnostics says whether this Protium is the newest release the update check saw."""

    def test_older_and_newest(self):
        cache = {"asked": 1795824775, "releases": [{"version": "0.4.1"}, {"version": "0.5.0"}]}
        with mock.patch.object(sp, "json_file", return_value=cache):
            with mock.patch.object(sp, "protium_version", return_value="0.4.1"):
                self.assertIn("newest release: 0.5.0", sp.newest_release())
                self.assertIn("OLDER: please update first", sp.newest_release())
            with mock.patch.object(sp, "protium_version", return_value="0.5.0"):
                self.assertTrue(sp.newest_release().endswith("up to date"))
        with mock.patch.object(sp, "json_file", return_value={}):
            self.assertIn("not known", sp.newest_release())


@unittest.skipUnless(hasattr(select, "kqueue"), "record --after needs kqueue")
class RecordAfter(unittest.TestCase):
    """"record --after": a run is recorded once its process has ended, also when its whole process
    group was killed, as Steam does when it quits."""

    def test_a_run_whose_group_was_killed_is_recorded(self):
        import signal
        import subprocess
        import time
        home = tempfile.mkdtemp(dir=TEMP)
        log = os.path.join(home, "steamplay-run.log")
        with open(log, "w") as f:
            f.write("fsync: up and running.\n")
        # as steamplay-run.sh does it: the waiter in the background, then the shell becomes the game
        script = '"$0" "$1" record --after $$ 454546 %d "%s" </dev/null >/dev/null 2>&1 & exec /bin/sleep 30' % (int(time.time()), log)
        env = dict(os.environ, STEAMPLAY_HOME=home, STEAMPLAY_NO_SYSTEM_LOG="1", PROTIUM_VERSION="0.0.0-test")
        game = subprocess.Popen(["/bin/bash", "-c", script, sys.executable, os.path.join(HERE, "..", "steamplay")],
                                env=env, start_new_session=True)
        time.sleep(1.0)
        os.killpg(game.pid, signal.SIGKILL)
        game.wait()
        results = os.path.join(home, "results.jsonl")
        for _ in range(100):
            if os.path.exists(results) and os.path.getsize(results):
                break
            time.sleep(0.1)
        with open(results) as f:
            entry = json.loads(f.read().splitlines()[-1])
        self.assertEqual((entry["app"], entry["by"], entry["end"]), (454546, "run", "ended"))

    def test_the_wait_ends_when_the_process_does(self):
        import subprocess
        import time
        p = subprocess.Popen(["/bin/sleep", "0.3"])
        t0 = time.time()
        sp.wait_for_exit(p.pid)
        self.assertGreater(time.time() - t0, 0.2)
        p.wait()
        t0 = time.time()
        sp.wait_for_exit(p.pid)     # gone already
        self.assertLess(time.time() - t0, 0.1)


import datetime
import time

TODAY = datetime.date(2026, 11, 25)


def listed(app, graphics, verdict="works", tested="2026-11-20"):
    return {"app": app, "name": "Game %d" % app, "graphics": graphics, "verdict": verdict, "tested": tested}


def shown(status, *tags):
    return parity(status=status, shown_by=list(tags))


class Evidence(unittest.TestCase):
    def test_day_reads_the_forms_the_files_have(self):
        self.assertEqual(sp.day("2026-11-24T19:49:44"), datetime.date(2026, 11, 24))
        self.assertEqual(sp.day("2026-11"), datetime.date(2026, 11, 1))
        self.assertIsNone(sp.day("soon"))
        self.assertIsNone(sp.day("2026-13-40"))

    def test_a_listed_game_gets_its_tags_from_its_graphics(self):
        fact, = sp.game_facts([listed(1, "Direct3D 9, 32-bit")], {})
        self.assertEqual(fact["tags"], {"run", "d3d9", "x86_32"})
        self.assertEqual((fact["good"], fact["date"], fact["name"]), (True, datetime.date(2026, 11, 20), "Game 1"))

    def test_a_game_that_is_not_listed_has_no_name_and_one_api_or_none(self):
        one = {"by": "run", "end": "ended", "seconds": 900, "loaded": ["d3d11", "opengl"], "time": "2026-11-24T10:00:00", "protium": "0.4.0"}
        many = dict(one, loaded=["d3d9", "d3d11", "d3d12", "vulkan"])
        facts = {f["app"]: f for f in sp.game_facts([], {5: [one], 6: [many]})}
        self.assertIsNone(facts[5]["name"])
        self.assertEqual(facts[5]["tags"], {"run", "d3d11"})
        self.assertEqual(facts[6]["tags"], {"run"})      # a launcher loads everything: that shows nothing
        self.assertEqual((facts[5]["date"], facts[5]["version"]), (datetime.date(2026, 11, 24), "0.4.0"))

    def test_what_this_mac_recorded_counts_before_the_list(self):
        crash = {"by": "run", "end": "crash", "seconds": 20, "loaded": ["d3d11"], "time": "2026-11-24T10:00:00"}
        fact, = sp.game_facts([listed(1, "Direct3D 11")], {1: [crash]})
        self.assertIs(fact["good"], False)

    def test_a_row_that_says_works_needs_a_game_that_ran_well_lately(self):
        facts = sp.game_facts([listed(1, "Direct3D 11")], {})
        (row, runs, problem, proposal), = sp.evidence(shown("works", "d3d11"), facts, TODAY)
        self.assertEqual((runs, problem, proposal), ("1 game ran, most recently on 2026-11-20 (Game 1)", "", ""))
        late = TODAY + datetime.timedelta(days=sp.EVIDENCE_DAYS)
        (_, runs, problem, _), = sp.evidence(shown("works", "d3d11"), facts, late)
        self.assertEqual(runs, "")
        self.assertIn("the newest on 2026-11-20", problem)
        (_, _, problem, _), = sp.evidence(shown("works", "vulkan"), facts, TODAY)
        self.assertIn("none on record", problem)

    def test_a_game_that_does_not_run_shows_nothing(self):
        facts = sp.game_facts([listed(1, "Direct3D 11", verdict="broken")], {})
        (_, runs, problem, _), = sp.evidence(shown("works", "d3d11"), facts, TODAY)
        self.assertEqual(runs, "")
        self.assertTrue(problem)

    def test_two_games_propose_works_and_change_nothing(self):
        facts = sp.game_facts([listed(1, "Vulkan"), listed(2, "Vulkan", verdict="plays-with-problems")], {})
        data = shown("partial", "vulkan")
        (row, runs, problem, proposal), = sp.evidence(data, facts, TODAY)
        self.assertIn("it says partial, and 2 games ran,", proposal)
        self.assertNotIn("ran well", runs)
        self.assertEqual((problem, row["status"]), ("", "partial"))
        (_, _, _, proposal), = sp.evidence(shown("partial", "vulkan"), facts[:1], TODAY)
        self.assertEqual(proposal, "")

    def test_games_that_are_not_listed_are_counted_and_not_named(self):
        run = {"by": "run", "end": "ended", "seconds": 900, "loaded": ["d3d11"], "time": "2026-11-24T10:00:00"}
        facts = sp.game_facts([listed(1, "Direct3D 11")], {7: [run], 8: [run]})
        (_, runs, _, _), = sp.evidence(shown("works", "d3d11"), facts, TODAY)
        self.assertEqual(runs, "3 games ran, most recently on 2026-11-24 (Game 1 and 2 more)")

    def test_rows_without_shown_by_are_left_out_and_runs_are_written_into_the_table(self):
        self.assertEqual(sp.evidence(parity(), [], TODAY), [])
        self.assertEqual(sp.parity_tables(parity(runs="1 game ran")).split("\n")[-1],
                         "| A feature | as Linux does it | **works**<br>a game<br><sub>1 game ran.</sub> | — |")


def said(command, *args):
    """What a command prints, and what it returns."""
    import contextlib
    import io
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        status = command(*args)
    return out.getvalue(), status


class PassiveBenchmark(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "results.jsonl"
        patch = mock.patch.object(sp, "RESULTS", str(self.path))
        patch.start()
        self.addCleanup(patch.stop)

    def record(self, **changes):
        entry = dict(app=5283790, by="run", end="ended", seconds=520, protium="0.7.4",
                     settings=dict(env=[], hud=False, winedebug="+loaddll,+msgbox", retina="auto"),
                     frames=dict(api="vulkan", program="game.exe", count=4890, seconds=267,
                                 median=12, p95=16, p99=22.5, worst=116408, slow=7),
                     process=dict(program="game.exe", memory_mb_most=15000))
        sp.add_result(dict(entry, **changes))

    def report(self):
        before = self.path.read_bytes()
        text, _ = said(sp.main, ["benchmark", "5283790", "--json"])
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        return json.loads(text)

    def test_private_recorder_fields_stay_out_of_preview_and_benchmark(self):
        private = "fixture-private"
        log = self.path.parent / "steamplay-run.log"
        log.write_text(FrameCauses.SLOW + FrameCauses.END)
        env = {"STEAMPLAY_GAME_ENV": "KEY=" + private, "STEAMPLAY_LOG_INODE": "",
               "STEAMPLAY_NO_SYSTEM_LOG": "0", "PROTIUM_VERSION": "0.7.3"}
        events = json.dumps({"timestamp": "2026-11-01 12:00:15",
                             "eventMessage": "Overload possibly due to fixture-private."})
        with mock.patch.dict(os.environ, env), mock.patch.object(sp, "HOME_DIR", str(log.parent)), \
                mock.patch.object(sp, "hal_overloads", return_value=sp.count_overloads(events)):
            sp.cmd_record(5283790, int(time.time()) - 120, str(log))
        record = json.loads(self.path.read_text())
        self.assertEqual(record["settings"]["env"], ["KEY=" + private])
        self.assertEqual(record["audio_overloads"]["causes"], {private: 1})
        self.assertTrue((log.parent / record["rows"]).is_file())
        mac = dict(model="Mac16,1", chip="Apple M4", memory_gb=16, macos="15.0")
        with mock.patch.object(sp, "app_cache", return_value={5283790: {"name": "Demo"}}), \
                mock.patch.object(sp, "installed_games", return_value={5283790: ("/fixture-private", "1")}), \
                mock.patch.object(sp, "DATA_DIR", str(log.parent)), \
                mock.patch.object(sp, "scan_game", return_value={"bits": 64}), \
                mock.patch.object(sp, "mac_facts", return_value=mac):
            preview, status = said(sp.cmd_report_show, 5283790, True)
            self.assertEqual(status, 0)
            benchmark, _ = said(sp.main, ["benchmark", "5283790", "--json"])
        self.assertIn(private, (log.parent / "scan.json").read_text())
        self.assertEqual(json.loads(preview)["game"]["bits"], 64)
        self.assertTrue(json.loads(benchmark)["runs"][0]["custom_env"])
        self.assertNotIn(private, preview + benchmark)
        self.assertNotIn("audio_overloads", preview + benchmark)

    def test_report_schema_fields_are_disclosed(self):
        privacy = (Path(HERE).parents[1] / ".github" / "PRIVACY.md").read_text()
        for field in json.loads(Path(sp.REPORT_SCHEMA).read_text())["fields"]:
            self.assertIn("`" + field + "`", privacy)

    def test_long_stall_and_incomplete_run_are_visible(self):
        self.record()
        self.record(protium="0.7.3")
        self.record(app=123)
        self.record(by="player", note="private")
        self.record(end="crash", frames=None)
        data = self.report()
        self.assertEqual(data["comparison"], "incomplete")
        a, b = data["runs"]
        self.assertEqual(a["protium"], "0.7.3")
        self.assertEqual(a["frames"]["median_ms"], 12)
        self.assertEqual(a["frames"]["worst_ms"], 116408)
        self.assertEqual(a["frames"]["slow_per_minute"], 1.57)
        self.assertEqual(a["peak_sampled_memory_mb"], 15000)
        self.assertEqual(b["recorded_end"], "crash")
        self.assertIsNone(b["frames"])
        self.assertIsNone(b["peak_sampled_memory_mb"])
        self.assertNotIn("private", json.dumps(data))

    def test_matching_legacy_records_do_not_establish_gameplay_or_gain(self):
        self.record()
        self.record()
        data = self.report()
        self.assertEqual(data["comparison"], "descriptive_only")
        self.assertIn("scene", data["unverified"])
        self.assertIn("gameplay", data["unverified"])
        self.assertIn("cache_state", data["unverified"])
        text, _ = said(sp.main, ["benchmark", "5283790"])
        self.assertIn("116408", text)
        self.assertIn("descriptive_only", text)

    def test_debug_and_overrides_are_flagged_without_leaking_raw_fields(self):
        self.record(settings=dict(env=["SECRET=private"], winedebug=sp.DETAILED_LOG))
        self.record(settings=dict(env=[], winedebug="private"), protium="private",
                    end="private", process=dict(program="other.exe", memory_mb_most=123))
        data = self.report()
        self.assertNotIn("private", json.dumps(data))
        self.assertEqual(data["comparison"], "incomplete")
        a, b = data["runs"]
        self.assertTrue(a["custom_env"])
        self.assertEqual(a["logging"], "detailed")
        self.assertIsNone(b["peak_sampled_memory_mb"])
        self.assertIsNone(b["protium"])

    def test_no_data_partial_and_malformed_history(self):
        with self.assertRaisesRegex(SystemExit, "No recorded"):
            sp.main(["benchmark", "5283790"])
        self.record()
        self.assertEqual(self.report()["comparison"], "incomplete")
        with self.path.open("ab") as f:
            f.write(b'{"app":')
        with self.assertRaisesRegex(SystemExit, "incomplete or invalid"):
            sp.main(["benchmark", "5283790"])

    def test_invalid_numbers_and_zero_duration_never_invent_a_rate(self):
        self.record(frames=dict(api="dxgi", seconds=0, count=10, slow=0, median=1,
                                p95=2, p99=3, worst=4))
        self.record(frames=dict(api="dxgi", seconds=30, count=3, slow=4, median=1,
                                p95=2, p99=3, worst=float("inf")))
        a, b = self.report()["runs"]
        self.assertIsNone(a["frames"]["slow_per_minute"])
        self.assertIsNone(b["frames"])

    def test_short_or_unknown_sessions_are_incomplete_even_with_frames(self):
        for seconds, reason in [(89, "short_session"), (None, "unknown_duration"),
                                (False, "unknown_duration")]:
            self.record()
            self.record(seconds=seconds)
            data = self.report()
            self.assertEqual(data["comparison"], "incomplete")
            self.assertIn(reason, data["flags"])
        self.record(seconds=90)
        self.record(seconds=90)
        self.assertEqual(self.report()["comparison"], "descriptive_only")
        self.record(compat_preflight=True)
        self.assertEqual(self.report()["comparison"], "incomplete")

    def test_recorder_to_benchmark_preserves_measured_shader_wait(self):
        self.record()
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "log"
            log.write_text(FrameCauses.SLOW + FrameCauses.END)
            with mock.patch.object(sp, "HOME_DIR", folder), mock.patch.dict(
                    os.environ, {"STEAMPLAY_NO_SYSTEM_LOG": "1", "STEAMPLAY_LOG_INODE": ""}):
                sp.cmd_record(5283790, int(time.time()) - 13, str(log))
        data = self.report()
        first, last = data["runs"]
        self.assertIsNone(first["shader_wait_ms"])
        self.assertEqual((last["shaders_compiled"], last["shader_wait_ms"]), (4, 150.7))
        self.assertIn("different_apis", data["flags"])
        self.assertEqual(data["comparison"], "incomplete")
        text, _ = said(sp.main, ["benchmark", "5283790"])
        self.assertIn("150.7 ms", text)
        self.assertIn("short_session", text)

    def test_shader_measurements_must_match_and_zero_is_not_missing(self):
        perf = dict(frames=123, shaders_compiled=0, shader_wait_ms=0)
        self.record(perf=perf)
        self.record(perf=dict(perf, frames=4890))
        a, b = self.report()["runs"]
        self.assertIsNone(a["shaders_compiled"])
        self.assertEqual(b["shader_wait_ms"], 0)

    def test_hud_and_display_overrides_are_flagged_even_when_unchanged(self):
        for _ in range(2):
            self.record(settings=dict(env=[], hud=True, retina="1", winedebug="+loaddll,+msgbox"))
        data = self.report()
        self.assertIn("display_override_or_unknown", data["flags"])
        self.assertNotIn("different_settings", data["flags"])

    def test_unexpected_error_cannot_write_a_diagnostic_or_leak_arguments(self):
        with mock.patch.object(sp, "main", side_effect=RuntimeError("private")), \
                mock.patch.object(sp, "ERROR_LOG", str(self.path)):
            with self.assertRaises(SystemExit) as caught:
                sp.run(["benchmark", "5283790"])
        self.assertNotIn("private", str(caught.exception))
        self.assertFalse(self.path.exists())

    def test_invalid_app_and_extra_arguments(self):
        for args in ([], ["0"], ["../42"], ["1", "--launch"]):
            with self.assertRaisesRegex(SystemExit, "Usage: steamplay benchmark"):
                sp.main(["benchmark"] + args)


class GameSettings(unittest.TestCase):
    """"game <app id>": one game's own settings, as the app's Games page sets them and as
    steamplay-run.sh reads them."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=TEMP)
        for name in ("GAME_SETTINGS", "HIRES"):
            patch = mock.patch.object(sp, name, os.path.join(self.dir, name))
            patch.start()
            self.addCleanup(patch.stop)

    def env(self, appid, **before):
        """What a shell has after --env's lines, given what it had before."""
        import subprocess
        lines, _ = said(sp.cmd_game, appid, ["--env"])
        names = "PROTIUM_OVERLAY MTL_HUD_ENABLED PROTON_DISABLE_HIDRAW PROTON_NO_SDL PROTON_NO_FSYNC FEX_DISKCACHE " \
                "FEX_HARDWARE_TSO_OFF FEX_X87REDUCEDPRECISION WINE_USE_EGL WINEDEBUG WINE_MAC_RETINA MINE"
        show = 'eval "$1"; for n in %s; do [ -n "${!n+x}" ] && printf "%%s=%%s\\n" "$n" "${!n}"; done; true' % names
        r = subprocess.run(["/bin/bash", "-c", show, "bash", lines], env=before, stdout=subprocess.PIPE, universal_newlines=True)
        return dict(line.split("=", 1) for line in r.stdout.splitlines())

    def test_a_setting_is_kept_and_default_takes_it_out(self):
        said(sp.cmd_game, 10, ["set", "overlay", "on"])
        said(sp.cmd_game, 10, ["set", "controller", "playstation"])
        said(sp.cmd_game, 20, ["set", "tso", "none"])
        self.assertEqual(sp.game_settings(), {10: {"overlay": "on", "controller": "playstation"}, 20: {"tso": "none"}})
        self.assertEqual(self.env(10), {"PROTIUM_OVERLAY": "1", "PROTON_DISABLE_HIDRAW": "0", "WINE_MAC_RETINA": "auto"})
        said(sp.cmd_game, 10, ["set", "overlay", "default"])
        said(sp.cmd_game, 20, ["reset"])
        self.assertEqual(sp.game_settings(), {10: {"controller": "playstation"}})
        self.assertEqual(self.env(30), {"WINE_MAC_RETINA": "auto"})     # a game nobody set anything for

    def test_a_game_can_turn_the_steam_overlay_off(self):
        said(sp.cmd_game, 10, ["set", "overlay", "off"])
        self.assertEqual(sp.game_settings(), {10: {"overlay": "off"}})
        self.assertEqual(self.env(10), {"PROTIUM_OVERLAY": "0", "WINE_MAC_RETINA": "auto"})

    def test_the_newer_opengl_of_a_game_is_one_variable(self):
        said(sp.cmd_game, 10, ["set", "opengl", "new"])
        self.assertEqual(self.env(10), {"WINE_USE_EGL": "1", "WINE_MAC_RETINA": "auto"})
        with self.assertRaises(SystemExit):
            said(sp.cmd_game, 10, ["set", "opengl", "on"])

    def test_the_quicker_maths_of_an_old_game_is_one_variable(self):
        said(sp.cmd_game, 10, ["set", "x87", "fast"])
        self.assertEqual(self.env(10), {"FEX_X87REDUCEDPRECISION": "1", "WINE_MAC_RETINA": "auto"})
        said(sp.cmd_game, 10, ["set", "x87", "default"])
        self.assertEqual(self.env(10), {"WINE_MAC_RETINA": "auto"})

    def test_what_is_not_a_setting_is_refused_and_nothing_is_written(self):
        said(sp.cmd_game, 10, ["set", "hud", "on"])
        for args in (["set", "overlay", "maybe"], ["set", "colour", "on"]):
            with self.assertRaises(SystemExit):
                said(sp.cmd_game, 10, args)
        with self.assertRaises(SystemExit) as stopped:
            said(sp.cmd_game, 10, ["set", "extra", "A=1\nrm -rf ~\nB=2"])
        self.assertIn("This line isn't a setting: rm -rf ~", str(stopped.exception))
        self.assertEqual(sp.game_settings(), {10: {"hud": "on"}})

    def test_a_file_from_elsewhere_gives_only_what_is_known(self):
        with open(sp.GAME_SETTINGS, "w") as f:
            json.dump({"10": {"overlay": "on", "tso": "sideways", "new": "x", "extra": ["A=1", "; rm -rf ~", 7]},
                       "x": {"overlay": "on"}, "20": "on", "30": {"hud": ["on"]}}, f)
        self.assertEqual(sp.game_settings(), {10: {"overlay": "on", "extra": ["A=1"]}})

    def test_a_value_reaches_the_shell_as_it_was_typed(self):
        typed = "MINE=two words, a \"quote\", an 'apostrophe', $HOME `id` ; and \\ a backslash"
        said(sp.cmd_game, 10, ["set", "extra", typed])
        self.assertEqual(self.env(10)["MINE"], typed.split("=", 1)[1])

    def test_extra_lines_as_a_player_types_them(self):
        self.assertEqual(sp.extra_lines("# a note\n\n  export A=1 \nB=\"two words\"\nC='x'\nD=\n"), ["A=1", "B=two words", "C=x", "D="])
        said(sp.cmd_game, 10, ["set", "extra", "A=1"])
        said(sp.cmd_game, 10, ["set", "extra", " \n# nothing left\n"])
        self.assertEqual(sp.game_settings(), {})

    def test_an_extra_line_says_otherwise_than_a_switch(self):
        said(sp.cmd_game, 10, ["set", "overlay", "on"])
        said(sp.cmd_game, 10, ["set", "extra", "PROTIUM_OVERLAY=all"])
        self.assertEqual(self.env(10)["PROTIUM_OVERLAY"], "all")

    def test_a_detailed_log_is_for_one_start(self):
        said(sp.cmd_game, 10, ["set", "debuglog", "once"])
        self.assertEqual(json.loads(said(sp.cmd_game, 10, ["--json"])[0])["settings"], {"debuglog": "once"})    # looking uses nothing up
        self.assertEqual(self.env(10).get("WINEDEBUG"), sp.DETAILED_LOG)
        self.assertNotIn("WINEDEBUG", self.env(10))

    def test_full_resolution_is_every_games_and_a_start_that_has_it_keeps_it(self):
        said(sp.cmd_hires, "off")
        self.assertEqual(self.env(10)["WINE_MAC_RETINA"], "0")
        self.assertEqual(self.env(10, WINE_MAC_RETINA="1")["WINE_MAC_RETINA"], "1")


class MenuJob(unittest.TestCase):
    """The menu bar icon: the player's choice, the login job that starts the app for it, and
    what takes that job away."""

    def test_the_job_starts_the_app_without_its_window_and_only_once(self):
        job = sp.menu_job_plist("/Applications/Protium.app/Contents/MacOS/Protium")
        self.assertEqual(job["ProgramArguments"], ["/Applications/Protium.app/Contents/MacOS/Protium", "--menu"])
        self.assertTrue(job["RunAtLoad"])
        self.assertNotIn("KeepAlive", job)      # Quit in the menu means quit

    def test_a_login_item_for_another_copy_of_the_app_is_one_to_write_again(self):
        import plistlib
        mine = "/Applications/Protium.app/Contents/MacOS/Protium"
        with mock.patch.object(sp, "MENU_PLIST", os.path.join(tempfile.mkdtemp(dir=TEMP), "menu.plist")):
            self.assertTrue(sp.menu_job_is_stale(mine))         # none written
            with open(sp.MENU_PLIST, "wb") as f:
                plistlib.dump(sp.menu_job_plist("/Users/me/Downloads/Protium.app/Contents/MacOS/Protium"), f)
            self.assertTrue(sp.menu_job_is_stale(mine))         # the app was moved
            with open(sp.MENU_PLIST, "wb") as f:
                plistlib.dump(sp.menu_job_plist(mine), f)
            self.assertFalse(sp.menu_job_is_stale(mine))
            # from a checkout there is no app to start, and nothing is written
            os.remove(sp.MENU_PLIST)
            with mock.patch.object(sp, "menu_wanted", return_value=True):
                self.assertEqual(sp.cmd_menu_refresh(), 0)
            self.assertFalse(os.path.exists(sp.MENU_PLIST))

    def test_the_choice_is_kept_beside_the_others_and_uninstall_forgets_it(self):
        path = os.path.join(tempfile.mkdtemp(dir=TEMP), "settings.json")
        with open(path, "w") as f:
            json.dump({"update_check": False}, f)
        with mock.patch.object(sp, "SETTINGS", path):
            self.assertIsNone(sp.menu_wanted())
            self.assertEqual(said(sp.cmd_menu, "on")[0], "Protium in the menu bar: on\n")
            self.assertIs(sp.menu_wanted(), True)
            said(sp.cmd_menu, "off")
            self.assertIs(sp.menu_wanted(), False)
            sp.set_menu(None)
            self.assertIsNone(sp.menu_wanted())
            self.assertFalse(sp.update_check_wanted())

    def test_the_guards_script_takes_the_job_away_when_the_app_was_deleted(self):
        import plistlib
        import subprocess
        d = tempfile.mkdtemp(dir=TEMP)
        with mock.patch.object(sp, "GUARD_WRAPPER", os.path.join(d, "guard-run.sh")), \
                mock.patch.object(sp, "GUARD_PLIST", os.path.join(d, "guard.plist")):
            sp.write_guard_wrapper("/usr/bin/python3", "/somewhere/steamplay")
            with open(sp.GUARD_WRAPPER) as f:
                script = f.read()
            self.assertIn("MENU_LABEL=com.redshot.steamplay.menu\n", script)
            self.assertIn('/bin/rm -f "$MENU_PLIST"\n    /bin/launchctl bootout "gui/$(/usr/bin/id -u)/$MENU_LABEL"', script)
            self.assertEqual(subprocess.run(["/bin/sh", "-n", sp.GUARD_WRAPPER]).returncode, 0)
            # a script from before the icon is one to write again
            with open(sp.GUARD_PLIST, "wb") as f:
                plistlib.dump(sp.guard_job_plist(), f)
            self.assertEqual(script, sp.guard_wrapper_text("/usr/bin/python3", "/somewhere/steamplay"))
            self.assertNotEqual(script.replace("MENU_LABEL=", "OTHER="),
                                sp.guard_wrapper_text("/usr/bin/python3", "/somewhere/steamplay"))


class WindowsFolders(unittest.TestCase):
    """"game <app id> fresh" and "leftovers": a game's Windows folder put aside, and the folders
    nothing uses any more."""

    def setUp(self):
        self.lib = os.path.join(tempfile.mkdtemp(dir=TEMP), "lib")
        self.compat = os.path.join(self.lib, "steamapps", "compatdata")
        for sub in ("10/pfx/drive_c", "20/pfx", "30/pfx", "40"):
            os.makedirs(os.path.join(self.compat, sub))
        with open(os.path.join(self.compat, "10/pfx/drive_c/save.dat"), "w") as f:
            f.write("a save")
        fakes = {"libraries": [self.lib], "installed_apps": [(10, "Zeta", self.lib, [])],
                 "app_cache": {10: {"name": "Zeta"}, 20: {"name": "Gone"}, 40: {"name": "Never started"}}}
        for name, value in list(fakes.items()) + [("RUNNING_DIR", os.path.join(self.lib, "running"))]:
            patch = mock.patch.object(sp, name, value) if name == "RUNNING_DIR" else mock.patch.object(sp, name, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_fresh_start_keeps_the_old_folder_and_its_saves(self):
        text, status = said(sp.cmd_game, 10, ["fresh"])
        kept = [n for n in os.listdir(os.path.join(self.compat, "10")) if n.startswith("pfx.before-")]
        self.assertEqual((status, len(kept), os.path.exists(os.path.join(self.compat, "10", "pfx"))), (0, 1, False))
        with open(os.path.join(self.compat, "10", kept[0], "drive_c", "save.dat")) as f:
            self.assertEqual(f.read(), "a save")
        self.assertIn(os.path.join(self.compat, "10", kept[0]), text)
        with self.assertRaises(SystemExit) as stopped:       # there is no folder to put aside now
            said(sp.cmd_game, 10, ["fresh"])
        self.assertIn("no Windows folder yet", str(stopped.exception))

    def test_the_components_are_installed_again_at_the_next_start(self):
        stamps = os.path.join(self.compat, "10", "pfx", "steamplay-installscripts.txt")
        with open(stamps, "w") as f:
            f.write("run\tvcredist\n")
        self.assertEqual(said(sp.cmd_game, 10, ["components"])[1], 0)
        self.assertFalse(os.path.exists(stamps))
        self.assertEqual(said(sp.cmd_game, 10, ["components"])[1], 0)       # nothing noted: the same answer
        with self.assertRaises(SystemExit):
            said(sp.cmd_game, 40, ["components"])                           # a game that never started

    def test_a_game_that_runs_keeps_its_folder(self):
        sp.mark_running(10, os.getpid(), 100, "/a.log")
        with self.assertRaises(SystemExit) as stopped:
            said(sp.cmd_game, 10, ["fresh"])
        self.assertIn("Quit the game first", str(stopped.exception))
        self.assertTrue(os.path.isdir(os.path.join(self.compat, "10", "pfx")))

    def test_what_is_left_over_and_what_is_not(self):
        said(sp.cmd_game, 10, ["fresh"])
        os.makedirs(os.path.join(self.compat, "10", "pfx"))     # the game was started again since
        found = sp.leftovers()
        self.assertEqual([(f["app"], f["name"], f["kind"]) for f in found], [(10, "Zeta", "before"), (20, "Gone", "uninstalled")])
        self.assertTrue(found[0]["path"].startswith(os.path.join(self.compat, "10", "pfx.before-")))
        self.assertEqual(found[1]["path"], os.path.join(self.compat, "20"))
        self.assertGreater(found[0]["bytes"], 0)
        self.assertRegex(found[0]["last"], r"^\d{4}-\d\d-\d\d$")

    def drafts(self, args):
        mac = {"model": "Mac16,8", "chip": "Apple M4 Pro", "memory_gb": 48, "macos": "27.2.1"}
        with mock.patch.object(sp, "mac_facts", return_value=mac), \
                mock.patch.object(sp, "game_settings", return_value={10: {"overlay": "on", "extra": ["SECRET=localvalue"]}}), \
                mock.patch.object(sp, "protium_version", return_value="0.7.3"):
            text, status = said(sp.cmd_game, 10, args)
        self.assertEqual(status, 0)
        self.assertNotIn("SECRET", text)
        self.assertNotIn("localvalue", text)
        self.assertNotIn("github.com", text)
        return text

    def test_moving_a_game_does_not_offer_logs_from_the_old_library(self):
        old = tempfile.mkdtemp(dir=TEMP)
        stale = os.path.join(old, "steamapps", "compatdata", "10")
        os.makedirs(stale)
        open(os.path.join(stale, "steamplay-run.log"), "w").close()
        open(os.path.join(self.lib, "steamapps", "appmanifest_10.acf"), "w").close()
        with mock.patch.object(sp, "libraries", return_value=[old, self.lib]):
            self.assertEqual(sp.compat_folder(10), os.path.join(self.compat, "10"))
            self.assertIn("No game log found", self.drafts(["report"]))

    def test_a_report_is_plain_local_text_without_custom_settings(self):
        text = self.drafts(["report"])
        for line in ("Zeta, 10", "No game log found", "overlay: on", "custom settings omitted",
                     "Mac16,8, Apple M4 Pro, 48 GB", "macOS version: 27.2.1", "Installed Protium version: 0.7.3"):
            self.assertIn(line, text)
        self.assertNotIn(self.compat, text)

    def test_rotated_logs_keep_their_own_version_settings_and_graphics(self):
        game = os.path.join(self.compat, "10")
        path = os.path.join(game, "steamplay-run.log")
        records = []
        with open(path, "w") as f:
            f.write(":: 2026-12-13 10:01:02: Protium 0.7.2, app 10, on Mac\n")
            f.write(r'Loaded "C:\\setup\\d3d11.dll" at 10' + "\n:: app 10: game.exe (log: game.log)\n")
            f.write(r'Loaded "D:\\game\\d3d9.dll" at 10' + "\nSECRET=localvalue\n")
        with mock.patch.dict(os.environ, STEAMPLAY_GAME_ENV="PROTIUM_OVERLAY=0\nSECRET=localvalue"), \
                mock.patch.object(sp, "add_result", side_effect=records.append):
            sp.cmd_record(10, int(sp.time.time()) - 10, path)
        os.rename(path, os.path.join(game, "steamplay-run.prev.log"))
        for suffix in ("", ".prev2", ".prev3", ".prev4", ".prev5", ".prev6"):
            with open(os.path.join(game, "steamplay-run%s.log" % suffix), "w") as f:
                f.write(":: 2026-12-17 11:02:03: Protium 0.7.3, app 10, on Mac\n")
        records.append({"by": "run", "loaded": ["d3d11"], "settings": {"env": ["SECRET=localvalue"]}})
        with mock.patch.object(sp, "results", return_value={10: records}):
            drafts = json.loads(self.drafts(["report", "--json"]))
        self.assertEqual(len(drafts), 6)
        self.assertEqual(drafts[0]["log"], path)
        self.assertIn("steamplay-run.prev5.log", drafts[-1]["label"])
        self.assertNotIn("d3d11", drafts[0]["body"])
        self.assertNotIn("overlay", drafts[0]["body"])
        old = drafts[1]
        self.assertEqual(old["inode"], str(os.stat(old["log"]).st_ino))
        for item in ("steamplay-run.prev.log", "2026-12-13 10:01:02", "Protium 0.7.2", "overlay: off", "d3d9"):
            self.assertIn(item, old["body"])
        self.assertNotIn(game, old["body"])
        self.assertNotIn("d3d11", old["body"])

    def test_a_log_header_does_not_copy_arbitrary_values_into_the_draft(self):
        with open(os.path.join(self.compat, "10", "steamplay-run.log"), "w") as f:
            f.write(":: 2026-12-13 10:01:02: Protium SECRET=localvalue, app 10, on Mac\n")
        self.assertIn("Protium unknown", self.drafts(["report"]))


class RunningGames(unittest.TestCase):
    """The files "record --after" leaves in running/ while a game's process is there."""

    def setUp(self):
        patch = mock.patch.object(sp, "RUNNING_DIR", os.path.join(tempfile.mkdtemp(dir=TEMP), "running"))
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_game_runs_while_its_process_is_the_one_that_was_marked(self):
        import subprocess
        gone = subprocess.Popen(["/usr/bin/true"])
        gone.wait()
        sp.mark_running(10, os.getpid(), 100, "/a.log")
        sp.mark_running(20, gone.pid, 200, "/b.log")
        sp.mark_running(30, os.getpid(), 300, "/c.log")
        path = os.path.join(sp.RUNNING_DIR, "30.json")      # a later process that got the number
        with open(path) as f:
            mark = json.load(f)
        with open(path, "w") as f:
            json.dump(dict(mark, began="Mon Jan  1 00:00:00 2001"), f)
        self.assertEqual([(m["app"], m["log"]) for m in sp.running_games()], [(10, "/a.log")])
        self.assertEqual(os.listdir(sp.RUNNING_DIR), ["10.json"])

    def test_a_later_start_of_the_game_keeps_its_own_file(self):
        sp.mark_running(10, os.getpid(), 100, "/a.log")
        sp.unmark_running(10, os.getpid() + 1)
        self.assertEqual(len(sp.running_games()), 1)
        sp.unmark_running(10, os.getpid())
        self.assertEqual(sp.running_games(), [])

    def test_no_folder_is_no_game(self):
        self.assertEqual(sp.running_games(), [])


class SessionStop(unittest.TestCase):
    """What "record --after" does when a game's steam.exe has ended before the rest of its Wine
    session: the game itself and the wineserver are left behind in the prefix (Steam's Stop), and
    the clean-up has to end them, but only that session's own prefix and only while it is still
    the game that runs. The wineserver and wine it runs are stand-ins here; nothing of Wine or
    Steam is touched."""

    # A stand-in for wineserver, recording each call in the scene's state folder. "wineserver -w"
    # waits for a session that the scene says is over: at once when it ended by itself, never when
    # it is left behind. "-k" makes the server gone, as the real one would.
    WINESERVER = """#!/bin/bash
set -u
state=${STEAMPLAY_STOP_TEST:?}
printf 'wineserver %s prefix=%s\\n' "$*" "$WINEPREFIX" >> "$state/calls"
case ${1:-} in
    -k) : > "$state/gone" ;;
    -w)
        [ -e "$state/gone" ] && exit 0
        if [ "$(cat "$state/scene")" = ended ]; then
            : > "$state/gone"
        else
            exec sleep 30
        fi ;;
esac
exit 0
"""

    # A stand-in for wine: "wineboot --end-session --shutdown" ends a session that was only slow
    # (the scene "residual") and cannot end one that hangs (the scene "hang").
    WINE = """#!/bin/bash
set -u
state=${STEAMPLAY_STOP_TEST:?}
printf 'wine %s prefix=%s debug=%s\\n' "$*" "$WINEPREFIX" "${WINEDEBUG:-}" >> "$state/calls"
case "$(cat "$state/scene")" in
    residual) : > "$state/gone" ;;
    hang) exec sleep 30 ;;
esac
exit 0
"""

    def setUp(self):
        self.root = tempfile.mkdtemp(dir=TEMP)
        self.addCleanup(shutil.rmtree, self.root, True)
        self.prefix = os.path.join(self.root, "pfx")
        self.other = os.path.join(self.root, "other-pfx")
        self.install = os.path.join(self.root, "wine")
        self.state = os.path.join(self.root, "state")
        self.logfile = os.path.join(self.root, "steamplay-run.log")
        self.pid = 4242
        for path in (self.prefix, self.other, self.state, os.path.join(self.install, "bin")):
            os.makedirs(path, exist_ok=True)
        self.stand_in("wineserver", self.WINESERVER)
        self.stand_in("wine", self.WINE)
        self.scene("ended")
        with open(self.logfile, "w") as f:
            f.write("fsync: up and running.\n")
        patch = mock.patch.object(sp, "RUNNING_DIR", os.path.join(self.root, "running"))
        patch.start()
        self.addCleanup(patch.stop)
        # the waiter's environment, as steamplay-run.sh gives it to "record --after"
        patch = mock.patch.dict(os.environ, {
            "STEAMPLAY_STOP_TEST": self.state, "WINEPREFIX": self.prefix,
            "STEAMPLAY_WINE_INSTALL": self.install,
            "STEAMPLAY_STOP_GRACE_SECONDS": "0.4", "STEAMPLAY_STOP_ENDSESSION_SECONDS": "0.4"})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("WINE_INSTALL", None)
        os.environ.pop("STEAMPLAY_LOG_INODE", None)
        # this run's mark: the clean-up must not act when a later start has replaced it
        self.mark(self.pid)

    def stand_in(self, name, text):
        path = os.path.join(self.install, "bin", name)
        with open(path, "w") as f:
            f.write(text)
        os.chmod(path, 0o755)

    def scene(self, name):
        with open(os.path.join(self.state, "scene"), "w") as f:
            f.write(name)

    def mark(self, pid):
        os.makedirs(sp.RUNNING_DIR, exist_ok=True)
        with open(os.path.join(sp.RUNNING_DIR, "42.json"), "w") as f:
            json.dump({"app": 42, "pid": pid, "start": 100, "log": self.logfile}, f)

    def calls(self):
        try:
            with open(os.path.join(self.state, "calls")) as f:
                return f.read().splitlines()
        except OSError:
            return []

    def log_lines(self):
        with open(self.logfile) as f:
            return [line for line in f.read().splitlines() if line.startswith(":: steamplay:")]

    def finish(self):
        sp.finish_wine_session(42, self.pid, self.logfile)
        return self.calls()

    def test_a_session_that_ended_by_itself_is_left_alone(self):
        calls = self.finish()
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith("wineserver -w "))
        self.assertFalse(any("wineboot" in c for c in calls))
        self.assertFalse(any("wineserver -k" in c for c in calls))
        self.assertEqual(self.log_lines(), [])

    def test_a_session_that_is_slow_to_go_is_asked_to_end(self):
        self.scene("residual")
        calls = self.finish()
        self.assertEqual([c.split(" prefix=")[0] for c in calls],
                         ["wineserver -w", "wine wineboot --end-session --shutdown", "wineserver -w"])
        self.assertEqual([c for c in calls if "wineserver -k" in c], [])
        line, = self.log_lines()
        self.assertIn("wineboot --end-session --shutdown", line)
        self.assertIn(self.prefix, line)

    def test_a_session_that_hangs_is_ended_by_the_wineserver(self):
        self.scene("hang")
        started = time.time()
        calls = self.finish()
        self.assertLess(time.time() - started, 8)
        self.assertEqual([c.split(" prefix=")[0] for c in calls],
                         ["wineserver -w", "wine wineboot --end-session --shutdown", "wineserver -w",
                          "wineserver -k", "wineserver -w"])
        line, = self.log_lines()
        self.assertIn("wineserver was stopped with -k", line)
        self.assertIn(self.prefix, line)

    def test_a_later_start_of_the_game_is_not_disturbed(self):
        self.scene("hang")
        self.mark(self.pid + 1)
        self.assertEqual(self.finish(), [])
        self.assertEqual(self.log_lines(), [])

    def test_only_its_own_prefix_is_given_to_wine(self):
        self.scene("residual")
        calls = self.finish()
        self.assertTrue(calls)
        for line in calls:
            self.assertIn("prefix=%s" % self.prefix, line)
            self.assertNotIn(self.other, line)
        self.assertEqual(os.environ["WINEPREFIX"], self.prefix)

    def test_without_a_prefix_it_does_nothing(self):
        os.environ.pop("WINEPREFIX")
        self.assertEqual(self.finish(), [])

    def test_without_a_wine_install_it_does_nothing(self):
        os.environ.pop("STEAMPLAY_WINE_INSTALL")
        self.assertEqual(self.finish(), [])

    def test_without_a_wineserver_it_does_nothing(self):
        os.remove(os.path.join(self.install, "bin", "wineserver"))
        self.assertEqual(self.finish(), [])


class AppState(unittest.TestCase):
    """"app-state": what the app's window and menu show."""

    def test_the_games_that_go_through_protium_and_what_is_known_of_each(self):
        d = tempfile.mkdtemp(dir=TEMP)
        lib = os.path.join(d, "lib")
        os.makedirs(os.path.join(lib, "steamapps", "compatdata", "10"))
        open(os.path.join(lib, "steamapps", "compatdata", "10", "steamplay-run.log"), "w").close()
        cache = {10: {"name": "Zeta", "type": "game", "oslist": ["windows"], "osextended": []},
                 20: {"name": "alpha", "type": "game", "oslist": ["windows", "macos"], "osextended": ["macos64"]},
                 30: {"name": "Redistributables", "type": "config", "oslist": [], "osextended": []},
                 40: {"name": "Mac only, 32-bit", "type": "game", "oslist": ["macos"], "osextended": []}}
        installed = [(10, "Zeta", lib, []), (20, "alpha", lib, []), (30, "Redistributables", lib, []),
                     (50, "Not Protium's", lib, []), (60, "New, not in the cache", lib, [])]
        runs = {10: [{"app": 10, "by": "run", "end": "ended", "seconds": 1200, "time": "2026-11-29T10:00:00"}]}
        fakes = {"steam_ready": None, "steam_running": False, "tools_installed": True, "switch_state": ["linux", "linux"],
                 "app_cache": cache, "current_mapping": {0: sp.PROTON, 20: sp.NATIVE, 50: "something-else"},
                 "installed_apps": installed, "read_choices": {20: "native"}, "results": runs,
                 "game_settings": {10: {"overlay": "on"}}, "protium_version": "0.6.0",
                 "cached_newer_release": {"version": "0.7.0", "page": "https://github.com/x", "download": "https://github.com/x.dmg"}}
        for name, value in fakes.items():
            patch = mock.patch.object(sp, name, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(sp, "RUNNING_DIR", os.path.join(d, "running"))
        patch.start()
        self.addCleanup(patch.stop)
        sp.mark_running(10, os.getpid(), 100, "/a.log")
        sp.mark_running(70, os.getpid(), 100, "/b.log")
        state = sp.window_state()
        self.assertEqual([(g["app"], g["runs_as"], g["choice"], g["mac_build"]) for g in state["games"]],
                         [(20, "mac", "native", True), (60, "windows", "auto", False), (10, "windows", "auto", False)])
        zeta = state["games"][2]
        self.assertEqual((zeta["settings"], zeta["good"], zeta["outcome"], zeta["last"]),
                         ({"overlay": "on"}, True, "it ran for 20 minutes", "2026-11-29T10:00:00"))
        self.assertTrue(zeta["log"].endswith("compatdata/10/steamplay-run.log"))
        self.assertEqual(state["games"][0]["log"], "")
        self.assertEqual([(r["app"], r["name"]) for r in state["running"]], [(10, "Zeta"), (70, "App 70")])
        self.assertEqual((state["set_up"], state["update"]), (True, {"version": "0.7.0", "page": "https://github.com/x", "download": True}))

    def test_what_the_last_check_found_and_nothing_when_told_not_to_ask(self):
        d = tempfile.mkdtemp(dir=TEMP)
        check = os.path.join(d, "update-check.json")
        with open(check, "w") as f:
            json.dump({"releases": [{"version": "0.7.0", "page": "p", "download": ""}, {"version": "0.6.0"}, "junk"]}, f)
        with mock.patch.object(sp, "UPDATE_CHECK", check), mock.patch.object(sp, "protium_version", return_value="0.6.0"):
            with mock.patch.object(sp, "update_check_wanted", return_value=True):
                self.assertEqual(sp.cached_newer_release()["version"], "0.7.0")
            with mock.patch.object(sp, "update_check_wanted", return_value=False):
                self.assertIsNone(sp.cached_newer_release())
        with mock.patch.object(sp, "UPDATE_CHECK", check), mock.patch.object(sp, "protium_version", return_value="0.7.0"):
            self.assertIsNone(sp.cached_newer_release())


class SteamReady(unittest.TestCase):
    def test_diagnostics_can_say_which_of_steams_files_is_missing(self):
        root = tempfile.mkdtemp(dir=TEMP)
        with mock.patch.object(sp, "STEAM_ROOT", root):
            self.assertEqual(sp.steam_missing(), [os.path.join("appcache", "appinfo.vdf"), os.path.join("config", "config.vdf"),
                                                  os.path.join("steamapps", "libraryfolders.vdf"),
                                                  os.path.join("userdata", "<id>", "config", "localconfig.vdf")])
            self.assertIn("hasn't finished its first start", sp.steam_ready())
            for f in (("appcache", "appinfo.vdf"), ("config", "config.vdf"), ("steamapps", "libraryfolders.vdf"),
                      ("userdata", "1234", "config", "localconfig.vdf")):
                os.makedirs(os.path.join(root, *f[:-1]), exist_ok=True)
                open(os.path.join(root, *f), "w").close()
            os.remove(os.path.join(root, "appcache", "appinfo.vdf"))
            self.assertEqual(sp.steam_missing(), [os.path.join("appcache", "appinfo.vdf")])
            open(os.path.join(root, "appcache", "appinfo.vdf"), "w").close()
            self.assertEqual(sp.steam_missing(), [])
            self.assertIsNone(sp.steam_ready())


if __name__ == "__main__":
    unittest.main()
