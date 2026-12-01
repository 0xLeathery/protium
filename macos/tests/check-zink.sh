#!/bin/bash
#
# Checks what OpenGL Mesa's EGL gives on this Mac through Zink and KosmicKrisp: the libraries
# "MESA_GL=1 macos/build-mesa.sh" builds, with the Vulkan loader of macos/build-vulkan.sh and
# the driver of macos/build-mesa.sh.
#
#   macos/tests/check-zink.sh
#
# It builds macos/tests/egl_probe.c, a native program, and runs it. No Wine and no window: the
# program draws into a framebuffer object and reads the colours back. What it prints is kept in
# $BUILD_ROOT/evidence/zink/probe.log.
#   probe          the program ran and at least one kind of context drew rightly
#   default        the context EGL gives when asked for nothing in particular
#   core           the newest core profile context, 3.3 or newer (what Proton's fullscreen
#                  scaling asks for)
#   compatibility  the newest compatibility profile context, 3.3 or newer (what games written
#                  for old OpenGL that use newer parts of it ask for)
#
# Then the same under Wine. The installed Wine ($INSTALL_DIR, what macos/bundle-wine.sh made) is
# checked as it is when it carries Mesa's EGL, which it does when Wine was built with EGL_DIST
# (macos/build-wine.sh). The check runs Windows programs in a copy of Wave 5's prefix, 64-bit
# and 32-bit, with WINE_USE_EGL=1, the switch a game's page in Protium's window sets. None shows
# a window.
# A change to Wine can be tried before it is installed: EGL_BUILD_DIR names a Wine tree built
# with EGL (its win32u.so and winemac.so are enough, and its ntdll.so is taken too when it has
# one), e.g.
#   WINE_ORIGIN=<a working copy of Wine> SRC_DIR=$BUILD_ROOT/wine-egl-src \
#   BUILD_DIR=$BUILD_ROOT/wine-arm64ec-egl PE_MODE=msvc WINE_ARCHS=arm64ec,aarch64,i386 \
#   VULKAN_DIST=$BUILD_ROOT/vulkan-dist EGL_DIST=$BUILD_ROOT/mesa-gl-dist \
#   MAKE_TARGETS="dlls/win32u/win32u.so dlls/winemac.drv/winemac.so" macos/build-wine.sh
# The check then copies the installed Wine to $EGL_RUNTIME, puts those libraries and the EGL
# libraries into the copy, and runs the programs with the copy.
#   wine-apple     without WINE_USE_EGL it still gives macOS's own OpenGL
#   wine-egl       opengl_test.exe: the context WGL gives by default is Zink's and draws rightly
#   wine-profiles  opengl_profile_test.exe: a 3.3 core and a 4.5 compatibility context, each
#                  with a GLSL 3.30 shader
#   wine-window    opengl_window_test.exe: the window's own buffers, through the EGL surface
#                  winemac makes on the window's Metal layer: 60 frames read back before each
#                  swap, then the same in the window made larger. (With macOS's OpenGL a
#                  hidden window has no surface, so this one has no counterpart there.)
#   wine-log       what Wine wrote in the log of that program: what draws for it ("OpenGL: draws
#                  with") and its frame times ("OpenGL: frame times"), which a game's log is read
#                  for afterwards
#   wine-draws     opengl_draw_bench.exe: many small draws of each kind of primitive, as an old
#                  game draws sprites. Each kind reads back rightly, and a quad or a fan costs
#                  no more than three times a triangle list: Zink hands both to the driver as
#                  triangle lists (macos/patches/mesa/0006), where they cost six times as much
#                  before.
# Prints PASS, FAIL or SKIP per case; exit status 1 when one failed.
#
# Environment overrides: BUILD_ROOT, MESA_GL_DIST, MESA_DIST, VULKAN_DIST, EGL_BUILD_DIR,
# INSTALL_DIR, EGL_RUNTIME, TOOLCHAIN_DIR.

