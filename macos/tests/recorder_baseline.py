"""Summarise externally timed Normal sessions. See MATRIX.md for the protocol."""
import argparse
import json
import math
from pathlib import Path
import runpy
import statistics
import sys

compare = runpy.run_path(str(Path(__file__).with_name("comparison_matrix.py")))["compare"]
METRICS = ("median_ms", "p95_ms", "p99_ms", "worst_ms", "cpu_seconds", "peak_memory_mb")
MIN_PAIRS = 3


def audit_control(lines):
    """Find positive evidence only. Silence cannot establish a disabled recorder."""
    markers = runpy.run_path(str(Path(__file__).parents[1] / "steamplay"))
    detected = set()
    for line in lines:
        match = markers["RECORDER_LINE"].match(line)
        if match:
            detected.add(match[1].lower())
        for key in ("PROCESS_HEAD", "AUDIO_LINE"):
            if markers[key].match(line):
                detected.add(key.split("_")[0].lower())
        if not line.lstrip().startswith("{"):
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue  # arbitrary game output, never affirmative evidence
        if not isinstance(row, dict):
            continue
        if row.get("source") in ("process", "audio"):
            detected.add(row["source"])
        if row.get("api") in ("dxgi", "opengl", "vulkan"):
            detected.add(row["api"])
        if row.get("by") == "run":
            detected.add("history")
            detected.update(k for k in ("frames", "perf", "process", "audio", "audio_overloads", "rows")
                            if k in row)
    return dict(status="recorder_detected" if detected else "unverified", signals=sorted(detected))


def valid_measurement(sample):
    if not isinstance(sample, dict) or set(sample) != set(METRICS) | {"frames", "missing_intervals"}:
        return False
    if (type(sample["frames"]) is not int or sample["frames"] < 2 or
            type(sample["missing_intervals"]) is not int or sample["missing_intervals"] != 0):
        return False
    values = [sample[k] for k in METRICS]
    return (all(type(v) in (float, int) and 0 < v < 2**63 and math.isfinite(v) for v in values)
            and values[:4] == sorted(values[:4]))


def spread(values):
    return dict(minimum=min(values), median=statistics.median(values), maximum=max(values),
                range=max(values) - min(values))


def baseline(pairs):
    if not isinstance(pairs, list):
        raise ValueError
    issues = []
    seen = set()
    reference = None
    samples = []
    for index, pair in enumerate(pairs, 1):
        if not isinstance(pair, list) or len(pair) != 2:
            issues.append([index, "incomplete_pair"])
            continue
        if any(not isinstance(r, dict) or set(r) != {"conditions", "measurements"} for r in pair):
            raise ValueError
        rows = [r["conditions"] for r in pair]
        check = compare(rows, "overhead")
        if check["result"] != "matched_conditions":
            issues.append([index, check])
            continue
        if not all(valid_measurement(r["measurements"]) for r in pair):
            issues.append([index, "incomplete_or_invalid_measurements"])
            continue
        by_mode = {r["conditions"]["monitoring"]: r for r in pair}
        normal = by_mode["on"]["conditions"]
        if reference is None:
            reference = normal
        else:
            repeat = compare([reference, normal], "repeat")
            if repeat["result"] != "matched_conditions":
                issues.append([index, repeat])
        if any(row["seconds"] != reference["seconds"] for row in rows):
            issues.append([index, "unequal_duration"])
        if any(row["session"] in seen for row in rows):
            issues.append([index, "reused_session"])
        seen.update(row["session"] for row in rows)
        samples.append({k: v["measurements"] for k, v in by_mode.items()})
    if len(pairs) < MIN_PAIRS:
        issues.append([None, "need_three_pairs"])
    if issues:
        return dict(status="incomplete", issues=issues)
    metrics = {}
    for key in METRICS:
        on = [pair["on"][key] for pair in samples]
        off = [pair["off"][key] for pair in samples]
        deltas = [a - b for a, b in zip(on, off)]
        normal = spread(on)
        metrics[key] = dict(normal=normal, disabled=spread(off), overhead=spread(deltas),
                            minimum_change=normal["range"] + max(map(abs, deltas)))
    return dict(status="baseline_only", pairs=len(samples), seconds=reference["seconds"],
                frames={mode: [p[mode]["frames"] for p in samples] for mode in ("on", "off")},
                metrics=metrics)


if __name__ == "__main__":
    try:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--audit-control", action="store_true",
                            help="check a single run log or recorder file for contradictory evidence")
        if parser.parse_args().audit_control:
            result = audit_control(line.decode("utf-8", "replace") for line in sys.stdin.buffer)
            print(json.dumps(result))
            sys.exit(1 if result["signals"] else 2)
        result = baseline(json.load(sys.stdin))
        print(json.dumps(result, indent=2, allow_nan=False))
        sys.exit(0 if result["status"] == "baseline_only" else 1)
    except (ValueError, TypeError, KeyError):
        sys.exit("Expected a JSON array of matched pairs. See MATRIX.md.")
