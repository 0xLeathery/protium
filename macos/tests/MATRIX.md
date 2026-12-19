# Match two Steam sessions

Start from the [tested games](../compat/games.json). These historical reports
identify candidates. They do not establish a matched performance baseline.

| Steam app | Historical graphics evidence | Build, runtime, Mac, scene and controls for this pair |
| --- | --- | --- |
| 2950790 IRON NEST | D3D11 and D3D12 reported, keep paths separate | Unknown |
| 979070 Just Die Already | D3D11 reported | Unknown |
| 493520 GTFO | D3D11, menu only | Gameplay unverified |

## Make a local pair

From the repository root, replace the app ID with one you have recorded.

```sh
macos/steamplay benchmark 2950790 --json | python3 -IB macos/tests/comparison_matrix.py --passive
```

Copy the **template array** into a private file. Keep the original timing
report and its flags alongside it. For a run without the recorder, use the
same row format with independent timing evidence. Only fill gaps backed by
the specific attempt. When overlapping launches or log rotation make identity
uncertain, leave session null. Do not identify a renderer from loaded DLLs
or a DXGI counter. Leave unsuccessful attempts in the record.

| Fields | Evidence to enter for each row |
| --- | --- |
| session, source | Unique local attempt label, reused for duplicate records. Use observed for a witnessed run or synthetic for a simulation. Never relabel simulations. |
| app, game_build, protium | Positive integer Steam app ID and installed build ID at launch, exact Protium version or commit. |
| runtime, graphics_path | Reference to the actual loaded binary versions or hashes and confirmed API and backend chain. |
| mac, chip, memory_gb, os | Model identifier, exact chip variant, integer unified memory in GB and macOS build. |
| display, resolution, settings | Display reference including refresh, scaling and HDR, render size such as 1920x1080 and a reference to effective quality, upscaling, sync and frame cap. |
| phase, scene, cache | startup, menu or gameplay. Reference the same save, route, actions and measurement window. Use first or repeat only with known cache history. |
| mode, monitoring, overrides | normal or debug, recorder on or off, boolean for experimental, logging, HUD, display or environment overrides. Check the original flags. |
| visible_output, controls_verified | Boolean observations. Verify correct rendering directly. Gameplay also requires a tester to confirm input changed the game as expected. Black output fails even with presents. |
| outcome, seconds, timing_method | completed, failed or interrupted from the game itself, positive integer session duration and reference to the measurement procedure. A wrapper exit alone cannot establish completion. |

Use JSON booleans and null for unknowns. Use short stable labels with letters,
digits or `.,_+@-` and keep a private key describing the exact procedure and
configuration each represents. Change the label if anything changes. Never
paste raw settings, paths or command lines. The tool checks supplied conditions
and cannot authenticate a tester or verify timing coverage.

```sh
python3 -IB macos/tests/comparison_matrix.py < pair.json
python3 -IB macos/tests/comparison_matrix.py --experiment overhead < pair.json
```

Repeat requires identical monitoring. Overhead requires one on and one off
with the same independent measurement method. Both require distinct sessions
lasting at least 90 seconds. Only matched_conditions can proceed to timing
review. Check sample coverage and missing intervals separately before using
any measurements. A scene difference alone is trend_only. Other differences
or a missing peer are unmatched. Missing evidence is incomplete. Failures,
short sessions, simulations, Debug, overrides and failed visual or control
checks are excluded. Inspect both row checks even when one exclusion dominates.
No result establishes a speed improvement or changes a compatibility rating.

## Check a proposed recorder-off session

Before accepting a control, check each available file for that exact attempt.
Supply one game log, a detailed recording file or a single matching run record.
Check launch time and file identity before using a rotated log. Never mix games
or start times in the input.

```sh
python3 -IB macos/tests/recorder_baseline.py --audit-control < steamplay-run.log
```

- Exit 1 and `recorder_detected` reject the attempt. Inspect the signal names.
  Process and audio reporting, DXGI, Vulkan and OpenGL frame counters, and
  post-session recording are separate. Setting `WINE_PROCESS_STATS=0` alone
  cannot provide an off control. A launcher or helper can also contribute.
