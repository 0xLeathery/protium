"""Read upstream metadata and compare committed Protium source pins."""

import configparser
import datetime
import json
import os
import re
import shutil
import subprocess
import tempfile
from concurrent import futures
from pathlib import Path

from review import SERIES, fingerprint

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build/upstream"
GH = "https://github.com/"
PARENTS = {
    "fex": ["FEX-Emu/FEX"],
    "dxmt": ["3Shain/dxmt"],
    "mesa": ["https://gitlab.freedesktop.org/mesa/mesa"],
    "vkd3d-proton": ["HansKristian-Work/vkd3d-proton"],
    "wine": ["athei/wine", "ValveSoftware/wine"],
}


def run(*args, cwd=ROOT, timeout=180):
    p = subprocess.run(
        args,
        cwd=cwd,
        check=False,
        capture_output=True,
        timeout=timeout,
        env=dict(os.environ, GIT_TERMINAL_PROMPT="0"),
    )
    if p.returncode:
        raise ValueError(p.stderr.decode(errors="replace")[-400:] or "Command failed")
    return p.stdout


def git(*args, cwd=ROOT):
    return run("git", *args, cwd=cwd).decode(errors="replace").strip()


def api(repo, path):
    return json.loads(run("gh", "api", "repos/" + repo + "/" + path, timeout=60))


def inventory(base):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_string(git("show", base + ":.gitmodules"))
    modules = {cfg[s]["path"]: cfg[s] for s in cfg.sections()}
    rows = []
    for line in git("ls-tree", "-r", base).splitlines():
        if not line.startswith("160000 "):
            continue
        _, _, pin, name = line.split(maxsplit=3)
        section = modules[name]
        url = (
            section["url"]
            .replace("../", GH + "0xLeathery/")
            .rstrip("/")
            .removesuffix(".git")
        )
        active = name in ("wine", "gstreamer", "gst-orc", "ffmpeg")
        rows.append(
            {
                "id": "git/" + name,
                "name": name,
                "pin": pin,
                "url": url,
                "ref": section.get("branch", "HEAD"),
                "source": ".gitmodules",
                "active": active,
            }
        )
    for path in git("ls-tree", "-r", "--name-only", base, "macos").splitlines():
        if not re.fullmatch("macos/build-.*[.]sh", path):
            continue
        body = git("show", base + ":" + path)
        defaults = dict(re.findall(r"^(\w+)=\$\{\w+:-(.*?)\}$", body, re.MULTILINE))
        for var in re.findall(r"^(\w+)_COMMIT=", body, re.MULTILINE):
            pin = defaults[var + "_COMMIT"]
            if not re.fullmatch("[a-f0-9]{40}", pin):
                raise ValueError("Unrecognised pin in " + path)
            repo = defaults.get(var + "_REPO")
            tag = None
            if var.startswith("VULKAN_"):
                repo = GH + "KhronosGroup/Vulkan-" + var.split("_")[1].title()
                tag = defaults["VULKAN_TAG"]
            if var == "LLVM15":
                repo, tag = GH + "llvm/llvm-project", defaults["LLVM15_TAG"]
            if not repo:
                raise ValueError("Unknown repository for " + var)
            name = repo.split("/")[-1].lower()
            rows.append(
                {
                    "id": "mac/" + name,
                    "name": name,
                    "pin": pin,
                    "url": repo,
                    "ref": "HEAD",
                    "source": path,
                    "active": True,
                    "tag": tag,
                }
            )
    return rows


