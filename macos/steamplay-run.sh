#!/bin/bash
#
# Run a Windows game that Mac Steam installed, under the macOS Proton build, the way Steam Play
# runs one through Proton on Linux.
#
#   macos/steamplay-run.sh <app id> [game arguments...]
#
# Steam Play's compatibility tool (macos/steamplay-tools/proton-macos/run) gets here through
# macos/steamplay-launch when the player presses Play; it can also be run by hand. It stands in
# for Valve's "proton" script, which is not ported: it finds the game through Steam's library
# folders and the app's manifest, gives it a prefix in
# <library>/steamapps/compatdata/<app id>/pfx as Proton does, does what the game's install
# scripts ask for, puts Valve's Windows client DLLs where steam_api looks for them, and starts
# the game through Proton's steam.exe, so that lsteamclient connects it to the running Mac
# Steam (login, ownership, stats and playtime). Steam's overlay is on unless PROTIUM_OVERLAY
# turns it off for a game (below).
#
# Environment overrides:
#   WINE_INSTALL    the bundle (default: Protium.app's Contents/SharedSupport/runtime when this
#                   script is the app's copy, else ~/projects/proton-macos-build/install-aarch64)
#                   Set in a game's env.<app id> file (below), it is the Wine that one game
#                   starts with: how a trial build is tried on one game.
#   PROTIUM_PYTHON  the Python that runs macos/steamplay (default: Protium.app's own when this
#                   script is the app's copy, else python3 from PATH)
#   STEAM_ROOT      Mac Steam's data folder (default ~/Library/Application Support/Steam)
#   WIN_STEAM_DLLS  a folder with Valve's Windows steamclient.dll and steamclient64.dll, which
#                   Mac Steam does not ship (Linux Steam has them in legacycompat/); copy them from
#                   the top folder of a Windows Steam install (default ~/Library/Application
#                   Support/SteamPlay/steamclient-windows)
#   GAME_EXE        the executable, relative to the install folder or as a full path, when the
#                   largest .exe in its top folder is not the game (macos/steamplay-launch gives
#                   the one Steam chose)
#   STEAMPLAY_LOG   this run's log: what this script and Wine say (default
#                   <prefix>/../steamplay-run.log; the five runs before keep theirs as
#                   steamplay-run.prev.log, the newest, to steamplay-run.prev5.log)
#   WINEDEBUG       Wine's debug channels (default +loaddll,+msgbox)
#   PROTON_NO_FSYNC 1 to have every wait for, and change to, an event, semaphore or mutex go to
#                   the wineserver again. By default they are kept in shared memory
#                   (WINEFSYNC=1), as Proton does on Linux.
#   WINE_FSYNC_STATS  seconds between lines in the log that say how each process slept and
#                   what it woke; WINE_FSYNC_PARANOID=1 reports a wake-up that did not arrive
#   WINE_PROCESS_STATS  seconds between the "Process:" lines every Wine process of the game writes
#                   to the log, of what its threads did (processor time, time waiting for a core,
#                   memory, wineserver calls, waits, and FEX's counters when FEX keeps them), and
#                   the "Audio:" lines of audio that ran dry (default 30; 0 turns them off)
#   PROTON_DISABLE_HIDRAW  1 (the default here) has every game controller come through SDL with
#                   the layout of an Xbox controller; 0 lets Wine take a PlayStation controller
#                   as itself, for a game that knows it. PROTON_NO_SDL=1 turns SDL off: then
#                   controllers come as macOS reports them, as before Protium 0.4.2.
#   FEX_DISKCACHE   0 to have FEX translate a game's x86 code afresh at every start. By default
#                   (1) it keeps the translated code in the prefix and reads it back the next
#                   time, which shortens starts and loads after the first.
#   FEX_HARDWARE_TSO_OFF  for which calls into native code a thread gives up the processor's
#                   x86 memory ordering: "none" (the default), "syscall", "unix" or "all".
#                   Giving it up costs two kernel traps for each such call; keeping it makes
#                   the native code of that call slower where it mostly writes memory.
#                   macos/tests/cpu-bench.sh measures both. FEX's own default is "all".
#   WINE_USE_EGL    1 to have Wine give the game OpenGL through Mesa's EGL (Zink on KosmicKrisp,
#                   OpenGL 4.6) in place of macOS's own, which stops at 2.1 for a game that
#                   needs the old functions. New, and played in one game: off unless a game's
#                   settings turn it on ("opengl" = "new", a checkbox on the game's page).
#                   Anything else, or not set: macOS's OpenGL.
#   FEX_X87REDUCEDPRECISION  1 to have FEX do the x87 maths of old 32-bit code with the Mac's
#                   64-bit numbers. By default it does them as an Intel processor does, with
#                   80-bit numbers, which the Mac has none of: each sum is then worked out in
#                   software, and a game that does many crawls (The Red Solstice took minutes to
#                   load a level, and seconds with this). Less exact, so a game may draw or
#                   behave differently: for one game, when it is slow.
#   WINE_MAC_RETINA auto, 1 or 0: whether the game is told a HiDPI screen's pixels (see "hires"
#                   in macos/steamplay, which sets it when it is not set)
#   MTL_HUD_ENABLED 1 to have macOS draw its Metal performance HUD over the game: frames per
#                   second and frame times, with lines DXMT adds. "macos/steamplay hud on" sets
#                   it for every game.
#   PROTIUM_OVERLAY whether the game carries Steam's overlay (Shift+Tab). 1 (the default, also
#                   when not set): Wine's Mac driver loads Valve's overlay library, which Steam
#                   passes to this tool, into the programs in the game's folder. "all" loads it
#                   into every program of the session that shows windows (for a game whose
#                   programs are elsewhere). 0 (or anything else): off.
#
# For one game, Protium's window sets these on the game's page ("macos/steamplay game <app id>
# set ...", kept in game-settings.json; its "Extra settings" take any VAR=value line). A file
# written by hand still counts, and is read after those: ~/Library/Application
# Support/SteamPlay/env.<app id> (under STEAMPLAY_HOME when that is set), one VAR=value a line, e.g.
#   WINEDEBUG=+loaddll,+msgbox,+system,+display
# It is read as shell and exported before anything of Wine's starts. Mac Steam does not take
# "VAR=value %command%" in a game's launch options for this tool: it fails to start the game
# with "OS Error 260".
#
# Steam's STEAM_COMPAT_CONFIG is read for nativevulkanloader. When a thread of the game waits a
# minute for a lock, samples of the game's processes are left as steamplay-run.hang.<pid>.txt.

