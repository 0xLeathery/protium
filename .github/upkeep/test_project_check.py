"""Exercise the trusted PR reporter without GitHub credentials."""
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import mock_open, patch

import project_check as pc
import review

HEAD = "a" * 40
ENV = dict(GITHUB_REPOSITORY=pc.REPO, GITHUB_EVENT_NAME="pull_request_target",
           GITHUB_BASE_REF="macos-port", HEAD_SHA=HEAD, PR="42", GITHUB_RUN_ID="90",
           GITHUB_RUN_ATTEMPT="2", GITHUB_OUTPUT="output", GITHUB_EVENT_PATH="event", CHECK_ID="123", RESULT="success")
CHECK = dict(id=123, app=dict(id=15368, slug="github-actions"), name="project-review",
             head_sha=HEAD, external_id="project-review:42:90:2", status="in_progress", conclusion=None,
             details_url="https://github.com/0xLeathery/protium/actions/runs/90/attempts/2")
BASE = dict(ref="macos-port", sha="b" * 40, repo=dict(full_name=pc.REPO))
PR = dict(number=42, state="open", draft=False, body="trusted review input", head=dict(sha=HEAD), base=BASE)
STATUS = dict(context="project-review", state="success", target_url=CHECK["details_url"])
DONE = dict(CHECK, status="completed", conclusion="success")


