#!/bin/bash
#
# Wave 5 acceptance check for the native arm64 macOS Wine build: what games need beyond a picture.
# TLS, asymmetric keys, video, the cursor, fullscreen, Direct3D 9, OpenGL, controllers, resizing,
# and Steam through Proton's bridge to Mac Steam.
#
#   macos/tests/check-wave5.sh
#
# Items (pass/fail):
#   1  TLS: https_test.exe, for x86_64 and i386, fetches https://store.steampowered.com/ through
#      WinHTTP and gets status 200 (schannel on GnuTLS, which the bundle carries)
#   2  asymmetric keys: bcrypt_test.exe, x86_64 and i386, signs and verifies with RSA and agrees
#      on one secret between two ECDH P-256 keys (GnuTLS and libgcrypt)
#   3  video: mf_video_test.exe, x86_64 and i386, decodes one second of H.264/AAC in MP4 and of
#      VP9/Opus in WebM through Media Foundation (winedmo and winegstreamer on the bundle's
#      GStreamer and FFmpeg): all 30 video frames, the first one's centre within 6 of #3366cc in
#      each channel, and audio. Then the same with a Direct3D 11 device given to the reader, as
#      Unity's video player gives one: all 30 frames again, each as a Direct3D 11 texture (DXMT
#      has no NV12 textures, so the H.264 decoder's own samples are in system memory there)
#   4  cursor clip: cursor_clip_test.exe clips the cursor to a point and releases it 2000 times
#      and finds it where it should be every time. It shows two windows and moves the pointer.
#   5  fullscreen: fullscreen_test.exe switches a Direct3D 11 swap chain to fullscreen and back
#      three times with the client area right each time. It covers the screen for some seconds.
#   6  Direct3D 9: d3d9_test.exe, x86_64 and i386, draws offscreen on mtld3d ("Apple" adapter)
#      and reads its colour back. No window is shown.
#   7  OpenGL: opengl_test.exe, x86_64 and i386, draws into a framebuffer object on macOS's
#      OpenGL and reads its colour back. No window is shown.
#   8  controllers: controller_test.exe finds a controller through XInput or DirectInput. Without
#      one connected this is a TODO, not a fail.
#   9  resize: d3d11_resize_test.exe, with buffers of a fixed size and with ResizeBuffers, and
#      d3d12_window_test.exe resizable, are resized from outside to 1100x700 while they present,
#      and report the larger client area. That the picture fills it (winemac.drv's update of
#      DXMT's client surfaces) is for someone looking: with SCREENSHOTS=1 each window is
#      captured to the evidence folder. This item resizes windows through System Events.
#  10  Steam: with Mac Steam running and signed in, steam_api_test.exe initialises the Steam API
#      through a game's own steam_api64.dll (STEAM_API_DLL, for app STEAM_APP_ID) and is told it
#      is logged on and owns the app; without Mac Steam this is a TODO.
#  11  guards: the Wine changes since WINE_WAVE_BASE are in WAVE_FILES and vanish with __APPLE__
#      undefined, and so do the superproject's outside macos/ (two lsteamclient files)
#  12  regression: check-wave4.sh has no FAIL
#  13  adapter id: adapter_id_test.exe, x86_64 and i386, finds a display device
#      (EnumDisplayDevicesW) with the PCI id of its DXGI adapter, as a game does that reads the
#      graphics driver's version (The Last of Us Part II, which otherwise reports no GPU)
#  14  thread context: thread_context_test.exe, x86_64 and i386: GetThreadContext() and
#      SetThreadContext() with a null or unmapped context fail with ERROR_NOACCESS and raise no
#      exception in the caller (Call of Duty: WWII asks with a null one as it starts)
#  15  synchronisation: sync_test.exe, x86_64 and i386, passes all of its groups with the
#      wineserver's own waits and with fsync (WINEFSYNC=1), which keeps events, semaphores and
#      mutexes in shared memory; its ten thousand threads also check that a thread which
#      starts while another ends gets to its first instruction under FEX, and its last group
#      that a process whose threads are ending gets to exit
#  16  session end: session_end_test.exe, started by its full path as steamplay-run.sh starts
#      steam.exe, gets the wineserver's shutdown event when its child ("the game") has ended;
#      Steam shows a game as running for as long as that session lasts
#  17  memory queries: vprot_run_test.exe, x86_64 and aarch64, commits, decommits, protects and
#      releases pieces of 8 GB reservations and gets from VirtualQuery() what its own model says
#      every time, and one commit in a 16 GB reservation takes under 50 microseconds (an x86
#      emulator queries the region before each commit, and Wine read the protection bytes of
#      all of it: 700 microseconds there, which made Call of Duty: WWII's level load crawl)
#  18  thread information: thread_info_test.exe, x86_64 and i386: a thread's priority, exit
#      code and id are right the moment they change (set by itself or by another thread, a
#      handle value that comes back for another thread, a thread that has just ended), and a
#      thread learns its own priority in under 3 microseconds (Wine keeps what the server
#      said about the calling thread for a short time; each question was a request before,
#      8 microseconds, and Call of Duty: WWII's main thread spent 30% of its time asking)
#  19  video memory budget: vram_budget_test.exe, x86_64, is told a budget no larger than the
#      adapter's dedicated video memory (half of the GPU's working set with unified memory;
#      three quarters of the Mac's memory before, which Call of Duty: WWII filled until the Mac
#      swapped), and DXMT_VIDEO_MEMORY_BUDGET_MB=6000 makes it 6000 MB
#  20  FEX's code cache: with FEX_DISKCACHE=1 and FEX's pruning of stale caches on, as
#      steamplay-run.sh starts games, jit_x64.exe (x86_64 and i386), callback_x64.exe and
#      sync_test.exe (x86_64 and i386) give the same results with a cold cache and a warm one,
#      and at the end there is one cache folder with a database for each width: both widths
#      share it, so neither's pruning deletes the other's (FEX before 2611.1 gave each width a
#      folder of its own, and pruning on made each delete the other's)
#  21  display modes: display_modes_test.exe, x86_64, gets the display's modes in every format
#      a display can be driven in, as many for B8G8R8X8 and R10G10B10_XR_BIAS_A2, which Metal
#      cannot present, as for R8G8B8A8 (DXMT listed none for them before
#      macos/patches/dxmt/0004)
#  22  the process line: process_stats_test.exe, x86_64 and i386, with WINE_PROCESS_STATS=5, does
#      work of known amounts, and its own "Process:" lines add up to it: at least its 26000
#      wineserver calls (registry reads), its 40000 yields, its 52 sleeps for 9 s, its 100 timed
#      fsync waits and its 50 waits by address (Wine's own locks add to both), time waiting for a
#      core while 2 x ncpu threads spin, the 256 MB it holds, and a last line marked "exit"; the
#      line costs at most 500 us; with FEX_PROFILESTATS=1 it has FEX's part; without the variable
#      there is no line
#  23  the audio line: audio_underrun_test.exe, x86_64, with WINE_PROCESS_STATS=5, lets a WASAPI
#      stream run dry for a second after its 200 ms buffer, and winecoreaudio's "Audio:" lines say
#      700 to 1100 ms of silence and at least 50 empty callbacks; a run that never lets it run dry
#      has no line with a short or empty callback (silent buffers: nothing is heard)
#  24  the wineserver's end: server_end_test.exe, x86_64, starts "the game" (itself) and ends at
#      once, as a launcher does. The game runs its 3 seconds more and the session ends by itself:
#      no process says that the wineserver ended. Then, 5 seconds into a game of a minute, the
#      wineserver is killed, and in another session told to end (SIGTERM, on which it saves the
#      registry and goes): each time every process of the session is gone within 3 seconds, the
#      game and Wine's own services, and the game's last line says why. (They stayed before: the
#      threads waiting, winedevice.exe looking for controllers 690 times a second; one was found
#      two days after it had started.) And a plain kill ends each winedevice.exe: SDL's signal
#      handlers kept it from the one that looks for controllers
#  25  what a slow frame waited for: frame_cause_test.exe, x86_64, a Direct3D 11 window, does four
#      things to a frame and says what it did, and DXMT's lines in the log say the same (patches
#      0013 to 0015): for a sleep of 150 ms, a slow frame whose rest is that within 15 ms; for a
#      staging texture mapped, one wait for the GPU of the Map's own time within 10%; for an
#      event query, as many query flushes as GetData was called; for two new shaders and their
#      pipeline, a slow frame that waited for an earlier frame whose encoding waited for 1
#      pipeline. The compile line has the test's 4 shaders and 2 pipelines, and the GPU's line a
#      share of over 0 and at most 100%
#  26  a slow Vulkan frame: vk_pacing_test.exe, x86_64, with a window that is never shown, sleeps
#      150 ms before one frame, and win32u's line for that frame has its time within 15 ms of
#      the sleep and under 10 ms of it in the driver's submit, acquire and present. Mesa's
#      headers are needed to build the test (macos/build-mesa.sh leaves them)
#  27  Windows Media video: wm_video_test.exe, x86_64 and i386, reads one second of WMV2 and
#      WMA2 in an ASF file with the Windows Media reader (wmvcore, which is winegstreamer on
#      GStreamer's ASF demuxer and FFmpeg's decoders): all 30 pictures at their full size, the
#      last one's centre within 6 of #3366cc in each channel, and audio. A game's intro video
#      that is played with DirectShow or the Windows Media SDK goes this way; before, the
#      reader never returned from opening the file (Rise of Nations: Extended Edition waited
#      with a black window)
#  28  Steam's overlay library: with a stand-in for Valve's library (fake_overlay.m) named in
#      WINE_STEAM_OVERLAY, vk_pacing_test.exe (a window that is never shown) loads it once, on
#      the main thread, before there is an application object, finds the three functions it
#      replaces, calls its CFRunLoopRunInMode once before its first Metal view, and says so in
#      one line of the log; a program outside the folder WINE_STEAM_OVERLAY_DIR names does not
#      load it, nor do Wine's own programs when no folder is named, nor anything without the
#      variable; a library that is not there costs one line and the program runs; and
#      steamplay-run.sh picks the library out of the list Steam passes. Then the colours: Valve's
#      library draws wrongly into a 10-bit drawable of RGB10A2Unorm, so with a library named DXMT
#      (patch 0016) and the Vulkan driver (Mesa patch 0005) give a 10-bit swap chain a layer of
#      BGR10A2Unorm instead; the stand-in reads the middle pixel of shown frames, which has to
#      be in that format and of the same colour as with an 8-bit swap chain. No Steam is needed
#  29  the wineserver under load: server_latency_test.exe, x86_64, has 24 threads above the
#      default priority count as fast as they can and times 20000 requests to the server (a
#      waitable timer set). The server runs above its clients (a fixed priority, and the
#      realtime band while its bursts are short), so 99 in 100 requests take under a
#      millisecond and all of them under two seconds; with WINESERVER_PRIORITY=0, the default
#      priority it had before, the same run is shown beside it (7.5 and 36 s when this was
#      written). The Last of Us Part II building its shaders was the case
#  30  a large upload on a non-blocking socket: sock_upload_test.exe, x86_64 and i386, sends
#      2.5 MB in pieces of a TLS record's size to a server that reads slowly
#      (slow_upload_server.py), with select() when send() would block, and gets the server's
#      answer. Wine sends in the background what did not fit into the socket's buffer, and the
#      thread that sent used to end in ntdll when that was done (a status block at an address
#      that is not aligned): the Rockstar launcher's, uploading a Red Dead Redemption 2 save
#  31  x87 maths keeps the caller's registers: x87_regs_test.exe, x86_64 and i386, puts a known
#      value in each callee-saved register (rbx, rbp, rsi, rdi, r12-r15; ebx, ebp, esi, edi),
#      runs fyl2x, fsin, fprem and the other x87 instructions FEX does in C, and calls
#      msvcrt's and ucrtbase's _errno, on one thread and then on six at once: none of those
#      registers may change. FEX's ARM64EC module as of 29 Nov 2026 changed r12 across fyl2x and
#      rbx across fsin (49 of 112 checks; its i386 side was right), which crashed the Alone at
#      Sea demo (Godot 4.7, mingw's x87 log()) at start
#  32  Godot 4's light tiles at 4 samples: vk_helper_test.exe, x86_64, no window, runs Godot's
#      cluster loop (subgroupBroadcastFirst, subgroupBallot, break, inside "if
#      (!gl_HelperInvocation)") at 1 and 4 samples into a framebuffer with no attachments: each
#      invocation must be in its own ballot, and an invocation that is not a helper must set
#      exactly its element's bit for its pixel. Metal runs such a shader once a sample and the
#      loop went wrong in that branch (109924 of 262144 invocations missing from their own
#      ballot), until Mesa patch 0007; the Alone at Sea demo showed black and bright squares
#  33  the loader bundle a game runs from (wine.app) is shown as Protium: LaunchServices, which the
#      Dock, Game Mode's notice and Apple Games read, registers it under the name Protium with an
#      icon of at least 512 pixels, and its id is still the one the loader's provisioning profile
#      names, with a valid signature. It was "Wine" without an icon (issue 19). LOADER_APP names
#      another wine.app to look at
#  35  a value a loop carries between passes, with nothing set before the loop, is kept:
#      vk_loop_reg_test.exe, x86_64, no window, with MESA_KK_DEBUG=msl; its three values must come
#      out right and msl_loop_check.py must find no register declared inside a loop and read there
#      before it is set (Mesa patch 0013 declared such a register in the loop body until it was
#      told to declare it before the loop)
# The build comes first ("build", which takes long and can be left out with CHECK_ITEMS); the test
# programs are compiled on every run.
#
# Items 4, 5, 9 and 25 show windows that take the focus; run them while nobody is using the Mac.
# Items 4, 5, 9 and 12 need the screen unlocked.
#
# NOT YET CHECKED: AV1 video (Proton's dav1d plugin is not built); OpenGL above 2.1 and
# Proton's fullscreen hack, whose shader needs GLSL 3.30; the stuck cursor seen once in IRON NEST.
# Exit status: 1 when an item failed, 3 when none failed but some are TODO, 0 when all passed.
# Logs go to $EVIDENCE_DIR.

