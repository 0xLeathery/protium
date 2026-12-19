"""Screen paired 007 First Light trials from private JSON. See FIRST_LIGHT.md."""
from fractions import Fraction
import json
from pathlib import Path
import runpy
from statistics import median
import sys

matrix = runpy.run_path(str(Path(__file__).with_name("comparison_matrix.py")))
STATES = ("first", "repeat")
ARMS = ("baseline", "candidate")
MATCH = tuple(k for k in matrix["CONDITIONS"] if k not in ("protium", "runtime", "cache"))
FIELDS = set(matrix["FIELDS"]) | {"arm", "menu_ms", "responsive_menu", "quality_preserved",
                                  "complete_timing", "frames_us", "power"}
WINDOW = 90_000_000


class InvalidTrial(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise InvalidTrial(reason)


def gap_time(frames):
    require(isinstance(frames, list) and len(frames) >= 2 and
            all(type(t) is int for t in frames) and frames[0] == 0 and
            frames[-2] < WINDOW <= frames[-1], "incomplete gameplay window")
    total = 0
    previous = 0
    for t in frames[1:]:
        require(t > previous, "non-increasing frame timestamp")
        if t - previous > 100_000:
            total += min(t, WINDOW) - previous
        previous = t
    return total


def measure(row, state):
    require(isinstance(row, dict) and set(row) == FIELDS, "incorrect session fields")
    check = matrix["inspect"]({k: row[k] for k in matrix["FIELDS"]})
    require(not any(check.values()) and row["app"] == 5283790 and row["phase"] == "gameplay"
            and row["cache"] == state and row["arm"] in ARMS
            and matrix["known"]("power", row["power"]), "invalid or excluded session")
    require(all(row[k] is True for k in ("responsive_menu", "quality_preserved",
                                         "complete_timing")), "missing tester confirmation")
    start = row["menu_ms"]
    require(type(start) is int and 0 < start <= 300_000, "invalid menu time or timeout")
    gaps = gap_time(row["frames_us"])
    require(start * 1000 + row["frames_us"][-1] < (row["seconds"] + 1) * 1_000_000,
            "session too short for measurements")
    require(row["arm"] != "baseline" or gaps > 0, "zero baseline gap time")
    return start, gaps


def screen(data):
    require(isinstance(data, dict) and set(data) == set(STATES), "need first and repeat")
    sessions, builds, results = set(), {}, {}
    reference = None
    for state in STATES:
        pairs = data[state]
        require(isinstance(pairs, list) and len(pairs) >= 3, "need at least three pairs per state")
        order = 0
        reductions = []
        for pair in pairs:
            require(isinstance(pair, list) and len(pair) == 2, "incomplete pair")
            times = {}
            for row in pair:
                values = measure(row, state)
                arm = row["arm"]
                require(arm not in times and row["session"] not in sessions, "duplicate arm or trial")
                times[arm] = values
                sessions.add(row["session"])
                build = row["protium"], row["runtime"]
                require(builds.setdefault(arm, build) == build, "build changed within arm")
                conditions = tuple(row[k] for k in MATCH + ("monitoring", "power"))
                if reference is None:
                    reference = conditions
                require(conditions == reference, "unmatched conditions")
            require(builds["baseline"] != builds["candidate"], "identical builds")
            order += 1 if pair[0]["arm"] == "baseline" else -1
            reductions.append([Fraction(100 * (a - b), a)
                               for a, b in zip(times["baseline"], times["candidate"])])
        require(abs(order) <= 1, "unbalanced pair order")
        menu, gaps = map(median, zip(*reductions))
        results[state] = dict(pairs=len(pairs), menu_reduction_pct=float(menu),
                              gap_reduction_pct=float(gaps), passed=menu >= 20 and gaps >= 30)
    return dict(states=results, passed=all(r["passed"] for r in results.values()))


def unique_object(items):
    obj = dict(items)
    require(len(obj) == len(items), "duplicate JSON field")
    return obj


if __name__ == "__main__":
    try:
        result = screen(json.load(sys.stdin, object_pairs_hook=unique_object))
    except (ValueError, RecursionError) as error:
        message = str(error) if isinstance(error, InvalidTrial) else "invalid JSON"
        print(json.dumps(dict(passed=False, error=message)))
        sys.exit(2)
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["passed"] else 1)
