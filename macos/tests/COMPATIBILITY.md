# Protium compatibility testing priorities

These estimated milestones assume a dedicated test Mac, an isolated Steam account and access to the selected titles. Until those are available, use simulated runs to test the framework and mark real game results as untested.

1. **Define a repeatable game test.** QA and product agree on what counts as a successful install, launch, gameplay session, exit and relaunch. Record the game and build, Protium version, Mac and OS, settings, actions, expected result and observation at each stage. **Week 1** delivers one shared checklist and a result format that distinguishes failed, blocked and untested stages.
2. **Automate the repeatable steps.** Test engineering runs the same sequence twice from a known starting state, records the first failing stage and compares the two reports. Keep a tester checkpoint for playable controls and correct rendering. **Week 2** delivers two comparable reports and a simulated failure that the runner detects at the correct stage.
3. **Classify failures from evidence.** Test and runtime engineers use confirmed examples to distinguish Steam, Wine, FEX, graphics, missing dependencies and external launchers. Show the supporting observation and return “unknown” when the cause is unclear. **Week 3** delivers a first classifier tested against labeled cases, with incorrect and unknown results counted separately.
4. **Choose runtime settings automatically.** Runtime engineering detects a game requirement, applies a matching configuration and preserves explicit user choices. **Week 4** delivers one reversible rule checked against the default configuration on a matching title and an unaffected control.
5. **Fix a shared compatibility problem.** Runtime engineering prioritizes a failure reproduced across titles, isolates the responsible component and adds a regression test. **Week 5** delivers a candidate fix with before-and-after results for two affected titles and one unaffected control, or records what evidence is still missing.
6. **Bring testing and recovery into Protium.** App engineering and design show the failed stage, likely cause and selected settings in the interface. Let users review diagnostics, restore previous settings and retry. **Week 6** delivers an in-app walkthrough from a simulated failure through recovery and a successful rerun.

## Run the first implementation

From the repository root with an existing Python 3, use a fresh temporary directory.

```sh
trial=$(mktemp -d)
python3 -IB macos/tests/compatibility_walkthrough.py > "$trial/runs.json"
python3 -IB macos/steamplay compatibility "$trial/runs.json"
python3 -IB macos/steamplay compatibility macos/tests/compatibility-sample.json --summary
python3 -IB -m unittest discover -s macos/tests -p test_compatibility.py
```

The walkthrough repeats one synthetic scenario twice using disposable files.
Expect two passes and one matching repeat. The separate sample contains two
simulated graphics failures and one simulated successful build comparison.
These demonstrate reporting only. They provide no compatibility evidence.

In a build containing this change, choose **Protium → Review Compatibility
Test…** and select either JSON file. The dialog summarizes up to four runs
with diagnostic suggestions. Use the CLI without --summary for full results.

## Record and compare

Copy the sample array format. Use stable game IDs, exact game and Protium
builds, Mac chip, OS build, a repeatable scene or scenario ID and a settings
profile identifier. Use default only when there are no overrides. Identify
simulations as synthetic. Reserve observed for actual checks by an entitled
tester on an isolated test system. The tool trusts that declaration.

Begin each repeat with the same starting snapshot. Verify the installed
build, reach an interactive menu, test input and rendering in the specified
scene, quit normally, then relaunch and revisit the scene. Use pass, fail
or blocked and a short redacted observation at each step. A gameplay pass
requires tester_confirmed set to true. Stop on failure or an unmet
prerequisite. Omitted stages stay untested. Never enter raw logs or secrets.
The full JSON includes the observations. Keep results local.

Compare outcomes across builds only when other conditions match. A shared
candidate groups failures by source, build, Mac, OS, settings, stage and
likely area. Confirm a common cause independently before changing a runtime.
The classifier recognizes a limited set of phrases. Unknown or ambiguous
evidence warrants investigation. The OpenGL preview is a proposed trial
for explicit version requirements on default settings. No setting is saved.
No automatic live game control, repairs or gameplay verification are included.

## Launch diagnostics and reversible trials

Run these commands from the repository root. They need only Python 3 and
the checkout. The tests invoke the real record command against temporary
synthetic logs with system logging disabled. No game or service is launched.

```sh
python3 -IB -m unittest discover -s macos/tests -p 'test_compatibility*.py'
python3 -IB macos/steamplay compatibility macos/tests/compatibility-sample.json --trial
```

The sample produces two temporary OpenGL trials with WINE_USE_EGL set to
1 and restored true. The passing control has no trial. The adapter uses
Protium's game_exports with explicit settings and a private dictionary.
It restores the dictionary on exceptions. It never exports to the process,
writes a settings file or starts a game. Mixed and observed batches are
refused. A custom profile, missing recorder settings or nonempty recorded
environment prevents a recommendation for attached runs.

**Recorder contract.** The optional PROTIUM_COMPAT_DIAGNOSTICS=1 flag on
the recorder adds compat_signals to local run rows when the header and
single game marker match the app. Only the last 65,536 characters after
that marker are classified as game evidence. Earlier installer failures
are recorded separately in compat_install. The new field contains fixed labels only.
Existing deployments and the public report schema are unchanged by default.
Never share results.jsonl or private launch logs.

For a controlled test, attach a projection of the matching recorder row as
run on the appropriate step. Use the expected log_id on the step to check
identity. For example, in a synthetic record for game "77" and Protium
"0.7.2", following a successful install, a launch step could be