set -u

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
PROTON_DIR=$(cd "$SCRIPT_DIR/../.." && pwd)
BUILD_ROOT=${BUILD_ROOT:-$HOME/projects/proton-macos-build}
BUILD_DIR=${BUILD_DIR:-$BUILD_ROOT/wine-arm64ec}
TOOLCHAIN_DIR=${TOOLCHAIN_DIR:-$HOME/projects/proton-macos-toolchain/llvm-mingw-20261020-ucrt-macos-universal}
EVIDENCE_DIR=${EVIDENCE_DIR:-$BUILD_ROOT/evidence/wave5}
RUN_TIMEOUT=${RUN_TIMEOUT:-120}
SCREENSHOTS=${SCREENSHOTS:-0}
LOADER_PROFILE=${LOADER_PROFILE:-$BUILD_ROOT/signing/loader.provisionprofile}
STEAM_APP_ID=${STEAM_APP_ID:-2950790}
STEAM_ROOT=${STEAM_ROOT:-$HOME/Library/Application Support/Steam}
# a 64-bit steam_api64.dll of the installed game STEAM_APP_ID, found through Steam's libraries
find_steam_api_dll() {
    local lib dir
    sed -n 's/^[[:space:]]*"path"[[:space:]]*"\(.*\)"[[:space:]]*$/\1/p' "$STEAM_ROOT/steamapps/libraryfolders.vdf" 2>/dev/null |
    while IFS= read -r lib; do
        dir=$(sed -n 's/^[[:space:]]*"installdir"[[:space:]]*"\(.*\)"[[:space:]]*$/\1/p' \
                  "$lib/steamapps/appmanifest_$STEAM_APP_ID.acf" 2>/dev/null)
        [ -n "$dir" ] || continue
        find "$lib/steamapps/common/$dir" -name steam_api64.dll 2>/dev/null | head -1
        break
    done
}
STEAM_API_DLL=${STEAM_API_DLL:-$(find_steam_api_dll)}
STEAM_WIN_DLLS=${STEAM_WIN_DLLS:-$HOME/Library/Application Support/SteamPlay/steamclient-windows}
FFMPEG_CLI=${FFMPEG_CLI:-/opt/homebrew/bin/ffmpeg}
WINE_DIR=$PROTON_DIR/wine
# where this wave starts: the tips after Wave 4's last change
WINE_WAVE_BASE=${WINE_WAVE_BASE:-29f96746}
SUPER_WAVE_BASE=${SUPER_WAVE_BASE:-950f3e5a}
# Wine files this wave checks: those of the port's list (wine-files.txt) that changed since
# WINE_WAVE_BASE. PE code among them is guarded by configure's WINE_MACOS_AARCH64.
WAVE_FILES=$(for f in $(grep -v '^#' "$SCRIPT_DIR/wine-files.txt"); do
                 git -C "$WINE_DIR" diff --quiet "$WINE_WAVE_BASE" HEAD -- "$f" || printf '%s ' "$f"
             done)
SUPER_FILES="lsteamclient/unixlib.cpp lsteamclient/unix_steam_input_manual.cpp"
export MIN_FREE_GB=${MIN_FREE_GB:-4}
export WINEDLLOVERRIDES=${WINEDLLOVERRIDES:-mscoree,mshtml=}
unset VK_DRIVER_FILES VK_ICD_FILENAMES VK_ADD_DRIVER_FILES GST_PLUGIN_SYSTEM_PATH_1_0 GST_PLUGIN_SYSTEM_PATH

mkdir -p "$EVIDENCE_DIR"
RESULTS=()
FAILED=0
TODO=0
CHECK_ITEMS=${CHECK_ITEMS:-"build 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 35"}
want() { case " $CHECK_ITEMS " in *" $1 "*) return 0 ;; esac; return 1; }
pass() { RESULTS+=("PASS  item $1: $2"); echo "PASS  item $1: $2"; }
fail() { RESULTS+=("FAIL  item $1: $2"); echo "FAIL  item $1: $2"; FAILED=1; }
todo() { RESULTS+=("TODO  $1"); echo "TODO  $1"; TODO=1; }
run_timeout() {
    local t=$1; shift
    perl -e 'my $t = shift; my $pid = fork; die "fork: $!" unless defined $pid;
             if (!$pid) { exec @ARGV or die "exec: $!" }
             $SIG{ALRM} = sub { kill "KILL", $pid }; alarm $t; waitpid $pid, 0;
             exit((($? & 127) == 9) ? 142 : ($? & 127) ? 128 + ($? & 127) : $? >> 8)' "$t" "$@"
}
nap() { perl -e 'select(undef, undef, undef, shift)' "$1"; }
needs_unlocked() {
    ioreg -n Root -d1 2>/dev/null | grep -q '"CGSSessionScreenIsLocked"=Yes' || return 0
    fail "$1" "not checked: the screen is locked; unlock it and run this item again"
    return 1
}

MINGW_BIN=$TOOLCHAIN_DIR/bin
INSTALL_DIR=$(sed -n 's/^prefix = //p' "$BUILD_DIR/Makefile" 2>/dev/null | head -1)
WINE=$INSTALL_DIR/bin/wine
SERVER=$INSTALL_DIR/bin/wineserver
LIST_WINDOWS=$BUILD_ROOT/evidence/wave4/programs/list_windows
T=$EVIDENCE_DIR/programs
mkdir -p "$T"
PREFIX=$EVIDENCE_DIR/prefix
hold_server() { WINEPREFIX=$PREFIX run_timeout 30 "$SERVER" -p10 >/dev/null 2>&1; }
# winrun LOG exe args...: run a Windows program in the check's prefix; its stdout to LOG.out
winrun() {
    local log=$1; shift
    hold_server
    WINEPREFIX=$PREFIX run_timeout "$RUN_TIMEOUT" "$WINE" "$@" >"$log.out" 2>"$log.err" </dev/null
}
winpath() { printf 'Z:%s' "${1//\//\\}"; }

