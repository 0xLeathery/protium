# Protium upstream review

Run from the repository root with Python 3.9 or later, recent Git with partial clone
support and an authenticated GitHub CLI. Allow access to GitHub, WineHQ and
freedesktop.org. The first scan can download large Git histories.

```sh
python3 -B tools/upstream/scan.py
open build/upstream/index.html
```

The scan reads upstream services and writes only local reports and temporary
Git data. It does not change pins, start builds, post issues or publish pages.
The ignored `build/upstream` directory holds the latest dashboard, dated HTML
and JSON snapshots and a folder of Markdown evidence notes per run. Preserve that
directory for history. A note has one stable component name within a review.
Each new snapshot keeps its own copy so earlier assessments remain readable.

Check the [Protium roadmap](https://github.com/0xLeathery/protium/projects)
for related work and verify current pins before adding dated results to a matching
item. Issue links preserve earlier evidence. Older snapshots can suggest work
already integrated. Keep historical reports unchanged and render copies in a
separate directory. No issue or PR is created by this tool.

## Reading the report

- **Mac build** covers the Wine and media gitlinks and the source commits
  parsed from macOS build scripts. **Inherited** tracks the other Proton
  gitlinks separately, even when the component name also appears on Mac.
  The inventory reads committed HEAD and ignores local source overrides.
  Check the tree for new dependency formats when adding a build script.
- The first comparison is the configured branch or default HEAD. LLVM stays
  within stable 15.x. Vulkan uses SDK tags. Keep the loader and headers paired.
  Fork comparisons use the Mac pin as their base. A commit unique to one side
  may already be present under a different ID. Review the diff before adoption.
- **Backport** means a reviewed series applied to the current pin after the
  local patches. The patch check for the whole fork tip is separate.
  Both checks use temporary repositories and the affected files only.
  Neither proves compilation, performance, game compatibility or release readiness.
- **Hold** gives a reason to keep the current version. **Monitor** covers
  inherited changes. **Current** refers to the primary target only.
  **Review** calls for a fresh source assessment. **Unknown** means the
  comparison failed. Any failed comparison produces a non-zero exit after
  rendering. Check the timestamp if the scanner stops before writing a report.
- Git comparisons show up to 100 recent subjects. GitHub API comparisons show
  the first and last pages of up to 30 each. Changed file lists stop at 300.
  GitHub context samples five releases and 20 recent open issues including
  pull requests, then removes prereleases and pull requests. GitLab comparisons
  use Git alone. Absence from a sample does not establish absence upstream.

## Wine patch review

The Wine row checks each tip against the ordered patches in
`macos/patches/wine`. Expand the row to see conflicts and the ten most recent
upstream commits touching patched files since the common ancestor. These
commits are leads even when the patch still applies.

A clean reverse check on the unmodified tip flags a possible retirement.
Different implementations can evade that check, and matching text alone
cannot prove the behaviour is fixed. Read the change, build that revision
without the candidate patch and repeat the regression and stress tests
before removing anything. The scanner never removes patches or changes pins.

## Weekly review

`weekly.plist.in` is an inactive launchd template for Monday at 7 am local
time. It needs an absolute repository path in place of REPOSITORY_ROOT, a
mounted checkout, network access and working GitHub credentials. No installation
is part of preview mode. Run the command manually to repeat the check.

The scanner compares pin and target IDs against the last local snapshot.
It flags newly observed commit subjects for Mac and reliability topics, removing
duplicate IDs across forks. Those leads require engineering review. An unchanged
title or matching keyword alone cannot qualify a backport.

For a new proposal, inspect the actual upstream patch, related commits, local
build and Wine interfaces. Record the series in apply order in `review.py`.
Run the scanner to test it. Check the candidate and full-tip results separately.
Record the rationale, risk and acceptance checks against the reviewed target.
The stamp covers active pins, build scripts and local patches. If it changes,
reassess all affected notes before updating STAMP. Never carry an old decision
forward solely to restore a dashboard card. No hosted model or API key is required.

## Verification

```sh
python3 -B -m unittest discover -s tools/upstream
python3 -B -m unittest macos/tests/test_steamplay.py
plutil -lint tools/upstream/weekly.plist.in
uv run --no-project --with playwright python -B tools/upstream/check_dashboard.py
```

The last check requires a generated dashboard and Google Chrome. It opens the
local file in a fresh browser, checks filters, evidence and notes, and saves
desktop and phone screenshots. To render an existing snapshot offline, pass its
JSON path to `python3 -B tools/upstream/render.py`. This uses the current review
rules and replaces the generated files for that date.
