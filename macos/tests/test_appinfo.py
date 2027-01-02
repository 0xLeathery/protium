"""Small binary Steam caches for launcher, helper and menu checks."""
import hashlib
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import struct
import tempfile
import time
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


def log_line(second, message):
    return time.strftime("[%Y-%m-%d %H:%M:%S] ", time.localtime(second)) + message + "\r\n"


def fresh_cache(root, records=((42, 35), (253, 392))):
    """A new split-only library. IDs in these fixtures hash to the named slots."""
    folder = layout(root).parent
    (root / "appcache/packageinfo.vdf").touch()
    for part in folder.iterdir():
        part.unlink()
    for number, appid in records:
        game = GAME.replace(words(1, 42), words(1, appid))
        (folder / ("appinfo_%02x.vdf" % number)).write_bytes(shard(number, game, appid=appid))
    second = int(folder.stat().st_mtime)
    for part in folder.iterdir():
        os.utime(part, (second, second))
    log = root / "logs/appinfo_log.txt"
    log.parent.mkdir(exist_ok=True)
    log.write_bytes((log_line(second - 7, "Client version: 1797451042")
                     + log_line(second - 7, "ThreadedReadShards: read 0 shards, 0 apps")
                     + log_line(second - 7, "CAppInfoCacheReadFromDiskThread took 0 milliseconds to initialize")
                     + log_line(second, "App cache succeeded writing %d shards (%d apps) in 3 ms"
                                % (len(records), len(records)))).encode())
    return folder, log


def reopened_cache(root):
    """The non-contiguous names shown in #103, plus a simulated relaunch and a one-shard update."""
    folder, log = fresh_cache(root, ((0, 286), (4, 11), (5, 160), (253, 392), (255, 206)))
    now = int(folder.stat().st_mtime)
    for part in folder.iterdir():
        when = now if part.name == "appinfo_04.vdf" else now - 90
        os.utime(part, (when, when))
    log.write_bytes("".join(log_line(now + offset, message) for offset, message in (
        (-97, "Client version: 1797451042"),
        (-97, "ThreadedReadShards: read 0 shards, 0 apps"),
        (-97, "CAppInfoCacheReadFromDiskThread took 0 milliseconds to initialize"),
        (-90, "App cache succeeded writing 4 shards (4 apps) in 3 ms"),
        (-7, "Client version: 1797451042"),
        (-7, "CPackageInfoCacheReadFromDiskThread loaded 3 packages in 1 milliseconds"),
        (-7, "ThreadedReadShards: read 4 shards, 4 apps"),
        (-7, "CAppInfoCacheReadFromDiskThread took 4 milliseconds to initialize"),
        (0, "App cache succeeded writing 1 shards (1 apps) in 3 ms"),
    )).encode())
    return folder, log


class SplitChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder, self.log = self.fixture(self.root)
        self.config = self.root / "config/config.vdf"
        env = mock.patch.dict(os.environ, STEAM_ROOT=str(self.root), STEAMPLAY_HOME=str(self.root / "state"),
                              STEAMPLAY_FAKE_STEAM="1", STEAMPLAY_NO_SYSTEM_LOG="1", PROTIUM_NO_UPDATE_CHECK="1",
                              STEAMPLAY_BACKUPS=str(self.root / "backups"), STEAMPLAY_GUARD_LOG=str(self.root / "guard.log"),
                              STEAMPLAY_TOOLS_DIR=str(self.root / "tools"))
        env.start()
        self.addCleanup(env.stop)
        self.sp = load(Path(__file__).resolve().parents[1] / "steamplay")

    def blocked(self):
        sp = self.sp
        before = self.config.read_bytes()
        for args in (["setup", "--check"], ["setup"], ["prefer", "35", "proton"]):
            with self.assertRaises(sp.CachePending) as error:
                sp.main(args)
            self.assertNotIn("private", str(error.exception.__cause__))
            self.assertEqual(self.config.read_bytes(), before)
            self.assertFalse(any(os.path.exists(p) for p in sp.SWITCH_FILES))
            self.assertFalse(Path(sp.TOOLS_DIR).exists())


