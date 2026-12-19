#!/bin/bash
# SPDX-License-Identifier: MIT
# Exercise the patched macOS 27 driver with a private cache and no player prefix.
set -euo pipefail
driver=${1:?absolute experimental driver path}
include=${2:?Vulkan include folder}
here=$(cd "$(dirname "$0")" && pwd)
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
clang -Wall -O2 -I "$include" "$here/vk_loop_scope_test.c" -o "$root/probe"
probe() {
    env -i HOME="$root" TMPDIR="$root" PATH=/usr/bin:/bin \
        MESA_SHADER_CACHE_DIR="$root/mesa" KK_METAL_ARCHIVE_DIR="$root/cache" \
        KK_ARCHIVE_MODE="$1" KK_COMPILE_LIMIT=2 KK_ARCHIVE_ROTATE=1 \
        KK_CAPTURE_TRACE="$2" "$root/probe" "$driver" >"$root/out" 2>"$root/log"
    grep -Fx 'vk loop scope: 3 cases, 0 wrong' "$root/out"
}
probe lookup 0
test ! -e "$root/cache"
if grep -Eq 'G8memory|G8heap|G7phase|G7capture' "$root/log"; then exit 1; fi
probe rotate 1
grep -Fq ' written:' "$root/log"
grep -q '^G8memory jobs=1 ' "$root/log"
grep -q '^G8heap ' "$root/log"
grep -q '^G7phase write ' "$root/log"
mkdir "$root/cache/kk-old"
touch "$root/cache/kk-old/saved.mtl4a"
cp -R "$root/cache" "$root/before"
probe lookup 1
grep -Fq ': 1 earlier file(s),' "$root/log"
if grep -Eq 'G7phase write|serializer rotated| written:' "$root/log"; then exit 1; fi
diff -r "$root/before" "$root/cache"
echo 'PASS lookup without creation, preserved earlier files, diagnostic opt-in'
