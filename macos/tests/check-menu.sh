#!/bin/bash
#
# Checks Protium's icon in the menu bar and the menu behind it (macos/app/Protium.swift, "menu"
# and "app-state" in macos/steamplay).
#
#   macos/tests/check-menu.sh [--away]
#
# The app's binary is built from this checkout into a bundle of its own, with this checkout's
# steamplay and a SteamPlay folder of the check's (no Steam, no login item, nothing of the
# player's is read or written). Then:
#   idle, playing, update, not-set-up
#             "Protium --menu-dump" prints the menu for four states as it should read
#   pages     "Protium --page-shot" draws the window's two pages and its two sheets for a
#             state, without a window on screen (the pictures are in the logs' folder, for
#             somebody to look at)
#   default   where Steam is set up and the player never chose, the app turns the icon on
#   icon      started with --menu and the icon turned on, it stays, says it has its icon, and
#             has no window
#   second    a second start with --menu ends at once, and there is still one Protium
#   playing-live, ended-live
#             a game that starts shows in the menu without the app asking, and goes when it ends
#   idle-cost the app wakes up next to never while nothing happens
#   off       with the icon turned off and no window, the app ends
# With --away also:
#   reopen    opening the bundle while it runs brings up its window, in the same process
# Whether the icon is there is the app's own word (NSStatusItem.isVisible, written to the file
# PROTIUM_MENU_LOG names): since macOS 26 the menu bar is drawn by a process of the system's,
# and the window server has no window of the app's for it. Nobody has looked at it here.
# The first part puts one small icon in the menu bar for about half a minute and takes neither
# the front of the screen nor the pointer. --away TAKES THE FRONT OF THE SCREEN: run it only when
# nobody is using the Mac. Logs go to $BUILD_ROOT/evidence/menu. Exit status 1 when one failed.

set -u
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
BUILD_ROOT=${BUILD_ROOT:-$HOME/projects/proton-macos-build}
E=$BUILD_ROOT/evidence/menu
AWAY=0; [ "${1:-}" = --away ] && AWAY=1
FAILED=0
pass() { echo "PASS  $1: $2"; }
fail() { echo "FAIL  $1: $2"; FAILED=1; }
nap() { perl -e 'select(undef, undef, undef, shift)' "$1"; }

rm -rf "$E"; mkdir -p "$E/home" "$E/steam" "$E/tools"
APP=$E/Protium.app
C=$APP/Contents
mkdir -p "$C/MacOS" "$C/Resources" "$C/SharedSupport/python/bin"
swiftc -swift-version 5 -O -target arm64-apple-macos27.0 -framework AppKit -framework UserNotifications \
    -o "$C/MacOS/Protium" "$SCRIPT_DIR/../app/Protium.swift" || exit 2
clang -O1 -Wall -o "$E/list_windows" "$SCRIPT_DIR/list_windows.c" -framework CoreGraphics -framework CoreFoundation || exit 2
ln -s "$(cd "$SCRIPT_DIR/.." && pwd)" "$C/Resources/steamplay"
ln -s /usr/bin/python3 "$C/SharedSupport/python/bin/python3"
cat >"$C/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>Protium</string>
<key>CFBundleIdentifier</key><string>com.redshot.protium.check-menu</string>
<key>CFBundleName</key><string>Protium</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>0.0.0</string>
<key>CFBundleVersion</key><string>0.0.0</string>
</dict></plist>
PLIST
codesign -s - -f "$APP" >/dev/null 2>&1
PROTIUM=$C/MacOS/Protium
export STEAMPLAY_HOME=$E/home STEAM_ROOT=$E/steam STEAMPLAY_TOOLS_DIR=$E/tools STEAMPLAY_FAKE_STEAM=1 \
       STEAMPLAY_NO_SYSTEM_LOG=1 PROTIUM_NO_UPDATE_CHECK=1 PROTIUM_MENU_LOG=$E/menu.log
steamplay() { /usr/bin/python3 -B "$SCRIPT_DIR/../steamplay" "$@"; }

# ---- the menu for a state, as text

