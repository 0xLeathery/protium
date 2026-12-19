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
