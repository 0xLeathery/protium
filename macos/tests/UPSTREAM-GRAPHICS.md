# Graphics candidate review for 007 First Light

19 December 2026, Protium `9bbd392f`. Primary [G3](https://github.com/0xLeathery/protium/issues/68),
supporting [G7](https://github.com/0xLeathery/protium/issues/72). All candidates
remain **on hold** for adoption. These are source checks. No installed runtime,
game cache, frame rate or player data was changed or measured.

## Independent patch trials

Each trial starts with the Mac build script's pinned commit. The local column
adds Protium's full numbered series in build order. The last column then adds
the [experimental series](https://github.com/0xLeathery/protium/tree/11670889/macos/patches/mesa)
0009 through 0011 **after** the candidate. Keep these patches in their own
directory because the current Mesa series already uses numbers 0009 and 0010.

| Candidate | Clean pin | With local series | Then experimental cache series |
| --- | --- | --- | --- |
| Mesa control `7bbfd48b` | Baseline | Applies | Applies |
| [Mesa shader text ownership](https://github.com/athei/mesa/commit/eb7437e47462ec9133ea29ac424b298a536d066f) | Applies | Applies | Applies |
| [Mesa timeline waits](https://github.com/athei/mesa/commit/ec4684d47860553b33891d8fe37675d36ad808d1) | Applies | Applies | Applies |
| [DXMT build isolation](https://github.com/athei/dxmt/commit/d9437dd7ca971b2bfbe977718502a0a792315bcf) | Applies | Applies | Separate renderer |
| [DXMT shutdown](https://github.com/athei/dxmt/commit/8215cdb4d075ef992164283e09dd12546d403d02) | Applies | Conflicts | Separate renderer |

### First priority for G7

1. Establish the cache-only control first. Use disposable cache locations.
   Keep vkd3d translation, Mesa source reuse and compiled Metal pipeline reuse
   separate. Check for actual hits and a successful reopen. A quick call alone
   cannot prove reuse.
2. Trial the shader memory change separately. It moves later stages' source
   into the vertex stage and serialises empty strings for moved fields. Test
   a graphics pipeline with vertex and fragment stages, including statistics
   queries after reload. A compute-only cache exercise misses that ownership
   change. Compare peak memory, stalls, correct rendering and controls in 007
   and the Vulkan control. Exercise incompatible caches and interruption.
3. Trial timeline waits separately. Delay a host signal beyond four seconds
   and check the queue cannot complete dependent work before the signal.
   Then verify forward progress. A correct wait can increase elapsed time.
   Do not count that as evidence of slower shader compilation.

### Related reviews

- [G4](https://github.com/0xLeathery/protium/issues/69) · DXMT `01e59e9b`.
  Shutdown conflicts in `d3d11_pipeline_cache.cpp` near line 190. Local 0009
  already changes scheduler destruction order. Upstream also checks for stop
  before taking another task in `dxmt_tasks.hpp`. Preserve local 0009 until
  that difference is reconciled and busy shutdown is tested. The isolation
  patch uses a Mach9 directory and an airconv source and LLVM salt. Verify
  the Protium namespace and changed-build cache misses before adoption.
  Keep launcher DXGI activity separate from DX12 game work.
- [G5](https://github.com/0xLeathery/protium/issues/70) · The [Mac fork comparison](https://github.com/athei/vkd3d-proton/compare/c5e2c9b8c55872893e3ba47d60448dd4f35185ef...1c2521d999cea0563567bc0f8864634d9bdd6ed1)
  changes dxil-spirv from `788f3e22` to `7ce4a2d2`. Test the matching translator
  and driver together. Keep the zero-length and oversized buffer-view fixes
  until both edge cases pass. Require comparable DX12 rendering and pacing.
- [G6](https://github.com/0xLeathery/protium/issues/71) · Hold mtld3d at
  v0.15.3 pending architecture and interface checks against [v0.19.1](https://github.com/athei/mtld3d/releases/tag/v0.19.1).
  Retain [Wine](https://github.com/0xLeathery/protium-wine/commit/eaa5983f6033bca02e678105477128e1faa9285e)
  and verify the server watcher stays active during recorder-off tests.
  Hold FEX at `83d5b75d` and test the [disk cache version change](https://github.com/athei/FEX/commit/a51beb137fe357bd724a40a4fb5077601fed89fa)
  in isolation so CPU translation misses cannot be mistaken for shader misses.

Keep the dependencies on each issue. Compare one candidate at a time against
the [matched baseline](MATRIX.md) with identical quality. Roll back by selecting
the original pinned package and its untouched cache locations. Require a fresh
baseline after accepting an upgrade.

## Reproduce the source checks

From the repository root, set `BUILD_ROOT` to a directory containing the
existing `mesa-src` and `dxmt-src` Git clones with the pinned objects available.
The optional cache trial requires local commit `11670889`. Use Bash with an
authenticated GitHub CLI.

```bash
(
  set -euo pipefail
  : "${BUILD_ROOT:?Set BUILD_ROOT first}"
  work=$(mktemp -d)
  echo "Review files in $work"
  for change in \
    mesa/eb7437e47462ec9133ea29ac424b298a536d066f \
    mesa/ec4684d47860553b33891d8fe37675d36ad808d1 \
    dxmt/d9437dd7ca971b2bfbe977718502a0a792315bcf \
    dxmt/8215cdb4d075ef992164283e09dd12546d403d02
  do
    gh api -H 'Accept: application/vnd.github.patch' \
      "repos/athei/${change%/*}/commits/${change#*/}" > "$work/${change#*/}.patch"
  done
  git archive 11670889 macos/patches/mesa | tar -xf - -C "$work"
  python3 -IB macos/tests/upstream_graphics.py "$BUILD_ROOT" "$work" \
    --cache "$work/macos/patches/mesa"
)
```

The script uses disposable Git indexes. A conflict is a reported finding, so
review the output against the table even when the command exits successfully.
Missing inputs or a broken local series stop the check.
