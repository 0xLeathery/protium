# Contributing to Protium

[Report a game](#reporting-a-game) · [Set up a checkout](#set-up-a-checkout) ·
[Run checks](#run-checks) · [Update compatibility](#update-compatibility) ·
[Send a change](#sending-a-change)

## Reporting a game

If a game works, share your experience in [Games That Work](https://github.com/0xLeathery/protium/discussions/categories/games-that-work).
Include the game, your Mac chip, software versions, how far you played and settings that helped.
For questions or feature suggestions, [choose a discussion category](README.md#community).
Check the [roadmap](README.md#follow-development) to see what others are working on.

For a bug, check [existing issues](https://github.com/0xLeathery/protium/issues) first. Update to the
[latest release](https://github.com/0xLeathery/protium/releases/latest), run the game
and note the furthest point you reached. For a failure, quit the game after it happens
and collect the log before launching again.

**Any version.** Use the [game report template](https://github.com/0xLeathery/protium/issues/new?template=game-report.md)
to choose what to share from the start. In 0.7.2 and earlier, opening the in-app report
sends [prefilled details](PRIVACY.md#before-you-report-a-game) to GitHub in the web address.

**Starting with the 0.7.3 betas**, you can prepare a draft on your Mac.

1. Select the Windows game under **Games** and click **Report a problem**.
2. If you see several runs, choose the one that showed the problem and click **Review Draft**.
   The newest log appears first.
3. Edit the text, then click **Copy and Open GitHub**. Paste the draft into the blank issue.
   Finder shows the selected log if available. Review it before attaching a copy.

Include the Steam app ID, steps to reproduce, Mac model and chip, macOS and Protium versions,
launch options and [settings](GAME_SETTINGS.md) you changed. For a fix or regression,
mention the versions you compared.

### Find the logs

| File | Where to find it |
| --- | --- |
| `steamplay-run.log` | Select the game under **Games** and click **Show its log**. Check the launch time and version on the first line. |
| `steamplay-run.prev.log` through `steamplay-run.prev5.log` | The five previous launches, newest first, in the same folder. |
| `Protium-diagnostics-<date>.txt` | For Steam setup problems, **Protium → Diagnostics** saves a broader report on your Desktop. |

In Finder, use **Go → Go to Folder** and replace `<app id>` with the number in the game's
Steam store URL.

```text
~/Library/Application Support/Steam/steamapps/compatdata/<app id>/
```

For another disk, open `steamapps/compatdata/<app id>/` in the Steam library that holds the
game. A missing log is useful information too.

**Review each file before attaching it.** GitHub can upload a file when you add it to the
form. Redact private data in a copy. [Privacy](PRIVACY.md) describes the contents and what
Protium masks.

## Set up a checkout

For Protium changes, start from `macos-port`. The [architecture guide](../macos/ARCHITECTURE.md)
maps the app, launcher and runtime to their source files. For changes to Wine itself, base
your pull request on `macos-arm64` in [protium-wine](https://github.com/0xLeathery/protium-wine).

```sh
git clone --branch macos-port --recurse-submodules https://github.com/0xLeathery/protium.git
cd protium
```

The documentation checks need Python 3. To build and run games on your Mac, follow
[Build from source](README.md#build-from-source) for the toolchain, loader entitlement,
signing profile and Steam setup.

## Run checks

From the repository root, check the generated documents and run the documentation tests.

```sh
macos/steamplay docs --check
python3 -B -m unittest macos.tests.test_steamplay.Docs macos.tests.test_steamplay.Evidence
```

Run the full suite for launcher, release script and overlay changes. Linux skips the
`kqueue` tests. Add tests in `macos/tests/test_steamplay.py` when changing how Protium
reads or writes Steam files.

```sh
python3 -B -m unittest discover -s macos/tests
```

On pushes and pull requests to `macos-port`, [Protium checks](workflows/protium-checks.yml)
also builds the Swift app and checks the bundled launcher, Japanese fonts and release scripts
on macOS. The optional [pre-commit hook](../.githooks/pre-commit) runs the launcher tests
for changes to the script, its data, tests or generated docs. Enable it with this command.

```sh
git config core.hooksPath .githooks
```

For runtime changes, also try an affected game or the relevant
[macOS checks](../macos/tests). Read the script header for its prerequisites and test scope.

## Update compatibility

Edit the source data. The generator owns the marked sections of the
[README](README.md#tested-games) and [feature comparison](../macos/PARITY.md).

| What changed | Source |
| --- | --- |
| A game's result, date, graphics API or notes | [games.json](../macos/compat/games.json) |
| A feature, its evidence or a README limitation | [parity.json](../macos/compat/parity.json) |
| A feature used by `steamplay discover` | [capabilities.json](../macos/compat/capabilities.json) |

When a feature changes, update its row in the same commit. If the row names a
`capability`, keep the two statuses aligned. A capability marked `good` maps to
`works`. Only `partial` and `missing` rows can have a `readme_missing` entry.

```sh
macos/steamplay docs
macos/steamplay docs --check
git diff -- .github/README.md macos/PARITY.md macos/compat
```

To refresh the time-based evidence, preview `macos/steamplay evidence` first. It considers
recorded games and runs on your Mac. `macos/steamplay evidence --write` updates the
`runs` summaries and regenerates the docs. Review the diff and include the source and
generated files together. A feature's status is still a human decision.

## Sending a change

- Keep each commit focused and explain why it helps. Send your own work and avoid copying
  code from other projects.
- Put changes to DXMT, vkd3d-proton, FEX or Mesa in [macos/patches](../macos/patches)
  under the project name. Explain the fix at the top of the patch. Check the matching
  build script for how it applies and validates patches.
- For a player-visible change, include an entry under **Unreleased** in the
  [changelog](../CHANGELOG.md) in the same pull request. Follow
  [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and describe what players will notice.
- In the [pull request](PULL_REQUEST_TEMPLATE.md), name the commands or game and app ID
  you tested, the result, and the Mac and macOS version where applicable. Mention any
  checks you couldn't run.

## License of contributions

By submitting a pull request, you agree to license your changes under the license of
the files you change. Protium's own files in
`macos/` and `.github/` use the [GPL v3 or later](../LICENSE.protium). Patches follow
the license of the project they modify. Wine uses the LGPL v2.1 or later.
See the [license overview](../LICENSE) for the rest of the tree.

## Review privacy with every change

Trace inputs through temporary processing, logs, caches, reports and sharing.
Update [PRIVACY.md](PRIVACY.md) in the same PR for every expansion, even if
nothing leaves the Mac. Describe the fields, trigger, purpose, readers,
destination, retention, removal and choices. Test with invented private values
and verify what persists and what leaves each boundary. Include the results
in the PR without pasting personal data.

## Keep projects and Discussions current

Search the roadmap, repository reports and existing PRs first. Use a draft
roadmap card for internal planning and keep community reports in Issues.
A PR can pass review even if the roadmap is unavailable. Leave reports open
for verification after release. Avoid closing keywords and automatic closing
links in the PR or its commits.

Use one non-draft PR per verified change. Supply exactly one Issue line with
a reference such as #121 or its full Protium URL, or a Justification line
explaining why standalone work is needed. Problem, Solution, Acceptance and Verified are required on
both paths. Give the actual test and observed result. Prefer PASS - after successful verification.
A clear success statement also works. If including counts, prefer a prefix such as
`Verified: PASS - 12/12 passed -` and describe the observed outcome in words.
Put detailed numeric output in the testing section. The automated check validates structure. The reviewer compares
the change, test results and acceptance criteria against the stated need.

```text
Justification: The release check must handle both supported URL formats
Problem: The correct check was being rejected
Solution: Verify both URL formats against the same run identity
Acceptance: Stale attempts fail and legitimate URLs pass
Status: Testing
Verified: PASS - Both URL fixtures passed and a stale attempt was rejected
Discussions: None - Internal validation changes only
```

Status, Discussions follow-up and formatting are advisory. Keep any promised replies.
Use the same issue in the title and body. Check the title and final merge message
for closing keywords. A standalone change must not claim an issue in the title.
For an issue-backed change, the Issue field and explicit reference lines
declare ownership. An unsupported title reference must be fixed on that PR.
It only raises advice on another PR that correctly claims the issue. A comparison to another bug in explanatory prose is contextual.
For a standalone change, keep local issue references out of the rationale, title and explicit reference lines. External repositories have
their own numbering. The reviewer checks the meaning of all references.

Choose one Discussions decision. The audit counts each qualifying reply only once
when checking distinct promises on a PR. Verify their content by hand.

- `Discussions: Roundup` includes the title and PR link in the weekly General post.
- A full Protium Discussion URL also requires a new maintainer reply in that thread.
- `Discussions: Planned - General guide to the new command` also requires a
  maintainer post or top-level comment. Check the promised category and content by hand.
- `Discussions: None - Internal fixture maintenance only` excludes the PR from both.

For a linked or planned follow-up, include the PR number such as `#65` or its full
URL in a visible post or top-level comment after merge. One post can cover
several changes by referencing each PR. A pre-existing thread alone is insufficient.
See [communication checks and weekly publication](upkeep/COMMUNICATIONS.md).

Review [Discussions](https://github.com/0xLeathery/protium/discussions) for existing
threads first. Use Announcements for releases, General for useful tips, Games That Work
for verified gameplay, Q&A for questions and Ideas for suggestions. Follow up in the
original thread where possible. Keep private diagnostics out of public updates.

Run `python3 -IB .github/upkeep/review.py --prepare BODY_FILE --title "Proposed title"`
with the actual title and description. Without --title, preparation checks only the body. Run with `--pr NUMBER` immediately before merging.
The check reads live PRs, linked issues, commits and Discussions. Check
for overlapping changes even when two authors describe the same work
differently. Keep the original PR and preserve outstanding review links.

For each pull request, the trusted base workflow publishes a commit status
and a native check named `project-review` on the same head commit. Check
both results before merging. Confirm that GitHub Actions owns the check.
The status links to the current review attempt. The check can link to that
attempt or to its own GitHub check page. A failed or interrupted
run can leave a pending result. Fix the cause and rerun the PR workflow.
Only rerun a PR review if its title, body, head and base still match the event.
After an edit, use the review triggered by the latest PR event.
The workflow publishes its receipt in the job name. The separate rollout
verifier recomputes the digest from the live inputs and checks the GitHub run,
attempt, jobs and linked evidence before activation. A job name alone cannot
authorise rollout.

Draft PRs remain in the weekly inventory. A draft cannot supply completed
delivery evidence or count as a successful live example. The full audit
reports unfinished submissions and withholds readiness until they qualify.
Manual rehearsals and weekly audits run on `macos-port` without publishing either result.
The first PR that changes this workflow still runs the old base version.
Verify both results on the next eligible PR after the change merges.

The weekly audit reviews open PRs, Discussions, release follow-up and
promised replies. Advice alone does not fail the audit. A full scan records
a digest of the PR inventory bound to the checked-out revision and run attempt.
A single-PR rehearsal cannot supply that evidence. Run the tool without arguments for a read-only audit.
Verify the integrated result separately from a shipped build. Keep dated
evidence, blockers, branch and next step in the working record. Do not
install the retired converter or restore archived draft tasks.
