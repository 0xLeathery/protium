#!/bin/bash
# Exercise a slow-call diagnostic without depending on GPU load or compile speed.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
bridge=$(cd "${1:?path to Mesa bridge headers through 0017}" && pwd)
base=${2:-"$bridge/mtl_compiler.m"}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/src/kosmickrisp/bridge"
cp "$base" "$work/src/kosmickrisp/bridge/mtl_compiler.m"
cd "$work"
git apply "$here"/../patches/mesa/experimental/0022-kk-library-profile.patch
cat > trial.m <<'OBJC'
#include "mtl_compiler.m"
#include <assert.h>

int main(void)
{
    @autoreleasepool {
        const char *source = "PRIVATE_SENTINEL.sample(.sample(.sparse_sample("
            ".get_num_mip_levels( & uint(3u) & uint(16u) fmin(fmax(";
        if (!kk_profile_enabled())
            return 0;
        assert(kk_profile_repeat(source, 1, 2, 3) == 0);
        assert(kk_profile_repeat(source, 1, 2, 3) == 1);
        assert(kk_profile_repeat(source, 1, 2, 4) == 0);
        assert(kk_profile_repeat(source, 1, 3, 3) == 0);
        assert(kk_profile_repeat(source, 2, 2, 3) == 0);
        assert(kk_profile_repeat("other", 1, 2, 3) == 0);
        kk_profile_library(source, 0, 1000000000ull, true);
        kk_profile_library(source, 1, 1000001000ull, false);
    }
}
OBJC
xcrun clang -mmacosx-version-min=27 -Wall -Werror -Isrc/kosmickrisp/bridge -I"$bridge" \
    -framework Foundation -framework Metal trial.m -o trial
unset KK_LIBRARY_PROFILE
./trial 2>log
test ! -s log
for option in 0 1x; do
    KK_LIBRARY_PROFILE=$option ./trial 2>log
    test ! -s log
done
KK_LIBRARY_PROFILE=1 ./trial 2>log
diff -u - log <<'EXPECTED'
G8time repeat=0 us=1000000 ok=1
G8time repeat=1 us=1000001 ok=0 bytes=101 samples=2 sparse=1 levels=1 mode3=1 mip16=1 minops=1 maxops=1
EXPECTED
echo 'PASS profile opt-in, options, threshold and feature counts'
