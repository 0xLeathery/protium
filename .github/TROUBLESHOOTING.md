# Troubleshooting Protium

[Install](README.md#install) · [Tested games](README.md#tested-games) ·
[Game settings](GAME_SETTINGS.md) · [Report a game](#report-a-game)

Start with the [latest release](https://github.com/0xLeathery/protium/releases/latest).
Change one setting at a time, quit and relaunch the game, then undo anything that didn't help.
If the failure is hard to reproduce, [save the log](#capture-a-useful-log) before trying again.

| Symptom | First check |
| --- | --- |
| Setup stops or Steam won't install a game | [Finish Steam setup](#finish-steam-setup) |
| Steam installs the Mac version | [Choose a different version](GAME_SETTINGS.md#choose-a-version) |
| Play returns to the library or a launcher closes | [Check the launcher](#check-the-launcher) |
| A game shows a black screen, freezes or crashes | [Check graphics and startup](#check-graphics-and-startup) |
| Loading is slow or the frame rate drops | [Check performance](#check-performance) |
| Controller buttons or prompts are wrong | [Controller settings](GAME_SETTINGS.md#controllers) |

## Finish Steam setup

1. Confirm you have a Mac with Apple silicon, macOS 27.0 or later and Steam for Mac.
   Open Protium from **Applications** after dragging it out of the disk image.
2. Open Steam, sign in, wait until your library appears and quit Steam completely.
   Closing the Steam window can leave the client running.
3. In Protium, open the **Protium** tab. Click **Set up Steam** for a first install or
   **Repair** if Windows games were available before. Both actions check Steam's files
   and fetch missing Windows client files from Valve.
4. Click **Status**. If setup succeeded, reopen Steam and check the game's library page.
   If setup still fails, **Diagnostics** lists the Steam files Protium couldn't find.

If the library warning persists after Steam quits, check the `ready for setup` line
in **Diagnostics**. Steam can use a single file or a folder of smaller files
(shards). A missing single file is normal when Steam uses the folder. Leave
Steam’s files in place. If Steam saved fewer than 256 files, Protium checks
the files against the history in Steam’s `logs/appinfo_log.txt`. It waits
when it cannot tell whether a file was replaced or a game went missing.

If setup still waits, share the `ready for setup` line, Steam client version,
number of `appinfo_XX.vdf` files, and the file and app counts from the latest
`ThreadedReadShards` line if available. Mention whether Steam logged any
`App cache succeeded writing` lines afterwards. Keep the full log private.

If Protium cannot verify Steam's tools, Windows installations may be at risk.
Quit Steam normally. Check **Status** and your build choices before **Repair**.
The updated helper warns and leaves Steam alone. An older helper can still close and
reopen Steam until migration finishes. Keep Steam closed through any requested macOS
sign-out and sign-in. [Check the helper and recover settings](../macos/GUARD_RECOVERY.md).

## Check the launcher

Select the game under **Games** in Protium. Confirm that it uses **Its Windows version**.
A game running its Mac version has no Wine settings or Protium game log.

- **First launch.** Allow time for installers to finish. Starting with the 0.7.3 betas,
  Protium retries a failed or timed-out installer once at the next launch. If a component
  is still missing, quit the game and choose **Troubleshooting → Install its Windows
  components again**. The next launch repeats the game's install steps.
- **EA app.** Protium includes Wine Mono and runs the EA installer silently. If reinstalling
  components doesn't help, quit the game and try **Troubleshooting → Start fresh**. Read
  [Protect local saves](#protect-local-saves) first. Testing reached the opening logo of
  *STAR WARS Jedi: Survivor*. Other EA titles may behave differently.
- **Online play.** A successful sign-in only confirms that stage of startup. Games requiring
  kernel-level anti-cheat are unlikely to work. Check [feature support](../macos/PARITY.md)
  before resetting the game.

## Check graphics and startup

- **Black screen in an OpenGL game.** Try **Give this game a newer OpenGL (up to 4.6)**.
  This can help games that require a version above 2.1. Turn it off if graphics get worse.
- **DOOM.** In Steam, open the game's **Properties → General → Launch Options** and enter
  `+r_renderAPI 1` to select Vulkan. Remove the option to undo the change.
- **Trouble with Shift+Tab.** Turn off **Steam overlay** for that game and relaunch it.
- **Crash after an update.** In **Troubleshooting**, try **Translate its code afresh at
  every start**. Turn it back off if it makes no difference.
- **Freeze.** Try **Have its threads wait for each other the older, slower way** under
  **Troubleshooting**. This can reduce performance.

## Check performance

First loads can take minutes while a game compiles shaders. Compare the same scene on a
second run. Set **Frame rate** to **On** for the game to see frame times and frames per second.

If performance stays low, lower the resolution in the game. On a Retina or 4K display, you
can also uncheck **Use the screen's full resolution in games** on the **Protium** tab.
That affects all Windows games. For an older 32-bit game such as *The Red Solstice*, see
[the faster maths option](GAME_SETTINGS.md#troubleshooting-options).

## Protect local saves

A game's Windows folder, also called its *prefix*, can contain saves that Steam Cloud
doesn't sync. Look in the game's Steam library under `steamapps/compatdata/<app id>/`.
Back up local saves before removing folders.

| Action | What happens |
| --- | --- |
| **Back to Protium's settings** | Clears this game's Protium overrides, including **Extra settings**. Keeps the Windows folder. |
| **Start fresh** | Renames `pfx` to `pfx.before-<date and time>`. The next launch creates a new `pfx`. Local saves in the old folder may be absent in the new one. |
| **Clean up** | Moves selected old folders and folders left by uninstalled games to the Trash. Check for saves before emptying it. |
| **Uninstall** on the Protium tab | Removes Protium's integration with Steam. Steam removes the Windows games installed through Protium. Cloud saves and the folders in `compatdata` remain. |

## Capture a useful log

1. In **Games**, select the game, open **Troubleshooting** and enable **Write a detailed
   log at its next start**.
2. Reproduce the problem once, then quit the game. The extra logging applies to one launch.
3. Choose **Show its log** and copy `steamplay-run.log`. If you already launched again,
   [find the earlier log](CONTRIBUTING.md#find-the-logs) and check its timestamp.
4. For Steam setup problems, click **Diagnostics** on the **Protium** tab to save a
   separate report on your Desktop.

## Report a game

Use the [manual report](https://github.com/0xLeathery/protium/issues/new?template=game-report.md)
on any version. Starting with the 0.7.3 betas, **Report a problem** also lets you choose
the run and [review a local draft](CONTRIBUTING.md#reporting-a-game). Describe the last
screen you saw, the steps to reproduce it and which changes helped.
[Check the log](PRIVACY.md#what-to-check-before-sharing-files) before attaching it.
