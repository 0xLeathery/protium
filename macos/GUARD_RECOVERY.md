# Steam helper warnings and recovery

**Candidate procedure for a disposable test environment.** The Mac upgrade,
launchd behavior and game installs still need independent testing. A second
macOS login still shares Steam’s compatibility tools. Do not try setup,
Repair, an upgrade or recovery on a personal Steam library.

## If Protium warns about a start

1. Quit Steam normally. Keep it closed. Windows installs can be removed if
   Steam starts without its tools. A warning may come too late to prevent loss.
2. Open **Protium → Status**. Resolve any helper version or disputed file
   warning first. Review build choices and any custom tools or launch options.
3. On an authorized test system, use **Repair** while offline from Steam.
   Repair can install tools and fetch missing Windows components. It clears the
   prior startup warning only after rechecking settings. A new warning during
   Repair remains. Check **Status** again before opening Steam yourself.

The revised helper never sends a signal to Steam and never opens it. A log
record has no reliable writer identity. A hidden client may have written even
a healthy registration. Quiet status cannot prove the running client registered
the tools. An absent log, failed discovery, an overlap, a rejection or a gap
in the bounded log scan can trigger a warning. A new start that disappears
without registration can warn even after the client has exited. A start
entirely between checks with no log evidence is undetectable. Late logs and ordinary client
handoffs can also cause false alarms. The local marker and Status work even if
macOS suppresses the notification.

The watcher checks at two-second intervals while deferring work to Steam, looks
for silent starts every ten seconds while idle and reconciles every five
minutes. A full exit reactivates deferred checks. It retries mapping errors with
a delay capped at 30 seconds. These intervals can stretch under load.

Check both tools in Steam’s compatibility tools folder. Each installed tool
needs an executable `run`, readable `compatibilitytool.vdf` and `toolmanifest.vdf`
and the installed app’s `protium.conf`. The presence check cannot prove their
contents are valid. Automatic maintenance can fill missing stock files. It
leaves conflicting files alone. Before explicit setup or Repair, save a
private copy of any customizations to these two directories. Those actions
can replace the directories. Verify both platform settings and the default
tool in Status. A custom default is preserved and may affect new games.

## Migrating the installed helper

Use a dedicated macOS user with Steam login launch and session restoration
already off. Keep Steam closed for the whole migration. **A running older
helper can still stop and reopen Steam** until its process has ended. Replacing
the app or copying a new script does not change code already in memory.

| Observation | Action and acceptance condition |
| --- | --- |
| No job | Opening Protium leaves it absent. Only explicit setup can create it. A known stock script left by Uninstall can be reused or replaced during setup. A configured Steam with no helper needs attention. |
| Disabled | Preserve the opt-out. No automatic maintenance is promised. An apparent running job despite the opt-out requires investigation. |
| Enabled, stock 0.7.2, 0.7.3-beta.3, 0.7.3, local 0.7.4 (`49864a5b`), 0.7.5-beta.3, 0.7.5-beta.4 or macos-port at `58a2dcfe` | At app start, compare the job, wrapper, paths, tool files and script digest. The app may stage the matching new script with Steam closed. It never reloads an existing job during migration. Expect a warning until the new process is verified. |
| Verified current files and registered job, but old or unverified process | Sign out of macOS normally, sign in again and check Status before starting Steam. Check for a matching running helper. A stale receipt or a matching file alone is insufficient. |
| Missing runtime, changed wrapper, moved app, unknown or newer helper, unregistered definition, conflicting service or inaccessible files | Stop. Preserve both copies. Check the approved app location, Login Items, registered job, permissions and backups. Never force-enable a job, run an unknown script, or delete a lock to get past the check. |
| Failed or interrupted migration | Resolve any `unconfirmed-helper` as below. A job that never loaded needs manual inspection. Verify the installed app and script, wrapper, private tools, interpreter, service definition and Login Items before considering another login. If any check is uncertain, keep the fixture blocked. |

The live check uses a per-user service query, an exclusive file lock held by
the watcher and a receipt with PID, process start time, interpreter path and
file identity, and the SHA-256 of the loaded script. This is a consistency
check in a trusted user account. It cannot authenticate another program with
the same user's privileges, guarantee future liveness or replace signature
verification. A rollback to an older app runs that older code. Its installer
may overwrite the helper. Restore a complete, known test snapshot to repeat
an upgrade. Do not mix an older app with a new helper or pending recovery.

