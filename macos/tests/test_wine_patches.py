"""Offline checks for Wine patch application on incremental builds."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "wine-patches.py"
spec = importlib.util.spec_from_file_location("wine_patches", SCRIPT)
patches = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patches)


class WinePatches(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.origin, self.mirror, self.stack = [
            Path(tmp.name, name) for name in ("origin", "mirror", "patches")
        ]
        for path in self.origin, self.mirror, self.stack:
            path.mkdir()
        self.manifest = self.mirror / ".build-wine-patched"
        self.source = self.origin / "test.c"
        self.source.write_text("a\n")
        self.target = self.mirror / "test.c"

    def edit(self, name, before, after):
        (self.stack / name).write_text(
            f"--- a/test.c\n+++ b/test.c\n@@ -1 +1 @@\n-{before}\n+{after}\n"
        )

    def build(self):
        patches.prepare(self.origin, self.mirror, self.stack, self.manifest)

    def test_order_incremental_change_and_retirement(self):
        self.edit("2.patch", "b", "c")
        self.edit("1.patch", "a", "b")
        self.build()
        self.assertEqual(self.target.read_text(), "c\n")
        self.assertEqual(self.manifest.read_text(), "/test.c\n")
        stamp = self.target.stat().st_mtime_ns
        self.build()
        self.assertEqual(self.target.stat().st_mtime_ns, stamp)
        self.edit("2.patch", "b", "d")
        self.build()
        self.assertEqual(self.target.read_text(), "d\n")
        for patch in self.stack.iterdir():
            patch.unlink()
        self.build()
        self.assertEqual(self.target.read_text(), "a\n")
        self.assertEqual(self.source.read_text(), "a\n")
        self.assertEqual(self.manifest.read_text(), "")

    def test_conflict_preserves_last_build(self):
        self.edit("1.patch", "a", "b")
        self.build()
        self.edit("1.patch", "a", "c")
        self.edit("2.patch", "b", "d")
        with self.assertRaises(subprocess.CalledProcessError):
            self.build()
        self.assertEqual(self.target.read_text(), "b\n")
        self.assertEqual(self.source.read_text(), "a\n")
