"""Private synthetic probes. Called in a clean child process by check_compatibility."""
# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import sys
import runpy
import unittest

HERE = Path(__file__).resolve().parent
COMPAT = HERE.parent / "compat"
CONDITIONS = dict(mac="Simulated Mac", processor="Apple M3", os="Simulated OS", settings="default", game_build="1")
STAGES = ("install", "launch", "gameplay", "exit", "relaunch")
VERSIONS = ("0.0.1", "0.0.2")  # Fixture roles, never product releases.
LIFECYCLES = {"standard-lifecycle": None, **{"failed-" + s: s for s in STAGES},
              "interrupted-session": "interrupted", "prior-launch-failure": "launch"}
DIAGNOSTICS = {
    "entitlement": "No subscription",
    "wine-runtime": "wine: could not load kernel32",
    "translation": "FEXCore: unsupported opcode",
    "device": "VK_ERROR_DEVICE_LOST",
    "dependency": "vcruntime140.dll missing",
    "external": "EA app: authentication failed",
    "conflicting": "FEX: fatal\nmissing depot",
    "graphics-retry": "DXMT: device creation failed\nRetry succeeded. Rendering normally.",
    "launcher-retry": "EA app: login failed\nEA app: login succeeded",
    "optional-gl": "Optional plugin requires OpenGL 4.5",
}
# Explicit method names prevent an empty discovery run from reporting success.
SUITES = {
    "runtime-recommendations": ("test_recommendations", "Recommendations", (
        "streak", "stages_and_conflicts", "preserve_choices", "old_projection", "recovered_or_optional")),
    "player-summary": ("test_summary", "Summary", (
        "absent_and_synthetic", "lifecycle_and_conflicts", "regression_and_repeats",
        "mismatches_and_downgrade", "fingerprint_and_blocked", "corrupt_store", "large_library")),
    "fake-launcher": ("test_steamplay", "RunScriptLog", ("classify_early_launcher_failures",)),
    "storage": ("test_profiles", "Profiles", (
        "duplicate_and_conflict", "concurrent_writers", "rollback_and_upgrade", "corruption_and_future_schema",
        "invalid_associations", "build_history_and_separate_sources", "profile_restart_and_privacy",
        "sqlite_unavailable", "storage_is_optional")),
    "intelligence": ("test_intelligence", "Intelligence", (
        "distinct_games_and_compatible_conditions", "order_does_not_reward_noisy_titles", "confidence")),
    "comparison": ("test_regressions", "Compare", (
        "matrix", "no_cross_condition_matches", "confidence_duplicates_and_mixed", "components_and_changed_failures",
        "distinct_scenarios_and_games", "groups_and_controls", "incomplete_evidence", "ranking")),
    "fingerprinting": ("test_fingerprint", "Fingerprint", (
        "graphics_and_dependencies", "cpu_minimum_only", "machine_and_managed", "engine_markers_and_renderer",
        "links_and_non_regular_files", "invalid_input")),
}
REGISTRY = set(LIFECYCLES) | set(DIAGNOSTICS) | set(SUITES)


class ProbeResult(unittest.TestResult):
    """Distinguish failing methods and subcases without exposing their inputs."""
    def __init__(self):
        super().__init__()
        self.failures_by_case = []
        self.ordinal = 0

    def startTest(self, test):
        self.ordinal = 0
        super().startTest(test)

    def addFailure(self, test, err):
        self.failures_by_case.append(test._testMethodName)
        super().addFailure(test, err)

    def addSubTest(self, test, subtest, err):
        self.ordinal += 1
        if err:
            self.failures_by_case.append("%s:%d" % (test._testMethodName, self.ordinal))
        super().addSubTest(test, subtest, err)


