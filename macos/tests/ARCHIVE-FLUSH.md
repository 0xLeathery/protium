# G7 · Keep a pipeline together across Metal archive writes

Experimental only. The normal Mesa build ignores this directory of patches.
The old writer serialised writes with each other, but a new pipeline could
still start while Metal emptied the serializer. That gives a possible
explanation for a missing vertex stage. The exact cause is unconfirmed.

Patch 0023 pairs pipeline creation with a shared lock on the device archive.
The writer takes exclusive access before counting and flushing the batch.
The render retry stays in the same batch. Internal compute calls participate
without changing the existing statistics. Other archives and unarchived
builds do not share the lock. Failed writes still discard that batch and
leave previous files intact. No cache format, location or data collection
changes.

## Reproduce in a disposable checkout

Use the build procedure in [G8](https://github.com/0xLeathery/protium/pull/86)
at 3a3f969b, starting at cc27122e with Mesa 7bbfd48b through patch 0015.
Add 0016 from 6b9a8020, 0019–0021 from 3a3f969b and this checkout's 0023
in numerical order. The tested driver also includes optional 0017, 0018 and
0022 from ea0b5d8c, 115dea46 and 5ba8dbb2 with extra profiling disabled.
Use separate temporary caches and leave player data alone.

```sh
bash macos/tests/check-archive-flush.sh "$MESA_SRC"
git show 6b9a8020:macos/tests/check-metal27.sh > "$scratch/check-metal27.sh"
cp macos/tests/vk_loop_scope_test{.c,_comp.h} "$scratch/"
bash "$scratch/check-metal27.sh" "$driver" "$vulkan_include"
```

The first test compiles the scheduler from the patched source and substitutes
a file writer. It checks concurrent readers, exclusive publication, cleanup
and recovery after an injected failure. The second uses the built driver on
macOS 27 to check GPU output, disabled and inaccessible archives, cold write
and warm reopen.

## Steam 5283790, build 25435900, M4 Pro 24 GB, macOS 27.3

With two compiler jobs, trimming and relief enabled, an earlier run wrote
985 pipelines then failed to pack 290 more. Metal reported a missing vertex
stage for pipeline 2. The patched cold run wrote 1,001 pipelines. The repeat
found the 289 MB file and wrote 1,435 pipelines. The pressure guard stopped
them at 41.7 and 28.5 seconds respectively. Neither reached a second write.

A separate stress build changed only the first write interval from 15 to
3 seconds in the disposable tree. It wrote batches of 74, 298 and 743
pipelines before the guard intervened at 34.6 seconds. All three archives
reopened in another Metal process. This exercises multiple writes without
reproducing the original exact pipeline order. Reopening alone proves no hits.

Keep disabled. At 1,024 completed jobs the longest observed cold queue wait
rose from 9.4 ms to 1,984 ms. Investigate moving the flush to an idle point
or rotating serializers before considering adoption. Recheck a matched split,
memory pressure, actual cache hits, rendering and gameplay. Roll back by
using the prior runtime and its own caches.

## Optional rotation trial (0024)

Apply 0024 after 0023. Run the combined scheduler test with
`bash macos/tests/check-archive-rotate.sh "$MESA_SRC"`. This also runs
the exclusive writer suite. To exercise rotation in the GPU probe above,
add `KK_ARCHIVE_ROTATE=1` inside the disposable script's clean environment
on the same line as `MESA_SHADER_CACHE_DIR`. Test the original script too.

Set `KK_ARCHIVE_ROTATE=1` only for an isolated macOS 27 per-device trial
with a private archive directory. Both compilers get the same initial
lookup list. Library translation stays on the device's original compiler.
After active pipeline calls drain, the writer takes the completed batch
and new pipeline calls switch to the other compiler. Its serializer stays
active until the previous writer finishes. There are at most two pairs and
one writer per archive. The next flush joins the previous worker. Teardown
joins before the last synchronous write. Failure to allocate the spare
keeps the exclusive path. Thread creation failure writes inline. Unset the
option to revert to 0023 and keep the reference caches separate.

### 20 December Steam verification

On the same Mac and game build with the normal pressure guard, the fresh
run wrote 998 and 273 pipelines. The repeat found both files and wrote
1,269 and 219. Metal reopened all four files separately. The repeat also
reported an incomplete vkd3d stream. The reported 1,308 cached shaders
do not establish how many Metal pipelines hit an archive.

At 1,280 completed jobs the maximum observed compiler admission wait
changed from 1,984 to 7.64 ms cold and 28.73 to 25.42 ms on repeat.
By 1,536 jobs the rotating repeat had recorded a 6.90 s wait. There is
no matching exclusive sample that far into the run. Exit memory changed
from 15,009 to 15,625 MB cold and 16,719 to 15,584 MB on repeat. These
are different exit points. The pressure guard intervened at 38.7 and
62.9 seconds. No conclusion about menu time, gameplay or memory savings.
Keep disabled while investigating the late queue wait and memory growth.

The separate 3-second initial interval trial rotated four times, writing
58, 228, 560 and 312 pipelines. All four files reopened independently.
The guard intervened at 35.7 seconds. This interval is test-only.
