### What it fixes or adds

<!-- The game or feature, what went wrong before, and what this changes. -->

### How you tested it

<!-- Which game (and its Steam app id) or macos/tests/check-*.sh item you ran, and what you saw
     before and after. Paste the result lines. A pull request without a test run of your own
     is not reviewed. -->

- Mac and chip:
- macOS version:
- Protium version or commit:
- `python3 -B -m unittest macos/tests/test_steamplay.py`:

### Checklist

- [ ] Based on `macos-port` (or `macos-arm64` in protium-wine)
- [ ] My own work: no code copied from other projects (see CONTRIBUTING.md)
- [ ] A change to DXMT, vkd3d-proton, FEX or Mesa is a patch in `macos/patches/<project>/`
- [ ] A line in CHANGELOG.md under Unreleased, if players will notice it
- [ ] Reviewed data handling and updated .github/PRIVACY.md in this PR for any expansion, including temporary processing, local records and exports

### Project and community review

<!-- Open only when acceptance checks pass. Reuse the existing PR for this
task. Replace NUMBER with the open issue number and summarise the result on
the Verified line. Keep experiments and incomplete verification on the issue.
Fill all fields. Use the live item key and current board status.
Use "Roundup" for the weekly General post alone. A thread link or "Planned - "
with a category and action also requires a maintainer update mentioning the PR
number after merge. Use "None - " with a reason to opt out of both.
Check that the public PR title reads well in General. See CONTRIBUTING.md. -->

Project:

Status: Testing

Closes #NUMBER

Verified:

Discussions:
