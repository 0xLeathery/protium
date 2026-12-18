"""Offline compatibility reports. Inputs contain observations, never commands."""
# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import contextmanager
import json
import os
import re
import stat

STAGES = {
    "install": "Steam shows the intended build installed",
    "launch": "Game reaches an interactive screen",
    "gameplay": "Tester confirms controls and rendering in the chosen scene",
    "exit": "Normal exit returns Steam to idle",
    "relaunch": "Second launch returns to the playable scene",
}
RULES = {
    "Steam": (r"no subscription|missing depot|install button disabled", "Check entitlement and the selected build."),
    "Wine": (r"wine: could not load kernel32|wineserver: version mismatch|wine: version mismatch", "Check the Wine runtime version."),
    "FEX": (r"FEX(?:Core)?: (?:fatal|unsupported opcode)", "Compare the translator version and CPU settings."),
    "Graphics": (r"DXMT: device creation failed|VK_ERROR_DEVICE_LOST|requires OpenGL [34]\.[0-9]", "Check the renderer and compare default settings."),
    "Dependencies": (r"(?:vcruntime140(?:_1)?|msvcp140)\.dll (?:missing|not found)|err:module:import_dll Library [\w.-]+\.dll .{0,240}not found|\.NET runtime missing", "Verify the required runtime and version."),
    "External launcher": (r"(?:EA app|Ubisoft Connect|Rockstar Launcher): (?:login failed|authentication failed)", "Check the launcher sign-in separately."),
}
FIELDS = ("game", "game_build", "protium", "mac", "os", "scenario", "settings")


def require(value):
    if not value:
        raise ValueError("Invalid compatibility record")


GL = re.compile(r"\brequires OpenGL (?:3\.[0-3]|4\.[0-6])(?![\w.])", re.I)


def signals(text):
    """Reduce each line to fixed labels. Never retain paths, IDs or matched text."""
    found = set()
    for line in text.splitlines():
        if re.search(r"\b(no longer|not missing|no missing|resolved|fixed|not required|did not fail)\b", line, re.I):
            continue
        for name, (pattern, _) in RULES.items():
            if re.search(pattern, line, re.I):
                found.add(name)
        if GL.search(line):
            found.add("modern-gl")
    return sorted(found)


def classify_labels(labels):
    hits = set(labels) - {"modern-gl"}
    return next(iter(hits)) if len(hits) == 1 else "Unknown"


def classify(signal):
    return classify_labels(signals(signal))


def diagnostic(record, step):
    """Bind the recorder projection to this particular launch, not the newest run."""
    run = step["run"]
    require(step["stage"] in ("launch", "gameplay", "exit", "relaunch") and isinstance(run, dict))
    require(run.get("by") == "run" and type(run.get("app")) is int and run["app"] > 0
            and str(run["app"]) == record["game"] and run.get("protium") == record["protium"])
    require(isinstance(step.get("log_id"), str) and step["log_id"] == run.get("log_id")
            and re.fullmatch(r"[0-9]+@\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", step["log_id"]))
    require(run.get("end") in ("ended", "hang", "abort", "crash"))
    labels = run.get("compat_signals", [])
    require(isinstance(labels, list) and all(isinstance(x, str) and (x in RULES or x == "modern-gl")
                                             for x in labels))
    require("modern-gl" not in labels or "Graphics" in labels)
    settings = run.get("settings")
    return {"end": run["end"], "signals": sorted(set(labels)),
            "empty_env": isinstance(settings, dict) and settings.get("env") == []}


@contextmanager
def runtime_trial(result, environment, exports):
    """Apply the existing launcher export to a disposable dictionary only."""
    require(result["source"] == "synthetic" and type(environment) is dict)
    require(result["preview"] == {"opengl": "new"} and result["settings"] == "default")
    require("WINE_USE_EGL" not in environment)
    changes = exports(1, {1: result["preview"]})
    require(changes == [("WINE_USE_EGL", "1")])
    original = environment.copy()
    sandbox = original.copy()
    try:
        sandbox.update(changes)
        yield sandbox
    finally:
        sandbox.clear()
        sandbox.update(original)


def trial_report(result, exports):
    with runtime_trial(result, {}, exports) as env:
        applied = env.copy()
    return {"applied": applied, "restored": not env}


