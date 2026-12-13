# 007 First Light (Steam 5283790): handoff, 13 Dec 2026

The 007 First Light demo is D3D12 → vkd3d-proton → KosmicKrisp → Metal. It was tested on an M4 Pro with game build 25435900.

## Summary

- **The black screen is not a rendering bug.** The game shows a black holding screen while it builds pipelines. After about 20 minutes it reaches the health warning, which ignores input while compiling. Then it reaches the title screen, which runs its own "PRE-LOADING SHADERS" pass.
- **Nearly all of the time is Metal's compiler.** KosmicKrisp's own conversion work (NIR → MSL) is small. [Likely, from one sample]
- **Metal's cache does work for pipelines seen before.** In launch 1's first 30 s, 1107 pipelines took 5.5 s and only 152 were compiled. The rest came from Metal's cache, warmed by earlier runs that day. [Certain]
- **The pre-load is slow because every pipeline is new and expensive.** Every 30 s, about 100 to 145 new render pipelines are made. About 95% of them are compiled by Metal, at about 1.7 s of thread time each. The worst take 20 to 27 s each. [Certain]
- **ICB refusals are negligible.** Each 30 s window has 2 to 4 refusals and loses less than 1 s. [Certain]

## Evidence in this folder

- `launch1-compile-stats.log`: KK_COMPILE_STATS=30 lines from Mesa patch 0010, from the 13:32 launch (from game start into the pre-load). The first line is the warm start. The later lines are the pre-load.
- `sample-preload.txt`: a 15 s `/usr/bin/sample` of the game during the pre-load. Ten compile threads sit in `vk_common_CreateGraphicsPipelines → kk_compile_graphics_pipeline`. About 6 of them are mostly in `mtl_new_library` (MSL → AIR), and 3 or 4 are in `mtl_new_render_pipeline` (waiting on MTLCompilerService). `nir_to_msl` gets 1 to 13 samples out of about 1177 per thread.
- `scratch-hooks-capture-trigger-and-slow-dump.diff`: the uncommitted scratch hooks in the Mac's Mesa worktree, made against patches 0001-0010 applied. The diff also contains 0011's changes, so do not apply it on top of 0011.
  - `MESA_KK_GPU_CAPTURE_TRIGGER=<file>` starts a Metal GPU capture after the next present.
  - `KK_SLOW_DUMP=<dir>` with `KK_SLOW_DUMP_MS` (default 5000) saves the VS and FS MSL of any render pipeline slower than the threshold. File names carry the total, VS and FS library times.
- `env.5283790.trial`: the per-game env file used for launch 1. Copy it to `~/Library/Application Support/SteamPlay/env.5283790` to run 007 again on the trial runtime with stats and the slow dump. It is currently **removed**, so 007 runs on Protium's shipped runtime.

Not included: `wine.gputrace` (2.7 GB) and the frame dumps, which stay on the Mac in `proton-macos-build/evidence/007-first-light/`.

## Commit on this branch

`3be335e8` adds Mesa patch 0011, which keeps colour attachments that a pipeline has no format for. Metal wipes such attachments to zero. It also adds `macos/tests/vk_unused_rt_test` and check-wave5 item 34. Before the fix the test gives "6 cases, 3 wrong". After it: "6 cases, 0 wrong".

0011 fixes a real KosmicKrisp bug, but **it is not the cause of 007's black screen**: the game stayed black with it applied. Patches 0009 and 0010 belong to the shader-cache thread, on `wip/shader-cache`.

## Shader source is recoverable offline

With 0009, launch 1 wrote each pipeline's MSL to `~/.cache/mesa_shader_cache` (Mesa multi-file cache, about 4,300 entries from that launch). The entry layout is a driver-keys header, then the crc32 and size, then a zlib stream (`78 da` within the first 300 bytes). The data is `kk_shader_serialize`'s blob: `info`, then one or more of `{u32 entry_len, u32 code_len, entry, code}` (`kk_msl_serialize`).

## Next

