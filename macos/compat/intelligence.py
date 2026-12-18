"""Read-only cross-game investigation leads from validated profile snapshots."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
from collections import defaultdict
import json

LEADS = {
    "Steam": "Check Steam installation, entitlement and launch preparation.",
    "Wine": "Compare Wine initialization and runtime compatibility.",
    "FEX": "Check translation against the declared CPU requirements.",
    "Graphics": "Compare graphics initialization and rendering paths.",
    "Dependencies": "Check runtime component availability and initialization.",
    "External launcher": "Check the external launcher's startup and authentication.",
}
LEVELS = ("low", "medium", "high")


def conditions(row):
    env = dict(row["environment"])
    env["mac"] = env["mac"].replace(",", ".")
    config = row["configuration"]
    if config["baseline"] == "default":
        config = {k: v for k, v in config.items() if v != "default" or k == "baseline"}
    return dict(protium_version=row["protium_version"], runtime=row["runtime"],
                configuration=config, environment=env)


def signature(row):
    failure = row["failure"]
    if (not failure or failure["category"] not in LEADS
            or set(failure["signals"]) - {"modern-gl"} != {failure["category"]}):
        return None
    stage = failure["stage"]
    end = row["diagnostics"].get(stage, {}).get("end", "manual")
    # A lock wait alone cannot establish that the game stopped responding.
    if end == "hang" or row["lifecycle"][stage] != "fail":
        return None
    return dict(conditions(row), stage=stage, end=end, category=failure["category"],
                signals=sorted(set(failure["signals"])))


def traits(row):
    fp = row["fingerprint"]
    if not fp:
        return set()
    result = {(kind, item["value"]) for kind in ("graphics", "engines", "dependencies")
              for item in fp[kind] if item["confidence"] != "unknown"}
    cpu = fp["cpu"]
    if cpu["architecture"]["value"] != "unknown" and cpu["architecture"]["confidence"] != "unknown":
        result.add(("architecture", cpu["architecture"]["value"]))
    result.update(("cpu", key) for key, item in cpu["requirements"].items()
                  if item["value"] in ("required", "declared") and item["confidence"] != "unknown")
    return result


def candidate(sig, affected, passed, repeats, source):
    support = defaultdict(set)
    controls = defaultdict(set)
    for rows, counts in ((affected, support), (passed, controls)):
        for row in rows:
            for key in traits(row):
                counts[key].add(row["app_id"])
    shared = []
    examples = set()
    for (kind, value), games in sorted(support.items()):
        if len(games) >= 2:
            matches = controls[kind, value]
            examples.update(matches)
            shared.append(dict(kind=kind, value=value, games=len(games), counterexamples=sorted(matches)))
    total = len(affected)
    coverage = sum(bool(traits(row)) for row in affected)
    repeated = sum((r["app_id"], sig["protium_version"]) in repeats for r in affected)
    confirmed = sum(r["verification"] == "independently confirmed" for r in affected)
    limits = []
    if coverage < total:
        limits.append("Missing fingerprints")
    components = set(sig["runtime"])
    if ("wine" not in components or "fex" not in components
            or (sig["category"] == "Graphics" and not components.intersection({"dxmt", "vkd3d-proton", "mesa"}))
            or "unknown" in sig["environment"].values()):
        limits.append("Incomplete runtime or environment")
    if sig["configuration"]["baseline"] == "custom":
        limits.append("Custom settings may differ beyond recorded switches")
    if sig["end"] == "manual":
        limits.append("No recorder end condition")
    elif any(sig["category"] not in r["diagnostics"][sig["stage"]]["signals"] for r in affected):
        limits.append("Failure category lacks recorder corroboration")
    confidence = "low"
    if not limits and repeated == total:
        confidence = "high" if confirmed >= 2 else "medium"
    if source == "synthetic":
        limits.append("Synthetic evidence only. Real-world compatibility unverified")
    if confirmed:
        limits.append("Independent confirmation is tester-declared")
    return dict(signature=sig, affected_games=sorted(r["app_id"] for r in affected),
                repeat_count=repeated, independently_confirmed=confirmed, fingerprint_count=coverage,
                shared_characteristics=shared, counterexamples=sorted(examples), stage_passes=len(passed),
                confidence=confidence, investigation=LEADS[sig["category"]], limitations=limits)


def canonical(value):
    return json.dumps(value, sort_keys=True)


def analyze(rows, source="observed", app=None, version=None):
    """Consume PR B's newest-first order. Only the immediate predecessor can establish a streak."""
    current, checked, repeats = {}, set(), set()
    for row in rows:
        if row["source"] != source or (version and row["protium_version"] != version):
            continue
        identity = row["app_id"], row["protium_version"]
        if identity not in current:
            current[identity] = row
            continue
        latest = current[identity]
        if identity in checked or latest["session_id"] == row["session_id"]:
            continue
        checked.add(identity)
        if (latest["game_build"] == row["game_build"] and latest["scenario_id"] == row["scenario_id"]
                and signature(latest) is not None and signature(row) == signature(latest)):
            repeats.add(identity)

    groups, passes = defaultdict(list), defaultdict(list)
    failures = unknown = 0
    for row in current.values():
        for stage, status in row["lifecycle"].items():
            if status == "pass":
                passes[canonical(conditions(row)), stage].append(row)
        if row["failure"]:
            failures += 1
            sig = signature(row)
            if sig:
                groups[canonical(sig)].append(row)
            else:
                unknown += 1

    candidates = []
    for group in groups.values():
        if len(group) < 2 or (app and not any(row["app_id"] == app for row in group)):
            continue
        sig = signature(group[0])
        passed = passes[canonical(conditions(group[0])), sig["stage"]]
        candidates.append(candidate(sig, group, passed, repeats, source))
    candidates.sort(key=lambda c: (-len(c["affected_games"]), -c["repeat_count"],
                                   -c["independently_confirmed"], -LEVELS.index(c["confidence"]),
                                   canonical(c["signature"])))
    return dict(schema_version=1, source=source, filters=dict(app=app, version=version),
                summary=dict(games_analyzed=len({a for a, _ in current}), current_failures=failures,
                             unclassified=unknown), candidates=candidates)


