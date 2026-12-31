"""Audit merged PRs and preview the last complete Brisbane development week."""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys

REPO = "0xLeathery/protium"
ROOT = f"https://github.com/{REPO}"
BRISBANE = dt.timezone(dt.timedelta(hours=10))
# Last merge before maintainers started including explicit PR references in replies.
START = "2026-12-19T05:40:33Z"
PREFIX = "Protium development roundup"
TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}
PR_FIELDS = """pullRequests(first:50,after:$cursor,states:MERGED,baseRefName:"macos-port"){
  nodes{number mergedAt title body} pageInfo{hasNextPage endCursor}}"""
THREAD_FIELDS = """discussions(first:50,after:$cursor){
  nodes{number title body url createdAt authorAssociation author{login}
    category{id slug} comments{totalCount}}
  pageInfo{hasNextPage endCursor}}"""
COMMENT_FIELDS = """discussion(number:%d){comments(first:50,after:$cursor){
  nodes{body url createdAt authorAssociation isMinimized}
  pageInfo{hasNextPage endCursor}}}"""
CREATE = """mutation($repo:ID!,$category:ID!,$title:String!,$body:String!){
  createDiscussion(input:{repositoryId:$repo,categoryId:$category,title:$title,body:$body}){
    discussion{id}}}"""


def api(query, **variables):
    payload = json.dumps(dict(query=query, variables=variables))
    data = json.loads(subprocess.check_output(
        ["gh", "api", "graphql", "--input", "-"], input=payload, text=True, timeout=90))
    if data.get("errors") or not data.get("data"):
        raise ValueError("Incomplete GitHub response")
    return data["data"]


def pages(fields, *path):
    cursor = None
    seen = set()
    while True:
        node = api('query($cursor:String){repository(owner:"0xLeathery",name:"protium"){'
                   + fields + '}}', cursor=cursor)["repository"]
        for key in path:
            node = node[key]
        yield from node["nodes"]
        info = node["pageInfo"]
        if not info["hasNextPage"]:
            return
        cursor = info["endCursor"]
        if not cursor or cursor in seen:
            raise ValueError("Incomplete GitHub pagination")
        seen.add(cursor)


def week(now):
    today = now.astimezone(BRISBANE).date()
    end = today - dt.timedelta(days=today.weekday())
    return end - dt.timedelta(days=7), end


def merged(pr):
    return dt.datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00")).astimezone(BRISBANE)


def decisions(pr):
    body = re.sub(r"<!--.*?(?:-->|$)", "", pr["body"], flags=re.S)
    return [s.strip() for s in re.findall(r"^Discussions:([^\n]*)", body, re.M)]


def decision(pr):
    values = decisions(pr)
    value = values[0].strip() if len(values) == 1 else ""
    if (value == "Roundup" or re.fullmatch(r"(?:None - \S.{8,}\S|Planned - \S.*)", value)
            or re.fullmatch(re.escape(ROOT) + r"/discussions/[1-9]\d*(?:#discussioncomment-\d+)?", value)):
        return value
    return ""


def roundup(prs, now):
    start, end = week(now)
    selected = [p for p in prs if start <= merged(p).date() < end and
                (decision(p) == "Roundup" or decision(p).startswith(("Planned - ", ROOT + "/discussions/")))]
    if not selected:
        return None
    title = f"{PREFIX} · week ending {end - dt.timedelta(days=1)}"
    lines = [f"Here’s what merged into [macos-port]({ROOT}/tree/macos-port) this week.",
             "These changes may still be waiting for an app release.", ""]
    for pr in sorted(selected, key=lambda p: p["number"]):
        # Treat public titles as literal text. Never copy bodies, notes or diagnostics.
        label = " ".join(pr["title"].split()).replace("`", "'").replace("@", "＠")[:160]
        n = int(pr["number"])
        lines.append(f"- `{label}` ([PR #{n}]({ROOT}/pull/{n}))")
    lines.extend(["", f"[Follow the projects]({ROOT}/projects) · "
                  f"[See published releases]({ROOT}/releases)"])
    return title, "\n".join(lines)


def bot_post(t):
    return ((t.get("author") or {}).get("login") in ("github-actions", "github-actions[bot]")
            and t["category"]["slug"] == "general" and t["title"].startswith(PREFIX))


