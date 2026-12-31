"""Review public Protium work. Read GitHub through gh, never run PR code."""
from functools import lru_cache
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys

REPO = "0xLeathery/protium"
DISCUSSION = f"https://github.com/{REPO}/discussions/"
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
            data = data[part]
        yield from data["nodes"]
        if not data["pageInfo"]["hasNextPage"]:
            return
        new = data["pageInfo"]["endCursor"]
        if not new or new == cursor:
            raise ValueError("Incomplete pagination")
        cursor = new


def field(body, name):
    values = [line[len(name)+1:].strip() for line in body.splitlines()
              if line.startswith(name + ":")]
    if len(values) != 1 or not values[0]:
        raise ValueError(f"Fill in exactly one {name} line")
    return values[0]


def visible(body):
    return re.sub(r"<!--.*?(?:-->|$)", "", body or "", flags=re.S)


DIRECTIVE = re.compile(
    r"\b(?:clos(?:e[sd]?|ing)|fix(?:es|ed)?|resolv(?:e[sd]?))"
    r"\s*:?\s*(?:#\d|[\w.-]+/[\w.-]+#\d|https://github\.com/[\w.-]+/[\w.-]+/issues/\d)", re.I)
INVALID = re.compile(
    r"^(?:pending|todo|tbd|n/a|not (?:verified|tested|run)|awaiting|unverified|none|"
    r"not applicable|placeholder|later|unknown)\b|^<", re.I)


def required(body, name):
    value = field(body, name)
    if len(re.findall(r"\w", value)) < 8 or INVALID.search(value):
        raise ValueError(f"Provide specific {name} evidence")
    if name in ("Acceptance", "Justification") and re.search(
            r"(?i)\b(?:unmet|not met|not satisfied|no (?:engineering )?(?:rationale|justification|criteria|reason)|"
            r"(?:rationale|justification|criteria) (?:is |are )?(?:pending|incomplete|to be determined|missing|absent|unavailable|undefined|unspecified|unknown|not defined|not provided))\b", value):
        raise ValueError(f"Provide substantive {name} evidence")
    # Check the declared outcome. Substantive evidence is judged by a reviewer.
    if name == "Verified":
        if not value.startswith("PASS - ") or len(re.findall(r"\w", value[7:])) < 8 or INVALID.search(value[7:]):
            raise ValueError("Use Verified: PASS - test and observed result after verification")
        # A human compares the test and its observed result against the change.
        # Use a single machine-readable format if the summary includes counts.
        evidence = value[7:]
        counts = re.match(r"([1-9]\d*)/([1-9]\d*) passed - ", evidence)
        if counts:
            if counts[1] != counts[2]:
                raise ValueError("Report the complete successful run")
            evidence = evidence[counts.end():]
        evidence = re.sub(r"(?i)\b(?:zero|no|0)\s+(?:(?:tests?|checks?)\s+)?(?:errors?|failures?|failed|skipped)\b", "clean", evidence)
        if re.search(r"(?i)\bexit code\s+(?!0\b)", evidence):
            raise ValueError("Verification must finish successfully")
        summary = re.sub(r"(?i)\b(?:HTTP(?: status)?|macOS|exit code|port)\s+\d+\b", "value", evidence)
        if (len(re.findall(r"\w", evidence)) < 8 or INVALID.search(evidence)
                or re.search(r"(?<![\w.])\d+(?![\w.])", summary)):
            raise ValueError("Describe the observed result. Give totals as PASS - N/N passed - result")
        if re.search(r"(?i)\b(?:(?:tests?|suite|runner|checks?|verification) (?:all )?(?:crash(?:es|ed)?|broke|hangs?|hung|stalled|terminated|died)|"
                     r"(?:only|just|less than|fewer than|all but) (?:a )?(?:half|some|part|one|two|three|a few|most|several)|"
                     r"partial(?:ly)?|not all|not (?:completed|finished|started|run|executed|performed|tested|verified|successful|pass(?:ed)?)|"
                     r"(?:did not|didn.t|could not|couldn.t) (?:pass|run|succeed|complete|execute|start|finish)|never (?:finished|completed|ran|executed|performed|started|run|tested)|(?:no|zero) (?:tests?|checks?|assertions?|cases?|suites?)|zero of|none of|timed out|timeouts?|"
                     r"(?:regression|problem|defect|failure|bug|crash) (?:still )?(?:persists?|present)|still broken|regressed|aborted|cancell?ed|"
                     r"errors?|fail(?:s|ed|ing|ures?)?|untested|skipped|unsuccessful|unverified|"
                     r"pending|incomplete|inconclusive)\b", evidence):
            raise ValueError("Resolve failed or pending verification")
    return value


