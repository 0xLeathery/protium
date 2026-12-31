import datetime as dt
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import communications as c
import review

NOW = dt.datetime(2026, 12, 21, 9, 17, tzinfo=c.BRISBANE)
PR = dict(number=65, title="[R7] Test the roundup", mergedAt="2026-12-19T08:00:00Z",
          body="Discussions: Roundup")
LINK = c.ROOT + "/discussions/54"
THREAD = dict(number=54, title="Testing", body="See #65", createdAt="2026-12-19T09:00:00Z",
              authorAssociation="OWNER", author={"login": "owner"}, url=LINK,
              category=dict(id="cat", slug="general"), comments=dict(totalCount=0))
PLAN = c.roundup([PR], NOW)
BOT = dict(THREAD, title=PLAN[0], body=PLAN[1], author={"login": "github-actions"},
           authorAssociation="NONE")


def choice(value):
    return dict(PR, body="Discussions: " + value)


class CommunicationTests(unittest.TestCase):
    def test_brisbane_is_monday_even_when_utc_is_sunday(self):
        utc = NOW.astimezone(dt.timezone.utc)
        self.assertEqual(utc.weekday(), 6)
        self.assertEqual(c.week(utc), (dt.date(2026, 12, 14), dt.date(2026, 12, 21)))
        rows = [dict(PR, number=i, mergedAt=when) for i, when in enumerate([
            "2026-12-13T13:59:59Z", "2026-12-13T14:00:00Z",
            "2026-12-20T13:59:59Z", "2026-12-20T14:00:00Z"], 1)]
        title, text = c.roundup(rows[::-1], utc)
        self.assertIn("2026-12-20", title)
        self.assertEqual(text, c.roundup(rows, NOW)[1])
        self.assertIn("/pull/2", text)
        self.assertIn("/pull/3", text)
        self.assertEqual(text.count("/pull/"), 2)

    def test_quiet_week_and_no_publication_of_private_notes(self):
        excluded = choice("None - Maintainer only work")
        self.assertIsNone(c.roundup([excluded], NOW))
        self.assertEqual(list(c.audit([excluded], [], NOW)), [])
        pr = dict(choice("Planned - confidential notes"), title="@everyone `\n## hello")
        body = c.roundup([pr], NOW)[1]
        for forbidden in ("confidential", "@everyone", "\n##"):
            self.assertNotIn(forbidden, body)
        self.assertEqual(body.count("`"), 2)

    def test_direct_reply_needs_specific_new_visible_maintainer_reference(self):
        pr = choice(LINK)
        self.assertFalse(list(c.audit([pr], [THREAD], NOW)))
        for wrong in [dict(number=5), dict(body="See #650"), dict(createdAt="2026-12-01T00:00:00Z"),
                      dict(authorAssociation="NONE"), dict(isMinimized=True), dict(body="No reference")]:
            self.assertEqual(list(c.audit([pr], [dict(THREAD, **wrong)], NOW)), [pr])
        thread = dict(THREAD, body="", comments=dict(totalCount=1))
        with patch.object(c, "pages", return_value=[dict(THREAD, body=c.ROOT + "/pull/65")]):
            self.assertFalse(list(c.audit([pr], [thread], NOW)))

    def test_each_missing_promise_is_reported_once_per_pr(self):
        other = c.ROOT + "/discussions/55"
        pr = choice(LINK + "\nDiscussions: " + other + "\nDiscussions: " + LINK)
        with patch("builtins.print") as log:
            self.assertEqual(list(c.audit([pr], [], NOW)), [pr])
        missing = [str(call) for call in log.call_args_list if "missing commitment" in str(call)]
        self.assertEqual(len(missing), 2)
        self.assertIn(LINK, missing[0])
        self.assertIn(other, missing[1])

    def test_each_distinct_promise_needs_distinct_evidence(self):
        other = dict(THREAD, url=c.ROOT + "/discussions/55", number=55)
        for first in ("Planned - Explain setup", LINK):
            pr = choice(first + "\nDiscussions: Planned - Describe migration")
            self.assertEqual(list(c.audit([pr], [THREAD], NOW)), [pr])
            self.assertEqual(list(c.audit([pr], [THREAD, THREAD], NOW)), [pr])
            self.assertFalse(list(c.audit([pr], [THREAD, other], NOW)))

    def test_roundup_cannot_replace_a_promised_reply(self):
        for value in ("Planned - Reply", LINK):
            ambiguous = choice("Roundup\nDiscussions: " + value)
            self.assertIsNone(c.roundup([ambiguous], NOW))
            self.assertEqual(list(c.audit([ambiguous], [], NOW)), [ambiguous])
            self.assertFalse(list(c.audit([ambiguous], [THREAD], NOW)))
        short = choice("Planned - Reply")
        self.assertEqual(list(c.audit([short], [], NOW)), [short])
        promised = choice("Planned - Post in General")
        self.assertEqual(list(c.audit([promised, PR], [BOT], NOW)), [promised])
        self.assertEqual(list(c.audit([PR], [THREAD], NOW)), [PR])
        self.assertFalse(list(c.audit([PR], [], NOW - dt.timedelta(days=1))))

    def test_missing_or_ambiguous_decision_is_advice_only(self):
        for row in (dict(PR, body=""), choice("Roundup\nDiscussions: Roundup"),
                    choice("Planned - "), choice(c.ROOT + "/discussions/bad")):
            with patch("builtins.print") as output:
                self.assertEqual(list(c.audit([row, PR], [], NOW)), [PR])
                self.assertIn("Advice", output.call_args_list[0].args[0])
            self.assertIsNone(c.roundup([row], NOW))

    def test_publish_once_and_check_the_result(self):
        repo = dict(repository=dict(id="r", isPrivate=False, discussionCategories=dict(
            nodes=[dict(slug="announcements", id="wrong"), THREAD["category"]])))
        created = dict(createDiscussion=dict(discussion=dict(id="new")))
        with patch.object(c, "api", side_effect=[repo, created, dict(node=BOT)]) as call:
            self.assertEqual(c.publish(PLAN, []), LINK)
            self.assertEqual(call.call_args_list[1].kwargs["category"], "cat")
            self.assertEqual(c.publish(PLAN, [BOT]), LINK)
            with self.assertRaises(ValueError):
                c.publish(PLAN, [dict(BOT, body="changed")])
            self.assertEqual(call.call_count, 3)
        with patch.object(c, "api", side_effect=[repo, created, dict(node=THREAD)]):
            with self.assertRaises(ValueError):
                c.publish(PLAN, [])
        repo["repository"]["discussionCategories"]["nodes"] = []
        with patch.object(c, "api", return_value=repo) as call, self.assertRaises(ValueError):
            c.publish(PLAN, [])
        self.assertEqual(call.call_count, 1)

    def test_pagination(self):
        page = {"items": dict(nodes=[1], pageInfo=dict(hasNextPage=True, endCursor="same"))}
        with patch.object(c, "api", return_value=dict(repository=page)), self.assertRaises(ValueError):
            list(c.pages("", "items"))

    def test_only_schedule_can_publish(self):
        for event in ("push", "pull_request_target", "workflow_dispatch"):
            with patch.dict(os.environ, GITHUB_EVENT_NAME=event, GITHUB_REPOSITORY=c.REPO,
                            GITHUB_REF="refs/heads/macos-port"), \
                    patch("sys.argv", ["communications.py", "--publish"]), self.assertRaises(ValueError):
                c.main()
        workflow = (Path(__file__).parents[1] / "workflows/upkeep.yml").read_text()
        readonly, writer = workflow.split("  weekly-general:")
        self.assertNotIn("discussions: write", readonly)
        self.assertNotIn("--publish", readonly)
        self.assertNotIn("PROTIUM_PROJECTS_READ", writer)
        self.assertIn("github.event_name == 'schedule'", writer)

    def test_main_read_only_overdue_and_publication(self):
        with patch("sys.argv", ["communications.py"]), patch.object(c, "pages", side_effect=[
                [choice("Planned - Post a guide")], []]), patch.object(c, "publish") as publish, \
                patch.object(c, "dt", wraps=dt) as clock:
            clock.datetime.now.return_value = NOW
            clock.datetime.fromisoformat.side_effect = dt.datetime.fromisoformat
            with self.assertRaises(SystemExit) as error:
                c.main()
            self.assertEqual(error.exception.code, 1)
            publish.assert_not_called()
        with patch.dict(os.environ, GITHUB_EVENT_NAME="schedule", GITHUB_REPOSITORY=c.REPO,
                        GITHUB_REF="refs/heads/macos-port"), \
                patch("sys.argv", ["communications.py", "--publish"]), \
                patch.object(c, "pages", side_effect=[[PR], [], [BOT]]), \
                patch.object(c, "publish", return_value=LINK) as publish, \
                patch.object(c, "dt", wraps=dt) as clock:
            clock.datetime.now.return_value = NOW
            clock.datetime.fromisoformat.side_effect = dt.datetime.fromisoformat
            c.main()
            publish.assert_called_once_with(PLAN, [])

    def test_roundup_choice_passes_project_review(self):
        from test_review import BODY
        with patch.object(review, "open_pulls", return_value=[]):
            review.check(BODY.split("Discussions:")[0] + "Discussions: Roundup")
