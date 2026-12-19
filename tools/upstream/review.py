"""Engineering decisions are bound to the exact source pair and local patch set."""

import hashlib

# Oldest first. Each change is tried on top of the complete Protium patch stack.
SERIES = {
    "fex": ["4f5a5c6dfa", "16f8690907"],
    "mesa": ["41b81075d6", "ec4684d478"],
    "vkd3d-proton": ["1c2521d999"],
    "dxmt": ["1308b66e93"],
}


def fingerprint(rows, root):
    digest = hashlib.sha256()
    for r in rows:
        if r["active"]:
            digest.update((r["id"] + r["url"] + r["pin"]).encode())
    for p in sorted((root / "macos").glob("build-*.sh")) + sorted(
        (root / "macos/patches").glob("*/*.patch")
    ):
        digest.update(p.name.encode() + p.read_bytes())
    return digest.hexdigest()


STAMP = "832e1531a62cc18b197e67cd3b0d262afa322313556ed52371a1e52624f29246"
# Reviewed source changes, in priority order. Reassess when the inputs change.
NOTES = {
    "fex": (
        "a51beb137f",
        "Protect WOW64 thread state from errno writes",
        "The pinned FEX stores its thread pointer in slot 19 − 3. Wine uses slot 16 for errno. A failed CRT call can therefore overwrite the pointer. Move it to slot 14 and clear freed thread state on WOW64 and ARM64EC. The whole branch conflicts with our WOW64 patch.",
        "High risk • Check that slot 14 stays free and that teardown readers tolerate a null state.",
        [
            "Force a failing CRT call before and after WOW64 thread initialisation and check both errno and the pointer.",
            "Stress thread exit, exceptions and suspension with 32-bit and 64-bit programs. Compare against the current build.",
        ],
    ),
    "vkd3d-proton": (
        "1c2521d999",
        "Preserve shared handle attributes in Direct3D 12",
        "CreateSharedHandle passes the entire SECURITY_ATTRIBUTES structure as its security descriptor. The change reads lpSecurityDescriptor and preserves the inheritance flag for named handles. The pinned object attributes start at zero. Both local resource patches apply to the fork tip, but eight pin-side commits still need accounting for before a full move.",
        "Medium risk • Check Wine object sharing and the Vulkan fallback separately.",
        [
            "Test named and unnamed resources and fences with null, inheritable and non-inheritable attributes.",
            "Open the shared object in a child process and check access and inheritance. Run the D3D12 smoke tests.",
        ],
    ),
    "mesa": (
        "ec4684d478",
        "Keep delayed Vulkan submissions in order on Metal",
        "The driver advertises wait-before-signal support. Upstream reports that a Metal 4 wait can run early after roughly four seconds. Pair the WSI change that orders presentation with the KosmicKrisp change that holds submissions until signals are pending. A full update conflicts in kk_cmd_draw.c.",
        "High risk • Threaded submission can introduce stalls or deadlocks. Check interaction with the local overlay and presentation patches.",
        [
            "Delay a host timeline signal beyond four seconds and verify no early execution or hang.",
            "Exercise binary semaphore reuse and repeated present, resize and overlay operations. Compare frame pacing.",
        ],
    ),
}
HOLDS = {
    "dxmt": (
        "1308b66e93",
        "Cross-process swap chains could help WebView2 launchers. The change uses macdrv_create_remote_metal_layer, absent from our Wine driver. Check the companion Wine implementation and reconcile the swap-chain conflict before testing. DXMT issue 276 is a possible test case, with no confirmed link.",
    ),
    "wine": (
        "eaa5983f60",
        "Our fork matches the pin. The athei Steam redirect overlaps existing lsteamclient code in our ntdll loader. Compare the remote Metal layer support alongside DXMT and preserve Protium’s loader changes.",
    ),
    "vulkan-loader": (
        "664d675319",
        "SDK 1.4.370.0 regenerates dispatch code against matching headers. Check the loader-only history on our side before changing the paired build. No demonstrated game fix yet.",
    ),
    "vulkan-headers": (
        "ca4ece4397",
        "Keep headers and loader on the same SDK tag. New declarations alone do not add driver support.",
    ),
    "gst-orc": (
        "b14e54a283",
        "Review release 0.4.44 with the media stack. Its i386 and AVX-512 fixes have limited relevance to the native arm64 build. Avoid the development tip.",
    ),
    "gstreamer": (
        "70b6268092",
        "The branch includes AV1 and stream restart changes. Check enabled plugins and the maintenance line first. A move to development HEAD would cross a divergent release history.",
    ),
    "ffmpeg": (
        "0fdbea2f63",
        "The development line includes TLS hostname changes. Check the configured decoder subset and maintenance releases before changing the media stack. The pin has substantial separate history.",
    ),
    "llvm-project": (
        "8dfdcc7b7b",
        "The shader converter links LLVM 15. The latest stable 15.x tag matches our pin. A newer major requires separate converter validation.",
    ),
}


def decide(row, stamp):
    c = row["checks"][0]
    n = row["name"]
    if "error" in c:
        return "Unknown", "Source comparison failed. Retry before deciding."
    if not row["active"]:
        return (
            "Monitor" if c["ahead"] else "Current" if not c["behind"] else "Review",
            "Inherited Proton pin. No direct use identified in the macOS build scripts. Check the Mac entry separately where present.",
        )
    if n == "wine":
        checks = row["checks"]
        if any(ch.get("wine_review", {}).get("possible_replacements") for ch in checks):
            return "Review", "A Wine tip may already include a local fix. Check each comparison before retiring any patch."
        if any(ch.get("patches", "").startswith("Blocked") for ch in checks):
            return "Review", "A Wine patch failed to apply. Inspect the affected tip before updating."
        if any(ch.get("wine_review", {}).get("changes") for ch in checks):
            return "Review", "Upstream changed a patched Wine file. Check the linked changes for overlap."
    if stamp == STAMP:
        if n in NOTES and c["head"].startswith(NOTES[n][0]):
            trial = c.get("trial") or {}
            if trial.get("applied") and [s[:10] for s in trial["commits"]] == SERIES[n]:
                return "Backport", NOTES[n][2]
        if (
            n in HOLDS
            and c["head"].startswith(HOLDS[n][0])
            and (
                n != "wine"
                or all("error" not in x for x in row["checks"])
                and row["checks"][1]["head"].startswith("ba2c1c0c41")
            )
        ):
            return "Hold" if c["ahead"] else "Current", HOLDS[n][1]
    return (
        "Review",
        "Source or integration inputs need a fresh assessment. Inspect the comparison and patch results.",
    )


def leads(row, old):
    """Identify previously unseen commits worth reading, never auto-approve a title."""
    seen = {s[:40] for c in (old or {}).get("checks", []) for s in c.get("commits", [])}
    keywords = (
        "macos",
        "metal",
        "darwin",
        "arm64",
        "aarch64",
        "wow64",
        "apple",
        "deadlock",
        "crash",
        "regression",
        "hang",
        "corruption",
        "use-after-free",
        "winemac",
        "kosmickrisp",
        "kk:",
        "swapchain",
        "d3dkmt",
        "steamclient",
    )
    matches = []
    for c in row["checks"]:
        for line in c.get("commits", []):
            sha, title = line[:40], line[41:]
            if sha not in seen and any(k in title.lower() for k in keywords):
                seen.add(sha)
                base = c["url"] + ("/-" if "gitlab." in c["url"] else "")
                matches.append((base + "/commit/" + sha, title))
    return matches
