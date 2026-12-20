"""Render a local static report. No network requests or publication."""

import datetime
import json
import sys
from html import escape as e
from pathlib import Path

from review import NOTES, decide, leads


TASKS = {"fex": 71, "wine": 71, "mesa": 68, "vkd3d-proton": 70, "dxmt": 69}


def task_url(name):
    """Historical issue retained for attribution and prior discussion."""
    return f"https://github.com/0xLeathery/protium/issues/{TASKS[name]}"


CARD_KEYS = {"fex": "G6", "wine": "G6", "mesa": "G3", "vkd3d-proton": "G5", "dxmt": "G4"}


def card_url(name):
    return f"https://github.com/users/0xLeathery/projects/6?query={CARD_KEYS[name]}"


def link(url, label):
    return (
        f'<a href="{e(url)}" target="_blank" rel="noopener noreferrer">{e(label)} ↗</a>'
    )


def compare(c):
    u = c["url"]
    title = e(u.split("://")[-1])
    if "error" in c:
        return f"<h4>{title}</h4><pre>Unavailable · {e(c['error'])}</pre>"
    path = u + ("/-" if "gitlab." in u else "")
    head = c["head"]
    detail = f"<h4>{title}</h4>" + link(path + "/commit/" + head, head[:10])
    detail += f" · {c['ahead']:,} upstream only · {c['behind']:,} pin only"
    if c["ahead"]:
        detail += " · " + link(
            path + "/compare/" + c["common"] + "..." + head,
            "Changes from common ancestor",
        )
    if "patches" in c:
        detail += "<pre>Full update · " + e(c["patches"]) + "</pre>"
    wine = c.get("wine_review")
    if wine:
        detail += "<p>Local Wine patches · " + e(", ".join(wine["patches"])) + "</p>"
        for patch in wine["possible_replacements"]:
            detail += (
                "<p><strong>Retirement candidate</strong> · " + e(patch)
                + " applies in reverse on this tip. Verify the upstream fix and "
                "rerun the shutdown tests before removing it.</p>"
            )
        if wine["changes"]:
            detail += "<p>Latest upstream changes to patched files</p><ul>"
            for change in wine["changes"]:
                detail += "<li>" + link(path + "/commit/" + change[:40], change[41:]) + "</li>"
            detail += "</ul>"
    trial = c.get("trial")
    if trial:
        detail += (
            "<pre>Selected changes · "
            + e(
                trial.get("error") or f"Applied after {trial['baseline']} local patches"
            )
            + "</pre>"
        )
    if c["commits"]:
        detail += (
            "<details><summary>Commit sample · " + str(len(c["commits"])) + "</summary>"
        )
        for s in c["commits"]:
            detail += (
                "<p>"
                + link(path + "/commit/" + s[:40], s[:9])
                + " "
                + e(s[41:])
                + "</p>"
            )
        detail += "</details>"
    if c["files"]:
        detail += (
            "<details><summary>Changed paths · up to 300</summary><pre>"
            + e("\n".join(c["files"]))
            + "</pre></details>"
        )
    return detail


def context(entry):
    u = entry["url"]
    title = entry.get("release") or (
        "Unavailable" if entry.get("release_error") else "No stable release in sample"
    )
    content = f"<p>{e(u.split('/')[-1])} · GitHub releases · {e(title)}</p>"
    if entry.get("issues_error"):
        content += "<p>Issues unavailable</p>"
    for number, title in entry.get("issues", []):
        content += (
            "<p>"
            + link(u + "/issues/" + str(number), "#" + str(number))
            + " "
            + e(title)
            + "</p>"
        )
    return content


def draft(r):
    c = r["checks"][0]
    _, title, reason, risk, tests = NOTES[r["name"]]
    links = [r["url"] + "/commit/" + s for s in c["trial"]["commits"]]
    return "\n".join(
        [
            f"# [Upstream] {r['name']} — {title}",
            "",
            "Proposed backport for testing · local evidence",
            "",
            f"Record results on [the project card]({card_url(r['name'])}).",
            f"[Historical evidence]({task_url(r['name'])})",
            "Verify the snapshot against current pins and patches. Keep experiments on the task.",
            "",
            reason,
            "",
            risk,
            "",
            "## Evidence",
            "",
            "Pin " + r["url"] + "/commit/" + r["pin"],
            "Reviewed fork tip " + r["url"] + "/commit/" + c["head"],
            "Apply in this order",
            *["- " + s for s in links],
            "",
            f"The selected changes applied after {c['trial']['baseline']} local patches in a scratch tree. No build or runtime validation yet.",
            "",
            "## Acceptance checks",
            "",
            "- [ ] Build from the pinned source with the proposed changes and all local patches.",
            *["- [ ] " + s for s in tests],
            "- [ ] Run existing regression tests and record baseline and candidate results.",
            "",
        ]
    )


