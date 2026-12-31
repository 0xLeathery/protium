"""Review public Protium work. Read GitHub through gh, never run PR code."""
from functools import lru_cache
import argparse
import hashlib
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


SUCCESS = r"(?:pass(?:ed|ing)|succeed(?:ed|ing)|successful(?:ly)?|verified|matched|reached)"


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
        if not value.startswith("PASS - ") and not re.search(
                rf"(?i)\b{SUCCESS}\b", value):
            raise ValueError("Describe the test and its successful result")
        # A human compares the test and its observed result against the change.
        evidence = value.removeprefix("PASS - ")
        # PASS cannot turn a plan for a future run into an observation.
        if re.search(r"(?i)\b(?:will (?:be |have )?(?:test|verify|run|execute|check|pass)\w*|"
                     r"(?:testing|verification|validation|tests?|checks?|run|suite) "
                     r"(?:(?:is|are|was|were|has been|have been) )?(?:scheduled|planned|deferred|postponed|awaiting|tomorrow|due|to (?:come|follow))|"
                     r"(?:scheduled|planned|deferred|postponed|awaiting) (?:testing|verification|validation|tests?|checks?))\b", evidence):
            raise ValueError("Report an observed result, not a future test")
        if re.search(r"(?i)\b(?:plan(?:ning)?|intend(?:ing)?|expect(?:ing)?|going) to\b", evidence):
            raise ValueError("Report the observed outcome")
        if re.search(r"(?i)\b(?:[1-9]\d*|one|two|three|several|multiple)\s+(?:\w+ ){0,2}crash(?:es)?\b"
                     r"(?![ -](?:recovery|test|handling|simulation|scenario))|\bcrash(?:es)?\s*[:=]\s*[1-9]\d*\b", evidence):
            raise ValueError("Resolve reported crashes")
        # A passing test harness cannot override an observed product crash.
        # Scenario names such as "app crash recovery" are not outcomes.
        if re.search(r"(?i)\b(?:app(?:lication)?|game|launcher|Protium)\s+"
                     r"(?:(?:also|still|then|has|had|itself|[a-z]+ly)\s+)*(?:crashed|crashes)\b", evidence):
            raise ValueError("Resolve the observed application crash")
        counts = re.match(r"([1-9]\d*)/([1-9]\d*) passed - ", evidence)
        if counts:
            if counts[1] != counts[2]:
                raise ValueError("Report the complete successful run")
            evidence = evidence[counts.end():]
        evidence = re.sub(r"(?i)\b(?:zero|no|0|without)\s+(?:(?:tests?|checks?)\s+)?(?:errors?|failures?|failed|skipped)\b", "clean", evidence)
        if re.search(r"(?i)\b(?:error|failure|timeout|regression|defect|bug|crash)\b[^.;\n]*\b(?:persists?|still present|unresolved)\b", evidence):
            raise ValueError("Resolve outstanding verification failures")
        # A scenario name is not an adverse outcome. Keep any separate
        # failure, error count, timeout or negative claim in the same field.
        evidence = re.sub(r"(?i)\b(?:timeout|error|failure)[ -](?:handling|recovery|reporting|simulation|injection|path|message|dialog|state|case|scenario|regression|fallback)\b"
                          rf"(?=\s+(?:(?:tests?|checks?|cases?|scenarios?|suite)\b|{SUCCESS}\b))",
                          "scenario", evidence)
        if re.search(r"(?i)\bexit code\s+(?!0\b)", evidence):
            raise ValueError("Verification must finish successfully")
        summary = re.sub(r"(?i)\b(?:HTTP(?: status)?|macOS|exit code|port)\s+\d+\b", "value", evidence)
        # Consume durations as complete measurements before interpreting
        # integer counts, including zeroes and decimal fractions.
        summary = re.sub(r"(?i)(?<![\w/])(?:\d+(?:\.\d+)?|\.\d+)\s*"
                         r"(?:[µμunm]?s|(?:nano|micro|milli)?sec(?:ond)?s?|min(?:ute)?s?|hours?)\b",
                         "duration", summary)
        for done, total in re.findall(r"(?i)\b(\d+)\s*(?:/|(?:out )?of)\s*(\d+)\b", summary):
            if not int(done) or int(done) != int(total):
                raise ValueError("Report the complete successful run")
        # One declared run has one consistent count. Collect totals and
        # outcomes independently, in either order, including the PASS prefix.
        # Never pair counts by proximity to other numbers such as timings.
        unit = r"(?:tests?|checks?|cases?|assertions?|specs?|suites?)"
        auxiliary = r"(?:completed|finished|ran|executed|were|was|are|is|have|has|had|been|all|also|only|actually|fully|reported|marked|as)"
        summary = re.sub(rf"(?i)\b(?:{auxiliary}\s+)+(?={SUCCESS}\b)", "", summary)
        # A test can contain several assertions. Compare labels within
        # their unit and associate an unqualified result with the run.
        amounts = {}
        if counts:
            amounts["test"] = {int(counts[1])}
        named_totals = {}
        independent = not counts
        for match in re.finditer(r"\b\d+\b", summary):
            before, after = summary[:match.start()], summary[match.end():]
            # Identify the role of this quantity, not the conjunction used.
            label = re.search(
                rf"(?i)(?:\b(?:{unit}(?:\s+(?:run|executed|total))?|run|ran|executed|total|"
                rf"passed|succeeded|successful|of|from|among)(?:\s+the)?\s*[:=]?\s*|/)$", before)
            subject = re.match(rf"(?i)\s+(?:{unit}|total|executed|run|{SUCCESS})\b", after)
            if (re.search(r"(?i)\b(?:across|in|over)\s+$", before)
                    and re.match(r"(?i)\s+suites?\b", after)):
                continue
            if not (label or subject):
                continue
            named = re.match(rf"(?i)\s+({unit})\b", after)
            if not named and label:
                named = re.match(rf"(?i)({unit})\b", label[0])
            kind = named[1].lower().removesuffix("s") if named else None
            # Only different labels can establish independent successful groups.
            # Two claims about the same group still need one consistent total.
            if kind:
                named_totals.setdefault(kind, set()).add(int(match[0]))
            if kind in ("test", "case", "spec", "check"):
                kind = "test"
            amounts.setdefault(kind, set()).add(int(match[0]))
            # Distinct totals need distinct, explicitly successful suites,
            # e.g. "12 tests passed and 9 checks succeeded".
            independent &= bool(not label and re.match(rf"(?i)\s+{unit}\s+{SUCCESS}\b", after))
        # A bare outcome describes the test run even when the assertion
        # count was listed first. Without tests use the sole named unit.
        primary = "test" if "test" in amounts else next((k for k in amounts if k), None)
        if primary and None in amounts:
            amounts[primary].update(amounts.pop(None))
        independent &= all(len(values) == 1 for values in named_totals.values())
        if any(0 in values or (len(values) > 1 and not independent) for values in amounts.values()):
            raise ValueError("Report consistent totals, or describe separate runs in the testing section")
        if (len(re.findall(r"\w", evidence)) < 8 or INVALID.search(evidence)
                or re.search(rf"(?i)\b(?:tests? run\s*:\s*0|passed\s+0|0\s+(?:{unit}|{SUCCESS}))\b", summary)):
            raise ValueError("Describe the complete successful result")
        # Derive the negative check from the same outcome vocabulary.
        if re.search(rf"(?i)\b(?:not|never|no|\w+n['’]t)\s+"
                     rf"(?:(?:{auxiliary}|yet|really|quite)\s+)*{SUCCESS}\b", evidence):
            raise ValueError("Resolve failed or pending verification")
        if re.search(r"(?i)\b(?:(?:tests?|suite|runner|checks?|verification) (?:all )?(?:crash(?:es|ed)?|broke|hangs?|hung|stalled|terminated|died)|"
                     r"(?:only|just|less than|fewer than|all but) (?:a )?(?:half|some|part|one|two|three|a few|most|several)|"
                     r"partial(?:ly)?|not all|not (?:completed|finished|started|run|executed|performed|tested|verified|successful|pass(?:ed)?)|"
                     r"(?:did not|didn.t|could not|couldn.t) (?:pass|run|succeed|complete|execute|start|finish)|never (?:successful|passed|succeeded|finished|completed|ran|executed|performed|started|run|tested)|(?:no|zero) (?:tests?|checks?|assertions?|cases?|suites?)|zero of|none of|timed out|timeouts?|"
                     r"(?:regression|problem|defect|failure|bug|crash) (?:still )?(?:persists?|present)|still broken|regressed|aborted|cancell?ed|"
                     r"errors?|fail(?:s|ed|ing|ures?)?|untested|skipped|unsuccessful|unverified|"
                     r"pending|incomplete|inconclusive)\b", evidence):
            raise ValueError("Resolve failed or pending verification")
    return value


