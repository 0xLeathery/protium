#!/bin/bash
# Assemble a 0.7.5 app/launcher beta on a fresh GitHub-hosted Mac. See BETA.md.
# --prepare signs only the local test app. It never makes a distributable image.
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
cd "$SCRIPT_DIR/.."
# shellcheck source=macos/release-package.sh
source "$SCRIPT_DIR/release-package.sh"
log() { echo ":: $*" >&2; }
die() { echo "make-beta.sh: $*" >&2; exit 1; }

[[ "${VERSION:-}" =~ ^0\.7\.5-beta\.([1-9][0-9]{0,2})$ ]] && (( BASH_REMATCH[1] <= 255 )) \
    || die "expected 0.7.5-beta.N with N between 1 and 255"
number=${BASH_REMATCH[1]}
prepare=0
if [ "$#" = 1 ] && [ "$1" = --prepare ]; then
    [ -z "${GITHUB_ACTIONS:-}" ] || die "local app preparation is not a release job"
    prepare=1
elif [ "$#" = 0 ]; then
    : "${MACOS_CERTIFICATE_P12_BASE64:?}" "${MACOS_CERTIFICATE_PASSWORD:?}" "${NOTARY_KEY_P8_BASE64:?}" "${NOTARY_KEY_ID:?}" "${NOTARY_ISSUER_ID:?}"
else
    die "usage: make-beta.sh [--prepare]"
fi
# Do not pass credentials through the environment of the build tools.
export -n MACOS_CERTIFICATE_P12_BASE64 MACOS_CERTIFICATE_PASSWORD NOTARY_KEY_P8_BASE64 NOTARY_KEY_ID NOTARY_ISSUER_ID
base=452ebc3c33d6b2dbdd4a68837b628f05fd434b80
digest=6a42f53a650cf6d134f720bfe69e103123a6b8abc26c970532da131e45b7f7b0
[ "$(cat macos/app/VERSION)" = 0.7.3 ] || die "review the runtime pin for this release"
[ "$(git rev-parse 'v0.7.3^{commit}')" = "$base" ] || die "incorrect v0.7.3 tag"
git merge-base --is-ancestor "$base" HEAD || die "need the full history including v0.7.3"
git diff --quiet "$base" HEAD -- . ':(exclude).github' ':(exclude)macos' ':(exclude)*.md' &&
    git diff --quiet "$base" HEAD -- 'macos/build-*.sh' macos/bundle-wine.sh macos/patches macos/wine-loader.entitlements \
    || die "native inputs changed since v0.7.3. Build a new runtime with make-release.sh"
[ -z "$(git status --porcelain --untracked-files=no)" ] || die "checkout has uncommitted changes"
if git rev-parse -q --verify "refs/tags/v$VERSION" >/dev/null; then die "tag v$VERSION already exists"; fi
[ "$(uname -m)" = arm64 ] || die "requires an Apple Silicon runner"
RELEASE_DIR=${RUNNER_TEMP:?}/release
if [ "$prepare" = 1 ]; then RELEASE_DIR=$RUNNER_TEMP/local-test; fi
app=$RELEASE_DIR/Protium.app
C=$app/Contents
MIN_MACOS=27.0
NOTARIZE=1
CHANGELOG=$RELEASE_DIR/CHANGELOG.md
mkdir "$RELEASE_DIR"
if [ "$prepare" = 1 ]; then
    python3 -I -B macos/make-fonts.py "$RUNNER_TEMP/msgothic.ttc"
fi
sed "s/^## \[Unreleased\]$/## [$VERSION] - $(date -u +%F)/" CHANGELOG.md >"$CHANGELOG"
CHANGELOG=$CHANGELOG macos/release-notes.sh "$VERSION" --check
python3 -B macos/steamplay docs --check
python3 -B macos/steamplay evidence --check

work=$(mktemp -d "$RUNNER_TEMP/protium.XXXXXX")
mount=$work/base
keychain=$work/signing.keychain-db
cleanup() {
    if [ "$prepare" = 0 ]; then security delete-keychain "$keychain" >/dev/null 2>&1 || true; fi
    rm -f "$work/certificate.p12" "$work/key.p8"
    if [ -d "$mount/Protium.app" ]; then hdiutil detach -quiet "$mount" || return; fi
    rm -rf "$work"
}
trap cleanup EXIT
log "checking the signed 0.7.3 runtime"
if [ "$prepare" = 1 ] && [ -n "${BASE_DMG:-}" ]; then
    cp "$BASE_DMG" "$work/base.dmg"
