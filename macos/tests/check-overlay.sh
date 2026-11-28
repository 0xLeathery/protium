#!/bin/bash
#
# Whether Valve's overlay library on this Mac still is what Protium's loading of it rests on
# (wine/dlls/winemac.drv/cocoa_main.m). Valve can change the library with any Steam client
# update, so run this after one.
#
#   macos/tests/check-overlay.sh [game=<app id>] [steam=<app id>] [noannounce]
#
# Builds macos/tests/overlay_probe.m (see its head) and runs it in its two orders: the library
# loaded before the application object is made, which is what Wine's Mac driver does, and after
# it, which must leave the library unable to draw. No Wine, no game, no window; a few seconds.
# Steam's files must be there, Steam need not be running.
#
# With steam=<app id> the first run also asks the running Steam for its overlay program for this
# process, as a game of that id (about ten seconds more). That is a look at Steam, not a fact
# with a verdict.
#
# Prints the probe's lines, then "overlay probe PASS" or "overlay probe FAIL". The output is kept
# in $BUILD_ROOT/evidence/overlay/probe-<time>.txt. Exit status: 1 when a fact failed, 2 when the
# probe could not be built.

set -u
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
BUILD_ROOT=${BUILD_ROOT:-$HOME/projects/proton-macos-build}
E=${EVIDENCE_DIR:-$BUILD_ROOT/evidence/overlay}
mkdir -p "$E"
out=$E/probe-$(date +%Y%m%d-%H%M%S).txt

if [ ! -x "$E/overlay_probe" ] || [ "$SCRIPT_DIR/overlay_probe.m" -nt "$E/overlay_probe" ]; then
    clang -O1 -Wall -fno-objc-arc -o "$E/overlay_probe" "$SCRIPT_DIR/overlay_probe.m" \
        -framework AppKit -framework Metal -framework QuartzCore || exit 2
fi

{
    echo "== the library first, then the application object (Wine's order) $*"
    "$E/overlay_probe" "$@"
    echo "== the application object first"
    "$E/overlay_probe" late
} 2>&1 | tee "$out"
# a run ends with "all facts hold" or, with no Steam on this Mac, with SKIP
if grep -q '^overlay probe: FAIL' "$out" || [ "$(grep -c '^overlay probe: all facts hold\|^overlay probe: SKIP' "$out")" != 2 ]; then
    echo "overlay probe FAIL"
    rc=1
else
    echo "overlay probe PASS"
    rc=0
fi
echo "kept in $out"
exit "$rc"