def trial(row, commits, patches, paths, g, d):
    """Replay changes on a disposable checkout of the pin plus its local patches."""
    series = SERIES.get(row["name"], [])
    ids = [
        next((c[:40] for c in commits if c.startswith(prefix)), None)
        for prefix in series
    ]
    if not series or not all(ids):
        return None
    result = {"commits": ids}
    try:
        diffs = []
        for sha in ids:
            data = run(
                "gh",
                "api",
                "-H",
                "Accept: application/vnd.github.diff",
                "repos/" + row["url"][len(GH) :] + "/commits/" + sha,
            )
            if not data.startswith(b"diff --git "):
                raise ValueError("No usable diff")
            diffs.append(data)
        extra = {
            line[6:]
            for diff in diffs
            for line in diff.decode().splitlines()
            if line.startswith("--- a/")
        }
        g("checkout", row["pin"], "--", *sorted(set(paths) | extra))
        for patch in patches:
            g("apply", str(patch))
        result["baseline"] = len(patches)
        for sha, data in zip(ids, diffs):
            path = Path(d, ".git", sha + ".diff")
            path.write_bytes(data)
            g("apply", str(path))
        result["applied"] = True
    except (ValueError, subprocess.TimeoutExpired) as e:
        result["error"] = str(e)[:300]
    return result


def wine_review(g, patches, common, head, paths):
    """Check the pristine upstream tree before replaying our patch stack."""
    matches = []
    for patch in patches:
        try:
            g("apply", "--reverse", "--check", str(patch))
        except ValueError:
            continue
        matches.append(patch.name)
    # Restrict history by path before sampling so busy upstream branches
    # cannot bury relevant changes outside the general commit sample.
    changes = g("log", "-10", "--format=%H %s", common + ".." + head, "--", *paths)
    return {
        "patches": [patch.name for patch in patches],
        "possible_replacements": matches,
        "changes": changes.splitlines(),
    }


def compare_git(row, repo, ref, local, patches):
    with tempfile.TemporaryDirectory() as d:

        def g(*args):
            return git(*args, cwd=d)

        g("init", "-q")
        pin = row["pin"]
        if local and (local / ".git").exists():
            objects = git(
                "rev-parse",
                "--path-format=absolute",
                "--git-path",
                "objects",
                cwd=local,
            )
            Path(d, ".git/objects/info/alternates").write_text(objects + "\n")
        g("remote", "add", "origin", repo)
        g("config", "remote.origin.promisor", "true")
        g("config", "remote.origin.partialclonefilter", "blob:none")
        g("fetch", "-q", "--no-tags", "--filter=blob:none", "origin", ref)
        head = g("rev-parse", "FETCH_HEAD")
        if subprocess.run(
            ["git", "--no-lazy-fetch", "cat-file", "-e", pin],
            cwd=d,
            check=False,
            capture_output=True,
        ).returncode:
            g("fetch", "-q", "--no-tags", "--filter=blob:none", row["url"], pin)
        common = g("merge-base", pin, head)
        ahead, behind = (
            int(g("rev-list", "--count", a + ".." + b))
            for a, b in [(pin, head), (head, pin)]
        )
        commits = g("log", "-100", "--format=%H %s", pin + ".." + head).splitlines()
        files = g("diff", "--no-renames", "--name-only", common, head).splitlines()
        result = {
            "url": repo,
            "head": head,
            "ahead": ahead,
            "behind": behind,
            "common": common,
            "commits": commits,
            "files": files[:300],
            "file_count": len(files),
        }
        if patches:
            paths = sorted(
                {
                    line[6:]
                    for p in patches
                    for line in p.read_text().splitlines()
                    if line.startswith("--- a/")
                }
            )
            if repo == row["url"]:
                result["trial"] = trial(row, commits, patches, paths, g, d)
            try:
                g("checkout", head, "--", *paths)
                if row["name"] == "wine":
                    result["wine_review"] = wine_review(g, patches, common, head, paths)
                for p in patches:
                    g("apply", str(p))
                noun = "patch" if len(patches) == 1 else "patches"
                result["patches"] = f"{len(patches)} {noun} applied in scratch tree"
            except ValueError as e:
                result["patches"] = "Blocked — " + str(e)
        return result


