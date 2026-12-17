#!/bin/bash
#
# Writes a release's page to stdout: its section of CHANGELOG.md (kept in the form of
# keepachangelog.com: "## [1.2.3] - 2026-01-31"), then what every release says
# (requirements, how to install, the disk image's checksum, where the source is).
#
#   macos/release-notes.sh <version> --check
#   macos/release-notes.sh <version> <disk image> [notes file]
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
if [[ "$VERSION" == *-beta.* ]]; then
    echo '**Beta build.** For later beta builds, enable **Include beta updates** in Protium.'
    echo
fi
printf '%s\n' "$changes"
if [ -n "$merged" ]; then
    printf '\n## Pull requests\n\nMerged since %s:\n\n%s\n' "$prev" "$merged"
fi
cat <<EOF

## Requirements

- An Apple Silicon Mac
- macOS $MIN_MACOS or later
- Steam for Mac

## Install

1. Download \`$(basename "$dmg")\` and open it.
2. Drag Protium into the Applications folder, over the older one if there is one, and open it from there.
3. The first time: quit Steam, then click **Set up Steam** in Protium's window. It asks for an administrator password once, to make the folder Steam finds its compatibility tools in.
4. Start Steam and install a Windows game from your library.

The app is signed with a Developer ID and notarized by Apple.

## Verify the download

\`\`\`
shasum -a 256 $(basename "$dmg")
$digest
\`\`\`

## Source and licenses

Protium is GPL-3.0-or-later; its components keep their own licenses. Every component's license is in the app under \`Contents/SharedSupport/licenses\`, and \`SOURCE.txt\` there lists the repository and commit each one was built from. This release is built from \`$(commit "$PROTON_DIR")\` of this repository and \`$(git -C "$PROTON_DIR" rev-parse --short=8 HEAD:wine 2>/dev/null || echo unknown)\` of [protium-wine](https://github.com/0xLeathery/protium-wine). The changes of every release are in [CHANGELOG.md](https://github.com/0xLeathery/protium/blob/macos-port/CHANGELOG.md).
EOF
if [ $# = 3 ]; then
    mv -f "$tmp" "$3"
    trap - EXIT
fi