def publish(plan, threads):
    title, body = plan
    existing = [t for t in threads if bot_post(t) and t["title"] == title]
    if existing:
        if len(existing) != 1 or existing[0]["body"] != body:
            raise ValueError("Roundup already exists with different content. Review it manually.")
        return existing[0]["url"]
    repo = api('query{repository(owner:"0xLeathery",name:"protium"){id isPrivate '
               'discussionCategories(first:100){nodes{id slug}}}}')["repository"]
    general = [c["id"] for c in repo["discussionCategories"]["nodes"] if c["slug"] == "general"]
    if repo["isPrivate"] or len(general) != 1:
        raise ValueError("Expected the public Protium General category")
    result = api(CREATE, repo=repo["id"], category=general[0], title=title, body=body)
    node = api("query($id:ID!){node(id:$id){... on Discussion{title body url category{id}}}}",
               id=result["createDiscussion"]["discussion"]["id"])["node"]
    if (node["title"], node["body"], node["category"]["id"]) != (title, body, general[0]):
        raise ValueError("Check the published roundup on GitHub")
    return node["url"]


def references(post, pr):
    n = pr["number"]
    return (post["createdAt"] >= pr["mergedAt"] and not post.get("isMinimized")
            and re.search(rf"(?:{re.escape(ROOT)}/pull/|(?<![\w/])#){n}(?![0-9])", post["body"]))


def audit(prs, threads, now, *, used=None):
    comments = {}
    for pr in prs:
        if pr["mergedAt"] <= START:
            continue
        choice = decision(pr)
        if re.fullmatch(r"None - \S.{8,}\S", choice):
            continue
        link = re.fullmatch(re.escape(ROOT) + r"/discussions/(\d+)(?:#discussioncomment-\d+)?", choice)
        auto = choice == "Roundup"
        if not (auto or link or choice.startswith("Planned - ")):
            print(f"Advice for PR #{pr['number']} — clarify the Discussions follow-up")
            # Ambiguity never authorises publication. Preserve any identifiable
            # direct commitments for the separate read-only follow-up audit.
            promises = {s for s in decisions(pr) if re.fullmatch(r"Planned - \S.*", s)
                        or re.fullmatch(re.escape(ROOT) + r"/discussions/[1-9]\d*(?:#discussioncomment-\d+)?", s)}
            missing = False
            # Match specific thread obligations before general promises.
            # One reply cannot establish two distinct deliveries.
            claimed = set()
            ordered = sorted(promises, key=lambda s: (s.startswith("Planned - "), s))
            for index, promise in enumerate(ordered, 1):
                explicit = dict(pr, body="Discussions: " + promise)
                if any(audit([explicit], threads, now, used=claimed)):
                    # Identify each missing commitment without echoing PR text.
                    target = "planned follow-up" if promise.startswith("Planned - ") else promise
                    print(f"PR #{pr['number']} missing commitment {index} of {len(promises)} ({target})")
                    missing = True
            if missing:
                yield pr
            continue
        if auto and merged(pr).date() >= week(now)[1]:
            print(f"PR #{pr['number']} queued for Monday")
            continue
        proof = None
        for thread in threads:
            n = thread["number"]
            if link and n != int(link[1]):
                continue
            if auto:
                if bot_post(thread) and references(thread, pr):
                    proof = thread["url"]
                    break
                continue
            if thread["comments"]["totalCount"] and n not in comments:
                comments[n] = list(pages(COMMENT_FIELDS % n, "discussion", "comments"))
            proof = next((post["url"] for post in [thread] + comments.get(n, [])
                          if (post is not thread or not bot_post(thread))
                          and (used is None or post["url"] not in used)
                          and post["authorAssociation"] in TRUSTED and references(post, pr)), None)
            if proof:
                break
        if proof:
            if used is not None:
                used.add(proof)
            print(f"PR #{pr['number']} verified at {proof}")
        else:
            yield pr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--upcoming", action="store_true", help="preview the current week so far")
    args = parser.parse_args()
    if args.publish and (os.getenv("GITHUB_EVENT_NAME"), os.getenv("GITHUB_REPOSITORY"),
                         os.getenv("GITHUB_REF")) != ("schedule", REPO, "refs/heads/macos-port"):
        raise ValueError("Only the scheduled default branch job may publish")
    now = dt.datetime.now(dt.timezone.utc)
    prs = list(pages(PR_FIELDS, "pullRequests"))
    threads = list(pages(THREAD_FIELDS, "discussions"))
    plan = roundup(prs, now + dt.timedelta(days=7) if args.upcoming else now)
    if not plan:
        print("No eligible merges in the last complete week.")
    elif args.publish:
        print("Verified roundup", publish(plan, threads))
        threads = list(pages(THREAD_FIELDS, "discussions"))
    else:
        print("Read-only preview", *plan, sep="\n")
    overdue = False
    for pr in audit(prs, threads, now):
        due = decision(pr) == "Roundup" or now - merged(pr) >= dt.timedelta(days=1)
        overdue |= due
        print(f"PR #{pr['number']} needs a Discussion update referencing #{pr['number']}"
              + (" (overdue)" if due else " (within 24-hour grace period)"))
    if overdue:
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except (subprocess.SubprocessError, KeyError, TypeError, ValueError) as exc:
        sys.exit(str(exc) if isinstance(exc, ValueError) else "Communication review incomplete")