########################################################################
# Build: GStreamer, Wave 4's build (Wine and the bundle) and the Steam bridge
########################################################################
if want build; then
    echo "== build"
    blog=$EVIDENCE_DIR/build.log
    {
        "$PROTON_DIR/macos/build-gstreamer.sh" && \
        CHECK_ITEMS="build" LOADER_PROFILE=$LOADER_PROFILE \
            "$PROTON_DIR/macos/tests/check-wave4.sh" && \
        "$PROTON_DIR/macos/build-steam-bridge.sh" && \
        BUILD_DIR=$BUILD_DIR LOADER_PROFILE=$LOADER_PROFILE "$PROTON_DIR/macos/bundle-wine.sh"
    } >"$blog" 2>&1
    bstatus=$?
    if [ $bstatus -eq 0 ] && grep -q "installed GStreamer" "$blog" && grep -q "installed mtld3d" "$blog" \
        && grep -q "installed Proton's lsteamclient" "$blog"; then
        pass build "GStreamer, Wine, the Steam bridge and the bundle (with GStreamer, mtld3d, the bridge) ($blog)"
    else
        fail build "exit $bstatus: $(tail -1 "$blog" | cut -c1-120) ($blog)"
    fi
fi

########################################################################
# The test programs, every run: they take seconds
########################################################################
if true; then
    cc() { "$MINGW_BIN/$1-w64-mingw32-clang" -O2 -Wall -o "$T/$2" "$SCRIPT_DIR/$3" "${@:4}" >>"$T/build.log" 2>&1; }
    : >"$T/build.log"
    for a in x86_64 i686; do
        cc $a https_test_$a.exe https_test.c -lwinhttp
        cc $a bcrypt_test_$a.exe bcrypt_test.c -lbcrypt
        cc $a mf_video_test_$a.exe mf_video_test.c -lmfplat -lmfreadwrite -lmfuuid -lole32 -luuid -ld3d11 -ldxguid
        cc $a d3d9_test_$a.exe d3d9_test.c -ld3d9 -luser32
        cc $a opengl_test_$a.exe opengl_test.c -lopengl32 -lgdi32 -luser32
        cc $a adapter_id_test_$a.exe adapter_id_test.c -ldxgi -ldxguid -luuid -luser32
        cc $a thread_context_test_$a.exe thread_context_test.c
        cc $a sync_test_$a.exe sync_test.c -luser32 -lntdll
        cc $a thread_info_test_$a.exe thread_info_test.c
        cc $a process_stats_test_$a.exe process_stats_test.c -ladvapi32 -lsynchronization
        cc $a wm_video_test_$a.exe wm_video_test.c -lole32
    done
    cc x86_64 vprot_run_test_x86_64.exe vprot_run_test.c
    cc x86_64 vram_budget_test.exe vram_budget_test.c -ldxgi -ldxguid -luuid
    cc x86_64 display_modes_test.exe display_modes_test.c -ldxgi -ldxguid -luuid
    cc x86_64 jit_x86_64.exe jit_x64.c
    cc i686 jit_i686.exe jit_x64.c
    cc x86_64 callback_x64.exe callback_x64.c
    cc aarch64 vprot_run_test_aarch64.exe vprot_run_test.c
    cc x86_64 cursor_clip_test.exe cursor_clip_test.c -luser32 -lgdi32
    cc x86_64 fullscreen_test.exe fullscreen_test.c -ld3d11 -ldxgi -ldxguid -luuid -luser32
    cc x86_64 controller_test.exe controller_test.c -lxinput -ldinput8 -ldxguid -luuid -lole32
    cc x86_64 d3d11_resize_test.exe d3d11_resize_test.c -ld3d11 -ldxguid -luuid -luser32
    cc x86_64 d3d12_window_test.exe d3d12_window_test.c -ld3d12 -ldxgi -ldxguid -luuid -luser32
    cc x86_64 steam_api_test.exe steam_api_test.c
    cc x86_64 session_end_test.exe session_end_test.c -lntdll
    cc x86_64 audio_underrun_test.exe audio_underrun_test.c -lole32 -luuid -lksuser
    cc x86_64 server_end_test.exe server_end_test.c
    cc x86_64 frame_cause_test.exe frame_cause_test.c -ld3d11 -ld3dcompiler -ldxguid -luuid -luser32
    cc x86_64 server_latency_test.exe server_latency_test.c
    for a in x86_64 i686; do cc $a x87_regs_test_$a.exe x87_regs_test.c; done
    for a in x86_64 i686; do cc $a sock_upload_test_$a.exe sock_upload_test.c -lws2_32; done
    # one second of a single colour with a tone, as H.264/AAC and VP9/Opus
    "$FFMPEG_CLI" -loglevel error -y -f lavfi -i color=c=0x3366cc:s=320x240:r=30:d=1 -f lavfi -i sine=f=440:d=1 \
        -c:v libx264 -profile:v baseline -pix_fmt yuv420p -c:a aac -shortest "$T/h264_aac.mp4" >>"$T/build.log" 2>&1
    "$FFMPEG_CLI" -loglevel error -y -f lavfi -i color=c=0x3366cc:s=320x240:r=30:d=1 -f lavfi -i sine=f=440:d=1 \
        -c:v libvpx-vp9 -pix_fmt yuv420p -c:a libopus -shortest "$T/vp9_opus.webm" >>"$T/build.log" 2>&1
    # and one second of Windows Media Video 8 with WMA 2, in ASF
    "$FFMPEG_CLI" -loglevel error -y -f lavfi -i color=c=0x3366cc:s=320x240:r=30:d=1 -f lavfi -i sine=f=440:d=1 \
        -c:v wmv2 -c:a wmav2 -shortest "$T/wmv2_wma2.wmv" >>"$T/build.log" 2>&1
    # vk_pacing_test.exe and vk_helper_test.exe are items 26's and 32's own, built there
    n=$(ls "$T"/*.exe 2>/dev/null | grep -E -v -c '/vk_(pacing|helper|loop_reg)_test\.exe$')
    [ "$n" -eq 44 ] && [ -s "$T/h264_aac.mp4" ] && [ -s "$T/vp9_opus.webm" ] && [ -s "$T/wmv2_wma2.wmv" ] \
        && pass programs "44 test programs and 3 video files ($T)" || fail programs "$n of 44 test programs ($T/build.log)"
fi

if [ ! -x "$WINE" ]; then
    fail prefix "no Wine at $WINE"
else
    if [ ! -f "$PREFIX/system.reg" ]; then
        mkdir -p "$PREFIX"
        WINEPREFIX=$PREFIX run_timeout 300 "$WINE" wineboot -u >"$EVIDENCE_DIR/wineboot.log" 2>&1
    fi

# two_arch ITEM NAME PATTERN args...: run NAME for x86_64 and i686; pass when both lines match
two_arch() {
    local item=$1 name=$2 pattern=$3 a lines="" ok=yes; shift 3
    for a in x86_64 i686; do
        winrun "$EVIDENCE_DIR/item$item-$a" "$T/${name}_$a.exe" "$@"
        grep -Eq "$pattern" "$EVIDENCE_DIR/item$item-$a.out" || ok=no
        lines="$lines $a: '$(head -1 "$EVIDENCE_DIR/item$item-$a.out")'"
    done
    [ $ok = yes ] && pass "$item" "$name$lines ($EVIDENCE_DIR/item$item-*)" || fail "$item" "$name$lines ($EVIDENCE_DIR/item$item-*)"
}

want 1 && two_arch 1 https_test 'status 200'
want 2 && two_arch 2 bcrypt_test 'rsa sign 0 verify 0, ecdh agree 0 0 same 1'
want 13 && two_arch 13 adapter_id_test 'match 1'
want 14 && two_arch 14 thread_context_test 'null get 0 error 998, null set 0 error 998, bad get 0 error 998, good get 1 ip set 1, exceptions 0'

if want 15; then
    # The server decides as it starts whether fsync is used, and its clients follow it: each
    # mode gets a server of its own, and the one for fsync says that it is on.
    ok=yes; lines=""
    for mode in off on; do
        WINEPREFIX=$PREFIX "$SERVER" -k >/dev/null 2>&1
        if [ $mode = on ]; then
            WINEFSYNC=1 WINEPREFIX=$PREFIX run_timeout 30 "$SERVER" -p10 >"$EVIDENCE_DIR/item15-server.err" 2>&1
            grep -q 'fsync: up and running' "$EVIDENCE_DIR/item15-server.err" || { ok=no; lines="$lines (the server did not turn fsync on)"; }
        fi
        for a in x86_64 i686; do
            log=$EVIDENCE_DIR/item15-$mode-$a
            if [ $mode = on ]; then
                WINEFSYNC=1 WINEPREFIX=$PREFIX run_timeout "$RUN_TIMEOUT" "$WINE" "$T/sync_test_$a.exe" >"$log.out" 2>"$log.err" </dev/null
            else
                winrun "$log" "$T/sync_test_$a.exe"
            fi
            line=$(grep -a '^sync test:' "$log.out" | tail -1 | tr -d '\r')
            [ "$line" = "sync test: 16/16 passed" ] || ok=no
            lines="$lines $mode $a: '${line:-$(tail -1 "$log.out" | tr -d '\r')}'$(grep -a 'FAIL' "$log.out" | head -3 | tr -d '\r' | sed 's/^/ [/; s/$/]/' | tr -d '\n')"
        done
    done
    WINEPREFIX=$PREFIX "$SERVER" -k >/dev/null 2>&1
    [ $ok = yes ] && pass 15 "sync_test$lines ($EVIDENCE_DIR/item15-*)" || fail 15 "sync_test$lines ($EVIDENCE_DIR/item15-*)"
fi

if want 16; then
    # In a session of its own, and from the place and by the kind of name steam.exe is started by.
    # Its server is the one Wine starts, as for a game: one asked to stay for ten seconds
    # (hold_server) sets the shutdown event that much later.
    WINEPREFIX=$PREFIX "$SERVER" -k >/dev/null 2>&1
    cp "$T/session_end_test.exe" "$PREFIX/drive_c/windows/system32/session_end_test.exe"
    WINEPREFIX=$PREFIX run_timeout "$RUN_TIMEOUT" "$WINE" 'c:\windows\system32\session_end_test.exe' \
        >"$EVIDENCE_DIR/item16.out" 2>"$EVIDENCE_DIR/item16.err" </dev/null
    line=$(head -1 "$EVIDENCE_DIR/item16.out" | tr -d '\r')
    case $line in
        "session end: the shutdown event came"*) pass 16 "session_end_test: '$line' ($EVIDENCE_DIR/item16.*)" ;;
        *) fail 16 "session_end_test: '$line' ($EVIDENCE_DIR/item16.*)" ;;
    esac
    WINEPREFIX=$PREFIX "$SERVER" -k >/dev/null 2>&1
fi

if want 17; then
    ok=yes; lines=""
    for a in x86_64 aarch64; do
        log=$EVIDENCE_DIR/item17-$a
        winrun "$log" "$T/vprot_run_test_$a.exe"
        line=$(grep -a '^vprot run test:' "$log.out" | tail -1 | tr -d '\r')
        us=$(printf '%s' "$line" | sed -n 's/.*, 0 wrong, commit \([0-9]*\)\.[0-9]* us$/\1/p')
        [ -n "$us" ] && [ "$us" -lt 50 ] || ok=no
        lines="$lines $a: '${line:-$(tail -1 "$log.out" | tr -d '\r')}'"
    done
    [ $ok = yes ] && pass 17 "vprot_run_test$lines ($EVIDENCE_DIR/item17-*)" || fail 17 "vprot_run_test$lines ($EVIDENCE_DIR/item17-*)"
fi

if want 18; then
    ok=yes; lines=""
    for a in x86_64 i686; do
        log=$EVIDENCE_DIR/item18-$a
        winrun "$log" "$T/thread_info_test_$a.exe"
        line=$(grep -a '^thread info test:' "$log.out" | tail -1 | tr -d '\r')
        us=$(printf '%s' "$line" | sed -n 's/^thread info test: 5\/5 passed, own priority \([0-9]*\)\.[0-9]* us$/\1/p')
        [ -n "$us" ] && [ "$us" -lt 3 ] || ok=no
        lines="$lines $a: '${line:-$(tail -1 "$log.out" | tr -d '\r')}'"
    done
    [ $ok = yes ] && pass 18 "thread_info_test$lines ($EVIDENCE_DIR/item18-*)" || fail 18 "thread_info_test$lines ($EVIDENCE_DIR/item18-*)"
fi

if want 19; then
    winrun "$EVIDENCE_DIR/item19" "$T/vram_budget_test.exe"
    DXMT_VIDEO_MEMORY_BUDGET_MB=6000 winrun "$EVIDENCE_DIR/item19-6000" "$T/vram_budget_test.exe"
    line=$(grep -a '^vram budget:' "$EVIDENCE_DIR/item19.out" | tr -d '\r')
    line2=$(grep -a '^vram budget:' "$EVIDENCE_DIR/item19-6000.out" | tr -d '\r')
    dedicated=$(printf '%s' "$line" | sed -n 's/.*dedicated \([0-9]*\) MB.*/\1/p')
    budget=$(printf '%s' "$line" | sed -n 's/.*, local budget \([0-9]*\) MB.*/\1/p')
    if [ -n "$budget" ] && [ "$budget" -le "$dedicated" ] && printf '%s' "$line2" | grep -q 'local budget 6000 MB'; then
        pass 19 "vram_budget_test: '$line', with DXMT_VIDEO_MEMORY_BUDGET_MB=6000 '$line2' ($EVIDENCE_DIR/item19*)"
    else
        fail 19 "vram_budget_test: '${line:-$(tail -1 "$EVIDENCE_DIR/item19.out")}', with 6000: '$line2' ($EVIDENCE_DIR/item19*)"
    fi
fi

if want 20; then
    cache=$EVIDENCE_DIR/item20-fex-diskcache
    rm -rf "$cache"; mkdir -p "$cache"
    export FEX_DISKCACHE=1 FEX_DISKCACHEPATH="$(winpath "$cache")\\"
    unset FEX_DISKCACHEPRUNESTALEENTRIES
    ok=yes; lines=""
    for round in cold warm; do
        out=""
        for prog in jit_x86_64 jit_i686; do
            winrun "$EVIDENCE_DIR/item20-$round-$prog" "$T/$prog.exe" 3
            out="$out $(grep -a '^jit:' "$EVIDENCE_DIR/item20-$round-$prog.out" | sed 's/, first round.*//' | tr -d '\r')"
        done
        winrun "$EVIDENCE_DIR/item20-$round-callback" "$T/callback_x64.exe"
        out="$out $(grep -a '^callback:' "$EVIDENCE_DIR/item20-$round-callback.out" | tr -d '\r')"
        for a in x86_64 i686; do
            winrun "$EVIDENCE_DIR/item20-$round-sync-$a" "$T/sync_test_$a.exe"
            out="$out $(grep -a '^sync test:' "$EVIDENCE_DIR/item20-$round-sync-$a.out" | tr -d '\r')"
        done
        eval "result_$round=\$out"
    done
    unset FEX_DISKCACHE FEX_DISKCACHEPATH
    buckets=$(find "$cache" -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ')
    # one database for each process kind (RWCacheDB_<hash>.foz, beside its _idx.foz)
    dbs=$(find "$cache" -mindepth 2 -maxdepth 2 -name 'RWCacheDB_*.foz' ! -name '*_idx.foz' | wc -l | tr -d ' ')
    case $result_cold in *"sorted 1"*"16/16 passed"*"16/16 passed"*) ;; *) ok=no ;; esac
    [ "$result_cold" = "$result_warm" ] && [ "$buckets" -eq 1 ] && [ "$dbs" -ge 2 ] || ok=no
    lines="cold:$result_cold; warm $([ "$result_cold" = "$result_warm" ] && echo same || echo "DIFFERENT:$result_warm"); $buckets cache folder(s), $dbs database(s)"
    [ $ok = yes ] && pass 20 "FEX code cache: $lines ($cache)" || fail 20 "FEX code cache: $lines ($cache)"
