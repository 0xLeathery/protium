# G7 and G8 · Adaptive Metal capture on a 24 GB Mac

This is an opt-in macOS 27 device experiment for Steam app 5283790.
The shipping patch list and game quality settings stay unchanged.
Start with [the 0024 driver](ARCHIVE-FLUSH.md), including 0017, 0018
and 0022. Apply 0025 then 0026 in a disposable tree before building.
Use one identical driver binary per comparison. Its build ID is part
of the archive key. Reseed after a rebuild and inspect the number of
earlier files before calling a launch warm.

## Select a mode

Use a private copy of the same compatible caches for each run. Set
`KK_METAL_ARCHIVE_DIR` to a separate directory for each trial. Do not
point this experimental driver at player archives.

| Mode | Behaviour |
| --- | --- |
| `KK_ARCHIVE_MODE=lookup` | Read compatible files. Do not create, remove, evict or write archive files. |
| `KK_ARCHIVE_ROTATE=1` with mode unset | Use the two capturing compilers from 0024. |
| `KK_ARCHIVE_MODE=adaptive` | Keep the device compiler available for ordinary compilation and archive lookups. Admit one additional capture compiler when safe. |

The named modes take priority over rotation. When no mode is selected,
the previous behaviour applies. To roll back, restore the prior runtime
and configuration, keep each build's files separate and check a Steam
relaunch.

## Memory policy

At pipeline boundaries the adaptive path checks system conditions at
most once every 250 ms under normal load. It checks again before a write.
These experimental limits are starting points for this machine.

- Pause if the system pressure value differs from normal, thermal state is
  serious or critical, memory level is at most 30, or estimated headroom
  is at most 18%. Also pause on missing readings or detected sleep.
- Use the free page count plus the smaller of inactive and file-backed
  page counts as a rough estimate. The estimate can overstate what the
  OS can reclaim. It is not a guarantee of available memory.
- Wait for readers to leave before releasing the optional pair. Discard
  its unsaved records. Do not flush a paused batch during teardown.
  A writer with an admitted batch retains its pair until completion.
  New builds use the original compiler during that write. Reassess
  ownership at the next admission or teardown.
- Resume at a pipeline boundary after 10 seconds of sampled normal
  pressure, nominal thermal state, memory level at least 40 and estimated
  headroom at least 24%. A dip, missing reading or sleep restarts the
  interval. A gap over three seconds resets recovery progress. A failed
  allocation keeps ordinary play available and restarts the delay.
- Retain the external stop at the first memory warning. No recovery
  during a guarded run is assumed once macOS has warned.

## Checks

Run from the review checkout on a Mac with Metal. Supply absolute paths.

```sh
bash macos/tests/check-adaptive.sh "$MESA_SRC"
bash macos/tests/check-lookup.sh "$driver" "$vulkan_include"
```

The first runs the rotation and exclusive suites plus the policy and
adaptive scheduler fixtures. Check a pressure change immediately before
a write, allocation failure, repeated cycles, sleep, a blocked writer,
cleanup and final drain. The second checks GPU output, trace opt-in and
lookup file preservation including an unrelated archive directory.

## Measurement

Only with diagnostic consent, set `KK_CAPTURE_TRACE=1` and
`KK_GAP_TRACE=1` with a fixed `KK_COMPILE_LIMIT`. Compare clean trials
with both tracing options off. The [privacy disclosure](../../.github/PRIVACY.md)
covers local measurements. Keep raw logs private.

Compare G8memory at equal completion counts. G8heap reports totals across
the driver image and a Metal device snapshot at allocation events. Use
the latest preceding event and report its age. Memory categories overlap.
The default allocator's allocated space minus bytes in use can include
reusable space. It does not prove fragmentation or a leak. G7phase uses
monotonic microseconds. Intersect intervals with queue waits before
attributing a stall. Concurrent worker durations overlap.

## 007 diagnostic results · 20 December 2026

Steam build 25435900, macOS 27.3, M4 Pro with 24 GB. Each row used
the same driver and an independent copy of the same cache seed.
Footprints are rounded at 1,280 completed jobs. Stop times are from
the harness start and measure time to warning, never time to menu.

| Capture | Jobs allowed | Footprint (MiB) | Discarded records | Warning (s) |
| --- | ---: | ---: | ---: | ---: |
| Adaptive | 1 | 13,626 | 1,089 | 35.6 |
| Adaptive | 2 | 13,663 | 1,084 | 32.5 |
| Rotation | 2 | 13,807 | 0 | 32.5 |
| Lookup only | 2 | 13,111 | 0 | 31.5 |

Both adaptive runs discarded before writing. Lookup preserved the
Metal directory byte for byte. The lookup process needed targeted
termination after the normal quit request. No trial reached a confirmed
menu. No matched observations reached 1,536 jobs, leaving the earlier
6.90-second admission wait unresolved. The rotation write took 7.82 s
in the background. This duration alone cannot identify a game stall.

Even without capture, footprint rose from 4,098 MiB at 896 jobs to
11,438 MiB at 1,152. The last heap samples before 1,280 jobs were
1.24–2.49 seconds old. All showed 3,013 MiB of outstanding tracked
Vulkan allocations, including 2,016 MiB in large allocations. Compare
allocation lifetimes and allocator reuse before tuning thresholds.
These single observations establish neither a reliable memory saving
nor the cause of the remaining growth.

Between 1,024 and 1,152 jobs, the gap between allocated and in-use
default-zone bytes grew by 2.5–3.1 GiB across the four runs. Large
tracked Vulkan allocations increased by just 256 MiB over that interval.
Reducing adaptive compilation to one job changed footprint by only
37 MiB at 1,280 jobs while summed queue waits rose from 2.10 to 7.02 s.
Those waits overlap. Investigate short-lived CPU allocations in the
two-job lookup control, especially buffer lifetimes and reuse during
jobs 1,024–1,152. Obtain consent and update the privacy disclosure before
expanding collection.

## Steam verification with additional traces off

Two compiler jobs, same driver, build and quality settings. Trial order
was fresh, repeat, repeat, fresh, fresh, repeat. All six stopped at the
first pressure warning. Times from harness start were 50.7, 38.6 and
38.6 seconds for fresh caches and 34.5, 37.6 and 35.6 for repeat caches.
These times cannot be compared as startup latency.

Metal independently reopened the two completed fresh files and all three
copies of the prepared archive. The third fresh attempt left no completed
archive. Each repeat opened one earlier Metal file but also reported a
sliced vkd3d stream entry. Only part of that separate cache was usable.
All six returned to normal pressure after exit. No responsive menu,
90-second route, recovery in live gameplay or performance gain verified.
Keep the experiment disabled by default.
