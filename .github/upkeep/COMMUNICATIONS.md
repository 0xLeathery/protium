# Communication checks and weekly publication

Choose the [PR communication decision](../CONTRIBUTING.md#keep-projects-and-discussions-current)
before merging. Missing or ambiguous decisions produce advice and are excluded from automatic publication.
The audit still tracks explicit promises. A push to
`macos-port` runs a separate read-only audit of merged PRs on that branch.
It reports missing replies immediately. At the next check after 24 hours an
unfulfilled promise fails the audit. It remains visible on subsequent checks
until evidenced. The audit starts after the merge of #63, before the new
PR reference convention took effect.

The audit looks for a visible owner, member or collaborator post or top-level
comment created at or after merge mentioning the exact PR number or URL.
Use a new comment rather than editing an older post. A linked thread restricts
the search to that thread. For a planned update, maintainers verify the category
and substance. A reference establishes publication only. An automated roundup
cannot fulfil a separate promise. The older weekly review lists recent planned
work and releases as reminders even if already addressed.

## Monday at 09:17 Brisbane time

The scheduled Protium upkeep workflow publishes one General discussion for
the previous Monday through Sunday, using Brisbane calendar dates. Only PRs
marked Roundup, Planned or linked to a Discussion appear. The post uses
public titles as literal text and links to the PRs. Review titles for accuracy
and private information. The script never publishes PR descriptions, diagnostic
files or issue notes. A quiet week produces no post. Announcements stay manual.

Only the scheduled job on the original default branch requests Discussions
write access with the built-in GitHub token. No project token is passed to
the publisher. A concurrency group serialises scheduled writes. The job checks
for an existing Actions post for the same week, reads the new post back and
verifies the category and content. Preserve its title. A conflicting body stops
the run for manual review. An overdue individual reply can fail the job after
a successful publication. Check the summary before retrying.

## Rehearsal and recovery

From a checkout with an authenticated GitHub CLI, run these read-only commands.

```sh
python3 -IB .github/upkeep/communications.py
python3 -IB .github/upkeep/communications.py --upcoming
python3 -B -m unittest discover -s .github/upkeep
```

The first previews the last complete week. The second previews this week so
far. Running Protium upkeep manually without a PR number also checks follow-ups
without posting. After a missing reply, post it and run that check again.
If a scheduled run fails, inspect General and the Actions summary first.
Retry the scheduled run within the same Brisbane week. If a week was missed,
review the merged PRs for that period and follow up manually. The publisher
does not backfill older weeks. Verify the first scheduled publication on GitHub
after merging the workflow.
