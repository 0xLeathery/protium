# Protium project upkeep

Follow [the contributor workflow](.github/CONTRIBUTING.md#keep-projects-and-discussions-current).
At the start, identify the board item and related Discussions. At each handover,
record the evidence, blocker and next action. Include the item key in commits.
Review whether players need a reply, announcement or verified game report.
Reuse relevant threads and avoid publishing private data or unverified results.
Respect the operator's authorisation for service writes. Give advance notice
before public updates. Report any pending updates and verification gaps.

## Work from the project card

Internal tasks live only in GitHub Projects as draft items, including during
Testing and after completion. Repository Issues are for community reports.
Never convert internal cards, reopen their historical issues or install the
old converter. Link relevant player reports without closing them automatically.

- Find the project card and existing branches before starting. Keep the
  objective, acceptance checks and current position in the card body. Append dated
  entries for experiments, negative results, review findings, evidence,
  blockers and the next step. Link the working branch and exact commits.
- Commit incremental work on the task branch. Keep research and verification
  there, including failed attempts. Do not open draft or checkpoint PRs.
- Before opening a PR, verify the acceptance checks through the intended entry
  point and run the affected tests. Search open PRs by project key and card URL.
  Update the existing PR if one exists. If evidence is missing, continue on
  the card and record what would establish the result.
- Use one delivery PR per task. Give independently shippable parts separate
  cards with their own keys and checks. Use the exact Task URL printed by
  `python3 -IB .github/upkeep/review.py --task KEY`. Follow the template and retain all unresolved review links.
- After merge, verify the integrated result before marking Done. Record release
  evidence separately. Obtain permission for public writes, pushes and merges.

## Prevent duplicate work across sessions

- Start and resume from the latest `macos-port` instructions, even in an older
  worktree. Search the board, open and closed issues, PRs and retained branches.
  Reuse the existing card. Read its latest body before editing and verify the
  update afterwards. Preserve concurrent entries, references and history.
- Keep the current conclusion and next check above dated history. When a PR
  closes unmerged, retain its branch, review links and findings on that card.
  Keep the task open while acceptance is outstanding.
- Before opening a PR, run `python3 -IB .github/upkeep/review.py --prepare BODY_FILE`
  with the exact proposed description. After board changes and immediately before
  merge, run the same tool with `--pr NUMBER`. Stop on failure and update the task.
- Re-read the card immediately after linking the PR. GitHub can move a verified
  task from Testing back to In Progress. Confirm the evidence and restore Testing
  with authorisation, then rerun project-review on the same PR. If the work
  really is incomplete, return to the task. Never open a replacement to retry.
