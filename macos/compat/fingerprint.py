"""Static evidence for one Windows entry point. No library discovery or persistence."""
# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import contextmanager
import os
import re
import stat
import struct

MACHINES = {(0x14c, 32): "x86", (0x8664, 64): "x86_64", (0xaa64, 64): "arm64"}
DEPENDENCIES = {
    "mscoree.dll": ".NET Framework", "hostfxr.dll": ".NET", "coreclr.dll": ".NET",
    "vcruntime140.dll": "Visual C++ v14", "vcruntime140_1.dll": "Visual C++ v14",
    "msvcp140.dll": "Visual C++ v14", "msvcr120.dll": "Visual C++ 2013",
    "msvcp120.dll": "Visual C++ 2013", "xinput1_3.dll": "DirectX legacy runtime",
    "d3dx9_43.dll": "DirectX legacy runtime", "xaudio2_7.dll": "DirectX legacy runtime",
    "steam_api.dll": "Steamworks", "steam_api64.dll": "Steamworks",
}
FEATURES = ("sse2", "sse4.1", "sse4.2", "avx", "avx2")
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


@contextmanager
def regular(folder, name):
    fd = os.open(name, READ, dir_fd=folder)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError
        yield fd
    finally:
        os.close(fd)


def finding(value, evidence, confidence="high"):
    return {"value": value, "evidence": evidence, "confidence": confidence}


def cpu(info, folder, files):
    # A managed PE32 image may be AnyCPU. Its machine field alone cannot decide.
    arch = MACHINES.get((info["machine"], info["bits"]), "unknown")
    if info["managed"] and arch == "x86":
        arch = "unknown"
    result = {"architecture": finding(arch, "PE machine and format", "high" if arch != "unknown" else "unknown"),
              "requirements": {key: finding("unknown", "no conclusive evidence", "unknown") for key in FEATURES}}
    if arch == "x86_64":
        result["requirements"]["sse2"] = finding("required", "x86-64 baseline")
    if arch not in ("x86", "x86_64"):
        return result
    # Only accept an explicit minimum, never arbitrary byte sequences or recommended specs.
    for name in ("system_requirements.txt", "system-requirements.txt"):
        if name not in files:
            continue
        with regular(folder, files[name]) as fd:
            raw = os.read(fd, 65537)
        if len(raw) > 65536:
            continue
        for line in raw.decode("utf-8-sig", "replace").lower().splitlines():
            match = re.fullmatch(r"(?:minimum cpu features|required cpu features):[ \t]*(.+)", line.strip())
            if match:
                tokens = [item.strip() for item in match[1].split(",")]
                if all(token in FEATURES for token in tokens):
                    for token in tokens:
                        result["requirements"][token] = finding("declared", name + " minimum CPU features", "medium")
    return result


def profile(folder, name, headers, graphics):
    with regular(folder, name) as fd:
        info = headers(fd)
    if not info["sections"] or not info["flags"] & 2 or info["flags"] & 0x2000:
        raise ValueError
    stem = name[:-4].lower()
    files = {}
    with os.scandir(folder) as entries:
        for i, entry in enumerate(entries):
            if i >= 8192:
                raise ValueError
            if entry.is_file(follow_symlinks=False):
                key = entry.name.lower()
                files[key] = entry.name if key not in files else None
    files = {key: value for key, value in files.items() if value}
    engines = []
    images = [("executable", info)]
    if "unityplayer.dll" in files:
        engines.append(finding("Unity", "UnityPlayer.dll", "medium"))
        with regular(folder, files["unityplayer.dll"]) as fd:
            try:
                player = headers(fd)
            except (ValueError, struct.error):
                player = None
        if player and player["flags"] & 0x2000 and player["machine"] == info["machine"]:
            images.append(("UnityPlayer.dll", player))
    if stem.endswith(("-win64-shipping", "-win32-shipping")):
        engines.append(finding("Unreal", "Windows shipping executable suffix", "medium"))
    if stem + ".pck" in files:
        engines.append(finding("Godot", "matching .pck", "medium"))
    if "engine.dll" in files and ("vgui2.dll" in files or "tier0.dll" in files):
        engines.append(finding("Source", "engine.dll and Source support library", "medium"))
    apis, dependencies = [], []
    if info["managed"]:
        dependencies.append(finding(".NET", "PE CLR directory"))
    if stem + ".runtimeconfig.json" in files:
        dependencies.append(finding(".NET", "matching .runtimeconfig.json", "medium"))
    for source, image in images:
        for kind in ("direct", "delayed"):
            for dll in sorted(image[kind]):
                evidence = "%s %s import of %s" % (source, kind, dll)
                confidence = "high" if kind == "direct" else "medium"
                if dll in graphics:
                    apis.append(finding(graphics[dll], evidence, confidence))
                if dll in DEPENDENCIES:
                    dependencies.append(finding(DEPENDENCIES[dll], evidence, confidence))
    return {"graphics": apis, "engines": engines, "cpu": cpu(info, folder, files),
            "dependencies": dependencies}


def inspect_game(path, headers, graphics):
    parent, name = os.path.split(path)
    if not name.lower().endswith(".exe"):
        raise ValueError
    folder = os.open(parent or ".", READ | os.O_DIRECTORY)
    try:
        return profile(folder, name, headers, graphics)
    finally:
        os.close(folder)