```json
{
  "stage": "launch", "status": "auto", "log_id": "123@2026-12-17 11:22:33",
  "run": {
    "by": "run", "app": 77, "protium": "0.7.2", "end": "crash",
    "log_id": "123@2026-12-17 11:22:33",
    "compat_signals": ["Graphics", "modern-gl"], "settings": {"env": []}
  }
}
```

Use a nonempty placeholder list when the fixture has custom environment
values. The adapter does not copy them into the report. Automatic status
maps abort, crash and hang to failure at the supplied stage. An ordinary
end stays untested without an explicit observation. A missing or conflicting
signal leaves the likely cause unknown. A record without log_id cannot be
paired safely. Continue using the original manual steps for these cases.
Identity comparisons rely on the tester providing a trustworthy association.
The classifier infers a likely area and cannot prove the underlying cause.

### Early startup failures

The launcher can stop before the game recorder starts. For a disposable
fixture, use an explicitly selected log with its original Protium header.
The following example only reads a synthetic file and prints JSON.

```sh
trial=$(mktemp -d)
printf '%s\n' ':: 2026-12-17 11:22:33: Protium 0.7.2, app 77, fixture' \
    'steamplay-run.sh: error: no Wine in /fixture' > "$trial/fixture.log"
python3 -IB macos/steamplay compatibility --preflight 77 "$trial/fixture.log"
```

Expect Wine. The reader rejects mismatched app IDs, combined sessions,
unrecognized failures and files larger than 1 MiB. It never searches
Steam folders or writes results. Attach a preflight run only to the matching
launch or relaunch. An installer observation followed by a game start uses
the separate installer type, which cannot count as a failed game run.

The parser pairs each installer result with its own command and accepts
Windows reboot success codes. Missing Wine and wineboot errors point to
Wine, missing Windows Steam client DLLs and component timeouts to
Dependencies, and a failed EA installer to External launcher. These are
diagnostic leads. Negated and optional OpenGL mentions must not trigger
trials. Only synthetic, default-profile trials can use the OpenGL export.

### Automatic diagnostics in Games

When the app refreshes, the Games page can explain the latest recorded
Windows session without importing JSON. The analysis uses the same local
results already loaded by app-state. It does not open game logs, rescan
game files, send reports or change settings. Detailed recorder signals
still require opt-in. A crash without a unique signal has an unknown cause.
A long lock wait alone does not establish a hang. Ordinary exits and newer
player verdicts suppress diagnostic hints.

The analysis considers installed, idle Windows titles with a session ID
and matching Protium version. D3D, Vulkan, OpenGL and .NET module names
describe what loaded. They cannot establish what failed. Repeated and
cross-game patterns require the same end condition, likely cause, known
module set and recorded settings. Duplicate IDs count once per game.
These are leads for comparison, not verified shared bugs. The recorder
does not pin game build, machine or scenario for these comparisons.
Use matched test reports to investigate a possible regression.

Run the recorder-to-app-state check in an isolated checkout with

```sh
python3 -IB -m unittest discover -s macos/tests -p test_compatibility_intelligence.py
```

The fixture removes its own synthetic log before refreshing and verifies
that the refresh leaves its files unchanged. The native UI still needs
a Mac build and a visual check. Failures before the recorder starts
continue to use the separate preflight reader.

## Pre-launch checks and one-time recovery

The launcher identifies failures before a game can produce a session record. Check
the existing launch log for `Protium preflight failed` and the error immediately
after it. Steam files, the client process, game files, Wine startup and missing
Windows Steam DLLs are checked at their normal launch steps. A category identifies
the failed check. It cannot establish entitlement, successful login or gameplay.

Both launch modes stop with a Settings error if Protium cannot read an existing
`game-settings.json` or the selected game's entry is invalid. Check the file
and that game's options before retrying. Missing settings use defaults.
An invalid entry for another game does not block launch. The offline
`steamplay compatibility --preflight APP LOG` reader reports the same category.

If the configured Wine is missing, an ordinary launch leaves a new prefix
uncreated so an approved retry is still possible. Existing folders, even
empty ones, remain ineligible for a runtime switch.

Recovery prompts are off by default. In a disposable test environment only, pass
`PROTIUM_PREFLIGHT_RECOVERY=1` to the launcher process for one launch. Do not save
it in game settings. This enables prompts only. Cancel is the default. A timeout
(60 seconds), unavailable dialog or unexpected reply stops the launch.

- **Check Steam Once** repeats the client check once after you start Steam yourself.
  Nothing opens, closes or signs into Steam on your behalf.
- **Use Bundled Wine Once** is available only for a missing configured runtime,
  the expected app bundle layout and an absent Windows prefix. Approval selects
  that runtime for this launch. A changed binary identity or a newly created prefix
  blocks the switch. Existing prefixes are never migrated by this action.
- Other failures stop with diagnostics. Review them manually.

To return to normal, omit the flag on the next invocation. No approval or runtime
choice is saved. A pending detailed log remains queued for an ordinary launch.
Normal first launch can create a prefix and install game components. These effects
are not undone when the runtime override expires. Use disposable data.

Run the isolated replay from the repository root:

```sh
python3 -IB -m unittest discover -s macos/tests -p test_prelaunch_recovery.py
```

It copies the launcher into a temporary bundle, simulates Steam and dialog replies,
checks settings bytes, inode and modification time, and stops before invoking Wine.
macOS also compiles the prompt without displaying it. This does not verify a live
dialog, Wine startup or a game.
