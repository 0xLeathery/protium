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
