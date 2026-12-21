# Protium 0.7.5-beta.4

This beta is for volunteers who can test Steam setup on an
Apple silicon Mac with macOS 27 or later. **0.7.3 stays the latest stable
release.** The beta keeps its signed runtime. If you need a stable install,
leave **Include beta updates** off.

## Before you test

Use a **disposable installation** for setup, Repair, upgrades, helper migration
and recovery. A second macOS login still shares Steam’s compatibility tools.
On your personal library, use only the dry run below.

On the test Mac, save a complete snapshot of the matching app, helper, Steam
settings, tools, game files and saves. Turn off Steam login launch and session
restoration. If you cannot restore the test installation, skip these tests.

**Stop if Status warns about the helper or Steam’s tools.** Quit Steam normally
and keep it closed. Windows game installations can be lost if Steam starts
without the tools. Follow the [helper recovery guide](GUARD_RECOVERY.md).
Do not delete the cache or use **Uninstall** to recover.

## Check an affected library without installing

Quit games, Steam and Protium. Use the signed 0.7.5-beta.4 DMG only after it
appears on [Releases](https://github.com/0xLeathery/protium/releases).
Verify its SHA-256 against the release notes. Open the DMG and leave the app
on the image. Run these two lines together in Terminal.

```sh
contents="/Volumes/Protium 0.7.5-beta.4/Protium.app/Contents"
"$contents/SharedSupport/python/bin/python3" -IB "$contents/Resources/steamplay/steamplay" setup --dry-run
```

Keep `--dry-run` in the command. It previews changes without writing Steam
settings or tools. It cannot verify the helper or clear a warning. Share only
the counts or a redacted error. The output can name installed games. Eject
the image when finished.

Steam can report 256 shards after a restart even if it stores fewer files.
Leave the files in place. Setup may still wait if Steam rewrote files before
its first restart or if the log cannot confirm the latest changes. Record
whether Steam restarted before the check. Do not restart it to clear a warning.

## Install a published beta on a disposable test Mac

Quit games and Steam. Choose one method.

- **Update from 0.7.3.** With **Tell me about new versions** on and
  **Include beta updates** off, choose **Check Now**. The beta should be
  absent. Enable **Include beta updates**, confirm, then choose **Check Now**
  and **Update**. Confirm that Protium reopens with the offered beta version.
- **Install manually.** Quit Protium. Download the signed DMG from
  [Releases](https://github.com/0xLeathery/protium/releases). Check its SHA-256
  against the release notes. Drag Protium to **Applications** and open that copy.

For an upgrade, check **Status** with Steam closed. If instructed, sign out of
macOS, sign back in and verify the running helper again. Turning off beta
updates stops future offers and leaves the installed app in place. To roll
back, restore the complete test snapshot and verify the matching helper.

## What to check

On a new installation, sign in to Steam, let the library load and quit Steam
fully. Choose **Set up Steam**. On a configured test installation, review
build choices before **Repair**. Check **Status** and both tools before
reopening Steam. Check game files, custom selections such as BridgePlay and
whether an installed Windows game still plays.

| Report | Evidence from the exact beta |
| --- | --- |
| [#95](https://github.com/0xLeathery/protium/issues/95) | Repeat setup on the affected library. Check build choices and Status each time. |
| [#102](https://github.com/0xLeathery/protium/issues/102) | Check fresh setup before the first restart. Record the initial file and app counts. Distinguish requests for game information from completed writes. |
| [#103](https://github.com/0xLeathery/protium/issues/103) | After a normal Steam restart and full exit, compare the reported shard count with the file count on disk. Record the app count and any later writes. Recheck setup, Status and game choices. |
| [#1](https://github.com/0xLeathery/protium/issues/1) | Test first start and reopening on fresh and signed-in installations. Record the step and warning if setup or Repair stops. |
| Helper upgrades | Start separately from stock 0.7.3, local 0.7.4 and stock 0.7.5-beta.3. Verify login, tool registration, Status and paired restore on each disposable installation. |
| [#14](https://github.com/0xLeathery/protium/issues/14) | Test Fatal Claw and Well Dweller separately. Confirm the edition and Cloud settings. On two clean installations, upload a new checkpoint from A and load it in B, then upload a different one from B and load it in A. Do not copy saves. Stop on a conflict and keep both copies. |

Startup and Cloud sync remain open questions. To share results, reply on the
matching issue with the full beta version, Steam build, macOS version and
observed outcome. For library problems include the [diagnostic counts](../.github/TROUBLESHOOTING.md#finish-steam-setup)
and the `ready for setup` result. Keep raw logs, account details, paths and saves
private. [Review what Diagnostics contains](../.github/PRIVACY.md).

## Release maintainers only

Volunteers use the published beta. They do not need signing credentials or a build.

### Prepare the release on a Mac

Use a clean, reviewed hotfix branch based on the public `v0.7.3` tag. Keep
`macos/app/VERSION` at `0.7.3`. Keep the native inputs, signed Wine loader,
profile and Python unchanged. Use the local Developer ID, authenticated GitHub
CLI and existing Keychain profile (`NOTARY_PROFILE` defaults to `protium-notary`).
Do not change GitHub signing permissions or dispatch the `macos-port` workflow.
It would build a different image.

Run the full test suite before packaging. Use a fresh temporary directory.
The changed helper and embedded notes require a new beta number after beta.3.

```sh
export VERSION=0.7.5-beta.4
export RUNNER_TEMP="$(mktemp -d)"
```

Optionally set `BASE_DMG` to the absolute path of the official 0.7.3 image.
The build checks the checksum and signature. For local tests only, use
`macos/make-beta.sh --prepare`. Keep that app private. To check the updater
before submission with a local base image, use
`python3 -IB macos/tests/check-beta-update.py --base-dmg "$BASE_DMG" --version "$VERSION" --preflight`.
When inspecting the loader profile in isolation, use the login home only for
`security cms -D`. Keep the decoded profile private.

### Submit and verify

Get explicit approval to submit this build to Apple. Then run
`macos/make-beta.sh --notarize-local`. It signs, notarises and staples the
app and DMG. Require successful signature, ticket, Gatekeeper and checksum
checks. Retain the commit, exact DMG, notes and test results together.

The build runs the following check automatically with the base image.

```sh
python3 -IB macos/tests/check-beta-update.py --base-dmg "$BASE_DMG" \
  --version "$VERSION" --release-dir "$RUNNER_TEMP/release" --commit "$(git rev-parse HEAD)"
```

Require opt-in filtering, replacement and failed-start recovery on temporary
copies. The simulated launch cannot establish live relaunch, helper migration,
game preservation or a manual restore. Keep those results separate.

### Publish only after approval

1. Review the exact commit, checksum, notes and results. Obtain explicit
   approval before pushing the reviewed branch and before publishing. Check
   that the remote branch points to this commit.
2. Publish the same DMG and notes with
   `RELEASE_DIR="$RUNNER_TEMP/release" macos/publish-release.sh`.
   Confirm a public **prerelease**. Do not rebuild or promote it to stable.
3. Verify the tag, download checksum, release notes and that 0.7.3 remains
   **Latest**. With approval for outreach, invite volunteers on the affected
   reports.
4. Verify the live update from 0.7.3 with beta offers off and on using a
   volunteer’s disposable installation. Record each version and result.
   Hold stable 0.7.5 until all critical cases have evidence and a separate
   release decision.

### Hosted workflow reference

The protected [GitHub workflow](../.github/workflows/protium-beta.yml) does
not apply to this hotfix. It runs on `xcode-27` from reviewed `macos-port`
commits. Keep the `beta-signing` environment restricted to that branch with
reviewer approval where available. Its temporary keychain uses the team
`922Z3D8FB9` Developer ID certificate. Keep `MACOS_CERTIFICATE_P12_BASE64`,
`MACOS_CERTIFICATE_PASSWORD`, `NOTARY_KEY_P8_BASE64`, `NOTARY_KEY_ID` and
`NOTARY_ISSUER_ID` in that environment. The separate publish job uses the
built-in GitHub token with `contents: write` and no signing credentials.

The build prepares `msgothic.ttc` from Ume fonts and Proton name patches
using a checksum-pinned FontTools wheel. For offline font generation, set
`FONTTOOLS_WHEEL` to the wheel listed in [make-fonts.py](make-fonts.py).