def render(report):
    summary = report["summary"]
    lines = ["Protium Compatibility Intelligence — " + report["source"],
             "%d games | %d current failures | %d unclassified" %
             (summary["games_analyzed"], summary["current_failures"], summary["unclassified"]),
             "Shared failure candidates: %d" % len(report["candidates"])]
    for i, item in enumerate(report["candidates"], 1):
        sig = item["signature"]
        games = item["affected_games"]
        lines.extend(["", "%d. %s — %s (%s), Protium %s" %
                      (i, sig["category"], sig["stage"], sig["end"], sig["protium_version"]),
                      "Signals: " + ", ".join(sig["signals"]),
                      "Conditions: " + canonical({k: sig[k] for k in ("environment", "runtime", "configuration")}),
                      "Affected games: %d (%s)" % (len(games), ", ".join(games)),
                      "Repeated: %d | Independently confirmed: %d | Fingerprints: %d/%d" %
                      (item["repeat_count"], item["independently_confirmed"], item["fingerprint_count"], len(games))])
        for trait in item["shared_characteristics"]:
            lines.append("%s %s: %d/%d, %d successful counterexamples" %
                         (trait["kind"], trait["value"], trait["games"], len(games), len(trait["counterexamples"])))
        lines.append("Comparable stage passes: %d | Games sharing a listed trait: %d" %
                     (item["stage_passes"], len(item["counterexamples"])))
        lines.append("Pattern confidence: " + item["confidence"])
        lines.extend(item["limitations"])
        lines.append(item["investigation"])
    return "\n".join(lines)


def options(args):
    parser = argparse.ArgumentParser(prog="steamplay compatibility intelligence", allow_abbrev=False)
    parser.add_argument("--app")
    parser.add_argument("--version")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(args)
