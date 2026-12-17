# Parity with Steam Play on Linux

What a player gets from Steam Play (Proton) on Linux, and where this macOS build stands on each
point. "Evidence" names the check or the game that showed it; anything without evidence is marked
untested rather than assumed.

Status: **works** · **partial** · **missing** · **untested** · **blocked** (needs something we cannot
change: Mac Steam itself, a vendor, or code we do not write).

The date and the tables below are written from `macos/compat/parity.json` by `macos/steamplay docs`:
change a row there, not here.

<!-- parity: written by "macos/steamplay docs" from macos/compat/parity.json -->
Last reviewed 2026-11-25.

## Steam client integration

| Feature | How Linux does it | Here | What bringing it in takes |
|---|---|---|---|
| Install the Windows build | Steam Play enables it per game | **works**: Steam Play itself. Mac Steam has Linux's Steam Play and runs it while its platform is "linux" (`@sSteamCmdForcePlatformType linux` in the `steam_dev.cfg` next to its executables); it then installs each game's depots by the game's compatibility tool and keeps them across restarts (rollout 2026-11-17: GTFO re-fetched its Windows depot by itself, nothing else changed). `steamplay setup` writes the switch | `steamplay guard` keeps the switch and the tools in place; without them Steam removes Windows installs at its next start |
| Play from the game's own library entry | Steam starts the compatibility tool | **works**: Steam runs `<tool>/run waitforexitandrun <game>` with Proton's environment, as on Linux (IRON NEST, Just Die Already, Kerbal Space Program, 2026-11-17). Runs: 7 games ran well, the newest on 2026-11-24: Call of Duty: Modern Warfare Remastered (2017), Call of Duty: WWII, Call of Duty: World at War, IRON NEST: Heavy Turret Simulator, Just Die Already, Left 4 Dead, Red Dead Redemption 2. | — |
| Compatibility tool list, per-game tool choice; native builds win | Steam Play settings | **works**: two tools in `/usr/local/share/steam/compatibilitytools.d` (the folder Mac Steam scans): `proton-macos` (Windows build through Proton) and `macos-native` (the Mac build, unchanged). `steamplay setup` maps every game in Steam's app cache: a 64-bit or Apple Silicon Mac build wins, everything else gets Proton; `steamplay prefer` overrides one game, and so does the game's page in Protium's window (since 0.6.1; not tried on a game yet). Kerbal got its Mac depot, not its Linux one | The guard maps newly bought games while Steam is not running; whether Steam's own Properties shows the choice is unchecked |
| Steamworks API (login, ownership, Steam DRM, stats, achievements) | lsteamclient to the Linux client | **works**: lsteamclient to Mac Steam's client library (check-wave5 item 10; IRON NEST, Left 4 Dead stats, GTFO login) | — |
| Playtime and "running" status | Steam tracks the tool's processes | **works**: Steam's log shows the game's process added and removed | — |
| Online play, Steam networking | through the client | **partial**: GTFO's network layer and its PlayFab login came up; lobbies and matches untested | Play a match |
| Steam Cloud, by API | through the client | **works**: one case so far: Left 4 Dead saved its config to the cloud | Test more games |
| Steam Cloud, files Steam syncs itself (Auto-Cloud) | Steam maps Windows save paths into the prefix | **works**: under Steam Play, Steam watches the save files in `compatdata/<id>/pfx/drive_c/users/steamuser/...` (IRON NEST, cloud log 2026-11-17) | Test a second game |
| Overlay (Shift+Tab), screenshots, Remote Play, broadcast | Steam injects its overlay library into the Wine process | **partial**: the overlay is on for every game (since 0.7.1; from 0.6.0 it was turned on per game), and a game can turn it off: a tick on the game's page in Protium's window, or `PROTIUM_OVERLAY=0` in its settings file (`~/Library/Application Support/SteamPlay/env.<app id>`). Wine's Mac driver loads Valve's overlay library, which Steam passes to the tool, into the programs in the game's folder. Played in Call of Duty: WWII (Direct3D 11, 2026-11-29): it opens with Shift+Tab, mouse and keys work in it, and it closes. Direct3D 9 defaults to sRGB with the overlay to avoid an unnamed colour space (MudRunner, issue 23). The fix still needs a game test on the affected display. For Vulkan and Direct3D 12, whose frames go through a call the library hooks only with our Mesa patch 0004, there are test programs only, and frame rates on a screen are not measured. Screenshots, Remote Play and broadcast have not been tried | A Direct3D 9 game and a Vulkan game played with it, the Vulkan path's frame rates measured on a screen, and screenshots, Remote Play and broadcast tried. In one run the library did not find where the game's window was (clicks would then land wrong); in the next it did |
| Steam Input (controller layouts, remapping) | virtual controllers Proton reads | **untested**: controllers work directly instead (below) | After the overlay |
| Install scripts (first-run redistributables) | Steam runs them in the prefix | **works**: Protium runs the registry and installer steps Mac Steam leaves out (Red Dead Redemption 2's Vulkan runtime, The Last of Us Part II's PlayStation runtime). A failed step gets one automatic retry on the next launch. Players can then choose Install its Windows components again | Try more games' scripts |
| Shader pre-caching | Steam downloads compiled shaders | **blocked**: Steam-side, Vulkan pipelines; DXMT and Metal keep their own caches | — |
| Updates, DLC, Workshop downloads | Steam | **partial**: Steam does them while the switch is on; Workshop untested | Follows the persistent switch |
| Uninstall removes the prefix | Steam | **missing**: the `compatdata` folder stays | Small tool step |

