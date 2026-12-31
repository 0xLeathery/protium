import io
import json
import unittest
from unittest.mock import patch

import review
from test_review import BODY

ISSUE = "Issue: #121\n" + BODY.split("\n", 1)[1]
TARGET = dict(state="open", html_url=f"https://github.com/{review.REPO}/issues/121")
PR = dict(number=125, state="open", draft=False, title="Improve setup", body=ISSUE, head=dict(sha="abc"), commits=1)


class DeliveryTests(unittest.TestCase):
    def test_empty_outcome_and_competing_links(self):
        for field, text in (("Verified", "PASS - Zero checks completed"),
                            ("Verified", "PASS - tests did not finish successfully"),
                            ("Verified", "PASS - tests were not successful"),
                            ("Acceptance", "Acceptance criteria are pending")):
            with self.assertRaises(ValueError):
                review.required(field + ": " + text, field)
        self.assertEqual(review.reference(ISSUE + "\nRefs: #121"), "#121")
        for links in ("Related to #123", "Refs: #121, #123", "References: 0xLeathery/protium#123"):
            with self.assertRaises(ValueError):
                review.reference(ISSUE + "\n" + links)

    def test_negated_outcomes_and_decimal_timings(self):
        for term in ("passed", "passing", "succeeded", "succeeding", "successful",
                     "successfully", "verified", "matched", "reached"):
            for prefix in ("", "PASS - "):
                for negative in ("have not", "never", "haven't yet", "have not been"):
                    with self.subTest(term=term, negative=negative, prefix=prefix), self.assertRaises(ValueError):
                        review.required(f"Verified: {prefix}Tests {negative} {term}", "Verified")
        for duration in ("0.2 seconds", "0.05s", "1.25 ms", "0 milliseconds"):
            review.required(f"Verified: 12 tests passed {duration} after startup", "Verified")
            with self.assertRaises(ValueError):
                review.required(f"Verified: 12 tests run, 8 passed in {duration}", "Verified")

    def test_mixed_units_and_deferred_verification(self):
        for text in ("12 tests passed with 120 assertions", "12 tests passed, 120 assertions passed",
                     "12/12 passed - 12 tests completed with 120 assertions"):
            review.required("Verified: PASS - " + text, "Verified")
        for text in ("Testing is scheduled for tomorrow", "Verification deferred", "Will run tests",
                     "12 tests run, 10 passed with 120 assertions", "12 tests passed, 120 assertions, 80 assertions passed"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                review.required("Verified: PASS - " + text, "Verified")

    def test_observed_outcomes_and_test_prefix(self):
        for text in ("Plan to exercise the launcher", "Test completed with 2 crashes",
                     "12 tests passed, 2 crashes", "Tests passed, crashes: 2",
                     "12/12 passed - 120 assertions passed, only 9 tests passed"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                review.required("Verified: PASS - " + text, "Verified")
        for text in ("12/12 passed - 120 assertions passed",
                     "12/12 passed - 120 assertions passed with 12 tests",
                     "12/12 passed - 12 tests passed with 120 assertions",
                     "2 crash recovery tests passed", "12 tests passed, 0 crashes"):
            review.required("Verified: PASS - " + text, "Verified")

    def test_free_form_observations_receive_advice(self):
        for prefix in ("PASS - ", "PASS - 12/12 passed - "):
            body = BODY.replace("PASS - Invalid attempt tests passed", prefix + "The menu button opens Settings")
            self.assertIn("Confirm the observed behaviour against the reported test", review.check(body, pulls=[]))

    def test_unqualified_outcomes_apply_to_tests_in_either_order(self):
        for counts in ("120 assertions across 12 tests", "12 tests with 120 assertions"):
            for suffix in (" with 12 passing", ", 12 passed"):
                review.required("Verified: " + counts + suffix, "Verified")
            for n in (9, 120):
                with self.assertRaises(ValueError):
                    review.required(f"Verified: {counts} with {n} passing", "Verified")

    def test_conflicting_pass_counts_within_one_unit(self):
        for unit in ("tests", "assertions", "checks"):
            for prefix in ("", "PASS - "):
                with self.subTest(unit=unit, prefix=prefix), self.assertRaises(ValueError):
                    review.required(f"Verified: {prefix}12 {unit} passed but only 9 {unit} passed", "Verified")
        review.required("Verified: 12 tests passed and 9 checks passed", "Verified")
        review.required("Verified: 12 tests passed and 120 assertions passed", "Verified")

    def test_application_crash_overrides_success(self):
        for prefix in ("", "PASS - "):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                review.required(f"Verified: {prefix}12 tests passed but the application unexpectedly crashed", "Verified")
            review.required(f"Verified: {prefix}12 tests passed and the game never crashed", "Verified")
        for observation in ("12 tests passed but the application crashed",
                            "Tests passed, the app still crashes", "Game crashed after tests passed"):
            with self.assertRaises(ValueError):
                review.required("Verified: " + observation, "Verified")
        for result in ("Crash recovery test passed and the app reopened",
                       "The app crash recovery tests passed", "Tests passed, the app did not crash"):
            review.required("Verified: " + result, "Verified")

    def test_ready(self):
        with patch.object(review, "read_api", return_value=TARGET):
            for body in (ISSUE, ISSUE.replace("#121", TARGET["html_url"]), BODY):
                review.check(body.replace("\n", "\r\n"), pulls=[])

    @patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}, clear=True)
    def test_actions_requires_read_access_before_api_calls(self):
        with patch("sys.argv", ["review.py"]), patch("subprocess.check_output") as gh:
            with self.assertRaisesRegex(ValueError, "Missing GitHub read access"):
                review.main()
            gh.assert_not_called()

    @patch.dict("os.environ", {}, clear=True)
    def test_preflight(self):
        with patch("sys.argv", ["review.py", "--prepare", "-"]), patch("sys.stdin", io.StringIO(BODY)), \
                patch.object(review, "open_pulls", return_value=[]):
            review.main()

    @patch.dict("os.environ", {}, clear=True)
    def test_prepare_checks_title_without_loading_contributor_code(self):
        for title, message in (("Closes #121", "closing directives"), ("Work (#121)", "title reference")):
            with patch("sys.argv", ["review.py", "--prepare", "-", "--title", title]), \
                    patch("sys.stdin", io.StringIO(BODY)), self.assertRaisesRegex(ValueError, message):
                review.main()
        with patch.object(review, "read_api", return_value=TARGET):
            review.check(ISSUE, pulls=[], title="Improve setup (#121)")

    def test_duplicate_on_later_page(self):
        for text in (ISSUE, ISSUE.replace("#121", TARGET["html_url"]), "Related to #121."):
            with patch.object(review, "read_api", return_value=TARGET), \
                    patch("subprocess.check_output", return_value=json.dumps([[],[dict(PR,number=5,body=text)]])), \
                    self.assertRaisesRegex(ValueError, "PR #5"):
                review.check(ISSUE)
        with self.assertRaisesRegex(ValueError, "PR #5"):
            review.check(BODY, pulls=[dict(number=5,body=BODY.lower().replace("justification:", "Justification:"))])

    def test_existing_closing_reference(self):
        for text in ("Refs " + TARGET["html_url"], "Refs: #121", "Related to #110, #121", "Fixes #121", "Resolves 0xLeathery/protium#121", "Closes: " + TARGET["html_url"]):
            with patch.object(review, "read_api", return_value=TARGET), self.assertRaisesRegex(ValueError, "duplicate"):
                review.check(ISSUE, pulls=[dict(PR, number=5, body=text)])

    def test_rationale_punctuation(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            review.check(BODY, pulls=[dict(PR, number=5, body=BODY.replace("workflow", "workflow."))])

    def test_malformed_duplicate_rationale(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            review.check(BODY, pulls=[dict(PR, number=5, body=BODY + "\nIssue: #121")])

    def test_related_evidence_missing(self):
        with patch.object(review, "read_api", return_value=TARGET), self.assertRaisesRegex(ValueError, "incomplete"):
            review.check(ISSUE, pulls=[dict(number=99,body="Maintenance")])

    def test_title_and_related_references(self):
        with patch.object(review, "check_links") as links, self.assertRaisesRegex(ValueError, "closing"):
            review.check(BODY, dict(PR, title="Fixes #121"), [])
        links.assert_not_called()
        for row in (dict(title="Closes #121", body="Details"), dict(body="Related: #121")):
            with patch.object(review, "read_api", return_value=TARGET), self.assertRaisesRegex(ValueError, "duplicate"):
                review.check(ISSUE, pulls=[dict(PR, number=5, **row)])

    @staticmethod
    def page(oids, total, cursor=None, head="abc", links=(), message="Normal"):
        commits = dict(totalCount=total, nodes=[dict(commit=dict(oid=o, message=message)) for o in oids],
                       pageInfo=dict(hasNextPage=cursor is not None, endCursor=cursor))
        references = dict(totalCount=len(links), pageInfo=dict(hasNextPage=False),
                          nodes=[dict(number=n, repository=dict(nameWithOwner=review.REPO)) for n in links])
        row = dict(headRefOid=head, commits=commits, closingIssuesReferences=references)
        return json.dumps(dict(data=dict(repository=dict(pullRequest=row))))

    def test_extra_title_positions_and_success_phrases(self):
        self.assertEqual(review.reference(BODY + "\nSee other/repo#42"), review.reference(BODY))
        review.required("Verified: 12 passed of 12 tests", "Verified")
        review.required("Verified: 12 tests passed and 9 checks passed", "Verified")
        for outcome in ("passed", "succeeded", "successful", "verified", "matched"):
            review.required(f"Verified: 12 tests with 12 {outcome}", "Verified")
            for result in (f"12 tests with only 9 {outcome}", f"9 {outcome} of 12", f"0 {outcome} in the suite"):
                with self.assertRaises(ValueError):
                    review.required("Verified: " + result, "Verified")
        for metric in ("in 4 seconds", "across 3 shards", "in 2 minutes", "on macOS 15.5"):
            review.required(f"Verified: 12 tests passed {metric}", "Verified")
        for outcome in ("were successful", "have passed", "tests were marked as successful", "actually succeeded"):
            for prefix in ("", "PASS - "):
                review.required(f"Verified: {prefix}12 tests ran, 12 {outcome}", "Verified")
                with self.assertRaises(ValueError):
                    review.required(f"Verified: {prefix}12 tests ran, 9 {outcome}", "Verified")
        for relation in ("from", "of", "of the", "out of", "from a total of", "among", "against", "across"):
            review.required(f"Verified: 12 tests passed {relation} 12 tests", "Verified")
            with self.assertRaises(ValueError):
                review.required(f"Verified: 9 tests passed {relation} 12 tests", "Verified")
        review.required("Verified: 12 tests passed and 9 checks succeeded", "Verified")
        for sep in (" ran and ", " completed but only ", " were performed, of which ", ", ", "; ", ": ", " run, ", " — ", " total, "):
            for prefix in ("", "PASS - "):
                review.required(f"Verified: {prefix}12 tests{sep}12 passed", "Verified")
                with self.assertRaises(ValueError):
                    review.required(f"Verified: {prefix}12 tests{sep}9 passed", "Verified")
        for external in ("not0xLeathery/protium#121", "not-0xLeathery/protium#121"):
            self.assertEqual(review.reference(BODY + "\nRefs: " + external), review.reference(BODY))
            self.assertFalse(review.mentioned_issues("Refs: " + external))
            with patch.object(review, "check_links"):
                review.check(BODY, dict(PR, title=external), [])
        for title in ("#121 Improve startup", "Improve startup (#121)"):
            with self.assertRaisesRegex(ValueError, "title reference"):
                review.check(BODY, dict(PR, title=title), [])
        for prefix in ("", "PASS - "):
            review.required("Verified: " + prefix + "Steam launched successfully and reached the main menu", "Verified")
            for result in ("0 passed in unit suite", "12 tests run, only 9 passed", "9 passed of 12 tests"):
                with self.assertRaises(ValueError):
                    review.required("Verified: " + prefix + result, "Verified")

    def test_title_only_claim_is_not_ownership(self):
        invalid = dict(PR, number=222, title="Refs: #121", body=BODY)
        valid = dict(PR, title="Issues: #121")
        with patch.object(review, "check_links"), patch.object(review, "read_api", return_value=TARGET), \
                patch.object(review, "closing_targets", return_value=set()):
            for pulls in ([invalid, valid], [valid, invalid]):
                with patch("sys.stdout", new_callable=io.StringIO) as out:
                    review.check(ISSUE, valid, pulls)
                    self.assertIn("unconfirmed title reference", out.getvalue())
                with self.assertRaisesRegex(ValueError, "title reference"):
                    review.check(BODY, invalid, pulls)
                with self.assertRaisesRegex(ValueError, "title reference"):
                    review.check(ISSUE, dict(valid, title="Refs #123"), pulls)
                with self.assertRaisesRegex(ValueError, "duplicate"):
                    review.check(ISSUE, valid, [dict(valid, number=3)])
            review.check(BODY, dict(invalid, title="Improve diagnostics"), [])

    def test_large_pr_reads_every_page(self):
        pages = [self.page(list(range(100)), 251, "a"),
                 self.page(list(range(100, 200)), 251, "b", message="Fixes #987"),
                 self.page(list(range(200, 250)) + ["abc"], 251)]
        with patch("subprocess.check_output", side_effect=pages) as read:
            self.assertEqual(review.reference_inventory(998, "abc"), {987})
            self.assertIn("cursor=a", read.call_args_list[1].args[0])
            self.assertIn("cursor=b", read.call_args_list[2].args[0])

    def test_partial_or_inconsistent_commit_pages(self):
        data = json.loads(self.page(["abc"], 1, links=list(range(100))))
        first_links = data["data"]["repository"]["pullRequest"]["closingIssuesReferences"]
        first_links.update(totalCount=101, pageInfo=dict(hasNextPage=True, endCursor="links"))
        for n in (100, 99):
            more = json.loads(self.page(["abc"], 1, links=[n]))
            more["data"]["repository"]["pullRequest"]["closingIssuesReferences"]["totalCount"] = 101
            with patch("subprocess.check_output", side_effect=[json.dumps(data), json.dumps(more)]):
                if n == 100:
                    self.assertEqual(len(review.commit_evidence(1, "abc")[0]), 101)
                else:
                    with self.assertRaisesRegex(ValueError, "closing references"):
                        review.commit_evidence(1, "abc")
        first = self.page(["one"], 2, "next")
        for last in (self.page(["abc"], 2, head="changed"), self.page(["abc"], 3),
                     self.page(["abc"], 2, "next"), self.page(["one"], 2),
                     self.page([], 2), self.page(["abc"], 2, links=[9])):
            with patch("subprocess.check_output", side_effect=[first, last]), self.assertRaises(ValueError):
                review.reference_inventory(997, "abc")
        with patch("subprocess.check_output", return_value=self.page(["abc"], 2)), self.assertRaises(ValueError):
            review.reference_inventory(999, "abc")

    def test_existing_relationship(self):
        with patch.object(review, "read_api", return_value=TARGET), \
                patch.object(review, "closing_targets", return_value={121}), self.assertRaisesRegex(ValueError, "duplicate"):
            review.check(ISSUE, pulls=[dict(PR, number=5, body="Other work")])

    def test_external_reference_is_not_closure(self):
        self.assertIsNone(review.DIRECTIVE.search("Fixes https://github.com/owner/project/wiki/topic"))
        self.assertIsNotNone(review.DIRECTIVE.search("Fixes https://github.com/owner/project/issues/1"))

    def test_empty_contract(self):
        for field, detail in (("Acceptance","Criteria are undefined"), ("Justification","Engineering rationale is undefined"), ("Acceptance","Criteria are unmet"), ("Justification","No rationale exists")):
            with self.assertRaises(ValueError):
                review.required(field + ": " + detail, field)

    def test_incomplete_evidence(self):
        for text in (
            'The test suite never passed',
            'Tests timed out',
            'Tests not executed',
            '12 tests run with only 11 passing',
            'Tests run: 0',
            '0 passed in unit suite',
            '12 tests run, only 9 passed',
            '10 tests with only 9 passed',
            'Login test fails',
            'The tests were never run',
            'The suite was never run',
            'All tests crashed',
            'Only half passed',
            'Tests did not finish',
            'Run returned exit code 1',
            'Tests were not completed',
            'Tests did not succeed',
            'Tests were not started',
            'Tests were never executed',
            'Two test errors',
            'Zero of twelve tests passed',
            '10/12 checks passed',
            '9 / 10 tests passed',
            '9 tests passed out of 10',
            'Passed 2 of 3 tests',
            'Tests passed but validation was not successful',
            'Confirmed regression still persists',
            'No tests ran',
            'Tests did not pass',
            'one test passed and another failed',
            'Tests failed',
            'Testing pending',
            'CI is failing',
            'Build: failed',
            '2 failures',
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                review.required("Verified: PASS - " + text, "Verified")
        for metric in ("400 milliseconds", "2 seconds", "50 ms"):
            review.required(f"Verified: 12 tests passed {metric} after startup", "Verified")
        for wording in ("completed successfully", "finished successfully", "ran successfully"):
            review.required(f"Verified: 12 tests run, 12 {wording}", "Verified")
            with self.assertRaises(ValueError):
                review.required(f"Verified: 12 tests run, only 9 {wording}", "Verified")
        review.required("Verified: 12 tests passed across 5 suites", "Verified")
        for declaration in ("Run: 12, passed: {}", "Run: 12, {} passed", "Tests run: 12, {} passed", "12/12 passed - Only {} passed",
                            "Ran 12 tests, {} were successful", "{} passed, Tests run: 12",
                            "Tests executed = 12, succeeded = {}", "12/12 passed - {} of 12 passed"):
            review.required("Verified: PASS - " + declaration.format(12), "Verified")
            with self.assertRaises(ValueError):
                review.required("Verified: PASS - " + declaration.format(9), "Verified")
        for text in ("12 tests executed, passed {}", "Tests run: 12, passed: {}",
                     "Ran 12 tests in 400 ms, succeeded: {}", "12 tests, passed {}"):
            review.required("Verified: " + text.format(12), "Verified")
            with self.assertRaises(ValueError):
                review.required("Verified: " + text.format(9), "Verified")
        for metric in ("400 milliseconds", "0.2 seconds", "3 VMs", "98 microseconds", "2.5 minutes"):
            review.required(f"Verified: 12 tests ran in {metric} with 12 passing", "Verified")
            with self.assertRaises(ValueError):
                review.required(f"Verified: 12 tests ran in {metric} with 9 passing", "Verified")
        for prefix in ("Refs other/repo#2", "Issues https://github.com/ext/repo/issues/2"):
            self.assertEqual(review.mentioned_issues(prefix + ", #121"), {121})
        for failure in ("Failure regression persists", "Tests passed but failure state persists",
                        "Tests passed but the error state is still present", "12 tests run in 4 seconds with only 9 passing"):
            with self.assertRaises(ValueError):
                review.required("Verified: PASS - " + failure, "Verified")
        review.required("Verified: 12 tests run in 4 seconds with all 12 passing", "Verified")
        for comparison in ("Issue tracking differs from #123", "Related history is available on #123"):
            self.assertEqual(review.reference(BODY + "\n" + comparison), review.reference(BODY))
        for subject in ("timeout handling", "error recovery", "failure injection"):
            review.required(f"Verified: {subject} tests passed", "Verified")
            for adverse in ("timed out", "reported 2 errors", "failed", "were never successful"):
                with self.assertRaises(ValueError):
                    review.required(f"Verified: PASS - {subject} tests {adverse}", "Verified")
        self.assertEqual(review.reference(BODY + "\nUnlike #123 this affects the updater."), review.reference(BODY))
        review.required("Verified: PASS - All tests passed without errors", "Verified")
        review.required("Verified: PASS - Response returned HTTP 200", "Verified")
        review.required("Verified: PASS - Setup succeeded, no tests failed", "Verified")
        review.required("Verified: PASS - The preference persists after restarting", "Verified")
        review.required("Verified: PASS - Run returned exit code 0", "Verified")
        review.required("Verified: PASS - Login succeeded with zero errors", "Verified")
        review.required("Verified: PASS - 10/10 passed - Steam setup reached the main menu", "Verified")
        review.required("Verified: PASS - 36/36 passed - Steam AppInfo V42 validation on macOS 15.5", "Verified")
        with self.assertRaises(ValueError):
            review.reference("Justification: " + TARGET["html_url"])
        with self.assertRaises(ValueError):
            review.reference("Justification: Improve startup (#121)")
        with self.assertRaises(ValueError):
            review.reference(BODY + "\nRelated to #121")

    @patch.dict("os.environ", {"GITHUB_ACTIONS": "true", "GH_TOKEN": "fixture"}, clear=True)
    def test_audit_continues_after_failure(self):
        with patch("sys.argv", ["review.py"]), patch.object(review, "open_pulls", return_value=[PR,dict(PR,number=126)]), \
                patch.object(review,"read_api",side_effect=[review.subprocess.TimeoutExpired("gh",1),dict(PR,body="")]), \
                patch.object(review,"pages",return_value=[]), patch.object(review,"recent_work",return_value=[]), \
                patch("sys.stdout",new_callable=io.StringIO) as output, self.assertRaises(SystemExit):
            review.main()
        self.assertIn("PR #125",output.getvalue())
        self.assertIn("PR #126",output.getvalue())

    @patch.dict("os.environ", {}, clear=True)
    def test_audit_reports_pr_findings_before_followup_timeout(self):
        for failed, reason in (("pages", "Discussions"), ("recent_work", "recent work")):
            with patch("sys.argv", ["review.py"]), patch.object(review, "open_pulls", return_value=[PR]), \
                    patch.object(review, "read_api", return_value=dict(PR, body="")), \
                    patch.object(review, "pages", return_value=[]) as threads, \
                    patch.object(review, "recent_work", return_value=[]) as recent, \
                    patch("sys.stdout", new_callable=io.StringIO) as output, \
                    self.assertRaisesRegex(ValueError, "Incomplete audit coverage: " + reason):
                (threads if failed == "pages" else recent).side_effect = review.subprocess.TimeoutExpired("gh", 1)
                review.main()
            self.assertIn("PR #125 needs review", output.getvalue())
            threads.assert_called_once()
            recent.assert_called_once()

    def test_wrong_target(self):
        for row in (dict(TARGET,state="closed"),dict(TARGET,pull_request={}),dict(TARGET,html_url="other")):
            with patch.object(review,"read_api",return_value=row), self.assertRaises(ValueError):
                review.check(ISSUE,pulls=[])

    def test_no_closing_or_unverified(self):
        for text in ("Fixes #12", "Closes: 0xLeathery/protium#123", "Resolves "+TARGET["html_url"],
                     "Hold merge", "Issue: #123", "Verified: Tested twice"):
            with self.assertRaises(ValueError):
                review.check(BODY+"\n"+text,pulls=[])
        for key in ("Problem","Solution","Acceptance","Verified","Justification"):
            with self.assertRaises(ValueError):
                review.check(BODY.replace(key+":",key+": Pending "),pulls=[])
        for pr in (dict(PR,draft=True),dict(PR,state="closed")):
            with self.assertRaises(ValueError):
                review.check(BODY,pr,[])

    def test_closing_links_and_commits(self):
        for response in (self.page(["abc"], 1, links=[4]), self.page(["bad"], 1),
                         self.page(["abc"], 1, message="Closed #4"), self.page(["one", "abc"], 2)):
            with patch("subprocess.check_output", return_value=response), self.assertRaises(ValueError):
                review.check_links(PR)
        with patch("subprocess.check_output", return_value=self.page(["abc"], 1)):
            review.check_links(PR)

    def test_stale_head(self):
        with patch("sys.argv",["review.py","--pr","125"]), patch.dict("os.environ",{"GH_TOKEN":"fixture","EXPECTED_HEAD":"old"}), \
                patch("subprocess.check_output",return_value=json.dumps(PR)),self.assertRaisesRegex(ValueError,"head changed"):
            review.main()

    @patch.dict("os.environ", {"GITHUB_ACTIONS": "true", "GH_TOKEN": "fixture"}, clear=True)
    def test_weekly_reports_bad_body(self):
        with patch("sys.argv",["review.py"]),patch.object(review,"open_pulls",return_value=[PR]), \
                patch.object(review,"read_api",return_value=dict(PR,body="")),patch.object(review,"pages",return_value=[]), \
                patch.object(review,"recent_work",return_value=[]),self.assertRaises(SystemExit):
            review.main()