set -Eeuo pipefail

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
# inside Protium.app this script is Contents/Resources/steamplay/steamplay-run.sh, next to the
# app's runtime and Python in Contents/SharedSupport
app_support="$SCRIPT_DIR/../../SharedSupport"
if [ -z "${WINE_INSTALL:-}" ] && [ -x "$app_support/runtime/bin/wine" ]; then
    WINE_INSTALL=$(cd "$app_support/runtime" && pwd)
fi
if [ -z "${PROTIUM_PYTHON:-}" ] && [ -x "$app_support/python/bin/python3" ]; then
    PROTIUM_PYTHON=$(cd "$app_support/python/bin" && pwd)/python3
fi
WINE_INSTALL=${WINE_INSTALL:-$HOME/projects/proton-macos-build/install-aarch64}
PROTIUM_PYTHON=${PROTIUM_PYTHON:-python3}
# the app's Python must not write compiled files into the app, which would break its signature
export PYTHONDONTWRITEBYTECODE=1
STEAM_ROOT=${STEAM_ROOT:-$HOME/Library/Application Support/Steam}
WIN_STEAM_DLLS=${WIN_STEAM_DLLS:-$HOME/Library/Application Support/SteamPlay/steamclient-windows}

die() { echo "steamplay-run.sh: error: $*" >&2; trap - EXIT; exit 1; }
log() { echo ":: $*" >&2; }
# A step that fails before the game starts says which, in the log: set -e would otherwise end
# this script without a word (die says its own)
failed=
trap 'failed="line $LINENO: $BASH_COMMAND"' ERR
trap 'status=$?; [ $status -eq 0 ] || echo "steamplay-run.sh: error: the game was not started: a step failed (status $status${failed:+, $failed})" >&2' EXIT

# Early failures happen before record --after. Emit only a fixed category here.
# Keep the existing detailed error for the offline preflight reader.
preflight_stop() {
    local category=$1
    shift
    log "Protium preflight failed ($category)"
    die "$@"
}

# Showing a prompt never grants permission. Require the exact affirmative answer
# from this dialog. No persisted decision, fallback on errors or unattended retry.
approve_once() {
    local action=$1 message=$2 answer
    [ "$offer_recovery" = 1 ] || return 1
    answer=$(/usr/bin/osascript - "$action" "Steam app $appid. $message" 2>/dev/null <<'APPLESCRIPT'
on run argv
    set actionLabel to item 1 of argv
    set promptResult to display dialog (item 2 of argv) with title "Protium" buttons {"Cancel", actionLabel} default button "Cancel" cancel button "Cancel" giving up after 60
    if gave up of promptResult then return "Cancel"
    return button returned of promptResult
end run
APPLESCRIPT
    ) || return 1
    [ "$answer" = "$action" ]
}

# Snapshot the launcher's opt-in before any per-game exports are evaluated.
readonly offer_recovery=${PROTIUM_PREFLIGHT_RECOVERY:-0}
readonly bundled_runtime="$app_support/runtime"

# Waits for this prefix's wineserver, but no longer than $1 seconds: macOS has no timeout(1), and a
# session Steam's Stop left behind must not hold the next start for good. Returns 0 when the
# server ended in time.
wineserver_wait() {
    local pid killer status=0
    "$WINE_INSTALL/bin/wineserver" -w </dev/null >/dev/null 2>&1 3>&- &
    pid=$!
    ( sleep "$1"; kill -TERM "$pid" 2>/dev/null ) </dev/null >/dev/null 2>&1 3>&- &
    killer=$!
    wait "$pid" 2>/dev/null || status=$?
    kill "$killer" 2>/dev/null || true
    wait "$killer" 2>/dev/null || true
    return "$status"
}

