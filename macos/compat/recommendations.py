"""Read-only suggestions for the Games summary. No launch or settings operations."""
# SPDX-License-Identifier: GPL-3.0-or-later

RULE_ID = "graphics.modern_opengl.v1"
REQUIRED = {"Graphics", "modern-gl"}


def matching_failure(row, first, stage):
    failure = row["failure"]
    diag = row["diagnostics"].get(stage)
    if not failure or not diag or diag["end"] not in ("abort", "crash"):
        return False
    if any(row[key] != first[key] for key in (
            "app_id", "game_build", "protium_version", "environment", "runtime", "scenario_id", "configuration")):
        return False
    return (row["source"] == "observed" and row["lifecycle"][stage] == "fail"
            and failure["stage"] == stage and failure["category"] == "Graphics"
            and set(failure["signals"]) == REQUIRED and set(diag["signals"]) == REQUIRED
            and diag["end"] == first["diagnostics"][stage]["end"]
            and all(d.get("empty_env") is True and set(d["signals"]) <= REQUIRED
                    for d in row["diagnostics"].values()))


def evaluate(report, history, current):
    if not history or report["status"] not in ("Needs attention", "Possible regression"):
        return None, "no_eligible_failure"
    first = history[0]
    stage = report["failure"]["stage"]
    if stage not in ("launch", "gameplay", "relaunch") or first["app_id"] != report["app_id"]:
        return None, "unsupported_failure"
    if (first["configuration"]["baseline"] != "default" or not first["runtime"]
            or any(v == "unknown" or v.startswith("Simulated") for v in first["environment"].values())):
        return None, "unverified_baseline"

    sessions, launches = set(), set()
    for row in history:
        if not matching_failure(row, first, stage):
            break
        identity = row["diagnostics"][stage]["identity"]
        if row["session_id"] in sessions or identity in launches:
            return None, "duplicate_evidence"
        sessions.add(row["session_id"])
        launches.add(identity)
    if len(sessions) < 2:
        return None, "insufficient_matching_evidence"

    # Only inspect the selected installation after the historical evidence qualifies.
    if current is None:
        return None, "current_state_unavailable"
    reason = current(int(first["app_id"]), first["game_build"], first["protium_version"])
    if reason:
        return None, reason
    return dict(rule_id=RULE_ID, confidence="medium", setting="opengl", current="default",
                suggested="new", matching_failures=len(sessions), execution="recommendation_only",
                reason="Consecutive failures reported a newer OpenGL requirement.",
                undo="Turn off newer OpenGL for this game."), None
