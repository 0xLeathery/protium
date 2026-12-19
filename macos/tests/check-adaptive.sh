#!/bin/bash
# SPDX-License-Identifier: MIT
# Compile the actual admission and writer code from the experimental tree.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
src="${1:?patched Mesa tree}/src/kosmickrisp/vulkan"
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
bash "$here/check-archive-rotate.sh" "$1"
clang -Wall -Wextra -Werror -I "$src" "$here/capture-policy.c" -o "$root/policy"
"$root/policy"
sed -n '/^#define KK_ARCHIVE_KEY_PREFIX/,/^};/p' "$src/kk_metal_archive.c" >"$root/archive.inc"
sed -n '/^struct kk_adaptive {/,/^};/p' "$src/kk_metal_archive.c" >>"$root/archive.inc"
sed -n '/^kk_capture_refresh(struct kk_metal_archive \*a, bool create)$/,/^kk_metal_archive_destroy(/p' "$src/kk_metal_archive.c" | sed '1i\
static void
$d' | sed '$d' >>"$root/archive.inc"
clang -pthread -Wall -Werror -I "$root" -I "$src" "$here/archive-adaptive.c" -o "$root/test"
cd "$root"
./test
