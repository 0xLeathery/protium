#!/bin/bash
#
# What a per-game Metal archive (MTL4Archive) saves, without Mesa: macos/tests/metal_archive_probe.m
# makes N render pipelines from Metal source through an MTL4Compiler, as KosmicKrisp does, with
# Metal's own cache emptied between steps.
#
#   macos/tests/check-metal-archive.sh [N]      (default 16; BODY sets shader length, default 40)
#
# Prints the timings; fails only if the archive finds none of the pipelines it recorded.

set -euo pipefail
N=${1:-16}
export BODY=${BODY:-40}
# Metal answers repeat runs from a cache clear_cache does not reach: new source every run
export SALT=${SALT:-$$-$(date +%s)}
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
probe=$work/metal_archive_probe
clang -fobjc-arc -O1 -framework Metal -framework Foundation -o "$probe" "$here/metal_archive_probe.m"

cache_root=$(getconf DARWIN_USER_CACHE_DIR)
clear_cache() {
    # Metal keeps a process's compiled code in <cache dir>/<bundle id or executable>/com.apple.metal
    find "$cache_root" -maxdepth 2 -type d -name com.apple.metal -path '*metal_archive_probe*' -exec rm -rf {} + 2>/dev/null || true
}
run() { echo "+ $*" >&2; (cd "$work" && "$probe" "$@"); }

set +e; (cd "$work" && "$probe" compile - 0 0); status=$?; set -e
[ $status -ne 77 ] || exit 0                # no Metal 4 here (the CI runner's paravirtual GPU)
clear_cache
run compile - 0 "$N"                        # cold, no archive
run compile - 0 "$N"                        # Metal's own cache warm
find "$cache_root" -maxdepth 2 -type d -name com.apple.metal 2>/dev/null | sed 's/^/metal cache: /' || true
clear_cache
run record "$work/a.mtl4a" 0 "$N"           # cold, recording
ls -l "$work/a.mtl4a" 2>/dev/null || find "$work/a.mtl4a" -type f -exec ls -l {} +
hits=$(run lookup "$work/a.mtl4a" 0 "$N" | sed -n 's/.*hits=\([0-9]*\).*/\1/p')
echo "archive alone finds $hits of $N"
clear_cache
run compile "$work/a.mtl4a" 0 "$N"          # Metal's cache empty, archive in lookupArchives
clear_cache
run record "$work/b.mtl4a" "$N" "$N" "$work/a.mtl4a"   # new pipelines, the old archive looked in
run lookup "$work/b.mtl4a" 0 "$((2 * N))"   # does b hold a's pipelines too, or only its own?
clear_cache
run record "$work/c.mtl4a" 0 "$((2 * N))" "$work/b.mtl4a"   # all of them again, through b
run lookup "$work/c.mtl4a" 0 "$((2 * N))"
clear_cache
MIDWRITE=1 run record "$work/d.mtl4a" 0 "$((2 * N))"     # written at N and at 2N
run lookup "$work/d.mtl4a.half" 0 "$((2 * N))"           # N expected
run lookup "$work/d.mtl4a" 0 "$((2 * N))"                # 2N: a write keeps the record; N: it empties it (N on an M4 Pro)
[ "${hits:-0}" -gt 0 ] || { echo "FAIL: the archive found none of its pipelines"; exit 1; }
echo PASS
