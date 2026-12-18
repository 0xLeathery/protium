"""Black-box fault injection in disposable copies of the synthetic CI check."""
# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


class CompatibilityCI(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.tests = self.root / "tests"
        self.tests.mkdir()
        self.compat = self.root / "compat"
        self.compat.mkdir()
        for source in (HERE.parent / "compat").glob("*.py"):
            if source.name != "fingerprint.py":
                shutil.copy(source, self.compat)
        for name in ("compatibility-baseline.json", "compatibility_walkthrough.py",
                     "compatibility_fixtures.py", "check_compatibility.py"):
            shutil.copy(HERE / name, self.tests)
        self.baseline = self.tests / "compatibility-baseline.json"
        self.worker = self.tests / "compatibility_fixtures.py"
        self.walk = self.tests / "compatibility_walkthrough.py"

    def check(self, code, fixture=None):
        args = ["--fixture", fixture] if fixture else ["--validate-baseline"]
        result = subprocess.run([sys.executable, "-IB", "check_compatibility.py", "--json", *args],
                                cwd=self.tests, text=True, capture_output=True, timeout=60,
                                env=dict(HOME=str(self.root), TMPDIR=str(self.root), PATH="/usr/bin:/bin",
                                         STEAMPLAY_HOME="private-sentinel"))
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertNotIn(str(self.root), result.stdout)
        self.assertNotIn("private-sentinel", result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(report["exit_code"], code)
        self.assertEqual(report["integrity"], "failed" if code == 2 else "passed")
        return report

    def test_baseline_rejects_bad_or_missing_data(self):
        self.check(0)
        raw = self.baseline.read_text()
        data = json.loads(raw)
        for value in ("{", raw.replace('"schema_version": 1', '"schema_version": 1, "schema_version": 1'),
                      json.dumps(dict(data, fixtures=list(data["fixtures"]))),
                      json.dumps(dict(data, source="real")), json.dumps(dict(data, schema_version=True)),
                      json.dumps(dict(data, fixtures={})), raw.replace('"launch": "pass"', '"launch": "fail"')):
            self.baseline.write_text(value)
            self.check(2)
        self.baseline.write_text(raw)
        self.worker.unlink()
        self.check(2)
        self.baseline.unlink()
        self.check(2)

    def test_all_five_regressions_replay(self):
        source = self.walk.read_text()
        for stage in ("install", "launch", "gameplay", "exit", "relaunch"):
            with self.subTest(stage=stage):
                self.walk.write_text(source.replace("if stage == failed_stage:", 'if stage == "%s":' % stage))
                report = self.check(1, "standard-lifecycle")
                self.assertEqual(report["regressions"], ["standard-lifecycle"])
                first, retry = report["fixtures"][0]["attempts"]
                self.assertEqual(first, retry)
                self.assertEqual(first[stage], "fail")

    def test_incomplete_and_malformed_observations(self):
        source = self.walk.read_text()
        for status in ("blocked", "untested"):
            self.walk.write_text(source.replace('ok = ok and save.read_text() == "checkpoint"',
                                                'return dict(status="%s", observed="Unavailable")' % status))
            self.check(2, "standard-lifecycle")
        self.worker.write_text(self.worker.read_text().replace("return statuses", 'return "pass"'))
        self.walk.write_text(source)
        self.check(2, "standard-lifecycle")

    def test_comparison_and_storage_corruption(self):
        path = self.compat / "regressions.py"
        source = path.read_text()
        path.write_text(source.replace('("pass", "pass"): "maintained"', '("pass", "pass"): "verification_gap"'))
        item = self.check(1, "standard-lifecycle")["fixtures"][0]
        first, retry = item["attempts"]
        self.assertEqual(first, retry)
        self.assertEqual(first["stage"], "install")
        self.assertEqual(first["verdict"], "verification_gap")
        path.write_text(source)
        self.worker.write_text(self.worker.read_text().replace("before = path.read_bytes()",
                               'before = path.read_bytes()\n    path.write_bytes(b"private-sentinel")'))
        self.check(2, "standard-lifecycle")

    def test_uncertain_and_improved(self):
        self.assertEqual(self.check(0, "prior-launch-failure")["improvements"], ["prior-launch-failure"])
        self.assertEqual(self.check(0, "fingerprinting")["warnings"], ["fingerprinting"])
        (self.compat / "fingerprint.py").touch()
        self.check(2, "fingerprinting")
        self.worker.write_text(self.worker.read_text().replace('return checker["classify_labels"](labels)',
                               'flag = HERE / "retry"\n        if flag.exists(): return "Steam"\n'
                               '        flag.touch()\n        return "Wine"'))
        report = self.check(0, "entitlement")
        self.assertEqual(report["warnings"], ["entitlement"])
        self.assertEqual(report["fixtures"][0]["status"], "inconsistent")

    def test_subcase_identity(self):
        (self.tests / "test_intelligence.py").write_text("""
import unittest
from pathlib import Path

class Intelligence(unittest.TestCase):
    def test_distinct_games_and_compatible_conditions(self):
        flag = Path(__file__).with_name("retry")
        for i in range(2):
            with self.subTest(i=i):
                self.assertNotEqual(i, int(flag.exists()), "private-sentinel")
        flag.touch()

    def test_order_does_not_reward_noisy_titles(self):
        pass

    def test_confidence(self):
        pass
""")
        self.assertEqual(self.check(0, "intelligence")["warnings"], ["intelligence"])
        self.check(1, "intelligence")

    def test_diagnostic_and_settings(self):
        source = self.worker.read_text()
        self.worker.write_text(source.replace('labels = checker["signals"](DIAGNOSTICS[name])',
                                               'labels = ["Graphics"]'))
        self.check(1, "optional-gl")
        self.worker.write_text(source.replace('return checker["classify_labels"](labels)',
                                               'Path("state/settings.json").write_text("private-sentinel")\n'
                                               '        return "Steam"'))
        self.check(2, "entitlement")

    def test_launcher_settings_are_guarded(self):
        (self.tests / "test_steamplay.py").write_text("""
from pathlib import Path
import unittest

class RunScriptLog(unittest.TestCase):
    def start(self):
        Path(self.dir, "home", "env.123").write_text("private-sentinel")

    def test_classify_early_launcher_failures(self):
        self.dir = Path.cwd()
        (self.dir / "home").mkdir()
        self.start()
""")
        self.check(2, "fake-launcher")
