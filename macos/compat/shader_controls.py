# SPDX-License-Identifier: GPL-3.0-or-later
"""Player choices and launch policy. Only the worker can validate or prepare inputs."""
import fcntl
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import time

WORKER = Path(__file__).resolve().parent.parent / "shader_worker.py"
UNAVAILABLE = "No verified shader inputs are available. You can still play."
ERROR = "Shader preparation is unavailable. You can still play."
DEFAULTS = ("off", "ask")
ACTIONS = ("status", "auto", "manual", "resume", "pause")


def valid(scope, values):
    extra = () if scope == "global" else ("inherit",)
    return (isinstance(values, list) and len(values) == 2 and
            values[0] in ("on", "off") + extra and values[1] in ("ask", "play", "wait") + extra)


def preferences(host):
    path = os.path.join(host["HOME_DIR"], "shader-settings.json")
    try:
        with host["private_file"](path) as stream:
            data = json.load(stream)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or any(not re.fullmatch(r"global|[1-9][0-9]{0,9}", k)
                                        or not valid(k, v) for k, v in data.items()):
        raise ValueError
    return data


def save(host, app, values):
    if not valid("global", values[:2]) or not valid(str(app), values[2:]):
        raise ValueError
    with host["mapping_lock"]():
        data = preferences(host)
        data["global"] = values[:2]
        if values[2:] == ["inherit", "inherit"]:
            data.pop(str(app), None)
        else:
            data[str(app)] = values[2:]
        root = Path(host["HOME_DIR"])
        with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as tmp:
            json.dump(data, tmp)
        try:
            os.replace(tmp.name, root / "shader-settings.json")
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def choices(data, app):
    defaults = data.get("global", list(DEFAULTS))
    own = data.get(str(app), ["inherit", "inherit"])
    auto, launch = (a if b == "inherit" else b for a, b in zip(defaults, own))
    return dict(values=defaults + own, automatic=auto == "on", launch=launch)


def unavailable(reason=ERROR):
    return dict(state="unavailable", reason=reason, pending=0, completed=0, resume_required=False)


def checked(result):
    state = result["state"]
    if (state not in ("pending", "busy", "paused", "complete", "unavailable", "error")
            or any(type(result[k]) is not int or result[k] < 0 for k in ("pending", "completed"))
            or type(result.get("resume_required", False)) is not bool):
        raise ValueError
    if state in ("error", "unavailable"):
        if state == "unavailable" and isinstance(result.get("reason"), str) and result["reason"]:
            return unavailable(result["reason"])
        return unavailable(UNAVAILABLE if state == "unavailable" else ERROR)
    if (state == "complete") != (result["pending"] == 0):
        raise ValueError
    reason = {"complete": "Known work finished. New shaders may still compile during play.",
              "busy": "Shader preparation is in progress.",
              "pending": "Known shader work remains.",
              "paused": "Shader preparation paused."}[state]
    if state == "paused" and isinstance(result.get("reason"), str) and result["reason"]:
        reason = result["reason"]
    return dict(state=state, reason=reason, pending=result["pending"], completed=result["completed"],
                resume_required=result.get("resume_required", False), manual=result.get("manual") is True)


def install(host, app):
    lib, state = host["app_state"](app)
    folder = next((v for k, v in state or [] if k == "installdir" and isinstance(v, str)), "")
    if not lib or not folder or Path(folder).name != folder or folder in (".", ".."):
        raise ValueError
    path = Path(lib) / "steamapps/common" / folder
    if not path.is_dir():
        raise ValueError
    return str(path)


def annotate(host, games):
    """Read-only inventory for the window and menu. Never schedule work from app-state."""
    try:
        data = preferences(host)
    except (OSError, ValueError):
        data = None
    try:
        worker = runpy.run_path(str(WORKER)) if WORKER.is_file() else {}
        inventory = worker.get("inventory")
        supported = worker.get("SUPPORTED_APPS", ())
    except (Exception, SystemExit):
        inventory, supported = None, ()
    for game in games:
        if game["runs_as"] != "windows":
            continue
        app = game["app"]
        try:
            if app in supported or app == 5283790:
                job = checked(inventory(app, install(host, app))) if inventory else unavailable()
            else:
                job = unavailable(UNAVAILABLE)
        except (Exception, SystemExit):
            job = unavailable()
        if data is None:
            game["shaders"] = unavailable("Couldn’t read shader preferences. You can still play.")
        else:
            game["shaders"] = dict(job, **choices(data, app))


