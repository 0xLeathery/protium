import json
from pathlib import Path
import runpy
import unittest

HERE = Path(__file__).parent
PROBE = runpy.run_path(str(HERE / "check_shader_reuse.py"))
summary = runpy.run_path(str(HERE / "first_light_cache.py"))["summary"]
OK = b"vk loop scope: 3 cases, 0 wrong\n"
HEADER = b":: 2026-12-19 12:00:00: Protium 0.7.4, app 5283790, private\n"
START = b":: app 5283790: private (log: private)\n"
TOTAL = (b"MESA: info: KosmicKrisp: pipelines made in all: 0 render and 1 compute pipelines "
         b"in 0.00 s (longest 0 ms); 0 compiled by Metal (0.00 s), the rest found in its cache; "
         b"0 refused indirect command buffers (0.00 s lost); 1 shaders from a cache\n")
WINDOW = TOTAL.replace(b" in all", b"")


class CacheProbe(unittest.TestCase):
    def test_totals_only(self):
        count = PROBE["deserialisations"]
        self.assertEqual(count(OK, WINDOW + TOTAL), 1)
        for stdout, stderr in [(b"", TOTAL), (OK, WINDOW), (OK, TOTAL * 2),
                               (OK, TOTAL.replace(b"1 compute", b"2 compute"))]:
            with self.assertRaises(ValueError):
                count(stdout, stderr)

    def test_real_log_boundaries(self):
        for data in [[HEADER, START], [HEADER, START, WINDOW, HEADER],
                     [HEADER, START, START, WINDOW], [HEADER, START, WINDOW[:60]],
                     [HEADER.replace(b"5283790", b"1"), START, WINDOW]]:
            with self.assertRaises(ValueError):
                summary(iter(data))

    def test_no_duplicate_totals_or_identifiers(self):
        result = summary(iter([HEADER, START, WINDOW, TOTAL]))
        self.assertEqual(len(result["intervals"]), 1)
        self.assertEqual(len(result["totals"]), 1)
        self.assertEqual(result["intervals"][0]["mesa_deserialisations"], 1)
        self.assertEqual(result["compiled_metal_reuse"], "unverified")
        self.assertEqual(result["cross_launch_reuse"], "unverified")
        self.assertNotIn("private", json.dumps(result))
