# G9 · Local shader preparation

The shipped provider registry is empty. The 007 install examined on
19 December 2026 (Steam 5283790, build 25435900, previously launched)
contained both `Retail/PipelineCache.bin` and `Retail/vkd3d-proton.cache`.
There was no per-title Steam shadercache directory in that library.
The files alone do not establish which came with the install, a supported
input format or exact Metal pipeline descriptions. A clean first-install
inventory and a title provider remain open. Never overwrite either file.

`shader_worker.inventory(app, install)` checks the presence and size of
those two files only. `command(app, install, action)` returns the same
unavailable state for status, manual, resume, pause or auto. No compiler,
game, Steam process or network request starts. The shared beta and release
packager copies the worker and generates `shader-apps.txt` only for reviewed
app IDs in `SUPPORTED_APPS`. The Steam path can bypass preflight entirely
when that file is absent. Never enable a title just by adding its ID.

## Provider contract

A reviewed provider runs inside a utility process and owns live context,
trusted inputs, process limits and the GPU correctness check. Never load
Python, helper executables or unvalidated archives from the game. Supply
a dedicated private cache root, separate from player files and Steam.
The host calls `step` once per unit and samples real conditions via a
callback. The host must recheck preferences between steps, cancel if
Play Now is chosen, and keep the regular game path available on failure.

- `context()` must return a new reading of the full compatibility context.
  Include the exact GPU and OS build, runtime and driver versions, compiler
  options and graphics settings. Change provider identity on format or
  representation changes. `units()` returns a bounded set of SHA-256
  identities covering source bytes, stage, entry point, all dependencies
  and complete pipeline state. A cache hit on another stage proves nothing.
- `prepare(identity)` returns at most 32 MiB of bytes. `verify(identity,
  bytes)` must reopen the payload and check the expected result.
  `reopen` returns a verified payload or a miss. Treat digests as checks
  against accidental corruption only. Use ordinary compilation on a miss.
- One nonblocking writer lock per root serialises preparation. Each entry
  is published by replacing a file after writing and syncing a private
  temporary file. Restart removes leftover worker temporaries. Older
  entries outside the current input set are evicted oldest first within
  a 256 MiB per-app payload and checksum quota. Keep 512 MiB free. A full
  job larger than the quota requires ordinary compilation.
- Unknown conditions, gameplay, heat or pressure pause admission. Manual
  mode persists across ticks for that compatibility context. Automatic
  ticks require external power and idle time unless advancing a manual
  request. A manual request can start immediately on battery. After a
  safeguard pause it requires `resume=True` on battery. Cancellation keeps
  completed units and clears manual mode. No step interrupts an in-flight
  compiler call. The provider must bound its own work and handle timeouts.

## Validate

Run in a disposable source checkout on a Mac with Xcode and a Metal GPU.

```sh
python3 -IB -m unittest discover -s macos/tests -p test_shader_worker.py
python3 -IB macos/tests/check_shader_replay.py
```

The second command builds an original compute fixture with known inputs.
One process serialises an archive. Separate processes require a binary
archive hit and check all 1,024 output words, including after the cache
is reopened. The second worker step must avoid a second build. Metal
still creates a library. A pass establishes this controlled replay only.
It establishes neither compatibility with 007 nor launch savings. Both
commands use disposable private folders. No distribution is enabled.
