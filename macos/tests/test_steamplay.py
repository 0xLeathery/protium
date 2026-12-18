#!/usr/bin/env python3
"""Unit tests for the parts of macos/steamplay that work on text and numbers alone: Steam's VDF
files as it reads and writes them, version numbers, what a game's runs say, the judgement of
"discover", the guard's limit, and the clean-up of a game's Wine session (with stand-ins for
wine). Nothing here touches Steam, its folder or the network.

    /usr/bin/python3 -B -m unittest macos/tests/test_steamplay.py

Copyright (C) 2026 Ethan Hurst. GPL-3.0-or-later, see LICENSE.protium.
"""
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
        self.assertEqual(len(os.listdir(sp.BACKUPS)), 1)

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
    def setUp(self):
        if os.path.exists(sp.GUARD_STOPS):
            os.remove(sp.GUARD_STOPS)
        quiet(self)

    def test_stops_three_times_then_leaves_steam_running(self):
        session = ["[2026-11-25 10:00:00] Startup - updater built"]
        self.assertEqual([sp.guard_may_stop(session) for _ in range(sp.GUARD_TRIES)], [True] * sp.GUARD_TRIES)
        self.assertIsNone(sp.guard_gave_up())
        self.assertFalse(sp.guard_may_stop(session))
        self.assertEqual(sp.guard_gave_up(), session[0])
        self.assertFalse(sp.guard_may_stop(session))      # and says so once: the session is remembered

    def test_stops_older_than_the_window_do_not_count(self):
        import time
        os.makedirs(sp.HOME_DIR, exist_ok=True)
        with open(sp.GUARD_STOPS, "w") as f:
            json.dump({"stops": [time.time() - sp.GUARD_WINDOW - 1] * 5}, f)
        self.assertTrue(sp.guard_may_stop(["[2026-11-25 11:00:00] Startup"]))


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

    def test_a_job_that_does_not_name_the_app_is_written_again(self):
        import plistlib
        old = dict(sp.guard_job_plist())
        patch = mock.patch.object(sp, "GUARD_PLIST", os.path.join(TEMP, "guard.plist"))
        patch.start()
        self.addCleanup(patch.stop)
        with open(sp.GUARD_PLIST, "wb") as f:
            plistlib.dump(old, f)
        self.assertFalse(sp.guard_job_is_old())
        self.app()
        self.assertTrue(sp.guard_job_is_old())
        with open(sp.GUARD_PLIST, "wb") as f:
            plistlib.dump(sp.guard_job_plist(), f)
        self.assertFalse(sp.guard_job_is_old())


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
                mock.patch("builtins.print"):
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
            self.assertFalse(sp.guard_job_is_old())
            with open(sp.GUARD_WRAPPER, "w") as f:
                f.write(script.replace("MENU_LABEL=", "OTHER="))
            self.assertTrue(sp.guard_job_is_old())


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
