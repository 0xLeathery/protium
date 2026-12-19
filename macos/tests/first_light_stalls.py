"""Overlap of displayed gaps and completed pipeline calls in one 007 diagnostic log."""
import json
from pathlib import Path
import re
import runpy
import sys

HEADER = runpy.run_path(str(Path(__file__).parents[1] / "steamplay"))["log_header"]


def analyse(lines):
    if not HEADER(next(lines, b"").decode("utf-8", "replace"), 5283790):
        raise ValueError
    launched = False
    shown, calls = [], []
    for line in lines:
        if line.startswith(b":: app "):
            if launched or not line.startswith(b":: app 5283790: "):
                raise ValueError
            launched = True
        if re.match(rb"^:: .*?: Protium .*?, app \d+, ", line):
            raise ValueError
        if not line.startswith(b"G7 "):
            continue
        if not launched:
            raise ValueError
        frame = re.fullmatch(rb"G7 shown (\d+)", line.rstrip())
        if frame:
            shown.append(int(frame[1]))
            continue
        call = re.fullmatch(rb"G7 pipeline [RC] (\d+) (\d+)", line.rstrip())
        if not call or not 0 < int(call[2]) <= int(call[1]):
            raise ValueError
        calls.append((int(call[1]) - int(call[2]), int(call[1])))
    if not launched or not (calls or shown):
        raise ValueError

    # Multiple compiler threads may run simultaneously. Count each microsecond once.
    merged = []
    for start, end in sorted(calls):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    # Handles may arrive out of order. Equal presentation times are one instant.
    times = sorted(set(shown))
    gaps = []
    cursor = 0
    for a, b in zip(times, times[1:]):
        if b - a <= 100_000:
            continue
        while cursor < len(merged) and merged[cursor][1] <= a:
            cursor += 1
        i, overlap = cursor, 0
        while i < len(merged) and merged[i][0] < b:
            start, end = merged[i]
            overlap += min(end, b) - max(start, a)
            i += 1
        gaps.append(dict(end_us=b-times[0], gap_us=b-a,
                         pipeline_overlap_us=overlap if calls else None))
    return dict(app=5283790, display_instants=len(times), completed_calls=len(calls),
                gaps=gaps if len(times) >= 2 else None, attribution="unverified")


if __name__ == "__main__":
    try:
        print(json.dumps(analyse(sys.stdin.buffer)))
    except (OSError, ValueError):
        sys.exit("Expected one 007 Steam launch with valid G7 trace records")
