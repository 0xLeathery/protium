# Handoff: shader cache reuse across starts (2026-12-13)

Work in progress, not for release yet. Branch `wip/shader-cache`.

## Why shaders compile again at every start

A D3D12 shader goes DXIL -> SPIR-V (vkd3d-proton) -> NIR -> MSL (KosmicKrisp) -> GPU code (Metal).

- vkd3d-proton keeps SPIR-V only in `vkd3d-proton.cache` next to the game, by design
  ("we expect the driver cache deals with PSO blobs"). It loads fine.
- KosmicKrisp never opened Mesa's disk cache and had no device pipeline cache, so SPIR-V -> MSL
  ran again for every pipeline at every start. Fixed by patch 0011 (was 0009 before PR #18 took 0009/0010).
- Metal's own cache works with the MTL4Compiler KosmicKrisp uses (synthetic test: 39.5 s cold,
  0.02 s warm). But it is one folder for every game, because every game runs as the bundle id
  `com.redshot.proton.wine`, in `$(getconf DARWIN_USER_CACHE_DIR)com.redshot.proton.wine/com.apple.metal`.
  It rotates generations (libraries x3 of ~150 MB, functions x7). It held 467 MB on 13 Dec.

## Patches on this branch

- `macos/patches/mesa/0011-kk-Keep-pipelines-Metal-source-in-Mesa-s-disk-cache.patch`:
  `disk_cache_create` in `kk_physical_device.c` (key: GPU family, MSL version, workarounds,
  debug and experimental flags; the build id as timestamp), and a device `mem_cache` in
  `kk_device.c` so that pipelines made without a VkPipelineCache reach the disk cache.
- `macos/patches/mesa/0012-kk-Say-in-the-log-what-making-pipelines-cost.patch`:
  `KK_COMPILE_STATS=<seconds>` prints a line per interval and totals at vkDestroyDevice: render
  and compute pipelines, time, how many Metal compiled (over 5 ms) or found in its cache, refused
  indirect-command-buffer attempts and their time, shaders that came from a pipeline cache.

## Tested (on an M4 Pro, macOS 27.2.1)

- `docs/handoff/shader-cache/vkcache.c` (native, headless, 40 compute pipelines from
  `cs.comp` built with `glslangValidator -V -DSEED=<n>`), run with `VK_ICD_FILENAMES` pointing at
  the bundled KosmicKrisp and `MESA_SHADER_CACHE_DIR` at an empty folder: the second start took
  all 40 shaders from the cache, 0.77 s -> 0.17 s.
- `macos/tests/check-wave5.sh` item 32 passes, twice.
- 007 First Light, first start on a build with 0011 + 0012 + 0013 (then numbered 0009-0011; `KK_COMPILE_STATS=30`):
  - The refused indirect-command-buffer retry costs under 1 s in all. It is not the cause.
  - Metal compiles render pipelines from scratch: 100 to 140 per 30 s, about 1.6 s each, the
    longest 20 to 27 s. Compute pipelines are cheap (900 in 5 s).
  - vkd3d-proton added 1,602 new pipelines; 0 shaders came from Mesa's cache (first start).
- Not yet read: 007's second start, which shows whether Metal's cache and Mesa's cache together
  make later starts fast.

## Next steps

1. Read the second start's `KK_COMPILE_STATS` lines (`steamplay-run*.log` in the game's
   compatdata). "compiled by Metal" near 0 and "shaders from a cache" above 0 means reuse works.
   If Metal still compiles, its shared cache is losing entries and step 3 is needed.
2. If it works: CHANGELOG entry, then TLOU2 two-start check on the Mac.
3. Lasting fix, a Metal archive per game in its compatdata (to be agreed before building):
   `MTL4CompilerDescriptor.pipelineDataSetSerializer` records the pipelines made,
   `serializeAsArchiveAndFlushToURL:` writes them now and then (games are often killed, not
   closed), and at the next start `newArchiveWithURL:` plus the compiler's `lookupArchives`
   finds them. Each game keeps its own GPU code, safe from other games and from macOS clearing
   its cache. The archive must be keyed by the driver build, the GPU and the macOS version.
   This needs Metal: build and test on a Mac or the macOS CI runner.
4. Optional: compile the pipelines of `vkd3d-proton.cache` on background threads at start.

Write our own code for all of this; other projects are for reading only.
