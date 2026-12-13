# Handoff: per-game Metal archive (2026-12-13)

Branch `wip/metal-archive` (from `wip/shader-cache`). Numbered 0014/0015; PR #18 merged as 0009/0010, so the cache patches are 0011 (disk cache), 0012 (KK_COMPILE_STATS), 0013 (unused attachments). Written in a cloud session while the Mac was away:
**built on the macOS CI runner, never run.** The runner's GPU ("Apple Paravirtual device") has no
Metal 4, and KosmicKrisp needs Metal 4 (`MTL4Compiler`), so nothing of KosmicKrisp can run in CI.

## Patches

- `0014-kk-Keep-each-application-s-compiled-pipelines-in-a-Metal-archive.patch`
  - New `kk_metal_archive.c/.h`; bridge calls in `mtl_compiler.m` (`mtl_new_pipeline_serializer`,
    `mtl_pipeline_serializer_write`, `mtl_new_archive`, `mtl_compiler_set_lookup_archives`).
    `mtl_new_compiler` takes a serializer. Lookup archives ride on the compiler object
    (`objc_setAssociatedObject`), so no call site of the pipeline functions changed.
  - Off unless `KK_METAL_ARCHIVE_DIR` is set. `steamplay-run.sh` sets it to
    `<compatdata>/kk-metal-archive` (empty in `env.<appid>` turns it off).
  - Layout: `<dir>/kk-<key>/<unix time>-<pid>.mtl4a`, key = blake3(driver build id, GPU name,
    Apple family, MSL version, `kern.osversion`). Other `kk-*` folders are deleted at start.
  - At start: earlier files newest first, up to 128 files / 2 GiB, go into `lookupArchives`; the
    rest and unreadable ones are deleted.
  - Serializer captures binaries only (with descriptors too, the write fails with no error, per the
    M4 Pro probe).
  - Writes: each write empties Metal's record, so each is a new file `<time>-<pid>-<n>.mtl4a`
    (tmp + rename), 15 s after the first pipeline, then doubling to 2 min; last write when the
    shared compiler is released. Every pipeline counts, archive hits too, since Metal records those
    as well: a start's files hold the game's working set and older files can age out. Each write
    logs `Metal archive ... written: N pipeline(s), M compiled, X MB in Y s`.
  - Only the shared-compiler path (default) gets an archive, not KK_WORKAROUND_11 disabled.
- `0015-kk-Remember-which-shaders-Metal-refuses-indirect-command-buffers-for.patch`: a refused ICB
  attempt is stored in Mesa's disk cache (key: both shaders' MSL + entry points); later starts skip
  the attempt.

## Answered on the M4 Pro (see 007-first-light.md on wip/007-blackscreen)

1. A write empties the serializer's record. [Certain] 0014 now writes a new file each time.
2. A record includes pipelines found in lookup archives. [Certain]
3. **How much does it save?** The archive skips the pipeline step (`mtl_new_render_pipeline`,
   MTLCompilerService), not MSL -> library (`mtl_new_library`). The 007 sample had ~6 of 10 compile
   threads in `mtl_new_library`. If that step dominates on a warm-Mesa-cache start, the archive alone
   will not make 007 fast; the script's timings split the two.
4. Open: write cost with ~1,600 pipelines (size, seconds), from the log lines, and whether
   lookups across ~20 files slow pipeline creation.

## To test on the Mac

1. `macos/tests/check-metal-archive.sh 16` (no Mesa needed): read answers 1-3.
2. `macos/build-mesa.sh`, then 007 twice with `KK_COMPILE_STATS=30`: second start's
   "compiled by Metal" should be near 0, and `<compatdata>/kk-metal-archive/kk-*/` should hold a file.
3. Clear Metal's cache (`$(getconf DARWIN_USER_CACHE_DIR)com.redshot.proton.wine/com.apple.metal`)
   before the second start, to see the archive alone.

## The library step (Metal source -> MTLLibrary), checked 13 Dec

- **No public API keeps a compiled executable library.** From the macOS 27 SDK headers (CI log):
  `MTLDynamicLibrary` is the only library with `serializeToURL:`, and it "contains no qualified
  functions" (`MTLLibrary.h`), so no vertex, fragment or kernel entry point can live in one.
  `newLibraryWithData:`/`newLibraryWithURL:` take a `.metallib`, which only the offline `metal`
  compiler makes (Xcode, not on players' Macs). [Certain for the headers; Likely for the rest]
- What remains for that step is Metal's own cache, which finds a library only for source it has
  seen byte for byte. Patch 0011 already hands a later start the earlier start's exact source
  from Mesa's disk cache, so the source is identical whenever Mesa's cache hits. Determinism only
  matters for shaders Mesa's cache lost. nir_to_msl names values by NIR SSA index and its one hash
  table is only searched, never walked, so the output should be deterministic. [Likely]
- The one route left [Guessing, big change]: move each shader's body into an unqualified function
  in a dynamic library (serializable, per game), with a small entry point that calls it. The entry
  point still compiles at every start, but is small. Needs dynamic linking for render pipelines and
  rewrites how nir_to_msl emits entry points; not started.

## Test: is the source the same at every start

- `macos/tests/check-msl-determinism.sh` builds `kk_msl_test.c` (loads the driver directly, no
  loader), compiles `msl-determinism/heavy.{comp,vert,frag}` with glslangValidator, makes the
  pipelines twice in two processes with `KK_DEBUG=msl MESA_SHADER_CACHE_DISABLE=true` and compares
  the printed source (`msl_blocks.py`). PASS = byte-identical.
- For a real game: start it twice with `KK_DEBUG=msl` and `MESA_SHADER_CACHE_DISABLE=true` in
  `env.<appid>`, then `check-msl-determinism.sh --logs <first.log> <second.log>` says how many of the
  second run's shaders appeared byte for byte in the first, and shows the first difference.

## Mesa disk cache per game (13 Dec)

Mesa's shared cache (`~/.cache/mesa_shader_cache`) caps at 1 GB for all games; 007 makes ~3.5 GB of
MSL, so 0011 could not keep it between starts. `steamplay-run.sh` now sets `MESA_SHADER_CACHE_DIR`
to `<compatdata>/mesa-shader-cache` and `MESA_SHADER_CACHE_MAX_SIZE=8G` (both overridable in
`env.<appid>`). No Mesa change needed. The emitter fix builds on PR #18, not our own.
