#!/usr/bin/env python3
"""Local and CI compatibility check. No live Steam, release or profile operations."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASELINE = HERE / "compatibility-baseline.json"
WORKER = HERE / "compatibility_fixtures.py"
try:
    FIX = runpy.run_path(str(WORKER))
except (Exception, SystemExit):
    FIX = None
LABELS = {"Unknown", "Graphics", "Dependencies", "Steam", "Wine", "FEX", "External launcher"}
STAGES = ("install", "launch", "gameplay", "exit", "relaunch")


def require(ok):
    if not ok:
        raise ValueError("invalid compatibility evidence")


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def baseline(raw):
    require(FIX and FIX.get("STAGES") == STAGES)
    data = json.loads(raw, object_pairs_hook=unique)
    require(set(data) == {"schema_version", "fixture_version", "source", "conditions", "fixtures"})
    for key in ("schema_version", "fixture_version"):
        require(type(data[key]) is int and data[key] == 1)
    require(data["source"] == "synthetic" and data["conditions"] == FIX["CONDITIONS"])
    specs = data["fixtures"]
    require(isinstance(specs, dict) and set(specs) == FIX["REGISTRY"] and len(specs) == 23)
    require(all(re.fullmatch("[a-z-]+", name) for name in specs))
    ids = set()
    for name, spec in specs.items():
        expected = spec["expected"]
        if name in FIX["LIFECYCLES"]:
            require(set(spec) == {"expected", "app_id"} and re.fullmatch("[1-9][0-9]{0,9}", spec["app_id"]))
            require(spec["app_id"] not in ids)
            ids.add(spec["app_id"])
            require(set(expected) == set(STAGES))
            # A negative control must still test its designated failure.
            fault = FIX["LIFECYCLES"][name]
            stop = 2 if fault == "interrupted" else STAGES.index(fault) if fault else len(STAGES)
            for index, stage in enumerate(STAGES):
                require(expected[stage] == ("pass" if index < stop else "fail" if stage == fault else "untested"))
        elif name == "fingerprinting":
            require(spec == {"expected": "pass", "enforcement": "when-present"})
        else:
            require(set(spec) == {"expected"})
            require(expected in LABELS if name in FIX["DIAGNOSTICS"] else expected == "pass")
    return specs


def revision():
    try:
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True,
                                      stderr=subprocess.DEVNULL).strip()
        if re.fullmatch("[a-f0-9]{40}", sha):
            return sha
    except (OSError, subprocess.CalledProcessError):
        pass
    return "unavailable"


def attempt(name, spec):
    # New interpreter, temporary root and explicit environment for every attempt.
    with tempfile.TemporaryDirectory(prefix="compat-") as folder:
        root = Path(folder)
        env = dict(HOME=folder, TMPDIR=folder, BUILD_ROOT=str(root / "build"),
                   STEAM_ROOT=str(root / "steam"), STEAMPLAY_HOME=str(root / "state"),
                   PATH="/usr/bin:/bin:/usr/sbin:/sbin", STEAMPLAY_FAKE_STEAM="1",
                   PROTIUM_NO_UPDATE_CHECK="1", STEAMPLAY_NO_SYSTEM_LOG="1")
        state = root / "state"
        state.mkdir()
        for file in ("settings.json", "game-settings.json", "choices.json", "results.jsonl"):
            (state / file).write_text("{}\n")

        def snapshot():
            return {p.name: (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes()) for p in state.iterdir()}

        before = snapshot()
        child = subprocess.run([sys.executable, "-IB", str(WORKER), name], input=json.dumps(spec),
                               cwd=root, env=env, text=True, capture_output=True, timeout=90)
        require(before == snapshot() and child.returncode == 0)
        result = json.loads(child.stdout, object_pairs_hook=unique)
        if name in FIX["LIFECYCLES"]:
            require(isinstance(result, dict))
            observed = result
            if "verdict" in result:
                require(set(result) == {"observed", "stage", "verdict"} and result["stage"] in STAGES)
                require(result["verdict"] in ("maintained", "existing_failure", "improvement", "regression",
                                              "newly_verified", "new_failure", "unblocked", "still_blocked",
                                              "verification_gap", "inconclusive"))
                observed = result["observed"]
            require(isinstance(observed, dict) and set(observed) == set(STAGES))
            stopped = False
            for stage in STAGES:
                status = observed[stage]
                if stopped or (name == "interrupted-session" and spec["expected"][stage] == "untested"):
                    require(status == "untested")
                else:
                    require(status in ("pass", "fail"))
                    stopped = status == "fail"
        elif name in FIX["DIAGNOSTICS"]:
            require(result in LABELS or (name == "optional-gl" and result == "mismatch"))
        elif result != "pass":
            require(isinstance(result, list) and result)
            methods = {"test_" + method for method in FIX["SUITES"][name][2]}
            for failure in result:
                require(re.fullmatch(r"test_[a-z0-9_]+(:[1-9][0-9]*)?", failure))
                require(failure.split(":")[0] in methods)
        return result


def check(name, spec):
    expected = spec["expected"]
    item = dict(fixture_id=name, expected=expected, attempts=[], status="error")
    try:
        if name == "fingerprinting":
            code = (HERE.parent / "compat/fingerprint.py").exists()
            tests = (HERE / "test_fingerprint.py").exists()
            require(code == tests)
            if not code:
                item["status"] = "unavailable"
                return item
        first = attempt(name, spec)
        item["attempts"].append(first)
        if first == expected:
            item["status"] = "pass"
        elif name == "prior-launch-failure" and first == dict.fromkeys(STAGES, "pass"):
            item["status"] = "improvement"
        else:
            second = attempt(name, spec)
            item["attempts"].append(second)
            item["status"] = "regression" if second == first else "inconsistent"
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        pass  # Never copy child output, exception text or paths into a CI report.
    return item


def evaluate(options):
    report = dict(schema_version=1, revision=revision(), source="synthetic", baseline_version=1,
                  summary={}, fixtures=[], regressions=[], improvements=[], warnings=[],
                  coverage={}, integrity="failed", decision="fail")
    code = 2
    try:
        raw = BASELINE.read_bytes()
        specs = baseline(raw)
        names = [options.fixture] if options.fixture else sorted(specs)
        require(all(name in specs for name in names))
        report["coverage"] = dict(registered=len(specs), selected=len(names), executed=0)
        if not options.validate_baseline:
            for name in names:
                item = check(name, specs[name])
                report["fixtures"].append(item)
                if item["status"] == "regression":
                    report["regressions"].append(name)
                elif item["status"] == "improvement":
                    report["improvements"].append(name)
                elif item["status"] in ("inconsistent", "unavailable"):
                    report["warnings"].append(name)
                if item["status"] != "unavailable":
                    report["coverage"]["executed"] += 1
                require(item["status"] != "error")
        require(BASELINE.read_bytes() == raw)
        if not options.validate_baseline:
            require(len(report["fixtures"]) == len(names))
        report["integrity"] = "passed"
        code = int(bool(report["regressions"]))
        report["decision"] = "fail" if code else "warning" if report["warnings"] else "pass"
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        pass
    report["summary"] = dict(passed=sum(i["status"] in ("pass", "improvement") for i in report["fixtures"]),
                             failed=sum(i["status"] in ("regression", "error") for i in report["fixtures"]),
                             warnings=len(report["warnings"]))
    report["exit_code"] = code
    return report


def render(report):
    lines = ["Protium compatibility checks (synthetic only)", "Revision: " + report["revision"],
             "Baseline version: %d" % report["baseline_version"], "Coverage: " + json.dumps(report["coverage"]),
             "Results: " + json.dumps(report["summary"])]
    for item in report["fixtures"]:
        lines.append("%s: %s" % (item["fixture_id"], item["status"]))
        if item["status"] not in ("pass", "improvement"):
            lines.append("Expected %s. Attempts: %s." % (item["expected"], item["attempts"]))
            lines.append("Investigate with --fixture " + item["fixture_id"])
    if report["integrity"] != "passed":
        lines.append("Check baseline, fixture execution, isolated settings and evidence integrity.")
    lines.append("CI decision: " + report["decision"])
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--json", action="store_true")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--fixture")
    group.add_argument("--validate-baseline", action="store_true")
    args = parser.parse_args()
    result = evaluate(args)
    print(json.dumps(result, indent=2, sort_keys=True) if args.json else render(result))
    sys.exit(result["exit_code"])