# This run's log, in the game's compatibility data folder, which Steam names: the five runs before
# keep theirs, the newest as .prev.log and the oldest as .prev5.log (the next start is often how a
# crash gets looked at, and telling whether a change made a game run better takes more than one
# run to compare with). It is made before anything here can fail, and from then on what this
# script says goes into it too: Steam starts the script with its output going nowhere, so an
# error before the game started was lost, a game that "crashed at once" left no log, or the run
# before's under this run's name. Started from a terminal, the script still talks to it.
logfile=
start_log() {
    logfile=${STEAMPLAY_LOG:-$1/steamplay-run.log}
    mkdir -p "$(dirname "$logfile")"
    prev_base=${logfile%.log}
    for i in 4 3 2; do
        if [ -f "$prev_base.prev$i.log" ]; then mv -f "$prev_base.prev$i.log" "$prev_base.prev$((i + 1)).log"; fi
    done
    if [ -f "$prev_base.prev.log" ]; then mv -f "$prev_base.prev.log" "$prev_base.prev2.log"; fi
    if [ -f "$logfile" ]; then mv -f "$logfile" "$prev_base.prev.log"; fi
    # The watcher and the record below know this session's log by its file, not by its name: when
    # the game is started again before this session has quite ended (the Rockstar launcher takes a
    # minute and more to close after its game), that start moves this log aside, and by name they
    # would read the new one. Wine's output goes on at the end of this same file.
    : >"$logfile"
    log_inode=$(stat -f %i "$logfile")
    # held open on descriptor 3, so that wineboot and Wine write to this run's log even when a
    # second start has moved it aside meanwhile (a first start's install steps can take minutes)
    exec 3>>"$logfile"
    if [ ! -t 2 ]; then exec >&3 2>&3; fi
    # which Protium, and on which Mac: what a report of a game that does not start needs first
    local version memory
    version=$(cat "$SCRIPT_DIR/VERSION" 2>/dev/null) || version="$(cat "$SCRIPT_DIR/app/VERSION" 2>/dev/null || echo '?') from a checkout"
    memory=$(sysctl -n hw.memsize 2>/dev/null) || memory=0
    [[ $memory =~ ^[0-9]+$ ]] || memory=0
    log "$(date '+%Y-%m-%d %H:%M:%S'): Protium $version, app $appid, on $(sysctl -n machdep.cpu.brand_string 2>/dev/null || echo '?')" \
        "($(sysctl -n hw.model 2>/dev/null || echo '?'), $((memory >> 30)) GB), macOS $(sw_vers -productVersion 2>/dev/null || echo '?')" \
        "($(sw_vers -buildVersion 2>/dev/null || echo '?'))"
}