def suite(name):
    module, cls, methods = SUITES[name]
    case = runpy.run_path(str(HERE / (module + ".py")))[cls]
    if name == "fake-launcher":
        class GuardedLauncher(case):
            def start(self, *args, **kwargs):
                home = Path(self.dir, "home")
                if any(home.iterdir()):
                    raise ValueError("unexpected initial settings")
                outcome = super().start(*args, **kwargs)
                if any(home.iterdir()):
                    raise ValueError("launcher settings changed")
                return outcome

        case = GuardedLauncher
    result = ProbeResult()
    for method in methods:
        case("test_" + method).run(result)
    if (result.testsRun != len(methods) or result.errors or result.skipped or result.expectedFailures
            or result.unexpectedSuccesses or (name == "storage" and result.failures)):
        raise ValueError("fixture execution or integrity failure")
    if len(result.failures) != len(result.failures_by_case):
        raise ValueError("unidentified failure")
    return result.failures_by_case or "pass"


def lifecycle(name, app, expected, checker):
    # Execute the candidate's five-stage adapter independently of the baseline.
    walk = runpy.run_path(str(HERE / "compatibility_walkthrough.py"))["walkthrough"]
    fault = LIFECYCLES[name]
    actual = walk(None if fault == "interrupted" or name == "prior-launch-failure" else fault)["steps"]
    if fault == "interrupted":
        actual = actual[:2]
    baseline = []
    for stage in STAGES:
        if expected[stage] != "untested":
            baseline.append(dict(stage=stage, status=expected[stage], observed="Fixture expectation",
                                 tester_confirmed=True))
    store = runpy.run_path(str(COMPAT / "profiles.py"))
    path = Path("compatibility.sqlite3")
    with store["database"](path, write=True) as db:
        for i, steps in enumerate((baseline, actual)):
            observation = dict(schema_version=1, source="synthetic", session_id="%032x" % (i + 1),
                               observed_at="2025-01-01T00:00:00Z", scenario=name, game=app, **CONDITIONS,
                               protium=VERSIONS[i], steps=steps)
            if store["insert"](db, store["project"](observation, checker)) != "stored":
                raise ValueError("missing evidence")
    before = path.read_bytes()
    if store["command"](["validate"], ".", checker)["sessions"] != 2:
        raise ValueError("invalid sessions")
    insights = store["command"](["intelligence", "--synthetic", "--json"], ".", checker)
    report = store["command"](["compare", "--baseline", VERSIONS[0], "--candidate", VERSIONS[1],
                               "--synthetic", "--json"], ".", checker)
    raw = {s: "untested" for s in STAGES}
    raw.update({step["stage"]: step["status"] for step in actual})
    if (before != path.read_bytes() or report["source"] != "synthetic" or insights["source"] != "synthetic"
            or insights["summary"]["games_analyzed"] != 1 or insights["candidates"]
            or [r["stage"] for r in report["comparisons"]] != list(STAGES)):
        raise ValueError("invalid analysis")
    statuses = {r["stage"]: r["candidate"]["status"] for r in report["comparisons"]}
    if statuses != raw:
        raise ValueError("projection changed")
    # Independently verify PR D's decisions, including the deliberately injected negative controls.
    pairs = {("pass", "pass"): "maintained", ("fail", "fail"): "existing_failure",
             ("pass", "fail"): "regression", ("fail", "pass"): "improvement",
             ("untested", "pass"): "newly_verified", ("untested", "fail"): "new_failure"}
    for item in report["comparisons"]:
        stage = item["stage"]
        if item["baseline"]["status"] != expected[stage]:
            raise ValueError("baseline projection changed")
        if item["classification"] != pairs.get((expected[stage], statuses[stage]), "verification_gap"):
            return {"observed": statuses, "stage": stage, "verdict": item["classification"]}
    return statuses


def probe(name, spec):
    if name in SUITES:
        return suite(name)
    checker = runpy.run_path(str(COMPAT / "check.py"))
    if name in DIAGNOSTICS:
        labels = checker["signals"](DIAGNOSTICS[name])
        if name == "optional-gl" and labels:
            return "mismatch"
        return checker["classify_labels"](labels)
    return lifecycle(name, spec["app_id"], spec["expected"], checker)


if __name__ == "__main__":
    print(json.dumps(probe(sys.argv[1], json.load(sys.stdin))))