set -u
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
BUILD_ROOT=${BUILD_ROOT:-$HOME/projects/proton-macos-build}
GL_DIST=${MESA_GL_DIST:-$BUILD_ROOT/mesa-gl-dist}
MESA_DIST=${MESA_DIST:-$BUILD_ROOT/mesa-dist}
VULKAN_DIST=${VULKAN_DIST:-$BUILD_ROOT/vulkan-dist}
ICD=$MESA_DIST/share/vulkan/icd.d/kosmickrisp_mesa_icd.aarch64.json
EGL_BUILD_DIR=${EGL_BUILD_DIR:-}
INSTALL_DIR=${INSTALL_DIR:-$BUILD_ROOT/install-aarch64}
EGL_RUNTIME=${EGL_RUNTIME:-$BUILD_ROOT/install-aarch64-egl}     # only with EGL_BUILD_DIR
TOOLCHAIN_DIR=${TOOLCHAIN_DIR:-$HOME/projects/proton-macos-toolchain/llvm-mingw-20261020-ucrt-macos-universal}
WAVE5_PREFIX=$BUILD_ROOT/evidence/wave5/prefix
E=$BUILD_ROOT/evidence/zink

FAILED=0
pass() { echo "PASS  $1: $2"; }
fail() { echo "FAIL  $1: $2"; FAILED=1; }
die() { echo "check-zink.sh: error: $*" >&2; exit 1; }

[ -f "$GL_DIST/lib/libEGL.1.dylib" ] || die "no $GL_DIST/lib/libEGL.1.dylib: run MESA_GL=1 macos/build-mesa.sh"
[ -f "$ICD" ] || die "no $ICD: run macos/build-mesa.sh"
[ -f "$VULKAN_DIST/lib/libvulkan.1.dylib" ] || die "no $VULKAN_DIST/lib/libvulkan.1.dylib: run macos/build-vulkan.sh"
mkdir -p "$E"

# The program finds libEGL by the name it was linked with, which is relative to the library, so
# by the search path given here; Zink finds the Vulkan loader the same way.
/usr/bin/clang -O1 -Wall -Werror -arch arm64 -I"$GL_DIST/include" -o "$E/egl_probe" "$SCRIPT_DIR/egl_probe.c" \
    -L"$GL_DIST/lib" -lEGL -Wl,-rpath,"$GL_DIST/lib" -Wl,-rpath,"$VULKAN_DIST/lib" 2>"$E/compile.log" \
    || die "egl_probe.c did not compile, see $E/compile.log"
# only our driver, whatever else this Mac has installed
VK_DRIVER_FILES=$ICD VK_ICD_FILENAMES=$ICD DYLD_LIBRARY_PATH="$GL_DIST/lib" "$E/egl_probe" >"$E/probe.log" 2>&1
status=$?

result=$(grep '^RESULT ' "$E/probe.log" | tail -1)
[ $status -eq 0 ] && pass probe "${result#RESULT }" || fail probe "exit status $status: ${result:-$(tail -1 "$E/probe.log")}"
for kind in default core compatibility; do
    line=$(grep "^context $kind" "$E/probe.log" | tail -1)
    version=$(echo "$line" | sed -nE 's/^context [a-z]+( \(asked for [0-9.]+\))?: ([0-9]+)\.([0-9]+).*/\2 \3/p')
    said=$(echo "$line" | sed -E 's/^context [a-z]+( \(asked for [0-9.]+\))?: //; s/;.*//')
    if [ -z "$version" ]; then
        fail $kind "${line:-no line for it}"
    elif ! echo "$line" | grep -q '  OK$'; then
        fail $kind "drew wrongly: $line"
    elif [ $kind != default ] && [ $((${version% *} * 10 + ${version#* })) -lt 33 ]; then
        fail $kind "older than 3.3: $said"
    else
        pass $kind "$said"
    fi
done

########################################################################
# Under Wine
########################################################################
skip() { echo "SKIP  $1: $2"; }
[ -x "$INSTALL_DIR/bin/wine" ] || { skip wine "no installed Wine in $INSTALL_DIR"; exit $FAILED; }
[ -d "$WAVE5_PREFIX" ] || { skip wine "no prefix to copy in $WAVE5_PREFIX (macos/tests/check-wave5.sh makes it)"; exit $FAILED; }
if [ -z "$EGL_BUILD_DIR" ]; then
    # the installed Wine itself
    [ -e "$INSTALL_DIR/lib/wine/aarch64-unix/libEGL.1.dylib" ] \
        || { skip wine "the Wine in $INSTALL_DIR was built without EGL, and EGL_BUILD_DIR names no tree that was"; exit $FAILED; }
    EGL_RUNTIME=$INSTALL_DIR
else
    new_so=$EGL_BUILD_DIR/dlls/win32u/win32u.so
    [ -f "$new_so" ] && [ -f "$EGL_BUILD_DIR/dlls/winemac.drv/winemac.so" ] || die "no win32u.so and winemac.so in $EGL_BUILD_DIR"
    grep -q '^#define SONAME_LIBEGL' "$EGL_BUILD_DIR/include/config.h" || die "$EGL_BUILD_DIR was configured without EGL"
    [ "$EGL_RUNTIME" != "$INSTALL_DIR" ] || die "EGL_RUNTIME is the installed Wine: with EGL_BUILD_DIR the check needs a copy to put libraries into"

    # The copy of the installed Wine, made again when the installed one is newer; the libraries go
    # into it every time.
    unixdir=$EGL_RUNTIME/lib/wine/aarch64-unix
    if [ ! -f "$EGL_RUNTIME/.check-zink" ] || [ "$INSTALL_DIR/lib/wine/aarch64-unix/ntdll.so" -nt "$EGL_RUNTIME/.check-zink" ]; then
        case "$EGL_RUNTIME" in "$BUILD_ROOT"/?*) ;; *) die "EGL_RUNTIME ($EGL_RUNTIME) is not below $BUILD_ROOT" ;; esac
        rm -rf "$EGL_RUNTIME" "$E/prefix"
        cp -Rc "$INSTALL_DIR" "$EGL_RUNTIME" || die "could not copy $INSTALL_DIR"
        touch "$EGL_RUNTIME/.check-zink"
    fi
    # put DIR FILE...: each file into DIR under its own name, by a rename, so that a game running from
    # the copy keeps the library it loaded; one that is there already and the same is left alone
    put() {
        local dir=$1 f; shift
        for f; do
            cmp -s "$f" "$dir/${f##*/}" && continue
            cp "$f" "$dir/${f##*/}.new" && mv -f "$dir/${f##*/}.new" "$dir/${f##*/}" || return 1
        done
    }
    put "$unixdir" "$new_so" "$EGL_BUILD_DIR/dlls/winemac.drv/winemac.so" || die "could not put the new libraries into $unixdir"
    [ ! -f "$EGL_BUILD_DIR/dlls/ntdll/ntdll.so" ] || put "$unixdir" "$EGL_BUILD_DIR/dlls/ntdll/ntdll.so" || die "could not put ntdll.so into $unixdir"
    # as macos/bundle-wine.sh places a host library: in lib/external, with a link where win32u looks
    put "$EGL_RUNTIME/lib/external" "$GL_DIST/lib/libEGL.1.dylib" "$GL_DIST"/lib/libgallium-*.dylib || die "could not copy the EGL libraries"
    ln -sf ../../external/libEGL.1.dylib "$unixdir/libEGL.1.dylib"
fi
# a prefix that another Wine ran in last is made again
[ "$(cat "$E/prefix/.check-zink-runtime" 2>/dev/null)" = "$EGL_RUNTIME" ] || rm -rf "$E/prefix"
[ -d "$E/prefix" ] || { cp -Rc "$WAVE5_PREFIX" "$E/prefix" && echo "$EGL_RUNTIME" >"$E/prefix/.check-zink-runtime"; } || die "could not copy $WAVE5_PREFIX"

T=$E/programs
mkdir -p "$T"
: >"$T/build.log"
for a in x86_64 i686; do
    for name in opengl_test opengl_profile_test opengl_window_test opengl_draw_bench; do
        "$TOOLCHAIN_DIR/bin/$a-w64-mingw32-clang" -O2 -Wall -o "$T/${name}_$a.exe" "$SCRIPT_DIR/$name.c" -lopengl32 -lgdi32 -luser32 \
            >>"$T/build.log" 2>&1 || die "$name.c did not compile for $a, see $T/build.log"
    done
done
run_timeout() {
    local t=$1; shift
    perl -e 'my $t = shift; my $pid = fork; die "fork: $!" unless defined $pid;
             if (!$pid) { exec @ARGV or die "exec: $!" }
             $SIG{ALRM} = sub { kill "KILL", $pid }; alarm $t; waitpid $pid, 0;
             exit((($? & 127) == 9) ? 142 : ($? & 127) ? 128 + ($? & 127) : $? >> 8)' "$t" "$@"
}
# winrun CASE EGL exe: the program's output to $E/CASE-<arch>.out
winrun() {
    local log=$E/$1-$4 egl=$2
    WINEPREFIX=$E/prefix WINEDLLOVERRIDES="mscoree,mshtml=" WINE_USE_EGL=$egl \
        run_timeout 120 "$EGL_RUNTIME/bin/wine" "$T/$3_$4.exe" >"$log.out" 2>"$log.err" </dev/null
}
unset VK_DRIVER_FILES VK_ICD_FILENAMES VK_ADD_DRIVER_FILES WINEDEBUG
# two_arch CASE EGL program pattern
two_arch() {
    local a lines="" ok=yes
    for a in x86_64 i686; do
        winrun "$1" "$2" "$3" $a
        grep -Eq "$4" "$E/$1-$a.out" || ok=no
        lines="$lines $a: '$(tail -1 "$E/$1-$a.out")'"
    done
    [ $ok = yes ] && pass "$1" "$3$lines" || fail "$1" "$3$lines ($E/$1-*)"
}
two_arch wine-apple 0 opengl_test 'version "2\.1 .*pixel 3366cc'
two_arch wine-egl 1 opengl_test 'renderer "zink .*version "4\.[0-9] \(Compatibility Profile\).*pixel 3366cc'
two_arch wine-profiles 1 opengl_profile_test '^result: 2 of 2'
two_arch wine-window 1 opengl_window_test '^result: ok'
# what Wine says in the log of an OpenGL program: what draws for it, and its frames
log_ok=yes
for a in x86_64 i686; do
    grep -q '^OpenGL: draws with (opengl_window_test.*): zink .*OpenGL 4\.' "$E/wine-window-$a.err" \
        && grep -q '^OpenGL: frame times (opengl_window_test.*): 1[0-9][0-9] frames in ' "$E/wine-window-$a.err" || log_ok=no
done
[ $log_ok = yes ] && pass wine-log "$(grep -h '^OpenGL: frame times' "$E/wine-window-i686.err" | tail -1)" \
    || fail wine-log "no \"OpenGL: draws with\" or \"OpenGL: frame times\" line of opengl_window_test ($E/wine-window-*.err)"
# us a draw of quads and of a fan against triangles, per architecture
draws_ok=yes draws_said=""
for a in x86_64 i686; do
    winrun wine-draws 1 opengl_draw_bench $a
    said=$(awk '/^draw-bench [a-z]+: [0-9]+ frames/ { us[$2] = $(NF - 3) } /^result: ok/ { ok = 1 }
                END { printf "triangles %s quads %s fan %s us a draw", us["triangles:"], us["quads:"], us["fan:"]
                      exit !(ok && us["triangles:"] > 0 && us["quads:"] <= 3 * us["triangles:"] && us["fan:"] <= 3 * us["triangles:"]) }' "$E/wine-draws-$a.out") || draws_ok=no
    draws_said="$draws_said $a: $said;"
done
[ $draws_ok = yes ] && pass wine-draws "opengl_draw_bench$draws_said" || fail wine-draws "opengl_draw_bench$draws_said ($E/wine-draws-*)"
WINEPREFIX=$E/prefix "$EGL_RUNTIME/bin/wineserver" -k >/dev/null 2>&1
exit $FAILED
