#!/bin/bash
#
# Is the Metal source KosmicKrisp makes the same at every start? Metal's own cache finds a
# compiled library only for source it has seen byte for byte. Mesa's disk cache (patch 0011) hands
# a later start the source of the earlier one, but a shader it lost is made again, and then only
# deterministic source hits Metal's cache.
#
#   macos/tests/check-msl-determinism.sh [driver.dylib]
#       kk_msl_test.c makes a compute and a render pipeline from msl-determinism/*.comp,vert,frag
#       twice, in two processes, with Mesa's disk cache off, and compares the source.
#       Default driver: $BUILD_ROOT/mesa-dist/lib/libvulkan_kosmickrisp.dylib. Needs
#       glslangValidator (brew install glslang) and Mesa's source (MESA_SRC) for the Vulkan headers.
#   macos/tests/check-msl-determinism.sh --logs <first.log> <second.log>
#       the same comparison for two runs of a game started with KK_DEBUG=msl and
#       MESA_SHADER_CACHE_DISABLE=true in its env.<app id> (steamplay-run*.log)

set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
if [ "${1:-}" = --logs ]; then
    exec python3 "$here/msl_blocks.py" "$2" "$3"
fi
BUILD_ROOT=${BUILD_ROOT:-$HOME/projects/proton-macos-build}
driver=${1:-$BUILD_ROOT/mesa-dist/lib/libvulkan_kosmickrisp.dylib}
[ -f "$driver" ] || { echo "no driver at $driver"; exit 2; }
command -v glslangValidator >/dev/null || { echo "glslangValidator not found (brew install glslang)"; exit 2; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
MESA_SRC=${MESA_SRC:-$BUILD_ROOT/mesa-src}
clang -O1 -I"$MESA_SRC/include" -o "$work/kk_msl_test" "$here/kk_msl_test.c"
for s in heavy.comp heavy.vert heavy.frag; do
    glslangValidator -V --target-env vulkan1.3 -o "$work/$s.spv" "$here/msl-determinism/$s" >/dev/null
done
for run in 1 2; do
    MESA_SHADER_CACHE_DISABLE=true KK_DEBUG=msl "$work/kk_msl_test" "$driver" \
        "$work/heavy.comp.spv" "$work/heavy.vert.spv" "$work/heavy.frag.spv" >"$work/run$run.log" 2>&1 \
        || { echo "FAIL: run $run"; tail -20 "$work/run$run.log"; exit 1; }
done
if python3 "$here/msl_blocks.py" "$work/run1.log" "$work/run2.log"; then
    echo PASS
else
    echo "FAIL: the source differs between starts"
    exit 1
fi
