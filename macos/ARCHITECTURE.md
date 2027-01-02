# How Protium runs a game

[Install](../.github/README.md#install) · [Build from source](../.github/README.md#build-from-source) ·
[Feature support](PARITY.md) · [Contribute](../.github/CONTRIBUTING.md)

Steam for Mac owns the library, installs game files and tracks playtime. Protium enables
Steam Play in that client and registers two compatibility tools. The tool for each game
determines which build Steam installs and how it launches.

```mermaid
flowchart TD
    steam["Steam for Mac"] -->|Mac build| native["macos-native"]
    steam -->|Windows build| proton["proton-macos"]
    native --> app["Mac game"]
    proton --> launch["steamplay-launch"]
    launch --> run["steamplay-run.sh"]
    run --> wine["Wine and FEX"]
    wine --> game["Windows game"]
    game -->|Steamworks| bridge["lsteamclient"]
    bridge --> client["Mac steamclient.dylib"]
    game -->|Graphics| graphics["Graphics drivers"]
    graphics --> metal["Metal"]
```

## Steam setup

[Protium.swift](app/Protium.swift) implements the window and menu bar. **Set up Steam**
and **Repair** both call [steamplay](steamplay), the Python program that manages Steam's
configuration. The app performs these steps with Steam closed.

1. **Check the installation.** `setup --check` looks for Steam's app cache, library list,
   global settings and a signed-in user's settings. Steam creates these on first use.
2. **Prepare the tools.** The app requests administrator access if needed for
   `/usr/local/share/steam/compatibilitytools.d`. The `steamclient` command downloads
   missing Windows client and overlay DLLs from Valve and checks the package digest.
3. **Enable Steam Play.** `setup` installs the tools, writes
   `@sSteamCmdForcePlatformType linux` to `steam_dev.cfg` and records per-app choices
   in `CompatToolMapping` in Steam's `config.vdf`. The platform setting activates the
   client's Steam Play support. The tool mappings select Mac or Windows game files.
4. **Keep settings in place.** `guard install` registers a per-user LaunchAgent. The
   guard restores missing tools or settings and maps cached games while Steam is
   observed closed. A client that quits without another settings write is checked on
   the next two-second poll. A log entry cannot identify its writer. Ambiguous or
   failed startup checks warn the player. The guard never signals or opens Steam.
   Installation loss is still possible before the player can act.

The watcher reads the large app cache before locking. After taking `mappings.lock`
it checks the cache again and uses fresh preferences and configuration. Settings
writes use exclusive creation or file exchange, backups and a recovery record.
These are cooperative safeguards. Steam and external editors can still write
during a check. See [helper migration and recovery](GUARD_RECOVERY.md) for the
offline recovery paths and the limits of the live-helper check.

Steam's executable and code signature stay intact. The optional menu bar login item is
separate from the guard. **Uninstall** removes both jobs, the tools, Protium's mappings
and the platform setting. See [what happens to local saves](../.github/TROUBLESHOOTING.md#protect-local-saves).

## From Play to the game

By default a compatible 64-bit Mac build wins. A player's [version choice](../.github/GAME_SETTINGS.md#choose-a-version)
takes precedence. Steam selects the launch command and passes it to the mapped tool.

- [macos-native](steamplay-tools/macos-native/run) restores missing symbolic links from
  Steam's depot manifests and launches the Mac executable. It prefers the arm64 slice of
  a universal app. Intel-only Mac games still use Rosetta.
- [proton-macos](steamplay-tools/proton-macos/run) passes the launch command to
  [steamplay-launch](steamplay-launch), which forwards Steam's app ID, executable or
  launcher URL and arguments to [steamplay-run.sh](steamplay-run.sh).

For a Windows game, the script finds the library containing the app and opens
`steamapps/compatdata/<app id>/steamplay-run.log`. The adjacent `pfx` is the Wine
*prefix*, the game's private Windows directory tree and registry.

The script applies per-game settings and initializes new prefixes with `wineboot`. It
uses the selected Wine installation's Mono package when available, links fonts and
prepares the client DLLs. The app bundles [Japanese, Simplified Chinese, Korean and Indic fonts](make-fonts.py)
from Proton's Ume, Source Han and Noto sources. Existing fonts in the prefix take precedence.

The launcher runs the game's install scripts and retries failed steps once on the next
launch. It starts Proton's `steam.exe` through Wine. That helper accepts a Windows
program path or a launcher URL such as the EA app's `link2ea` scheme.

The [Steam bridge](build-steam-bridge.sh) provides `lsteamclient` and `steam.exe`.
[The native side of lsteamclient](../lsteamclient/unixlib.cpp) loads the running Mac
client's `steamclient.dylib` for Steamworks calls such as ownership checks, stats and
cloud saves. The overlay is separate. Wine's Mac driver loads the library supplied by
Steam when the game's overlay setting allows it.

## CPU and graphics

[Wine](https://github.com/0xLeathery/protium-wine) runs natively on arm64.
[FEX](build-fex.sh) translates the game's x86 instructions inside Wine. The 64-bit path
uses ARM64EC and the 32-bit path uses WoW64. The [signed Wine loader](bundle-wine.sh)
uses Apple's cross-architecture entitlement for 4 KB pages, low memory addresses and
hardware support for x86 memory ordering.

| Game API | Path to the display |
| --- | --- |
| Direct3D 9 | mtld3d → Metal |
| Direct3D 10 and 11 | [DXMT](build-dxmt.sh) → Metal |
| Direct3D 12 | [vkd3d-proton](build-vkd3d-proton.sh) → Vulkan → KosmicKrisp → Metal 4 |
| Vulkan | Wine's Vulkan bridge → [Vulkan loader](build-vulkan.sh) → [Mesa's KosmicKrisp](build-mesa.sh) → Metal 4 |
| OpenGL | The macOS driver by default. The optional newer path uses Mesa EGL and Zink → Vulkan → KosmicKrisp → Metal 4. |

[GStreamer and FFmpeg](build-gstreamer.sh) handle supported media formats. A graphics
path's availability alone doesn't predict whether a game will play. See the
[tested games](../.github/README.md#tested-games) for results.

## After the game exits

The `record --after` process waits outside the game's process group so it can finish
recording a run even when Steam stops the game. It handles the remaining Wine session
for that prefix and records the outcome and available performance data locally.
[Privacy](../.github/PRIVACY.md) lists the files and explains what sharing a report does.

For compatibility work, distinguish three sources of information.

- `steamplay discover` estimates compatibility using local runs, game files and optional
  public data. A player's own verdict takes priority.
- [games.json](compat/games.json) records individual game reports for the README.
- [parity.json](compat/parity.json) records support for each feature. The
  [documentation workflow](../.github/CONTRIBUTING.md#update-compatibility) regenerates
  the tables and checks linked entries in [capabilities.json](compat/capabilities.json).
