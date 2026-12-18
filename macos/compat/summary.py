"""Bounded, player-facing projection of imported observations for one game."""
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import runpy

compare = runpy.run_path(str(Path(__file__).with_name("regressions.py")))
intel = compare["intel"]


def release(version):
    numbers, _, suffix = version.partition("-")
    parts = list(map(int, numbers.split(".")))
    kind, _, number = suffix.partition(".")
    return (*parts, *([0] * (4 - len(parts))), ("beta", "rc", "").index(kind), int(number or 0))


def fingerprint(data):
    if not data:
        return None
    result = {key: sorted({item["value"] for item in data[key] if item["confidence"] != "unknown"})
              for key in ("engines", "graphics", "dependencies")}
    cpu = data["cpu"]
    result["architecture"] = cpu["architecture"]["value"]
    result["requirements"] = sorted(key for key, item in cpu["requirements"].items()
                                    if item["value"] == "required")
    return result


def comparison(history, latest, stage, stages):
    # Only the most recently tested different version may be the predecessor.
    version = latest["protium_version"]
    previous = next((r for r in history if r["protium_version"] != version), None)
    if (not previous or previous["observed_at"] >= latest["observed_at"]
            or release(previous["protium_version"]) >= release(version)
            or compare["context"](previous) != compare["context"](latest)):
        return None
    baseline = previous["protium_version"]
    opts = compare["options"](["--baseline", baseline, "--candidate", version])
    matched = [r for r in history if compare["context"](r) == compare["context"](latest)]
    report = compare["analyze"](matched, opts, stages)
    for item in report["comparisons"]:
        if item["stage"] == stage and item["classification"] in ("regression", "existing_failure"):
            return dict(version=baseline, stage=stage, previous=item["baseline"]["status"],
                        classification=item["classification"], confidence=item["confidence"])
    return None


def summary(app, history, rows, checker, current=None):
    report = observation_summary(app, history, rows, checker)
    try:
        rules = runpy.run_path(str(Path(__file__).with_name("recommendations.py")))
        suggestion, reason = rules["evaluate"](report, history, current)
    except (ImportError, OSError, ValueError, KeyError, TypeError, RecursionError, SyntaxError):
        # Optional advice must never prevent reviewing an existing observation.
        suggestion, reason = None, "recommendation_unavailable"
    return dict(report, recommendation=suggestion, suppression_reason=reason)


def observation_summary(app, history, rows, checker):
    stages = tuple(checker["STAGES"])
    result = dict(schema_version=1, app_id=app, source="observed", status="Untested",
                  lifecycle=dict.fromkeys(stages, "untested"), last_test=None, fingerprint=None,
                  failure=None, comparison=None, similar_games=0, consecutive_failures=0,
                  guidance="No observed test has been imported for this game.")
    if not history:
        return result
    latest = history[0]
    if any(v.startswith("Simulated") for v in latest["environment"].values()):
        result.update(status="Inconclusive", guidance="The test environment was simulated.")
        return result
    version = latest["protium_version"]
    life = latest["lifecycle"]
    result.update(last_test={key: latest[key] for key in ("game_build", "protium_version",
                  "observed_at", "verification")}, lifecycle=life, fingerprint=fingerprint(latest["fingerprint"]),
                  status="Inconclusive", guidance="Repeat the incomplete test under the same conditions.")
    same = [r for r in history if r["protium_version"] == version
            and compare["context"](r) == compare["context"](latest) and r["runtime"] == latest["runtime"]]
    if any(len({r["lifecycle"][stage] for r in same} - {"untested"}) > 1 for stage in stages):
        result["guidance"] = "Results conflict on this version. Repeat the test before drawing a conclusion."
        return result
    if "blocked" in life.values():
        result["guidance"] = "Check the missing prerequisite and repeat the blocked step."
        return result
    failure = latest["failure"]
    if not failure:
        if all(s == "pass" for s in life.values()):
            result.update(status="Verified playable", guidance="All five steps passed in this test.")
        elif life["launch"] == "pass":
            result.update(status="Launches", guidance="Complete the remaining steps to verify playability.")
        return result

    stage = failure["stage"]
    if latest["diagnostics"].get(stage, {}).get("end") == "hang":
        result["guidance"] = "A long wait alone cannot confirm a hang. Check whether the game responds."
        return result
    category = failure["category"]
    advice = checker["RULES"].get(category, (None, "Review the first failure before changing settings."))[1]
    result.update(status="Needs attention", guidance=advice,
                  failure=dict(stage=stage, category=category, confidence=failure["confidence"]))
    prior = comparison(history, latest, stage, stages)
    result["comparison"] = prior
    if prior and prior["classification"] == "regression":
        result["status"] = "Possible regression"

    signature = intel["signature"](latest)
    if signature and latest["configuration"]["baseline"] == "default" and "unknown" not in latest["environment"].values():
        for row in history:
            if compare["context"](row) != compare["context"](latest) or intel["signature"](row) != signature:
                break
            result["consecutive_failures"] += 1
        # A newer test on another version supersedes a peer's old failure.
        patterns = intel["analyze"](rows, app=app, version=version)["candidates"]
        if patterns:
            result["similar_games"] = len(patterns[0]["affected_games"]) - 1
    return result
