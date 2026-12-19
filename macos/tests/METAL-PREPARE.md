# G9 · Background Metal pipeline preparation

Run `macos/tests/check-metal-prepare.sh` on a Mac with Metal and Xcode
command line tools. This standalone compute experiment requires GPU access.
It leaves Steam, games and the installed runtime alone. A missing device,
compiler error, wrong result or failed invariant returns a non-zero status.

## Reading the output

Each pair uses the same shader and seed. The foreground path calculates
65,536 CPU reference values and then builds the pipeline. The other path
starts a single utility worker before the same CPU work. Both dispatch
the GPU kernel and compare every output word. The first mode alternates
between pairs.

- `demand_ms` measures foreground time spent acquiring the pipeline after
  CPU work. It includes waiting for a matching job to complete.
- `total_to_ready_ms` measures elapsed time from before submission or CPU
  work to obtaining the pipeline. Both columns exclude GPU dispatch and
  validation. Values round to the nearest microsecond.

Metal can reuse prior work within and across runs. The first request can
also pay for initialising the compiler. Compare both orders and repeat the
command. A faster second request cannot establish a benefit from threading.
The CPU work provides a known opportunity for overlap. A game may have
less time available or contend for the same resources.

## Safety and scope

One owner can submit one job at a time. The device, source template, entry
point and compiler options are fixed for the slot's lifetime, so the complete
32-bit seed identifies the variant. The slot retains one result, rejects
duplicate and excess submissions, and waits for outstanding work on close.
An unrelated demand builds synchronously and leaves the prepared result
available. A failed preparation retries synchronously. The test checks
capacity, mismatched and matched demands, and closure with a job submitted.
It does not inject compiler failure.

The reference and output buffers use 256 KiB each. A synchronous miss can
run alongside one worker. Metal's internal compiler memory is outside this
bound. No timing threshold gates correctness.

Before considering 007 First Light, measure where DX12 pipeline requests
block during matched gameplay. A driver trial needs complete pipeline keys
and device ownership, retained entries within a memory budget, cancellation
and device teardown checks. This test exercises neither the game's render
pipelines nor the Vulkan translation layer. It establishes no game speedup.
