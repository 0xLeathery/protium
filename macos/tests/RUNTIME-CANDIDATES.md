# R1 runtime review

Run from a full source checkout before changing runtime defaults.

```sh
python3 -IB macos/tests/runtime_candidates.py "$previous" "$candidate" > inputs.json
python3 -IB macos/tests/runtime_candidates.py "$previous" "$candidate" --review review.json
```

Use the previous released source revision and proposed revision. Both must
be available locally. Exit 1 flags any untested, held or rejected component.
Exit 2 indicates invalid evidence or an unreadable revision. Exit 0 clears
only this source comparison. It does not authorise release. An unchanged
source inventory says nothing about an installed binary or gameplay.

The inventory lists default pins, Git submodules, build recipe blob IDs
and top-level patch blob IDs in filename order. Compare actual applied
patches, environment overrides, toolchain, runtime file digests and signed
package identity against the build log separately. Experimental subfolders
are excluded. Record their exact patch order and IDs in each trial.
Treat any unexplained difference as untested. Keep private trial data local.

Copy the two full commit IDs from the report into a local review file.
For each changed component, choose adopt, hold or reject independently.
Adoption requires a reviewer to check comparable baseline and candidate
results, controls and a tested rollback. The tool checks for filled fields.
It cannot judge whether the comparison was fair.

```json
{
  "previous": "<previous commit>",
  "candidate": "<candidate commit>",
  "decisions": {
    "mesa": {
      "decision": "hold",
      "baseline": "No responsive menu",
      "candidate": "Offline fixture only",
      "controls": "Gameplay outstanding",
      "rollback": "Restore previous package and verify Steam relaunch"
    }
  }
}
```

## 007 First Light, Steam 5283790, 19 December 2026

Reference source 9a9e8f18. The local archive runtime is a separate test
configuration. No matching playable baseline or verified rollback yet.

| Candidate | Decision | Evidence needed before reconsideration |
|---|---|---|
| G3 sampler loop | Hold | Correlate the slow library calls with this pattern, compare sparse and ordinary outputs, then time the game |
| G7 Metal archive | Hold | Verify hits in a second game process and measure library work still required |
| G8 compiler limits and allocator relief | Hold | Compare memory at equal pipeline counts. Prior relief returned zero bytes. Reproduce the unexplained exit separately |
| G9 preparation | Hold | Confirm authorised complete inputs, actual game reuse, preparation cost and launch savings |
| Shared shader packages | Hold | Record redistribution permission and platform terms, provenance, signed manifests, hardware scope, invalidation and revocation. Leave uploads and distribution disabled |

Test each change alone. Keep build, quality, power mode, hardware and route
fixed. Retain interruptions and compare first and repeat launches separately.
Require at least 20% less time to a responsive menu and 30% less gameplay
time in gaps over 100 ms in both cohorts. Confirm equivalent rendering,
memory headroom, stability, privacy and other graphics paths before adoption.
For rollback disable the experiment, restore the previous verified runtime
and settings, leave saves and Steam caches intact, relaunch via Steam and
record the result with the linked issue.
