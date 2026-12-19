#!/bin/bash
# Test only the KosmicKrisp bridge. Supply a Mesa source tree through 0016.
set -euo pipefail
: "${1:?usage: check-archive-hits.sh /path/to/mesa-src-through-0016}"
here=$(cd "$(dirname "$0")" && pwd)
bridge=src/kosmickrisp/bridge
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
unset KK_ARCHIVE_PROBE MESA_KK_FAILED_MSL_DIR
mkdir -p "$work/$bridge"
cp "$1/$bridge/mtl_compiler.m" "$work/$bridge/"
(cd "$work" && git apply "$here/../patches/mesa/experimental/0017-kk-archive-probe.patch")
xcrun clang -mmacosx-version-min=27 -Wall -Werror -I"$work/$bridge" -I"$1/$bridge" \
    -framework Foundation -framework Metal "$here/metal_archive_hits.m" -o "$work/test"

run() {
    "$work/test" "$1" "$work/archive" 2>"$work/log" || { cat "$work/log" >&2; exit 1; }
    if [[ $2 == silent ]]; then
        if grep -q '^KK_ARCHIVE_PROBE ' "$work/log"; then
            cat "$work/log" >&2
            exit 1
        fi
        return
    fi
    grep '^KK_ARCHIVE_PROBE ' "$work/log" >"$work/output"
    printf 'KK_ARCHIVE_PROBE %s %s\n' compute "$2" render "$2" >"$work/expected"
    diff -u "$work/expected" "$work/output"
    cat "$work/output"
}
KK_ARCHIVE_PROBE=1 run write 'hit=0 miss=0 error=0 compiler=ok fallback=none'
run read silent
KK_ARCHIVE_PROBE=0 run read silent
KK_ARCHIVE_PROBE=1 run read 'hit=1 miss=0 error=0 compiler=ok fallback=none'
KK_ARCHIVE_PROBE=1 run changed 'hit=0 miss=0 error=1 compiler=ok fallback=ok'
