from pathlib import Path
import runpy
import unittest

analyse = runpy.run_path(str(Path(__file__).with_name("first_light_libraries.py")))["analyse"]
HEADER = [b":: 2026-12-19 12:00:00: Protium 0.7.4, app 5283790, private",
          b":: app 5283790: private"]
SLOW = (b"G8time repeat=0 us=1000023 ok=1 bytes=1024 samples=8 sparse=1 levels=1 "
        b"mode3=1 mip16=1 minops=1 maxops=1")


class LibraryProfile(unittest.TestCase):
    def test_rank_and_separate_totals(self):
        result = analyse(iter(HEADER + [SLOW, b"G3pipe render us=42 ok=0",
            b"G8time repeat=-1 us=20 ok=0", b"G8 wait R 3000 1400",
            b"G8time repeat=1 us=7 ok=1", b"G3pipe compute us=55 ok=1",
            SLOW.replace(b"1000023", b"2000000").replace(b"mode3=1", b"mode3=0")]))
        self.assertEqual(result["libraries"]["first"]["summed_us"], 3000023)
        self.assertEqual(result["libraries"]["repeat"]["calls"], 1)
        self.assertEqual(result["libraries"]["unknown"]["calls"], 1)
        self.assertEqual(result["library_failures"], 1)
        self.assertEqual(result["pipelines"]["render"]["summed_us"], 42)
        self.assertEqual(result["pipeline_failures"], 1)
        self.assertEqual(result["queue_waits_at_least_1ms"]["longest_us"], 1400)
        self.assertEqual(result["slowest_first"][0]["us"], 2000000)
        self.assertEqual(result["slow_measured"], 2)
        self.assertEqual(result["slow_matching_pattern"], 1)
        self.assertEqual(result["matching_summed_us"], 1000023)
        self.assertNotIn("private", str(result))

    def test_missing_is_unknown(self):
        result = analyse(iter(HEADER + [b"G8time repeat=0 us=2000000 ok=1"]))
        self.assertIsNone(result["slowest_first"][0]["features"])
        for key in ("slow_matching_pattern", "matching_summed_us", "pipeline_failures",
                    "queue_waits_at_least_1ms"):
            self.assertIsNone(result[key])
        self.assertIsNone(result["pipelines"]["render"])

    def test_reject_mixed_and_damaged(self):
        for lines in (HEADER, HEADER + HEADER, [HEADER[0], SLOW, HEADER[1]],
                      HEADER + [SLOW, b":: app 1: private"], HEADER + [SLOW[:-1]],
                      HEADER + [SLOW, b"G8 wait R 2000 3000"], HEADER + [SLOW, b"G3pipe secret"]):
            with self.assertRaises(ValueError):
                analyse(iter(lines))
