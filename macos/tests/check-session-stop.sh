#!/bin/bash
#
# Check that a game's Wine session ends when "record --after" has seen its steam.exe go: Steam's
# Stop ends steam.exe first and leaves the game and the wineserver behind in the prefix, and the
# clean-up that follows has to end them, in that prefix only.
#
#   macos/tests/check-session-stop.sh
#
# Items (pass/fail):
#   1  a game that ends by itself: steam.exe starts the game (ping.exe, about five seconds), the
#      game ends, steam.exe ends with its exit code 0, and the run is recorded with no forced
#      ending (no ":: steamplay:" line in its log, and the prefix's wineserver is gone at once)
#   2  Steam's Stop: the session is started as a small app bundle through LaunchServices (as Steam
#      starts a game's tool), steam.exe starts notepad.exe, and NSRunningApplication.terminate --
#      the Cocoa Quit request, no signal -- ends steam.exe. macOS knows a process only when it was
#      started as an app or shows a window, and steam.exe's own windows stay hidden, so the app
#      bundle is what makes the Quit request reach it; SteamAppId/SteamGameId are set as
#      steamplay-run.sh sets them. The run is recorded once steam.exe has gone.
#   3  the clean-up, with the game left behind: a session like steamplay-run.sh starts (from this
#      shell, not as an app) is ended by SIGTERM to steam.exe alone -- Wine's own process exit,
#      which leaves notepad.exe and the wineserver in the prefix (a Cocoa Quit ends Wine's whole
#      session on this build, game included, so it cannot make this state). "record --after" then
#      has to end notepad.exe and the prefix's wineserver by itself, write one ":: steamplay:"
#      line to the run's log, and leave a second prefix's game and wineserver running.
#
# WINE names another Wine to test (its bin/wineserver and notepad.exe are used too). Default: the
# installed Protium.app's runtime. Without one, or with no Mac Steam client for steam.exe to
# connect to, the whole check is skipped. The Quit request needs Automation permission for the
# terminal running this (macOS asks the first time); without it the request is refused.
# Logs and the prefixes go to $EVIDENCE_DIR (default a new folder under $TMPDIR), which is kept
# with KEEP=1 and removed otherwise, with every process the check started.

set -u

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
PROTON_DIR=$(cd "$SCRIPT_DIR/../.." && pwd)
WINE=${WINE:-/Applications/Protium.app/Contents/SharedSupport/runtime/bin/wine}
WINE_INSTALL=$(cd "$(dirname "$WINE")/.." 2>/dev/null && pwd)
WINESERVER=${WINESERVER:-${WINE_INSTALL:+$WINE_INSTALL/bin/wineserver}}
PYTHON=${PYTHON:-/usr/bin/python3}
APPID=${APPID:-424242}
GRACE=${STEAMPLAY_STOP_GRACE_SECONDS:-2}
ENDSESSION=${STEAMPLAY_STOP_ENDSESSION_SECONDS:-2}
RUN_TIMEOUT=${RUN_TIMEOUT:-180}
STEAM_ROOT=${STEAM_ROOT:-$HOME/Library/Application Support/Steam}
CLIENT_DIR=${STEAM_COMPAT_CLIENT_INSTALL_PATH:-$STEAM_ROOT/Steam.AppBundle/Steam/Contents/MacOS}
LSREGISTER=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister

if [ ! -x "$WINE" ] || [ ! -x "$WINESERVER" ]; then
    echo "SKIP: no Wine to test at $WINE"
    exit 0
fi
if [ ! -f "$CLIENT_DIR/steamclient.dylib" ]; then
    echo "SKIP: no Mac Steam client at $CLIENT_DIR (steam.exe cannot start as Steam's process without it)"
    exit 0
fi

if [ -n "${EVIDENCE_DIR:-}" ]; then
    mkdir -p "$EVIDENCE_DIR"
else
    EVIDENCE_DIR=$(mktemp -d "${TMPDIR:-/tmp}/session-stop.XXXXXX")
    WORK_CREATED=1
fi
FAILED=0
pass() { echo "PASS  item $1: $2"; }
fail() { echo "FAIL  item $1: $2"; FAILED=1; }

cleanup() {
    local pid prefix
    for pid in ${GAME_PID:-}; do
        kill -9 "$pid" 2>/dev/null
    done
    for prefix in "$TARGET" "$OTHER"; do
        [ -d "$prefix" ] || continue
        WINEPREFIX=$prefix run_timeout 15 "$WINESERVER" -k >/dev/null 2>&1
    done
    if [ -n "${WORK_CREATED:-}" ] && [ -z "${KEEP:-}" ]; then
        rm -rf -- "${EVIDENCE_DIR:?}"
    fi
}
trap cleanup EXIT