LOCAL_ISSUE = r"(?:(?<![\w/])#|(?<![\w./-])0xLeathery/protium#|https://github\.com/0xLeathery/protium/issues/)(\d+)\b"
REFERENCE_LINE = re.compile(
    rf"^\s*(?:[-*]\s*)?(?:related(?: to)?|refs?|issues?|references?)\b(?:\s*:|\s+(?={LOCAL_ISSUE}|[\w.-]+/[\w.-]+#\d+|https://github\.com/[\w.-]+/[\w.-]+/issues/\d+))", re.I)
CLOSE_LOCAL = re.compile(
    r"\b(?:clos(?:e[sd]?|ing)|fix(?:es|ed)?|resolv(?:e[sd]?))\s*:?\s*"
    r"(?:(?:0xLeathery/protium)?#|https://github\.com/0xLeathery/protium/issues/)(\d+)\b", re.I)


def mentioned_issues(text):
    return {int(n) for line in text.splitlines() if REFERENCE_LINE.match(line)
            for n in re.findall(LOCAL_ISSUE, line, re.I)}


def reference(body):
    choices = [x for x in ("Issue", "Justification") if re.search("^"+x+":", body, re.M)]
    if len(choices) != 1:
        raise ValueError("Supply one Issue or Justification")
    if choices[0] == "Justification":
        reason = required(body, "Justification")
        if re.search(LOCAL_ISSUE, reason, re.I) or mentioned_issues(body):
            raise ValueError("Use Issue for linked work or describe a standalone rationale")
        return " ".join(re.findall(r"\w+", reason.casefold()))
    link = field(body, "Issue")
    match = re.fullmatch(r"(?:#|https://github\.com/0xLeathery/protium/issues/)([1-9]\d*)", link)
    if not match:
        raise ValueError("Reference a Protium issue using #NUMBER or its URL")
    if mentioned_issues(body) - {int(match[1])}:
        raise ValueError("Specify a single issue for this change")
    return "#" + match[1]


