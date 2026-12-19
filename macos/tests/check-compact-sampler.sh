#!/bin/bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
bridge=$(cd "${1:?path to the Mesa bridge directory containing headers}" && pwd)
base=${2:-"$bridge/mtl_compiler.m"}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/src/kosmickrisp/bridge"
cp "$base" "$work/src/kosmickrisp/bridge/mtl_compiler.m"
cd "$work"
git apply "$here"/../patches/mesa/experimental/0022-kk-library-profile.patch
xcrun clang -mmacosx-version-min=27 -Wall -Werror -I"$work/src/kosmickrisp/bridge" -I"$bridge" \
    -framework Foundation -framework Metal "$here/compact_sampler.m" -o run
python3 -IB "$here/compact_sampler.py" "$work"
unset KK_ARCHIVE_PROBE MESA_KK_FAILED_MSL_DIR
KK_LIBRARY_PROFILE=1 ./run