class SplitSetup(SplitChecks):
    fixture = staticmethod(fresh_cache)

    def test_102_new_directory_needs_no_legacy_cache(self):
        sp = self.sp
        self.assertIsNone(sp.steam_ready())
        sp.main(["setup", "--check"])
        self.assertEqual(set(sp.app_cache()), {35, 392})
        self.assertNotIn("cache_wait", sp.window_state())
        self.assertFalse((self.root / "appcache/appinfo.vdf").exists())
        lines = self.log.read_bytes().splitlines(keepends=True)
        self.log.write_bytes(lines[0] + b"".join(lines[2:]))
        if hasattr(self.folder.stat(), "st_birthtime"):
            sp.main(["setup", "--check"])
        else:
            self.blocked()

    def test_restart_cannot_hide_a_write_in_the_oldest_shard_second(self):
        second = int(self.folder.stat().st_mtime)
        header = log_line(second, "Client version: 1797451042")
        init = log_line(second, "CAppInfoCacheReadFromDiskThread took 0 milliseconds to initialize")
        write = log_line(second, "App cache succeeded writing 2 shards (2 apps) in 3 ms")
        prior = log_line(second - 7, "Client version: 1797451042")
        zero = log_line(second, "ThreadedReadShards: read 0 shards, 0 apps")
        for tally in (zero, ""):
            with self.subTest(tally=tally), mock.patch.object(self.sp, "cache_birthtime", return_value=second):
                restarted = header + tally + init + write
                self.log.write_bytes((prior + restarted).encode())
                self.sp.main(["setup", "--check"])
                conflict = log_line(second, "App cache succeeded writing 3 shards (3 apps) in 3 ms")
                self.log.write_bytes((prior + zero + init + conflict + restarted).encode())
                self.blocked()

    def test_same_second_restart_at_the_log_read_boundary(self):
        second = int(self.folder.stat().st_mtime)
        restart = log_line(second, "Client version: 1797451042")
        tally = log_line(second, "ThreadedReadShards: read 0 shards, 0 apps")
        init = log_line(second, "CAppInfoCacheReadFromDiskThread took 0 milliseconds to initialize")
        write = log_line(second, "App cache succeeded writing 2 shards (2 apps) in 3 ms")
        after = (restart + tally + init + write).encode()
        conflict = log_line(second, "App cache succeeded writing 3 shards (3 apps) in 3 ms").encode()
        # Place the beginning of the bounded read within the conflicting write.
        limit = len(after) + len(conflict) // 2
        with mock.patch.object(self.sp, "CACHE_HISTORY_LIMIT", limit):
            self.log.write_bytes(conflict + after)
            self.blocked()
        earlier = log_line(second - 1, "Client version: 1").encode()
        # Leave a full earlier line within the tail for the control.
        with mock.patch.object(self.sp, "CACHE_HISTORY_LIMIT", len(after) + len(earlier) + 4):
            self.log.write_bytes(b"older content\n" + earlier + after)
            self.sp.main(["setup", "--check"])

    def test_sparse_history_read_denied(self):
        real_open = os.open

        def restricted(path, *args, **kwargs):
            if path == str(self.log):
                raise PermissionError(path)
            return real_open(path, *args, **kwargs)

        with mock.patch.object(os, "open", restricted):
            with self.assertRaises(self.sp.CachePending) as error:
                self.sp.main(["setup", "--check"])
        self.assertEqual(str(error.exception), self.sp.CACHE_ACCESS)

    def test_102_unconfirmed_batches_cannot_authorise_setup(self):
        data = self.log.read_bytes()
        for bad in (b"", data[:-3], data.replace(b"2 shards", b"3 shards"), data.replace(b"2 apps", b"3 apps"),
                    data.replace(b"succeeded", b"failed"), data.replace(b"initialize", b"private"),
                    data + data.splitlines(keepends=True)[0], data + data.splitlines(keepends=True)[-1]):
            with self.subTest(data=bad):
                self.log.write_bytes(bad)
                self.blocked()
        saved = self.log.rename(self.root / "private")
        self.blocked()
        self.log.symlink_to(saved)
        self.blocked()
        self.log.unlink()
        saved.rename(self.log)
        part = self.folder / "appinfo_2a.vdf"
        os.utime(part, (1, 1))
        self.blocked()
        part.unlink()
        self.blocked()

    def test_102_unsupported_contents_keep_waiting(self):
        part = self.folder / "appinfo_2a.vdf"
        saved = part.read_bytes()
        when = part.stat().st_mtime
        for bad in (shard(42), shard(42, GAME), shard(41, GAME), saved[:-1], saved[:-1] + b"x"):
            part.write_bytes(bad)
            os.utime(part, (when, when))
            self.blocked()
        part.write_bytes(saved)
        os.utime(part, (when, when))
        (self.root / "appcache/appinfo.vdf").write_bytes(legacy())
        self.blocked()

    def test_102_log_is_a_transaction_input(self):
        sp = self.sp
        _, inputs = sp.mapping_cache()
        self.assertFalse(sp.mapping_inputs_changed(inputs))
        original = self.config.read_bytes()
        exchange = sp.exchange_files

        def interrupt(stage, path):
            exchange(stage, path)
            if Path(path) == self.config and self.log.exists():
                self.log.rename(self.root / "rotated")

        with mock.patch.object(sp, "exchange_files", interrupt), self.assertRaisesRegex(OSError, "inputs changed"):
            sp.main(["prefer", "35", "proton"])
        self.assertTrue(sp.mapping_inputs_changed(inputs))
        self.assertEqual(self.config.read_bytes(), original)
        self.assertFalse(Path(sp.CHOICES).exists())

    def test_102_all_installed_and_selected_games_must_be_present(self):
        choices = Path(self.sp.CHOICES)
        choices.parent.mkdir(exist_ok=True)
        choices.write_text('{"999":"native"}')
        self.blocked()
        self.assertEqual(choices.read_text(), '{"999":"native"}')
        choices.unlink()
        (self.root / "steamapps/libraryfolders.vdf").write_text('"path" "%s"' % self.root)
        (self.root / "steamapps/appmanifest_999.acf").write_text('"AppState" {}')
        self.blocked()

    def test_102_recheck_primary_library_and_preferences_during_setup(self):
        sp = self.sp
        _, inputs = sp.mapping_cache()
        choices = Path(sp.CHOICES)
        choices.parent.mkdir(exist_ok=True)
        choices.write_text('{"999":"native"}')
        self.assertTrue(sp.mapping_inputs_changed(inputs))
        choices.unlink()
        self.assertFalse(sp.mapping_inputs_changed(inputs))
        manifest = self.root / "steamapps/appmanifest_999.acf"
        before = self.config.read_bytes()
        with mock.patch.object(sp, "cmd_tools", side_effect=manifest.touch), \
                mock.patch.object(sp, "write_switch") as switch, self.assertRaises(SystemExit):
            sp.main(["setup"])
        switch.assert_not_called()
        self.assertEqual(self.config.read_bytes(), before)
        self.assertTrue(sp.mapping_inputs_changed(inputs))
        self.blocked()
        manifest.unlink()
        sp.main(["prefer", "35", "proton"])
        self.assertEqual(sp.current_mapping()[35], sp.PROTON)
        self.assertEqual(sp.read_choices(), {35: "proton"})


