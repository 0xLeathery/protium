# Local Wine patches

Keep the submodule at its committed revision. The macOS build applies
`*.patch` in filename order to temporary copies of the affected sources.
The mirror gets the resulting files before generation. Unchanged files keep
their timestamps. Removing a patch restores the original source on rebuild.

Use unified diffs with `a/` and `b/` paths that edit existing, non-generated
source files. Describe the pin, reason, test and retirement conditions.
Check both clean and incremental builds. Alternate Wine working copies must
also accept the series. A conflict stops the build.

## Critical section release at shutdown

Run Wave 5 item 15 to exercise the i686 exit regression with fsync off and
on. A worker pauses inside the comparison in Wine's address queue. A second
thread contends for a critical section in the same queue. The exiting
thread must finish its fibre-local storage callback and exit with code 9
within 15 seconds. Normal concurrent synchronisation remains covered by
the existing sync tests. Item 20 exercises cold and warm translation caches.

For the full stress comparison use the original i686 sync test's `endrace`
child with the same 15 second deadline and warm cache. Alternate blocks
between the original three FEX patches and the five-patch build. Require
25,000 successful exits per build with no hangs. Keep diagnostic builds
out of the measured runs.

Run `python3 -B -m unittest macos/tests/test_wine_patches.py` for the
offline build checks. See [weekly review](../../../tools/upstream/README.md)
for upstream compatibility checks.