def read_api(path):
    return json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{REPO}/{path}"], timeout=60))


def check(body, pr=None, pulls=None, *, title="", report=True):
    body = visible(body)
    if pr and (pr["state"] != "open" or pr["draft"]):
        raise ValueError("Submit a verified, open non-draft PR")
    if pr:
        title = pr["title"]
    if DIRECTIVE.search(body) or DIRECTIVE.search(title) or re.search(
            r"(?im)^\s*(?:hold (?:merge|for verification)|keep this PR open pending)\b", body):
        raise ValueError("Remove closing directives and resolve outstanding holds")
    key = reference(body)
    title_refs = {int(n) for n in re.findall(LOCAL_ISSUE, title, re.I)}
    if title_refs and (not key.startswith("#") or title_refs != {int(key[1:])}):
        raise ValueError("Match the title reference to the Issue field or remove the title reference")
    for name in ("Problem", "Solution", "Acceptance", "Verified"):
        required(body, name)
    if key.startswith("#"):
        issue = read_api("issues/" + key[1:])
        if ("pull_request" in issue or issue["state"] != "open" or
                issue["html_url"] != f"https://github.com/{REPO}/issues/{key[1:]}"):
            raise ValueError("Expected a live open Protium issue")
    # Advice is visible in the job summary but cannot block an otherwise valid PR.
    advice = []
    if re.findall(r"(?m)^Status: (.*)$", body.replace("\r\n", "\n")) != ["Testing"]:
        advice.append("Update the testing status")
    # Free-form observations need human assessment. Unfamiliar wording
    # cannot block a declaration that otherwise satisfies the contract.
    observation = re.sub(r"^(?:PASS - )?(?:\d+/\d+ passed - )?", "", field(body, "Verified"))
    if not re.search(rf"(?i)\b{SUCCESS}\b", observation):
        advice.append("Confirm the observed behaviour against the reported test")
    if not field(body, "Verified").startswith("PASS - "):
        advice.append("Prefer the standard PASS prefix")
    try:
        decision = field(body, "Discussions")
    except ValueError:
        decision = ""
    if re.fullmatch(re.escape(DISCUSSION) + r"[1-9][0-9]*(?:#discussioncomment-\d+)?", decision):
        number = decision.split("#")[0].split("/")[-1]
        try:
            if not any(str(t["number"]) == number for t in pages(THREADS, ("repository", "discussions"))):
                advice.append("Check the Discussion link")
        except (subprocess.SubprocessError, KeyError, TypeError, ValueError):
            advice.append("Discussion lookup unavailable")
    elif decision != "Roundup" and not re.fullmatch(r"(?:None|Planned) - \S.{8,}\S", decision):
        advice.append("Clarify the Discussions follow-up")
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
        if key.startswith("#"):
            all_text = (other.get("title") or "") + "\n" + text
            if not same and key[1:] in re.findall(LOCAL_ISSUE, other.get("title") or "", re.I):
                advice.append(f"Review an unconfirmed title reference on PR #{other['number']}")
            if int(key[1:]) in mentioned_issues(text) or key[1:] in CLOSE_LOCAL.findall(all_text):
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
    if report:
        for note in advice:
            print(f"- Advice for PR #{pr['number']}: {note}" if pr else f"- Advice: {note}")
    return advice


