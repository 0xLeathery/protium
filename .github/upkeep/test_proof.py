import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import review

PR = dict(draft=False, number=1, title="Setup", body="Body", head=dict(sha="a"*40), base=dict(sha="b"*40))


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.output = Path(tmp.name) / "out"
        self.env = dict(GITHUB_OUTPUT=str(self.output), GITHUB_SHA="b"*40, GITHUB_WORKFLOW_SHA="b"*40,
                        GITHUB_RUN_ID="22", GITHUB_RUN_ATTEMPT="1", PROTIUM_PROOF="review")

    @patch("subprocess.check_output", return_value="b"*40)
    def test_binds_inputs(self, git):
        row = review.revision(PR)
        for pr in (PR, dict(PR, title="Changed"), dict(PR, body="Edited"), dict(PR, head=dict(sha="c"*40))):
            review.receipt("review", [review.revision(pr)], self.env)
        review.receipt("review", [row], dict(self.env, GITHUB_RUN_ATTEMPT="2"))
        self.assertEqual(len(set(self.output.read_text().splitlines())), 5)
        for line in self.output.read_text().splitlines():
            self.assertRegex(line, r"^receipt=review-1-[a-f0-9]{64}$")
        with self.assertRaises(ValueError):
            review.receipt("review", [row], dict(self.env, GITHUB_WORKFLOW_SHA="d"*40))
        git.return_value = "a"*40
        with self.assertRaises(ValueError):
            review.receipt("review", [row], self.env)

    def test_refresh_before_pr_receipt(self):
        event = self.output.with_name("event")
        pr = dict(PR, state="open")
        event.write_text(json.dumps(dict(pull_request=pr)))
        env = dict(self.env, VERIFY_PR_EVENT="1", GITHUB_EVENT_PATH=str(event))
        with patch.dict(os.environ, env, clear=True), patch("sys.argv", ["review.py", "--pr", "1"]), \
                patch.object(review, "check"), patch("subprocess.check_output", return_value=json.dumps(pr)):
            for delta in (dict(title="Edit"), dict(body="Edit"), dict(draft=True), dict(state="closed"),
                          dict(base=dict(sha="c"*40)), dict(head=dict(sha="d"*40))):
                with patch.object(review, "read_api", return_value=dict(pr, **delta)), \
                        self.assertRaisesRegex(ValueError, "changed before"):
                    review.main()
                self.assertFalse(self.output.exists())
            with patch.object(review, "read_api", return_value=pr), patch.object(review, "receipt") as emit:
                review.main()
                emit.assert_called_once()

    def test_mutable_evidence_rechecked_before_receipt(self):
        event = self.output.with_name("event")
        pr = dict(PR, state="open")
        event.write_text(json.dumps(dict(pull_request=pr)))
        env = dict(self.env, VERIFY_PR_EVENT="1", GITHUB_EVENT_PATH=str(event))
        with patch.dict(os.environ, env, clear=True), patch("sys.argv", ["review.py", "--pr", "1"]), \
                patch("subprocess.check_output", return_value=json.dumps(pr)), \
                patch.object(review, "read_api", return_value=pr), patch.object(review, "receipt") as emit:
            for reason in ("closed issue", "new duplicate", "new closing link"):
                with patch.object(review, "check", side_effect=[[], ValueError(reason)]), \
                        self.assertRaisesRegex(ValueError, reason):
                    review.main()
            emit.assert_not_called()

    def test_refresh_competing_closing_reference_on_unchanged_head(self):
        from test_delivery import ISSUE, TARGET, BODY
        self.addCleanup(review.reference_inventory.cache_clear)
        event = self.output.with_name("event")
        pr = dict(PR, body=ISSUE, state="open", commits=1)
        other = dict(PR, number=888, body=BODY)
        event.write_text(json.dumps(dict(pull_request=pr)))
        env = dict(self.env, VERIFY_PR_EVENT="1", GITHUB_EVENT_PATH=str(event))
        linked = [dict(number=121, repository=dict(nameWithOwner=review.REPO))]
        results = [([], ("First",)), ([], ("Own",)), (linked, ("First",))]
        with patch.dict(os.environ, env, clear=True), patch("sys.argv", ["review.py", "--pr", "1"]), \
                patch("subprocess.check_output", return_value=json.dumps(pr)), \
                patch.object(review, "open_pulls", return_value=[pr, other]), \
                patch.object(review, "read_api", side_effect=lambda path: TARGET if path == "issues/121" else pr), \
                patch.object(review, "commit_evidence", side_effect=results), patch.object(review, "receipt") as emit:
            with self.assertRaisesRegex(ValueError, "duplicate work with PR #888"):
                review.main()
            emit.assert_not_called()

    def test_rehearsal_does_not_emit_receipt(self):
        with patch.dict(os.environ, dict(self.env, PROTIUM_PROOF="audit"), clear=True), \
                patch("sys.argv", ["review.py", "--pr", "1"]), patch.object(review, "check"), \
                patch("subprocess.check_output", return_value='{"body":"sample"}'):
            review.main()
        self.assertFalse(self.output.exists())

    def test_closed_issue_during_audit_prevents_receipt(self):
        from test_delivery import ISSUE, TARGET
        pr = dict(PR, body=ISSUE, state="open", commits=1)
        with patch.dict(os.environ, dict(self.env, PROTIUM_PROOF="audit"), clear=True), \
                patch("sys.argv", ["review.py"]), patch.object(review, "pages", return_value=[]), \
                patch.object(review, "recent_work", return_value=[]), patch.object(review, "check_links"), \
                patch.object(review, "read_api", side_effect=[pr, TARGET, pr, dict(TARGET, state="closed")]), \
                patch.object(review, "open_pulls", return_value=[pr]), patch.object(review, "receipt") as emit:
            with self.assertRaisesRegex(ValueError, "live open Protium issue"):
                review.main()
            emit.assert_not_called()

    def test_audit_with_advice_and_inventory_drift(self):
        with patch.dict(os.environ, dict(self.env, PROTIUM_PROOF="audit"), clear=True), \
                patch("sys.argv", ["review.py"]), patch.object(review, "pages", return_value=[]), \
                patch.object(review, "review", return_value=["Discussion follow-up"]), \
                patch.object(review, "recent_work", return_value=[]), patch.object(review, "check"), \
                patch.object(review, "read_api", return_value=PR), patch("sys.stdout", new_callable=io.StringIO), \
                patch("subprocess.check_output", return_value="b"*40), \
                patch.object(review, "open_pulls", side_effect=[[PR], [dict(PR, draft=True)], [PR], [PR], [PR]]):
            with self.assertRaisesRegex(ValueError, "inventory changed"):
                review.main()
            self.assertFalse(self.output.exists())
            review.main()
        self.assertRegex(self.output.read_text(), r"^receipt=audit-1-[a-f0-9]{64}\n$")
