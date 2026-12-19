# Protium compatibility testing priorities

These estimated milestones assume a dedicated test Mac, an isolated Steam account and access to the selected titles. Until those are available, use simulated runs to test the framework and mark real game results as untested.

1. **Define a repeatable game test.** QA and product agree on what counts as a successful install, launch, gameplay session, exit and relaunch. Record the game and build, Protium version, Mac and OS, settings, actions, expected result and observation at each stage. **Week 1** delivers one shared checklist and a result format that distinguishes failed, blocked and untested stages.
2. **Automate the repeatable steps.** Test engineering runs the same sequence twice from a known starting state, records the first failing stage and compares the two reports. Keep a tester checkpoint for playable controls and correct rendering. **Week 2** delivers two comparable reports and a simulated failure that the runner detects at the correct stage.
3. **Classify failures from evidence.** Test and runtime engineers use confirmed examples to distinguish Steam, Wine, FEX, graphics, missing dependencies and external launchers. Show the supporting observation and return “unknown” when the cause is unclear. **Week 3** delivers a first classifier tested against labeled cases, with incorrect and unknown results counted separately.
4. **Choose runtime settings automatically.** Runtime engineering detects a game requirement, applies a matching configuration and preserves explicit user choices. **Week 4** delivers one reversible rule checked against the default configuration on a matching title and an unaffected control.
5. **Fix a shared compatibility problem.** Runtime engineering prioritizes a failure reproduced across titles, isolates the responsible component and adds a regression test. **Week 5** delivers a candidate fix with before-and-after results for two affected titles and one unaffected control, or records what evidence is still missing.
6. **Bring testing and recovery into Protium.** App engineering and design show the failed stage, likely cause and selected settings in the interface. Let users review diagnostics, restore previous settings and retry. **Week 6** delivers an in-app walkthrough from a simulated failure through recovery and a successful rerun.

## Match session conditions before comparing timings

Use the [comparison matrix](MATRIX.md) to check a repeat or a recorder overhead
pair. It requires tester evidence and leaves unknown conditions incomplete.

## Compare two recorded sessions locally

