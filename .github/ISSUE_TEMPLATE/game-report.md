---
name: Game report
about: How a Windows game runs on Protium, or where it stops.

---

**Please update Protium first.** Open Protium: if it shows an **Update** button, press it (an
older version without one: download the newest from the
[releases page](https://github.com/0xLeathery/protium/releases/latest)), then try the game again.
A report about an older version is often about something fixed since.

- Game and Steam app id:
- How far it gets (does not start, crashes at ..., menu, plays with problems, plays well):
- What goes wrong:
- Launch options, if you set any (the game's Properties in Steam, General):
- Graphics API, if you know it (Direct3D 9, 11, 12, Vulkan, OpenGL):

## Mac
- Model and chip (Apple menu, About This Mac), e.g. MacBook Air, M5:
- macOS version:
- Protium version (in the title of Protium's window):

## Files

If you used **Report a problem**, paste the draft you reviewed in Protium and attach the
log for the selected run if you can. Read it first and remove any private details. GitHub
issues are public.

To find the log by hand, open `steamapps/compatdata/<app id>/` in the game's Steam library.
The newest log is `steamplay-run.log` and the five earlier ones are `steamplay-run.prev.log`
through `steamplay-run.prev5.log`. Check the date and version on the first line. If you
cannot find the log, mention that here.

For a Steam setup problem, **Diagnostics** in Protium saves a separate file on your
Desktop. It names your other games and disks. [Check what it includes](https://github.com/0xLeathery/protium/blob/macos-port/.github/PRIVACY.md)
before you share it.
