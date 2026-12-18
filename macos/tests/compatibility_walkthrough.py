"""Run a disposable reference scenario twice. No client, game or subprocess."""
# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import runpy
import tempfile

checker = runpy.run_path(str(Path(__file__).resolve().parents[1] / "compat/check.py"))


def collect(metadata, observe):
    """The adapter returns an observation per step. Stop at the first unmet condition."""
    steps = []
    record = dict(metadata, steps=steps)
    checker["evaluate"](record)
    for stage in checker["STAGES"]:
        step = dict(observe(stage), stage=stage)
        steps.append(step)
        checker["evaluate"](record)
        if step["status"] != "pass":
            break
    return record


def walkthrough(failed_stage=None):
    with tempfile.TemporaryDirectory() as folder:
        build = Path(folder) / "build"
        running = Path(folder) / "running"
        save = Path(folder) / "progress"

        def observe(stage):
            if stage == failed_stage:
                return dict(status="fail", observed="Injected failure")
            if stage == "install":
                build.write_text("fixture")
                ok = build.read_text() == "fixture"
            elif stage in ("launch", "relaunch"):
                ok = build.exists() and not running.exists()
                if stage == "relaunch":
                    ok = ok and save.read_text() == "checkpoint"
                running.touch(exist_ok=False)
            elif stage == "gameplay":
                save.write_text("checkpoint")
                # This confirmation belongs only to the scripted simulation.
                return dict(status="pass" if running.exists() else "fail",
                            observed="Simulated input and render checkpoint", tester_confirmed=True)
            else:
                running.unlink()
                ok = not running.exists()
            return dict(status="pass" if ok else "fail", observed="Fixture state matched" if ok else "State mismatch")

        return collect(dict(source="synthetic", game="Fixture", game_build="1", protium="test",
                            mac="Simulated Mac", os="Simulated OS", scenario="checkpoint", settings="default"), observe)


if __name__ == "__main__":
    print(json.dumps([walkthrough(), walkthrough()], indent=2))
