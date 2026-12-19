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
