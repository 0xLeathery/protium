# 007 First Light performance comparison

From the repository root run the local check on a private JSON file.

```sh
python3 -IB macos/tests/first_light_gate.py < trials.json
```

The input object has exactly two keys, `first` and `repeat`. Each contains an
array of at least three pairs. Each pair is a two-element array of session
objects **in launch order**. Alternate baseline first and candidate first.
The two order counts may differ by at most one in each cache state.

## Record each attempt

Use the [matrix fields](MATRIX.md) for app 5283790. Use a unique session
label, phase `gameplay`, observed normal runs and the enclosing key as
`cache`. Use the same hardware, power, display, software settings, graphics
path, game build, monitoring, timing method and gameplay route throughout.
Only the tested Protium or runtime build may change. Give each arm a stable,
distinct combination of these two version labels. Keep the machine idle
apart from the test, let it cool between runs and document background load.
Use isolated empty test caches for first runs and equivalent, independently
primed caches for repeats. Preserve the player's existing caches.

Add the following fields to **every** matrix row.

| Field | Evidence |
| --- | --- |
| arm | `baseline` or `candidate` |
| power | Stable matrix label for the power source and energy mode |
| menu_ms | Positive integer milliseconds from issuing the Steam launch request to the first visible menu focus change after the same navigation input, on one monotonic clock |
| responsive_menu | A human witnessed the expected menu response |
| quality_preserved | A human verified equivalent visual quality and correct rendering |
| complete_timing | The observer verified uninterrupted independent timing coverage |
| frames_us | Strictly increasing integer gameplay presentation timestamps in microseconds relative to the displayed frame starting the agreed route. Include zero and every frame through the first at or after 90,000,000 |

Use JSON booleans for confirmations and whole seconds for total elapsed
session time from request through the gameplay sample. Follow the same input
procedure on every run. Keep crashes, unexpected prompts, interruptions and
unresponsive launches in the trial set as failed or interrupted rows with
nulls for unavailable fields. Stop timing at 300 seconds without a menu
response and record a failure. Never substitute a timeout value for success.
Frame summaries, sparse long-frame logs and presentation callbacks alone
cannot establish both complete timing and a responsive menu.

## Interpret the result

For each gameplay interval strictly longer than 100 ms, count its full
duration inside the 90-second window, clipping only the final overhang.
Compute the percentage reduction from baseline to candidate per pair for
menu time and total gap time. Both cache states must independently reach
median reductions of at least 20% for menu time and 30% for gap time.
A baseline with zero gap time cannot establish a relative improvement.

Exit 0 means the supplied trials meet both targets. Exit 1 means a target
was missed. Exit 2 means the evidence is invalid or insufficient. The check
trusts supplied identities, timestamps, coverage and human observations.
It cannot authenticate a run or measure noise. Repeat unchanged builds
separately to estimate variation before drawing conclusions. A passing
screen alone does not establish release readiness.
