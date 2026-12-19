import copy
import json
import unittest
from unittest.mock import patch

import convert_drafts as c


def card(key, kind="DraftIssue", status="In Progress", archived=False):
    return dict(id=key, isArchived=archived, content=dict(__typename=kind, id="draft"+key),
                status=dict(name=status) if status else None)


def page(number, rows, more=False):
    return dict(viewer=dict(login=c.OWNER),
                repository=dict(id=c.REPO_ID, nameWithOwner=c.REPO,
                                isArchived=False, hasIssuesEnabled=True),
                node=dict(id=c.BOARDS[number], number=number, owner=dict(login=c.OWNER),
                          public=True, closed=False, repositories=dict(nodes=[dict(id=c.REPO_ID)]),
                          items=dict(nodes=rows, pageInfo=dict(hasNextPage=more, endCursor="next"))))


def run_sync(fake, apply=True):
    report = dict(boards={}, converted=[])
    with patch.object(c, "api", side_effect=fake):
        c.sync(apply, report)
    return report


class ConversionTests(unittest.TestCase):
    def test_four_boards_pagination_and_repeat(self):
        converted = []
        def fake(query, **args):
            if query == c.SCAN:
                n = next(n for n, board in c.BOARDS.items() if board == args["board"])
                if not args["cursor"]:
                    return page(n, [card("skip", status="Ready")], True)
                return page(n, [card(str(n), "Issue" if n in converted else "DraftIssue")])
            n = int(args["item"])
            if query == c.CHECK:
                data = page(n, [])
                data["node"] = dict(card(str(n)), project=data["node"])
                return data
            self.assertEqual((query, args["repo"]), (c.CONVERT, c.REPO_ID))
            converted.append(n)
            item = card(str(n), "Issue")
            item["content"].update(number=n, repository=dict(id=c.REPO_ID))
            return dict(convertProjectV2DraftIssueItemToIssue=dict(item=item))
        self.assertEqual(run_sync(fake, False)["eligible"], 4)
        self.assertEqual(converted, [])
        self.assertEqual(run_sync(fake)["converted"], [6, 7, 8, 9])
        self.assertEqual(run_sync(fake)["eligible"], 0)
        self.assertEqual(converted, [6, 7, 8, 9])

    def test_only_active_drafts(self):
        for status in (None, "Backlog", "Ready", "Testing", "Awaiting verification", "Done"):
            self.assertFalse(c.eligible(card("1", status=status)))
        for kind in ("Issue", "PullRequest", "Redacted"):
            self.assertFalse(c.eligible(card("1", kind)))
        self.assertFalse(c.eligible(card("1", archived=True)))

    def test_recheck_before_mutation(self):
        for changed in (card("1", "Issue"), card("1", archived=True),
                        card("1", status="Ready"), card("2"), None):
            data = page(6, [])
            data["node"] = dict(changed, project=data["node"]) if changed else None
            responses = [page(n, [card("1")] if n == 6 else []) for n in c.BOARDS]
            self.assertEqual(run_sync(responses + [data])["converted"], [])

    def test_wrong_destination_or_account(self):
        good = page(6, [])
        for field, name, bad in (("viewer", "login", "other"), ("repository", "id", "other"),
                                 ("node", "id", c.BOARDS[9]), ("node", "public", False),
                                 ("node", "closed", True), ("node", "repositories", dict(nodes=[]))):
            data = copy.deepcopy(good)
            data[field][name] = bad
            with self.assertRaises(RuntimeError):
                run_sync([data])

    def test_incomplete_scan_prevents_writes(self):
        with self.assertRaises(RuntimeError):
            run_sync([page(6, [card("1")]), page(7, [], True), page(7, [], True)])
        with patch.object(c.subprocess, "run") as gh:
            gh.return_value.returncode = 0
            gh.return_value.stdout = json.dumps(dict(data=page(6, []), errors=[{}]))
            with self.assertRaises(RuntimeError):
                c.api(c.SCAN)
