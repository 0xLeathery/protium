import datetime as dt
import json
import unittest
from unittest.mock import patch

import review

BODY = """Project: R5
Status: Testing
Discussions: None - Internal development workflow"""
TIME = "2026-12-01T00:00:00Z"
NOW = dt.datetime(2026, 12, 9, tzinfo=dt.timezone.utc)


class ReviewTests(unittest.TestCase):
    def test_pr(self):
        with patch.object(review, "projects", return_value={"R5": ("Testing", TIME, "")}):
            review.check(BODY)
            review.check(BODY.replace("None", "Planned"))
            for body in ("", "<!--" + BODY + "-->", BODY.replace("R5", "G1"),
                         BODY.replace("Testing", "Done"), BODY.replace("Testing", "In Progress"),
                         BODY + "\nStatus: Testing", BODY.split("Discussions")[0],
                         BODY.split("None")[0] + "None - TBD"):
                with self.subTest(body=body), self.assertRaises(ValueError):
                    review.check(body)

    def test_discussion_link(self):
        with patch.object(review, "projects", return_value={"R5": ("Testing", TIME, "")}), \
             patch.object(review, "pages", return_value=[{"number": 49}]):
            body = BODY.split("None")[0] + review.DISCUSSION
            review.check(body + "49")
            with self.assertRaises(ValueError):
                review.check(body + "42")

    def test_stale_and_blocked(self):
        rows = {"R5": ("Testing", TIME, "Depends on [G1](link), [A2](link)"),
                "G1": ("Done", TIME, ""), "A7": ("Awaiting verification", TIME, "")}
        self.assertEqual(list(review.review(rows, [], NOW)), [
            "R5 has had no update for 8 days", "R5 is waiting on A2", "A7 needs verification"])

    def test_questions_and_unanswered_posts(self):
        thread = dict(number=1, authorAssociation="NONE", isAnswered=False, closed=False,
                      comments={"totalCount": 0}, category={"isAnswerable": False})
        question = dict(thread, number=2, category={"isAnswerable": True}, comments={"totalCount": 3})
        threads = [thread, question, dict(thread, authorAssociation="OWNER"),
                   dict(question, closed=True), dict(question, isAnswered=True)]
        self.assertEqual(len(list(review.review({}, threads, NOW))), 2)

    def test_pagination_and_errors(self):
        def page(more):
            return json.dumps(dict(data=dict(nodes=[1], pageInfo=dict(hasNextPage=more, endCursor="next"))))
        with patch("subprocess.check_output", side_effect=[page(True), page(False), '{"errors":[{}]}']):
            self.assertEqual(list(review.pages("", ())), [1, 1])
            with self.assertRaises(ValueError):
                list(review.pages("", ()))

    def test_duplicate_key(self):
        item = dict(isArchived=False, updatedAt=TIME, content=dict(title="[R5] Task", body=""), status=None)
        with patch.object(review, "pages", return_value=[item, item]), self.assertRaises(ValueError):
            review.projects("R")

    def test_follow_up(self):
        pr = dict(merged_at=TIME, number=5, body="Discussions: Planned - Reply to the idea")
        release = dict(published_at=TIME, html_url="https://github.com/0xLeathery/protium/releases/1")
        with patch("subprocess.check_output", side_effect=[
                json.dumps([[pr, dict(pr, merged_at=None), dict(pr, body="")]]),
                json.dumps([[release]])]):
            self.assertEqual(len(list(review.recent_work(NOW))), 2)
