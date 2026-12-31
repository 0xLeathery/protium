"""Offline contracts for the preview."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import render
import review
import scan


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.row = {
            "id": "mac/fex",
            "name": "fex",
            "pin": "a" * 40,
            "active": True,
            "ref": "HEAD",
            "source": "build-fex.sh",
            "url": scan.GH + "athei/FEX",
            "context": [],
            "checks": [
                {
                    "url": scan.GH + "athei/FEX",
                    "ahead": 3,
                    "behind": 2,
                    "head": review.NOTES["fex"][0] + "a" * 30,
                    "common": "c" * 40,
                    "files": ["<script>bad()</script>"],
                    "commits": [],
                    "trial": {
                        "applied": True,
                        "baseline": 3,
                        "commits": [s + "0" * 30 for s in review.SERIES["fex"]],
                    },
                }
            ],
        }

    def test_inventory(self):
        rows = scan.inventory("HEAD")
        links = {
            line.split(maxsplit=3)[3]: line.split()[2]
            for line in scan.git("ls-tree", "-r", "HEAD").splitlines()
            if line.startswith("160000 ")
        }
        self.assertEqual(
            {r["name"]: r["pin"] for r in rows if r["id"].startswith("git/")}, links
        )
        self.assertEqual(len(rows), len({r["id"] for r in rows}))
        by_id = {r["id"]: r for r in rows}
        self.assertNotEqual(by_id["git/FEX"]["url"], by_id["mac/fex"]["url"])
        self.assertEqual(by_id["git/wine"]["url"], scan.GH + "0xLeathery/protium-wine")
        self.assertEqual(
            by_id["mac/vulkan-headers"]["tag"], by_id["mac/vulkan-loader"]["tag"]
        )
        self.assertEqual(by_id["git/kaldi"]["ref"], "vosk")

    def test_no_stale_proposals(self):
        self.assertEqual(review.decide(self.row, review.STAMP)[0], "Backport")
        self.assertEqual(review.decide(self.row, "changed")[0], "Review")
        check = self.row["checks"][0]
        check["trial"]["applied"] = False
        self.assertEqual(review.decide(self.row, review.STAMP)[0], "Review")
        check["trial"]["applied"] = True
        check["head"] = "f" * 40
        self.assertEqual(review.decide(self.row, review.STAMP)[0], "Review")

    def test_missing_upstream(self):
        self.row["checks"] = [{"url": self.row["url"], "error": "<missing>"}]
        self.assertEqual(review.decide(self.row, review.STAMP)[0], "Unknown")
        self.assertIn("&lt;missing&gt;", render.compare(self.row["checks"][0]))

    def test_divergence(self):
        with patch.object(
            scan,
            "api",
            side_effect=[
                {"sha": "abc"},
                {
                    "ahead_by": 4,
                    "behind_by": 3,
                    "commits": [],
                    "merge_base_commit": {"sha": "base"},
                },
            ],
        ):
            c = scan.compare_api(self.row, "athei/FEX")
        self.assertEqual((c["ahead"], c["behind"], c["common"]), (4, 3, "base"))

    def test_static_history_and_dedupe(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(scan, "run", side_effect=AssertionError("unexpected process")),
        ):
            for t in ["20261201T020000Z", "20261208T020000Z"]:
                dest = Path(d, t + ".json")
                dest.write_text(
                    json.dumps(
                        {
                            "base": "123",
                            "stamp": review.STAMP,
                            "date": t,
                            "rows": [self.row],
                        }
                    )
                )
                render.render(dest)
                render.render(dest)
                html = Path(d, "index.html").read_text()
                self.assertNotIn("<script>bad()", html)
                self.assertIn("&lt;script&gt;", html)
                self.assertEqual(html.count("<article>"), 1)
                for output in (html, Path(d, t, "fex.md").read_text()):
                    self.assertNotIn("/projects/6", output)
                    self.assertIn(render.ROADMAP, output)
                    self.assertIn(render.task_url("fex"), output)
                self.assertEqual(list(Path(d, t).glob("*.md")), [Path(d, t, "fex.md")])
                self.assertIn("4f5a5c6dfa", Path(d, t, "fex.md").read_text())
            self.assertIn('data-change="Unchanged"', html)
            self.assertIn("20261201T020000Z.html", html)

    def test_evidence_reuses_project_issues(self):
        self.assertEqual(set(review.NOTES) - render.TASKS.keys(), set())
        for name, number in (("mesa", 68), ("dxmt", 69), ("vkd3d-proton", 70),
                             ("wine", 71), ("fex", 71)):
            self.assertEqual(render.task_url(name), f"https://github.com/0xLeathery/protium/issues/{number}")
        self.assertIn(render.task_url("fex"), render.draft(self.row))

    def test_new_leads_only(self):
        old = {"checks": [{"commits": ["a" * 40 + " old macOS fix"]}]}
        self.row["checks"][0]["commits"] = [
            "a" * 40 + " old macOS fix",
            "b" * 40 + " WOW64 crash",
            "c" * 40 + " docs",
        ]
        self.row["checks"] *= 2
        self.assertEqual(
            review.leads(self.row, old),
            [(self.row["url"] + "/commit/" + "b" * 40, "WOW64 crash")],
        )

    def test_trial_stops_at_conflict(self):
        commits = [s + "a" * 30 + " message" for s in review.SERIES["fex"]]
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(scan, "run", return_value=b"diff --git a/x b/x\n--- a/x\n"),
        ):
            Path(d, ".git").mkdir()
            calls = []

            def checkout(*args):
                calls.append(args)
                if args[0] == "apply" and args[1] != "local.patch":
                    raise ValueError("conflict")

            result = scan.trial(self.row, commits, ["local.patch"], [], checkout, d)
            self.assertEqual(result["error"], "conflict")
            self.assertNotIn("applied", result)
            self.assertEqual(len(calls), 3)
            self.assertEqual(calls[1], ("apply", "local.patch"))

    def test_wine_patch_review(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            patchfile = root / "wine.patch"
            patchfile.write_text("--- a/sync.c\n+++ b/sync.c\n@@ -1 +1 @@\n-old\n+fixed\n")
            source = root / "sync.c"
            history = []

            def g(*args):
                if args[0] == "log":
                    self.assertEqual(args[-2:], ("--", "sync.c"))
                    return "\n".join(history)
                return scan.git(*args, cwd=root)

            def inspect():
                return scan.wine_review(g, [patchfile], "base", "tip", ["sync.c"])

            source.write_text("old\n")
            self.assertEqual(inspect()["possible_replacements"], [])
            source.write_text("fixed\n")
            history.append("f" * 40 + " ntdll: <wake> during exit")
            result = inspect()
            self.assertEqual(result["possible_replacements"], ["wine.patch"])
            self.assertEqual(source.read_text(), "fixed\n")
            row = self.row
            row["name"] = "wine"
            check = row["checks"][0]
            check["wine_review"] = result
            check["patches"] = "Blocked — conflict"
            self.assertEqual(review.decide(row, review.STAMP)[0], "Review")
            html = render.compare(check)
            self.assertIn("Retirement candidate", html)
            self.assertIn("ntdll: &lt;wake&gt;", html)
            self.assertIn("Blocked", html)
            source.write_text("unrelated\n")
            check["wine_review"] = inspect()
            self.assertNotIn("Retirement candidate", render.compare(check))
            self.assertIn("failed to apply", review.decide(row, review.STAMP)[1])
            check["patches"] = "1 patch applied in scratch tree"
            self.assertIn("changed a patched", review.decide(row, review.STAMP)[1])


class ProjectLinks(unittest.TestCase):
    def test_unified_roadmap_preserves_history(self):
        self.assertEqual(render.ROADMAP, "https://github.com/0xLeathery/protium/projects")
        for name in ("fex", "wine", "mesa", "vkd3d-proton", "dxmt"):
            self.assertIn(name, render.TASKS)