1. Parse the cache blobs properly (`info` size, then the length-prefixed MSL), and time `xcrun metal -c` on each fragment and vertex source to rank them. Alternatively, run launch 2 with `KK_SLOW_DUMP` and get the slow pipelines directly.
2. Read the 20 to 27 s shaders for what makes Metal slow. Candidates [Guessing]: very large unrolled loops, huge switch or bounds-check code from robustness, or big constant arrays.
3. Fix the slow MSL pattern in KosmicKrisp's NIR → MSL. Separately, consider the per-game Metal binary archive (shader-cache thread) so that the pre-load is paid once.

## Slow shaders, measured offline (13 Dec, after launch 1)

`tools/extract.py` pulled every Metal source that launch 1 wrote to Mesa's disk cache: 2996 distinct sources (1680 fragment, 668 vertex, 648 compute), **3.5 GB of MSL in all**. 639 are over 1 MB and 104 are over 10 MB. The largest is a 17 MB fragment shader with 330,000 lines. `msl-sizes.txt` lists them all. The sources themselves stay on the Mac in `proton-macos-build/evidence/007-first-light/msl/`.

`tools/mtlc.m` compiles one source through `newLibraryWithSource` with the same options KosmicKrisp uses (MSL 4.1, fast math). It adds a nonce comment so that Metal's cache can't answer. Results on an M4 Pro, one compile at a time:

| shader | size | as generated | declarations moved to first assignment |
|---|---|---|---|
| 00646.frag | 17.2 MB | 59.7 s | 20.5 s |
| 00868.frag | 14.5 MB | 35.8 s | 14.5 s |
| 02444.frag | ~1 MB | 3.2 s | 2.3 s |
| 01402.kern | | 0.5 s | |
| 01855.frag | | 0.36 s | |

**Finding [Certain for these three]:** `nir_to_msl` declares every SSA value at the top of the function. 00646.frag has 133,783 locals, 114,000 lines of declarations at depth 1. When each value is declared where it is first assigned (`tools/inline_decls.py`: one assignment, all uses later and inside the same block), Metal compiles the big shaders **2.5 to 2.9 times faster** and the mid-size one 1.35 times faster. Output is the same program, since only declaration placement changes.

Removing the 8,000 `#pragma METAL fp math_mode(safe)` blocks did not help (35.8 → 39.5 s).

Shape of the big shaders [Likely]: fully unrolled min/max sampling loops (about 2,700 `sample` calls, each wrapped in `if (descriptor ok) sample else 0`), plus 20,000 selects. The unrolling looks like it is in the game's DXIL itself (KosmicKrisp's `max_unroll_iterations` is 0). This is not proven without the DXIL.

### Fix to make
In `src/kosmickrisp/compiler/nir_to_msl.c`, emit an SSA def as `T tN = expr;` at its definition when it dominates all its uses in structured scope (same block, or nested inside it, later). Keep the top-of-function declaration only for values used across sibling blocks, such as phis or values defined inside an if and used after it. This is a KosmicKrisp change, so it gets a Mesa patch in our series (0012 or later, after the archive work) and should be checked with the vk tests in check-wave5 plus a 007 launch.

## check-metal-archive.sh on the M4 Pro (13 Dec, wip/metal-archive at 54c232ef)

As committed, the script stops early, for two reasons:
1. `serializeAsArchiveAndFlushToURL` returns NO with no error when the serializer has `CaptureDescriptors | CaptureBinaries`. With `CaptureBinaries` alone it writes an archive.
2. The `find ... | sed` line fails under `set -euo pipefail` because some cache folders can't be read.

Metal also answers repeat runs from a cache that `clear_cache` does not reach, so the probe source now takes a `SALT` env. `metal-archive-probe-fixes.diff` has all three changes.

With the fixes (SALT set, N=16, BODY=40), the script PASSES:
- **The archive alone finds 16 of 16** pipelines it recorded. [Certain]
- **Q1: a write empties the serializer's record.** `d.mtl4a.half` holds the first 16. The final `d.mtl4a` holds only the second 16; its first miss is pipeline 0. So 0012's "rewrite the whole file at each write" loses everything before the last write. It must keep each write as its own file, or merge. [Certain]
- **Q2: a process's record includes pipelines it found in a lookup archive.** `c` recorded 0..31 through `b` (which held 16..31) and holds all 32. [Certain]
- Q3: the probe's shaders are too small to split the cost. The 007 numbers above answer it instead: the library step alone takes 36 to 60 s on the biggest shaders, and an archive does not skip that step.
