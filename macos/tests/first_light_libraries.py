"""Rank slow 007 library calls from one private profile without echoing log lines."""
import json
from pathlib import Path
import re
import runpy
import sys

HEADER = runpy.run_path(str(Path(__file__).parents[1] / "steamplay"))["log_header"]
FIELDS = ("bytes", "samples", "sparse", "levels", "mode3", "mip16", "minops", "maxops")
LIBRARY = re.compile(rb"G8time repeat=(-1|0|1) us=(\d+) ok=([01])(?:" +
                     b"".join(b" " + name.encode() + rb"=(\d+)" for name in FIELDS) + rb")?")
PIPE = re.compile(rb"G3pipe (compute|render) us=(\d+) ok=([01])")
WAIT = re.compile(rb"G8 wait [RC] (\d+) (\d+)")


def totals(rows):
    if not rows:
        return None
    return dict(calls=len(rows), summed_us=sum(rows), longest_us=max(rows))


def analyse(lines):
    if not HEADER(next(lines, b"").decode("utf-8", "replace"), 5283790):
        raise ValueError
    launched = False
    calls = {"first": [], "repeat": [], "unknown": []}
    pipelines = {"render": [], "compute": []}
    waits, slow = [], []
    failed = failed_pipelines = 0
    for raw in lines:
        line = raw.rstrip()
        if line.startswith(b":: app "):
            if launched or not line.startswith(b":: app 5283790: "):
                raise ValueError
            launched = True
        if re.match(rb"^:: .*?: Protium .*?, app \d+, ", line):
            raise ValueError
        if not line.startswith((b"G8time ", b"G3pipe ", b"G8 wait ")):
            continue
        if not launched:
            raise ValueError
        library = LIBRARY.fullmatch(line)
        if library:
            kind = {0: "first", 1: "repeat", -1: "unknown"}[int(library[1])]
            us, ok = int(library[2]), bool(int(library[3]))
            calls[kind].append(us)
            failed += not ok
            features = None
            if library[4] is not None:
                if us < 1_000_000:
                    raise ValueError
                features = dict(zip(FIELDS, map(int, library.groups()[3:])))
            if us > 1_000_000 or features is not None:
                slow.append(dict(kind=kind, us=us, ok=ok, features=features))
            continue
        pipeline = PIPE.fullmatch(line)
        if pipeline:
            pipelines[pipeline[1].decode()].append(int(pipeline[2]))
            failed_pipelines += pipeline[3] == b"0"
            continue
        wait = WAIT.fullmatch(line)
        if not wait or not 1000 <= int(wait[2]) <= int(wait[1]):
            raise ValueError
        waits.append(int(wait[2]))
    if not any(calls.values()):
        raise ValueError
    measured = [row for row in slow if row["features"] is not None]
    # Multiple emulation sites can share flag expressions. Report only a proxy.
    pattern = [row["us"] for row in measured
               if row["features"]["samples"] + row["features"]["sparse"] >= 9
               and all(row["features"][k] for k in ("levels", "mode3", "mip16", "minops", "maxops"))]
    return dict(libraries={k: totals(v) for k, v in calls.items()}, library_failures=failed,
                pipelines={k: totals(v) for k, v in pipelines.items()},
                pipeline_failures=failed_pipelines if any(pipelines.values()) else None,
                queue_waits_at_least_1ms=totals(waits), slow_measured=len(measured),
                slow_matching_pattern=len(pattern) if measured else None,
                matching_summed_us=sum(pattern) if measured else None,
                slowest_first=sorted(slow, key=lambda r: -r["us"]))


if __name__ == "__main__":
    try:
        print(json.dumps(analyse(sys.stdin.buffer)))
    except (OSError, ValueError):
        sys.exit("Expected one 007 Steam log with valid library profiling records")
