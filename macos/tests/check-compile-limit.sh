#!/bin/bash
# Standalone stress and fault checks for the exact G8 patch header.
# Optional: pass a built experimental driver and Vulkan include directory.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
git apply --include='*/kk_compile_gate.h' "$here/../patches/mesa/experimental/0019-kk-bound-compilation.patch"
mkdir util
printf '#include <stdlib.h>\n#define os_get_option getenv\n' > util/os_misc.h
xcrun clang -Wall -Wextra -Werror -O2 -I. -Isrc/kosmickrisp/vulkan \
    "$here/compile-limit.c" -o stress
for setting in unset 0 -1 9 2x observe 1 2 3 4 5 6 7 8; do
    unset KK_COMPILE_LIMIT
    if [[ "$setting" != unset ]]; then export KK_COMPILE_LIMIT=$setting; fi
    case "$setting" in
        observe) expected=0 ;;
        [1-8]) expected=$setting ;;
        *) expected=-1 ;;
    esac
    KK_GAP_TRACE=1 ./stress "$expected" 2>log
    if (( expected < 0 )); then
        test ! -s log
    else
        grep -q "^G8 bound limit=$expected started=256 done=256 failed=16 active=0 " log
        if (( expected > 0 )); then grep -Eq '^G8 wait [RC] [0-9]+ [0-9]+$' log; fi
    fi
    echo "PASS $setting"
done
unset KK_COMPILE_LIMIT KK_GAP_TRACE
if (( $# )); then
    driver=${1:?supply the absolute path to the G8 driver}
    include=${2:?supply the absolute path to the Vulkan headers}
    xcrun clang -Wall -O2 -I "$include" "$here/vk_loop_scope_test.c" -o loop
    for mode in off observe 1 2; do
        if [[ "$mode" != off ]]; then export KK_COMPILE_LIMIT=$mode; fi
        env -i PATH=/usr/bin:/bin HOME="$work" TMPDIR="$work" \
            MESA_SHADER_CACHE_DIR="$work/mesa" KK_COMPILE_LIMIT="${KK_COMPILE_LIMIT:-}" \
            ./loop "$driver" >result 2>log
        grep -Fx 'vk loop scope: 3 cases, 0 wrong' result
        if [[ "$mode" == off ]]; then
            if grep -q '^G8 ' log; then exit 1; fi
        else
            limit=$mode
            if [[ "$mode" == observe ]]; then limit=0; fi
            grep -E "^G8 bound limit=$limit started=[1-9][0-9]* done=[1-9][0-9]* failed=0 active=0 " log
        fi
    done
fi