def closing_targets(other):
    return reference_inventory(other["number"], other["head"]["sha"])


def complete_links(number, sha, first):
    # Resolve the remaining pages separately, without re-reading commit pages.
    query = """query($n:Int!, $cursor:String!){repository(owner:"0xLeathery", name:"protium"){
      pullRequest(number:$n){headRefOid closingIssuesReferences(first:100,after:$cursor){
        totalCount pageInfo{hasNextPage endCursor} nodes{number repository{nameWithOwner}}
      }}
    }}"""
    page, total = first, first["totalCount"]
    nodes, seen = [], set()
    while True:
        if page["totalCount"] != total:
            raise ValueError("Changed closing references")
        nodes.extend(page["nodes"])
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"].get("endCursor")
        if not cursor or cursor in seen or not page["nodes"] or len(nodes) >= total:
            raise ValueError("Incomplete closing references")
        seen.add(cursor)
        args = ["gh", "api", "graphql", "-f", "query=" + query, "-F", f"n={number}", "-f", "cursor=" + cursor]
        result = json.loads(subprocess.check_output(args, timeout=60))
        row = result["data"]["repository"]["pullRequest"]
        if result.get("errors") or row["headRefOid"] != sha:
            raise ValueError("Changed closing references")
        page = row["closingIssuesReferences"]
    if len(nodes) != total or len({(x["repository"]["nameWithOwner"], x["number"]) for x in nodes}) != total:
        raise ValueError("Incomplete closing references")
    return nodes


