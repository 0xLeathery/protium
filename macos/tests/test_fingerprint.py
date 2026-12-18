"""Exercise the public command on generated PE headers, never real games."""
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
import runpy
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile
import unittest

MACOS = Path(__file__).resolve().parents[1]


def image(machine=0x8664, direct=(), delayed=(), dll=False, managed=False):
    """One synthetic section. File offset 0x200 maps to RVA 0x1000."""
    data = bytearray(4096)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3c, 0x80)
    size = 224 if machine == 0x14c else 240
    struct.pack_into("<4sHH12xHH", data, 0x80, b"PE\0\0", machine, 1, size, 0x2002 if dll else 2)
    struct.pack_into("<H", data, 0x98, 0x10b if size == 224 else 0x20b)
    section = 0x98 + size
    struct.pack_into("<IIII", data, section + 8, 3584, 4096, 3584, 512)
    dirs = section - 128
    struct.pack_into("<I", data, dirs - 4, 16)
    if managed:
        struct.pack_into("<II", data, dirs + 14 * 8, 0x1100, 72)
    pos = 2048
    for index, offset, step, field, names in ((1, 512, 20, 12, direct), (13, 1024, 32, 4, delayed)):
        if names:
            struct.pack_into("<II", data, dirs + 8 * index, offset + 3584, step * (len(names) + 1))
        for name in names:
            if index == 13:
                struct.pack_into("<I", data, offset, 1)
            struct.pack_into("<I", data, offset + field, pos + 3584)
            data[pos:pos + len(name)] = name.encode("ascii")
            pos += len(name) + 1
            offset += step
    return data