else
    curl --fail --silent --show-error --location --retry 3 --proto '=https' \
        https://github.com/0xLeathery/protium/releases/download/v0.7.3/Protium-0.7.3.dmg -o "$work/base.dmg"
fi
[ "$(shasum -a 256 "$work/base.dmg" | cut -d' ' -f1)" = "$digest" ] || die "incorrect 0.7.3 disk image"
mkdir "$mount"
hdiutil attach -quiet -readonly -nobrowse -noautoopen -mountpoint "$mount" "$work/base.dmg"
codesign --verify --deep --strict -R='anchor apple generic and identifier "com.redshot.protium" and certificate leaf[subject.OU] = "922Z3D8FB9"' "$mount/Protium.app"
spctl --assess --type execute "$mount/Protium.app"
ditto "$mount/Protium.app" "$app"
hdiutil detach -quiet "$mount"
[ "$(cat "$C/Resources/steamplay/VERSION")" = 0.7.3 ] || die "wrong runtime version"
[ -s "$C/SharedSupport/runtime/share/wine/mono/wine-mono/support/winemono-support.msi" ] || die "missing Mono"

# Replace the outer application. Leave the signed loader, its profile and Python intact.
rm -rf "$C/Resources/steamplay" "$C/_CodeSignature"
rm -f "$C/MacOS/Protium"
mkdir "$C/Resources/steamplay"
build_window
copy_steamplay "$RUNNER_TEMP/msgothic.ttc"
loader=$C/SharedSupport/runtime/lib/wine/aarch64-unix/wine.app
[ -s "$loader/Contents/embedded.provisionprofile" ] || die "missing loader profile"
codesign -d --entitlements :- "$loader" >"$work/entitlements.plist" 2>/dev/null
[ "$(/usr/libexec/PlistBuddy -c 'Print :com.apple.developer.cross-architecture-support' "$work/entitlements.plist")" = true ] \
    || die "missing cross-architecture entitlement"
plutil -replace CFBundleShortVersionString -string 0.7.5 "$C/Info.plist"
plutil -replace CFBundleVersion -string "0.7.5b$number" "$C/Info.plist"
source_file=$C/SharedSupport/licenses/SOURCE.txt
cp "$source_file" "$work/runtime-source"
{
    echo "Protium $VERSION app and Steam Play scripts: https://github.com/0xLeathery/protium/commit/$(git rev-parse HEAD)"
    echo "Japanese fonts: UmeFont 670 from fonts/ume in the same commit (license in ume/)"
    echo "Bundled runtime and dependencies from Protium v0.7.3:"
    cat "$work/runtime-source"
} >"$source_file"

if [ "$prepare" = 1 ]; then
    SIGN_IDENTITY=$(security find-identity -v -p codesigning |
        awk '/Developer ID Application: .*\(922Z3D8FB9\)/ && !found {print $2; found=1}')
    [ -n "$SIGN_IDENTITY" ] || die "expected Protium's Developer ID Application certificate"
    sign_release_app "$app"
    log "Local test app only. No notarisation or disk image. Do not distribute $app"
    exit 0
fi

# Import credentials only for the signing phase on this disposable runner.
umask 077
printf '%s' "${MACOS_CERTIFICATE_P12_BASE64:?}" | base64 -D >"$work/certificate.p12"
NOTARY_API_KEY=$work/key.p8
printf '%s' "${NOTARY_KEY_P8_BASE64:?}" | base64 -D >"$NOTARY_API_KEY"
unset MACOS_CERTIFICATE_P12_BASE64 NOTARY_KEY_P8_BASE64
password=$(openssl rand -hex 32)
security create-keychain -p "$password" "$keychain"
security set-keychain-settings -lut 7200 "$keychain"
security unlock-keychain -p "$password" "$keychain"
security import "$work/certificate.p12" -k "$keychain" -P "${MACOS_CERTIFICATE_PASSWORD:?}" -T /usr/bin/codesign
unset MACOS_CERTIFICATE_PASSWORD
rm -f "$work/certificate.p12"
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$password" "$keychain" >/dev/null
security list-keychains -d user -s "$keychain"
SIGN_IDENTITY=$(security find-identity -v -p codesigning "$keychain" |
    awk '/Developer ID Application: .*\(922Z3D8FB9\)/ && !found {print $2; found=1}')
[ -n "$SIGN_IDENTITY" ] || die "expected Protium's Developer ID Application certificate"
umask 022
finish_release "$app"
xcrun stapler validate "$dmg"
spctl -a -t open --context context:primary-signature "$dmg"
export STEAMPLAY_HOME=$work/test-home
python3 -B macos/steamplay updates beta on
python3 -B macos/steamplay update --verify "$dmg" "$VERSION"
