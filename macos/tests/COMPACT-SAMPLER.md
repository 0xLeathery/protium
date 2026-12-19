# G3 · First Light library profiling and compact sampling

**Experimental only.** This work measures library creation and checks
a possible four-corner loop outside the game. The production build
ignores this patch directory. No sampler translation changes ship here.

## Reproduce the checks

Use macOS 27, Xcode command line tools and an Apple Silicon GPU. Prepare
a private Mesa source tree at `7bbfd48b` with Protium `cc27122e` patches
through 0015, `6b9a8020` patch 0016 and `ea0b5d8c` patch 0017. Use the
bridge directory from that tree before applying 0022. These commands copy
the bridge implementation into a temporary directory and apply 0022 there.

```sh
bridge="$MESA_SRC/src/kosmickrisp/bridge"
macos/tests/check-library-profile.sh "$bridge"
macos/tests/check-compact-sampler.sh "$bridge"
python3 -B -m unittest macos.tests.test_first_light_libraries
```

The first check tests the profiling code using an invented source string
and simulated times. The second compiles and dispatches synthetic Metal
compute kernels. Neither check launches Steam. Supply an optional second
argument to either script for a separate 0017 bridge implementation file
if the headers and source are in different directories.

## Profile a consented diagnostic launch

Only in a disposable driver, stage 0022 after 0017 in the numbered series
and rebuild with the matching Mesa build script. Set `KK_LIBRARY_PROFILE=1`
for the selected launch. Leave Metal source dumps, `MESA_KK_FAILED_MSL_DIR`
and archive probing off. Remove the option and restore the previous driver
after the session. See [privacy](../../.github/PRIVACY.md).

```sh
python3 -IB macos/tests/first_light_libraries.py < private-007-launch.log
```

Use one complete Steam launch for app 5283790. `G8time` measures the
Metal library creation call. Repeat means the process has requested
the same source, language version and math options. Concurrent requests
can overlap or fail. The comparison set holds at most 65,536 keys.
Overflow is unknown for unseen inputs. A first request may hit a system
cache. `G3pipe` times Metal pipeline creation attempts separately, including
retries. An unsuccessful attempt can be followed by a successful fallback.
Existing `G8 wait` records, if provided, cover queue waits of at least
1 ms. These totals cannot be joined to individual library calls or added
together as player wait time.

For calls over one second, 0022 also counts source bytes and literal
patterns after the timed call. The parser ranks these calls. It marks
a possible min/max expansion when there are at least nine sample sites
including sparse samples, mip level queries, masks 3 and 16, and both
`fmin` and `fmax`. These are indicators. Flags may be shared, compiler
optimisations can remove expressions, and unrelated code can match.
The diagnostic cannot identify exact sampler modes, dimensions, execution
counts or shader identities. Missing evidence stays unknown. Logging and
scanning have overhead. Keep these runs separate from release comparisons.

## Offline comparison on 19 December 2026

On the M4 Pro, each pair used a fresh entry point name, identical Metal
4.1 fast math settings, and alternated which variant ran first. No application
archive was supplied. System cache state was uncontrolled. The table shows
medians in milliseconds over four pairs, including the first compile.

| Synthetic sampling | Explicit library | Loop library | Explicit pipeline | Loop pipeline |
| --- | ---: | ---: | ---: | ---: |
| Dense | 365.5 | 206.2 | 39.7 | 33.4 |
| Sparse calls on resident data | 393.2 | 217.4 | 97.8 | 55.1 |

All 16 dispatches compared 81,312 values and residency codes each,
bit for bit, using 16 sites and two array slices. The cases cover ordinary
sampling, min and max reduction, half and whole mip levels, zero weights,
edge coordinates and an opaque white border. The sparse variant uses
sparse calls for the reduction taps on fully resident data. The comparisons
check agreement among variants. A common implementation error could still
pass.

The fixture models the 2D corner sequence from
`kk_nir_lower_sampler_minmax.c`. It requests that Metal keep a fixed loop.
It does not establish whether later compiler passes keep it, how real
fragment shaders behave or whether the game reaches a menu. Prior local
007 samples had 2,714 and 1,944 sample calls, but their source predates
the current driver. Do not distribute these inputs.

Before changing translation, check current slow-call coverage, generated
code after optimisation, partially resident sparse pages, format and
border variations, mixed and dynamic samplers, visual output, memory and
frame pacing. Keep the existing fallback and key any code variant in the
shader cache. A lack of evidence on any of those checks keeps this offline.