[ $# -ge 1 ] || die "usage: steamplay-run.sh <app id> [game arguments...]"
appid=$1; shift
[[ $appid =~ ^[0-9]+$ ]] || die "'$appid' is not an app id"
# Steam names the folder before anything else is known; by hand, it is found with the game below
if [ -n "${STEAM_COMPAT_DATA_PATH:-}${STEAMPLAY_LOG:-}" ]; then
    start_log "${STEAM_COMPAT_DATA_PATH:-}"
fi
CLIENT_DIR="$STEAM_ROOT/Steam.AppBundle/Steam/Contents/MacOS"
[ -f "$CLIENT_DIR/steamclient.dylib" ] || preflight_stop Steam "no steamclient.dylib in $CLIENT_DIR"
if ! pgrep -f steam_osx >/dev/null; then
    log "Protium preflight detected unavailable Steam"
    approve_once "Check Steam Once" "Steam is unavailable. Start Steam and sign in yourself, then check again to continue this launch. Protium will not open or close Steam." &&
        pgrep -f steam_osx >/dev/null ||
        preflight_stop Steam "Mac Steam is not running; start it and sign in first"
fi

# The library that holds the app: the one whose steamapps has its manifest
library=
while IFS= read -r path; do
    [ -f "$path/steamapps/appmanifest_$appid.acf" ] && { library=$path; break; }
done < <(sed -n 's/^[[:space:]]*"path"[[:space:]]*"\(.*\)"[[:space:]]*$/\1/p' "$STEAM_ROOT/steamapps/libraryfolders.vdf")
[ -n "$library" ] || preflight_stop Steam "app $appid is not installed in any Steam library"
manifest="$library/steamapps/appmanifest_$appid.acf"
installdir=$(sed -n 's/^[[:space:]]*"installdir"[[:space:]]*"\(.*\)"[[:space:]]*$/\1/p' "$manifest")
[ -n "$installdir" ] || preflight_stop Steam "no install folder named in ${manifest##*/}"
game_dir="$library/steamapps/common/$installdir"
[ -d "$game_dir" ] || preflight_stop Steam "no install folder $game_dir"

# A game Steam starts through another store's app gets an address instead of a program, e.g.
# "link2ea://launchgame/1237970?platform=steam&theme=tf2" for an EA game (issue 1, Titanfall 2).
# Proton's steam.exe opens it the way Windows would, and waits for the EA app to be there.
url=
if [[ ${GAME_EXE:-} =~ ^[A-Za-z][A-Za-z0-9+.-]*:// ]]; then
    url=$GAME_EXE
    exe=$game_dir/
elif [ -n "${GAME_EXE:-}" ]; then
    case $GAME_EXE in /*) exe=$GAME_EXE ;; *) exe="$game_dir/$GAME_EXE" ;; esac
else
    exe=$(find "$game_dir" -maxdepth 1 -iname '*.exe' ! -iname 'UnityCrashHandler*' ! -iname '*setup*' \
          ! -iname 'unins*' -exec stat -f '%z %N' {} + | sort -rn | head -1 | cut -d' ' -f2-)
fi
if [ -z "$url" ] && [ ! -f "$exe" ]; then
    if [ -n "${GAME_EXE:-}" ]; then preflight_stop Steam "the game's executable is missing: $exe"; fi
    preflight_stop Steam "no game executable in $game_dir (set GAME_EXE)"
fi

# Steam Play names the game's compatibility data folder itself; it is the same one
compat=${STEAM_COMPAT_DATA_PATH:-"$library/steamapps/compatdata/$appid"}
prefix="$compat/pfx"
[ -n "$logfile" ] || start_log "$compat"
# A missing runtime must leave a fresh launch eligible for an approved retry.
mkdir -p "$compat"
if [ "$offer_recovery" = 1 ]; then
    readonly prefix
fi
export WINEPREFIX="$prefix"
export STEAM_COMPAT_DATA_PATH="$compat"
export STEAM_COMPAT_CLIENT_INSTALL_PATH="$CLIENT_DIR"
export STEAM_COMPAT_INSTALL_PATH="$game_dir"
export STEAM_COMPAT_LIBRARY_PATHS="$library/steamapps"
export SteamAppId=$appid SteamGameId=$appid SteamOverlayGameId=$appid
# What the player chose for this game in Protium's window ("macos/steamplay game"), as lines of
# "export NAME=value", and with them whether a game is told a HiDPI screen's pixels or its points
# ("macos/steamplay hires"). Wine's Mac driver reads that in every process, and all that run in a
# prefix have to get the same answer: so it is one setting for every game, set here before
# anything of Wine's starts.
game_set_text=
game_env_mode=--env
# Recovery must not consume a pending one-shot logging preference.
if [ "$offer_recovery" = 1 ]; then game_env_mode=--peek-env; fi
if game_exports=$("$PROTIUM_PYTHON" "$SCRIPT_DIR/steamplay" game "$appid" "$game_env_mode" 2>/dev/null); then
    eval "$game_exports"
    # for the record of the run: the game's own settings, without the one every game has
    game_set_text=$(printf '%s\n' "$game_exports" | sed -e '/^export WINE_MAC_RETINA=/d' -e 's/^export //')
else
    preflight_stop Settings "could not read game settings safely"
fi
export WINE_MAC_RETINA="${WINE_MAC_RETINA:-auto}"
# macOS's Metal performance HUD, for every game while "macos/steamplay hud on" has left its file
# (a game that was told otherwise has MTL_HUD_ENABLED=0 by now, which is taken out below)
if [ -z "${MTL_HUD_ENABLED:-}" ] && [ -e "${STEAMPLAY_HOME:-$HOME/Library/Application Support/SteamPlay}/hud" ]; then
    export MTL_HUD_ENABLED=1
fi
# One game's own settings, from env.<app id> next to that file (see the head of this file)
game_env="${STEAMPLAY_HOME:-$HOME/Library/Application Support/SteamPlay}/env.$appid"
# its text goes with the record of the run (not exported, so the game never sees it): telling
# whether a change made a game run better needs to know what the run started with
game_env_text=$game_set_text
if [ -f "$game_env" ]; then
    game_env_text="${game_set_text:+$game_set_text
}$(cat "$game_env")"
    wine_before=$WINE_INSTALL
    set -a
    # shellcheck source=/dev/null
    . "$game_env"
    set +a
    # the file may name another Wine for this game (a trial build): everything of Wine's starts
    # after this, so it is the one that runs
    if [ "$WINE_INSTALL" != "$wine_before" ]; then
        log "this game's Wine is $WINE_INSTALL, as $game_env says (not $wine_before)"
    fi
fi
# Either settings source can select another Wine. Use that same Wine for the support MSI
# and the .NET default. An explicit DLL override (even an empty one) still wins.
bundled_wine_id() {
    # bundle-wine.sh ships a relative link into wine.app. Reject redirects.
    local target=lib/wine/aarch64-unix/wine.app/Contents/MacOS/wine root identity digest
    [[ "$SCRIPT_DIR" == *.app/Contents/Resources/steamplay ]] || return 1
    root=$(cd -P "$bundled_runtime" && pwd -P) || return 1
    [ "$root" = "${SCRIPT_DIR%/Resources/steamplay}/SharedSupport/runtime" ] &&
        [ ! -L "$root/bin" ] && [ "$(readlink "$root/bin/wine")" = "../$target" ] &&
        [ "$(cd -P "$root/${target%/*}" && pwd -P)" = "$root/${target%/*}" ] &&
        [ ! -L "$root/$target" ] && [ -f "$root/$target" ] && [ -x "$root/$target" ] &&
        identity=$(stat -f '%d:%i' "$root/$target") &&
        digest=$(/usr/bin/shasum -a 256 < "$root/$target") &&
        [ -n "$identity" ] && [ -n "$digest" ] &&
        printf '%s %s\n' "$identity" "$digest"
}

if [ ! -x "$WINE_INSTALL/bin/wine" ] || [ ! -f "$WINE_INSTALL/bin/wine" ]; then
    log "Protium preflight detected missing Wine"
    # Never migrate an existing prefix, even an empty directory or dangling link.
    # Fail closed if another launcher wins the race while the dialog is open.
    if [ "$offer_recovery" = 1 ] && [ "$WINEPREFIX" = "$prefix" ] && [ ! -e "$prefix" ] && [ ! -L "$prefix" ] &&
        wine_id=$(bundled_wine_id) && [ -n "$wine_id" ] &&
        approve_once "Use Bundled Wine Once" "The configured Wine is unavailable. Use Protium's bundled Wine for this launch only? A normal first launch creates a Windows prefix and may install game components. Your saved Wine selection will not change."; then
        [ ! -x "$WINE_INSTALL/bin/wine" ] && [ "$(bundled_wine_id)" = "$wine_id" ] &&
            mkdir "$prefix" ||
            preflight_stop Wine "the runtime or prefix changed during approval; retry the launch"
        WINE_INSTALL=$(cd "$bundled_runtime" && pwd)
        log "Protium preflight using bundled Wine for this launch only"
    else
        preflight_stop Wine "no Wine in $WINE_INSTALL"
    fi
else
    mkdir -p "$prefix"
fi
mono_support="$WINE_INSTALL/share/wine/mono/wine-mono/support/winemono-support.msi"
if [ -f "$mono_support" ]; then
    export WINEDLLOVERRIDES="${WINEDLLOVERRIDES-mshtml=}"
else
    export WINEDLLOVERRIDES="${WINEDLLOVERRIDES-mscoree,mshtml=}"
fi
# GLib in lib/external would load GIO modules from Homebrew's folder, which on a player's Mac
# holds modules for whatever GLib Homebrew has; it gets a folder of the bundle's own instead
export GIO_MODULE_DIR=${GIO_MODULE_DIR:-$WINE_INSTALL/lib/external/gio/modules}
# "off" for one game while the HUD is on for every game: the variable is not passed on at all
if [ "${MTL_HUD_ENABLED:-}" = 0 ]; then
    unset MTL_HUD_ENABLED
fi
# Steam's overlay. Steam injects its overlay library into a native game as the game starts, and
# passes the same list to a compatibility tool in STEAM_DYLD_INSERT_LIBRARIES. Nothing can be
# injected into Wine's signed loader, so Wine's Mac driver loads the library itself (see
# wine/dlls/winemac.drv/cocoa_main.m), into the programs in the game's folder: a launcher, an
# installer or Wine's own programs would only carry it to no end. Told to on the line that starts
# the game, so that nothing this script runs before it has the library.
overlay_library() {    # the overlay library in the list Steam passed, when the file is there
    local list=${STEAM_DYLD_INSERT_LIBRARIES:-} entry
    while [ -n "$list" ]; do
        entry=${list%%:*}    # the paths have spaces: only ":" divides them
        if [ "$entry" = "$list" ]; then list=; else list=${list#*:}; fi
        if [ "${entry##*/}" = gameoverlayrenderer.dylib ] && [ -f "$entry" ]; then
            printf '%s\n' "$entry"
            return 0
        fi
    done
    return 1
}
unset WINE_STEAM_OVERLAY WINE_STEAM_OVERLAY_DIR
overlay_lib=
PROTIUM_OVERLAY=${PROTIUM_OVERLAY:-1}
case $PROTIUM_OVERLAY in
    1|all) overlay_lib=$(overlay_library) || true ;;     # none when Steam passed no library
