#!/bin/bash
#
# Writes the matching CHANGELOG.md section (e.g. "## [1.2.3] - 2026-01-31"), merged
# pull requests, installation instructions, checksum and source revisions to stdout
# or the given notes file. Listing pull requests requires gh with repository read access.
#
#   macos/release-notes.sh <version> --check
#   macos/release-notes.sh <version> <disk image> [notes file]
# Keep "## Requirements" as the first shared heading. The in-app updater stops there.
# publish-release.sh checks the command, digest and source revision before publishing.
#
# macos/make-release.sh runs it for $RELEASE_DIR/Protium-<version>.notes.md, which
# macos/publish-release.sh publishes.

set -euo pipefail
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
PROTON_DIR=$(cd "$SCRIPT_DIR/.." && pwd)
die() { echo "release-notes.sh: $*" >&2; exit 1; }
[ $# = 2 ] || [ $# = 3 ] || { echo "usage: release-notes.sh <version> <disk image|--check> [notes file]" >&2; exit 64; }
VERSION=$1
dmg=$2
MIN_MACOS=${MIN_MACOS:-27.0}
commit() { git -C "$1" rev-parse --short=8 HEAD 2>/dev/null || echo unknown; }

# Check the inputs before making a disk image. Don't emit a partial page on a lookup failure.
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-beta\.([1-9][0-9]{0,2}))?$ ]] \
    && (( ${BASH_REMATCH[2]:-0} <= 255 )) || die "invalid release version $VERSION"
changes=$(awk -v v="[$VERSION]" '/^## /{on = ($2 == v); next} /^\[[^]]*\]: /{on = 0} on' "${CHANGELOG:-$PROTON_DIR/CHANGELOG.md}" \
    | awk 'NF {for (; blank > 0; blank--) print ""; print; seen = 1; next} seen {blank++}')
[ -n "$changes" ] || die "CHANGELOG.md has no changes for [$VERSION]: move the release's entries out of [Unreleased] first"

# The newest stable tag below HEAD other than this version. Read the entire list so that
# pipefail treats neither an empty match nor an early reader exit as a git error.
prev=$(git -C "$PROTON_DIR" tag --merged HEAD --sort=-creatordate --list 'v*' \
    | awk -v current="v$VERSION" '$0 ~ /^v[0-9]+\.[0-9]+\.[0-9]+$/ && $0 != current && !seen {print; seen=1}')
[ -n "$prev" ] || die "no earlier v* tag below HEAD. Fetch the release tags and history first."
command -v gh >/dev/null || die "GitHub CLI (gh) is required to list merged pull requests"
if [ "$dmg" = --check ]; then
    gh pr list -R "${REPO:-0xLeathery/protium}" --state merged --limit 1 --json number >/dev/null \
        || die "could not list the pull requests with gh"
    exit 0
fi
[ -s "$dmg" ] || die "missing or empty disk image: $dmg"
digest=$(shasum -a 256 "$dmg" | cut -d' ' -f1)
[[ "$digest" =~ ^[0-9a-f]{64}$ ]] || die "no SHA-256 for $dmg"

# Include PRs whose merge commits are in HEAD but not in the previous release.
prs=$(gh pr list -R "${REPO:-0xLeathery/protium}" --state merged --limit 200 \
        --json number,title,author,mergeCommit \
        --jq '.[] | select(.mergeCommit != null) | "\(.mergeCommit.oid)\t\(.number)\t\(.author.login)\t\(.title)"') \
    || { echo "release-notes.sh: could not list the pull requests with gh" >&2; exit 1; }