class ProjectCheck(unittest.TestCase):
    def test_full_lifecycle_with_cli(self):
        output = mock_open(read_data=json.dumps(dict(pull_request=PR)))
        with patch.object(pc.subprocess, "check_output", side_effect=[
                json.dumps(data).encode() for data in (CHECK, CHECK, PR, STATUS, DONE, DONE)]) as gh, \
                patch("builtins.open", output):
            pc.publish("start", ENV)
            # A real step reads the numeric ID from GITHUB_OUTPUT.
            pc.publish("finish", ENV)
        calls = gh.call_args_list
        self.assertEqual([(call.args[0][5], call.args[0][6]) for call in calls], [
            (verb, "repos/0xLeathery/protium/" + path) for verb, path in [
                ("POST", "check-runs"), ("GET", "check-runs/123"), ("GET", "pulls/42"),
                ("POST", "statuses/" + HEAD), ("PATCH", "check-runs/123"), ("GET", "check-runs/123")]])
        self.assertEqual(json.loads(calls[0].kwargs["input"])["head_sha"], HEAD)
        self.assertEqual(json.loads(calls[3].kwargs["input"]), STATUS)
        self.assertEqual(json.loads(calls[4].kwargs["input"]), dict(status="completed", conclusion="success"))

    def test_native_check_url_keeps_attempt_bound_status(self):
        url = "https://github.com/0xLeathery/protium/runs/123"
        native = dict(CHECK, details_url=url, html_url=url)
        done = dict(native, status="completed", conclusion="success")
        with patch.object(pc, "api", side_effect=[native, native, PR, STATUS, done, done]) as gh, \
                patch("builtins.open", mock_open(read_data=json.dumps(dict(pull_request=PR)))):
            pc.publish("start", ENV)
            pc.publish("finish", ENV)
        self.assertEqual(gh.call_args_list[0].kwargs["details_url"], CHECK["details_url"])
        self.assertEqual(gh.call_args_list[3].kwargs, STATUS)
        self.assertEqual(gh.call_count, 6)

    def test_native_url_does_not_replace_identity_checks(self):
        url = "https://github.com/0xLeathery/protium/runs/123"
        native = dict(CHECK, details_url=url, html_url=url)
        wrong = [url + "4", url + "?x", url.replace("0xLeathery", "fork"),
                 url.replace("github.com", "github.com.invalid"), CHECK["details_url"][:-1] + "1"]
        changes = [dict(details_url=u, html_url=u) for u in wrong] + [
            dict(html_url=None), dict(html_url=url + "4"), dict(head_sha="b" * 40),
            dict(external_id="project-review:42:90:1"), dict(app=dict(id=99, slug="github-actions"))]
        for change in changes:
            for action in ("start", "finish"):
                with self.subTest(change=change, action=action), patch.object(
                        pc, "api", return_value=dict(native, **change)) as gh, \
                        patch("builtins.open") as output, self.assertRaises(ValueError):
                    pc.publish(action, ENV)
                self.assertEqual(gh.call_count, 1)
                output.assert_not_called()

    def test_native_failure_and_final_readback(self):
        url = "https://github.com/0xLeathery/protium/runs/123"
        native = dict(CHECK, details_url=url, html_url=url)
        failed = dict(native, status="completed", conclusion="failure")
        with patch.object(pc, "api", side_effect=[native, failed, failed]) as gh:
            pc.publish("finish", dict(ENV, RESULT="failure"))
        self.assertEqual([call.args[0] for call in gh.call_args_list], ["GET", "PATCH", "GET"])
        with patch.object(pc, "api", side_effect=[native, failed, dict(failed, html_url=url + "4")]), \
                self.assertRaises(ValueError):
            pc.publish("finish", dict(ENV, RESULT="failure"))

    def test_only_verified_id_is_exported(self):
        with patch.object(pc, "api", return_value=CHECK), patch("builtins.open", mock_open()) as f:
            pc.publish("start", ENV)
            self.assertEqual("".join(call.args[0] for call in f().write.call_args_list), "check_id=123\n")

    def test_untrusted_events_and_inputs_never_publish(self):
        for change in [dict(GITHUB_EVENT_NAME=e) for e in ("pull_request", "workflow_dispatch", "schedule", "push")] + [
                dict(GITHUB_REPOSITORY="fork/protium"), dict(GITHUB_BASE_REF="other"), dict(HEAD_SHA="bad"),
                dict(PR=""), dict(GITHUB_RUN_ATTEMPT="0"), dict(GITHUB_RUN_ID="90/1")]:
            with self.subTest(change=change), patch.object(pc, "api") as gh, self.assertRaises(ValueError):
                pc.publish("start", dict(ENV, **change))
            gh.assert_not_called()

    def test_reject_mismatched_or_completed_check(self):
        for change in [dict(id="123\nextra=1"), dict(head_sha="b"*40), dict(name="review"),
                       dict(app=dict(id=99, slug="github-actions")), dict(app=dict(id=15368, slug="other")),
                       dict(external_id="project-review:42:90:1"), dict(details_url="elsewhere"),
                       dict(status="completed"), dict(conclusion="failure")]:
            for action in ("start", "finish"):
                with self.subTest(change=change, action=action), patch.object(pc, "api", return_value=dict(
                        CHECK, **change)) as gh, patch("builtins.open") as f, self.assertRaises(ValueError):
                    pc.publish(action, ENV)
                f.assert_not_called()
                self.assertEqual(gh.call_count, 1)
        with patch.object(pc, "api", return_value=CHECK), self.assertRaises(ValueError):
            pc.publish("finish", dict(ENV, CHECK_ID="124"))

    def test_no_success_on_stale_or_closed_pr(self):
        for change in [dict(head=dict(sha="b"*40)), dict(state="closed"), dict(draft=True),
                       dict(base=dict(BASE, ref="elsewhere")), dict(base=dict(BASE, sha="c"*40)),
                       dict(body="edited"), dict(number=43), dict(base=dict(BASE, repo=dict(full_name="fork/protium")))]:
            with patch.object(pc, "api", side_effect=[CHECK, dict(PR, **change)]) as gh, \
                    patch("builtins.open", mock_open(read_data=json.dumps(dict(pull_request=PR)))), \
                    self.assertRaises(ValueError):
                pc.publish("finish", ENV)
            self.assertEqual(gh.call_count, 2)

    @patch("builtins.open", mock_open(read_data=json.dumps(dict(pull_request=PR))))
    def test_no_native_success_after_incomplete_legacy_status(self):
        for response in [dict(STATUS, context="other"), dict(STATUS, state="pending"),
                         dict(STATUS, target_url="other"), subprocess.TimeoutExpired("gh", 30)]:
            with patch.object(pc, "api", side_effect=[CHECK, PR, response]) as gh, \
                    self.assertRaises((ValueError, subprocess.TimeoutExpired)):
                pc.publish("finish", ENV)
            self.assertEqual(gh.call_count, 3)

    @patch("builtins.open", mock_open(read_data=json.dumps(dict(pull_request=PR))))
    def test_verify_final_receipt_and_readback(self):
        for results in ([CHECK], [DONE, dict(DONE, id=222)], [DONE, dict(DONE, conclusion="failure")]):
            with patch.object(pc, "api", side_effect=[CHECK, PR, STATUS, *results]), self.assertRaises(ValueError):
                pc.publish("finish", ENV)

    def test_failed_delivery_never_posts_success(self):
        failed = dict(DONE, conclusion="failure")
        with patch.object(pc, "api", side_effect=[CHECK, failed, failed]) as gh:
            pc.publish("finish", dict(ENV, RESULT="failure"))
        self.assertEqual([call.args[0] for call in gh.call_args_list], ["GET", "PATCH", "GET"])
        self.assertEqual(gh.call_args_list[1].kwargs["conclusion"], "failure")

    def test_bind_actual_review_input_to_the_trigger(self):
        with patch("sys.argv", ["review.py", "--pr", "42"]), \
                patch.dict("os.environ", dict(ENV, VERIFY_PR_EVENT="1", EXPECTED_HEAD=HEAD, GH_TOKEN="fixture")), \
                patch("builtins.open", mock_open(read_data=json.dumps(dict(pull_request=PR)))), \
                patch.object(review, "check") as check, patch("subprocess.check_output") as read:
            for change in [dict(body="edited"), dict(base=dict(BASE, sha="c"*40))]:
                read.return_value = json.dumps(dict(PR, **change))
                with self.assertRaisesRegex(ValueError, "PR changed"):
                    review.main()
            check.assert_not_called()
            read.return_value = json.dumps(PR)
            review.main()
            check.assert_called_once_with(PR["body"], PR)

    def test_privilege_and_result_boundaries(self):
        text = (Path(__file__).parents[1] / "workflows/upkeep.yml").read_text()
        review, others = text.split("  audit:")
        self.assertIn("if: github.event_name == 'pull_request_target' && github.repository == '0xLeathery/protium'", review)
        self.assertIn("ref: ${{ github.event.pull_request.base.sha }}", review)
        self.assertNotIn("ref: ${{ github.event.pull_request.head", review)
        self.assertIn("persist-credentials: false", review)
        self.assertIn("EXPECTED_HEAD: ${{ env.HEAD_SHA }}", review)
        self.assertIn("VERIFY_PR_EVENT: '1'", review)
        self.assertNotIn("VERIFY_PR_EVENT:", others)
        self.assertIn("RESULT: ${{ job.status == 'success' && steps.delivery.outcome == 'success' && 'success' || 'failure' }}", review)
        for line in review.splitlines():
            if "cancelled()" in line:
                self.assertTrue(line.strip().startswith("if:"))
        self.assertIn("steps.delivery.outcome != 'success' || cancelled()", review)
        self.assertIn("if: always() && (job.status != 'success'", review)
        self.assertIn("-f state=failure", review)
        steps = ["-f state=pending", "actions/checkout", "project_check.py start", "unittest discover",
                 'review.py --pr "$PR"', "project_check.py finish", "-f state=failure"]
        self.assertEqual([review.index(s) for s in steps], sorted(review.index(s) for s in steps))
        for permission in ("statuses: write", "checks: write"):
            self.assertIn(permission, review)
            self.assertNotIn(permission, others)
        self.assertNotIn("project_check.py", others)
        self.assertIn("github.ref == 'refs/heads/macos-port'", others.split("  communication-check:")[0])

    def test_correction_is_scoped_and_base_only(self):
        text = (Path(__file__).parents[1] / "workflows/protium-checks.yml").read_text()
        scope, job = text.split("  r11-scope:")[1].split("  steamplay:")[0].split("  r11-review:")
        base = "9b67b3966e3128337ed2b2804f9b672801396007"
        for field, value in (("event_name", "pull_request"), ("repository", pc.REPO),
                             ("event.pull_request.head.repo.full_name", pc.REPO),
                             ("event.pull_request.base.ref", "macos-port"),
                             ("event.pull_request.base.sha", base),
                             ("event.pull_request.head.ref", "ci/r11-review-expression"),
                             ("event.pull_request.user.login", "0xLeathery"),
                             ("actor", "0xLeathery"), ("triggering_actor", "0xLeathery")):
            self.assertIn(f"github.{field} == '{value}'", scope)
        self.assertIn("permissions: {}", scope)
        self.assertNotIn("secrets.", scope)
        self.assertIn("needs.r11-scope.result == 'success' && 'project-review' || 'Inactive R11 review'", job)
        self.assertIn("if: always() && needs.r11-scope.result == 'success'", job)
        self.assertEqual(job.count("actions/checkout@"), 1)
        self.assertIn("ref: " + base, job)
        self.assertIn("persist-credentials: false", job)
        self.assertNotIn(": write", job)
        self.assertNotIn("project_check.py", job)
        self.assertEqual(job.count("secrets."), 1)
        self.assertLess(job.index("unittest discover"), job.index("secrets."))
        self.assertIn("EXPECTED_HEAD: ${{ github.event.pull_request.head.sha }}", job)
        self.assertIn("VERIFY_PR_EVENT: '1'", job)
        self.assertIn('review.py --pr "$PR"', job)