esac
# fsync: the wineserver decides as it starts and the game's processes follow it, so this is set
# before anything of Wine's runs here. A server that an earlier run left in the prefix keeps
# what it started with.
if [ "${PROTON_NO_FSYNC:-0}" = 1 ]; then
    export WINEFSYNC=0
else
    export WINEFSYNC="${WINEFSYNC:-1}"
fi
# Game controllers come through SDL, which gives every one of them the layout of an Xbox
# controller, the only one most games know. Wine would take a PlayStation controller as itself
# instead (raw HID), for the few games that know it: on Linux Steam Input stands in for the
# others then, and there is none here. PROTON_DISABLE_HIDRAW=0 in a game's env file gives that
# game the controller as itself, PROTON_NO_SDL=1 turns SDL off for it.
export PROTON_DISABLE_HIDRAW="${PROTON_DISABLE_HIDRAW:-1}"
# FEX's cache of translated code. FEX deletes the caches of other FEX versions as it starts; a
# game's 32-bit and 64-bit processes share one (since FEX 2611.1), so neither deletes the other's.
export FEX_DISKCACHE="${FEX_DISKCACHE:-1}"
# A game keeps the processor's x86 memory ordering in native code too, unless it says otherwise.
# Giving it up and taking it back is two kernel traps (about 190 ns) at every call into Wine's
# native side or the graphics driver: a quarter of The Last of Us Part II's processor time, a
# third of The Red Solstice's main thread (an old OpenGL game calls out for every vertex). Kept,
# native code is slower only where it mostly writes memory (macos/tests/cpu-bench.sh).
export FEX_HARDWARE_TSO_OFF="${FEX_HARDWARE_TSO_OFF:-none}"
unset VK_DRIVER_FILES VK_ICD_FILENAMES VK_ADD_DRIVER_FILES PROTON_DISABLE_LSTEAMCLIENT