fi

if want 21; then
    winrun "$EVIDENCE_DIR/item21" "$T/display_modes_test.exe"
    line=$(grep -a '^display modes:' "$EVIDENCE_DIR/item21.out" | tr -d '\r')
    counts=$(printf '%s' "$line" | grep -oE ' [0-9]+(,|$)' | tr -d ' ,' | sort -u)
    if [ -n "$counts" ] && [ "$(printf '%s\n' "$counts" | wc -l | tr -d ' ')" -eq 1 ] && [ "$counts" -gt 0 ]; then
        pass 21 "display_modes_test: '$line' ($EVIDENCE_DIR/item21.out)"
    else
        fail 21 "display_modes_test: '${line:-$(tail -1 "$EVIDENCE_DIR/item21.out")}' ($EVIDENCE_DIR/item21.out)"
    fi
fi

if want 22; then
    # with fsync, as games run (item 15's way): the timed waits go to fsync, not to the server
    ok=yes; lines=""
    WINEPREFIX=$PREFIX "$SERVER" -k >/dev/null 2>&1
    WINEFSYNC=1 WINEPREFIX=$PREFIX run_timeout 30 "$SERVER" -p10 >"$EVIDENCE_DIR/item22-server.err" 2>&1
    for run in x86_64 i686 x86_64-fex; do
        a=${run%-fex}; log=$EVIDENCE_DIR/item22-$run
        WINEFSYNC=1 WINE_PROCESS_STATS=5 FEX_PROFILESTATS=$([ $run = x86_64-fex ] && echo 1 || echo 0) WINEPREFIX=$PREFIX \
            run_timeout "$RUN_TIMEOUT" "$WINE" "$T/process_stats_test_$a.exe" 6 >"$log.out" 2>"$log.err" </dev/null
        verdict=$(/usr/bin/python3 -I - "$log.err" "process_stats_test_$a.exe" $([ $run = x86_64-fex ] && echo fex) <<'EOF'
import re, sys
log, exe, fex = sys.argv[1], sys.argv[2], len(sys.argv) > 3
lines = [l for l in open(log, errors="replace") if l.startswith("Process: ") and "(%s," % exe in l]
s = {k: 0.0 for k in ("calls", "yields", "sleeps", "sleep_s", "fsync", "fsync_s", "address", "address_s", "waiting")}
memory = recorder = 0; fex_blocks = -1
for l in lines:
    s["calls"] += int(re.search(r"wineserver: calls (\d+)", l)[1])
    s["waiting"] += float(re.search(r"waiting for a core ([\d.]+) s", l)[1])
    w = re.search(r"waits: fsync (\d+) ([\d.]+) s, by address (\d+) ([\d.]+) s, sleeps (\d+) ([\d.]+) s, yields (\d+)", l)
    for k, i in (("fsync", 1), ("fsync_s", 2), ("address", 3), ("address_s", 4), ("sleeps", 5), ("sleep_s", 6), ("yields", 7)):
        s[k] += float(w[i])
    memory = max(memory, int(re.search(r"memory: (\d+) MB", l)[1]))
    recorder = max(recorder, int(re.search(r"recorder (\d+) us", l)[1]))
    f = re.search(r"; FEX: threads \d+, jit [\d.]+ s, lock [\d.]+ s, blocks (\d+)", l)
    if f: fex_blocks = max(fex_blocks, 0) + int(f[1])
want = [("26000 calls", s["calls"] >= 26000), ("40000 yields", 40000 <= s["yields"] <= 41000),
        ("52 sleeps for 9 s", s["sleeps"] >= 52 and s["sleep_s"] >= 8.5), ("100 fsync waits for 2 s", s["fsync"] >= 100 and s["fsync_s"] >= 2.0),
        ("50 waits by address for 1 s", s["address"] >= 50 and s["address_s"] >= 1.0), ("waiting for a core", s["waiting"] >= 4.0),
        ("256 MB", memory >= 256), ("an exit line", any(", exit)" in l for l in lines)), ("<= 500 us a line", 0 < recorder <= 500)]
if fex: want.append(("FEX's part", fex_blocks > 0))
missing = [w for w, good in want if not good]
print("%s %d lines, %d calls, %d yields, %d sleeps %.1f s, fsync %d %.1f s, by address %d %.1f s, waiting %.1f s, %d MB, %d us%s%s" % (
    "no" if missing else "ok", len(lines), s["calls"], s["yields"], s["sleeps"], s["sleep_s"], s["fsync"], s["fsync_s"], s["address"],
    s["address_s"], s["waiting"], memory, recorder, ", FEX blocks %d" % fex_blocks if fex else "", "; missing: " + ", ".join(missing) if missing else ""))
EOF
)
        [ "${verdict%% *}" = ok ] || ok=no
        lines="$lines $run: ${verdict#* };"
    done
    WINEFSYNC=1 WINEPREFIX=$PREFIX run_timeout "$RUN_TIMEOUT" "$WINE" "$T/process_stats_test_x86_64.exe" 0 \
        >"$EVIDENCE_DIR/item22-off.out" 2>"$EVIDENCE_DIR/item22-off.err" </dev/null
    WINEPREFIX=$PREFIX "$SERVER" -k >/dev/null 2>&1
    off=$(grep -a -c '^Process: ' "$EVIDENCE_DIR/item22-off.err")
    [ "$off" = 0 ] || ok=no
    lines="$lines without WINE_PROCESS_STATS: $off lines"
    [ $ok = yes ] && pass 22 "process line:$lines ($EVIDENCE_DIR/item22-*)" || fail 22 "process line:$lines ($EVIDENCE_DIR/item22-*)"