def reference(body):
    choices = [x for x in ("Issue", "Justification") if re.search("^"+x+":", body, re.M)]
    if len(choices) != 1:
        raise ValueError("Supply one Issue or Justification")
    if choices[0] == "Justification":
        reason = required(body, "Justification")
        if re.search(r"(?i)(?:https://github\.com/0xLeathery/protium/issues/\d+|#\d+)", body):
            raise ValueError("Use Issue for linked work or describe a standalone rationale")
        return " ".join(re.findall(r"\w+", reason.casefold()))
    link = field(body, "Issue")
    match = re.fullmatch(r"(?:#|https://github\.com/0xLeathery/protium/issues/)([1-9]\d*)", link)
    if not match:
        raise ValueError("Reference a Protium issue using #NUMBER or its URL")
    for line in body.splitlines():
        if re.match(r"(?i)^\s*(?:[-*]\s*)?(?:related to|refs?|issues?|references?)\b", line):
            links = re.findall(r"(?i)(?:(?<![\w/])#|0xLeathery/protium#|https://github\.com/0xLeathery/protium/issues/)(\d+)", line)
            if set(links) - {match[1]}:
                raise ValueError("Specify a single issue for this change")
    return "#" + match[1]


def read_api(path):
    return json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{REPO}/{path}"], timeout=60))


def check(body, pr=None, pulls=None):
    body = visible(body)
    if pr and (pr["state"] != "open" or pr["draft"]):
        raise ValueError("Submit a verified, open non-draft PR")
    if DIRECTIVE.search(body) or re.search(
            r"(?im)^\s*(?:hold (?:merge|for verification)|keep this PR open pending)\b", body):
        raise ValueError("Remove closing directives and resolve outstanding holds")
    if field(body, "Status") != "Testing":
        raise ValueError("Submit for Testing after local verification")
    key = reference(body)
    for name in ("Problem", "Solution", "Acceptance", "Verified"):
        required(body, name)
    if key.startswith("#"):
        issue = read_api("issues/" + key[1:])
        if ("pull_request" in issue or issue["state"] != "open" or
                issue["html_url"] != f"https://github.com/{REPO}/issues/{key[1:]}"):
            raise ValueError("Expected a live open Protium issue")
    decision = field(body, "Discussions")
    if re.fullmatch(re.escape(DISCUSSION) + r"[1-9][0-9]*(?:#discussioncomment-\d+)?", decision):
        number = decision.split("#")[0].split("/")[-1]
        if not any(str(t["number"]) == number for t in pages(THREADS, ("repository", "discussions"))):
            raise ValueError("Discussion was not found")
    elif decision != "Roundup" and not re.fullmatch(r"(?:None|Planned) - \S.{8,}\S", decision):
        raise ValueError("Use Roundup, link a Protium discussion or give a reason after 'None - ' or 'Planned - '")
    for other in open_pulls() if pulls is None else pulls:
        if pr and other["number"] == pr["number"]:
            continue
        text = visible(other.get("body"))
        try:
            same = reference(text) == key
        except ValueError:
            # A malformed earlier submission still reserves its stated rationale.
            reasons = re.findall(r"(?im)^Justification:\s*(.+)$", text)
            same = not key.startswith("#") and any(
                " ".join(re.findall(r"\w+", reason.casefold())) == key for reason in reasons
            )
        if key.startswith("#") and re.search(
                r"(?i)\b(?:clos(?:e[sd]?|ing)|fix(?:es|ed)?|resolv(?:e[sd]?))\s*:?\s*"
                r"(?:(?:0xLeathery/protium)?#|https://github\.com/0xLeathery/protium/issues/)"
                + key[1:] + r"\b", text):
            same = True
        if key.startswith("#"):
            for line in text.splitlines():
                if re.match(r"(?i)^\s*(?:[-*]\s*)?(?:related to|refs?|issue|references?)\b", line):
                    if re.search(r"(?i)(?:(?<![\w/])#|0xLeathery/protium#|https://github\.com/0xLeathery/protium/issues/)"
                                 + key[1:] + r"\b", line):
                        same = True
        if same:
            raise ValueError(f"Check duplicate work with PR #{other['number']}")
        if key.startswith("#"):
            if not (other.get("head") or {}).get("sha"):
                raise ValueError("Refresh incomplete duplicate evidence")
            if int(key[1:]) in closing_targets(other):
                raise ValueError(f"Check duplicate work with PR #{other['number']}")
    if pr:
        check_links(pr)