# Steam starts a game with "waitforexitandrun", after the run before it: when Steam's Stop ended
# that run's steam.exe first, its game or wineserver may still be in the prefix. This start waits
# a little for them to go before it touches the prefix (macOS has no timeout(1), so a session that
# hangs on its way out does not hold the start for good).
if [ "${STEAMPLAY_WAIT_FOR_EXIT:-}" = 1 ] && [ -x "$WINE_INSTALL/bin/wineserver" ]; then
    wineserver_wait 15 || log "the previous session in $prefix has not ended after 15 s; starting anyway"
fi

if [ ! -f "$prefix/system.reg" ]; then
    log "creating the prefix in $prefix"
    "$WINE_INSTALL/bin/wine" wineboot -u >&3 2>&3 3>&- || preflight_stop Wine "wineboot failed in $prefix (what it said is above)"
fi
# Wine Mono's support package (the .NET Framework's registry entries and stand-in files) goes
# into each prefix once, and again when the runtime brings a different one: a prefix made with
# .NET off never got it, and without it .NET code finds no runtime ("error reading registry key
# for installroot"), e.g. the EA app's installer (issue 1).
if [ -f "$mono_support" ] && [[ $WINEDLLOVERRIDES != *mscoree* ]]; then
    mono_stamp=$(cksum <"$mono_support")
    if [ "$(cat "$prefix/steamplay-wine-mono.txt" 2>/dev/null)" != "$mono_stamp" ]; then
        log "installing Wine Mono's support package in the prefix"
        if WINEDEBUG=-all "$WINE_INSTALL/bin/wine" msiexec /i "Z:${mono_support//\//\\}" /qn >&3 2>&3 3>&-; then
            printf '%s\n' "$mono_stamp" >"$prefix/steamplay-wine-mono.txt"
        else
            log "Wine Mono's support package did not install: .NET games and installers may fail"
        fi
    fi
fi
# Proton's wine.inf registers its fonts by file name (arial.ttf, tahoma.ttf, ...), and Proton's
# script links the files into the prefix's Fonts folder. DirectWrite lists what it finds there
# and nothing else: with the folder empty it had no Tahoma, and the browser of the Rockstar Games
# Launcher asked for one in circles until its stack was gone. Wine's own fonts go in as Proton
# puts them; where Proton has fonts of its own making under Microsoft's names, the Mac's own
# copies of Microsoft's fonts stand in. Ume, Source Han and Noto supply Japanese, Simplified Chinese,
# Korean and Indic families unless the selected Wine installation already supplies them.
fonts_dir="$prefix/drive_c/windows/Fonts"
mkdir -p "$fonts_dir"
link_font() {
    local source=$1 target=$fonts_dir/$2 old
    [ -f "$source" ] || return 0
    if [ -L "$target" ]; then
        old=$(readlink "$target")
        [ "$old" != "$source" ] || return 0
        # Refresh launcher links after moving the app or switching Wine installations.
        case "$old" in
            */share/wine/fonts/"$2") ;;
            */Contents/Resources/steamplay/fonts/"$2"|*/share/fonts/"$2")
                case "$2" in
                    msgothic.ttc|simsun.ttc|msyh.ttf|malgun.ttf|nirmala.ttf) ;;
                    *) return 0 ;;
                esac
                # A player's private font directory can also end in share/fonts.
                case "$old" in
                    */share/fonts/*)
                        # Keep repairing legacy Japanese links after a Wine install moves.
                        if [ "$2" != msgothic.ttc ] || [ -e "$target" ]; then
                            [ -x "${old%/share/fonts/*}/bin/wine" ] || return 0
                        fi ;;
                esac ;;
            /System/Library/Fonts/Supplemental/*)
                # The launcher never maps these families to macOS fonts.
                case "$2" in
                    simsun.ttc|msyh.ttf|malgun.ttf|nirmala.ttf) return 0 ;;
                esac ;;
            *) return 0 ;;
        esac
    elif [ -e "$target" ]; then
        return 0  # A game or the player installed a real font in this prefix.
    fi
    ln -sfn "$source" "$target"
}
for font in "$WINE_INSTALL"/share/wine/fonts/*.tt[fc]; do
    link_font "$font" "${font##*/}"
