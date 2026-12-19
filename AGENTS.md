# Protium project upkeep

Follow [the contributor workflow](.github/CONTRIBUTING.md#keep-projects-and-discussions-current).
At the start, identify the board item and related Discussions. At each handover,
record the evidence, blocker and next action. Include the item key in commits.
Review whether players need a reply, announcement or verified game report.
Reuse relevant threads and avoid publishing private data or unverified results.
Respect the operator's authorisation for service writes. Give advance notice
before public updates. Report any pending updates and verification gaps.

## Work from the issue

- Find the open project issue and existing branches before starting. Keep the
  objective, acceptance checks and current position in the issue. Add dated
  comments for experiments, negative results, review findings, evidence,
  blockers and the next step. Link the working branch and exact commits.
- Commit incremental work on the task branch. Keep research and verification
  there, including failed attempts. Do not open draft or checkpoint PRs.
- Before opening a PR, verify the acceptance checks through the intended entry
  point and run the affected tests. Search open PRs by project key and issue.
  Update the existing PR if one exists. If evidence is missing, continue on
  the issue and record what would establish the result.
- Use one delivery PR per task. Give independently shippable parts separate
  issues with their own keys and checks. Close only the issue fully delivered
  by the PR. Follow the template and retain all unresolved review links.
- After merge, verify the integrated result before marking Done. Record release
  evidence separately. Obtain permission for public writes, pushes and merges.