fi

if want 23; then
    ok=yes; lines=""
    for mode in starve control; do
        log=$EVIDENCE_DIR/item23-$mode
        WINE_PROCESS_STATS=5 winrun "$log" "$T/audio_underrun_test.exe" $mode
        line=$(grep -a '^audio underrun test:' "$log.out" | tr -d '\r')
        sums=$(grep -a '^Audio: ' "$log.err" | perl -ne '$s += $1, $e += $2, $m += $3 if /short (\d+), empty (\d+), silence (\d+) ms/; END { printf "%d %d %d", $s, $e, $m }')
        set -- $sums
        if [ $mode = starve ]; then
            [ -n "$line" ] && [ "$3" -ge 700 ] && [ "$3" -le 1100 ] && [ "$2" -ge 50 ] || ok=no
        else
            [ -n "$line" ] && [ "$1" = 0 ] && [ "$2" = 0 ] || ok=no
        fi
        lines="$lines $mode: short $1, empty $2, silence $3 ms in $(grep -a -c '^Audio: ' "$log.err") line(s);"
    done
    [ $ok = yes ] && pass 23 "audio line:$lines ($EVIDENCE_DIR/item23-*)" || fail 23 "audio line:$lines ($EVIDENCE_DIR/item23-*)"
fi

if want 3; then
    ok=yes; lines=""
    for a in x86_64 i686; do
        for f in h264_aac.mp4 vp9_opus.webm; do
            for mode in "" d3d11; do
                winrun "$EVIDENCE_DIR/item3-$a-$f${mode:+-$mode}" "$T/mf_video_test_$a.exe" "$(winpath "$T/$f")" $mode
                line=$(head -1 "$EVIDENCE_DIR/item3-$a-$f${mode:+-$mode}.out")
                lines="$lines $a $f${mode:+ $mode}: '$line'"
                c=$(echo "$line" | sed -n 's/.*first centre \([0-9a-f]\{6\}\).*/\1/p')
                frames=$(echo "$line" | sed -n 's/^mf video: \([0-9]*\) frames.*/\1/p')
                audio=$(echo "$line" | sed -n 's/.*audio \([0-9]*\) bytes.*/\1/p')
                close=$(perl -e '$c = hex shift; $w = 0x3366cc; for $s (0, 8, 16) { exit 1 if abs((($c >> $s) & 255) - (($w >> $s) & 255)) > 6 } exit 0' "${c:-0}" && echo yes || echo no)
                [ "${frames:-0}" -eq 30 ] && [ "${audio:-0}" -gt 0 ] && [ "$close" = yes ] || ok=no
                if [ -n "$mode" ]; then
                    textures=$(echo "$line" | sed -n 's/.*d3d11 textures \([0-9]*\).*/\1/p')
                    [ "${textures:-0}" -eq 30 ] || ok=no
                fi
            done
        done
    done
    [ $ok = yes ] && pass 3 "Media Foundation decodes H.264/AAC and VP9/Opus, also with a Direct3D 11 device:$lines" || fail 3 "$lines ($EVIDENCE_DIR/item3-*)"
fi

if want 4 && needs_unlocked 4; then
    winrun "$EVIDENCE_DIR/item4" "$T/cursor_clip_test.exe" 2000
    grep -q '2000/2000 rounds' "$EVIDENCE_DIR/item4.out" && pass 4 "$(head -1 "$EVIDENCE_DIR/item4.out")" \
        || fail 4 "$(head -1 "$EVIDENCE_DIR/item4.out") ($EVIDENCE_DIR/item4.*)"
fi

if want 5 && needs_unlocked 5; then
    winrun "$EVIDENCE_DIR/item5" "$T/fullscreen_test.exe"
    grep -q '3/3 switches' "$EVIDENCE_DIR/item5.out" && pass 5 "$(head -1 "$EVIDENCE_DIR/item5.out")" \
        || fail 5 "$(head -1 "$EVIDENCE_DIR/item5.out") ($EVIDENCE_DIR/item5.*)"
fi

want 6 && two_arch 6 d3d9_test 'adapter "Apple[^"]*", hal 1, pixel 3366cc'
want 7 && two_arch 7 opengl_test 'pixel 3366cc'

if want 8; then
    winrun "$EVIDENCE_DIR/item8" "$T/controller_test.exe"; s=$?
    case $s in
        0) pass 8 "$(tail -1 "$EVIDENCE_DIR/item8.out"): $(head -1 "$EVIDENCE_DIR/item8.out")" ;;
        2) todo "item 8: no controller connected ($(tail -1 "$EVIDENCE_DIR/item8.out")); connect one and run item 8 again" ;;
        *) fail 8 "exit $s: $(head -1 "$EVIDENCE_DIR/item8.out")" ;;
    esac
fi

if want 9 && needs_unlocked 9; then
    ok=yes; lines=""
    # resize_case LABEL exe args...: start it, resize its window to 1100x700, capture, wait for it
    resize_case() {
        local label=$1 pid w; shift
        hold_server
        WINEPREFIX=$PREFIX run_timeout 90 "$WINE" "$@" >"$EVIDENCE_DIR/item9-$label.out" 2>"$EVIDENCE_DIR/item9-$label.err" </dev/null &
        for i in $(seq 1 60); do
            w=$("$LIST_WINDOWS" "$INSTALL_DIR" 2>/dev/null | awk -F'\t' '$6==1' | head -1)
            [ -n "$w" ] && break; nap 0.5
        done
        nap 2
        pid=$(echo "$w" | cut -f1)
        osascript -e "tell application \"System Events\" to tell (first process whose unix id is $pid) to set size of window 1 to {1100, 700}" >/dev/null 2>&1
        nap 3
        if [ "$SCREENSHOTS" = 1 ]; then
            w=$("$LIST_WINDOWS" "$INSTALL_DIR" 2>/dev/null | awk -F'\t' -v p="$pid" '$6==1 && $1==p' | head -1)
            read -r ww wh <<<"$(echo "$w" | cut -f2 | tr x ' ')"; read -r wx wy <<<"$(echo "$w" | cut -f3 | tr , ' ')"
            [ -n "${ww:-}" ] && screencapture -x -R"$wx,$wy,$ww,$wh" "$EVIDENCE_DIR/item9-$label.png"
        fi
        wait
        lines="$lines $label: '$(head -1 "$EVIDENCE_DIR/item9-$label.out")'"
    }
    resize_case d3d11-fixed "$T/d3d11_resize_test.exe" 14
    grep -q -- '-> 1100x668, buffers 640x360' "$EVIDENCE_DIR/item9-d3d11-fixed.out" || ok=no
    resize_case d3d11-resize "$T/d3d11_resize_test.exe" 14 resize
    grep -q -- '-> 1100x668, buffers 1100x668' "$EVIDENCE_DIR/item9-d3d11-resize.out" || ok=no
    resize_case d3d12 "$T/d3d12_window_test.exe" 900 resizable
    grep -q 'presented 900/900' "$EVIDENCE_DIR/item9-d3d12.out" || ok=no
    [ $ok = yes ] && pass 9 "resized while presenting:$lines ($EVIDENCE_DIR/item9-*)" || fail 9 "$lines ($EVIDENCE_DIR/item9-*)"
fi

if want 10; then
    if ! pgrep -f steam_osx >/dev/null; then
        todo "item 10: Mac Steam is not running; start it, sign in and run item 10 again"
    elif [ ! -f "$STEAM_API_DLL" ] || [ ! -f "$STEAM_WIN_DLLS/steamclient64.dll" ]; then
        todo "item 10: app $STEAM_APP_ID is not installed (no steam_api64.dll: '$STEAM_API_DLL'), or no Windows steamclient64.dll in $STEAM_WIN_DLLS (macos/steamplay steamclient fetches it)"
    else
        sdir="$PREFIX/drive_c/Program Files (x86)/Steam"
        mkdir -p "$sdir"
        cp "$STEAM_WIN_DLLS/steamclient64.dll" "$STEAM_WIN_DLLS/steamclient.dll" "$sdir/" 2>/dev/null
        cp "$STEAM_API_DLL" "$T/steam_api64.dll"
        STEAM_COMPAT_CLIENT_INSTALL_PATH="$HOME/Library/Application Support/Steam/Steam.AppBundle/Steam/Contents/MacOS" \
            winrun "$EVIDENCE_DIR/item10" "$T/steam_api_test.exe" "$(winpath "$T/steam_api64.dll")" "$STEAM_APP_ID"
        grep -q 'init 0, running 1, logged on 1, steamid \.\.\.[0-9]*, subscribed 1' "$EVIDENCE_DIR/item10.out" \
            && pass 10 "Mac Steam through lsteamclient: $(head -1 "$EVIDENCE_DIR/item10.out")" \
            || fail 10 "$(head -1 "$EVIDENCE_DIR/item10.out") ($EVIDENCE_DIR/item10.*)"
    fi
fi
fi  # Wine present

