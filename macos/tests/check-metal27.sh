#!/bin/bash
# Run on macOS 27 with the G7 experimental driver and Vulkan include directory.
set -euo pipefail
driver=${1:?supply the experimental KosmicKrisp dylib}
include=${2:?supply the Vulkan include directory}
if [ "$(sw_vers -productVersion | cut -d. -f1)" -lt 27 ]; then
    echo 'This probe requires the macOS 27 per-device compiler' >&2
    exit 1
fi
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
clang -O2 -Wall -I "$include" "$(dirname "$0")/vk_loop_scope_test.c" -o "$root/probe"
probe() {
    env -i HOME="$root" TMPDIR="$root" PATH=/usr/bin:/bin \
        MESA_SHADER_CACHE_DIR="$root/mesa" "$@" "$root/probe" "$driver" >"$root/result" 2>"$root/log"
    grep -Fx 'vk loop scope: 3 cases, 0 wrong' "$root/result"
}
probe
if grep -Fq 'Metal archive' "$root/log"; then
    echo 'Unexpected archive without opt-in' >&2
    exit 1
fi
touch "$root/file"
probe KK_METAL_ARCHIVE_DIR="$root/file/unavailable"
grep -Fq 'cannot make' "$root/log"
for earlier in 0 1; do
    probe KK_METAL_ARCHIVE_DIR="$root/archive"
    grep -Fq ": $earlier earlier file(s)," "$root/log"
    grep -Eq '/[0-9]+-[0-9]+-[0-9]+-[0-9]+\.mtl4a written:' "$root/log"
    test "$(find "$root/archive" -type f -name '*.mtl4a' -size +0c | wc -l)" -eq "$((earlier + 1))"
done
echo 'Metal archive: opt-out, unavailable directory, cold write and warm reopen passed'