## Running the game

| Feature | How Linux does it | Here | What bringing it in takes |
|---|---|---|---|
| x86-64 and 32-bit x86 code | native CPU | **works**: through FEX (Just Die Already, GTFO; Left 4 Dead and Call of Duty: World at War, 32-bit). One known hang: the Godot editor (check-wave4 item 11, parked) Runs: 7 games ran well, the newest on 2026-11-24: Call of Duty: Modern Warfare Remastered (2017), Call of Duty: WWII, Call of Duty: World at War, IRON NEST: Heavy Turret Simulator, Just Die Already, Left 4 Dead, Red Dead Redemption 2. | Our fixes to FEX are in `macos/patches/fex` |
| Direct3D 10/11 | DXVK | **works**: DXMT (IRON NEST, Just Die Already, GTFO) Runs: 4 games ran well, the newest on 2026-11-24: Call of Duty: Modern Warfare Remastered (2017), Call of Duty: WWII, IRON NEST: Heavy Turret Simulator, Just Die Already. | — |
| Direct3D 9 | DXVK | **works**: mtld3d (check-wave5 item 6, Left 4 Dead) Runs: 2 games ran well, the newest on 2026-11-24: Call of Duty: World at War, Left 4 Dead. | — |
| Direct3D 12 | vkd3d-proton | **partial**: vkd3d-proton on KosmicKrisp; IRON NEST runs, heavy titles are untested or slow to load, ray tracing untested Runs: 1 game ran well, the newest on 2026-11-01: IRON NEST: Heavy Turret Simulator. | Test a heavy title (The Last of Us Part II is installed) |
| Direct3D 8 and older, DirectDraw | DXVK (d3d8), WineD3D | **untested** | Test an old game |
| Vulkan games | winevulkan | **partial**: Red Dead Redemption 2 reaches gameplay on its Vulkan renderer, with its frame rate limited by CPU time; no other Vulkan game tried Runs: 1 game ran well, the newest on 2026-11-01: Red Dead Redemption 2. | Test a second game |
| OpenGL | native driver | **partial**: macOS's own, up to 2.1, unless a newer one is turned on for the game (check-wave5 item 7). Since 0.7.0 a player can do that with a tick on the game's page in Protium's window (`WINE_USE_EGL=1`): Zink (OpenGL on Vulkan, from Mesa) over KosmicKrisp then gives the game OpenGL 4.6, core and compatibility profile, 64-bit and 32-bit, and Wine's Mac driver shows it in the game's window (check-zink.sh). Played in The Red Solstice (OpenGL 3.3, 32-bit, 2026-12-01): its menu and first level at a steady 60 frames a second, the game's own limit with V-Sync off, with Mesa patch 0006 and the quicker x87 maths turned on for it. It is off by default | More games played with it. Not tried: a game with V-Sync on, a game that asks for 2.1 or less, a window that mixes OpenGL with other drawing, child windows. Smooth lines are drawn plain (the Vulkan driver has no smoothLines). Then on by default for a game that asks for more than 2.1 |
| Fullscreen scaling (Proton's fullscreen hack, FSR) | in Wine's drivers | **missing**: needs OpenGL 3.3; plain fullscreen and resize work (items 5, 9) | After OpenGL |
| HDR, ray tracing, DLSS-style upscalers | DXVK/vkd3d + drivers | **untested**: not expected to work | — |
| Video: H.264, HEVC, VP8/9, WMV, MPEG-4; AAC, MP3, Opus, WMA | GStreamer + FFmpeg | **works**: H.264/AAC and VP9/Opus, with and without a Direct3D 11 device (item 3); the other decoders are built but untested | Test files per codec |
| Video: AV1 | dav1d | **missing**: its wrapper did not build | Build dav1d into the GStreamer set |
| Audio output | PulseAudio/ALSA | **works**: CoreAudio, and a stream follows a change of the default output; crackle in Call of Duty: WWII is open | Find the crackle |
| Microphone, voice chat | same | **untested** | Needs macOS's microphone prompt to reach the loader |
| Keyboard, mouse, cursor capture | X11/Wayland driver | **works**: item 4; mouse look is even in games that move the pointer back to the middle every frame (check-mouse.sh); one unreproduced stuck cursor in IRON NEST | — |
| Game controllers | SDL/hidraw | **partial**: since 0.4.2 controllers come through SDL as on Linux, with the layout of an Xbox controller for every one, and rumble; it is built in and starts, but no controller has been tried with it yet. An Xbox controller worked through the earlier path, XInput and DirectInput (item 8, IOHID). PlayStation and Switch controllers and rumble are untested | Players' reports for each kind of controller; "As macOS reports it" on the game's page in Protium's window (`PROTON_NO_SDL=1`) goes back to the earlier path |
| TLS, HTTP, crypto | GnuTLS, libgcrypt | **works**: items 1, 2; Kerberos/NTLM sign-in missing | Rarely needed by games |
| .NET Framework programs (wine-mono) | bundled | **partial**: Wine Mono has shipped with Protium since 0.7.2. The EA app installer uses it for STAR WARS Jedi: Survivor. Each game's selected Wine supplies its own support package | Test more .NET Framework games and check which games need a newer .NET runtime |
| Embedded web views in launchers (wine-gecko) | bundled | **missing**: not in the bundle, and disabled at launch | Add it; test one publisher launcher |
| Proton's fonts (Arial, Times, Courier stand-ins, CJK) | bundled | **partial**: The app includes Proton's Ume fonts for MS Gothic, MS PGothic and MS UI Gothic. The launcher links Wine's fonts and the Mac's Arial, Courier New, Times New Roman, Tahoma, Microsoft Sans Serif and Wingdings into each prefix. | Verify Japanese text in games and add the missing Chinese, Korean and Indic fonts |
| Per-game fixes and options (`proton` script: quirk lists, `PROTON_*` options, prefix template and upgrades, logs) | the `proton` launcher | **missing**: `steamplay-run.sh` is a minimal stand-in; each new prefix is made from scratch. A player's own options for one game are set on the game's page in Protium's window (`steamplay game`, since 0.6.1): overlay, frame rate, controllers, and any `NAME=value` line | Port Valve's `proton` script to macOS and launch through it: the largest single step towards parity |
| Fast synchronisation (ntsync/fsync) | kernel support | **works**: fsync on macOS, on unless `PROTON_NO_FSYNC=1`: events, semaphores and mutexes are kept in shared memory (check-wave5 item 15; Call of Duty: WWII loads a mission with it) | — |
| Kernel anti-cheat (Easy Anti-Cheat, BattlEye) | vendors' Proton runtimes, where a developer opts in | **blocked**: no macOS runtimes for Windows games | Vendor decision |
| VR | OpenVR bridge | **missing**: not planned | — |

## Install and updates

| Need | Here | What it takes |
|---|---|---|
| One install | **works**: Protium.app in a disk image, with Set up Steam, Repair, Status, Uninstall and Diagnostics (check-setup.sh), Clean up for the Windows folders that uninstalled games leave behind, and an icon in the menu bar that names the running game and opens its log (since 0.6.1; check-menu.sh; used on one Mac so far) | — |
| Loader signed for other Macs | **works**: signed with a Developer ID and its profile, and notarized by Apple; it has run on one Mac so far | Reports from other Macs |
| Valve's Windows client DLLs | **works**: `steamplay steamclient` fetches them from Valve's servers and checks their SHA-256 | — |
| Updates of the runtime | **works**: the app asks GitHub once a day at most and updates itself, and the old version comes back if the new one does not start (check-update.sh) | — |
<!-- parity end -->

## Open, in order
1. Call of Duty: WWII: the stutter and the audio crackle.
2. Full resolution on a real Retina or 4K screen: so far it was only tried by making a normal screen behave like one.
3. The abort when IRON NEST quits (`UIAutomationCore.UiaDisconnectAllProviders` is unimplemented): not looked at again since 2026-11-17.
4. Test the overlay in Direct3D 9, Direct3D 12 and Vulkan games.
5. Port the `proton` launcher script and add wine-gecko and Proton's fonts to the bundle.
6. A match in an online game.
7. Try more games with OpenGL through Zink, test AV1 and play one game for each untested row above.
