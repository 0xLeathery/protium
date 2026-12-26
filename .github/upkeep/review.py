"""Review public Protium work. Read GitHub through gh, never run PR code."""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys

REPO = "0xLeathery/protium"
BOARDS = dict(G=6, C=7, A=8, R=9)
ACTIVE = ("In Progress", "Testing", "Awaiting verification")
KEY = r"[GCAR][1-9][0-9]*"
# Existing delivery links recognised only during the transition. New repository
# issues cannot satisfy the project check. Archived and closed items are excluded.
LEGACY = {"G2": 67, "G3": 68, "G4": 69, "G5": 70, "G6": 71, "G7": 72,
          "G8": 84, "G9": 77, "C2": 85, "A5": 88, "R1": 89, "R7": 64}
DISCUSSION = f"https://github.com/{REPO}/discussions/"
ITEMS = """
user(login:"0xLeathery"){projectV2(number:%d){
 public closed items(first:50,after:$cursor){
 pageInfo{hasNextPage endCursor}
 nodes{isArchived updatedAt databaseId
 status:fieldValueByName(name:"Status"){... on ProjectV2ItemFieldSingleSelectValue{name}}
 content{__typename ... on DraftIssue{title body} ... on Issue{title body url state} ... on PullRequest{title body}}}
}}}"""
THREADS = """
repository(owner:"0xLeathery",name:"protium"){discussions(first:50,after:$cursor){
 pageInfo{hasNextPage endCursor}
 nodes{number closed isAnswered category{slug isAnswerable} authorAssociation
 comments{totalCount}}
}}"""


def pages(query, path):
    cursor = None
    while True:
        args = ["gh", "api", "graphql", "-f", "query=query($cursor:String){" + query + "}"]
        if cursor:
            args.extend(["-f", "cursor=" + cursor])
        result = json.loads(subprocess.check_output(args, timeout=60))
        if result.get("errors"):
            raise ValueError("Incomplete GitHub response")
        data = result["data"]
        for part in path:
            if part == "items" and (not data["public"] or data["closed"]):
                raise ValueError("Expected an open public project")
            data = data[part]
        yield from data["nodes"]
        if not data["pageInfo"]["hasNextPage"]:
            return
        new = data["pageInfo"]["endCursor"]
        if not new or new == cursor:
            raise ValueError("Incomplete pagination")
        cursor = new


def task_url(key, item_id):
    if type(item_id) is not int or item_id <= 0:
        raise ValueError("Missing project item ID")
    return f"https://github.com/users/0xLeathery/projects/{BOARDS[key[0]]}?pane=issue&itemId={item_id}"


def projects(only=None, issues=None):
    rows = {}
    for prefix, board in BOARDS.items():
        if only and prefix != only:
            continue
        for item in pages(ITEMS % board, ("user", "projectV2", "items")):
            if item["isArchived"]:
                continue
            content = item["content"] or {}
            match = re.match(r"^\[(" + prefix + r"[1-9][0-9]*)\]", content.get("title", ""))
            if not match or match[1] in rows:
                raise ValueError(f"Check missing or duplicate project keys on board {board}")
            if issues is not None:
                if content.get("__typename") == "DraftIssue":
                    issues[match[1]] = task_url(match[1], item["databaseId"])
                elif content.get("state") == "OPEN":
                    # Preserve strict validation of pre-migration issue links.
                    issues[match[1]] = content["url"]
            rows[match[1]] = ((item["status"] or {}).get("name"), item["updatedAt"],
                              content["body"] or "")
    return rows


def field(body, name):
    values = [line[len(name)+1:].strip() for line in body.splitlines()
              if line.startswith(name + ":")]
    if len(values) != 1 or not values[0]:
        raise ValueError(f"Fill in exactly one {name} line")
    return values[0]


def visible(body):
    return re.sub(r"<!--.*?(?:-->|$)", "", body or "", flags=re.S)