if want 24; then
    # A session's processes are those that write process lines to its log: "pid name" of each
    session_of() { sed -n 's/^Process: the last [0-9]* s (\([^,]*\), pid \([0-9]*\),.*/\2 \1/p' "$1" | sort -u; }
    # of the pids given, those that are Wine processes still
    alive() { local p; for p in "$@"; do ps -o command= -p "$p" 2>/dev/null | grep -q '^[A-Za-z]:\\' && printf '%s ' "$p"; done; }
    pids_of() { echo "$1" | awk -v n="$2" '$2 == n {print $1}'; }
    ok=yes; said=""
    WINEPREFIX=$PREFIX "$SERVER" -k >/dev/null 2>&1
    WINEPREFIX=$PREFIX run_timeout 30 "$SERVER" -w >/dev/null 2>&1

    # a launcher that ends at once, its game, and the session's own end
    log=$EVIDENCE_DIR/item24-own-end; rm -f "$log.game"
    WINEFSYNC=1 WINE_PROCESS_STATS=2 WINEPREFIX=$PREFIX run_timeout "$RUN_TIMEOUT" "$WINE" "$T/server_end_test.exe" 3 "$(winpath "$log.game")" \
        >"$log.out" 2>"$log.err" </dev/null
    WINEPREFIX=$PREFIX run_timeout 60 "$SERVER" -w >/dev/null 2>&1
    game=$(tr -d '\r' <"$log.game" 2>/dev/null)
    lines=$(grep -a -c 'the wineserver has ended' "$log.err")
    left=$(alive $(session_of "$log.err" | awk '{print $1}'))
    case $game in "server end: the game ran 3."*) ;; *) ok=no ;; esac
    [ "$lines" = 0 ] && [ -z "$left" ] || ok=no
    said="own end: '${game:-no word from the game}', $lines lines about the wineserver's end, left: ${left:-none};"

    # the wineserver killed, and told to end, 5 s into a game of a minute
    for signal in KILL TERM; do
        log=$EVIDENCE_DIR/item24-sig$signal; rm -f "$log.game"
        WINEFSYNC=1 WINEPREFIX=$PREFIX "$SERVER" -f -p >"$log.server" 2>&1 &
        server=$!
        nap 1
        WINEFSYNC=1 WINE_PROCESS_STATS=2 WINEPREFIX=$PREFIX run_timeout "$RUN_TIMEOUT" "$WINE" "$T/server_end_test.exe" 60 "$(winpath "$log.game")" \
            >"$log.out" 2>"$log.err" </dev/null
        nap 5
        session=$(session_of "$log.err")
        running=$(alive $(echo "$session" | awk '{print $1}'))
        game=$(alive $(pids_of "$session" server_end_test.exe))
        kill -$signal $server
        wait $server 2>/dev/null
        nap 3
        left=$(alive $running)
        n=$(echo $running | wc -w | tr -d ' ')
        # the game and at least services.exe, both winedevice.exe and plugplay.exe were there
        [ -n "$game" ] && [ "$n" -ge 5 ] && [ -z "$left" ] && [ ! -e "$log.game" ] \
            && grep -a -q "^Process: (server_end_test.exe, pid ${game% }, .*the wineserver has ended" "$log.err" || ok=no
        said="$said SIG$signal: $n processes, left after 3 s: ${left:-none}, $(grep -a -c 'the wineserver has ended' "$log.err") said why;"
        # what a failed run leaves is this session's own, and nothing else would end it
        [ -z "$left" ] || kill -KILL $left 2>/dev/null
    done

    # a plain kill and the process that looks for controllers
    log=$EVIDENCE_DIR/item24-plain-kill
    WINEFSYNC=1 WINE_PROCESS_STATS=2 WINEPREFIX=$PREFIX run_timeout "$RUN_TIMEOUT" "$WINE" "$T/server_end_test.exe" 30 'Z:\dev\null' \
        >"$log.out" 2>"$log.err" </dev/null
    nap 5
    devices=$(alive $(pids_of "$(session_of "$log.err")" winedevice.exe))
    [ -z "$devices" ] || kill $devices
    nap 2
    left=$(alive $devices)
    [ -n "$devices" ] && [ -z "$left" ] || ok=no
    said="$said a plain kill of winedevice.exe ($(echo $devices | wc -w | tr -d ' ') of them), left: ${left:-none}"
    WINEPREFIX=$PREFIX "$SERVER" -k >/dev/null 2>&1
    WINEPREFIX=$PREFIX run_timeout 30 "$SERVER" -w >/dev/null 2>&1
    [ $ok = yes ] && pass 24 "the wineserver's end: $said ($EVIDENCE_DIR/item24-*)" || fail 24 "the wineserver's end: $said ($EVIDENCE_DIR/item24-*)"
fi

if want 25; then
    log=$EVIDENCE_DIR/item25
    # 800 statements in the new pixel shader: its compile is then well over a slow frame's 50 ms
    winrun "$log" "$T/frame_cause_test.exe" frames=1500 every=250 lines=800
    verdict=$(/usr/bin/python3 -I - "$log.out" "$log.err" <<'EOF'
import re, sys
out, err = (open(p, errors="replace").read().replace("\r", "") for p in sys.argv[1:3])
truth = {m[1]: m[2] for m in re.finditer(r"^truth: frames? \d+.*?\): (\w+), (.*)$", out, re.M)}
slow = [m.groupdict() for m in re.finditer(
    r"DXGI: slow frame \(.*?\): (?P<ms>[\d.]+) ms: (?P<earlier>[\d.]+) ms for an earlier frame, (?P<waits>\d+) waits? for the GPU "
    r"\((?P<wait_ms>[\d.]+) ms\), (?P<flushes>\d+) query flush(?:es)?, commit [\d.]+ ms, rest (?P<rest>[\d.]+) ms; \d+ new pipelines?, "
    r"\d+ shaders? compiled(?:; the frame \d+ before: encoding (?P<encoding>[\d.]+) ms \((?P<pipeline_ms>[\d.]+) ms of it for "
    r"(?P<pipelines>\d+) pipelines?)?", err)]
said, ok = [], True
def check(name, good, text):
    global ok
    ok = ok and good
    said.append("%s%s: %s" % ("" if good else "NOT ", name, text))
sleep = float(re.match(r"([\d.]+) ms", truth.get("sleep", "0 ms"))[1])
rests = [float(s["rest"]) for s in slow if abs(float(s["rest"]) - sleep) <= 15]
check("sleep", sleep > 100 and len(rests) == 1, "%.1f ms, rest %s" % (sleep, rests))
waited = float(re.match(r"waited ([\d.]+) ms", truth.get("map", "waited 0 ms"))[1])
waits = [float(s["wait_ms"]) for s in slow if s["waits"] == "1"]
check("map", waited > 0 and len(waits) == 1 and abs(waits[0] - waited) <= 0.1 * waited, "%.1f ms, 1 wait for the GPU %s" % (waited, waits))
polls = int(re.match(r"(\d+) polls", truth.get("query", "0 polls"))[1])
flushes = [int(s["flushes"]) for s in slow if s["flushes"] != "0"]
check("query", polls > 0 and flushes == [polls], "%d polls, %s flushes" % (polls, flushes))
piped = [s for s in slow if s["pipelines"] == "1"]
check("shaders", "shaders" in truth and len(piped) == 1 and float(piped[0]["pipeline_ms"]) > 40
      and float(piped[0]["earlier"]) > 0.8 * float(piped[0]["ms"]),
      "a frame of %s ms waited %s ms for a frame that waited %s ms for 1 pipeline"
      % ((piped[0]["ms"], piped[0]["earlier"], piped[0]["pipeline_ms"]) if piped else ("no", "no", "no")))
m = re.search(r"DXGI: compiles of the last \d+ s \(.*?\): .*; so far (\d+) shaders? compiled, (\d+) from the shader cache, (\d+) pipelines?", err)
check("compiles", bool(m) and (m[1], m[3]) == ("4", "2"), "%s shaders, %s pipelines" % ((m[1], m[3]) if m else ("no", "no")))
m = re.search(r"DXGI: the GPU in the last \d+ s \(.*?\): busy [\d.]+ s of [\d.]+ s \((\d+)%\), ([\d.]+) ms a frame", err)
check("GPU", bool(m) and 0 < int(m[1]) <= 100, "%s%% busy, %s ms a frame" % ((m[1], m[2]) if m else ("no", "no")))
print(("ok " if ok else "bad ") + "; ".join(said))
EOF
)
    case $verdict in
        "ok "*) pass 25 "slow frames: ${verdict#ok } ($log.*)" ;;
        *) fail 25 "slow frames: ${verdict#bad } ($log.*)" ;;
    esac
fi

if want 26; then
    log=$EVIDENCE_DIR/item26
    MESA_SRC=${MESA_SRC:-$BUILD_ROOT/mesa-src}
    if ! "$MINGW_BIN/x86_64-w64-mingw32-clang" -O2 -Wall -I"$MESA_SRC/include" -o "$T/vk_pacing_test.exe" \
            "$SCRIPT_DIR/vk_pacing_test.c" -luser32 >"$log.build" 2>&1; then
        fail 26 "vk_pacing_test.c did not build: $(head -1 "$log.build" | cut -c1-120) ($log.build)"
    else
        WINEFSYNC=1 winrun "$log" "$T/vk_pacing_test.exe" mode=fifo show=0 secs=4 loads=2 slow=60:150
        truth=$(tr -d '\r' <"$log.out" | sed -n 's/^truth: frame [0-9]* (.*): sleep, \([0-9.]*\) ms$/\1/p' | head -1)
        line=$(grep -a '^Vulkan: slow frame ' "$log.err" | head -1)
        verdict=$(echo "$line" | perl -ne 'print((abs($1 - '"${truth:-0}"') <= 15 && $2 + $3 + $4 < 10) ? "ok" : "bad")
            if /: ([\d.]+) ms: \d+ submits? of \d+ command buffers?, ([\d.]+) ms in the driver.s submit, \d+ acquires? ([\d.]+) ms, present ([\d.]+) ms/')
        [ "$verdict" = ok ] && [ "$(grep -a -c '^Vulkan: slow frame ' "$log.err")" = 1 ] \
            && pass 26 "a sleep of ${truth} ms: '$(echo "$line" | cut -c1-200)' ($log.*)" \
            || fail 26 "a sleep of ${truth:-none} ms: '$(echo "$line" | cut -c1-200)' ($log.*)"
    fi
fi

if want 27; then
    ok=yes; lines=""
    for a in x86_64 i686; do
        log=$EVIDENCE_DIR/item27-$a
        winrun "$log" "$T/wm_video_test_$a.exe" "$(winpath "$T/wmv2_wma2.wmv")"; s=$?
        line=$(head -1 "$log.out" | tr -d '\r')
        good=$(echo "$line" | perl -ne 'print(($1 == 30 && $2 == 230400 && abs(hex($3) - 0x33) <= 6 && abs(hex($4) - 0x66) <= 6
                                                && abs(hex($5) - 0xcc) <= 6 && $6 > 0) ? "yes" : "no")
            if /video (\d+) samples \((\d+) bytes at most, centre ([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})\), audio (\d+) samples/')
        [ $s -eq 0 ] && [ "$good" = yes ] || ok=no
        lines="$lines $a: '${line:-no line, exit $s}'"
    done
    [ $ok = yes ] && pass 27 "Windows Media video:$lines ($EVIDENCE_DIR/item27-*)" || fail 27 "Windows Media video:$lines ($EVIDENCE_DIR/item27-*)"