# run_timeout SECONDS command...: ends command after that many seconds, as check-wave5.sh does
# (macOS has no timeout(1))
run_timeout() {
    local t=$1; shift
    perl -e 'my $t = shift; my $pid = fork; die "fork: $!" unless defined $pid;
             if (!$pid) { exec @ARGV or die "exec: $!" }
             $SIG{ALRM} = sub { kill "KILL", $pid }; alarm $t; waitpid $pid, 0;
             exit((($? & 127) == 9) ? 142 : ($? & 127) ? 128 + ($? & 127) : $? >> 8)' "$t" "$@"
}

wine_env() {   # prefix command...
    local prefix=$1; shift
    WINEPREFIX=$prefix WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml=' "$@" </dev/null
}
# steam.exe is Steam's process only with SteamGameId (steam_helper/steam.c creates its windows
# then), and it connects to the running Mac Steam through steamclient.dylib.
wine_steam() {   # prefix command...
    local prefix=$1; shift
    SteamAppId=999999 SteamGameId=999999 STEAM_COMPAT_CLIENT_INSTALL_PATH=$CLIENT_DIR \
    WINEPREFIX=$prefix WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml=' "$@" </dev/null
}

# A small app bundle that starts the game's session through LaunchServices, with the environment
# steamplay-run.sh gives it, so that a Cocoa Quit request can be addressed to steam.exe.
make_steam_app() {   # prefix game-exe app-dir
    local prefix=$1 exe=$2 app=$3
    mkdir -p "$app/Contents/MacOS"
    cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>steam-session</string>
<key>CFBundleIdentifier</key><string>com.example.protium-session-stop</string>
<key>CFBundleName</key><string>Protium session stop check</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>LSMinimumSystemVersion</key><string>12.0</string>
</dict></plist>
PLIST
    {
        echo '#!/bin/bash'
        printf 'export WINEPREFIX=%q WINEDEBUG=-all WINEDLLOVERRIDES=%q\n' "$prefix" 'mscoree,mshtml='
        printf 'export SteamAppId=999999 SteamGameId=999999\n'
        printf 'export STEAM_COMPAT_CLIENT_INSTALL_PATH=%q\n' "$CLIENT_DIR"
        printf 'exec %q %q %q >>%q 2>&1\n' "$WINE" 'c:\windows\system32\steam.exe' "$exe" \
            "$EVIDENCE_DIR/item2.log"
    } > "$app/Contents/MacOS/steam-session"
    chmod +x "$app/Contents/MacOS/steam-session"
}

winpath() { printf 'Z:%s' "${1//\//\\}"; }
steam_pid() { pgrep -f '^c:.windows.system32.steam' | head -1; }
notepad_pid() { pgrep -f '^Z:.*notepad\.exe' | head -1; }

make_prefix() {
    mkdir -p "$1"
    WINEPREFIX=$1 WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml=' \
        run_timeout "$RUN_TIMEOUT" "$WINE" wineboot -u >>"$EVIDENCE_DIR/wineboot.log" 2>&1
}

mark_running() {   # pid: what "record --after" writes meanwhile, so the clean-up knows whose run it is
    mkdir -p "$HOME_DIR/running"
    printf '{"app": %d, "pid": %s, "start": %s, "log": "%s"}\n' "$APPID" "$1" "$STARTED" "$LOG" \
        > "$HOME_DIR/running/$APPID.json"
}

start_waiter() {   # pid log: "record --after", which leaves this shell at once
    STEAMPLAY_HOME=$HOME_DIR STEAMPLAY_NO_SYSTEM_LOG=1 PROTIUM_VERSION=0.0.0-check \
    WINEPREFIX=$TARGET STEAMPLAY_WINE_INSTALL=$WINE_INSTALL \
    STEAMPLAY_STOP_GRACE_SECONDS=$GRACE STEAMPLAY_STOP_ENDSESSION_SECONDS=$ENDSESSION \
        "$PYTHON" -B "$PROTON_DIR/macos/steamplay" record --after "$1" "$APPID" "$STARTED" "$2" \
        </dev/null >/dev/null 2>&1
}

