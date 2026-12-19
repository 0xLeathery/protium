"""Convert active drafts on Protium's four public boards. Dry run by default."""
import argparse
import datetime
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

OWNER = "0xLeathery"
REPO = OWNER + "/protium"
REPO_ID = "R_kgDOV5Xn1g"
BOARDS = {
    6: "PVT_kwHOAWPdaM4BwYrZ",
    7: "PVT_kwHOAWPdaM4BwYrb",
    8: "PVT_kwHOAWPdaM4BwYrc",
    9: "PVT_kwHOAWPdaM4BwYrd",
}
CONTEXT = """
  viewer { login }
  repository(owner:"0xLeathery",name:"protium") { id nameWithOwner hasIssuesEnabled isArchived }
"""
BOARD = """
  id number public closed owner { ... on User { login } }
  repositories(first:100) { nodes { id } }
"""
ITEM = """
  id isArchived
  status:fieldValueByName(name:"Status") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
  content { __typename ... on DraftIssue { id } ... on Issue { number repository { id } } }
"""
SCAN = """query($board:ID!, $cursor:String) {
""" + CONTEXT + """
  node(id:$board) { ... on ProjectV2 {
""" + BOARD + """
    items(first:100,after:$cursor) { pageInfo { hasNextPage endCursor }
      nodes { """ + ITEM + """ }
    }
  } }
}"""
CHECK = """query($item:ID!) {
""" + CONTEXT + """
  node(id:$item) { ... on ProjectV2Item {
    project { """ + BOARD + """ }
""" + ITEM + """
  } }
}"""
CONVERT = """mutation($item:ID!, $repo:ID!) {
  convertProjectV2DraftIssueItemToIssue(input:{itemId:$item,repositoryId:$repo}) {
    item { """ + ITEM + """ }
  }
}"""


def api(query, **variables):
    # Use the signed-in CLI account, never a token inherited from a shell or CI.
    payload = json.dumps({"query": query, "variables": variables})
    result = subprocess.run(["/opt/homebrew/bin/gh", "api", "--hostname", "github.com",
                             "graphql", "--input", "-"], input=payload, text=True,
                            capture_output=True, timeout=35,
                            env={"HOME": str(Path.home()), "PATH": "/usr/bin:/bin"})
    if result.returncode:
        raise RuntimeError("GitHub CLI failed. Check connectivity, login and project access.")
    response = json.loads(result.stdout)
    if response.get("errors") or not response.get("data"):
        raise RuntimeError("Incomplete GitHub response")
    return response["data"]


def validate(data, board, number):
    repo = data["repository"]
    if (data["viewer"]["login"] != OWNER or repo["id"] != REPO_ID or
            repo["nameWithOwner"] != REPO or not repo["hasIssuesEnabled"] or repo["isArchived"] or
            board["id"] != BOARDS[number] or board["number"] != number or
            board["owner"]["login"] != OWNER or not board["public"] or board["closed"] or
            not any(r["id"] == REPO_ID for r in board["repositories"]["nodes"])):
        raise RuntimeError("Unexpected account, repository or project configuration")


def eligible(item):
    return (item["isArchived"] is False and item["content"]["__typename"] == "DraftIssue"
            and (item["status"] or {}).get("name") == "In Progress")


def scan(number):
    cursor = None
    while True:
        data = api(SCAN, board=BOARDS[number], cursor=cursor)
        validate(data, data["node"], number)
        page = data["node"]["items"]
        yield from page["nodes"]
        info = page["pageInfo"]
        if not info["hasNextPage"]:
            return
        if not info["endCursor"] or info["endCursor"] == cursor:
            raise RuntimeError("Incomplete project pagination")
        cursor = info["endCursor"]


def sync(apply, report):
    # Finish paging before any conversion. Avoid converting a card moved meanwhile.
    candidates = []
    for number in BOARDS:
        rows = list(scan(number))
        report["boards"][number] = len(rows)
        candidates.extend((number, item) for item in rows if eligible(item))
    report["eligible"] = len(candidates)
    if not apply:
        return
    for number, old in candidates:
        data = api(CHECK, item=old["id"])
        live = data["node"]
        if not live or not eligible(live) or live["project"]["id"] != BOARDS[number]:
            continue
        validate(data, live["project"], number)
        if live["id"] != old["id"] or live["content"]["id"] != old["content"]["id"]:
            continue
        # GitHub converts the same project item. Never create a standalone issue
        # or retry an ambiguous mutation without scanning the live state again.
        result = api(CONVERT, item=live["id"], repo=REPO_ID)
        item = result["convertProjectV2DraftIssueItemToIssue"]["item"]
        content = item["content"]
        if (item["id"] != live["id"] or content["__typename"] != "Issue" or
                content["repository"]["id"] != REPO_ID or item["status"] != live["status"]):
            raise RuntimeError("Check conversion result on project %d" % number)
        report["converted"].append(content["number"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report = dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  apply=args.apply, boards={}, converted=[], ok=False)
    try:
        if args.apply:
            lock = (Path.home() / "Library/Application Support/ProtiumProjectSync/sync.lock")
            lock.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            handle = lock.open("a")
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        sync(args.apply, report)
        report["ok"] = True
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        report["error"] = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
    text = json.dumps(report, sort_keys=True)
    if args.report:
        tmp = args.report.with_suffix(".tmp")
        tmp.write_text(text + "\n")
        os.replace(tmp, args.report)
    print(text)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
