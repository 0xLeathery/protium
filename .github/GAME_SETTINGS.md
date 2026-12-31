# Game settings

[Install](README.md#install) · [Tested games](README.md#tested-games) ·
[Troubleshooting](TROUBLESHOOTING.md) · [Privacy](PRIVACY.md)

Open **Games** in Protium and select an installed game. The line below its name tells you
which version Steam runs. Changes to a running game's settings take effect on its next launch.

## Choose a version

Use **Steam runs** to choose a build. Protium shows Windows-specific controls only when
the Windows version is selected. Unavailable builds are disabled.

| Choice | What Steam runs |
| --- | --- |
| **Let Protium choose** | A compatible 64-bit Mac build when one exists, otherwise the Windows build through Protium. Intel Mac builds still use Rosetta. |
| **Its Windows version** | The Windows build through Protium, even when a Mac version exists. |
| **Its Mac version** | The game's own Mac build. |

Quit Steam normally before changing a build. Wait for Protium to finish, check
**Status** and reopen Steam yourself. If a choice is unconfirmed, leave Steam
closed and [resolve the warning](../macos/GUARD_RECOVERY.md) first.
Steam downloads the selected build in place of the installed one. Check your saves first.
A game's Mac and Windows versions may store them differently.

## Display and overlay

| Setting | Default | When to change it |
| --- | --- | --- |
| **Steam overlay** | On | Press **Shift+Tab** to open it. Disable it for a game if input or drawing goes wrong. |
| **Frame rate** | As in every game | Choose **On** or **Off** to override the global Metal performance display. This shows frame rate and frame times. It doesn't cap the frame rate. |
| **OpenGL** | macOS OpenGL | Enable **Give this game a newer OpenGL** for games that need more than 2.1. This uses Mesa's Zink driver for up to OpenGL 4.6. |

The **Protium** tab has two display settings for all Windows games. **Show frame rate in
games** sets the default for **Frame rate**. **Use the screen's full resolution in games**
lets games use the main display's full pixel resolution on HiDPI screens. Try a lower
in-game resolution first if only one game runs slowly.

## Controllers

Under **Controllers come**, the default presents an Xbox layout. For a game with built-in
PlayStation support, try **A PlayStation controller as itself** to get its button prompts.
If the game stops recognizing a controller, try **As macOS reports it** to use the earlier
input path. Controller models, rumble and Steam Input support still need more testing.

## Troubleshooting options

Open **Troubleshooting** for the selected game. Try one change, relaunch and compare the
same scene. Leave options that don't help at their defaults.

| Option | Effect |
| --- | --- |
| **Game log** | **Normal** is the default. **Debug — next attempt** adds exception and process details once, even if startup fails. **Debug — until turned off** repeats this for this game until you choose **Normal**. Debug can slow play and write larger logs. |
| **Have its threads wait for each other the older, slower way** | Disables fast synchronization for this game. Try it for hangs. |
| **Translate its code afresh at every start** | Stops reusing FEX's translated code. Loading may take longer. |
| **Do its older kind of maths the quicker, less exact way** | Uses lower precision for x87 calculations. *The Red Solstice* loaded faster with this and the newer OpenGL option. Undo it if visuals or gameplay change. |
| **Give up Intel's memory ordering** | Leave **Never (Protium's choice)** selected unless testing a specific performance issue. |
| **Install its Windows components again** | Repeats the game's Windows install steps on the next launch. |
| **Start fresh** | Keeps the old Windows folder and creates a new one at next launch. [Check local saves first](TROUBLESHOOTING.md#protect-local-saves). |

## Extra settings and reset

Enter one `NAME=value` per line in **Extra settings** and click **Save extra settings**.
Use this for a specific setting you understand. For example, `MTL_HUD_ENABLED=1` turns on
the frame rate display. Remove the line and save again to use the **Frame rate** menu.

- Extra settings override the matching controls. Steam's **Launch Options** field is for
  game arguments such as `+r_renderAPI 1`. Put Protium environment variables in the app.
- An existing `~/Library/Application Support/SteamPlay/env.<app id>` file is read last and
  takes precedence. **Show the file** reveals it. The launcher runs it as a shell script,
  so only use a file whose contents you trust.
- **Back to Protium's settings** clears saved overrides for this game, including extra lines.
  The version choice, handwritten file, **How it runs** rating and Windows folder stay in place.

> [!IMPORTANT]
> Keep private data out of settings. Local run records can contain custom values.
> In 0.7.2 and earlier, **Report a problem** sends saved **Extra settings** to GitHub
> when the form opens. Use the [manual form](https://github.com/0xLeathery/protium/issues/new?template=game-report.md).
> Starting with the 0.7.3 betas, the [local draft](PRIVACY.md#before-you-report-a-game)
> omits custom settings. Check logs before sharing them on any version.

## Record a result

**How it runs** saves your assessment locally. Protium uses it ahead of automated estimates.
Share a successful setup in [Games That Work](https://github.com/0xLeathery/protium/discussions/categories/games-that-work).
For a bug, [file a game report](CONTRIBUTING.md#reporting-a-game).
