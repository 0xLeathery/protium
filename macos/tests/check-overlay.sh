#!/bin/bash
#
# Whether Valve's overlay library on this Mac still is what Protium's loading of it rests on
# (wine/dlls/winemac.drv/cocoa_main.m). Valve can change the library with any Steam client
# update, so run this after one.
#
#   macos/tests/check-overlay.sh [game=<app id>] [steam=<app id>] [picture=<prefix>] [open] [noannounce]
#
# Builds macos/tests/overlay_probe.m (see its head) and runs it in its two orders: the library
# loaded before the application object is made, which is what Wine's Mac driver does, and after
# it, which must leave the library unable to draw. No Wine, no game, no window; a few seconds.
# Steam's files must be there, Steam need not be running.
#
# With steam=<app id> the first run also asks the running Steam for its overlay program for this
# process, as a game of that id (about ten seconds more). And then the same from inside Wine, when
# the checks' Wine prefix is there (macos/tests/check-wave5.sh makes it): frame_cause_test.exe, a
# Direct3D 11 program whose window is never shown, carries the library for eight seconds as a
# program in a game's folder would, and Steam should start its overlay program for that process
# too. What Steam does is a fact with a verdict only while Steam is running.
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
        -framework AppKit -framework Metal -framework QuartzCore -framework ImageIO || exit 2
fi

library="$HOME/Library/Application Support/Steam/Steam.AppBundle/Steam/Contents/MacOS/gameoverlayrenderer.dylib"
steam=
for a in "$@"; do case $a in steam=*) steam=${a#steam=} ;; esac; done
WINE=${WINE:-$BUILD_ROOT/install-aarch64/bin/wine}
PREFIX=${PREFIX:-$BUILD_ROOT/evidence/wave5/prefix}
TOOLCHAIN_DIR=${TOOLCHAIN_DIR:-$HOME/projects/proton-macos-toolchain/llvm-mingw-20261020-ucrt-macos-universal}

# The library in a Wine process: Wine's Mac driver loads it (WINE_STEAM_OVERLAY) into a program in
# the folder WINE_STEAM_OVERLAY_DIR names, and DXMT shows the program's frames with the calls the
# library hooks.
in_wine() {
    local game=$E/game pid= line= valve seen=no i
    mkdir -p "$game"
    "$TOOLCHAIN_DIR/bin/x86_64-w64-mingw32-clang" -O2 -Wall -o "$game/frame_cause_test.exe" "$SCRIPT_DIR/frame_cause_test.c" \
        -ld3d11 -ld3dcompiler -ldxguid -luuid -luser32 >"$E/wine.build" 2>&1 || { echo "overlay probe: FAIL frame_cause_test.c builds ($E/wine.build)"; return; }
    : >"$E/wine.err"
    WINEPREFIX=$PREFIX WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml=" WINE_STEAM_OVERLAY=$library \
        WINE_STEAM_OVERLAY_DIR="Z:${game//\//\\}\\" SteamGameId=$steam SteamOverlayGameId=$steam SteamAppId=$steam \
        STEAM_OVERLAY_LOGGING=1 STEAM_OVERLAY_LOGGING_FLUSH=1 \
        "$WINE" "$game/frame_cause_test.exe" show=0 frames=900 every=1000000 size=1280x720 >"$E/wine.out" 2>"$E/wine.err" </dev/null &
    # while it runs: the process the driver's line names, and Steam's overlay program for it
    for i in $(seq 1 80); do
        kill -0 $! 2>/dev/null || break
        [ -n "$pid" ] || pid=$(sed -n 's/^Overlay: (frame_cause_test.exe, pid \([0-9]*\)).*/\1/p' "$E/wine.err" | head -1)
        [ -n "$pid" ] && pgrep -fl 'MacOS/gameoverlayui' | grep -q -- "-pid $pid " && seen=yes
        /bin/sleep 0.5
    done
    wait $! 2>/dev/null
    line=$(grep -a '^Overlay: ' "$E/wine.err" | head -1)
    [ -n "$pid" ] || pid=$(echo "$line" | sed -n 's/^Overlay: (frame_cause_test.exe, pid \([0-9]*\)).*/\1/p')
    valve=/tmp/gameoverlayrenderer.${pid:-none}.log
    case $line in
        *"loaded in "*", 3 of 3 hooks") echo "overlay probe: PASS in Wine: $line" ;;
        *) echo "overlay probe: FAIL in Wine: the driver's line is '${line:-missing}' ($E/wine.err)" ;;
    esac
    if tr -d '\r' <"$E/wine.out" | grep -q '^frame cause test: 900 frames in .*, 0 not presented'; then
        echo "overlay probe: PASS in Wine: the program showed its 900 frames and ended"
    else
        echo "overlay probe: FAIL in Wine: the program's last line is '$(tr -d '\r' <"$E/wine.out" | tail -1 | cut -c1-100)'"
    fi
    if grep -aq 'ValveGetScreenSize( 1280, 720 )' "$valve" 2>/dev/null && grep -aq 'One-time initialization' "$valve"; then
        echo "overlay probe: PASS in Wine: the library did its one-time start-up and its present hook saw the Direct3D 11 frames"
    else
        echo "overlay probe: FAIL in Wine: the library's log lacks its start-up or the frames' size ($E/wine.valve.log)"
    fi
    echo "overlay probe: note in Wine: the library's log has $(grep -ac 'Took lock, but old thread id' "$valve" 2>/dev/null) lock warning(s)"
    if pgrep -x steam_osx >/dev/null; then
        if [ $seen = yes ]; then
            echo "overlay probe: PASS in Wine: Steam started gameoverlayui for the Wine process (pid $pid, game $steam)"
        else
            echo "overlay probe: FAIL in Wine: Steam did not start gameoverlayui for the Wine process (pid ${pid:-unknown}, game $steam)"
        fi
    else
        echo "overlay probe: note in Wine: Steam is not running, so whether it starts gameoverlayui was not seen"
    fi
    [ -f "$valve" ] && mv "$valve" "$E/wine.valve.log"
}

{
    echo "== the library first, then the application object (Wine's order) $*"
    "$E/overlay_probe" "$@"
    echo "== the application object first"
    "$E/overlay_probe" late
    if [ -n "$steam" ] && [ -f "$library" ]; then
        if [ -x "$WINE" ] && [ -d "$PREFIX" ]; then
            echo "== in a Wine process, as game $steam"
            in_wine
        else
            echo "overlay probe: note no Wine at $WINE or no prefix at $PREFIX: the look from inside Wine was left out"
        fi
    fi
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