- Exit 2 and `unverified` mean no recognised evidence was found. Empty,
  truncated or quiet logs cannot establish that instrumentation was disabled.
  Any read or parsing failure also leaves the run unverified.

There is no success exit for this check. Confirm independently that the
runtime disables the counters themselves before labelling a run off. In
particular, the audio callback can increment counters without printing a
summary. Do not include raw logs or detailed rows in a public report.

## Sample CPU and memory outside the recorder

On macOS, compile this optional test helper in a temporary directory.
Use Activity Monitor to identify the already running processes for the
window. Replace the example process IDs with those you verified.

```sh
work=$(mktemp -d)
cc -std=c11 -O2 -Wall -Wextra -Werror -o "$work/recorder-resources" macos/tests/recorder_resources.c
"$work/recorder-resources" 90 1234 5678
```

The first argument is whole seconds (1–3600). Use at least 90 for a
baseline. The remaining arguments are a fixed set of unique process IDs.
Keep equivalent roles in scope in both modes. Include required helpers
and discard the comparison if the workload moves to an untracked process.
The tool does not discover children or launch or stop anything.

It takes a starting sample and polls macOS every 250 ms through the end
of the window. Match the independent presentation trace to
`start_monotonic_ns` (macOS CLOCK_MONOTONIC, not wall time) and `seconds`.
Check `samples` is four times the duration plus one. Inspect `max_delay_ms`,
the largest delay from a scheduled sample to completing the process reads.
Discard comparisons if timing uncertainty could explain the result. A missed
period, failed read, changed process identity or counter regression aborts
without a summary.

Copy only `cpu_seconds` and `peak_memory_mb` into the measurements below.
CPU is aggregate user plus system time over the window. Peak memory is
the largest sampled sum of resident bytes divided by 1,000,000. It can count
shared pages twice and miss short peaks. This does not measure frame times
or prove recording is off. Use the same sampler in both modes.

## Measure recorder overhead before testing a candidate

From the checkout run `python3 -IB macos/tests/recorder_baseline.py < pairs.json`.
This offline tool does not start games, change settings or disable monitoring.

1. Choose one game build and a repeatable route. Keep the C1 conditions above
   fixed, including effective quality, hardware, runtime and cache state.
   Use the same duration of at least 90 seconds throughout. Record the route,
   power state and timing procedure privately before starting.
2. Use at least three pairs as an initial screening minimum. Alternate the
   starting mode between pairs to reduce ordering bias. Each pair needs one
   ordinary monitored session and one independently verified recorder-off
   session. Confirm frame, process and audio instrumentation are disabled in
   the control. Hiding the HUD or omitting the history file is insufficient.
   If the runtime has no verified off switch, leave the baseline pending.
3. Measure both modes independently using the same clock, workload, process
   scope, memory definition and sampling cadence. Capture presentation
   intervals and CPU time for the same process group including recorder work
   inside the window. Measure peak resident memory in MB with the same
   sampling method. This excludes post-session processing. Validate the
   source covers the full window. Count missing intervals separately from
   real long frames. Keep every attempted pair, including interrupted runs.
4. Supply a JSON array of pairs. Each pair is an array of two objects.
   Each object has a `conditions` row as documented above and a
   `measurements` object shaped like this invented example.

```json
{"frames":6000,"missing_intervals":0,"median_ms":16,"p95_ms":20,
 "p99_ms":30,"worst_ms":110,"cpu_seconds":38,"peak_memory_mb":950}
```

Incomplete, simulated, unmatched or reused sessions and missing measurements
block the entire set. The analyser trusts supplied measurements and identities.
It cannot verify external timing, prove monitoring was off or reconstruct
a missing period. Preserve the underlying private evidence for review.

The output gives per-mode minimum, median, maximum and range. Overhead is
the signed monitored value minus the disabled value within each pair. Inspect
the maximum worst gap even if the median is unchanged.

Before looking at any candidate, freeze the per-metric screening threshold
from this unchanged build. Use the monitored range plus the largest absolute
paired difference as a conservative noise allowance in the metric's own units.
A candidate median change must exceed that allowance to warrant investigation.
Repeat if the threshold is unstable or zero. This is a screening heuristic,
not a confidence interval or a release decision. Never pool different scenes,
Macs or graphics paths.