def closing_targets(other):
    return reference_inventory(other["number"], other["head"]["sha"])


@lru_cache(maxsize=None)
def reference_inventory(number, sha):
    other = {"number": number, "head": {"sha": sha}}
    # GitHub accounts for relationships established outside the PR description.
    query = """query($n:Int!){repository(owner:"0xLeathery",name:"protium"){
     pullRequest(number:$n){headRefOid commits{totalCount} closingIssuesReferences(first:100){
        pageInfo{hasNextPage} nodes{number repository{nameWithOwner}}}}}}"""
    result = json.loads(subprocess.check_output(
        ["gh", "api", "graphql", "-f", "query=" + query, "-F", f"n={other['number']}"], timeout=60))
    pr = result["data"]["repository"]["pullRequest"]
    links = pr["closingIssuesReferences"]
    if result.get("errors") or pr["headRefOid"] != other["head"]["sha"] or links["pageInfo"]["hasNextPage"]:
        raise ValueError("Refresh incomplete duplicate evidence")
    numbers = {i["number"] for i in links["nodes"] if i["repository"]["nameWithOwner"] == REPO}
    result = subprocess.check_output(["gh","api","--paginate","--slurp",
        f"repos/{REPO}/pulls/{other['number']}/commits?per_page=100"],timeout=120)
    commits = [c for page in json.loads(result) for c in page]
    if not commits or len(commits) != pr["commits"]["totalCount"] or commits[-1]["sha"] != other["head"]["sha"]:
        raise ValueError("Incomplete duplicate commit evidence")
    for c in commits:
        text = c["commit"]["message"]
        numbers.update(int(n) for n in re.findall(
            r"(?i)\b(?:clos(?:e[sd]?|ing)|fix(?:es|ed)?|resolv(?:e[sd]?))\s*:?\s*"
            r"(?:(?:0xLeathery/protium)?#|https://github\.com/0xLeathery/protium/issues/)(\d+)", text))
    return numbers


def check_links(pr):
    # Check GitHub's own closing links as well as commit messages.
    query = """query($n:Int!){repository(owner:"0xLeathery",name:"protium"){
     pullRequest(number:$n){headRefOid closingIssuesReferences(first:1){totalCount}}}}"""
    data = json.loads(subprocess.check_output(
        ["gh", "api", "graphql", "-f", "query=" + query, "-F", f"n={pr['number']}"], timeout=60))
    row = data["data"]["repository"]["pullRequest"]
    if data.get("errors") or row["headRefOid"] != pr["head"]["sha"] or row["closingIssuesReferences"]["totalCount"]:
        raise ValueError("PR changed or has automatic closing links")
    result = subprocess.check_output(["gh", "api", "--paginate", "--slurp",
        f"repos/{REPO}/pulls/{pr['number']}/commits?per_page=100"], timeout=120)
    commits = [c for page in json.loads(result) for c in page]
    if (len(commits) != pr["commits"] or not commits or commits[-1]["sha"] != pr["head"]["sha"]
            or any(DIRECTIVE.search(c["commit"]["message"]) for c in commits)):
        raise ValueError("Incomplete commit evidence or closing directive")


def open_pulls():
    output = subprocess.check_output(
        ["gh", "api", "--paginate", "--slurp", f"repos/{REPO}/pulls?state=open&per_page=100"],
        timeout=120)
    for page in json.loads(output):
        yield from page


def review(threads):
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
    mode.add_argument("--prepare", type=argparse.FileType("r", encoding="utf-8"),
                      help="Check a proposed PR body against open PRs before opening it")
    args = parser.parse_args()
    if os.getenv("GITHUB_ACTIONS") and not os.getenv("GH_TOKEN"):
        raise ValueError("Missing GitHub read access")
    if args.prepare is not None:
        with args.prepare as stream:
            body = stream.read()
        check(body)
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
    pulls = list(open_pulls())
    threads = list(pages(THREADS, ("repository", "discussions")))
    print(f"Reviewed {len(pulls)} PRs and {len(threads)} discussions.")
    now = dt.datetime.now(dt.timezone.utc)
    findings = list(review(threads))
    for pull in pulls:
        number = pull["number"]
        try:
            pr = read_api(f"pulls/{number}")
            check(pr["body"], pr, pulls)
        except (subprocess.SubprocessError, KeyError, TypeError, json.JSONDecodeError):
            findings.append(f"PR #{number} needs review: GitHub evidence incomplete")
        except ValueError as error:
            findings.append(f"PR #{number} needs review: {error}")
    for note in recent_work(now):
        print("- " + note)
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