class ReopenedSetup(SplitChecks):
    fixture = staticmethod(reopened_cache)

    def test_103_non_contiguous_hex_slots_survive_steam_restart(self):
        self.sp.main(["setup", "--check"])
        self.assertEqual(set(self.sp.app_cache()), {286, 11, 160, 392, 206})
        config = self.config.read_bytes()
        lines = self.log.read_bytes().splitlines(keepends=True)
        self.log.write_bytes(b"".join(lines[:-1]))
        self.assertEqual(self.sp.window_state()["cache_wait"], self.sp.CACHE_WAIT)
        self.log.write_bytes(b"".join(lines))
        self.assertNotIn("cache_wait", self.sp.window_state())
        self.assertEqual(self.config.read_bytes(), config)

    def test_missing_initial_tally_requires_creation_by_first_write(self):
        lines = self.log.read_bytes().splitlines(keepends=True)
        self.log.write_bytes(b"".join(lines[:1] + lines[2:]))
        first_write = int(self.folder.stat().st_mtime) - 90
        for offset in (-7, -2, 0.75):
            with self.subTest(offset=offset), mock.patch.object(
                    self.sp, "cache_birthtime", return_value=first_write + offset):
                self.sp.main(["setup", "--check"])
        for born in (None, first_write - 8, first_write + 1, first_write + 89):
            with self.subTest(born=born), mock.patch.object(self.sp, "cache_birthtime", return_value=born):
                self.blocked()

    def test_103_requires_corroborated_latest_completed_read_and_matching_deltas(self):
        data = self.log.read_bytes()
        lines = data.splitlines(keepends=True)
        for bad in (b"".join(lines[4:]), b"".join(lines[:7]), data[:-4],
                    data.replace(b"4 shards,", b"5 shards,"), data.replace(b", 4 apps", b", 5 apps"),
                    data.replace(b"writing 4", b"writing 5"), data.replace(b"(4 apps)", b"(5 apps)"),
                    data.replace(b"writing 1", b"writing 2"), data.replace(b"(1 apps)", b"(2 apps)"),
                    data + lines[-1], data + lines[4], data + lines[6], data.replace(b"writing 1", b"failed 1")):
            with self.subTest(data=bad):
                self.log.write_bytes(bad)
                self.blocked()

    def test_103_unchanged_restart_and_ambiguous_rewrite(self):
        data = self.log.read_bytes()
        last = int(self.folder.stat().st_mtime)
        restart = (log_line(last + 1, "Client version: 1797451042")
                   + log_line(last + 1, "ThreadedReadShards: read 5 shards, 5 apps")
                   + log_line(last + 1, "CAppInfoCacheReadFromDiskThread took 2 milliseconds to initialize")).encode()
        self.log.write_bytes(data + restart)
        self.sp.main(["setup", "--check"])
        self.log.write_bytes(restart)
        self.blocked()
        # A successful write may also replace a populated slot, not add a new one.
        # A pre-existing file gone missing in that same second would look identical.
        self.log.write_bytes(data.replace(b"4 shards", b"5 shards").replace(b"4 apps", b"5 apps"))
        self.blocked()

    def test_103_missing_game_and_same_count_replacements_remain_blocked(self):
        part = self.folder / "appinfo_05.vdf"
        stamp = part.stat().st_mtime
        when = self.folder.stat().st_mtime
        part.unlink()
        self.blocked()
        self.log.write_bytes(self.log.read_bytes().replace(b"read 4 shards, 4 apps", b"read 3 shards, 3 apps"))
        self.blocked()
        self.log.write_bytes(self.log.read_bytes().replace(b"read 3 shards, 3 apps", b"read 4 shards, 4 apps"))
        for bad in (shard(5), shard(5, GAME), shard(4, GAME)):
            part.write_bytes(bad)
            os.utime(part, (stamp, stamp))
            os.utime(self.folder, (when, when))
            os.utime(self.log)
            self.blocked()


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
