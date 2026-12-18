"""Compare two explicit releases using PR B's validated, local session history."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import runpy

intel = runpy.run_path(str(Path(__file__).with_name("intelligence.py")))
canonical = intel["canonical"]
COMPONENTS = ("wine", "fex", "dxmt", "vkd3d-proton", "mesa")
OUTCOMES = {
    ("pass", "fail"): "regression", ("fail", "pass"): "improvement",
    ("pass", "pass"): "maintained", ("fail", "fail"): "existing_failure",
    ("untested", "pass"): "newly_verified", ("untested", "fail"): "new_failure",
    ("blocked", "pass"): "unblocked", ("blocked", "blocked"): "still_blocked",
}
LEVELS = ("low", "medium", "high")


def options(args):
    parser = argparse.ArgumentParser(prog="steamplay compatibility compare", allow_abbrev=False)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--app")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--json", action="store_true")
    filters = parser.add_mutually_exclusive_group()
    filters.add_argument("--regressions", action="store_true")
    filters.add_argument("--improvements", action="store_true")
    opts = parser.parse_args(args)
    if opts.baseline == opts.candidate:
        parser.error("Choose two different releases.")
    return opts


def context(row):
    fields = intel["conditions"](row)
    return dict(app_id=row["app_id"], game_build=row["game_build"], scenario_id=row["scenario_id"],
                environment=fields["environment"], configuration=fields["configuration"])


def components(left, right):
    changes = {}
    for name in COMPONENTS:
        a, b = [sorted({r["runtime"][name] for r in rows if name in r["runtime"]})
                for rows in (left, right)]
        if not a or not b:
            status = "unavailable" if not a and not b else "missing_baseline" if not a else "missing_candidate"
        else:
            status = "unchanged" if a == b else "changed"
        changes[name] = dict(baseline=a, candidate=b, status=status)
    return changes


def outcomes(rows, stage):
    counts = Counter(row["lifecycle"][stage] for row in rows)
    decisions = {k for k in ("pass", "fail") if counts[k]}
    if len(decisions) > 1:
        status = "inconsistent"
    elif decisions:
        status = next(iter(decisions))
    else:
        status = "blocked" if counts["blocked"] else "untested"
    details = set()
    for row in rows:
        if row["lifecycle"][stage] == "fail":
            f = row["failure"]
            end = row["diagnostics"].get(stage, {}).get("end", "manual")
            details.add((f["category"], end, tuple(sorted(set(f["signals"])))))
    return dict(status=status, counts={k: counts[k] for k in ("pass", "fail", "blocked", "untested")},
                failures=[dict(category=c, end=e, signals=list(s)) for c, e, s in sorted(details)],
                confirmed=status in ("pass", "fail") and any(
                    r["verification"] == "independently confirmed" and r["lifecycle"][stage] == status for r in rows))


def compare_stage(left, right, stage, issues, missing):
    a, b = outcomes(left, stage), outcomes(right, stage)
    states = a["status"], b["status"]
    reasons = list(issues)
    if any(side["counts"]["blocked"] and side["status"] in ("pass", "fail") for side in (a, b)):
        reasons.append("Blocked and completed observations on the same release")
    if "inconsistent" in states:
        reasons.append("Successful and failed runs on the same release")
    if any(f["end"] == "hang" for side in (a, b) for f in side["failures"]):
        reasons.append("A recorder wait needs manual confirmation")
    if reasons:
        verdict = "inconclusive"
    elif not left or not right:
        verdict = "verification_gap"
    else:
        verdict = OUTCOMES.get(states, "verification_gap")
    confidence = None
    if verdict in ("regression", "improvement", "maintained", "existing_failure"):
        confidence = "low"
        if not missing and all(side["counts"][side["status"]] >= 2 for side in (a, b)):
            confidence = "high" if a["confirmed"] and b["confirmed"] else "medium"
    if missing:
        reasons.append("Incomplete component versions")
    return dict(stage=stage, baseline=a, candidate=b, classification=verdict, confidence=confidence,
                failure_changed=verdict == "existing_failure" and a["failures"] != b["failures"],
                limitations=reasons)


def common_traits(rows, stage, status):
    sets = [intel["traits"](r) for r in rows if r["lifecycle"][stage] == status]
    return set.intersection(*sets) if sets else set()


def collect(groups, controls, item, left, right, changes):
    """Use only decisive, matched comparisons for shared patterns and controls."""
    stage = item["stage"]
    app = item["app_id"]
    conditions = dict(environment=item["environment"], configuration=item["configuration"],
                      stage=stage, runtime_changes=changes)
    if item["classification"] == "maintained":
        traits = common_traits(left, stage, "pass") & common_traits(right, stage, "pass")
        controls[canonical(conditions)][app].update(traits)
    elif item["classification"] == "regression":
        failed = [r for r in right if r["lifecycle"][stage] == "fail"]
        signatures = [intel["signature"](r) for r in failed]
        if not signatures[0] or any(sig != signatures[0] for sig in signatures):
            return
        sig = dict(signatures[0], runtime_changes=changes)
        group = groups.setdefault(canonical(sig), (sig, canonical(conditions), defaultdict(list)))
        corroborated = all(sig["category"] in r["diagnostics"].get(stage, {}).get("signals", []) for r in failed)
        group[2][app].append((item, common_traits(right, stage, "fail"), corroborated))


def shared(groups, controls):
    results = []
    for sig, comparison, games in groups.values():
        if len(games) < 2:
            continue
        support = defaultdict(set)
        repeats = confirmed = 0
        confidence = 2
        limits = set()
        for app, samples in games.items():
            repeats += any(min(i["baseline"]["counts"]["pass"], i["candidate"]["counts"]["fail"]) >= 2
                           for i, _, _ in samples)
            confirmed += any(i["baseline"]["confirmed"] and i["candidate"]["confirmed"] for i, _, _ in samples)
            confidence = min(confidence, max(LEVELS.index(i["confidence"]) for i, _, _ in samples))
            for _, traits, corroborated in samples:
                if not traits:
                    limits.add("Missing usable fingerprint evidence")
                if not corroborated:
                    limits.add("Failure category lacks recorder corroboration")
                for trait in traits:
                    support[trait].add(app)
        characteristics = []
        for trait, apps in sorted(support.items()):
            if len(apps) >= 2:
                examples = sorted(a for a, traits in controls[comparison].items() if a not in games and trait in traits)
                characteristics.append(dict(kind=trait[0], value=trait[1], games=sorted(apps), counterexamples=examples))
        if limits:
            confidence = 0
        results.append(dict(signature=sig, limitations=sorted(limits), affected_games=sorted(games), repeat_count=repeats,
                            independently_confirmed=confirmed, confidence=LEVELS[confidence],
                            shared_characteristics=characteristics, investigation=intel["LEADS"][sig["category"]]))
    return sorted(results, key=lambda r: (-len(r["affected_games"]), -r["repeat_count"],
                                         -r["independently_confirmed"], -LEVELS.index(r["confidence"]),
                                         canonical(r["signature"])))


def analyze(rows, opts, stages):
    source = "synthetic" if opts.synthetic else "observed"
    versions = (opts.baseline, opts.candidate)
    buckets = defaultdict(lambda: ([], []))
    available = defaultdict(set)
    seen = set()
    for row in rows:
        if row["source"] != source or row["protium_version"] not in versions:
            continue
        if row["session_id"] in seen:
            continue
        seen.add(row["session_id"])
        side = versions.index(row["protium_version"])
        buckets[canonical(context(row))][side].append(row)
        available[row["app_id"]].add(side)

    limitations = ["Settings rely on imported declarations. Historical profiles may omit overrides."]
    if opts.synthetic:
        limitations.append("Synthetic fixtures only. No real-world compatibility established.")
    if not buckets or (opts.app and opts.app not in available):
        limitations.append("No evidence for the selected releases and filters.")
    report = dict(schema_version=1, source=source, baseline=opts.baseline, candidate=opts.candidate,
                  comparisons=[], runtime_changes=[], limitations=limitations)
    groups = {}
    controls = defaultdict(lambda: defaultdict(set))
    comparable = set()
    wanted = "regression" if opts.regressions else "improvement" if opts.improvements else None
    counts = Counter()
    games = defaultdict(set)
    for name, (left, right) in sorted(buckets.items()):
        match = context((left or right)[0])
        app = match["app_id"]
        issues = []
        if not left or not right:
            if len(available[app]) == 2:
                issues.append("No matching build, scenario, environment or configuration")
        if match["configuration"]["baseline"] != "default":
            issues.append("Custom settings cannot be fully compared")
        env = match["environment"]
        if "unknown" in env.values() or (not opts.synthetic and any(v.startswith("Simulated") for v in env.values())):
            issues.append("Incomplete environment")
        if any(len({canonical(r["runtime"]) for r in side}) > 1 for side in (left, right)):
            issues.append("Multiple runtime configurations on one release")
        changes = components(left, right)
        missing = any(c["status"] not in ("changed", "unchanged") for c in changes.values())
        selected = []
        for stage in stages:
            item = dict(match, **compare_stage(left, right, stage, issues, missing))
            verdict = item["classification"]
            if wanted != "improvement":
                collect(groups, controls, item, left, right, changes)
            if opts.app and app != opts.app:
                continue
            counts[verdict] += 1
            games[verdict].add(app)
            if item["confidence"]:
                comparable.add(app)
            if verdict in ("regression", "improvement"):
                item["next_action"] = "Repeat this stage on both releases with the same build, scenario and settings."
            if wanted and verdict != wanted:
                continue
            selected.append(item)
        if selected:
            report["runtime_changes"].append(dict(match, components=changes))
            report["comparisons"].extend(selected)
    report["summary"] = dict(games_evaluated=int(opts.app in available) if opts.app else len(available), games_comparable=len(comparable),
                             stage_counts=dict(sorted(counts.items())),
                             game_counts={k: len(v) for k, v in sorted(games.items())})
    for section, verdict in (("regressions", "regression"), ("improvements", "improvement"),
                             ("verification_gaps", "verification_gap"), ("inconclusive", "inconclusive")):
        report[section] = [i for i in report["comparisons"] if i["classification"] == verdict]
    report["shared_regressions"] = [g for g in shared(groups, controls)
                                    if not opts.app or opts.app in g["affected_games"]]
    return report


def render(report):
    summary = report["summary"]
    lines = ["Protium compatibility comparison — %s to %s (%s)" %
             (report["baseline"], report["candidate"], report["source"]),
             "Games evaluated: %d | Comparable games: %d" %
             (summary["games_evaluated"], summary["games_comparable"]),
             "All stages: " + canonical(summary["stage_counts"])]
    lines.extend(report["limitations"])
    for group in report["shared_regressions"]:
        sig = group["signature"]
        lines.append("Shared %s %s regression candidate (%s): %s" %
                     (sig["category"], sig["stage"], group["confidence"], ", ".join(group["affected_games"])))
        lines.extend(group["limitations"])
        lines.extend([canonical(group["shared_characteristics"]), group["investigation"]])
    for item in report["comparisons"]:
        lines.append("App %s build %s scenario %s | %s: %s -> %s | %s%s" %
                     (item["app_id"], item["game_build"], item["scenario_id"][:12], item["stage"],
                      item["baseline"]["status"], item["candidate"]["status"], item["classification"],
                      " candidate" if item["classification"] in ("regression", "improvement") else ""))
        lines.append("  Environment: " + canonical(item["environment"]) + " | " + canonical(item["configuration"]))
        if item["confidence"]:
            lines.append("  Confidence: " + item["confidence"])
        for side in ("baseline", "candidate"):
            data = item[side]
            lines.append("  %s %s %s" % (side, canonical(data["counts"]), canonical(data["failures"])))
        lines.extend("  " + reason for reason in item["limitations"])
        if item.get("next_action"):
            lines.append("  " + item["next_action"])
    for change in report["runtime_changes"]:
        lines.append("App %s build %s scenario %s | Runtime components: %s" %
                     (change["app_id"], change["game_build"], change["scenario_id"][:12],
                      canonical(change["environment"]) + " " + canonical(change["components"])))
    return "\n".join(lines)
