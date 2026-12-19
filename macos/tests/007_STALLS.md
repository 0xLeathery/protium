# 007 First Light display gaps

Use a disposable driver from the experimental series at cc27122e with
[0016](https://github.com/0xLeathery/protium/pull/76) followed by the local
0018 patch. It applies independently of archive probing. The default Mesa
build ignores the experimental subdirectory.

Use the per-game environment for Steam app 5283790. Enable only during a
diagnostic launch. Set KK_GAP_TRACE=1, KK_COMPILE_STATS=30 and
KK_PRESENT_STATS=30. Leave frame dumping off. Restore settings afterwards.

Run from the checkout on one private launch log.

```sh
python3 -IB macos/tests/first_light_stalls.py < steamplay-run.log
```

The driver records Metal presentation times and completed render or compute
pipeline calls lasting at least 1 ms. It estimates each start from elapsed
duration and Mac uptime at completion. Keep the Mac awake. Use one game
window and one rendering process. The analyser merges simultaneous calls,
then clips their union to each observed gap over 100 ms. Times are in
microseconds from the first recorded presentation. A null result means
insufficient timestamps. Missing callbacks, unfinished calls, sleep or
truncation can distort overlap. No data before the first presentation or
after the last can establish a display gap.

Overlap cannot prove that a render thread waited. Inspect synchronisation
and CPU scheduling separately. Exclude these instrumented runs from release
benchmarks. They cannot establish menu response or correct gameplay.