wait_for() {   # seconds command...
    local limit=$1 i; shift
    for ((i = 0; i < limit * 5; i++)); do
        "$@" && return 0
        sleep 0.2
    done
    return 1
}
wait_gone() { kill -0 "$1" 2>/dev/null && return 1; return 0; }
result_written() { [ -s "$RESULTS" ]; }
prefix_ended() { WINEPREFIX=$1 run_timeout 10 "$WINESERVER" -w >/dev/null 2>&1; }
prefix_running() { ! WINEPREFIX=$1 run_timeout 2 "$WINESERVER" -w >/dev/null 2>&1; }

TARGET=$EVIDENCE_DIR/prefix-target
OTHER=$EVIDENCE_DIR/prefix-other
NOTEPAD=
for arch in aarch64-windows x86_64-windows i386-windows; do
    if [ -f "$WINE_INSTALL/lib/wine/$arch/notepad.exe" ]; then
        NOTEPAD=$WINE_INSTALL/lib/wine/$arch/notepad.exe
        break
    fi
done
if [ -z "$NOTEPAD" ]; then
    echo "SKIP: no notepad.exe in $WINE_INSTALL/lib/wine"
    exit 0
fi
if ! make_prefix "$TARGET"; then
    echo "FAIL  prefix: wineboot did not finish in $TARGET (see $EVIDENCE_DIR/wineboot.log)"
    exit 1
fi

echo "== 1: a game that ends by itself"
HOME_DIR=$EVIDENCE_DIR/home1
RESULTS=$HOME_DIR/results.jsonl
LOG=$EVIDENCE_DIR/run1.log
: > "$LOG"
STARTED=$(date +%s)
wine_steam "$TARGET" "$WINE" 'c:\windows\system32\steam.exe' 'c:\windows\system32\ping.exe' -n 5 127.0.0.1 \
    >"$EVIDENCE_DIR/item1.log" 2>&1 &
TARGET_PID=$!
mark_running "$TARGET_PID"
start_waiter "$TARGET_PID" "$LOG"
if wait_for 60 wait_gone "$TARGET_PID"; then
    wait "$TARGET_PID"
    status=$?
    seconds=$(( $(date +%s) - STARTED ))
    echo "steam.exe ended by itself after $seconds s, exit $status"
else
    status=timeout
fi
if [ "$status" = 0 ] && [ "${seconds:-0}" -ge 3 ] && wait_for 30 result_written; then
    if grep -q '^:: steamplay:' "$LOG"; then
        fail 1 "the run that ended by itself was forced: $(grep '^:: steamplay:' "$LOG" | head -1)"
    elif prefix_ended "$TARGET"; then
        pass 1 "the game ran ${seconds}s, steam.exe ended with it (exit 0), the run was recorded, and the session ended without a forced ending"
    else
        fail 1 "the wineserver of $TARGET was still there after the game ended by itself"
    fi
else
    fail 1 "steam.exe did not end by itself (status $status after ${seconds:-?} s) or the run was not recorded (see $EVIDENCE_DIR/item1.log)"
fi
run_timeout 15 env WINEPREFIX=$TARGET "$WINESERVER" -k >/dev/null 2>&1

echo "== 2: Steam's Stop ends steam.exe with a Cocoa Quit request"
HOME_DIR=$EVIDENCE_DIR/home2
RESULTS=$HOME_DIR/results.jsonl
LOG=$EVIDENCE_DIR/run2.log
: > "$LOG"
STARTED=$(date +%s)
APP=$EVIDENCE_DIR/steam-session.app
make_steam_app "$TARGET" "$(winpath "$NOTEPAD")" "$APP"
# LaunchServices has to know a bundle made just now before "open" launches it
"$LSREGISTER" -f "$APP" >/dev/null 2>&1
open -n "$APP" >/dev/null 2>&1
TARGET_PID=
for ((i = 0; i < 150; i++)); do
    TARGET_PID=$(steam_pid)
    [ -n "$TARGET_PID" ] && break
    sleep 0.2
done
GAME_PID=
if [ -n "$TARGET_PID" ]; then
    wait_for 30 sh -c "pgrep -f '^Z:.*notepad\.exe' >/dev/null" && GAME_PID=$(notepad_pid)
fi
if [ -z "$TARGET_PID" ] || [ -z "$GAME_PID" ]; then
    fail 2 "the session app did not start steam.exe and notepad.exe (see $EVIDENCE_DIR/item2.log)"