def request(app, folder, action):
    # A wedged provider must not hold Steam indefinitely. Only the worker
    # owns admission, locking, compatible inputs and atomic publication.
    if not WORKER.is_file():
        return unavailable()
    try:
        call = subprocess.run([sys.executable, "-IB", __file__, str(app), folder, action],
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=3, check=True)
        return checked(json.loads(call.stdout))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        return unavailable()


def external_power():
    try:
        state = subprocess.check_output(["/usr/bin/pmset", "-g", "batt"], timeout=2, text=True)
        return state.startswith("Now drawing from 'AC Power'")
    except (OSError, subprocess.SubprocessError):
        return False


DIALOG = """
on run argv
    set response to display dialog (item 1 of argv) with title "Protium" buttons {"Play Now", item 2 of argv} default button "Play Now" giving up after (item 3 of argv as integer)
    if gave up of response then return "timeout"
    return button returned of response
end run"""


def ask(message, button, seconds, advance=None):
    # Process bounded units while the player can still choose Play Now.
    # Never leave our own dialog open after a job completes.
    try:
        with subprocess.Popen(["/usr/bin/osascript", "-e", DIALOG, message, button, str(seconds)],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as dialog:
            try:
                deadline = time.monotonic() + seconds + 2
                while advance and dialog.poll() is None and time.monotonic() < deadline:
                    if not advance():
                        return "refresh"
                response, _ = dialog.communicate(timeout=max(0.1, deadline - time.monotonic()))
                if not dialog.returncode and response.strip() in (button, "timeout", "Play Now"):
                    return response.strip()
            finally:
                if dialog.poll() is None:
                    dialog.kill()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def launch(app, policy, call):
    job = call("status")
    if not job["pending"]:
        return job["reason"]
    warning = f"Steam app {app} has unfinished shaders. Playing now may cause stuttering."
    wait = "Wait for Preparation"
    if policy == "ask" or (policy == "wait" and not external_power()):
        warning += " Waiting may use battery power."
        if ask(warning, wait, 30) != wait:
            policy = "play"
    if policy == "play":
        call("pause")
        return "Playing now with remaining shader work."
    # Explicit Wait also confirms battery use for this request only.
    best = job["completed"]
    last_progress = time.monotonic()
    job = call("manual")

    def advance():
        nonlocal job
        job = call("auto")
        return job["state"] == "pending"

    while job["pending"]:
        if job["completed"] > best:
            best, last_progress = job["completed"], time.monotonic()
        resume = job["resume_required"]
        stalled = time.monotonic() - last_progress >= 60
        message = job["reason"] + f" {job['completed']} known entries prepared."
        if stalled:
            message += " No new work has finished for a minute."
        button = "Resume" if resume else "Keep Waiting"
        tick = advance if job["state"] == "pending" and not resume else None
        response = ask(message + " New shaders may still compile during play.", button, 10, tick)
        if response in ("Play Now", None) or (response == "timeout" and stalled and job["completed"] <= best):
            break
        if response == "refresh":
            continue
        if stalled:
            last_progress = time.monotonic()
        job = call("resume" if resume and response == button else "auto")
    else:
        return job["reason"]
    call("pause")
    return "Continuing normal launch before preparation finished."


def command(host, args):
    if len(args) < 2 or not re.fullmatch(r"[1-9][0-9]{0,9}", args[0]):
        raise ValueError
    app, action = int(args[0]), args[1]
    if action == "save":
        save(host, app, args[2:])
        return
    if len(args) != 2 or action not in ACTIONS + ("launch",):
        raise ValueError
    config = choices(preferences(host), app)
    folder = install(host, app)

    def call(which):
        if which in ("manual", "resume", "auto") and host["running_games"]():
            return request(app, folder, "pause")
        return request(app, folder, which)

    if action == "launch":
        root = Path(host["HOME_DIR"])
        root.mkdir(exist_ok=True, parents=True, mode=0o700)
        with host["private_file"](str(root / f"shader-launch-{app}.lock"), create=True) as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print("launch-already-pending")
                return
            print(launch(app, config["launch"], call))
    elif action == "auto" and not config["automatic"] and not call("status").get("manual"):
        return
    else:
        print(call(action)["reason"])


if __name__ == "__main__":
    _, app, folder, action = sys.argv
    if action not in ACTIONS:
        raise SystemExit(2)
    worker = runpy.run_path(str(WORKER))
    print(json.dumps(worker["command"](int(app), folder, action)))