dump() {    # name, the state, the menu it should give
    printf '%s' "$2" >"$E/$1.json"
    printf '%s' "$3" >"$E/$1.want"
    "$PROTIUM" --menu-dump "$E/$1.json" >"$E/$1.got" 2>&1
    if cmp -s "$E/$1.want" "$E/$1.got"; then
        pass "$1" "the menu reads as it should ($(wc -l <"$E/$1.got" | tr -d ' ') lines)"
    else
        fail "$1" "the menu differs: diff $E/$1.want $E/$1.got"
        diff "$E/$1.want" "$E/$1.got" | sed 's/^/        /'
    fi
}
GAMES='[{"app": 10, "name": "Zeta", "log": "/logs/10.log", "last": "2026-11-29T10:00:00", "settings": {"overlay": "off", "hud": "off"}},
        {"app": 20, "name": "Alpha", "log": "/logs/20.log", "last": "2026-11-30T09:00:00"},
        {"app": 30, "name": "Never run", "log": "", "last": ""},
        {"app": 40, "name": "Mac game", "runs_as": "mac", "log": "", "last": "2026-11-01T09:00:00"}]'
# each recent game has its own items; one that set its frame rate display keeps it whatever every
# game has, and a Mac version has its page only
dump idle "{\"set_up\": true, \"steam_running\": true, \"hires\": \"auto\", \"hud\": false, \"menu\": true, \"update\": null,
            \"games\": $GAMES, \"running\": []}" \
"(No game is running)
---
Recent games >
    Alpha >
        [x] Steam overlay (Shift+Tab)
        [ ] Show frame rate
        Show its log
        ---
        Settings…
    Zeta >
        [ ] Steam overlay (Shift+Tab)
        [ ] Show frame rate
        Show its log
        ---
        Settings…
    Mac game >
        Settings…
---
[x] Use the screen's full resolution in games
[ ] Show frame rate in games
Save a diagnostics file
---
Open Protium
Quit Protium
"
dump playing "{\"set_up\": true, \"steam_running\": true, \"hires\": \"off\", \"hud\": true, \"menu\": true, \"update\": null,
               \"games\": $GAMES, \"running\": [{\"app\": 10, \"name\": \"Zeta\", \"log\": \"/logs/10.log\"}, {\"app\": 40, \"name\": \"App 40\", \"log\": \"\"}]}" \
"(Playing Zeta)
Show its log
(Playing App 40)
(Show its log)
---
Recent games >
    Alpha >
        [x] Steam overlay (Shift+Tab)
        [x] Show frame rate
        Show its log
        ---
        Settings…
    Zeta >
        [ ] Steam overlay (Shift+Tab)
        [ ] Show frame rate
        Show its log
        ---
        Settings…
    Mac game >
        Settings…
---
[ ] Use the screen's full resolution in games
[x] Show frame rate in games
Save a diagnostics file
---
Open Protium
Quit Protium
"
dump update "{\"set_up\": true, \"steam_running\": false, \"hires\": \"auto\", \"hud\": false, \"menu\": true,
              \"update\": {\"version\": \"9.9.9\", \"page\": \"https://github.com/\", \"download\": true}, \"games\": [], \"running\": []}" \
"(No game is running)
Update to Protium 9.9.9…
---
[x] Use the screen's full resolution in games
[ ] Show frame rate in games
Save a diagnostics file
---
Open Protium
Quit Protium
"
dump not-set-up "{\"set_up\": false, \"steam_running\": true, \"hires\": \"auto\", \"hud\": false, \"menu\": true, \"update\": null, \"games\": [], \"running\": []}" \
"(Steam is running without Protium)
Open Protium to repair it
---
[x] Use the screen's full resolution in games
[ ] Show frame rate in games
Save a diagnostics file
---
Open Protium
Quit Protium
"