def render(dest):
    data = json.loads(dest.read_text())
    rows = data["rows"]
    past = sorted(
        p for p in dest.parent.glob("????????T??????Z.json") if p.name < dest.name
    )
    previous = (
        {r["id"]: r for r in json.loads(past[-1].read_text())["rows"]} if past else {}
    )
    folder = dest.parent / dest.stem
    folder.mkdir(exist_ok=True)
    reports = []
    cards = []
    queue = []
    counts = {"Backport": 0, "Hold": 0, "Unknown": 0}
    ordered = sorted(
        rows,
        key=lambda r: (
            not r["active"],
            list(NOTES).index(r["name"]) if r["name"] in NOTES else 99,
            r["name"],
        ),
    )
    for r in ordered:
        n = r["name"]
        status, reason = decide(r, data.get("stamp"))
        counts[status] = counts.get(status, 0) + 1
        c = r["checks"][0]
        old = previous.get(r["id"])
        change = (
            "Baseline"
            if not previous
            else "New"
            if not old
            else "Changed"
            if (
                old["pin"] != r["pin"]
                or [i.get("head") for i in old["checks"]]
                != [i.get("head") for i in r["checks"]]
            )
            else "Unchanged"
        )
        role = "Mac build" if r["active"] else "Inherited"
        pin = e(r["pin"][:10])
        gap = "Unavailable" if "error" in c else f"{c['ahead']:,} / {c['behind']:,}"
        source = e(r["source"])
        tag = e(r.get("tag") or r["ref"])
        if r.get("target_tag"):
            tag += " → " + e(r["target_tag"])
        body = f"<p>{e(reason)}</p><small>{source} · {tag} · {change}</small>"
        if r["active"] and (status == "Review" or change in ("Changed", "New")):
            matches = leads(r, old)
            items = "".join(
                "<li>" + link(url, title) + "</li>" for url, title in matches[:8]
            )
            queue.append(
                f"<details><summary>{e(n)} · {len(matches)} new matches in the sample</summary>"
                + (
                    f"<ul>{items}</ul>"
                    if items
                    else "<p>Inspect the full comparison for changes.</p>"
                )
                + "</details>"
            )
        if status == "Backport":
            file = folder / (n + ".md")
            file.write_text(draft(r))
            _, title, _, risk, tests = NOTES[n]
            idx = len(cards) + 1
            links = " · ".join(
                link(r["url"] + "/commit/" + s, s[:9]) for s in c["trial"]["commits"]
            )
            cards.append(f'''<article><small>0{idx} &nbsp; / &nbsp; {e(n.upper())}</small>
            <h3>{e(title)}</h3><p>{e(reason)}</p><p class="risk">{e(risk)}</p>
            <div>{links}</div><details><summary>Validation plan</summary>
            <ul>{"".join("<li>" + e(t) + "</li>" for t in tests)}</ul></details>
            <a class="draft" href="{folder.name}/{file.name}">Open evidence notes ↗</a></article>''')
            body += f"<p>{links}</p>"
        if r["active"] and n in TASKS:
            body += "<p>" + link(card_url(n), f"Project card {CARD_KEYS[n]}") + "</p>"
            body += "<p>" + link(task_url(n), f"History #{TASKS[n]}") + "</p>"
        body += "".join(compare(ch) for ch in r["checks"])
        body += (
            "<details><summary>Recent releases and open issues · context only</summary>"
            + ("".join(context(x) for x in r["context"]) or "No GitHub metadata")
            + "</details>"
        )
        reports.append(f'''<details class="row" data-status="{status}" data-role="{role}" data-change="{change}" data-name="{e(r["id"].lower())}">
        <summary><b>{e(n)}</b><span>{role}</span><code>{pin}</code><span>{gap}</span><em class="{status}">{status}</em></summary>
        <div class="body">{body}</div></details>''')
    errors = sum("error" in c for r in rows for c in r["checks"])
    ahead = sum(r["checks"][0].get("ahead", 0) > 0 for r in rows)
    history = " · ".join(
        f'<a href="{p.stem}.html">{p.stem[:8]}</a>'
        for p in reversed(past)
        if p.with_suffix(".html").exists()
    )
    template = Path(__file__).with_name("dashboard.html").read_text()

    date = datetime.datetime.strptime(data["date"], "%Y%m%dT%H%M%SZ").strftime(
        "%d %b %Y · %H:%M UTC"
    )
    html = (
        template.replace("@DATE", date)
        .replace("@BASE", e(data["base"][:10]))
        .replace("@TOTAL", str(len(rows)))
        .replace("@AHEAD", str(ahead))
        .replace("@COUNT", str(len(cards)))
        .replace("@ERRORS", str(errors))
        .replace("@ARCHIVE", history or "First report")
        .replace("@DATA", dest.name)
        .replace(
            "@CARDS",
            "".join(cards) or "No verified backport proposals for these inputs.",
        )
        .replace(
            "@QUEUE",
            (
                "<h2>Changes to investigate</h2><p>Newly observed commit titles matching Mac or reliability topics. Up to eight per component. Check source before proposing a change.</p>"
                + "".join(queue)
            )
            if queue
            else "",
        )
        .replace("@ROWS", "".join(reports))
    )
    dest.with_suffix(".html").write_text(html)
    if dest == max(dest.parent.glob("????????T??????Z.json")):
        (dest.parent / "index.html").write_text(html)
    print(counts, errors, "comparison errors")


if __name__ == "__main__":
    render(Path(sys.argv[1]))