def evaluate(record):
    require(isinstance(record, dict) and record.get("source") in ("synthetic", "observed"))
    for key in FIELDS:
        require(isinstance(record.get(key), str) and re.fullmatch(r"[\w .()+/-]{1,96}", record[key])
                and record[key].strip())
    steps = record.get("steps")
    require(isinstance(steps, list) and len(steps) <= len(STAGES))
    result = {k: record[k] for k in FIELDS + ("source",)}
    result.update(outcome="untested", stages=[], preview={}, area=None, stopped=None)
    for index, (name, expected) in enumerate(STAGES.items()):
        row = {"stage": name, "expected": expected, "status": "untested"}
        result["stages"].append(row)
        if index >= len(steps):
            continue
        step = steps[index]
        require(isinstance(step, dict) and step.get("stage") == name)
        status = step.get("status")
        note = step.get("observed")
        if "run" in step:
            row["diagnostic"] = diagnostic(record, step)
            end = row["diagnostic"]["end"]
            if status == "auto":
                # The tester supplies the stage. An ordinary exit proves no milestone.
                if end == "ended":
                    require(index == len(steps) - 1)
                    continue
                status, note = "fail", "Recorder detected " + end
            require(status != "pass" or end == "ended")
        require(status in ("pass", "fail", "blocked") and isinstance(note, str)
                and 0 < len(note.strip()) <= 512)
        row.update(status=status, observed=note)
        if status == "pass":
            if name == "gameplay":
                require(step.get("tester_confirmed") is True)
            continue
        require(index == len(steps) - 1)
        result.update(outcome=status, stopped=name)
        if status == "blocked":
            result["recovery"] = "Resolve the missing prerequisite and repeat the same scenario."
            continue
        evidence = set(signals(note)) | set(row.get("diagnostic", {}).get("signals", []))
        area = classify_labels(evidence)
        result["signals"] = sorted(evidence)
        result["area"] = area
        result["recovery"] = RULES[area][1] if area in RULES else "Review the first failure before changing settings."
        # Only preview the existing new OpenGL option when the baseline is explicitly stock.
        if (area == "Graphics" and name in ("launch", "gameplay", "relaunch")
                and record["settings"] == "default"
                and all(s.get("diagnostic", {}).get("empty_env", True) for s in result["stages"])
                and "modern-gl" in evidence):
            result["preview"] = {"opengl": "new"}
    if all(row["status"] == "pass" for row in result["stages"]):
        result["outcome"] = "pass"
    return result


def analyze(records):
    require(isinstance(records, list) and 1 <= len(records) <= 100)
    runs = [evaluate(record) for record in records]
    repeated, groups = {}, {}
    for run in runs:
        key = tuple(run[k] for k in ("source",) + FIELDS)
        repeated.setdefault(key, []).append((run["outcome"], run["stopped"], run["area"]))
        if run["area"] in RULES:
            group = tuple(run[k] for k in ("source", "protium", "mac", "os", "settings", "stopped", "area"))
            groups.setdefault(group, set()).add(run["game"])
    comparisons = {}
    for run in runs:
        key = tuple(run[k] for k in ("source", "game", "game_build", "mac", "os", "scenario", "settings"))
        comparisons.setdefault(key, {}).setdefault(run["protium"], []).append(run["outcome"])
    return {"runs": runs,
            "build_comparisons": [{"conditions": list(key), "outcomes": builds}
                                  for key, builds in comparisons.items() if len(builds) > 1],
            "repeat_checks": [{"conditions": list(key), "count": len(values),
                               "same_outcome": len(set(values)) == 1}
                              for key, values in repeated.items() if len(values) > 1],
            "shared_candidates": [{"conditions": list(key), "games": sorted(games)}
                                  for key, games in groups.items() if len(games) > 1]}


def summary(report):
    runs = report["runs"]
    lines = ["Runs %d  |  Possible shared issues %d" % (len(runs), len(report["shared_candidates"]))]
    for run in runs[:4]:
        lines.append("%s / %s / %s" % (run["source"], run["game"], run["protium"]))
        lines.append("  ".join(s["stage"] + " " + s["status"] for s in run["stages"]))
        if run["area"]:
            lines.append("Possible cause — " + run["area"])
        if run.get("recovery"):
            lines.append(run["recovery"])
        if run["preview"]:
            lines.append("Preview only — try new OpenGL. No settings changed.")
    if len(runs) > 4:
        lines.append("Showing first four. Use the JSON report for all results.")
    return "\n".join(lines)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def main(args, exports=None):
    if len(args) != 1 and not (len(args) == 2 and args[1] in ("--summary", "--trial")):
        raise SystemExit("Usage: steamplay compatibility FILE.json [--summary | --trial]")
    try:
        fd = os.open(args[0], os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            require(stat.S_ISREG(os.fstat(fd).st_mode))
            raw = f.read(1048577)
        require(len(raw) <= 1048576)
        report = analyze(json.loads(raw.decode("utf-8"), object_pairs_hook=unique))
        if args[1:] == ["--trial"]:
            if not all(run["source"] == "synthetic" for run in report["runs"]):
                raise SystemExit("--trial requires an entirely synthetic report.")
            require(exports is not None)
            for run in report["runs"]:
                if run["preview"]:
                    run["trial"] = trial_report(run, exports)
        print(summary(report) if args[1:] == ["--summary"] else json.dumps(report, indent=2))
    except (OSError, ValueError, RecursionError):
        raise SystemExit("Cannot read report. Check the JSON format, stage order and 1 MiB limit.")