# A real interval, a summary, malformed data and a report still being written.
mkdir -p "$E/5283790"
activity="$E/5283790/steamplay-run.log"
report='MESA: info: KosmicKrisp: pipelines made:'
header=':: test: Protium test, app 5283790, on test Mac'
check_report() {
    printf '{"set_up":true,"running":[{"app":%s,"log":"%s"}]}' "$1" "$activity" >"$E/activity.json"
    "$PROTIUM" --menu-dump "$E/activity.json" >"$E/activity.got" || exit 2
    if grep -Fxq "$2" "$E/activity.got"; then pass "$3" "$2"; else fail "$3" "unexpected shader activity"; fi
}
missing='(No recent shader activity report)'
check_report 5283790 "$missing" report-missing
printf '%s\n%s 1 render and 2 compute pipelines in 1 s\n' "$header" "$report" >"$activity"
printf '%s 3 render and 4 compute pipelines in 2 s\n' "$report" >>"$activity"
printf '%s -1 render and 5 compute pipelines in 2 s\n' "$report" >>"$activity"
printf '%s 6 render and 7 compute pipelines in 3 s' "$report" >>"$activity"
check_report 5283790 '(Last shader report · 3 render and 4 compute pipelines)' report-partial
printf '\nMESA: info: KosmicKrisp: pipelines made in all: 99 render and 50 compute pipelines in 3 s\n' >>"$activity"
dd if=/dev/zero bs=1024 count=650 2>/dev/null >>"$activity"
check_report 5283790 '(Last shader report · 6 render and 7 compute pipelines)' report-latest
check_report 10 '(Playing App 10)' report-other
if grep -qi shader "$E/activity.got"; then fail report-other 'leaked to another game'; fi
printf ':: test: Protium test, app 10, on test Mac\n%s 1 render and 2 compute pipelines in 1 s\n' "$report" >"$activity"
check_report 5283790 "$missing" report-rotated

# ---- the window's pages, drawn and not shown

printf '%s' "{\"set_up\": true, \"steam_running\": true, \"hires\": \"auto\", \"hud\": false, \"menu\": true, \"update\": null, \"running\": [{\"app\": 20, \"name\": \"Alpha\", \"log\": \"\"}],
  \"games\": [{\"app\": 10, \"name\": \"Zeta\", \"runs_as\": \"windows\", \"choice\": \"proton\", \"mac_build\": true, \"windows_build\": true, \"env_file\": true,
                \"settings\": {\"overlay\": \"on\", \"hud\": \"off\", \"controller\": \"playstation\", \"extra\": [\"WINEDEBUG=+seh\", \"A=b c\"]},
                \"log\": \"/logs/10.log\", \"outcome\": \"it ran for 20 minutes\", \"last\": \"2026-11-29T10:00:00\"},
               {\"app\": 20, \"name\": \"Alpha\", \"runs_as\": \"mac\", \"choice\": \"auto\", \"mac_build\": true, \"windows_build\": true, \"env_file\": false,
                \"settings\": {}, \"log\": \"\", \"outcome\": \"\", \"last\": \"\"}]}" >"$E/pages.json"
printf '%s' '{"set_up": false, "steam_running": false, "hires": "auto", "hud": false, "menu": null, "update": null, "running": [], "games": []}' >"$E/pages-empty.json"
printf '%s' '[{"path": "/lib/steamapps/compatdata/20", "app": 20, "name": "Gone", "kind": "uninstalled", "bytes": 2290000000, "last": "2026-11-17"},
  {"path": "/lib/steamapps/compatdata/10/pfx.before-20261130-101500", "app": 10, "name": "Zeta", "kind": "before", "bytes": 512000000, "last": "2026-11-30"}]' >"$E/leftovers.json"
ok=1
for shot in "pages.json 10 page-windows-game" "pages.json 20 page-mac-game" "pages.json protium page-protium" "pages-empty.json 0 page-no-games" \
            "pages.json trouble:10 page-troubleshooting" "leftovers.json cleanup page-clean-up"; do
    set -- $shot
    "$PROTIUM" --page-shot "$E/$1" "$E/$3.png" "$2" >"$E/$3.out" 2>&1 || ok=0
    [ "$(stat -f %z "$E/$3.png" 2>/dev/null || echo 0)" -ge 10000 ] || ok=0
