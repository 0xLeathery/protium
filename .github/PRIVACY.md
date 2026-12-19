# Privacy

Protium has no analytics service, automatic crash uploader or Protium account.
**Diagnostics** creates a local file. How **Report a problem** shares information
depends on your version.

## Local performance history

The game recorder keeps run summaries and player ratings in
`~/Library/Application Support/SteamPlay/results.jsonl`. Summaries can include
the Steam app ID, time, duration, Protium version, graphics libraries, outcome,
frame timing, process and audio statistics, display and logging options and
custom game settings. Custom values can contain personal paths or secrets.
The recorder appends summaries without a fixed expiry. It keeps up to 100
detailed timing files per game under `runs/` in the same folder.

From a checkout, `macos/steamplay benchmark APP` reads that history locally
and prints the last two recorded runs for the supplied Steam app ID.
`--json` prints a structured summary. It includes the app ID, Protium
version, session duration and outcome, frame timings, graphics API, sampled
memory, shader totals and draw wait time where available. It flags display
overrides, logging and custom settings without printing raw settings,
program names, player notes or paths. The command does not start the game, capture images, write a report
or send data anywhere. Review terminal output before sharing it.

The optional [comparison matrix](../macos/tests/MATRIX.md) reads supplied JSON
in memory. It checks session labels, app and build, runtime, graphics path,
Mac and display configuration, settings reference, timing method, monitoring,
scene, phase, cache, duration, outcome and tester confirmations. It prints
differences and missing or excluded fields. With `--passive` it also prints a
partial template from the benchmark. It does not inspect your Mac, upload or
save rows. Your terminal and any files you save may retain these details until
cleared. Use anonymous labels and keep the working files private.

## Before you report a game

