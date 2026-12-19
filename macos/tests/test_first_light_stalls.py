from pathlib import Path
import runpy
import unittest

analyse = runpy.run_path(str(Path(__file__).with_name("first_light_stalls.py")))["analyse"]
HEADER = [b":: 2026-12-19 12:00:00: Protium 0.7.4, app 5283790, private",
          b":: app 5283790: private"]


class Stalls(unittest.TestCase):
    def test_union_and_clipping(self):
        data = analyse(iter(HEADER + [b"G7 shown 200000", b"G7 shown 100000",
                       b"G7 shown 200000", b"G7 shown 500000",
                       b"G7 pipeline R 300000 200000", b"G7 pipeline C 320000 100000",
                       b"G7 pipeline C 600000 150000"]))
        self.assertEqual(data["gaps"], [dict(end_us=400000, gap_us=300000,
                                             pipeline_overlap_us=170000)])
        self.assertNotIn("private", str(data))

    def test_missing_coverage(self):
        self.assertIsNone(analyse(iter(HEADER + [b"G7 pipeline R 3000 1000"]))["gaps"])
        rows = HEADER + [b"G7 shown 3000", b"G7 shown 103001"]
        self.assertIsNone(analyse(iter(rows))["gaps"][0]["pipeline_overlap_us"])
        self.assertEqual(analyse(iter(rows + [b"G7 pipeline C 2000 1000"]))["gaps"][0]["pipeline_overlap_us"], 0)

    def test_reject_mixed_and_corrupt(self):
        for lines in (HEADER, HEADER + HEADER, HEADER + [b"G7 pipeline R 4 5"],
                      HEADER + [b"G7 shown 40", b":: app 123: private"],
                      [HEADER[0], b"G7 shown 1", HEADER[1]]):
            with self.assertRaises(ValueError):
                analyse(iter(lines))