done
[ $ok = 1 ] && pass pages "six pictures of the window's pages and sheets were drawn: $E/page-*.png" \
    || fail pages "a page was not drawn: $(ls "$E"/page-*.png 2>/dev/null | wc -l | tr -d ' ') of 6 pictures; see $E/page-*.out"

# ---- the app itself, started as the login item starts it

# the app's windows of 300 points and wider (the icon is none of them, see above)
others() { "$E/list_windows" "$E" | awk -F'\t' -v pid="$1" '$1 == pid { split($2, s, "x"); if (s[1] >= 300) n++ } END { print n + 0 }'; }
has_icon() { [ "$(head -1 "$E/menu.log" 2>/dev/null)" = icon ] && ! grep -qx "no icon" "$E/menu.log"; }
running() { pgrep -f "$PROTIUM --menu" | wc -l | tr -d ' '; }
menu_has() { awk -v RS= 'END { print }' "$E/menu.log" 2>/dev/null | grep -qF -- "$1"; }   # in the menu as last filled

# a Steam that is set up, as "app-state" judges it: both tools and the platform switch; and no
# choice of the player's about the icon
for tool in proton-macos macos-native; do
    mkdir -p "$E/tools/$tool"; printf '#!/bin/sh\n' >"$E/tools/$tool/run"; chmod +x "$E/tools/$tool/run"
    cp "$SCRIPT_DIR/../steamplay-tools/$tool/"{compatibilitytool,toolmanifest}.vdf "$E/tools/$tool/" || exit 2
done
mkdir -p "$E/steam/Steam.AppBundle/Steam/Contents/MacOS"
for f in "$E/steam/steam_dev.cfg" "$E/steam/Steam.AppBundle/Steam/Contents/MacOS/steam_dev.cfg"; do
    echo "@sSteamCmdForcePlatformType linux" >"$f"
done
"$PROTIUM" --menu >"$E/default.out" 2>&1 &
app=$!
n=0; until grep -qx icon "$E/menu.log" 2>/dev/null; do n=$((n + 1)); [ $n -gt 50 ] && break; nap 0.1; done
if kill -0 $app 2>/dev/null && grep -qx icon "$E/menu.log" 2>/dev/null && grep -q '"menu": true' "$E/home/settings.json" 2>/dev/null; then
    pass default "set up and never asked, the app turned its icon on and stays"
else
    fail default "alive: $(kill -0 $app 2>/dev/null && echo yes || echo no), its word: $(head -1 "$E/menu.log" 2>/dev/null), the setting: $(tr -d '\n' <"$E/home/settings.json" 2>/dev/null)"
