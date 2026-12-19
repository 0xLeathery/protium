"""Summarise one 007 First Light launch from stdin, without treating timing as a cache hit."""
import json
from pathlib import Path
import re
import runpy
import sys

HEADER = runpy.run_path(str(Path(__file__).parents[1] / "steamplay"))["log_header"]
PREFIX = b"MESA: info: KosmicKrisp: pipelines made"
COUNTERS = re.compile(rb"( in all)?: (\d+) render and (\d+) compute pipelines in [\d.]+ s "
                      rb"\(longest (\d+) ms\); .*; (\d+) shaders from a cache")


def summary(lines):
    if not HEADER(next(lines, b"").decode("utf-8", "replace"), 5283790):
        raise ValueError
    launches = 0
    intervals = []
    totals = []
    for line in lines:
        if line.startswith(b":: app "):
            if not line.startswith(b":: app 5283790: "):
                raise ValueError
            launches += 1
        if re.match(rb"^:: .*?: Protium .*?, app \d+, ", line):
            raise ValueError
        if not line.startswith(PREFIX):
            continue
        m = COUNTERS.fullmatch(line[len(PREFIX):].rstrip())
        if not m or launches != 1:
            raise ValueError
        (totals if m[1] else intervals).append(tuple(map(int, m.groups()[1:])))
    if launches != 1 or not (intervals or totals):
        raise ValueError
    # Totals can overlap the windows or span different devices. Never add them together.
    def row(values):
        return dict(zip(("render", "compute", "longest_ms", "mesa_deserialisations"), values))
    return dict(app=5283790, intervals=list(map(row, intervals)), totals=list(map(row, totals)),
                compiled_metal_reuse="unverified", cross_launch_reuse="unverified")


if __name__ == "__main__":
    try:
        print(json.dumps(summary(sys.stdin.buffer), indent=2))
    except (OSError, ValueError):
        sys.exit("Expected one 007 Steam log with readable KosmicKrisp counters")
