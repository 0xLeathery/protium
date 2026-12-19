#!/bin/bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
xcrun clang++ -std=c++17 -fobjc-arc -O2 -Wall -Wextra -Werror \
    -framework Metal -framework Foundation "$(dirname "$0")/metal-prepare.mm" \
    -o "$work/metal-prepare"
"$work/metal-prepare"