fi
kill $app 2>/dev/null; wait $app 2>/dev/null
# from here on a Steam that is not set up, which the app leaves alone
rm -rf "$E/tools"/* "$E/steam/steam_dev.cfg" "$E/menu.log"

# Start with a missing shard. Only the app's own recheck should clear the wait.
python3 -IB - "$SCRIPT_DIR/test_appinfo.py" "$STEAM_ROOT" <<'PYTHON' || exit 2
import runpy, sys
from pathlib import Path
root = Path(sys.argv[2])
runpy.run_path(sys.argv[1])["layout"](root).rename(root / "missing")
PYTHON
steamplay menu on >/dev/null
"$PROTIUM" --menu >"$E/app.out" 2>&1 &
app=$!
n=0; until [ -s "$E/menu.log" ]; do n=$((n + 1)); [ $n -gt 50 ] && break; nap 0.1; done
nap 0.5
if kill -0 $app 2>/dev/null && has_icon && [ "$(others $app)" = 0 ]; then
    pass icon "started with --menu it stays, says it has its icon, and has no window"
else
    fail icon "alive: $(kill -0 $app 2>/dev/null && echo yes || echo no), its word: $(head -1 "$E/menu.log" 2>/dev/null), windows: $(others $app)"
fi

if menu_has "Waiting for Steam to update"; then
    cp "$STEAM_ROOT/config/config.vdf" "$E/before"
    mv "$STEAM_ROOT/missing" "$STEAM_ROOT/appcache/appinfo/appinfo_2a.vdf"
    n=0; while menu_has "Waiting for Steam to update" && [ $n -lt 100 ]; do n=$((n + 1)); nap 0.1; done
    if ! menu_has "Waiting for Steam to update" && menu_has "Open Protium to set it up" \
        && cmp -s "$E/before" "$STEAM_ROOT/config/config.vdf" && [ ! -e "$E/home/choices.json" ]; then
        pass cache-retry "the message cleared automatically without running setup or choosing a build"
    else
        fail cache-retry "expected an automatic recheck with settings unchanged"
    fi
else
    fail cache-retry "missing shard did not show a waiting message"
fi

s=$(date +%s)
"$PROTIUM" --menu >"$E/second.out" 2>&1
status=$?
took=$(( $(date +%s) - s ))
[ $status = 0 ] && [ $took -le 2 ] && [ "$(running)" = 1 ] \
    && pass second "a second start ended at once (status 0), and there is one Protium" \
    || fail second "status $status after $took s; $(running) running"

# a game: a process that "record --after" waits for, as steamplay-run.sh has it
: >"$E/game.log"
/bin/sleep 6 &
game=$!
steamplay record --after $game 77 "$(date +%s)" "$E/game.log"
n=0; until menu_has "(Playing App 77)"; do n=$((n + 1)); [ $n -gt 40 ] && break; nap 0.1; done
menu_has "(Playing App 77)" && pass playing-live "the menu named the game $(echo "$n" | awk '{printf "%.1f", $1 / 10}') s after it started" \
    || fail playing-live "the menu never named the game: $E/menu.log"

# while the game runs and nothing changes: how often the app wakes up
set -- $(top -l 2 -s 4 -pid $app -stats cpu,idlew 2>/dev/null | tail -1)
cpu=${1:-?} wakes=${2:-?}
awk -v c="$cpu" -v w="${wakes%+}" 'BEGIN { exit !(c + 0 < 1.0 && w + 0 <= 8) }' \
    && pass idle-cost "in 4 s with a game running: $cpu% of a core, $wakes wake-ups" \
    || fail idle-cost "in 4 s with a game running: $cpu% of a core, $wakes wake-ups"

wait $game 2>/dev/null
n=0; while menu_has "(Playing App 77)"; do n=$((n + 1)); [ $n -gt 40 ] && break; nap 0.1; done
menu_has "(Playing App 77)" && fail ended-live "the menu still names the game after it ended" \
    || pass ended-live "the game went from the menu when its process ended"

if [ $AWAY = 1 ]; then
    open "$APP"
    n=0; until [ "$(others $app)" -ge 1 ]; do n=$((n + 1)); [ $n -gt 50 ] && break; nap 0.1; done
    [ "$(others $app)" -ge 1 ] && [ "$(running)" = 1 ] && [ "$(pgrep -f "$PROTIUM" | wc -l | tr -d ' ')" = 1 ] \
        && pass reopen "opening the bundle brought up the window of the Protium that ran" \
        || fail reopen "windows: $(others $app); processes: $(pgrep -f "$PROTIUM" | tr '\n' ' ')"
    kill $app 2>/dev/null
    wait $app 2>/dev/null
    [ $FAILED = 0 ] && echo "all passed" || echo "FAILED"
    exit $FAILED
fi

# the icon turned off: the next thing the app hears of (here a file in the folder it watches)
steamplay menu off >/dev/null
touch "$E/home/running/nudge"; rm -f "$E/home/running/nudge"
n=0; while kill -0 $app 2>/dev/null; do n=$((n + 1)); [ $n -gt 50 ] && break; nap 0.1; done
kill -0 $app 2>/dev/null && { fail off "the app still runs with its icon turned off and no window"; kill $app; } \
    || pass off "with the icon turned off and no window, the app ended"
wait $app 2>/dev/null

[ $FAILED = 0 ] && echo "all passed" || echo "FAILED"
exit $FAILED
