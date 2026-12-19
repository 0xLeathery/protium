# G7 · Testing archive hits for 007 First Light

Patch 0017 is an optional diagnostic. The normal build excludes this
directory. It requires the experimental Mesa series through 0015 from
`cc27122e` and patch 0016 from [PR #76](https://github.com/0xLeathery/protium/pull/76)
at `6b9a8020`. Fetch those revisions first.

## Check the bridge in isolation

Use an Apple Silicon Mac with macOS 27, a Metal device, the macOS 27 SDK,
Xcode command line tools and Git. Given a Mesa source tree patched through
0016, run the following from this checkout.

```sh
bash macos/tests/check-archive-hits.sh /path/to/mesa-src-through-0016
```

The script applies 0017 to a temporary copy of the bridge. It writes a
synthetic archive, checks default and explicitly disabled logging and
reopens the archive in a fresh process. It requires a compute and render
hit, then successful fallback for a different kernel and render format.
On the test Mac both changed descriptors returned NSError. The test also
simulates nil without an error. The temporary archive is removed on exit.

## Prepare an isolated driver

For a full driver build, install the Homebrew dependencies listed in
`macos/build-mesa.sh` at `cc27122e`, including Python 3.10 or later,
LLVM, SPIRV-LLVM-Translator and SPIRV-Tools. In a fresh directory, stage
both experimental patches alongside the older series.

```sh
work=$(mktemp -d)
git archive cc27122e macos | tar -x -C "$work"
patches=macos/patches/mesa
git show 6b9a8020:$patches/experimental/0016-kk-macos27-device-archives.patch \
  > "$work/$patches/0016-kk-macos27-device-archives.patch"
cp "$patches/experimental/0017-kk-archive-probe.patch" "$work/$patches/"
(
  unset MESA_SRC MESA_DIST MESA_VENV MESA_GL_DIST MESA_GL MESA_COMMIT MESA_REPO
  BUILD_ROOT="$work/build" bash "$work/macos/build-mesa.sh"
)
```

## Interpret the player test

Verify the loaded experimental driver before recording evidence. Use a
dedicated empty `KK_METAL_ARCHIVE_DIR` for the first launch and reuse it
on the same route on the second. Never use a shared cache as the archive
series can prune files. Set `KK_ARCHIVE_PROBE=1` only for diagnostic runs.

Each stderr line covers one pipeline request. The probe uses the exact
descriptor in archive order and stops at the first returned state. A nil
state counts as `error` if Metal provided NSError or `miss` otherwise.
All zero counts mean no archive was queried. The compiler still receives
the same descriptor and options and supplies the actual state. The
`fallback` field reports its outcome when all attempted lookups failed.

A hit proves a pipeline was available from that archive. It cannot tell
whether the compiler used it or whether a shader library was reused.
Measure timing separately with the probe disabled because the extra
lookups can warm caches and affect frame times.