done
for font in msgothic.ttc simsun.ttc msyh.ttf malgun.ttf nirmala.ttf; do
    [ ! -f "$WINE_INSTALL/share/wine/fonts/$font" ] || continue
    if [ -f "$WINE_INSTALL/share/fonts/$font" ]; then
        link_font "$WINE_INSTALL/share/fonts/$font" "$font"
    else
        link_font "$SCRIPT_DIR/fonts/$font" "$font"
    fi
done
while IFS='|' read -r font mac_font; do
    link_font "/System/Library/Fonts/Supplemental/$mac_font" "$font"
done <<'FONTS'
arial.ttf|Arial.ttf
arialbd.ttf|Arial Bold.ttf
cour.ttf|Courier New.ttf
courbd.ttf|Courier New Bold.ttf
micross.ttf|Microsoft Sans Serif.ttf
tahoma.ttf|Tahoma.ttf
tahomabd.ttf|Tahoma Bold.ttf
times.ttf|Times New Roman.ttf
wingdings.ttf|Wingdings.ttf
FONTS
# What the game's install scripts ask for, once per prefix: Steam for Windows and for Linux run
# them before a game's first start, Mac Steam does not (see "installscript" in macos/steamplay).
# Red Dead Redemption 2's installs the Vulkan runtime that the option below is about.
STEAMPLAY_WINE="$WINE_INSTALL/bin/wine" WINEDEBUG=-all "$PROTIUM_PYTHON" "$SCRIPT_DIR/steamplay" installscript "$appid" \
    || log "app $appid: an install step failed. To retry manually, choose 'Install its Windows components again' in Protium."
# Steam's own compatibility options for the game, which Proton's script takes the same way.
# nativevulkanloader: the game is to load Khronos's vulkan-1.dll, which its own installer puts
# into the prefix (Red Dead Redemption 2; wine.inf says the same for RDR2.exe): only that loader
# takes the layer Rockstar's overlay comes in, and without the overlay the game never finished
# loading a story. Where a prefix has only Wine's loader all the same, that one has to do.
case ",${STEAM_COMPAT_CONFIG:-}," in
    *,nativevulkanloader,*)
        vulkan_dll="$prefix/drive_c/windows/system32/vulkan-1.dll"
        if [ -f "$vulkan_dll" ] && ! head -c 128 "$vulkan_dll" | grep -a -e 'Wine builtin DLL' -e 'Wine placeholder DLL' >/dev/null; then
            WINEDLLOVERRIDES="$WINEDLLOVERRIDES;vulkan-1=n"
        else
            WINEDLLOVERRIDES="$WINEDLLOVERRIDES;vulkan-1=b"
        fi ;;
esac
# steam_api loads Valve's Windows client DLLs from Steam's folder in the prefix, and ntdll
# points their exports at lsteamclient
steam_in_pfx="$prefix/drive_c/Program Files (x86)/Steam"
mkdir -p "$steam_in_pfx"
for dll in steamclient.dll steamclient64.dll; do
    [ -f "$steam_in_pfx/$dll" ] && continue
    [ -f "$WIN_STEAM_DLLS/$dll" ] || preflight_stop Dependencies "no $dll in $WIN_STEAM_DLLS: copy Valve's Windows steamclient.dll and" \
        "steamclient64.dll there from the top folder of a Windows Steam install, or set WIN_STEAM_DLLS"
    cp "$WIN_STEAM_DLLS/$dll" "$steam_in_pfx/$dll"
done
# and Valve's overlay DLLs, which steam_api loads from there as well. The overlay itself does not
# draw (ntdll points these at lsteamclient too), but a game may look for the module: Call of Duty:
# Modern Warfare Remastered ends itself, without a word, when it is not in the process
for dll in GameOverlayRenderer.dll GameOverlayRenderer64.dll; do
    [ -f "$steam_in_pfx/$dll" ] && continue
    if [ -f "$WIN_STEAM_DLLS/$dll" ]; then
        cp "$WIN_STEAM_DLLS/$dll" "$steam_in_pfx/$dll"
    else
        echo "steamplay-run: no $dll in $WIN_STEAM_DLLS (\"steamplay steamclient --again\" fetches it); some games need it" >&2
    fi
done