def check(body, pr=None):
    body = visible(body)
    key = field(body, "Project")
    if not re.fullmatch(KEY, key):
        raise ValueError("Use a project key such as G1")
    state = field(body, "Status")
    if state not in ACTIVE:
        raise ValueError("Use In Progress, Testing or Awaiting verification")
    decision = field(body, "Discussions")
    if re.fullmatch(re.escape(DISCUSSION) + r"[1-9][0-9]*(?:#discussioncomment-\d+)?", decision):
        number = decision.split("#")[0].split("/")[-1]
        if not any(str(t["number"]) == number for t in pages(THREADS, ("repository", "discussions"))):
            raise ValueError("Discussion was not found")
    elif decision != "Roundup" and not re.fullmatch(r"(?:None|Planned) - \S.{8,}\S", decision):
        raise ValueError("Use Roundup, link a Protium discussion or give a reason after 'None - ' or 'Planned - '")
    issues = {}
    row = projects(key[0], issues).get(key)
    if not row or row[0] != state:
        raise ValueError("Project key or status does not match the live board")
    if pr is not None:
        delivery(pr, key, issues.get(key))
    print(f"Verified {key} ({state}) and Discussions decision.")


def open_pulls():
    output = subprocess.check_output(
        ["gh", "api", "--paginate", "--slurp", f"repos/{REPO}/pulls?state=open&per_page=100"],
        timeout=120)
    for page in json.loads(output):
        yield from page


def delivery(pr, key, issue_url, pulls=None):
    body = visible(pr["body"])
    if pr["state"] != "open" or pr["draft"] or field(body, "Status") != "Testing":
        raise ValueError("Keep incomplete work on the project card. Submit a non-draft PR in Testing.")
    closing = re.findall(r"(?im)^Closes #([1-9][0-9]*)[ \t]*\r?$", body)
    directives = re.findall(r"(?i)\b(?:clos(?:e[sd]?|ing)|fix(?:es|ed)?|resolv(?:e[sd]?))"
                            r":?\s+(?:#|[\w.-]+/[\w.-]+#|https://github.com/)", body)
    if issue_url and issue_url.startswith("https://github.com/users/"):
        if field(body, "Task") != issue_url or directives:
            raise ValueError("Use the live Task URL without closing repository issues")
    else:
        # Only existing issue-backed deliveries may finish during the cutover.
        if (len(closing) != 1 or str(LEGACY.get(key)) != closing[0]
                or issue_url != f"https://github.com/{REPO}/issues/{closing[0]}"
                or re.search(r"(?m)^Task:", body)):
            raise ValueError("Expected a project card or matching legacy open issue")
        if len(directives) != 1:
            raise ValueError("Only close the primary issue")
    if re.search(r"(?im)^\s*(?:hold (?:merge|for verification)|keep this PR open pending)\b", body):
        raise ValueError("Resolve outstanding verification before review")
    evidence = field(body, "Verified")
    if re.match(r"(?i)(?:pending|todo|tbd|not verified|awaiting|unverified)\b", evidence):
        raise ValueError("Summarise the verified acceptance results")
    for other in open_pulls() if pulls is None else pulls:
        if other["number"] == pr["number"]:
            continue
        text = visible(other["body"])
        if (re.search(rf"(?m)^Project:[ \t]*{key}[ \t]*\r?$", text)
                or (closing and re.search(rf"(?im)^Closes #{closing[0]}\b", text))
                or re.search(rf"(?m)^Task:[ \t]*{re.escape(issue_url)}[ \t]*\r?$", text)):
            raise ValueError(f"Consolidate work with PR #{other['number']} and rerun the check")
    print(f"Verified delivery metadata for {key} and {issue_url}.")


def audit_delivery(rows, issues, pulls):
    for key, (status, _, _) in rows.items():
        if status in ACTIVE and key not in issues:
            yield f"{key} needs a project-only task. Check the existing card."
    for pr in pulls:
        try:
            key = field(visible(pr["body"]), "Project")
            if key not in rows or rows[key][0] != "Testing":
                raise ValueError("Project missing or no longer in Testing")
            delivery(pr, key, issues.get(key), pulls)
        except ValueError as error:
            yield f"PR #{pr['number']} needs review: {error}"


def review(rows, threads, now):
    for key, (status, updated, body) in rows.items():
        age = (now - dt.datetime.fromisoformat(updated.replace("Z", "+00:00"))).days
        if status not in (*ACTIVE, "Backlog", "Ready", "Done"):
            yield f"{key} needs a status"
        if status in (*ACTIVE, "Ready"):
            if age >= (14 if status in ("Ready", "Awaiting verification") else 7):
                yield f"{key} has had no update for {age} days"
            for line in body.splitlines():
                if line.startswith("Depends on"):
                    for dep in re.findall(r"\[(" + KEY + r")\]", line):
                        if dep not in rows or rows[dep][0] != "Done":
                            yield f"{key} is waiting on {dep}"
        if status == "Awaiting verification":
            yield f"{key} needs verification"
    for t in threads:
        if t["closed"] or t["isAnswered"]:
            continue
        if t["category"]["isAnswerable"]:
            yield f"Unanswered question {DISCUSSION}{t['number']}"
        elif t["authorAssociation"] not in ("OWNER", "MEMBER", "COLLABORATOR") and not t["comments"]["totalCount"]:
            yield f"Community post without replies {DISCUSSION}{t['number']}"