class Fingerprint(unittest.TestCase):
    def setUp(self):
        lab = tempfile.TemporaryDirectory()
        self.addCleanup(lab.cleanup)
        self.root = Path(lab.name)
        self.game = self.root / "private game"
        self.game.mkdir()
        self.exe = self.game / "Secret Name.exe"
        state = self.root / "state"
        state.mkdir()
        for name in ("settings.json", "game-settings.json", "choices.json", "scan.json"):
            (state / name).write_text('{"existing":true}')
        self.env = dict(HOME=lab.name, STEAMPLAY_HOME=str(state), STEAM_ROOT=str(self.root / "steam"),
                        TMPDIR=lab.name, PROTIUM_NO_UPDATE_CHECK="1", STEAMPLAY_NO_SYSTEM_LOG="1")

    def snapshot(self):
        result = {}
        for path in self.root.rglob("*"):
            info = path.lstat()
            result[path] = (info.st_ino, info.st_mtime_ns, info.st_mode,
                            path.read_bytes() if stat.S_ISREG(info.st_mode) else None)
        return result

    def inspect(self, success=True):
        before = self.snapshot()
        result = subprocess.run([sys.executable, "-IB", str(MACOS / "steamplay"), "fingerprint", str(self.exe)],
                                env=self.env, cwd=self.root, capture_output=True, text=True, timeout=15)
        self.assertEqual(before, self.snapshot())
        self.assertNotIn(str(self.root), result.stdout + result.stderr)
        self.assertNotIn("Secret Name", result.stdout + result.stderr)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_graphics_and_dependencies(self):
        self.exe.write_bytes(image(direct=["D3D9.DLL", "d3d10_1.dll", "d3d11.dll", "d3d12.dll",
                                           "VCRUNTIME140_1.dll", "steam_api64.dll", "private.dll"],
                                   delayed=["Vulkan-1.dll", "OpenGL32.dll", "XInput1_3.dll"]))
        result = self.inspect()
        self.assertEqual(result, self.inspect())
        self.assertEqual({x["value"] for x in result["graphics"]},
                         {"d3d9", "d3d10", "d3d11", "d3d12", "opengl", "vulkan"})
        self.assertEqual({x["value"] for x in result["dependencies"]},
                         {"Visual C++ v14", "Steamworks", "DirectX legacy runtime"})
        self.assertNotIn("private.dll", json.dumps(result))
        for item in result["graphics"] + result["dependencies"]:
            self.assertEqual(item["confidence"], "medium" if "delayed" in item["evidence"] else "high")

    def test_cpu_minimum_only(self):
        self.exe.write_bytes(image() + b"AVX2 required d3d12.dll")
        (self.game / "System_Requirements.txt").write_text(
            "Recommended CPU features: AVX2\nMinimum CPU features: SSE4.2, AVX\nRequired CPU features: AVX2 optional")
        result = self.inspect()
        self.assertEqual(result["graphics"], [])
        self.assertEqual(result["cpu"]["architecture"]["value"], "x86_64")
        features = result["cpu"]["requirements"]
        self.assertEqual([features[k]["value"] for k in ("sse2", "sse4.2", "avx", "avx2")],
                         ["required", "declared", "declared", "unknown"])

    def test_machine_and_managed(self):
        for machine, managed, expected in ((0x14c, False, "x86"), (0xaa64, False, "arm64"),
                                           (0x14c, True, "unknown"), (0x9999, False, "unknown")):
            self.exe.write_bytes(image(machine, managed=managed))
            result = self.inspect()
            self.assertEqual(result["cpu"]["architecture"]["value"], expected)
            self.assertEqual(bool(result["dependencies"]), managed)
            self.assertEqual(result["cpu"]["requirements"]["sse2"]["value"], "unknown")

    def test_engine_markers_and_renderer(self):
        self.exe.write_bytes(image())
        (self.game / "unrelated.pck").touch()
        (self.game / "installer.exe").write_bytes(image(direct=["d3d9.dll"]))
        self.assertEqual(self.inspect()["engines"], [])
        (self.game / "UnityPlayer.dll").write_bytes(image(dll=True, direct=["d3d11.dll"]))
        result = self.inspect()
        self.assertEqual(result["engines"][0]["value"], "Unity")
        self.assertEqual(result["graphics"][0]["value"], "d3d11")
        (self.game / "UnityPlayer.dll").unlink()
        self.exe.with_suffix(".pck").touch()
        self.assertEqual(self.inspect()["engines"][0]["value"], "Godot")
        self.exe = self.game / "Example-Win64-Shipping.exe"
        self.exe.write_bytes(image())
        self.assertEqual(self.inspect()["engines"][0]["value"], "Unreal")
        (self.game / "engine.dll").touch()
        (self.game / "tier0.dll").touch()
        self.assertEqual([x["value"] for x in self.inspect()["engines"]], ["Unreal", "Source"])

    def test_links_and_non_regular_files(self):
        outside = self.root / "outside"
        outside.write_bytes(image())
        self.exe.symlink_to(outside)
        self.inspect(False)
        self.exe.unlink()
        os.mkfifo(self.exe)
        self.inspect(False)
        self.exe.unlink()
        self.exe.write_bytes(image())
        (self.game / "UnityPlayer.dll").symlink_to(outside)
        (self.game / "system-requirements.txt").symlink_to(outside)
        self.assertEqual(self.inspect()["engines"], [])

    def test_existing_survey_interface(self):
        sp = runpy.run_path(str(MACOS / "steamplay"))
        self.exe.write_bytes(image(direct=["D3D11.dll"], delayed=["VULKAN-1.dll"], managed=True))
        self.assertEqual(sp["pe_info"](self.exe), {"bits": 64, "managed": True,
                                                  "imports": {"d3d11.dll", "vulkan-1.dll"}})
        scan = sp["scan_game"](str(self.game), [self.exe.name])
        self.assertEqual(sorted(scan["apis"]), ["d3d11", "vulkan"])
        self.assertEqual(scan["bits"], 64)
        self.assertTrue(scan["dotnet"])
        self.exe.write_bytes(b"MZ")
        self.assertIsNone(sp["pe_info"](self.exe))

    def test_invalid_input(self):
        self.inspect(False)
        for raw in (b"MZ", image()[:100], image(dll=True), b"not a game"):
            self.exe.write_bytes(raw)
            self.inspect(False)
