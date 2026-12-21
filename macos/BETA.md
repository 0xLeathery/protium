# Protium beta builds

## Install on a Mac

Protium 0.7.3 can check for beta releases. To install a beta manually, download
the signed beta DMG from [Releases](https://github.com/0xLeathery/protium/releases)
or a successful **Protium beta** Actions run. Quit games, Steam and Protium.
Open the DMG, drag Protium to Applications, replace the old copy, then open it
from Applications. Check **Status** before reopening Steam. Follow any helper
migration instructions with Steam closed.

On the **Protium** tab, leave **Tell me about new versions** on, check **Include beta
updates** and confirm. **Check Now** looks for published releases immediately. Click
**Update** to install the offered version. Beta updates are off by default, including on
the first beta install. An Actions artifact alone will never trigger an update.

Protium orders beta numbers numerically. The final 0.7.5 supersedes every 0.7.5 beta.
Unchecking **Include beta updates** stops future beta offers and leaves the current app
in place. For an immediate return to stable, quit Protium and install the latest stable
DMG manually. Keep backups of game saves and follow the
[helper recovery instructions](GUARD_RECOVERY.md) when rolling back.

## Prepare a local test app

On an Apple silicon Mac with the project’s Developer ID in the login keychain,
start from a clean beta checkout with the public `v0.7.3` tag and authenticated
GitHub CLI. Run the full test suite before building.

```sh
python3 -B -m unittest discover -s macos/tests
export RUNNER_TEMP="$(mktemp -d)"
VERSION=0.7.5-beta.1 macos/make-beta.sh --prepare
```

This signs and verifies `$RUNNER_TEMP/local-test/Protium.app`. It stops before
notarisation and produces no disk image or publishable release notes. Keep
the app local. Set `BASE_DMG` to reuse a downloaded 0.7.3 disk image. The
same checksum, signature, Gatekeeper and runtime checks apply.

**Check the Wine loader’s embedded profile.** Save the tester’s login `HOME`
before isolating the test. Pass it only to `/usr/bin/security cms -D` when
decoding the profile. Keep the app and Steam tests in their temporary homes.
Keep the decoded profile private. If the tool cannot find the default keychain,
stop and check its `HOME`. This error does not establish a signature failure.
Keep all signature checks in place. Do not change keychains or signing settings.

## Configure GitHub once

The manual [Protium beta workflow](../.github/workflows/protium-beta.yml) must be on the
default branch, `macos-port`. It uses the same Apple Silicon `xcode-27` runner as the checks.
In **Settings → Environments**, create `beta-signing`. Restrict deployments to the
`macos-port` branch, protect that branch against unreviewed changes and configure a required
reviewer where available. Only approve a run after reviewing its commit and workflow.

Add the following **environment secrets** to `beta-signing`. Keep the certificate and keys out
of the checkout, workflow inputs and pull requests. Base64 does not protect a secret.

| Secret | Value |
| --- | --- |
| `MACOS_CERTIFICATE_P12_BASE64` | Base64 of a password-protected Developer ID Application PKCS#12 export including the private key for team `922Z3D8FB9` |
| `MACOS_CERTIFICATE_PASSWORD` | Password for that export |
| `NOTARY_KEY_P8_BASE64` | Base64 of an App Store Connect team API private key with notarization access for the same team |
| `NOTARY_KEY_ID` | API key ID |
| `NOTARY_ISSUER_ID` | Team API issuer UUID |

On a trusted Mac, `base64 -i /path/to/file | pbcopy` puts an encoded file on the clipboard
for pasting into the corresponding GitHub secret. Clear the clipboard afterward. The signing
job creates a temporary keychain on the disposable runner and removes it on exit. The
publish job uses the built-in GitHub token with `contents: write` and has no signing environment.
Repository and organization rules must allow that job to create release tags.

## Build and publish

Before dispatching the workflow, compare the target branch with the pinned
runtime source. The 0.7.5 hotfix branch uses the public 0.7.3 runtime.
Branches with later Wine build or patch changes require a newly built and
reviewed runtime before the workflow can release from them.

1. Add player-facing changes under **Unreleased** in `CHANGELOG.md` and merge the reviewed
   changes into `macos-port`. Keep `macos/app/VERSION` at `0.7.3` until preparing the stable release.
2. Open **Actions → Protium beta → Run workflow**, select `macos-port` and enter a fresh version,
   for example `0.7.5-beta.1`. The allowed range is 1 through 255. Leave publishing unchecked
   for a test. Download the artifact from the completed run, unzip it and compare
   `shasum -a 256 Protium-0.7.5-beta.1.dmg` with the accompanying notes.
3. To publish, run the workflow with **Publish the signed DMG as a public GitHub prerelease**
   checked. This builds and verifies a new image from the selected commit. Use a higher beta
   number if anyone installed the previous artifact. Protium never installs a same-version
   replacement. GitHub keeps the stable release as Latest.
4. Verify from 0.7.3 or the preceding beta on a Mac. With betas disabled the new beta should be absent.
   Enable them, check for updates, install, then confirm Protium reopens with the new version.
   Verify the Steam setup and launch a game. A workflow run alone cannot test this handoff.

## What the workflow builds

This job compiles the Swift app, packages the launcher and compatibility data, and embeds
a dated copy of the Unreleased notes. Before the signing step it builds `msgothic.ttc` from
the repository's Ume fonts and Proton name patches. The build downloads a checksum-pinned
FontTools wheel into a temporary directory. For offline packaging, set `FONTTOOLS_WHEEL`
to the same pure Python wheel listed in [make-fonts.py](make-fonts.py). The app needs
no additional Python packages at runtime.

The workflow takes Wine, the provisioned loader, Python and
licenses from the official 0.7.3 image after checking its SHA-256 and app signature.
The build stops if native inputs changed. For Wine, FEX, patches or loader changes, build
a new runtime with [make-release.sh](make-release.sh) and review the pin before reusing it.

The job checks game evidence and generated docs, signs the app with hardened runtime,
notarizes and staples the app and DMG, then runs Gatekeeper and the in-app update verifier.
The updater checks the team, bundle identifier, signed version and build number again
before replacement. The signed `VERSION` contains the complete beta string. For example,
`0.7.5-beta.1` uses marketing version `0.7.5` and build `0.7.5b1`.
