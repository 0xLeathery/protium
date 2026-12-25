<div align="center">

<img src="protium-icon.png" width="112" height="112" alt="Protium's P with a proton at the center">

# Protium

**Play Windows games from your Mac's Steam library.**

Apple silicon · macOS 27.0 or later · Steam for Mac

**[Download Protium](https://github.com/0xLeathery/protium/releases/latest)** ·
[Tested games](#tested-games) · [Release notes](../CHANGELOG.md) ·
[Community](#community) · [Discord](https://discord.gg/zWCxjAqKhF) · [Projects](#follow-development) ·
[Report a problem](#report-a-game) · [Build from source](#build-from-source)

</div>

Protium brings Steam Play to macOS. It uses Valve's Proton 11 with a native arm64 build of
Wine. FEX translates the game's x86 code and Metal handles the graphics. You can install
and launch Windows games in Steam without Rosetta or a virtual machine.

Got a game running? [See what to include in your post](https://github.com/0xLeathery/protium/discussions/49)
and share your settings in [Games That Work](https://github.com/0xLeathery/protium/discussions/categories/games-that-work).

## Install

1. **Sign in to Steam for Mac.** Wait for your library to appear, then quit Steam.
2. **[Download the latest release](https://github.com/0xLeathery/protium/releases/latest).**
   Open `Protium-<version>.dmg` and drag Protium to **Applications**. Open it from there.
3. Click **Set up Steam** on the **Protium** tab. macOS may ask for an administrator password
   to create Steam's compatibility tools folder. Protium downloads the Windows client files
   directly from Valve.
4. Check **Status**. [Resolve any helper or recovery warning](../macos/GUARD_RECOVERY.md)
   before you **reopen Steam**. Choose a Windows game, click **Install**, then **Play**.

The app is signed with a Developer ID and notarized by Apple.

> [!TIP]
> If a game has a 64-bit Mac version, Steam uses it by default. Intel Mac versions still use
> Rosetta. To try the Windows version, select the game under **Games** in Protium and change
> **Steam runs** to **Its Windows version**. Steam downloads it in place of the Mac version.
> See [Game settings](GAME_SETTINGS.md) for version choices, controllers and graphics.

<a name="status"></a>

## Tested games

Protium is experimental. These results come from one M4 Pro running macOS 27.2.
**Starts** means the game opened, but gameplay is untested. Games that require
kernel-level anti-cheat are unlikely to work.

<!-- games: written by "macos/steamplay games" from macos/compat/games.json -->
| Game | Result | Notes |
|---|---|---|
| Call of Duty: Modern Warfare 2 (2009)<br><sub>Direct3D 9 · 2026-11-28</sub> | **Works** | Single player plays smoothly |
| Call of Duty: Modern Warfare Remastered (2017)<br><sub>Direct3D 11 · 2026-11-24</sub> | **Works** | 60 fps at 5120×1440 with smooth mouse input. Shaders take several minutes to compile on first load |
| Call of Duty: World at War<br><sub>Direct3D 9, 32-bit · 2026-11-24</sub> | **Works** | Runs well. You can skip cutscenes |
| IRON NEST: Heavy Turret Simulator<br><sub>Direct3D 11 and Direct3D 12 · 2026-11</sub> | **Works** | Plays from its Steam library entry, with stats and cloud saves |
| Just Die Already<br><sub>Direct3D 11 · 2026-11</sub> | **Works** | Plays from Steam |
| Left 4 Dead<br><sub>Direct3D 9, 32-bit · 2026-11</sub> | **Works** | Stats and Steam Cloud work |
| The Red Solstice<br><sub>OpenGL 3.3, 32-bit · 2026-12-01</sub> | **Works** | Holds the game's 60 fps cap with newer OpenGL and the faster maths option under Troubleshooting |
| Call of Duty: WWII<br><sub>Direct3D 11 · 2026-11</sub> | **Plays with issues** | Loads a mission, but stutters |
| DOOM<br><sub>Vulkan · 2026-11-28</sub> | **Plays with issues** | Reaches missions with Vulkan. Set the Steam launch option `+r_renderAPI 1` |
| Red Dead Redemption 2<br><sub>Vulkan · 2026-11</sub> | **Plays with issues** | Reaches gameplay. Its frame rate is limited by CPU time |
| GTFO<br><sub>Direct3D 11 · 2026-11</sub> | **Starts** | Networking and PlayFab sign-in start up. Matches untested |
| Rise of Nations: Extended Edition<br><sub>Direct3D 11, 32-bit · 2026-11-28</sub> | **Starts** | Plays its intro videos and reaches the menu. Matches untested |
<!-- games end -->

Steam sign-in, ownership checks, achievements, stats and Steam Cloud work in tested games.
The Steam overlay is on by default. Press <kbd>Shift</kbd> + <kbd>Tab</kbd> to open it,
or turn it off for a game under **Games**.

### Known limitations

<!-- missing: written by "macos/steamplay docs" from macos/compat/parity.json -->
- Steam screenshots, Remote Play and broadcasting are untested.
- OpenGL above 2.1 requires **Give this game a newer OpenGL** in the game's settings.
- Wine Mono supports some .NET Framework games. Others require Microsoft's implementation or a newer .NET runtime.
- Launchers that depend on Wine Gecko for embedded web pages may fail.
<!-- missing end -->

See [Steam Play feature support](../macos/PARITY.md) for the tests behind each result and
[the changelog](../CHANGELOG.md) for fixes and known issues by release.

## Troubleshooting

If Steam won't install a game, quit Steam and click **Repair** on the **Protium** tab.
If a game won't start, select it under **Games** and open **Troubleshooting**.

The [troubleshooting guide](TROUBLESHOOTING.md) covers launcher failures, black screens,
crashes and low frame rates. [Check your local saves](TROUBLESHOOTING.md#protect-local-saves)
before using **Start fresh** or **Clean up**.

## Community

Join the [Protium Discord](https://discord.gg/zWCxjAqKhF) for live help, game settings and
beta testing. Chat is not copied to GitHub. Share fixes in
[Discussions](https://github.com/0xLeathery/protium/discussions) so others can find them,
and [report bugs](#report-a-game) in Issues.

Share successful setups in [Games That Work](https://github.com/0xLeathery/protium/discussions/categories/games-that-work).
Mention the game, your Mac chip, macOS and Protium versions, how far you played and any settings that helped.
Search for an existing thread first. You don’t need to file an issue to share a success.

- [Announcements](https://github.com/0xLeathery/protium/discussions/categories/announcements) has release and compatibility news.
- [General](https://github.com/0xLeathery/protium/discussions/categories/general) is for tips and experiences.
- [Q&A](https://github.com/0xLeathery/protium/discussions/categories/q-a) is for help getting started or getting a game running.
- [Ideas](https://github.com/0xLeathery/protium/discussions/categories/ideas) is for feature suggestions.

Discussions and issues are public. [Check what you share](PRIVACY.md#what-to-check-before-sharing-files).

## Follow development

Our public GitHub Projects show what’s planned, in progress and waiting for verification.

| Project | What to follow |
| --- | --- |
| [Graphics & Performance](https://github.com/users/0xLeathery/projects/6) | Shader compilation, memory use and frame timing |
| [Compatibility & Testing](https://github.com/users/0xLeathery/projects/7) | Game tests, Mac configurations and regressions |
| [Application & Privacy](https://github.com/users/0xLeathery/projects/8) | App settings, diagnostics and privacy controls |
| [Releases](https://github.com/users/0xLeathery/projects/9) | Release checks, blockers and rollback plans |

A task marked **Awaiting verification** still needs evidence. Check the
[release notes](https://github.com/0xLeathery/protium/releases) to see what has shipped.

## Report a game

For a crash, regression or other bug, [search existing issues](https://github.com/0xLeathery/protium/issues)
and add details if someone has reported it. For a new problem, use the
[game report template](https://github.com/0xLeathery/protium/issues/new?template=game-report.md).
The in-app steps depend on your version.

- **0.7.2 and earlier** — Use the template above to choose what to share. Opening the
  in-app report sends GitHub game and Mac details and saved settings, including **Extra settings**.
- **Starting with the 0.7.3 betas** — Choose **Games → Report a problem**, select the
  affected run and review the draft locally. Click **Copy and Open GitHub** and paste
  the text into the blank issue.

[Review the game log](PRIVACY.md#what-to-check-before-sharing-files) before attaching it.
The [reporting guide](CONTRIBUTING.md#reporting-a-game) explains how to find the right run.

<details>
<summary><strong>Updates and privacy</strong></summary>

Protium caches successful update checks for 24 hours. Click **Update** to install a release,
or uncheck **Tell me about new versions** to disable checks. You can also run
`steamplay updates off`. See [Privacy](PRIVACY.md) for network requests, local logs and diagnostics.

Protium 0.7.2 offers stable releases only. Starting with the 0.7.3 betas, select **Include
beta updates** to opt into signed prereleases. **Check Now** refreshes the list immediately.
See [Beta builds](../macos/BETA.md) for the first install and how to return to stable releases.

</details>

<details>
<summary><strong>Uninstall Protium and keep your saves</strong></summary>

Click **Uninstall** on the **Protium** tab before deleting Protium from Applications.
Steam removes the Windows games it installed through Protium. Steam Cloud saves and local
data in `steamapps/compatdata` stay in place. Check for local saves before using **Clean up**,
which moves the folders you select to the Trash.

</details>

## How it fits together

Protium enables Steam Play through Steam's configuration file and leaves the executable
and signature intact. A background helper restores the settings and tools after Steam
updates. The [architecture guide](../macos/ARCHITECTURE.md) follows a game from **Play**
through Protium's launcher, Wine, FEX and the graphics drivers to Metal.

Protium builds on [athei's](https://github.com/athei) macOS work, including
[mtld3d](https://github.com/athei/mtld3d) and the
[Mesa](https://github.com/athei/mesa), [DXMT](https://github.com/athei/dxmt),
[vkd3d-proton](https://github.com/athei/vkd3d-proton) and [FEX](https://github.com/athei/FEX)
branches. The build scripts pin each revision and apply [Protium's patches](../macos/patches).

<details>
<summary><strong>How Protium compares</strong></summary>

Protium is free and open source. It uses Valve's Proton tree, the Mac Steam client and
open-source graphics layers. This comparison draws on the projects' own descriptions
from November 2026.

| Project | How it runs Windows games on Apple silicon |
| --- | --- |
| [Hadron](https://github.com/Broyojo/hadron) | Also uses native arm64 Wine, FEX and Steam Play in the Mac client. |
| [CrossOver](https://www.codeweavers.com/crossover) | Runs Windows Steam inside a Wine bottle with D3DMetal or DXMT. |
| [NotProton](https://github.com/NotProtonNot/NotProton) | Connects Steam Play in the Mac client to your copy of CrossOver. |
| [Bridgeplay](https://bridgeplay.dev) | Pairs Steam Play in the Mac client with CodeWeavers' Wine and D3DMetal. |
| [steamac](https://github.com/fxgl/steamac) | Runs Linux Steam and Proton in an ARM64 SteamOS virtual machine. |

NotProton helped bring attention to Steam Play in the Mac client. See also
[mach9](https://github.com/athei/mach9), athei's native Wine build with Direct3D 9 on Metal.

</details>

## Build from source

To build the runtime for your own Mac, you'll need Xcode with the Metal toolchain, Homebrew
and a paid Apple Developer Program membership. The [signed release](https://github.com/0xLeathery/protium/releases/latest)
includes the runtime and needs no developer account.

<details>
<summary><strong>Set up signing, build the runtime and connect it to Steam</strong></summary>

### Sign the Wine loader

FEX needs the *Cross-architecture Compatibility Framework* entitlement for memory below
4 GB, 4 KB pages and hardware support for x86 memory ordering.

1. Register an App ID for the loader in Apple's developer portal and enable that capability.
2. Create an *Apple Development* certificate in **Xcode → Settings → Accounts → Manage Certificates**.
3. Run `system_profiler SPHardwareDataType` and register your Mac using its Provisioning UDID.
4. Create a *macOS App Development* profile for the App ID, certificate and Mac. Save it as
   `~/projects/proton-macos-build/signing/loader.provisionprofile`.

### Prepare the dependencies

The [build scripts](../macos) list their Homebrew requirements and environment overrides.
Install `sdl2-compat` for controller support. Set up the default build directory for the downloads.

```sh
export BUILD_ROOT="$HOME/projects/proton-macos-build"
mkdir -p "$BUILD_ROOT/third-party/mtld3d" "$BUILD_ROOT/third-party/wine-mono"
```

- Unpack [llvm-mingw](https://github.com/mstorsjo/llvm-mingw/releases) 20261020
  (`ucrt-macos-universal`) into `~/projects/proton-macos-toolchain/` or point `TOOLCHAIN_DIR`
  at the extracted directory.
- For Direct3D 9 on Metal, download `mtld3d-v0.15.3.tar.xz` from
  [mtld3d](https://github.com/athei/mtld3d/releases) into `$BUILD_ROOT/third-party/mtld3d/`.
- For .NET Framework programs, download `wine-mono-11.2.0-x86.tar.xz` from
  [Wine Mono](https://github.com/madewokherd/wine-mono/releases) into `$BUILD_ROOT/third-party/wine-mono/`.

[The bundler](../macos/bundle-wine.sh) verifies the SHA-256 checksums of both archives and
signs the loader with your profile.

### Build the runtime

```sh
git clone --branch macos-port --recurse-submodules https://github.com/0xLeathery/protium.git
cd protium

macos/build-vulkan.sh
macos/build-gstreamer.sh
MESA_GL=1 macos/build-mesa.sh
PE_MODE=msvc WINE_ARCHS=arm64ec,aarch64,i386 \
  VULKAN_DIST="$BUILD_ROOT/vulkan-dist" EGL_DIST="$BUILD_ROOT/mesa-gl-dist" \
  BUILD_DIR="$BUILD_ROOT/wine-arm64ec" macos/build-wine.sh
macos/build-fex.sh
macos/build-llvm15.sh
macos/build-dxmt.sh
macos/build-vkd3d-proton.sh
macos/build-steam-bridge.sh
BUILD_DIR="$BUILD_ROOT/wine-arm64ec" macos/bundle-wine.sh
```

### Set up Steam

Sign in to Steam once, wait for your library to load and quit Steam. Create the compatibility
tools folder once, then fetch Valve's Windows client files and install the tools.

```sh
sudo mkdir -p /usr/local/share/steam/compatibilitytools.d
sudo chown "$USER" /usr/local/share/steam/compatibilitytools.d
macos/steamplay steamclient
macos/steamplay setup
macos/steamplay guard install
macos/steamplay status
```

Check the helper status before opening Steam. Automatic migration covers an installed
app in its original location. A checkout cannot verify an installed app's running
helper. See [helper recovery](../macos/GUARD_RECOVERY.md). Run `macos/steamplay`
without arguments for all commands.
With Steam closed, `macos/steamplay prefer <app id> proton` selects the Windows version for one game.

</details>

From a checkout, run `macos/steamplay benchmark <app id>` to
[compare the last two recorded Steam sessions](../macos/tests/COMPATIBILITY.md#compare-two-recorded-sessions-locally)
without launching the game or sending data.

See [Contributing](CONTRIBUTING.md) for tests and pull requests, and
[macos/tests](../macos/tests) for the checks used to verify the port.

## Upstream review

[Run the local upstream review](../tools/upstream/README.md) to compare pinned sources,
inspect patch conflicts and preview proposed backports before testing them.

<details>
<summary><strong>Star history</strong></summary>

[![Protium stars over time](https://api.star-history.com/svg?repos=0xleathery/protium&type=Date)](https://www.star-history.com/#0xleathery/protium&Date)

</details>

## Licenses

Protium's own files in `macos/` and `.github/` use the [GPL v3 or later](../LICENSE.protium).
Patches follow the licenses of the projects they change. Wine uses LGPL 2.1 or later.
[Valve's Proton license](../LICENSE.proton) and [the license overview](../LICENSE) cover the
rest of the tree.

Protium has no affiliation with or endorsement from Valve or Apple. Steam and Proton are
trademarks of Valve Corporation. Mac and Metal are trademarks of Apple Inc.

*Protium is hydrogen-1, a single proton and a single electron. The orbit forms the P in the icon.*