merged=$(while IFS=$'\t' read -r oid number login title; do
    [ -n "$oid" ] || continue
    git -C "$PROTON_DIR" merge-base --is-ancestor "$oid" HEAD 2>/dev/null || continue
    git -C "$PROTON_DIR" merge-base --is-ancestor "$oid" "$prev" 2>/dev/null && continue
    printf -- '- #%s %s, by @%s\n' "$number" "$title" "$login"
done <<<"$prs" | sort -t'#' -k2 -n)
# Replace a prior notes file only when the complete new page has been written.
if [ $# = 3 ]; then
    tmp=$(mktemp "$3.tmp.XXXXXX")
    trap 'rm -f "$tmp"' EXIT
    exec >"$tmp"
fi
docs_ref=macos-port
if [[ "$VERSION" == *-beta.* ]]; then
    docs_ref=v$VERSION
    echo "**Beta build.** Protium 0.7.3 can find this release if you enable **Include beta updates**. Read the [beta test guide](https://github.com/0xLeathery/protium/blob/$docs_ref/macos/BETA.md) before installing."
    echo
fi
printf '%s\n' "$changes"
if [ -n "$merged" ]; then
    printf '\n## Pull requests\n\nMerged since %s:\n\n%s\n' "$prev" "$merged"
fi
cat <<EOF

## Requirements

- A Mac with Apple silicon
- macOS $MIN_MACOS or later
- Steam for Mac

## Install

EOF
if [[ "$VERSION" == *-beta.* ]]; then
    cat <<EOF
Use a disposable installation for setup, Repair, migration or rollback. A
second macOS login still shares Steam’s tools. Back up saves, settings and
the matching app and helper before upgrading. Keep Steam closed if **Status**
shows a warning. Do not use **Uninstall** to recover.

- **Update from 0.7.3.** Quit games and Steam. In Protium, enable
  **Tell me about new versions** and **Include beta updates**. Choose **Check Now**,
  confirm \`$VERSION\` and choose **Update**.
- **Install manually.** Quit games, Steam and Protium. Check the SHA-256 of
  \`$(basename "$dmg")\` below. Open the image, drag Protium to **Applications**
  and open the installed copy.

For a new installation, sign in to Steam and let the library load before you
quit Steam and choose **Set up Steam**. Check **Status** before reopening Steam.
If the helper needs attention, follow the [recovery guide](https://github.com/0xLeathery/protium/blob/$docs_ref/macos/GUARD_RECOVERY.md).

The app is signed with a Developer ID and notarized by Apple.
EOF
else
    cat <<EOF
1. Sign in to Steam for Mac, wait for your library to appear, then quit Steam.
2. Download and open \`$(basename "$dmg")\`. Drag Protium to **Applications** and open it from there.
3. On the **Protium** tab, click **Set up Steam**. macOS may ask for an administrator password
   to create Steam's compatibility tools folder. Protium downloads Windows client files
   directly from Valve.
4. Reopen Steam. Choose a Windows game in your library, click **Install**, then **Play**.

The app is signed with a Developer ID and notarized by Apple.

**Already using Protium?** Quit your games and click **Update** if Protium offers this version.
To update manually, quit Protium and replace the app in **Applications** with the copy from the disk image.
EOF
fi
cat <<EOF

[Tested games](https://github.com/0xLeathery/protium/blob/$docs_ref/.github/README.md#tested-games) · [Game settings](https://github.com/0xLeathery/protium/blob/$docs_ref/.github/GAME_SETTINGS.md) · [Troubleshooting](https://github.com/0xLeathery/protium/blob/$docs_ref/.github/TROUBLESHOOTING.md)

## Verify the download

Run this command in the folder containing the disk image.

\`\`\`sh
shasum -a 256 $(basename "$dmg")
\`\`\`

Compare the first value in the output with this SHA-256 checksum.

\`\`\`text
$digest
\`\`\`

## Source and licenses

Protium uses GPL-3.0-or-later. Each component keeps its own license. The app includes
the licenses and a \`SOURCE.txt\` listing component revisions in \`Contents/SharedSupport/licenses\`.

This release is built from \`$(commit "$PROTON_DIR")\` of this repository and
\`$(git -C "$PROTON_DIR" rev-parse --short=8 HEAD:wine 2>/dev/null || echo unknown)\` of [protium-wine](https://github.com/0xLeathery/protium-wine).
See the [changelog](https://github.com/0xLeathery/protium/blob/$docs_ref/CHANGELOG.md) for earlier releases.
EOF
if [ $# = 3 ]; then
    mv -f "$tmp" "$3"
    trap - EXIT
fi
