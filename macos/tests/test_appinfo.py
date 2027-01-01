"""Small binary Steam caches for launcher, helper and menu checks."""
import hashlib
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock
import zlib


def load(script):
    loader = importlib.machinery.SourceFileLoader("launcher", str(script))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("launcher", loader))
    loader.exec_module(module)
    return module


def words(*values):
    return struct.pack("<%dI" % len(values), *values)


KEYS = b"appinfo\0appid\0common\0name\0type\0oslist\0osextended\0"
GAME = (b"\0" + words(0) + b"\2" + words(1, 42) + b"\0" + words(2)
        + b"\1" + words(3) + b"Test Game\0" + b"\1" + words(4) + b"Game\0"
        + b"\1" + words(5) + b"windows,macos\0" + b"\1" + words(6) + b"macos64\0\10\10\10")


def legacy(game=GAME):
    record = words(42, 60 + len(game)) + bytes(40) + hashlib.sha1(game).digest() + game + words(0)
    return words(0x07564429, 1, 16 + len(record), 0) + record + words(7) + KEYS


def shard(number, game=None, offset=0, appid=42):
    keys = index = payload = b""
    if game:
        keys = KEYS
        payload = hashlib.sha1(game).digest() + game
        index = words(appid, offset, len(payload), 64) + bytes(64)
    return pack_shard(number, int(bool(game)), index, keys, payload)


def pack_shard(number, count, index, keys, payload):
    header = words(0x0756442a, 1, number, 256, count, len(index), 7 if keys else 0,
                   len(keys), len(payload), zlib.crc32(index + keys))
    return header + words(zlib.crc32(header)) + index + keys + payload


def layout(root):
    for name in ("steamapps/libraryfolders.vdf", "userdata/1/config/localconfig.vdf", "config/config.vdf"):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    path.write_text('"InstallConfigStore" { "Software" { "Valve" { "Steam" { } } } }')
    folder = root / "appcache/appinfo"
    folder.mkdir(parents=True)
    for i in range(256):
        (folder / ("appinfo_%02x.vdf" % i)).write_bytes(shard(i, GAME if i == 42 else None))
    return folder / "appinfo_2a.vdf"


