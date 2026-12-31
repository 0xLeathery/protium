# Protium project upkeep

Follow [the contributor workflow](.github/CONTRIBUTING.md#keep-projects-and-discussions-current).
Check the latest trusted macos-port instructions, existing PRs and branches,
reported issues, roadmap and relevant Discussions. Keep a dated record of
the objective, checks, evidence, blockers, experiments and next action.
Use internal draft cards for project work. Never convert them into community
issues or import retired cards. Keep sensitive material private.

Verify the acceptance criteria through the intended entry point. Do not open
checkpoint or draft PRs. Reuse an existing PR for the same work, preserving
review links and authorship. Split independently deliverable work.
Check the exact description with `python3 -IB .github/upkeep/review.py --prepare BODY_FILE --title "Proposed title"`
and use `--pr NUMBER` before merging. A board outage cannot decide PR review.
Stop on a failed check. Only the owner merges. Obtain permission for external
writes and pushes. Never auto-close player reports.

Recheck integration after merge. Record release and gameplay evidence
separately. Preserve findings on abandoned branches. Give advance notice
before public replies and follow up on any promised Discussion updates.