Run `macos/steamplay benchmark 5283790` or add `--json`. Replace the number
with the Steam app ID. Records are shown in append order, older first.
This is a read-only view of the existing [local history](../../.github/PRIVACY.md#local-performance-history).

- `incomplete` means there are fewer than two runs, a recorded failure,
  a missing duration, a session under 90 seconds or missing or invalid
  frame timings. The 90-second rule matches the game report. It cannot
  distinguish quitting early from a silent crash. A launch that never reached the recorder
  may be absent. Empty or unreadable history produces an error.
- `descriptive_only` means both recordings have frame data. Check the flags
  for setting, version, logging or graphics API differences. The current records
  cannot establish matched scenes, identical runtime binaries or cache state.
- A recorded end of `ended` only means the recorder detected no classified
  failure. It does not verify a successful game exit, visible output or controls.
  The slow-frame rate counts frames over 50 ms per minute of measured frames.
- Inspect the worst frame even when the median looks fast. The report repeats
  recorded percentiles and cannot tell whether a stall occurred during loading,
  gameplay or shader compilation. Shader totals and cumulative draw waits come
  from the matching recorder summary. Missing counters show as unavailable
  (`null` in JSON). Zero means the recorder actually reported zero.
- Treat detailed logging, custom settings and display overrides as separate
  conditions. No result establishes a speed-up or a release decision.

## Versioned local profiles

Only an explicit import writes the local SQLite store. The launcher, recorder
and offline report reader never open it. If the bundled Python lacks sqlite3,
these optional commands are unavailable. Run this isolated example from the
repository root in a subshell with a temporary home:

```sh
(
  export HOME="$(mktemp -d)"
  export STEAMPLAY_HOME="$HOME/state"
  python3 -IB macos/steamplay compatibility import macos/tests/profile-sample.json
  python3 -IB macos/steamplay compatibility profile 123
  python3 -IB macos/steamplay compatibility history 123 --json
  python3 -IB macos/steamplay compatibility evidence 123 --json
  python3 -IB macos/steamplay compatibility validate --json
)
```

All commands emit JSON. Errors go to stderr with a nonzero exit status.
The four inspection commands open an existing store read-only. Missing game
IDs return empty groups. Profile returns the newest observation per source,
history returns all in descending UTC observation order (latest insertion
breaks ties), and evidence returns the diagnostic and fingerprint projections.
Synthetic and observed groups are independent. Validation checks SQLite
integrity, schema, foreign keys and reconstructed session checksums. Checksums
detect inconsistent data, not malicious replacement or fabricated testimony.

### Import contract

Use one offline test **object** per file, up to 1 MiB, as in
[profile-sample.json](profile-sample.json). Include these fields:

- Set schema_version to 1. Use numeric strings for game (Steam App ID) and
  game_build. Use a numeric Protium version with optional -beta.N or -rc.N.
- Supply session_id as 32 lowercase hexadecimal characters, generated once
  per observation (for example with uuid.uuid4().hex). Reuse it on retry.
  Set observed_at to the observation time in UTC, YYYY-MM-DDTHH:MM:SSZ.
- Use the existing ordered steps, source, scenario and settings. Attach only
  the selected recorder projection and expected log_id as described above.
  Each distinct launch can appear once per source. The adapter checks app,
  version, log identity and any supplied run.game_build and run.session_id.
  The tester must establish build and session links absent from the recorder.
  The importer cannot independently authenticate the time or source.
- Verification defaults to source. Only observed evidence may be labeled
  reproduced or independently confirmed. These are tester declarations.
- Use a model identifier such as Mac15,2, numeric OS version and optional
  processor such as Apple M3 Pro. Use unknown where unavailable. The sample
  uses Simulated Mac and Simulated OS. Optional runtime maps wine, fex, dxmt,
  mesa or vkd3d-proton to numeric versions. Optional configuration accepts
  opengl (new/default), overlay, fsync and fexcache (on/off/default).
- Optionally put the JSON object from PR #35's fingerprint command in
  fingerprint for this exact game build. Only known findings, confidence and
  evidence kinds persist. The selected executable and build association are
  the tester's responsibility. Missing fingerprints remain null.
- The database excludes free-form notes, arbitrary settings and raw logs.
  Scenario and launch identifiers are stored as digests. Do not submit private
  material. A changed record using an existing session ID is rejected. Replaying
  identical projected evidence returns duplicate. A new observation needs its
  own identity, including after a game or runtime update.

The store is compatibility.sqlite3 under the existing SteamPlay data directory.
Profile schema 1 is independent of SQLite user_version 2. The first import
creates the tables and history index atomically. A write upgrades the initial
table-only layout after validating it. Readers never migrate. Unsupported or
unrecognized schemas are refused. Only one writer proceeds at a time, with
a five-second busy timeout. On failure retry the same observation unchanged.

Run the isolated storage tests with
`python3 -IB -m unittest discover -s macos/tests -p test_profiles.py`.

## Release comparison

Use two distinct recorded versions in the direction you want to investigate.
These commands open the existing evidence store read-only. They never run games,
import observations or change settings.

```sh
steamplay compatibility compare --baseline 0.7.2 --candidate 0.7.3-beta.3
steamplay compatibility compare --baseline 0.7.2 --candidate 0.7.3-beta.3 --regressions
steamplay compatibility compare --baseline 0.7.2 --candidate 0.7.3-beta.3 --improvements
steamplay compatibility compare --baseline 0.7.2 --candidate 0.7.3-beta.3 --app 123 --json
steamplay compatibility compare --baseline 0.7.2 --candidate 0.7.3-beta.3 --synthetic --json
```

Observed evidence is the default. Synthetic evidence is always separate.
Choose at most one result filter. The summary counts all outcomes in scope,
even when details are filtered. An app filter limits comparisons and counts to
one title while preserving its cross-game context. JSON schema 1 separates
distinct games from stage comparisons. Game counts can overlap across scenarios.
A successful query exits zero even when it identifies regressions or no evidence.
Invalid arguments and unavailable or inconsistent stores fail the query.

Compare all distinct sessions for the same game build, scenario digest, known
Mac model, processor, macOS and normalized stock configuration. Custom settings
cannot be fully matched. New stock imports reject explicit environment overrides.
Historical records rely on the original declarations. Incompatible contexts
appear separately as inconclusive. A missing release leaves a verification gap.

For each stage, pass to fail is a regression candidate, fail to pass an improvement
candidate. Fail to fail retains both diagnostic summaries. Unreached stages stay
untested. A failure without a tested baseline is newly observed. Mixed pass/fail,
blocked with decisive outcomes, a recorder wait, or multiple runtime configurations
on one side require a retest. Repeat the same build and scenario under matching
conditions. Never infer gameplay from a launch.

One decisive pair gives low confidence. Two consistent decisive observations per
side give medium, rising to high with a tester-declared independent confirmation
on both sides. Missing versions among Wine, FEX, DXMT, VKD3D-Proton and Mesa cap
confidence at low. Component changes between releases are reported as leads only.

Shared regression groups require two distinct games with matching stage, cause,
signals, termination, environment, configuration and runtime comparison. Rank
by affected titles, repeated and independently confirmed comparisons, confidence
then signature. Missing fingerprint or recorder support limits group confidence.
Counterexamples must pass that stage and share the trait on both releases.
Group summaries cannot establish a common root cause.

Run the isolated checks with
`python3 -IB -m unittest discover -s macos/tests -p test_regressions.py`.

## Cross-game intelligence

Run these read-only queries against an existing local profile store.

```sh
steamplay compatibility intelligence
steamplay compatibility intelligence --json
steamplay compatibility intelligence --app 123
steamplay compatibility intelligence --version 0.7.3-beta.3
steamplay compatibility intelligence --synthetic
```

Combine filters in any order. Default reports use observed sessions only.
Synthetic reports describe fixtures only. No imports, scans or settings changes
occur. A missing or invalid database returns an error, while no matches is a
successful empty report. The JSON report uses schema version 1.

- Each app contributes its newest observation per Protium version, ordered by
  observation time then insertion order. The newest observation supersedes
  previous builds. Passing, blocked and untested results retire older failures.
  The summary counts distinct games and current failures per app/version.
  The app filter selects whole candidate groups after analysis.
- At least two distinct games must match version, stage, end condition, category,
  signals, recorded runtime versions, environment and configuration. Unknown
  causes, conflicting signals and long waits are counted as unclassified.
  The same category can cover several underlying problems.
- Rank by games affected, games with consecutive repeats, games with declared
  independent confirmation, confidence, then canonical signature. A repeat
  needs the immediately preceding distinct session to match the same signature,
  game build and scenario. A busy game cannot inflate this count.
- Shared traits have at least two supporting games. Coverage counts games with
  usable traits. Counterexamples are games passing the same stage in matching
  conditions with that trait. Static clues and correlations cannot prove a cause.
- Confidence describes recurrence. Medium requires repeats for every affected
  game, usable fingerprint evidence, known environment fields, stock configuration,
  recorder support, Wine and FEX versions and, for Graphics, a recorded graphics
  component version. High also needs two tester-declared independent confirmations.
  Other patterns remain Low. Unrecorded settings and missing fields can still
  hide differences. Review the evidence before choosing a runtime change.

Run `python3 -IB -m unittest discover -s macos/tests -p test_intelligence.py`
for synthetic ranking, isolation, report and failure-path checks.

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

## Synthetic compatibility check (PR E)

Run from the repository root with Python 3 including SQLite.

```sh
python3 -IB macos/tests/check_compatibility.py --validate-baseline
python3 -IB macos/tests/check_compatibility.py
python3 -IB macos/tests/check_compatibility.py --fixture standard-lifecycle --json
python3 -B -m unittest discover -s macos/tests -p test_compatibility_ci.py
```

The **Compatibility regression checks** job runs on pull requests targeting
`macos-port` and pushes to that branch. The job summary and the
`synthetic-compatibility` JSON artifact include the revision, coverage, expected
outcomes, sanitized attempts and decision. A focused run or baseline validation
alone cannot establish full coverage. No release workflow uses this decision.

Each attempt gets a temporary home, isolated settings, fake inputs and a fresh
Python process. The 25 fixture groups cover the five lifecycle stages, deliberate
failures, an interruption, a scripted improvement, diagnostic labels including
recovered retries, the fake launcher, storage, cross-game patterns, release
comparisons, the Games summary, runtime recommendations and optional fingerprinting. Lifecycle probes insert synthetic baseline
and candidate sessions into temporary SQLite databases and check the projected
stages and comparison decisions. Versions 0.0.1 and 0.0.2 identify fixture roles.
The improvement is a control. These results say nothing about actual gameplay,
Mac upgrades or differences between published releases.

| Exit | How to interpret the result |
| --- | --- |
| 0 | Expectations met or scripted improvement. Review warnings for inconsistent retries or absent optional fingerprinting (#35). |
| 1 | A mismatch repeated in two fresh runs. Reproduce with the named fixture and inspect the first differing stage, label or test case. |
| 2 | Evidence cannot be trusted. Check the manifest, required files, settings changes, unexpected gaps, storage and worker execution before interpreting results. |

Only an expected interruption or stages after a failure can be untested. A
partial fingerprint installation fails the check. Missing **both** fingerprint
files warns until #35 is integrated. Make that group required when adopting #35.
Suite assertions identify the test method and, where applicable, subcase number.
These identify repeated outcomes without copying exception messages or raw logs.

Review changes to `compatibility-baseline.json` alongside the inputs in
`compatibility_fixtures.py`. Explain any changed expectation, reproduce it with
a focused run and rerun the full check. The check never updates its baseline.
When changing the fixture contract, update the version and validator together.

## Games compatibility summary (PR F)

Choose a Windows game in **Games** and click **Compatibility…** next to the
player verdict. The same read-only report is available from the checkout.

```sh
python3 -IB macos/steamplay compatibility summary 123 --json
python3 -IB macos/tests/check_compatibility.py --fixture player-summary
```

The view describes the latest explicitly imported observation for that Steam
App ID, including its date, Protium version, game build and optional recorded
fingerprint. The build or settings installed today may differ. Imports are
tester declarations. Protium cannot authenticate their source. This view
excludes synthetic records and keeps the existing live launch hint and player
verdict separate. It never scans for executables, imports a session, reads raw
logs, changes settings or starts a retry.

| Status | Interpretation |
| --- | --- |
| Untested | No observed import for the game, including when the store is absent. |
| Verified playable | All five stages passed in the same test. Gameplay requires tester confirmation at import. |
| Launches | Launch passed with later steps still untested. |
| Needs attention | A failure was recorded. The suggested check is advisory. |
| Possible regression | The failed stage passed on the most recently tested different release, an older version with comparable evidence under PR D. |
| Inconclusive | Blocked, conflicting, simulated environment, ambiguous wait or insufficient progress. |

A comparison needs the same game build, scenario, recorded environment and
default settings. An upgrade can change runtime components. Missing component
versions lower confidence. Consecutive failures count matching observations
including this one. Similar games count distinct other titles whose latest
observed result matches PR C's failure pattern. Similar symptoms alone cannot
identify a common cause.

Only a button press starts the asynchronous query. A missing SQLite module,
corrupt database or unsupported schema shows an unavailable message without
repairing the store. CI checks the bundled decoder with disposable inputs.
For a visual check, use a disposable Mac user and imported fixtures. Check the
five stages and advice, switch games during a query and verify that a stale
result never appears for the new selection. No real Steam session is required.

## Runtime recommendations (PR G)

Open **Games → Compatibility…** or use
`python3 -IB macos/steamplay compatibility summary 123 --json`.
The optional `recommendation` field contains one advisory rule or null.
`suppression_reason` is a fixed diagnostic code when advice is withheld.
There is no automatic application, launch, retry or rollback.

The first rule, `graphics.modern_opengl.v1`, suggests testing the existing
**Give this game a newer OpenGL** checkbox. To undo a manual test, turn that
option off again. Repeat the same failing step to evaluate the result.
Medium confidence describes the evidence for trying the setting. Its benefit
for a game remains unverified.

- The newest two or more consecutive imports from distinct observed sessions
  must fail at the same launch, gameplay or relaunch step. Require matching
  builds, scenario, Protium, recorded runtime, known environment, default
  configuration and crash or abort. Each failure needs the recorder's
  Graphics and modern-gl signals. Notes, fingerprints and other games alone
  cannot qualify. A conflicting success prevents advice.
- New imports retain a boolean per diagnostic indicating whether the recorder
  explicitly reported an empty game environment. No values are stored.
  Older projections remain unchanged and ineligible, including after replay.
  Imports are declarations. The summary cannot recheck the original log.
- Only qualifying evidence triggers a read-only installation check. A different
  version, ambiguous manifest, other Steam tool, pending preference, running
  marker (including a stale one), existing game settings or manual env file
  suppresses advice. The view is a snapshot. Reopen it after settings or
  installations change. It cannot predict future launcher overrides.

Run the isolated checks with
`python3 -IB macos/tests/check_compatibility.py --fixture runtime-recommendations`.
The macOS workflow checks the bundled text and suppression using a disposable
Steam layout. Neither test runs a game or validates rendering.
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
