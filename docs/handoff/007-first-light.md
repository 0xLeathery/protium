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
