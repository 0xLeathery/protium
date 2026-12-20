import io
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import convert_drafts
import review

CARD = "https://github.com/users/0xLeathery/projects/6?pane=issue&itemId=123"
BODY = f"""Project: G7
Task: {CARD}
Status: Testing
Verified: Both cache trials passed
Discussions: Roundup"""
ITEM = dict(isArchived=False, databaseId=123, updatedAt="", status=dict(name="Testing"),
            content=dict(__typename="DraftIssue", title="[G7] Cache", body="Evidence"))
PR = dict(number=4, draft=False, state="open", body=BODY)


class ProjectCards(unittest.TestCase):
    def test_lookup_and_preflight(self):
        with patch.object(review, "pages", return_value=[ITEM]), \
                patch.dict("os.environ", {"GH_TOKEN": "fixture"}), \
                patch.object(review, "open_pulls", return_value=[]), \
                patch("sys.argv", ["review.py", "--task", "G7"]), \
                patch("sys.stdout", new_callable=io.StringIO) as out:
            review.main()
            self.assertEqual(out.getvalue().strip(), CARD)
            with patch("sys.argv", ["review.py", "--prepare", "-"]), \
                    patch("sys.stdin", io.StringIO(BODY)):
                review.main()
            review.check(BODY, PR)
            self.assertEqual(list(review.audit_delivery(
                {"G7": ("Testing", "", "")}, {"G7": CARD}, [PR])), [])

    def test_invalid_card_links_and_closing_directives(self):
        for body in (BODY.replace("123", "124"), BODY.replace("/6?", "/7?"),
                     BODY.replace("Task:", "Link:"), BODY+"\nTask: "+CARD,
                     BODY+"\nCloses #72", BODY+"\nFixes: #95",
                     BODY+"\nResolves 0xLeathery/protium#95", BODY.replace("Verified:", "Note:")):
            with self.subTest(body=body), self.assertRaises(ValueError):
                review.delivery(dict(PR, body=body), "G7", CARD, [])
        with self.assertRaises(ValueError):
            review.delivery(dict(PR, draft=True), "G7", CARD, [])

    def test_duplicate_url_and_key(self):
        for text in ("Task: "+CARD, "Project: G7"):
            with self.assertRaisesRegex(ValueError, "PR #5"):
                review.delivery(PR, "G7", CARD, [PR, dict(number=5, body=text)])

    def test_archived_card_and_new_issue_do_not_qualify(self):
        with patch.object(review, "pages", return_value=[dict(ITEM, isArchived=True)]), \
                self.assertRaises(ValueError):
            review.check(BODY, PR)
        with self.assertRaises(ValueError):
            review.delivery(dict(PR, body=BODY.replace("Task: "+CARD, "Closes #123")),
                            "G7", "https://github.com/0xLeathery/protium/issues/123", [])

    def test_converter_and_installer_refuse_publication(self):
        with patch.object(convert_drafts.subprocess, "run") as run, self.assertRaises(RuntimeError):
            convert_drafts.api(convert_drafts.CONVERT, item="x")
        run.assert_not_called()
        folder = Path(__file__).parent
        for cmd in ([sys.executable, "-IB", str(folder/"convert_drafts.py"), "--apply"],
                    ["/bin/bash", str(folder/"install-conversion-agent")]):
            result = subprocess.run(cmd, capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("retired" if "--apply" in cmd else "refused", result.stderr)