def commit_evidence(number, sha):
    # The PR commits REST endpoint stops at 250. Bind every page to the same head.
    query = """query($n:Int!, $cursor:String){repository(owner:"0xLeathery", name:"protium"){
      pullRequest(number:$n){
        headRefOid
        commits(first:100,after:$cursor){
          totalCount pageInfo{hasNextPage endCursor} nodes{commit{oid message}}
        }
        closingIssuesReferences(first:100){
          totalCount pageInfo{hasNextPage endCursor} nodes{number repository{nameWithOwner}}
        }
      }
    }}"""
    cursor, expected = None, None
    seen, commits = set(), {}
    while True:
        args = ["gh", "api", "graphql", "-f", "query=" + query, "-F", f"n={number}"]
        if cursor:
            args.extend(["-f", "cursor=" + cursor])
        result = json.loads(subprocess.check_output(args, timeout=60))
        row = result["data"]["repository"]["pullRequest"]
        if result.get("errors") or row["headRefOid"] != sha:
            raise ValueError("PR changed or incomplete commit evidence")
        links, page = row["closingIssuesReferences"], row["commits"]
        snapshot = (page["totalCount"], links)
        if expected is not None and snapshot != expected:
            raise ValueError("PR evidence changed during pagination")
        expected = snapshot
        for node in page["nodes"]:
            commit = node["commit"]
            if commit["oid"] in commits:
                raise ValueError("Repeated commit during pagination")
            commits[commit["oid"]] = commit["message"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
        if not cursor or cursor in seen or not page["nodes"] or len(commits) >= page["totalCount"]:
            raise ValueError("Incomplete commit pagination")
        seen.add(cursor)
    if not commits or len(commits) != page["totalCount"] or next(reversed(commits)) != sha:
        raise ValueError("Incomplete commit evidence")
    return complete_links(number, sha, links), tuple(commits.values())


@lru_cache(maxsize=None)
def reference_inventory(number, sha):
    links, messages = commit_evidence(number, sha)
    numbers = {i["number"] for i in links if i["repository"]["nameWithOwner"] == REPO}
    for message in messages:
        numbers.update(int(n) for n in CLOSE_LOCAL.findall(message))
    return numbers


def check_links(pr):
    links, messages = commit_evidence(pr["number"], pr["head"]["sha"])
    if links or len(messages) != pr["commits"] or any(DIRECTIVE.search(m) for m in messages):
        raise ValueError("Automatic closing link, incomplete commit evidence or closing directive")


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


def revision(pr):
    return [pr["number"], pr["head"]["sha"], pr["base"]["sha"], pr["title"], pr["body"] or "", pr["draft"]]


def receipt(kind, rows, env):
    # Emit a digest only. No contributor text reaches workflow expressions.
    if env.get("PROTIUM_PROOF") != kind:
        return
    base = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, timeout=10).strip()
    expected = env["GITHUB_SHA"] if kind == "audit" else rows[0][2]
    if base != expected or base != env["GITHUB_WORKFLOW_SHA"]:
        raise ValueError("Trusted checkout differs from the workflow revision")
    if len(rows) != len({x[0] for x in rows}):
        raise ValueError("Repeated PR in inventory")
    payload = [kind, env["GITHUB_RUN_ID"], env["GITHUB_RUN_ATTEMPT"], base, sorted(rows)]
    stamp = hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        print(f"receipt={kind}-{len(rows)}-{stamp}", file=stream)


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pr", type=int)
    mode.add_argument("--prepare", type=argparse.FileType("r", encoding="utf-8"),
                      help="Check a proposed PR body against open PRs before opening it")
    parser.add_argument("--title", help="Check the proposed PR title with --prepare")
    args = parser.parse_args()
    if args.title is not None and args.prepare is None:
        parser.error("--title requires --prepare")
    if os.getenv("GITHUB_ACTIONS") and not os.getenv("GH_TOKEN"):
        raise ValueError("Missing GitHub read access")
    if args.prepare is not None:
        with args.prepare as stream:
            body = stream.read()
        check(body, title=args.title or "")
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
            if (event["number"] != args.pr or event["title"] != pr["title"] or event["body"] != pr["body"]
                    or event["head"]["sha"] != pr["head"]["sha"]
                    or event["base"]["sha"] != pr["base"]["sha"]):
                raise ValueError("PR changed since the triggering event")
        check(pr["body"], pr)
        if os.getenv("VERIFY_PR_EVENT") == "1" and os.getenv("PROTIUM_PROOF") == "review":
            current = read_api(f"pulls/{args.pr}")
            if current["state"] != "open" or revision(current) != revision(pr):
                raise ValueError("PR changed before the review receipt")
            # Issue state, competing claims and closing links can change
            # without a new commit. Refresh them before signing off, then
            # bind the result to the same live metadata. Launch also rechecks.
            reference_inventory.cache_clear()
            check(current["body"], current, report=False)
            final = read_api(f"pulls/{args.pr}")
            if final["state"] != "open" or revision(final) != revision(current):
                raise ValueError("PR changed before the review receipt")
            receipt("review", [revision(final)], os.environ)
        return
    pulls = list(open_pulls())
    findings, scanned = [], []
    for pull in pulls:
        number = pull["number"]
        try:
            pr = read_api(f"pulls/{number}")
            check(pr["body"], pr, pulls)
            if os.getenv("PROTIUM_PROOF") == "audit":
                if revision(pull) != revision(pr):
                    raise ValueError("PR changed during the audit")
                scanned.append(revision(pr))
        except (subprocess.SubprocessError, KeyError, TypeError, json.JSONDecodeError):
            findings.append(f"PR #{number} needs review: GitHub evidence incomplete")
        except ValueError as error:
            findings.append(f"PR #{number} needs review: {error}")
    for finding in findings:
        print("- " + finding)
    # Finish and display delivery findings even if a community API is down.
    # Missing coverage is distinct from an advisory reminder. An incomplete
    # scan cannot supply the full audit proof needed for launch.
    incomplete = []
    try:
        threads = list(pages(THREADS, ("repository", "discussions")))
        print(f"Reviewed {len(pulls)} PRs and {len(threads)} discussions.")
        for note in review(threads):
            print("- Advice: " + note)
    except (subprocess.SubprocessError, KeyError, TypeError, ValueError):
        incomplete.append("Discussions")
    try:
        for note in recent_work(dt.datetime.now(dt.timezone.utc)):
            print("- Advice: " + note)
    except (subprocess.SubprocessError, KeyError, TypeError, ValueError):
        incomplete.append("recent work")
    if incomplete:
        raise ValueError("Incomplete audit coverage: " + ", ".join(incomplete))
    print("Review recent releases, game reports and implemented Ideas for follow-up.")
    if findings:
        print("Follow-up required. See the items above.")
        sys.exit(1)
    if os.getenv("PROTIUM_PROOF") == "audit":
        refreshed = list(open_pulls())
        if sorted(scanned) != sorted(revision(p) for p in refreshed):
            raise ValueError("PR inventory changed during the audit")
        # Re-read mutable links and issues after the community lookups.
        # Neither an issue closure nor a manual link needs a new SHA.
        reference_inventory.cache_clear()
        for pull in refreshed:
            current = read_api(f"pulls/{pull['number']}")
            if revision(current) != revision(pull):
                raise ValueError("PR changed during the audit")
            check(current["body"], current, refreshed, report=False)
        if sorted(scanned) != sorted(revision(p) for p in open_pulls()):
            raise ValueError("PR inventory changed during the audit")
        receipt("audit", scanned, os.environ)


if __name__ == "__main__":
    try:
        main()
    except (subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
        sys.exit(str(error) if isinstance(error, ValueError) else "GitHub review incomplete")