def collect(row):
    name = row["name"]
    local = (
        ROOT / "wine"
        if name == "wine"
        else Path.home() / "projects/proton-macos-build" / (name + "-src")
    )
    primary = row["active"] and name in PARENTS
    urls = [row["url"]]
    if primary:
        urls += [p if p.startswith("https:") else GH + p for p in PARENTS[name]]
    row["checks"] = []
    for url in urls:
        try:
            if primary or not url.startswith(GH):
                patches = (
                    sorted((ROOT / "macos/patches" / name).glob("*.patch"))
                    if primary
                    else []
                )
                ref = "arm64-patched" if url == GH + "athei/wine" else row["ref"]
                check = compare_git(row, url, ref, local if primary else None, patches)
            else:
                check = compare_api(row, url[len(GH) :])
            row["checks"].append(check)
            print(
                row["id"],
                url,
                check["ahead"],
                check["behind"],
                check.get("patches", "")[:85],
                flush=True,
            )
        except (ValueError, subprocess.TimeoutExpired) as exc:
            print(row["id"], url, str(exc)[:150], flush=True)
            row["checks"].append({"url": url, "error": str(exc)[:400]})
    metadata(row)
    return row


def compare_api(row, repo):
    ref = row["ref"]
    if row.get("tag"):
        prefix = "llvmorg-15." if repo.startswith("llvm/") else "vulkan-sdk-"
        tags = git(
            "ls-remote", "--tags", "--refs", row["url"], "refs/tags/" + prefix + "*"
        )
        valid = [
            s.split("/")[-1]
            for s in tags.splitlines()
            if re.fullmatch(re.escape(prefix) + r"[0-9.]+", s.split("/")[-1])
        ]
        ref = max(valid, key=lambda s: tuple(map(int, s[len(prefix) :].split("."))))
        row["target_tag"] = ref
    head = api(repo, "commits/" + ref + "?per_page=1")["sha"]
    pin = row["pin"]
    if head == pin:
        return {
            "url": row["url"],
            "head": head,
            "ahead": 0,
            "behind": 0,
            "common": head,
            "commits": [],
            "files": [],
        }
    path = "compare/" + pin + "..." + head + "?per_page=30"
    data = api(repo, path)
    n = data["ahead_by"]
    commits = data["commits"]
    if n > 30:
        commits += api(repo, path + "&page=" + str((n + 29) // 30))["commits"]
    return {
        "url": row["url"],
        "head": head,
        "ahead": n,
        "behind": data["behind_by"],
        "common": data["merge_base_commit"]["sha"],
        "commits": [
            c["sha"] + " " + c["commit"]["message"].split("\n")[0]
            for c in reversed(commits)
        ],
        "files": [f["filename"] for f in data.get("files", [])],
    }


def metadata(row):
    row["context"] = []
    for check in row["checks"]:
        url = check["url"]
        if not url.startswith(GH):
            continue
        repo = url[len(GH) :]
        entry = {"url": url}
        row["context"].append(entry)
        for key, path in [
            ("release", "releases?per_page=5"),
            ("issues", "issues?state=open&per_page=20"),
        ]:
            try:
                items = api(repo, path)
                if key == "release":
                    entry[key] = next(
                        (i["tag_name"] for i in items if not i["prerelease"]), None
                    )
                else:
                    entry[key] = [
                        [i["number"], i["title"]]
                        for i in items
                        if "pull_request" not in i
                    ]
            except (ValueError, subprocess.TimeoutExpired):
                entry[key + "_error"] = True


def scan():
    base = git("rev-parse", "HEAD")
    rows = inventory(base)
    if not shutil.which("gh"):
        raise ValueError("Install and authenticate gh before scanning")
    stamp = fingerprint(rows, ROOT)
    OUT.mkdir(parents=True, exist_ok=True)
    with futures.ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(collect, sorted(rows, key=lambda r: not r["active"])))
    if git("rev-parse", "HEAD") != base or stamp != fingerprint(rows, ROOT):
        raise ValueError("HEAD changed during scan")
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = OUT / (now + ".json")
    dest.write_text(
        json.dumps({"base": base, "date": now, "rows": rows, "stamp": stamp}, indent=2)
    )
    print(dest)
    from render import render

    render(dest)
    if any("error" in c for row in rows for c in row["checks"]):
        raise SystemExit("Incomplete comparison coverage. See the local report.")


if __name__ == "__main__":
    scan()
