#!/bin/bash
# Verify the exact patch helper with the matching Mesa utility library.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
src=$(cd "${1:?supply the Mesa source directory}" && pwd)
build=$(cd "${2:?supply the corresponding driver build directory}" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
mkdir -p src/kosmickrisp/compiler
cp "$src/src/kosmickrisp/compiler/nir_to_msl.c" src/kosmickrisp/compiler/
git apply "$here"/../patches/mesa/experimental/0020-kk-trim-msl.patch
xcrun clang -O2 -Wall -Wextra -Werror -Isrc/kosmickrisp/compiler \
    -isystem "$src/src" -isystem "$src/include" -isystem "$build/src" \
    "$here/msl-trim.c" "$build/src/util/libmesa_util.a" \
    "$build/src/c11/impl/libmesa_util_c11.a" -o trim
unset KK_TRIM_MSL
./trim off
KK_TRIM_MSL=0 ./trim off
KK_TRIM_MSL=1x ./trim off
KK_TRIM_MSL=1 ./trim fail
KK_TRIM_MSL=1 ./trim move
KK_TRIM_MSL=1 ./trim real