fi

########################################################################
# 28. Steam's overlay library: which programs load it, when, and what they then call of it
########################################################################
if want 28; then
    log=$EVIDENCE_DIR/item28
    game=$EVIDENCE_DIR/item28-game       # a game's folder
    other=$EVIDENCE_DIR/item28-other     # a folder that is not the game's
    fake="$EVIDENCE_DIR/item28 steam/gameoverlayrenderer.dylib"    # a path with a space in it, as Steam's is
    MESA_SRC=${MESA_SRC:-$BUILD_ROOT/mesa-src}
    mkdir -p "$game" "$other" "$(dirname "$fake")"
    rm -f "$log".?.txt "$log".??.txt "$log".???.txt
    if ! clang -dynamiclib -O1 -Wall -fno-objc-arc -o "$fake" "$SCRIPT_DIR/fake_overlay.m" -framework AppKit -framework Metal -framework QuartzCore >"$log.build" 2>&1 \
        || ! "$MINGW_BIN/x86_64-w64-mingw32-clang" -O2 -Wall -I"$MESA_SRC/include" -o "$game/vk_pacing_test.exe" \
            "$SCRIPT_DIR/vk_pacing_test.c" -luser32 >>"$log.build" 2>&1; then
        fail 28 "the stand-in library or vk_pacing_test.c did not build: $(head -1 "$log.build" | cut -c1-120) ($log.build)"
    else
        cp "$game/vk_pacing_test.exe" "$other/vk_pacing_test.exe"
        # run28 NAME FOLDER: the program from that folder, with Wine's own programs started anew so
        # that they get the same settings; the stand-in's lines go to $log.NAME.txt
        run28() {
            WINEPREFIX=$PREFIX "$SERVER" -k >/dev/null 2>&1
            FAKE_OVERLAY_LOG="$log.$1.txt" winrun "$log.$1" "$2/vk_pacing_test.exe" mode=fifo show=0 secs=1
        }
        # how many of the stand-in's lines, and of the driver's in the log, match (no file: none)
        count28() { local n; n=$(grep -a -c "$2" "$log.$1.txt" 2>/dev/null) || true; echo "${n:-0}"; }
        said28() { local n; n=$(grep -a -c "^Overlay: (vk_pacing_test.exe, pid [0-9]*): $2" "$log.$1.err" 2>/dev/null) || true; echo "${n:-0}"; }
        bad=""
        # a: in the game's folder
        WINE_STEAM_OVERLAY=$fake WINE_STEAM_OVERLAY_DIR="$(winpath "$game")\\" run28 a "$game" || bad="$bad a:exit"
        [ "$(count28 a '^loaded ')" = 1 ] && [ "$(count28 a '^loaded pid=[0-9]* main=1 app=0$')" = 1 ] || bad="$bad a:load"
        [ "$(count28 a '^run_in_mode pid=[0-9]* main=1 mode=WineSteamOverlayStart$')" = 1 ] || bad="$bad a:start-up"
        [ "$(said28 a "Valve's library loaded in [0-9]* ms, 3 of 3 hooks\$")" = 1 ] || bad="$bad a:line"
        # b: outside it
        WINE_STEAM_OVERLAY=$fake WINE_STEAM_OVERLAY_DIR="$(winpath "$game")\\" run28 b "$other" || bad="$bad b:exit"
        [ "$(count28 b '^loaded ')" = 0 ] && [ "$(said28 b '')" = 0 ] || bad="$bad b:loaded-outside-the-folder"
        # c: no folder named: the program, and none of Wine's own
        WINE_STEAM_OVERLAY=$fake run28 c "$other" || bad="$bad c:exit"
        [ "$(count28 c '^loaded ')" = 1 ] || bad="$bad c:$(count28 c '^loaded ')-loads"
        # d: not asked for
        run28 d "$game" || bad="$bad d:exit"
        [ "$(count28 d '^loaded ')" = 0 ] && [ "$(said28 d '')" = 0 ] || bad="$bad d:loaded-unasked"
        # e: a library that is not there
        WINE_STEAM_OVERLAY="$EVIDENCE_DIR/item28 steam/no-such.dylib" run28 e "$game" || bad="$bad e:exit"
        [ "$(said28 e "Valve's library not loaded: ")" = 1 ] || bad="$bad e:line"
        # f: without the start-up call
        WINE_STEAM_OVERLAY=$fake WINE_STEAM_OVERLAY_ANNOUNCE=0 run28 f "$game" || bad="$bad f:exit"
        [ "$(count28 f '^loaded ')" = 1 ] && [ "$(count28 f '^run_in_mode ')" = 0 ] || bad="$bad f:start-up"
        # and what steamplay-run.sh takes from Steam's list
        eval "$(sed -n '/^overlay_library() {/,/^}/p' "$SCRIPT_DIR/../steamplay-run.sh")"
        [ "$(STEAM_DYLD_INSERT_LIBRARIES="/a b/steamloader.dylib:$fake" overlay_library)" = "$fake" ] || bad="$bad choice:both"
        [ "$(STEAM_DYLD_INSERT_LIBRARIES="$fake" overlay_library)" = "$fake" ] || bad="$bad choice:alone"
        STEAM_DYLD_INSERT_LIBRARIES="" overlay_library >/dev/null && bad="$bad choice:empty"
        STEAM_DYLD_INSERT_LIBRARIES="/a b/steamloader.dylib" overlay_library >/dev/null && bad="$bad choice:loader-only"
        STEAM_DYLD_INSERT_LIBRARIES="/a b/steamloader.dylib:/a b/gameoverlayrenderer.dylib" overlay_library >/dev/null && bad="$bad choice:missing-file"
        # the colours of a 10-bit swap chain, whose layer gets another format with a library named:
        # pixel28 NAME: "<format> <red> <green> <blue>" of the third frame the stand-in read
        pixel28() { sed -n 's/^pixel pid=[0-9]* frame=3 format=\([0-9]*\) r=\([0-9.]*\) g=\([0-9.]*\) b=\([0-9.]*\)$/\1 \2 \3 \4/p' "$log.$1.txt" 2>/dev/null | head -1; }
        near28() { perl -e '@a = split " ", $ARGV[0]; @b = split " ", $ARGV[1]; exit(!(@a == 4 && @b == 4 && $a[0] == $ARGV[2] && $b[0] == $ARGV[3]
                                && abs($a[1] - $b[1]) <= 0.02 && abs($a[2] - $b[2]) <= 0.02 && abs($a[3] - $b[3]) <= 0.02))' "$1" "$2" "$3" "$4"; }
        cp "$T/frame_cause_test.exe" "$game/frame_cause_test.exe"
        for bits in 8 10; do
            WINEPREFIX=$PREFIX "$SERVER" -k >/dev/null 2>&1
            WINE_STEAM_OVERLAY=$fake FAKE_OVERLAY_PIXEL=3 FAKE_OVERLAY_LOG="$log.d$bits.txt" \
                winrun "$log.d$bits" "$game/frame_cause_test.exe" show=0 frames=120 every=1000000 bits=$bits salt=1234abcd || bad="$bad d3d11-$bits:exit"
            WINE_STEAM_OVERLAY=$fake FAKE_OVERLAY_PIXEL=3 FAKE_OVERLAY_LOG="$log.v$bits.txt" \
                winrun "$log.v$bits" "$game/vk_pacing_test.exe" mode=fifo show=0 secs=1 bits=$bits || bad="$bad vulkan-$bits:exit"
        done
        near28 "$(pixel28 d8)" "$(pixel28 d10)" 80 94 || bad="$bad d3d11-colours:'$(pixel28 d8)'/'$(pixel28 d10)'"
        near28 "$(pixel28 v8)" "$(pixel28 v10)" 80 94 || bad="$bad vulkan-colours:'$(pixel28 v8)'/'$(pixel28 v10)'"
        line=$(grep -a '^Overlay: ' "$log.a.err" | head -1)
        [ -z "$bad" ] && pass 28 "overlay library: loaded once in the game's program, on the main thread, before the application object; '$line'; not outside the game's folder, not in Wine's own programs, not unasked; a 10-bit swap chain's colours as an 8-bit one's (Direct3D 11 '$(pixel28 d10)', Vulkan '$(pixel28 v10)') ($log.*)" \
            || fail 28 "overlay library:$bad ($log.*)"
    fi
fi

########################################################################
# 29. The wineserver's answers while the processor is busy with threads above the default priority
########################################################################
if want 29; then
    log=$EVIDENCE_DIR/item29
    # a server of each kind: it takes its priority as it starts
    WINEPREFIX=$PREFIX "$SERVER" -k >/dev/null 2>&1
    winrun "$log.raised" "$T/server_latency_test.exe"; s=$?
    WINEPREFIX=$PREFIX "$SERVER" -k >/dev/null 2>&1
    WINESERVER_PRIORITY=0 winrun "$log.default" "$T/server_latency_test.exe"
    WINEPREFIX=$PREFIX "$SERVER" -k >/dev/null 2>&1
    line=$(head -1 "$log.raised.out" | tr -d '\r')
    before=$(head -1 "$log.default.out" | tr -d '\r' | sed 's/^.*them: //')
    verdict=$(echo "$line" | perl -ne 'print(($1 < 1000 && $2 < 2) ? "ok" : "bad") if /99% ([\d.]+) us, worst [\d.]+ ms, ([\d.]+) s in all/')
    [ $s -eq 0 ] && [ "$verdict" = ok ] && pass 29 "'$line'; at the default priority: $before ($log.*)" \
        || fail 29 "'${line:-no line, exit $s}'; at the default priority: $before ($log.*)"
fi

if want 30; then
    log=$EVIDENCE_DIR/item30
    # the port of a run before must not be taken for this server's, which writes its own a moment
    # after it is started
    rm -f "$log.port"
    /usr/bin/python3 -I "$SCRIPT_DIR/slow_upload_server.py" 300000 300000 5 2500000 >"$log.port" 2>"$log.server" &
    upload_server=$!
    n=0; until [ -s "$log.port" ]; do n=$((n + 1)); [ $n -gt 50 ] && break; nap 0.1; done
    lines=""; ok=yes
    for a in x86_64 i686; do
        winrun "$log-$a" "$T/sock_upload_test_$a.exe" "$(head -1 "$log.port")" 2500000 0
        line=$(head -1 "$log-$a.out" | tr -d '\r')
        case $line in "done mode 0: sent 2500000 "*"answer OK 2500000") ;; *) ok=no ;; esac
        lines="$lines $a: '${line:-no line: the program ended while it sent}'"
    done
    kill $upload_server 2>/dev/null; wait $upload_server 2>/dev/null
    [ $ok = yes ] && pass 30 "sock_upload_test$lines ($log-*)" || fail 30 "sock_upload_test$lines ($log-*)"
