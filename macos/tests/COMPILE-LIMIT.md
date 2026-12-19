# G8 · Bounded Metal compilation for 007 First Light

This is a diagnostic driver experiment. The normal Mesa build ignores
`patches/mesa/experimental/`. The production patch series on `macos-port`
ends at 0010 and cannot take 0019 directly.

## Prepare a disposable build

Use an Apple Silicon Mac with Metal and Xcode command line tools. Start
with Protium's archive experiment at `cc27122e` and its pinned Mesa
`7bbfd48b`. Apply that experiment's series through 0015 in numerical order.
Patch 0019 works there alone. For the macOS 27 archive trial, first add
[0016](https://github.com/0xLeathery/protium/pull/76) from `6b9a8020`.
Archive probing (0017) and display gap tracing (0018) are optional.
Place enabled patches alongside 0015 in the disposable tree before building.

With both Protium revisions available locally, run from this checkout.

```sh
(
    set -euo pipefail
    work=$(mktemp -d)
    echo "Trial directory $work"
    git archive cc27122e macos | tar -x -C "$work"
    git archive 6b9a8020 macos/patches/mesa/experimental | tar -x -C "$work"
    dest="$work/macos/patches/mesa"
    cp "$dest"/experimental/0016-*.patch "$dest/"
    cp macos/patches/mesa/experimental/0019-*.patch "$dest/"
    unset MESA_SRC MESA_DIST MESA_GL MESA_GL_DIST MESA_VENV MESA_COMMIT MESA_REPO
    BUILD_ROOT="$work/build" bash "$work/macos/build-mesa.sh"
    macos/tests/check-compile-limit.sh \
        "$work/build/mesa-dist/lib/libvulkan_kosmickrisp.dylib" \
        "$work/build/mesa-src/include"
)
```

The build requires the dependencies listed by that revision's
`build-mesa.sh`. Remove the disposable directory when finished.
The check by itself runs only the admission test. It extracts the actual
patch header and substitutes getenv for Mesa's option reader. Sixteen
threads submit 256 jobs per setting with a controlled first wave and
16 simulated failures. It checks peak concurrency, disabled and malformed
options, recovery of permits, queue timing and completion under a watchdog.
Those artificial waits cannot measure performance. With both absolute
paths, the script also checks three GPU results against the CPU reference
in fresh processes with limits off, observe, 1 and 2. That compute workload
alone cannot establish render correctness or contention in the game.

## Run a controlled trial

Use an isolated runtime. Change only the diagnostic game's environment
before launch. Restart between modes and remove the variables afterwards.

- Unset `KK_COMPILE_LIMIT` disables the gate and its output. Invalid values
  also disable it. `observe` enables counting without a cap.
- A single digit from `1` through `8` limits simultaneous compute and render
  builds in one loaded driver image across its Vulkan devices. Begin with
  1 and 2. The semaphore admits leaf jobs before Metal library creation.
  A render retry uses the same permit. Failure returns it as well.
- With counting enabled, `KK_GAP_TRACE=1` adds queue waits of at least 1 ms.
  `G8 wait R` and `G8 wait C` give render or compute admission time in Mac
  uptime microseconds followed by the wait duration in microseconds.
  Keep the Mac awake. These waits precede the pipeline timer.

`G8 bound` snapshots appear on the first completion, every 128 completions
and at device teardown. Counts accumulate across devices. An interrupted
run can lose the last interval. Read the highest completed count for one
process. Concurrent output can arrive out of order. Limit zero indicates
observation. Started, completed, failed, active and queued jobs are counts,
with separate active and queued peaks. Waits count contended admissions.
Total and maximum waits are microseconds. Simultaneous waits can overlap.
A reporting failure or absent line means unknown.

The cap covers the compute and render paths in `kk_shader.c`. It cannot
bound Metal service bytes, other processes, translation, retained objects
or startup helpers in other files. Demand during a draw can also wait.
Compare matched cold and warm routes in alternating order against observe
and uninstrumented runs. Check launch time, first use, frame gaps, p99,
pressure, failures and visual correctness. Game memory alone cannot
establish compiler memory. A smaller active count alone is insufficient
to recommend a limit. See [privacy](../../.github/PRIVACY.md).

## Separate trial for retained source buffers

Patch 0020 is independent of the admission limit. The Metal source builder
doubles capacity as it appends text. After the last append, `KK_TRIM_MSL=1`
asks Mesa's allocator to resize the completed string to its length plus
the terminating byte. Failed resizes leave the original allocation intact.
The patch adds no driver logging. Remove the option and restart to disable
it. Deserialised source from disk already uses the recorded string size.

To include the patch in the disposable build above, copy
`macos/patches/mesa/experimental/0020-kk-trim-msl.patch` alongside
0019 before running the build script. To test the helper separately,
use a source tree through 0019 **without** 0020 and its matching build.

```sh
macos/tests/check-msl-trim.sh "$BUILD_ROOT/mesa-src" "$BUILD_ROOT/mesa-build/driver"
```

The check applies 0020 in a temporary directory and links Mesa's existing
utility libraries. Eight synthetic strings cover empty, exact fit and
growth boundaries. The check compares every byte after ownership transfer,
including the terminator, and exercises forced relocation, allocation
failure and real resizing. It prints the sum of buffer capacities. The
inputs deliberately favour spare capacity. Allocator rounding, retained
pages and compiler memory can make actual savings much smaller.

For the game trial, hold the compilation limit constant. Compare paired
fresh-cache launches and repeat separately with warm caches. Verify output,
peak memory and time to first use before drawing a conclusion.

## Separate allocator relief trial

Copy `macos/patches/mesa/experimental/0021-kk-malloc-relief.patch`
alongside 0019 in the disposable build above. Patch 0020 is optional.
Rebuild the driver and enable only for the selected diagnostic process
with `KK_MALLOC_RELIEF=1`. Remove the setting and restart to disable it.

The driver first asks for relief after 16 successful compute or render
pipeline builds. Subsequent requests require at least 16 more completions
and five seconds since the last request returned. The counters are shared
by devices in one loaded driver image. Another completion during a request
counts towards the next interval without waiting for that request.

Each call targets the default malloc zone with a 16 MiB goal. Apple's
[allocator implementation](https://github.com/apple-oss-distributions/libmalloc/blob/main/src/malloc.c)
walks registered zones under a global lock when passed a null zone.
This trial avoids that walk and never requests maximal relief.
It runs synchronously after temporary Metal objects and the compiler
permit are released. It creates no asynchronous teardown work. The allocator
can still take locks, delay the caller or increase later allocation costs.

`G8 relief` prints the successful completion count, goal in bytes, the
actual allocator return value in bytes and elapsed microseconds for
the call. A zero return is a valid result. Requests can exceed their goal.
The default zone extends beyond shader data. These figures cannot measure
a sustained drop in resident memory or memory used by another process
such as the Metal compiler service. Keep other settings fixed and compare
matched launches, pressure, frame gaps and total startup time. The
pipeline timer excludes the call, so check relief duration separately.

Run `macos/tests/check-malloc-relief.sh` on macOS. It checks disabled
settings, both interval boundaries, overlapping callers and reported
values with a simulated clock. A final isolated process checks the logged
byte count against the native allocator return. It needs no game.
