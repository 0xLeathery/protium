# G7 · Shader reuse for 007 First Light

Use these diagnostics from the source checkout. Neither command starts Steam
or a game. Keep player cache folders intact.

## Headless control

Use a trusted local KosmicKrisp driver built with Mesa disk caching and
KK_COMPILE_STATS, as in the [experimental branch](https://github.com/0xLeathery/protium/tree/1f8c28b5/macos/patches/mesa).
These experiments do not change the shipping patch series.

```sh
python3 -IB macos/tests/check_shader_reuse.py "$DRIVER_DYLIB" "$VULKAN_INCLUDE"
```

The include directory must contain vulkan/vulkan.h. The tool uses clang and
the existing loop scope GPU test, with one compute pipeline and three CPU
reference results per process. Five processes use a private temporary Mesa
cache A, A again, A with caching disabled, empty B and A again. Expect
0, 1, 0, 0, 1 shader deserialisations respectively. A nonempty cache after
the first exit and a successful result on each dispatch are required.
A missing driver counter fails the test. This isolates Mesa only. Metal
may reuse its own system cache independently.

## Player-led comparison

```sh
python3 -IB macos/tests/first_light_cache.py < steamplay-run.log
```

Supply one matching Steam launch log at a time. Confirm build, runtime,
settings, phase, scene and controls using the [matrix](MATRIX.md). Use
disposable caches. Confirm a completed write and reopen across launches.
Compare the same route twice. Keep vkd3d translation, Mesa source reuse
and Metal library and pipeline creation separate.

Interval counts can include several processes. Totals can repeat interval
data. Missing totals mean completion is unknown. Never sum overlapping
compiler durations as elapsed time. A deserialisation counts an attempted
read, not proof of successful rendering. Metal compile counts rely on a
timing heuristic. Require independent evidence of compiled pipeline hits.
Neither a fast return nor a synthetic compute pass verifies gameplay.
