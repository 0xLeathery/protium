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

### Evidence and community review

<!-- Use one line per field. Keep exactly one of Issue (#number) or Justification
(for standalone work). Reference reports without closing them. Use Roundup, a
Protium Discussion URL, Planned - reason or None - reason. After successful testing use
Verified: PASS - followed by the actual test and observed result.
Status, Discussions and the PASS prefix are advisory. Counts are optional. Use PASS - 12/12 passed - followed by the result in words.
Put detailed numbers in How you tested it. See CONTRIBUTING.md. -->

Issue:

Justification:

Problem:

Solution:

Acceptance:

Status: Testing

Verified:

Discussions:
