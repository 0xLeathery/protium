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
# Prints PASS or FAIL per case; exit status 1 when one failed.
#
# Environment overrides: BUILD_ROOT, MESA_GL_DIST, MESA_DIST, VULKAN_DIST.

set -u
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
BUILD_ROOT=${BUILD_ROOT:-$HOME/projects/proton-macos-build}
GL_DIST=${MESA_GL_DIST:-$BUILD_ROOT/mesa-gl-dist}
MESA_DIST=${MESA_DIST:-$BUILD_ROOT/mesa-dist}
VULKAN_DIST=${VULKAN_DIST:-$BUILD_ROOT/vulkan-dist}
ICD=$MESA_DIST/share/vulkan/icd.d/kosmickrisp_mesa_icd.aarch64.json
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
exit $FAILED
