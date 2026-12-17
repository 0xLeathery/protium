# Contributing to Protium

[Report a game](#reporting-a-game) · [Set up a checkout](#set-up-a-checkout) ·
[Run checks](#run-checks) · [Update compatibility](#update-compatibility) ·
[Send a change](#sending-a-change)

## Reporting a game

Reports about games that work are useful too. Update to the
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