# where each module is loaded, so that the PE addresses of a crash can be given their DLLs, and
# what a message box says, which is often all a game tells of what it could not do
export WINEDEBUG="${WINEDEBUG:-+loaddll,+msgbox}"
# and where ntdll leaves the stack of a thread that ran out of it (wine-stack.<pid>.<tid>.bin)
export WINE_STACK_DUMP_DIR="${WINE_STACK_DUMP_DIR:-$compat}"
# every half minute, what each of the game's processes did, for the record of the run beside the
# frame lines: about 0.1 ms of processor time a line, and some 10 ns a wineserver call or wait
export WINE_PROCESS_STATS="${WINE_PROCESS_STATS:-30}"
log "app $appid: ${url:-$exe}$([ $# -eq 0 ] || printf ' %q' "$@") (log: $logfile)"
# A game that hangs says nothing of where. Wine does say when a thread has waited a minute for a
# lock that another one holds: at that, where every thread of the game's processes is gets
# saved next to the log (macOS's sample), once per run. The watcher goes when this process,
# which becomes Wine's, does. It reads only what the log gained since its last look, from the
# 64 KB block that holds the last 4 KB it saw, for a line written in two parts: a game's log can
# grow to tens of MB, and reading all of it every two seconds came to 38 GB in an hour of Red
# Dead Redemption 2. dd, because macOS's tail -c +N takes 20 times longer for the same bytes;
# not a pipe, because with pipefail dd's broken pipe when grep finds the line would count as no
# match.
hang=${logfile%.log}.hang
rm -f "$hang".*.txt
(
    game_dir_win="Z:${game_dir//\//\\}\\"
    # this session's log, wherever a later start of the game has moved it
    own_log() {
        local f
        for f in "$logfile" "$prev_base".prev*.log; do
            [ "$(stat -f %i "$f" 2>/dev/null)" = "$log_inode" ] && { echo "$f"; return 0; }
        done
        return 1
    }
    # from here on: a "wait timed out" of wineboot or an install step above is not the game's
    seen=$(stat -f %z "$logfile" 2>/dev/null) || seen=0
    while sleep 2 && kill -0 $$ 2>/dev/null; do
        log_now=$(own_log) || continue
        size=$(stat -f %z "$log_now" 2>/dev/null) || continue
        [ "$size" -ge "$seen" ] || seen=0
        from=$((seen > 4096 ? (seen - 4096) / 65536 : 0))
        seen=$size
        grep -qa 'RtlpWaitForCriticalSection.*wait timed out' < <(dd if="$log_now" bs=65536 skip=$from 2>/dev/null) || continue
        for pid in $(ps -axo pid=,command= | grep -F -- "$game_dir_win" | grep -v ' grep ' | awk '{print $1}'); do
            /usr/bin/sample "$pid" 3 -file "$hang.$pid.txt" &
        done
        wait
        exit 0
    done
) </dev/null >/dev/null 2>&1 &
# When the session has ended, how long it ran and how it ended goes into SteamPlay's results,
# which "macos/steamplay discover" judges games by. "record --after" waits for this process, which
# becomes Wine's, from a process of its own, out of the game's process group: Steam ends that
# group when it ends a game (Stop, or Steam quitting) and when it tidies up after one, and a
# waiter in it went with it, so that such a run had no record.
started=$(date +%s)
# One notice when a newer Protium is out, once per version; the game does not wait for it
("$PROTIUM_PYTHON" "$SCRIPT_DIR/steamplay" version --notify) </dev/null >/dev/null 2>&1 &
STEAMPLAY_GAME_ENV=$game_env_text STEAMPLAY_LOG_INODE=$log_inode STEAMPLAY_WINE_INSTALL=$WINE_INSTALL \
    "$PROTIUM_PYTHON" "$SCRIPT_DIR/steamplay" \
    record --after $$ "$appid" "$started" "$logfile" </dev/null >/dev/null 2>&1 &
if [ -n "$url" ]; then cd "$game_dir"; else cd "$(dirname "$exe")"; fi
# steam.exe starts the game by its full Windows path (Wine's Z: drive is the host's /). It is
# named by its own full path too, as Proton does: by its bare name Wine has start.exe look for
# it and wait for it, and steam.exe, which ends when no other program is left, waits for
# start.exe in turn. Nothing of the session then ever ends, and Steam goes on showing the game
# as running after it was quit.
if [ -n "$overlay_lib" ]; then
    export WINE_STEAM_OVERLAY=$overlay_lib
    if [ "$PROTIUM_OVERLAY" = all ]; then
        log "Steam's overlay library goes into every program of the session that shows windows (PROTIUM_OVERLAY=all)"
    else
        export WINE_STEAM_OVERLAY_DIR="Z:${game_dir//\//\\}\\"
        log "Steam's overlay library goes into the programs in $WINE_STEAM_OVERLAY_DIR (PROTIUM_OVERLAY=1)"
    fi
    # The Steam overlay reads the name of the Metal layer's colour space. A display
    # profile without one can crash it on the first Direct3D 9 frame (MudRunner, #23).
    # Use mtld3d's named sRGB space unless the game already specified one.
    if ! [[ ";${MTLD3D_CONFIG:-}" =~ \;[[:space:]]*color\.space[[:space:]]*= ]]; then
        export MTLD3D_CONFIG="color.space=accurate${MTLD3D_CONFIG:+;$MTLD3D_CONFIG}"
    fi
fi
if [ -n "$url" ]; then set -- "$url" "$@"; else set -- "Z:${exe//\//\\}" "$@"; fi
exec "$WINE_INSTALL/bin/wine" 'c:\windows\system32\steam.exe' "$@" >&3 2>&3 3>&- </dev/null