class AppInfo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.part = layout(self.root)
        self.old = self.root / "appcache/appinfo.vdf"
        self.config = self.root / "config/config.vdf"
        env = mock.patch.dict(os.environ, STEAM_ROOT=str(self.root), STEAMPLAY_HOME=str(self.root / "state"),
                              STEAMPLAY_FAKE_STEAM="1", STEAMPLAY_NO_SYSTEM_LOG="1", PROTIUM_NO_UPDATE_CHECK="1",
                              STEAMPLAY_BACKUPS=str(self.root / "backups"), STEAMPLAY_GUARD_LOG=str(self.root / "guard.log"),
                              STEAMPLAY_TOOLS_DIR=str(self.root / "tools"))
        env.start()
        self.addCleanup(env.stop)
        self.sp = load(Path(__file__).resolve().parents[1] / "steamplay")

    def test_single_and_split_metadata_and_choices_agree(self):
        sp = self.sp
        sp.main(["setup", "--check"])
        games = sp.app_cache()
        self.assertEqual(games[42]["name"], "Test Game")
        self.assertEqual(sp.wanted_mapping(games, {})[42][0], sp.NATIVE)
        self.assertEqual(sp.wanted_mapping(games, {42: "proton"})[42][0], sp.PROTON)
        self.old.write_bytes(legacy())
        with self.assertRaises(sp.CachePending):
            sp.main(["setup", "--check"])
        self.part.parent.rename(self.root / "saved")
        sp.main(["setup", "--check"])
        self.assertEqual(sp.app_cache(), games)
        for broken in (legacy().replace(b"Test Game", b"Lost Game"), legacy()[:-1], legacy(GAME[:-1]), legacy(GAME + b"x"), legacy(b"\xff")):
            self.old.write_bytes(broken)
            with self.assertRaises(sp.CachePending):
                sp.app_cache()

    def test_variable_summaries_keep_following_records_aligned(self):
        index = payload = b""
        for appid, summary in ((42, bytes(63) + b"JP\0"), (43, bytes(46) + words(1, 42) + bytes(14)),
                               (44, bytes(64))):
            game = GAME.replace(words(1, 42), words(1, appid))
            raw = hashlib.sha1(game).digest() + game
            index += words(appid, len(payload), len(raw), len(summary)) + summary
            payload += raw
        self.part.write_bytes(pack_shard(42, 3, index, KEYS, payload))
        self.sp.main(["setup", "--check"])
        self.assertEqual({k: v["name"] for k, v in self.sp.app_cache().items()},
                         {42: "Test Game", 43: "Test Game", 44: "Test Game"})

    def test_invalid_index_boundaries_with_valid_checksums(self):
        raw = hashlib.sha1(GAME).digest() + GAME
        for count, declared, actual in ((1, 63, 63), (1, 65, 64), (1, 64, 65), (2, 64, 64)):
            with self.subTest(count=count, declared=declared, actual=actual):
                index = words(42, 0, len(raw), declared) + bytes(actual)
                self.part.write_bytes(pack_shard(42, count, index, KEYS, raw))
                with self.assertRaises(self.sp.CachePending):
                    self.sp.app_cache()

    def check_cache_message(self, expected):
        sp = self.sp
        original = self.config.read_bytes()
        message = sp.window_state()["cache_wait"]
        self.assertIn(expected, message)
        self.assertNotIn(str(self.root), message)
        for action in (["setup", "--check"], ["setup", "--dry-run"], ["status"]):
            with self.subTest(action=action), self.assertRaises(SystemExit) as result:
                sp.run(action)
            self.assertEqual(result.exception.code, message)
        self.assertFalse(Path(sp.ERROR_LOG).exists())
        self.assertEqual(self.config.read_bytes(), original)
        self.assertFalse(Path(sp.CHOICES).exists())

    def test_cache_guidance_for_both_layouts_and_recovery(self):
        self.old.write_bytes(legacy())
        self.check_cache_message("two Steam library caches")
        self.old.unlink()
        self.part.write_bytes(b"broken")
        self.check_cache_message("verify Steam")
        self.part.parent.rename(self.root / "saved")
        self.old.write_bytes(b"broken")
        self.check_cache_message("verify Steam")
        self.old.write_bytes(legacy())
        self.sp.run(["setup", "--check"])
        self.assertNotIn("cache_wait", self.sp.window_state())

    def test_cache_access_error_does_not_disclose_paths(self):
        with mock.patch.object(self.sp, "cache_stamp", side_effect=PermissionError(str(self.root))):
            self.check_cache_message("access")

    def test_access_denied_before_cache_discovery(self):
        real_stat = os.stat
        markers = {str(self.old), str(self.part.parent)}

        def restricted(path, *args, **kwargs):
            if path in markers:
                raise PermissionError(path)
            return real_stat(path, *args, **kwargs)

        with mock.patch.object(os, "stat", restricted):
            self.assertEqual(self.sp.steam_readiness(), (self.sp.CACHE_ACCESS, []))
            self.check_cache_message("read access")

    def test_unexpected_setup_fault_still_records_traceback(self):
        sp = self.sp
        with mock.patch.object(sp, "app_cache", side_effect=RuntimeError("unexpected failure")):
            with self.assertRaisesRegex(SystemExit, "Something went wrong"):
                sp.run(["setup", "--check"])
        self.assertIn("Traceback", Path(sp.ERROR_LOG).read_text())

    def test_bad_shard_never_returns_a_partial_library(self):
        data = self.part.read_bytes()
        for broken in (data[:20], data[:-1], shard(43, GAME), shard(42, GAME, offset=1),
                       shard(42, GAME, appid=8), shard(42, GAME[:-1]), shard(42, b"\xff")):
            self.part.write_bytes(broken)
            with self.assertRaises(self.sp.CachePending):
                self.sp.app_cache()
        for pos in (40, 70, 125, len(data) - 1):
            self.part.write_bytes(data[:pos] + bytes([data[pos] ^ 1]) + data[pos + 1:])
            with self.assertRaises(self.sp.CachePending):
                self.sp.app_cache()
        self.part.write_bytes(shard(42))
        with self.assertRaises(self.sp.CachePending):
            self.sp.app_cache()
        self.part.write_bytes(data)
        other = self.part.with_name("appinfo_ff.vdf")
        other.write_bytes(shard(255, GAME))
        with self.assertRaises(self.sp.CachePending):
            self.sp.app_cache()

    def test_replacement_during_read_and_layout_change(self):
        sp = self.sp
        read = sp.cache_shard

        def replace(d, number, apps):
            read(d, number, apps)
            if number == 42:
                temp = self.root / "replacement"
                temp.write_bytes(d)
                temp.replace(self.part)

        with mock.patch.object(sp, "cache_shard", replace), self.assertRaises(sp.CachePending):
            sp.app_cache()
        _, inputs = sp.mapping_cache()
        self.assertFalse(sp.mapping_inputs_changed(inputs))
        self.old.write_bytes(legacy())
        self.assertTrue(sp.mapping_inputs_changed(inputs))
        self.part.parent.rename(self.root / "saved")
        _, inputs = sp.mapping_cache()
        (self.root / "saved").rename(self.part.parent)
        self.assertTrue(sp.mapping_inputs_changed(inputs))

    def test_wait_recheck_preserves_warning_and_never_retries_change(self):
        sp = self.sp
        original = self.config.read_bytes()
        choices = Path(sp.CHOICES)
        choices.parent.mkdir(exist_ok=True)
        choices.write_text('{"42":"proton"}')
        Path(sp.warning_path()).touch()
        data = self.part.read_bytes()
        self.part.unlink()
        for action in (["setup"], ["prefer", "42", "native"], ["status"]):
            with self.assertRaises(sp.CachePending):
                sp.main(action)
        self.assertEqual(sp.window_state()["cache_wait"], sp.CACHE_WAIT)
        self.assertTrue(sp.guard_warning())
        self.part.write_bytes(data)
        self.assertNotIn("cache_wait", sp.window_state())
        self.assertTrue(sp.guard_warning())
        self.assertEqual(self.config.read_bytes(), original)
        self.assertEqual(sp.read_choices(), {42: "proton"})

    def test_interrupted_setup_requires_a_fresh_request(self):
        sp = self.sp
        original = self.config.read_bytes()
        data = self.part.read_bytes()
        with mock.patch.object(sp, "cmd_tools", side_effect=self.part.unlink), \
                mock.patch.object(sp, "write_switch") as switch, self.assertRaises(SystemExit):
            sp.main(["setup"])
        switch.assert_not_called()
        self.part.write_bytes(data)
        sp.main(["setup", "--check"])
        self.assertEqual(self.config.read_bytes(), original)
        self.assertFalse(Path(sp.CHOICES).exists())

    def test_shard_changes_during_publication_roll_back_both_files(self):
        sp = self.sp
        original = self.config.read_bytes()
        choices = Path(sp.CHOICES)
        choices.parent.mkdir(exist_ok=True)
        choices.write_text('{"42":"proton"}')
        exchange = sp.exchange_files
        data = self.part.read_bytes()

        def interrupt(stage, path):
            exchange(stage, path)
            if Path(path) == self.config:
                self.part.write_bytes(data[:-1])

        with mock.patch.object(sp, "exchange_files", interrupt), self.assertRaisesRegex(OSError, "inputs changed"):
            sp.main(["prefer", "42", "native"])
        self.assertEqual(self.config.read_bytes(), original)
        self.assertEqual(sp.read_choices(), {42: "proton"})
        self.part.write_bytes(data)
        sp.main(["prefer", "42", "native"])
        self.assertEqual(sp.current_mapping()[42], sp.NATIVE)
        self.assertEqual(sp.read_choices(), {42: "native"})
