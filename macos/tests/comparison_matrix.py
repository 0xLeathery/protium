"""Check the conditions of one pair of sessions. See COMPATIBILITY.md."""
import argparse
import json
import re
import sys


CONDITIONS = ("app", "game_build", "protium", "runtime", "graphics_path", "mac",
              "chip", "memory_gb", "os", "display", "resolution", "settings",
              "phase", "scene", "cache", "timing_method")
CHOICES = {
    "source": ("observed", "synthetic"),
    "phase": ("startup", "menu", "gameplay"),
    "cache": ("first", "repeat"),
    "mode": ("normal", "debug"),
    "monitoring": ("on", "off"),
    "outcome": ("completed", "failed", "interrupted"),
}
FIELDS = CONDITIONS + ("session", "source", "mode", "monitoring", "overrides",
                       "visible_output", "controls_verified", "outcome", "seconds")
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9.,_+@-]{0,95}")


def known(key, value):
    if key in CHOICES:
        return value in CHOICES[key]
    if key in ("overrides", "visible_output", "controls_verified"):
        return type(value) is bool
    if key in ("app", "game_build", "memory_gb", "seconds"):
        return type(value) is int and value > 0
    if key == "resolution":
        return isinstance(value, str) and re.fullmatch(r"[1-9]\d*x[1-9]\d*", value)
    return (isinstance(value, str) and LABEL.fullmatch(value)
            and value.lower() not in ("unknown", "none", "na", "unset", "default", "auto"))


def inspect(row):
    if not isinstance(row, dict) or set(row) - set(FIELDS):
        raise ValueError
    missing = [k for k in FIELDS if not known(k, row.get(k))
               and (k != "controls_verified" or row.get("phase") == "gameplay")]
    exclusions = [k for k, expected in (("source", "observed"), ("mode", "normal"),
                                       ("overrides", False), ("outcome", "completed"),
                                       ("visible_output", True), ("controls_verified", True))
                  if known(k, row.get(k)) and row[k] != expected
                  and (k != "controls_verified" or row.get("phase") == "gameplay")]
    if "seconds" not in missing and row["seconds"] < 90:
        exclusions.append("short_session")
    return {"missing_or_invalid": missing, "excluded": exclusions}


def compare(rows, experiment):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 2:
        raise ValueError
    checks = [inspect(row) for row in rows]
    differences = []
    if len(rows) == 1:
        differences.append("missing_peer")
    else:
        a, b = rows
        differences.extend(k for k in CONDITIONS if a.get(k) != b.get(k))
        if a.get("session") == b.get("session"):
            differences.append("duplicate_session")
        if (a.get("monitoring") != b.get("monitoring")) != (experiment == "overhead"):
            differences.append("monitoring")
    if any(c["excluded"] for c in checks):
        result = "excluded"
    elif any(c["missing_or_invalid"] for c in checks):
        result = "incomplete"
    elif differences:
        result = "trend_only" if differences == ["scene"] else "unmatched"
    else:
        result = "matched_conditions"
    return dict(experiment=experiment, result=result, checks=checks, differences=differences)


def passive(report):
    """Seed annotations without treating recorder output as a verified observation."""
    rows = []
    for run in report["runs"]:
        row = dict.fromkeys(FIELDS)
        row.update(app=report["app"], protium=run["protium"], seconds=run["session_seconds"],
                   monitoring="on")
        if run["logging"] == "detailed":
            row["mode"] = "debug"
        if run["custom_env"] is True:
            row["overrides"] = True
        if run["preflight"] or run["recorded_end"] in ("abort", "crash", "hang"):
            row["outcome"] = "failed"
        rows.append({k: v if known(k, v) else None for k, v in row.items()})
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--passive", action="store_true", help="seed rows from benchmark --json")
    parser.add_argument("--experiment", choices=("repeat", "overhead"), default="repeat")
    args = parser.parse_args()
    try:
        data = json.load(sys.stdin)
        rows = passive(data) if args.passive else data
        result = compare(rows, args.experiment)
        if args.passive:
            result["template"] = rows
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError):
        parser.error("Expected benchmark JSON with --passive or one or two matrix rows")
