# Parity with Steam Play on Linux

[Tested games](../.github/README.md#tested-games) · [Architecture](ARCHITECTURE.md) ·
[Troubleshooting](../.github/TROUBLESHOOTING.md) · [Update these tables](../.github/CONTRIBUTING.md#update-compatibility)

This comparison covers the `macos-port` branch, including changes for the
[0.7.3 betas](BETA.md). See the [changelog](../CHANGELOG.md) for features in each release.

**Works** means a game or a check demonstrated the feature. **Partial** means some cases
work. **Missing** means Protium lacks the feature. **Untested** means it still needs a
check. **Blocked** means support depends on Steam, a vendor or another project.

The review date refers to the documentation. The smaller lines under some features summarize
recent evidence from the preceding 45 days. A game can count even if it **plays with issues**.
A local session lasting at least ten minutes can also count. Month-only dates count from
the first of the month. See the [game results](../.github/README.md#tested-games) for
individual verdicts and dates.

The tables come from [parity.json](compat/parity.json). Numbered checks refer to
[check-wave5.sh](tests/check-wave5.sh) unless another script is named.

<!-- parity: written by "macos/steamplay docs" from macos/compat/parity.json -->
Last reviewed 2026-12-17.

## Steam client integration

| Feature | Linux | Protium | Next step |
|---|---|---|---|
| Install the Windows build | Steam Play enables it per game | **works**<br>Protium enables Steam Play in `steam_dev.cfg`. Steam downloads the build selected by each game's tool. GTFO downloaded its Windows files again on 2026-11-17. | The guard restores the setting and tools if a Steam update removes them. |
| Play from the game's own library entry | Steam starts the compatibility tool | **works**<br>Steam calls `<tool>/run waitforexitandrun <game>` with Proton's environment. Tested with IRON NEST, Just Die Already and Kerbal Space Program on 2026-11-17.<br><sub>5 games ran, most recently on 2026-12-01 (Call of Duty: Modern Warfare 2 (2009), Call of Duty: Modern Warfare Remastered (2017), Call of Duty: World at War, DOOM, The Red Solstice).</sub> | — |
| Per-game build selection | Steam Play settings | **works**<br>Steam uses `macos-native` for compatible Mac builds and `proton-macos` for Windows. Kerbal Space Program got its Mac build. The Games tab and `steamplay prefer` can override the default. | Synthetic tests cover missing mappings on exit, competing preferences, recovery and warning-only handoffs. Verify the loaded helper, in-app override and Steam's Properties on a Mac. |
| Steamworks API (login, ownership, Steam DRM, stats, achievements) | lsteamclient to the Linux client | **works**<br>lsteamclient connects to Mac Steam. Checked by check-wave5 item 10, IRON NEST, Left 4 Dead stats and GTFO sign-in. | — |
| Playtime and "running" status | Steam tracks the tool's processes | **works**<br>Steam's log records when the game's process starts and stops. | — |
| Online play, Steam networking | through the client | **partial**<br>GTFO initialized networking and PlayFab sign-in. Lobbies and matches remain untested. | Play a match. |
| Steam Cloud, by API | through the client | **works**<br>Left 4 Dead saved its configuration to Steam Cloud. | Test another game. |
| Steam Cloud, files Steam syncs itself (Auto-Cloud) | Steam maps Windows save paths into the prefix | **works**<br>Steam watched the save files in `compatdata/<id>/pfx/drive_c/users/steamuser/...` for IRON NEST (cloud log, 2026-11-17). | Test a second game. |
| Overlay, screenshots, Remote Play and broadcasting | Steam injects its overlay library into the Wine process | **partial**<br>Shift+Tab has been on by default since 0.7.1. It worked in Call of Duty: WWII (Direct3D 11, 2026-11-29), with one window positioning issue. Direct3D 9 now defaults to sRGB with the overlay to address a possible MudRunner crash ([#23](https://github.com/0xLeathery/protium/issues/23)). Vulkan and Direct3D 12 have only run overlay probes with Mesa patch 0004. | Retest MudRunner on the affected display. Measure Vulkan frame times and try screenshots, Remote Play and broadcasting. |
| Steam Input (controller layouts, remapping) | virtual controllers Proton reads | **untested**<br>Direct controller input is a separate path. See Game controllers below. | Try a remapped Steam Input layout in a game. |
| Install scripts (first-run redistributables) | Steam runs them in the prefix | **works**<br>Protium runs Windows installers and writes 32-bit and 64-bit registry entries. Examples include Red Dead Redemption 2's Vulkan runtime, The Last of Us Part II's PlayStation runtime and the EA app. A failed step gets one automatic retry on the next launch. | Try more games' scripts. See [launcher troubleshooting](../.github/TROUBLESHOOTING.md#check-the-launcher) to repeat them manually. |
| Shader pre-caching | Steam downloads compiled shaders | **blocked**<br>Steam controls Vulkan shader downloads. DXMT and Metal keep local caches. | — |
| Updates, DLC, Workshop downloads | Steam | **partial**<br>Steam handles updates and DLC with Steam Play enabled. Workshop downloads remain untested. | Test a Workshop subscription. |
| Automatic prefix removal on uninstall | Steam | **missing**<br>The game's `compatdata` folder stays in place to protect local saves. | Use [Clean up](../.github/TROUBLESHOOTING.md#protect-local-saves) after checking for saves. |

## Running the game

| Feature | Linux | Protium | Next step |
|---|---|---|---|
| x86-64 and 32-bit x86 code | native CPU | **works**<br>FEX runs Just Die Already and GTFO, plus 32-bit Left 4 Dead and Call of Duty: World at War. The Godot editor hung in check-wave4 item 11.<br><sub>5 games ran, most recently on 2026-12-01 (Call of Duty: Modern Warfare 2 (2009), Call of Duty: Modern Warfare Remastered (2017), Call of Duty: World at War, DOOM, The Red Solstice).</sub> | Recheck the editor separately from the Godot game fixes in 0.7.1. |
| Direct3D 10/11 | DXVK | **works**<br>IRON NEST, Just Die Already and GTFO ran through DXMT.<br><sub>1 game ran, most recently on 2026-11-24 (Call of Duty: Modern Warfare Remastered (2017)).</sub> | — |
| Direct3D 9 | DXVK | **works**<br>Left 4 Dead ran through mtld3d. Item 6 checks both 32-bit and 64-bit rendering.<br><sub>2 games ran, most recently on 2026-11-28 (Call of Duty: Modern Warfare 2 (2009), Call of Duty: World at War).</sub> | — |
| Direct3D 12 | vkd3d-proton | **partial**<br>IRON NEST runs through vkd3d-proton and KosmicKrisp. Version 0.7.2 reduced large-shader stalls seen in Dragon Quest Monsters 4 Demo on M4. Ray tracing is untested. | Check load times and gameplay in a demanding title. |
| Direct3D 8 and older, DirectDraw | DXVK (d3d8), WineD3D | **untested** | Test an old game. |
| Vulkan games | winevulkan | **partial**<br>DOOM reached missions with `+r_renderAPI 1` on 2026-11-28. Red Dead Redemption 2 reached gameplay with a CPU-limited frame rate. In RDR2’s snowy opening chapter, trees and rocks stopped flashing on an M4 Pro running macOS 27.3. Both games have reported issues.<br><sub>1 game ran, most recently on 2026-11-28 (DOOM).</sub> | Compare frame times and retest resolution changes. |
| OpenGL | native driver | **partial**<br>The default path provides OpenGL 2.1 for most games. Since 0.7.0 the per-game option uses Zink over KosmicKrisp for up to 4.6 in 32-bit and 64-bit programs (check-zink.sh). The Red Solstice held 60 fps with faster x87 maths on a trial build, 2026-12-01. | Test more games, V-Sync, older contexts, child windows and mixed drawing. Smooth lines still render as plain lines. |
| Fullscreen scaling (Proton's fullscreen hack, FSR) | in Wine's drivers | **missing**<br>Plain fullscreen and resizing work (items 5 and 9). The scaling path needs OpenGL 3.3. | Check scaling with the optional OpenGL driver. |
| HDR, ray tracing, DLSS-style upscalers | DXVK/vkd3d + drivers | **untested**<br>Support is unlikely. | — |
| Media playback (H.264, HEVC, VP8/9, WMV, MPEG-4, AAC, MP3, Opus, WMA) | GStreamer + FFmpeg | **works**<br>H.264/AAC and VP9/Opus played with and without a Direct3D 11 device (item 3). Other built decoders still need testing. | Test files per codec. |
| AV1 video | dav1d | **missing**<br>The dav1d wrapper failed to build. | Include dav1d in the GStreamer build. |
| Audio output | PulseAudio/ALSA | **works**<br>CoreAudio follows changes to the default output. Call of Duty: WWII still has a reported crackle. | Investigate the crackle. |
| Microphone, voice chat | PulseAudio/ALSA | **untested** | Check whether the Wine loader can request microphone access on macOS. |
| Keyboard, mouse, cursor capture | X11/Wayland driver | **works**<br>Mouse look is smooth in games that recenter the pointer each frame (item 4 and check-mouse.sh). IRON NEST had one stuck cursor that hasn't been reproduced. | — |
| Game controllers | SDL/hidraw | **partial**<br>SDL defaults to an Xbox layout. The SDL and rumble code is present, but physical controller tests are pending. An Xbox controller worked on the older IOHID path via XInput and DirectInput (item 8). | Check Xbox, PlayStation and Switch controllers and rumble. Compare [As macOS reports it](../.github/GAME_SETTINGS.md#controllers). |
| TLS, HTTP, crypto | GnuTLS, libgcrypt | **works**<br>Items 1 and 2 passed. Protium lacks Kerberos and NTLM sign-in, which games rarely need. | — |
| .NET Framework programs (wine-mono) | bundled | **partial**<br>Protium has included Wine Mono since 0.7.2. The EA app installed and STAR WARS Jedi: Survivor reached its opening logo. Each game's selected Wine supplies its own support package. | Test more .NET Framework games and check which games require a newer .NET runtime. |
| Embedded web views in launchers (wine-gecko) | bundled | **missing**<br>Protium omits Wine Gecko and disables mshtml at launch. | Bundle Gecko and test a launcher that requires it. |
| Proton's fonts (Arial, Times, Courier stand-ins, CJK) | bundled | **partial**<br>The app includes Ume for MS Gothic, MS PGothic and MS UI Gothic and Source Han Sans for SimSun, NSimSun, Microsoft YaHei and Malgun Gothic. The launcher links Wine's fonts and Mac substitutes such as Arial, Courier New and Times New Roman into the prefix. It keeps existing font files. | Verify Japanese, Simplified Chinese and Korean text in games and add the missing Indic fonts. |
| Valve's launcher, compatibility fixes and prefix upgrades | the `proton` launcher | **missing**<br>Protium uses `steamplay-run.sh` and builds each prefix from scratch. Its own [per-game settings](../.github/GAME_SETTINGS.md) cover overlays, frame rate, OpenGL, controllers and environment overrides. | Port Valve's `proton` launcher and its game-specific fixes. |
| Fast synchronisation (ntsync/fsync) | kernel support | **works**<br>fsync is on by default. Events, semaphores and mutexes use shared memory (check-wave5 item 15). Call of Duty: WWII loads a mission with it. | — |
| Kernel anti-cheat (Easy Anti-Cheat, BattlEye) | vendors' Proton runtimes, where a developer opts in | **blocked**<br>The vendors provide no macOS runtime for Windows games. | Requires vendor support. |
| VR | OpenVR bridge | **missing**<br>Protium has no plans for VR support. | — |

## Install and updates

| Feature | Protium | Next step |
|---|---|---|
| Installation and maintenance | **works**<br>The signed disk image includes setup, repair, status, uninstall, diagnostics and cleanup. The menu bar shows the running game and opens its log. See check-setup.sh and check-menu.sh. | — |
| Loader signed for other Macs | **works**<br>The loader uses a Developer ID and provisioning profile. Apple notarized the app. Testing covers one Mac so far. | Collect reports from other Macs. |
| Valve's Windows client DLLs | **works**<br>`steamplay steamclient` downloads the files from Valve and verifies the package's SHA-256 digest. | — |
| App updates | **works**<br>Protium caches successful update checks for 24 hours. Players can check immediately or opt into [signed betas](BETA.md). The updater restores the old app if the replacement fails to start (check-update.sh). | — |
<!-- parity end -->

## Priorities

1. Investigate stutter and audio crackle in Call of Duty: WWII.
2. Check full resolution on a physical Retina or 4K display. The original test simulated HiDPI.
3. Revisit the IRON NEST abort on exit involving `UIAutomationCore.UiaDisconnectAllProviders`.
4. Test the Steam overlay in Direct3D 9 and Vulkan games, including screenshots, Remote Play and broadcasting.
5. Port the `proton` launcher script, add Wine Gecko and fill the remaining gaps in font support.
6. Play a match in an online game.
7. Try more games with OpenGL through Zink, add AV1 and check the untested rows above one game at a time.
