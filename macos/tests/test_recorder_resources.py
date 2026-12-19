"""Exercise the standalone macOS sampler against disposable test workloads."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


class RecorderResources(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.tool = Path(directory.name) / "recorder-resources"
        subprocess.run(["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-o",
                        cls.tool, Path(__file__).with_name("recorder_resources.c")], check=True)

    def test_live_group(self):
        # The child stays alive until stdin reaches EOF. No external processes.
        with subprocess.Popen([sys.executable, "-IB", "-c",
                               "import sys; x=b'x'*16777216; print(1,flush=True); sys.stdin.read()"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            self.assertEqual(child.stdout.readline(), b"1\n")
            with subprocess.Popen([self.tool, "1", str(os.getpid()), str(child.pid)],
                                  stdout=subprocess.PIPE) as sampler:
                start = time.process_time()
                while sampler.poll() is None:
                    until = time.monotonic() + 0.01
                    while time.monotonic() < until:
                        pass
                    time.sleep(0.04)
                consumed = time.process_time() - start
                self.assertEqual(sampler.returncode, 0)
                report = json.load(sampler.stdout)
            child.stdin.close()
        self.assertEqual(set(report), {"seconds", "samples", "max_delay_ms", "start_monotonic_ns",
                                       "cpu_seconds", "peak_memory_mb"})
        self.assertEqual((report["seconds"], report["samples"]), (1, 5))
        self.assertGreater(report["start_monotonic_ns"], 0)
        self.assertLess(report["max_delay_ms"], 250)
        self.assertGreater(report["cpu_seconds"], 0)
        self.assertAlmostEqual(report["cpu_seconds"], consumed, delta=0.08)
        self.assertGreater(report["peak_memory_mb"], 16)

    def test_invalid_inputs_and_missing_process_produce_no_partial_summary(self):
        pid = str(os.getpid())
        for args in [["1"], ["0", pid], ["3601", pid], ["1", "-1"], ["1", pid, pid],
                     ["1", pid, "2147483647"], ["1", "private"]]:
            with self.subTest(args=args):
                proc = subprocess.run([self.tool, *args], capture_output=True)
                self.assertNotEqual(proc.returncode, 0)
                self.assertEqual(proc.stdout, b"")
                self.assertNotIn(b"private", proc.stderr)
