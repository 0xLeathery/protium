import json
import unittest
from unittest.mock import patch

import review

BODY = """Project: G7
Status: Testing
Discussions: Roundup
Closes #72
Verified: Cold and repeat launches passed."""
PR = dict(number=94, state="open", draft=False, body=BODY, head=dict(sha="abc"))
ISSUE = dict(title="[G7] Cache", body="", state="OPEN",
             url="https://github.com/0xLeathery/protium/issues/72")


class DeliveryTests(unittest.TestCase):
    def run_cli(self, pr=PR, issue=ISSUE, others=(), status="Testing"):
        item = dict(isArchived=False, updatedAt="", status=dict(name=status), content=issue)
        pages = [[], list(others) + [pr]]
        with patch("sys.argv", ["review.py", "--pr", "94"]), \
                patch.dict("os.environ", {"GH_TOKEN": "fixture", "EXPECTED_HEAD": "abc"}), \
                patch.object(review, "pages", return_value=[item]), \
                patch("subprocess.check_output", side_effect=[json.dumps(pr), json.dumps(pages)]):
            review.main()

    def test_single_delivery(self):
        self.run_cli(others=[dict(number=4, body="Project: G70\nCloses #720"),
                             dict(number=5, body="<!-- Project: G7\nCloses #72 -->")])
        self.run_cli(dict(PR, body=BODY.replace("\n", "\r\n")))

    def test_same_task_or_issue_on_later_page(self):
        for body in ("Project: G7", "Closes #72"):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "PR #5"):
                self.run_cli(others=[dict(number=5, body=body)])

    def test_only_live_open_issue(self):
        for issue in (dict(ISSUE, state="CLOSED"), dict(ISSUE, url=ISSUE["url"]+"1"),
                      dict(title=ISSUE["title"], body="")):
            with self.subTest(issue=issue), self.assertRaisesRegex(ValueError, "open issue"):
                self.run_cli(issue=issue)

    def test_held_or_unverified(self):
        for pr in (dict(PR, draft=True), dict(PR, state="closed"),
                   dict(PR, body=BODY.replace("Verified:", "Notes:")),
                   dict(PR, body=BODY.replace("Verified:", "Verified: Pending ")),
                   dict(PR, body=BODY+"\nHold merge for testing"),
                   dict(PR, body=BODY+"\nFixes #77"), dict(PR, body=BODY+"\nCloses #77"),
                   dict(PR, body=BODY.replace("Closes #72", "<!-- Closes #72 -->"))):
            with self.subTest(pr=pr), self.assertRaises(ValueError):
                self.run_cli(pr)
        for status in ("In Progress", "Awaiting verification"):
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, "non-draft"):
                self.run_cli(dict(PR, body=BODY.replace("Testing", status)), status=status)

    def test_prepare_before_publication(self):
        import io
        for pulls in ([], [PR]):
            with patch("sys.argv", ["review.py", "--prepare", "-"]), \
                    patch.dict("os.environ", {"GH_TOKEN": "fixture"}), \
                    patch("sys.stdin", io.StringIO(BODY)), \
                    patch.object(review, "pages", return_value=[
                        dict(isArchived=False, updatedAt="", status=dict(name="Testing"), content=ISSUE)]), \
                    patch.object(review, "open_pulls", return_value=pulls):
                if pulls:
                    with self.assertRaisesRegex(ValueError, "PR #94"):
                        review.main()
                else:
                    review.main()

    def test_weekly_rechecks_task_and_pr_drift(self):
        rows = {"G7": ("Testing", "", "")}
        issues = {"G7": ISSUE["url"]}
        self.assertEqual(list(review.audit_delivery(rows, issues, [PR])), [])
        self.assertEqual(len(list(review.audit_delivery(rows, {}, [PR]))), 2)
        self.assertEqual(len(list(review.audit_delivery(rows, issues, [PR, dict(PR, number=95)]))), 2)
        rows["G7"] = ("In Progress", "", "")
        self.assertIn("no longer", next(review.audit_delivery(rows, issues, [PR])))

    def test_hosted_review_requires_credentials_before_api_calls(self):
        with patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}, clear=True), \
                patch("sys.argv", ["review.py", "--pr", "94"]), \
                patch("subprocess.check_output") as api:
            with self.assertRaisesRegex(ValueError, "Missing PROTIUM_PROJECTS_READ"):
                review.main()
            api.assert_not_called()
