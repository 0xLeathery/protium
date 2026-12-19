import json
from pathlib import Path
import subprocess
import sys
import unittest


TOOL = Path(__file__).with_name("comparison_matrix.py")
SAMPLE = dict(app=1, game_build=123, protium="0.7.3", runtime="stack-1",
              graphics_path="d3d12-vkd3d-metal", mac="Mac16,1", chip="M4",
              memory_gb=16, os="26A1", display="internal-60Hz", resolution="1920x1080",
              settings="quality-1", phase="gameplay", scene="route-1", cache="repeat",
              timing_method="external-1", session="a", source="observed", mode="normal",
              monitoring="on", overrides=False, visible_output=True, controls_verified=True,
              outcome="completed", seconds=120)


class Matrix(unittest.TestCase):
    def check_rows(self, rows, *args):
        return json.loads(subprocess.check_output(
            [sys.executable, "-IB", str(TOOL), *args], input=json.dumps(rows), text=True))

    def test_conditions(self):
        pair = [SAMPLE, dict(SAMPLE, session="b")]
        self.assertEqual(self.check_rows(pair)["result"], "matched_conditions")
        self.assertEqual(self.check_rows(pair, "--experiment", "overhead")["result"], "unmatched")
        pair[1]["monitoring"] = "off"
        self.assertEqual(self.check_rows(pair)["result"], "unmatched")
        self.assertEqual(self.check_rows(pair, "--experiment", "overhead")["result"], "matched_conditions")
        self.assertIn("duplicate_session", self.check_rows([SAMPLE, SAMPLE])["differences"])
        self.assertIn("missing_peer", self.check_rows([SAMPLE])["differences"])

    def test_dimensions(self):
        for key, value in dict(app=2, game_build=124, protium="0.7.4", runtime="other",
                               graphics_path="vulkan", mac="Mac16,2", chip="M3", memory_gb=32,
                               os="26A2", display="external", resolution="1280x720", settings="low",
                               phase="menu", scene="route-2", cache="first", timing_method="other").items():
            with self.subTest(key=key):
                result = self.check_rows([SAMPLE, dict(SAMPLE, session="b", **{key: value})])
                self.assertEqual(result["differences"], [key])
                self.assertEqual(result["result"], "trend_only" if key == "scene" else "unmatched")

    def test_no_false_matches(self):
        for key, value in dict(source="synthetic", mode="debug", overrides=True, outcome="failed",
                               seconds=89, controls_verified=False, visible_output=False).items():
            row = dict(SAMPLE, **{key: value})
            self.assertEqual(self.check_rows([row, dict(row, session="b")])["result"], "excluded")
        for key, value in dict(scene="unknown", game_build=True, controls_verified=1,
                               cache=None, resolution="auto", settings="private/path").items():
            row = dict(SAMPLE, **{key: value})
            self.assertIn(key, self.check_rows([row])["checks"][0]["missing_or_invalid"])

    def test_passive_cannot_prove_gameplay(self):
        run = dict(protium="0.7.3", session_seconds=100, logging="standard", custom_env=False,
                   preflight=False, recorded_end="ended", frames={"api": "dxgi"}, note="secret")
        result = self.check_rows(dict(app=1, runs=[run, run]), "--passive")
        self.assertEqual(result["result"], "incomplete")
        self.assertNotIn("secret", str(result))
        self.assertIsNone(result["template"][0]["graphics_path"])
        run.update(preflight=True, logging="detailed", custom_env=True)
        self.assertEqual(self.check_rows(dict(app=1, runs=[run]), "--passive")["result"], "excluded")