else
    mark_running "$TARGET_PID"
    start_waiter "$TARGET_PID" "$LOG"
    /usr/bin/swift -e 'import AppKit
        guard let app = NSRunningApplication(processIdentifier: '"$TARGET_PID"') else { exit(2) }
        exit(app.terminate() ? 0 : 1)' >/dev/null 2>&1
    quit=$?
    if [ "$quit" -ne 0 ]; then
        fail 2 "steam.exe did not take the Quit request (swift exit $quit; macOS refuses Quit requests from a terminal without Automation permission)"
    elif ! wait_for 10 wait_gone "$TARGET_PID"; then
        fail 2 "steam.exe did not end on the Quit request"
    elif ! wait_for 60 result_written || ! wait_for 20 wait_gone "$GAME_PID" || ! prefix_ended "$TARGET"; then
        fail 2 "steam.exe ended but the run was not recorded or the session did not end (see $LOG)"
    else
        pass 2 "NSRunningApplication.terminate ended steam.exe (Cocoa Quit; SteamGameId set, the session started as an app), and the run was recorded"
    fi
fi
run_timeout 15 env WINEPREFIX=$TARGET "$WINESERVER" -k >/dev/null 2>&1

echo "== 3: the clean-up, with the game and the wineserver left behind"
if ! make_prefix "$OTHER"; then
    fail 3 "wineboot did not finish in $OTHER (see $EVIDENCE_DIR/wineboot.log)"
else
    HOME_DIR=$EVIDENCE_DIR/home3
    RESULTS=$HOME_DIR/results.jsonl
    LOG=$EVIDENCE_DIR/run3.log
    : > "$LOG"
    wine_env "$OTHER" "$WINE" 'c:\windows\system32\ping.exe' -n 300 127.0.0.1 \
        >"$EVIDENCE_DIR/other.log" 2>&1 &
    OTHER_PID=$!
    STARTED=$(date +%s)
    wine_steam "$TARGET" "$WINE" 'c:\windows\system32\steam.exe' "$(winpath "$NOTEPAD")" \
        >"$EVIDENCE_DIR/item3.log" 2>&1 &
    TARGET_PID=$!
    disown "$TARGET_PID" 2>/dev/null || true   # it is ended with a signal below, not waited for
    if wait_for 30 sh -c "pgrep -f '^Z:.*notepad\.exe' >/dev/null"; then
        GAME_PID=$(notepad_pid)
        mark_running "$TARGET_PID"
        start_waiter "$TARGET_PID" "$LOG"
        # steam.exe gone, the game and the wineserver left: the state Steam's Stop leaves when a
        # game does not finish on its way out. SIGTERM ends only steam.exe (Wine exits the process,
        # no session shutdown), as a hang or a kill of steam.exe leaves it.
        kill -TERM "$TARGET_PID" 2>/dev/null
        if ! wait_for 10 wait_gone "$TARGET_PID"; then
            fail 3 "steam.exe did not end"
        elif ! kill -0 "$GAME_PID" 2>/dev/null; then
            fail 3 "notepad.exe ended with steam.exe, so there was nothing left to clean up"
        elif wait_for 60 result_written && wait_for 20 wait_gone "$GAME_PID"; then
            note=$(grep -c '^:: steamplay:' "$LOG" || true)
            if [ "$note" -ne 1 ]; then
                fail 3 "notepad.exe ended but its log has $note \":: steamplay:\" line(s)"
            elif ! prefix_ended "$TARGET"; then
                fail 3 "notepad.exe ended but the wineserver of $TARGET is still there"
            elif ! kill -0 "$OTHER_PID" 2>/dev/null; then
                fail 3 "the other prefix's game did not survive the clean-up of $TARGET"
            elif prefix_running "$OTHER"; then
                pass 3 "with steam.exe gone and notepad.exe left, record's clean-up ended notepad.exe and the target's wineserver (one log line), and the other prefix's game and wineserver run on"
            else
                fail 3 "the other prefix's wineserver went with the clean-up of $TARGET"
            fi
        else
            fail 3 "notepad.exe or the target's wineserver did not end (see $EVIDENCE_DIR/item3.log and $LOG)"
        fi
    else
        fail 3 "steam.exe did not start notepad.exe (see $EVIDENCE_DIR/item3.log)"
    fi
    run_timeout 15 env WINEPREFIX=$OTHER "$WINESERVER" -k >/dev/null 2>&1
fi

echo "logs: $EVIDENCE_DIR (kept: ${KEEP:-no})"
exit $([ "$FAILED" -eq 0 ] && echo 0 || echo 1)