## Interrupted changes

Settings live in the test user's `~/Library/Application Support/SteamPlay/`.
Backups can contain private information. Keep them local. Use the installed
candidate's bundled Python and script in that same test account. A source
checkout cannot verify an app’s registered helper. For example,
in a disposable Mac fixture where the app was already authorized and staged,

```sh
contents=/Applications/Protium.app/Contents
protium_check() {
    "$contents/SharedSupport/python/bin/python3" -B \
        "$contents/Resources/steamplay/steamplay" "$@"
}
protium_check status
```

- **Busy writer.** `mappings.lock` is a persistent file. The operating system
  releases its lock when the holder exits. Wait for an in-progress change to
  finish and retry. A busy interactive command gives up after about two
  seconds. Never unlink or steal the lock.
- **Restore refused.** Check free space, filesystem support for same-volume
  atomic exchange and access to both the settings and backups directories.
  Correct the underlying problem before retrying. `protium_check recover`
  retries verified settings restores without setting up Steam. The watcher
  retries eligible restores when it observes Steam closed. Check Status again.
- **Changed or missing evidence.** Compare the active file with `backups/`,
  including the displaced `previous-*` file, any `restore-*` file named by
  the `rollback` field and any `.failed` first-save file. A rollback can
  displace a newer save. Check both files even if the active one looks like
  the original. If you tried another build, compare the previous receipt
  archived as `unresolved-choice-ID.*` too. Keep a separate copy of each before resolving a
  disagreement. A matching name or mtime alone is insufficient. An interrupted
  write may already be visible. Do not open Steam to find out which one won.

| Outstanding record | After comparing the copies and independently verifying the selected file |
| --- | --- |
| `unconfirmed-choice-ID` | Check `choices.json` and Steam's `config/config.vdf` together. If recovery cannot verify both, explicitly select the desired build again for that ID. The CLI equivalent is `protium_check prefer ID proton`, `native` or `auto`. Use the intended choice. Choosing a build may change the game files on the next Steam start. |
| `unconfirmed-config` | If automatic recovery cannot decide, first reconcile any wanted edits into the active, valid `config.vdf` in the offline fixture. Only then use `protium_check recover --keep-config`. It archives the receipt and keeps the active bytes. Overlapping game holds require individual reconfirmation. |
| `unconfirmed-helper` | Verify the installed app and compare the private `steamplay` with it and the displaced backup. Only an exact app-script match can be acknowledged with `protium_check recover --keep-helper`. Then recheck the loaded helper. Never run the backup. |
| `unconfirmed-launch-options` | Compare the affected test account’s `userdata/<id>/config/localconfig.vdf` and all launch options. Only after validating the active file use `protium_check recover --keep-launch-options`. It checks the saved path digest, the selected account and file structure. A different newest account, missing digest or malformed file blocks acknowledgement. Do not change timestamps to bypass the check. Preserve the fixture for review. |
| `unconfirmed-switch` | Verify both `steam_dev.cfg` files, at the Steam root and under `Steam.AppBundle/Steam/Contents/MacOS`. Preserve unrelated lines before `protium_check recover --keep-switch`. Then verify both settings with Status. |

A second build request first retries a verifiable rollback for that game.
An unresolved dispute is archived before journaling the new writes. If
the new request also fails, the earlier dispute still needs confirmation.
A retry cannot clear it just by restoring the most recent operation.

Acknowledgement cannot reconstruct lost edits. If the correct file, identity,
account or choice is uncertain, preserve the fixture and stop. Never use
Uninstall as recovery. Steam may remove Windows game files on the next start.

These safeguards serialize participating Protium writers. Steam and other
editors do not share the lock. A client can start after the final check, read
a provisional file, retain a descriptor or save again later. The two settings
files do not change as one transaction. Recovery can require manual review,
and a late save may survive only in backups. Keep enough space for snapshots
and displaced files. A power loss or filesystem failure can leave incomplete
evidence. No automatic cleanup of disputed files is attempted.
