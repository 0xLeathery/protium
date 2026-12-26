# Contributing to Protium

[Report a game](#reporting-a-game) · [Set up a checkout](#set-up-a-checkout) ·
[Run checks](#run-checks) · [Update compatibility](#update-compatibility) ·
[Send a change](#sending-a-change)

## Reporting a game

If a game works, share your experience in [Games That Work](https://github.com/0xLeathery/protium/discussions/categories/games-that-work).
Include the game, your Mac chip, software versions, how far you played and settings that helped.
For questions or feature suggestions, [choose a discussion category](README.md#community).
Check the [public projects](README.md#follow-development) to see what others are working on.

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

Choose one primary item from [Graphics & Performance](https://github.com/users/0xLeathery/projects/6),
[Compatibility & Testing](https://github.com/users/0xLeathery/projects/7),
[Application & Privacy](https://github.com/users/0xLeathery/projects/8) or
[Releases](https://github.com/users/0xLeathery/projects/9). Ask a maintainer to add
a missing item. Keep the unique key at the start of its title, such as `[G1]`.
Use that key in commit subjects. Run `.github/upkeep/install-hook` once for
offline reminders. A custom hooks directory must delegate to the repository's
commit-msg hook. Check with `git hook run commit-msg -- /path/to/sample-message`.

Move work to In Progress when starting. Record the next step, blockers and dated
evidence when handing over. Use Testing during checks and Awaiting verification
when public or real-game evidence is outstanding. Mark Done only after verifying
the acceptance checks. A merge alone cannot establish gameplay.

Keep a short current summary in the card body. Append dated notes with the branch,
commit, experiments, failures, review findings and next steps. Reuse the working
branch until the acceptance checks pass. Keep research out of the PR queue.

Open one non-draft PR when the change is ready to ship. Update it for review
feedback. Split independently deliverable changes into separate cards with
their own keys. Use Testing for the final review checks after local verification.
Keep incomplete work in In Progress or Awaiting verification as appropriate.

Keep internal work on [project-only cards](upkeep/CONVERSION.md). Repository
Issues are for player reports, bugs and feature requests. Paste the URL from
`python3 -IB .github/upkeep/review.py --task KEY` into the Task field.
Reference related reports without automatic closing directives. Maintainers
must check the evidence against the card before merging.

```text
Project: G1
Status: Testing
Task: <paste the live project item URL>
Verified: Matched session fixtures passed with complete and missing samples.
Discussions: None - Only the internal test fixtures changed
```

Choose one Discussions decision. Check the public PR title before merging.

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

The project-review check reads the live board and PR on opening, reopening, editing,
pushing or marking ready. After correcting a board entry, rerun the workflow.
It checks the decision and linked thread. Maintainers review the substance.

For each pull request, the trusted base workflow publishes a commit status
and a native check named `project-review` on the same head commit. Check
both results before merging. Confirm that GitHub Actions owns the check
and that its link opens the current review attempt. A failed or interrupted
run can leave a pending result. Fix the cause and rerun the PR workflow.
Only rerun a PR review if its body, head and base still match the event.
After an edit, use the review triggered by the latest PR event.
Manual rehearsals and weekly audits run on `macos-port` without publishing either result.
The first PR that changes this workflow still runs the old base version.
Verify both results on the next eligible PR after the change merges.

GitHub rejected the workflow at `9b67b396` before it could run. Only the
owner's `ci/r11-review-expression` correction against that exact base uses
a separate read-only Actions job for `project-review`. It runs the base tests
and live review from the pinned commit. No pull request code runs in that job.
Once the base changes, this route stays inactive.

Run `python3 .github/upkeep/review.py --pr NUMBER` with an authenticated GitHub CLI
to check locally, or omit the arguments for the weekly report.

Every Monday at 09:17 Brisbane time, [Protium upkeep](https://github.com/0xLeathery/protium/actions/workflows/upkeep.yml)
reviews open work and Discussions. Review the run summary for recent releases and
promised replies. A failed run flags outstanding verification, unmet dependencies,
unanswered questions, community posts without replies, stale work or an API error.
Review active work after seven days and Ready or Awaiting verification after fourteen.
The report never posts replies or moves cards. Renew the read:project token in
PROTIUM_PROJECTS_READ before expiry and update TOKEN_EXPIRY in the workflow.

### Keeping one task across sessions

| When | Action |
| --- | --- |
| Starting or resuming | Search active and closed work by key. Reuse the draft card throughout. Never convert it to a repository issue. |
| Experiment or interrupted run | Commit on the working branch and add dated evidence to the card body. Keep the current conclusion above older entries. |
| Before opening | Run `python3 -IB .github/upkeep/review.py --prepare BODY_FILE` on the exact PR description using the latest macos-port tools. This reads GitHub without publishing anything. |
| Existing PR or changed board | Update the existing PR. Recheck with `--pr NUMBER` immediately before merge. An earlier green check may predate the change. |
| Closed without merge | Keep the task active and link the branch, commit and unresolved reviews. Resume on the card. |
| Weekly review | Investigate internal work published to Issues and PRs that no longer match delivery requirements. The report makes no changes. |

GitHub checks run after PR creation. The local check catches mistakes earlier.
The card body holds the evidence. A reviewer still checks the results.

After linking, read the card again. Project automation can move Testing back to
In Progress. Confirm the evidence before restoring Testing, then rerun the failed
review on the existing PR. After merging, verify the integrated result. Mark the
card Done only after verification. Record outstanding work on the same card.