def recent_work(now):
    # Include work since the previous weekly run, allowing a day for delayed runs.
    cutoff = (now - dt.timedelta(days=8)).isoformat()
    for resource, date in (("pulls?state=closed&sort=updated&direction=desc", "merged_at"),
                           ("releases?per_page=30", "published_at")):
        output = subprocess.check_output(["gh", "api", "--paginate", "--slurp",
                                          f"repos/{REPO}/{resource}"], timeout=120)
        for page in json.loads(output):
            for item in page:
                if not item.get(date) or item[date] < cutoff:
                    continue
                if date == "published_at":
                    yield f"Check Announcements for release {item['html_url']}"
                elif re.search(r"^Discussions: Planned - ", item["body"] or "", re.M):
                    yield f"Check promised Discussions follow-up for PR #{item['number']}"


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pr", type=int)
    mode.add_argument("--task", help="Print the live project-only card URL for a key")
    mode.add_argument("--prepare", type=argparse.FileType("r", encoding="utf-8"),
                      help="Check a proposed PR body against live tasks before opening it")
    args = parser.parse_args()
    if os.getenv("GITHUB_ACTIONS") and not os.getenv("GH_TOKEN"):
        raise ValueError("Missing PROTIUM_PROJECTS_READ")
    if args.task is not None:
        if not re.fullmatch(KEY, args.task):
            raise ValueError("Invalid project key")
        targets = {}
        projects(args.task[0], targets)
        target = targets.get(args.task, "")
        if not target.startswith("https://github.com/users/"):
            raise ValueError("No live project-only card for this key")
        print(target)
        return
    if args.prepare is not None:
        with args.prepare as stream:
            body = stream.read()
        check(body, dict(number=None, state="open", draft=False, body=body))
        return
    if args.pr is not None:
        if args.pr < 1:
            raise ValueError("Expected a positive PR number")
        pr = json.loads(subprocess.check_output(
            ["gh", "api", f"repos/{REPO}/pulls/{args.pr}"], timeout=60))
        if os.getenv("EXPECTED_HEAD") and pr["head"]["sha"] != os.environ["EXPECTED_HEAD"]:
            raise ValueError("PR head changed")
        if os.getenv("VERIFY_PR_EVENT") == "1":
            with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as stream:
                event = json.load(stream)["pull_request"]
            if (event["number"] != args.pr or event["body"] != pr["body"]
                    or event["head"]["sha"] != pr["head"]["sha"]
                    or event["base"]["sha"] != pr["base"]["sha"]):
                raise ValueError("PR changed since the triggering event")
        check(pr["body"], pr)
        return
    issues = {}
    rows = projects(issues=issues)
    threads = list(pages(THREADS, ("repository", "discussions")))
    print(f"Reviewed {len(rows)} items on four boards and {len(threads)} discussions.")
    now = dt.datetime.now(dt.timezone.utc)
    findings = list(review(rows, threads, now))
    for key, target in issues.items():
        if target.startswith(f"https://github.com/{REPO}/issues/"):
            findings.append(f"{key} is still backed by a repository issue. Migrate its history.")
    findings.extend(audit_delivery(rows, issues, list(open_pulls())))
    for note in recent_work(now):
        print("- " + note)
    if os.getenv("TOKEN_EXPIRY"):
        left = (dt.date.fromisoformat(os.environ["TOKEN_EXPIRY"]) - dt.date.today()).days
        if left <= 14:
            findings.append(f"Renew PROTIUM_PROJECTS_READ within {left} days")
    for finding in findings:
        print("- " + finding)
    print("Review recent releases, game reports and implemented Ideas for follow-up.")
    if findings:
        print("Follow-up required. See the items above.")
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except (subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
        sys.exit(str(error) if isinstance(error, ValueError) else "GitHub review incomplete")
