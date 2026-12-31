"""Publish only the trusted base workflow's project review, on its exact PR head."""
import json
import os
import re
import subprocess
import sys

REPO = "0xLeathery/protium"
NAME = "project-review"
ACTIONS = 15368


def api(method, path, **data):
    args = ["gh", "api", "--hostname", "github.com", "--method", method, f"repos/{REPO}/{path}"]
    if data:
        args.extend(["--input", "-"])
    return json.loads(subprocess.check_output(args, input=json.dumps(data).encode() if data else None,
                                              timeout=30))


def verify_pr(env, live):
    # Read untrusted PR text as JSON. Never interpolate it into a shell command.
    with open(env["GITHUB_EVENT_PATH"], encoding="utf-8") as stream:
        event = json.load(stream)["pull_request"]
    for pr in (event, live):
        if (pr["number"] != int(env["PR"]) or pr["state"] != "open" or pr["draft"] is not False
                or pr["head"]["sha"] != env["HEAD_SHA"] or pr["base"]["ref"] != "macos-port"
                or pr["base"]["repo"]["full_name"] != REPO):
            raise ValueError("Unexpected PR identity")
    if (event["title"] != live["title"] or event["body"] != live["body"]
            or event["base"]["sha"] != live["base"]["sha"]):
        raise ValueError("PR changed since the triggering event")


def publish(action, env):
    if (env["GITHUB_EVENT_NAME"] != "pull_request_target" or env["GITHUB_REPOSITORY"] != REPO
            or env["GITHUB_BASE_REF"] != "macos-port"):
        raise ValueError("Expected a Protium PR targeting macos-port")
    head, pr = env["HEAD_SHA"], env["PR"]
    run, attempt = env["GITHUB_RUN_ID"], env["GITHUB_RUN_ATTEMPT"]
    if not re.fullmatch("[a-f0-9]{40}", head) or not all(
            re.fullmatch("[1-9][0-9]*", x) for x in (pr, run, attempt)):
        raise ValueError("Invalid workflow identity")
    details = f"https://github.com/{REPO}/actions/runs/{run}/attempts/{attempt}"
    identity = dict(name=NAME, head_sha=head, external_id=f"{NAME}:{pr}:{run}:{attempt}")

    def verify(check, number, conclusion=None):
        status = "completed" if conclusion else "in_progress"
        # GitHub Actions can replace the requested attempt URL with the check's own page.
        native = f"https://github.com/{REPO}/runs/{number}"
        if (type(number) is not int or number <= 0 or check["id"] != number
                or not (check.get("details_url") == details
                        or check.get("details_url") == check.get("html_url") == native)
                or check["app"]["id"] != ACTIONS or check["app"]["slug"] != "github-actions"
                or check["status"] != status or check["conclusion"] != conclusion
                or any(check[key] != value for key, value in identity.items())):
            raise ValueError("Unexpected project review check")

    if action == "start":
        check = api("POST", "check-runs", status="in_progress", details_url=details, **identity)
        verify(check, check["id"])
        with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f'check_id={check["id"]}', file=output)
        return

    if action != "finish" or not re.fullmatch("[1-9][0-9]*", env["CHECK_ID"]):
        raise ValueError("Missing project review check")
    number = int(env["CHECK_ID"])
    path = f"check-runs/{number}"
    verify(api("GET", path), number)
    result = env["RESULT"]
    if result == "success":
        verify_pr(env, api("GET", f"pulls/{pr}"))
        status = api("POST", f"statuses/{head}", context=NAME, state="success", target_url=details)
        if status["state"] != "success" or status["context"] != NAME or status["target_url"] != details:
            raise ValueError("Commit status was not confirmed")
    elif result != "failure":
        raise ValueError("Invalid project review result")

    verify(api("PATCH", path, status="completed", conclusion=result), number, result)
    verify(api("GET", path), number, result)


if __name__ == "__main__":
    publish(sys.argv[1], os.environ)
