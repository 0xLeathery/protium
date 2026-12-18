# Read-only Windows game fingerprint

From the repository root, pass the actual game executable to the command.

```sh
python3 -IB macos/steamplay fingerprint "/path/to/Game.exe"
```

For Unreal games choose the shipping executable instead of the bootstrapper.
The command prints JSON to stdout. It does not run the executable, ask Steam
for library data, update the survey cache, save a report or change preferences.
It uses the selected file and adjacent markers only. Existing discovery and
launch behavior do not consume the profile.

- **Graphics** lists Direct3D 9–12, Vulkan and OpenGL imports from the selected
  PE and a matching Unity player. Delayed imports are weaker evidence.
- **Engines** lists possible Unity, Unreal, Godot and Source matches. Conflicting
  clues are retained. A filename alone cannot establish an engine version.
- **CPU** reports the PE architecture, the SSE2 baseline for x86-64 and any
  explicitly declared instruction requirements. Managed PE32 can be AnyCPU.
  For x86 and x86-64 the reader recognizes full lines such as
  `Minimum CPU features: SSE4.2, AVX` or `Required CPU features: AVX2` in
  adjacent UTF-8 system_requirements.txt or system-requirements.txt up to
  64 KiB. Unrecognized or recommended specs leave features unknown.
- **Dependencies** lists known Visual C++, .NET, DirectX and Steamworks
  indicators. An import does not prove a dependency is missing.

Confidence applies to the static clue. No result establishes playability or
selects a runtime. Empty lists indicate no recognized evidence. Dynamic loading,
packed games and other directories can hide requirements. The reader limits
each import table to 512 entries and rejects directories above 8,192 entries.
It skips symlink markers and rejects a linked executable. Output excludes
selected paths, raw requirements text and unrecognized imports.

## Isolated verification

```sh
python3 -IB -m unittest discover -s macos/tests -p test_fingerprint.py
```

The tests generate inert Windows headers and settings in temporary directories.
They compare file contents, modes, modification times and inodes before and
after the CLI runs, including failure paths.
