#!/bin/bash
# Shared by make-release.sh and make-beta.sh. Call finish_release after signing all nested code.
# SPDX-License-Identifier: GPL-3.0-or-later

build_window() {
    log "the window"
    swiftc -swift-version 5 -O -target "arm64-apple-macos$MIN_MACOS" -framework AppKit -framework UserNotifications \
        -o "$C/MacOS/Protium" "$SCRIPT_DIR/app/Protium.swift"
}

copy_steamplay() {
    log "the Steam Play scripts"
    local f
    for f in steamplay steamplay-launch steamplay-run.sh; do
        cp "$SCRIPT_DIR/$f" "$C/Resources/steamplay/$f"
    done
    rsync -a --exclude .DS_Store "$SCRIPT_DIR/steamplay-tools" "$SCRIPT_DIR/compat" "$C/Resources/steamplay/"
    # what "steamplay version" answers with, and the app compares the newest release to
    echo "$VERSION" >"$C/Resources/steamplay/VERSION"
    cp "$CHANGELOG" "$C/Resources/steamplay/CHANGELOG.md"

    # Keep these resources outside the signed Wine runtime reused by beta builds.
    local fonts=$C/Resources/steamplay/fonts licenses=$C/SharedSupport/licenses/ume
    mkdir -p "$fonts" "$licenses"
    if [ "$#" = 1 ]; then
        cp "$1"/{msgothic.ttc,simsun.ttc,msyh.ttf,malgun.ttf,nirmala.ttf} "$fonts/"
    else
        python3 -I -B "$SCRIPT_DIR/make-fonts.py" "$fonts"
    fi
    mkdir -p "$C/SharedSupport/licenses/source-han-sans"
    cp "$SCRIPT_DIR/../fonts/source-han-sans/LICENSE.txt" "$C/SharedSupport/licenses/source-han-sans/"
    mkdir -p "$C/SharedSupport/licenses/noto"
    cp "$SCRIPT_DIR/../fonts/noto/LICENSE" "$C/SharedSupport/licenses/noto/"
    cp "$SCRIPT_DIR"/../fonts/ume/{license.html,PROTON_NOTE.md} "$licenses/"
}

sign() { codesign --force --options runtime --timestamp --sign "$SIGN_IDENTITY" "$@"; }

finish_release() {
    local app=$1
    local -a notary_args
    if [ -n "${NOTARY_API_KEY:-}" ]; then
        notary_args=(--key "$NOTARY_API_KEY" --key-id "${NOTARY_KEY_ID:?}" --issuer "${NOTARY_ISSUER_ID:?}")
    else
        notary_args=(--keychain-profile "$NOTARY_PROFILE")
    fi
    log "signing Protium.app"
    sign "$C/MacOS/Protium"
    sign "$app"
    codesign --verify --deep --strict "$app" || die "the signature of $app does not verify"

    ########################################################################
    # 5. Notarize the app, make the disk image, notarize it
    ########################################################################
    notarize() {
        log "notarizing $(basename "$1")"
        xcrun notarytool submit "$1" "${notary_args[@]}" --wait --output-format json >"$1.notary.json" \
            || die "notarytool failed for $1"
        grep -q '"status" *: *"Accepted"' "$1.notary.json" || die "$1 was not accepted: $(cat "$1.notary.json")"
    }
    if [ "$NOTARIZE" = 1 ]; then
        zip=$RELEASE_DIR/Protium-$VERSION.zip
        rm -f "$zip"
        ditto -c -k --keepParent "$app" "$zip"
        notarize "$zip"
        xcrun stapler staple "$app"
        rm -f "$zip"
    fi

    log "disk image"
    dmg=$RELEASE_DIR/Protium-$VERSION.dmg
    stage=$RELEASE_DIR/dmg-stage
    rm -rf "$stage" "$dmg"
    mkdir -p "$stage"
    ditto "$app" "$stage/Protium.app"
    ln -s /Applications "$stage/Applications"
    hdiutil create -quiet -volname "Protium $VERSION" -srcfolder "$stage" -fs APFS -format ULMO "$dmg"
    rm -rf "$stage"
    sign "$dmg"
    if [ "$NOTARIZE" = 1 ]; then
        notarize "$dmg"
        xcrun stapler staple "$dmg"
        spctl -a -vv -t open --context context:primary-signature "$dmg" 2>&1 | sed 's/^/:: /' >&2 || true
    fi
    # the release's page, for macos/publish-release.sh
    CHANGELOG=$CHANGELOG MIN_MACOS=$MIN_MACOS "$SCRIPT_DIR/release-notes.sh" "$VERSION" "$dmg" \
        "$RELEASE_DIR/Protium-$VERSION.notes.md"
    log "done: $dmg ($(du -h "$dmg" | cut -f1); app $(du -sh "$app" | cut -f1))"
}