fi

want 31 && two_arch 31 x87_regs_test '^x87 regs: 112 checks, 0 wrong'

if want 32; then
    log=$EVIDENCE_DIR/item32
    MESA_SRC=${MESA_SRC:-$BUILD_ROOT/mesa-src}
    if ! "$MINGW_BIN/x86_64-w64-mingw32-clang" -O2 -Wall -I"$MESA_SRC/include" -o "$T/vk_helper_test.exe" \
            "$SCRIPT_DIR/vk_helper_test.c" >"$log.build" 2>&1; then
        fail 32 "vk_helper_test.c did not build: $(head -1 "$log.build" | cut -c1-120) ($log.build)"
    else
        winrun "$log" "$T/vk_helper_test.exe"; s=$?
        line=$(tr -d '\r' <"$log.out" | grep '^vk helper: [0-9]* cases' | head -1)
        bad=$(tr -d '\r' <"$log.out" | grep -E '^vk helper: (pixels|ballot)' | grep -v -E ' 0 wrong | 0 not in their own ballot, 0 led from another tile$' | head -1)
        [ $s -eq 0 ] && [ "$line" = "vk helper: 8 cases, 0 wrong" ] \
            && pass 32 "'$line' ($log.out)" \
            || fail 32 "'${line:-no result, exit $s}' ${bad:+first wrong: '$bad' }($log.out)"
    fi
fi

if want 11; then
    bad=""; n=0
    for f in $(git -C "$WINE_DIR" diff --name-only "$WINE_WAVE_BASE" HEAD); do
        case " $WAVE_FILES " in *" $f "*) ;; *) bad="$bad wine:$f" ;; esac
    done
    for f in $WAVE_FILES; do
        if [ "$f" = configure.ac ]; then
            # configure.ac is no C: every line it gained must be about the macOS arm64 define
            other=$(git -C "$WINE_DIR" diff -U0 "$WINE_WAVE_BASE" HEAD -- "$f" | grep '^+[^+]' \
                | grep -v -E 'wine_macos_aarch64_cflags|WINE_MACOS_AARCH64|darwin\*-aarch64|^\+case "\$host_os-\$HOST_ARCH" in$|^\+(dnl|\s*esac|\s*then|\s*fi)\b|^\+\s*$')
            [ -z "$other" ] || bad="$bad unguarded:$f"
        else
            a=$(git -C "$WINE_DIR" show "$WINE_WAVE_BASE:$f" | unifdef -U__APPLE__ -UWINE_MACOS_AARCH64 2>/dev/null | shasum)
            b=$(git -C "$WINE_DIR" show "HEAD:$f" | unifdef -U__APPLE__ -UWINE_MACOS_AARCH64 2>/dev/null | shasum)
            [ "$a" = "$b" ] || bad="$bad unguarded:$f"
        fi
        n=$((n + $(git -C "$WINE_DIR" diff "$WINE_WAVE_BASE" HEAD -- "$f" | grep -c '^+[^+]')))
    done
    for f in $(git -C "$PROTON_DIR" diff --name-only "$SUPER_WAVE_BASE" HEAD | grep -v '^macos/'); do
        # Protium's own project files are built into nothing: the README, contributing guide and
        # issue template GitHub shows, the changelog, the licenses, and which Wine the wine submodule is
        case $f in .github/*|.githooks/*|CHANGELOG.md|LICENSE|LICENSE.protium|.gitignore|.gitmodules|wine) continue ;; esac
        case " $SUPER_FILES " in
            *" $f "*) a=$(git -C "$PROTON_DIR" show "$SUPER_WAVE_BASE:$f" | unifdef -U__APPLE__ 2>/dev/null | shasum)
                      b=$(git -C "$PROTON_DIR" show "HEAD:$f" | unifdef -U__APPLE__ 2>/dev/null | shasum)
                      [ "$a" = "$b" ] || bad="$bad unguarded:$f" ;;
            *) bad="$bad super:$f" ;;
        esac
    done
    [ -z "$bad" ] && pass 11 "$n lines added in $WAVE_FILES since $WINE_WAVE_BASE and the two lsteamclient files, all gone with __APPLE__ and WINE_MACOS_AARCH64 undefined (configure.ac: only the define)" \
        || fail 11 "$bad"
fi

if want 33; then
    app=${LOADER_APP:-$INSTALL_DIR/lib/wine/aarch64-unix/wine.app}
    # LaunchServices keeps the path with links resolved (~/projects can be a link to a disk)
    app=$(cd "$app" && pwd -P)
    lsregister=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
    out=$EVIDENCE_DIR/item33-launchservices.txt
    "$lsregister" -f "$app"
    # the record of this path that LaunchServices made last (the highest unit number)
    "$lsregister" -dump 2>/dev/null | awk -v path="$app" '
        /^-{20,}/ { if (keep) last = rec; rec = ""; keep = 0; next }
        { rec = rec $0 "\n" }
        $1 == "path:" && index($0, path " (") { keep = 1 }
        END { if (keep) last = rec; printf "%s", last }' >"$out"
    name=$(sed -n 's/^name: *//p' "$out" | head -1)
    shown=$(sed -n 's/^displayName: *//p' "$out" | head -1)
    id=$(sed -n 's/^identifier: *//p' "$out" | head -1)
    icon=$(sed -n 's/^icons: *//p' "$out" | head -1)
    width=0
    [ -n "$icon" ] && [ -f "$app/$icon" ] && width=$(sips -g pixelWidth "$app/$icon" 2>/dev/null | awk '/pixelWidth/ { print $2 }')
    signed=$(codesign --verify --strict "$app" 2>&1 && echo valid)
    if [ "$name" = Protium ] && [ "$shown" = Protium ] && [ "${width:-0}" -ge 512 ] \
       && [ "$id" = com.redshot.proton.wine ] && [ "$signed" = valid ]; then
        pass 33 "LaunchServices: name $name, display name $shown, icon $icon (${width} px), id $id, signature valid ($out)"
    else
        fail 33 "LaunchServices: name '${name}', display name '${shown}', icon '${icon:-none}' (${width:-0} px), id '${id}', signature: ${signed:-none} ($out)"
    fi
fi

if want 35; then
    log=$EVIDENCE_DIR/item35
    MESA_SRC=${MESA_SRC:-$BUILD_ROOT/mesa-src}
    if ! "$MINGW_BIN/x86_64-w64-mingw32-clang" -O2 -Wall -I"$MESA_SRC/include" -o "$T/vk_loop_reg_test.exe" \
            "$SCRIPT_DIR/vk_loop_reg_test.c" >"$log.build" 2>&1; then
        fail 35 "vk_loop_reg_test.c did not build: $(head -1 "$log.build" | cut -c1-120) ($log.build)"
    else
        MESA_KK_DEBUG=msl MESA_SHADER_CACHE_DISABLE=true winrun "$log" "$T/vk_loop_reg_test.exe"; s=$?
        line=$(tr -d '\r' <"$log.out" | grep '^loop test: [0-9]* cases' | head -1)
        msl=$(python3 "$SCRIPT_DIR/msl_loop_check.py" "$log.err"); m=$?
        [ $s -eq 0 ] && [ "$line" = "loop test: 3 cases, 0 wrong" ] && [ $m -eq 0 ] \
            && pass 35 "'$line', '$msl' ($log.out)" \
            || fail 35 "'${line:-no result, exit $s}', '$msl' ($log.out, $log.err)"
    fi
fi

if want 12 && needs_unlocked 12; then
    # in check-wave4.sh's own evidence folder: its test programs are compiled by its build step,
    # which this check's build step runs there
    R=$BUILD_ROOT/evidence/wave4
    CHECK_ITEMS="1 2 3 4 5 6 7 8 9 10 11" LOADER_PROFILE=$LOADER_PROFILE \
        "$PROTON_DIR/macos/tests/check-wave4.sh" >"$EVIDENCE_DIR/regression-wave4.out" 2>&1
    if [ -s "$R/check-summary.txt" ] && ! grep -q '^FAIL' "$R/check-summary.txt"; then
        pass 12 "check-wave4.sh: no FAIL ($R/check-summary.txt)"
    else
        fail 12 "check-wave4.sh: $(grep '^FAIL' "$R/check-summary.txt" 2>/dev/null | cut -c1-80 | paste -sd';' -) ($R)"
    fi
fi

todo "AV1 video, OpenGL above 2.1 and Proton's fullscreen hack, and the cursor once stuck in IRON NEST have no items yet; Wave 5 is not done"

echo
echo "== summary"
printf '%s\n' "${RESULTS[@]}" | tee "$EVIDENCE_DIR/check-summary.txt"
[ $FAILED -eq 1 ] && exit 1
[ $TODO -eq 1 ] && exit 3
exit 0
