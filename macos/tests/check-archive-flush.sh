#!/bin/bash
# SPDX-License-Identifier: MIT
# Compile the actual scheduler from a patched experimental Mesa tree.
set -euo pipefail
src="${1:?supply patched Mesa tree}/src/kosmickrisp/vulkan/kk_metal_archive.c"
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
sed -n '/^#define KK_ARCHIVE_KEY_PREFIX/,/^};/p' "$src" >"$root/archive.inc"
sed -n '/^kk_metal_archive_begin(/,/^kk_metal_archive_destroy(/p' "$src" | sed '1i\
void
$d' | sed '$d' >>"$root/archive.inc"
clang -pthread -Wall -Werror -I "$root" "$(dirname "$0")/archive-flush.c" -o "$root/test"
cd "$root"
./test