Use the [manual game report](https://github.com/0xLeathery/protium/issues/new?template=game-report.md)
on any version to choose what you share. GitHub issues are public. GitHub can upload a file as
soon as you add it to the form. Review and redact a copy **before** attaching it.

### Starting with the 0.7.3 betas

**Games → Report a problem** prepares an editable draft on your Mac. Choose the affected
launch from up to six logs. The draft includes the game name and Steam app ID, your Mac
model, chip and memory, and the current macOS and Protium versions.

When available, the draft includes the log filename, launch time and version. A matching
run record adds graphics libraries, recognized settings and the recorded outcome. If no
log exists, Protium lists the current recognized settings instead. The draft omits custom
setting names and values, full paths and unrelated games.

**Copy and Open GitHub** replaces your clipboard contents with the edited draft and opens
a blank issue. The web address contains no report data. Finder shows the selected log if
available. You choose what to paste and attach. **Cancel** leaves the clipboard alone.
Use **Protium → Diagnostics** separately for Steam setup problems.

### 0.7.2 and earlier

The in-app button creates diagnostics and opens a prefilled GitHub issue. GitHub receives
the game name and Steam app ID, available graphics libraries, saved game settings **including
Extra settings values**, Mac model, chip, memory and software versions in the web address.
This happens when the page opens, even if you never submit the issue. The address can
also appear in browser history. You still choose which files to attach.

## What to check before sharing files

**Protium → Diagnostics** saves `Protium-diagnostics-<date>.txt` to your Desktop without
uploading it. The file can include the following information.

- Protium's version and the last cached update result, your Mac's hardware, macOS build,
  display resolutions and full-resolution setting.
- Steam setup, missing setup files, the compatibility tools, the background helper and the
  installed games with their selected versions.
- Up to eight recent Steam launches, including arguments and exit information, and summaries
  of up to eight Protium runs.
- Recent setup and error logs, plus names of recent crash reports and dump files.
  Protium lists dump metadata without copying the dumps themselves.
- Excerpts from up to three recent games' logs, including Direct3D 9 logs when available.
  These can include games other than the one you are reporting.

Protium replaces your home directory with `~` in the diagnostics file and masks Steam IDs it
recognizes. **The separate `steamplay-run.log` is the original game log.** Check both files for
usernames, game and disk names, paths, launch arguments, account details, email addresses
and tokens. Games and launchers can print arbitrary text. Remove anything private from the
copies you share. The [reporting guide](CONTRIBUTING.md#reporting-a-game) explains where
to find the files.

## Other network requests

| When | What Protium requests |
| --- | --- |
| **Set up Steam** or **Repair** | Missing Windows client and overlay files from Valve at `client-update.steamstatic.com`. Protium checks the download against Valve's SHA-256 digest. |
| Automatic update check | The public release list at `api.github.com`. Protium caches a successful check for 24 hours. The request includes no game or hardware details. |
| **Check Now**, enabling checks or changing **Include beta updates** in 0.7.3 betas | A fresh copy of the same public release list. Protium filters beta releases on your Mac. |
| **Update** | A fresh release check and the disk image from GitHub. |
| `steamplay data update` | The public AreWeAntiCheatYet list and ProtonDB export from GitHub for local compatibility estimates. This command is optional. |

Uncheck **Tell me about new versions** on the **Protium** tab or run `steamplay updates off`
to disable update checks. This setting applies only to updates. Steam, publishers' launchers
and games use their own network connections and privacy policies.

## Where files live on your Mac

Protium stores settings and run history under `~/Library/Application Support/SteamPlay/`.

| Location | Contents |
| --- | --- |
| `settings.json`, `choices.json`, `game-settings.json` | App preferences, version choices and per-game settings. |
| `results.jsonl` | Run summaries, launch settings including custom values, local file identifiers for matching logs, performance data when available and your **How it runs** choices. |
| `runs/<app id>/` | Up to 100 recent detailed recording files per game. This limit applies only to these files. |
| `backups/` | Snapshots and displaced settings, helper scripts and archived recovery records. These may include private paths and launch options. Retain them while a change is disputed. |
| `mappings.lock`, `guard-warning*`, `unconfirmed-*` | Local lock, warning markers and recovery data including affected game IDs, file identifiers, digests and backup names. |
| `guard-running.json` | Helper process ID, start time, interpreter location and file identity, and a digest of the helper source. |
| `steamclient-windows/`, `data/` | Valve's Windows client files and locally cached compatibility data. |
| `update-check.json`, `update-check.json.beta` | Cached stable and beta release checks. Turning off update checks removes the caches. |

The app and background helper keep logs under `~/Library/Logs/Protium/` and
`~/Library/Logs/SteamPlay/`. Updates use `~/Library/Caches/Protium/`.

Each Steam library has a `steamapps/compatdata/<app id>/` folder for each Windows game.
It holds the game's Windows folder (`pfx`), the current log and up to five previous logs.
**Start fresh** keeps the old Windows folder. Check it for local saves before using
[Clean up](TROUBLESHOOTING.md#protect-local-saves).

## What happens during a launch

The launcher reads Steam's library locations, app metadata, manifests,
launch choices, executable or URL, arguments, environment and per-game
settings to choose a build, prepare its Windows folder and start Wine.
These inputs pass through local processes. The game log can retain the app
ID, time, Protium version, Mac model, chip, memory, macOS version and build,
installer and runtime paths, executable or URL, arguments, log path, errors
and output from Wine and the game. Rotation limits file count, not age.

If Wine reports a lock timeout, a watcher reads local process IDs and
command lines to find processes matching the game directory. It asks macOS
to sample their stacks for three seconds, once per run. This can leave
`steamplay-run.hang.<pid>.txt` beside the log with process names, paths,
loaded images and stack traces. The next launch reaching the watcher
removes previous samples with the same log base. Check these separately
before sharing. They can persist if the game is never launched again.

### What the recorder keeps and why

After a session the recorder reads the local log, including text outside
the measurements. It uses file identity and launch headers to match a run,
and looks for failures and loaded libraries. These are diagnostic clues.
They cannot establish that controls worked or identify the active renderer.

| Local record | Fields and use |
| --- | --- |
| History and launch matching | App ID, time, source, duration, detected end, libraries, version, log file number and start time, detailed file reference, custom environment lines, Metal HUD, Wine debug channels and Retina setting. Optional compatibility diagnostics add preflight, installer and game signal labels. Player entries add verdict and optional free-text note. The game list, local comparisons and report tools read this history. |
| Frame timing | Program, API, sample times, log line, frame counts and duration, median, percentiles, worst frame, slow counts and offsets. Where available, draw and GPU waits, query flushes, encoding, commits, presentation, submissions, command buffers, shader and pipeline counts, compile time, cache activity and GPU utilisation help explain stalls. |
| Resource use | Program, process ID, interval, time, log line, exit marker, CPU use, core type, scheduling waits, instructions per cycle, threads, switches, faults, system and Mach calls, memory including compressed and graphics memory, page-ins, reads, pressure, thermal state, Wine server calls, waits and CPU, synchronisation, FEX translation and cache counters and recorder cost help locate contention. |
| Sound | Program, process ID, time, interval, log line, callbacks, short or empty buffers, silence duration and busy locks help diagnose dropouts. These counters contain no audio samples. |

Detailed rows go to `runs/` under the per-game limit above. Aggregates in
`results.jsonl` can survive deletion of those rows. Frame measurements
describe timings and counters. The recorder does not analyse rendered images.

Unless disabled with `STEAMPLAY_NO_SYSTEM_LOG=1`, the recorder also queries
macOS audio overload messages for the session after it ends. It processes
timestamps and message text temporarily and saves nonzero totals, cause
counts and half-minute buckets in history. **These can include unrelated
apps playing sound.** They do not identify which app caused a dropout.

### Experimental compiler limits

The optional [G8 driver trial](../macos/tests/COMPILE-LIMIT.md) writes
local diagnostic lines to standard error when `KK_COMPILE_LIMIT` is
`observe` or 1 through 8. To compare contention, it records the limit,
started, completed, failed, active and queued job counts, peaks, wait
count, total and longest wait. With `KK_GAP_TRACE=1` it also reports the
pipeline type, Mac uptime and duration for waits of at least 1 ms.
The standalone check prints synthetic results and removes its temporary
files on exit. The driver sends nothing. Terminal output, redirected
logs and Steam launch logs can retain these lines until cleared, rotated
or deleted. Review copies and diagnostics before sharing. Remove both
variables and restart to stop these measurements.

The optional `KK_TRIM_MSL=1` setting changes memory allocation only.
Its separate local test prints synthetic test modes and buffer capacities.
It removes its temporary files on exit and reads no game data.

In the isolated G8 trial, `KK_MALLOC_RELIEF=1` adds the number of successful
pipeline builds, requested bytes, bytes reported by the Mac allocator
and elapsed microseconds to standard error. Remove the setting and restart
to stop it. The standalone check prints a test process's allocator totals
and deletes its temporary files on exit.

Separate local diagnostics for this trial can record Vulkan allocation and
free counts and byte totals, Metal memory totals, heap size, memory
categories, thread wait samples and vkd3d memory budget categories.
A local timing probe compares Metal source and compile options using
in-memory fingerprints discarded on exit. It logs whether a request
repeats within that process, its duration and whether it succeeded.
The timing probe writes no source or fingerprints to the log. These
measurements help distinguish allocation growth from time spent waiting.
The tester can read them in local Steam
launch logs and private trial files. Nothing uploads automatically.
Logs remain until rotated or deleted and saved copies remain until you
remove them. End the diagnostic session and return to the regular runtime
to stop collection. Review any excerpts before sharing.

## Compatibility tools and exports

- To estimate compatibility, local scans inspect directories and executable
  headers. Even previewing a report can refresh `data/scan.json`. It keeps
  app ID, folder, build, executable basename, graphics APIs, engine, bitness,
  .NET indicators, anti-cheat and browser indicators. New scans replace
  entries when the folder or build changes. There is no fixed expiry.
  The separate `fingerprint` command inspects executable imports and nearby
  files and prints graphics, engine, CPU and dependency evidence and confidence.
- Explicit `compatibility import` reads a supplied observation, including
  steps, settings and log references. It keeps a local projection in
  `compatibility.sqlite3` for history, validation and comparison. This includes
  schema, game and build, Protium and runtime versions, session ID and time,
  source and verification, Mac, processor, OS, configuration, scenario and
  log identity digests, fingerprint, stage results, failure category and
  confidence, signals, end state and whether the environment was empty.
  It discards raw log identities, notes and custom exports from the projection.
  The database has no fixed expiry. Import leaves the original file in place.
- From a writable checkout, `steamplay result` can also write the game,
  graphics, test date, rating and **note** to the games list and regenerate
  the README table. Check the diff before publishing. Git history may retain it.
- The editable report picker passes a label, draft body, local log path and
  file number to the app to select the right file. The path and number are
  separate from the draft text. Local JSON can expose them. Clipboard history
  and other clipboard tools may retain copied text.
- `steamplay report --show APP --json` builds a separate local preview from
  the latest run, current installation and Mac. Its [schema](../macos/compat/report-schema.json)
  permits the following fields. The random ID is new for each preview.
  The automatic verdict is a heuristic and cannot verify gameplay.

| Preview group | Permitted fields |
| --- | --- |
| Format | `schema`, `id`, `protium` |
| Game | `game.app`, `game.name`, `game.engine`, `game.graphics`, `game.bits` |
| Run | `run.seconds`, `run.end`, `run.verdict` |
| Hardware | `mac.model`, `mac.chip`, `mac.memory_gb`, `mac.macos`, `mac.display` |
| Performance | `perf.frames`, `perf.avg_ms`, `perf.p99_ms`, `perf.long_frames`, `perf.shaders_compiled`, `perf.shader_wait_ms` |

These commands do not upload the output. Terminal scrollback, redirected
files and copies you share have their own lifetimes. Combined details can
make a configuration recognisable even without a name.

### Diagnostics file limits

To assemble the local report, Diagnostics can read more than it includes,
such as current and previous Steam game process logs, run history, display
profiler output and the Steam compatibility log. It selects up to 200 guard
log lines, 50 helper output lines, 100 unexpected error lines, 60 matching
Steam startup lines and 50 bootstrap lines. Crash and dump listings cover
the last seven days and can include names, dates and sizes. These limits
apply to excerpts and listings, not how long files are kept. The saved file
stays on the Desktop or in the selected `STEAMPLAY_DIAGNOSE_DIR` until
removed. Masking does not catch every secret.
