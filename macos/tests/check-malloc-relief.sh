#!/bin/bash
# Exercise the exact trial helper in a disposable process without a game.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
git apply --include='*/kk_malloc_relief.h' "$here"/../patches/mesa/experimental/0021-kk-malloc-relief.patch
mkdir util
printf '#include <stdlib.h>\n#define os_get_option getenv\n' > util/os_misc.h
xcrun clang -Wall -Wextra -Werror -O2 -I. -Isrc/kosmickrisp/vulkan \
    "$here/malloc-relief.c" -o trial
unset KK_MALLOC_RELIEF
./trial off 2>log
test ! -s log
for option in 0 1x true; do
    KK_MALLOC_RELIEF=$option ./trial off 2>log
    test ! -s log
done
KK_MALLOC_RELIEF=1 ./trial simulated 2>log
diff -u - log <<'EXPECTED'
G8 relief completed=16 goal_bytes=16777216 reported_bytes=23456789 elapsed_us=2
G8 relief completed=34 goal_bytes=16777216 reported_bytes=0 elapsed_us=2
G8 relief completed=50 goal_bytes=16777216 reported_bytes=777 elapsed_us=2
EXPECTED
KK_MALLOC_RELIEF=1 ./trial native >bytes 2>log
test "$(wc -l <log)" -eq 1
grep -Ex "G8 relief completed=16 goal_bytes=16777216 reported_bytes=$(cat bytes) elapsed_us=[0-9]+" log
echo 'PASS defaults, interval, concurrent completions and allocator return values'
