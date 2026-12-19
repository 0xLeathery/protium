"""Isolated KosmicKrisp shader reuse probe for G7. See SHADER_REUSE.md."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

SOURCE = Path(__file__).with_name("vk_loop_scope_test.c")
TOTAL = re.compile(
    rb"^MESA: info: KosmicKrisp: pipelines made in all: (\d+) render and (\d+) compute "
    rb"pipelines in [^\r\n]*?; (\d+) shaders from a cache\r?$", re.M)
# A fresh process per step. The last run checks the original cache still works
# after the disabled and empty-cache controls.
STEPS = (("cold", "a", False, 0), ("repeat", "a", False, 1),
         ("disabled", "a", True, 0), ("reset", "b", False, 0),
         ("reopen", "a", False, 1))


def deserialisations(stdout, stderr):
    if stdout.splitlines().count(b"vk loop scope: 3 cases, 0 wrong") != 1:
        raise ValueError("Missing successful compute reference check")
    totals = TOTAL.findall(stderr)
    if len(totals) != 1 or totals[0][:2] != (b"0", b"1"):
        raise ValueError("Expected one device total for one compute pipeline. Check KK_COMPILE_STATS support")
    return int(totals[0][2])


def run(driver, headers, root):
    probe = root / "probe"
    subprocess.run(["clang", "-O2", "-Wall", "-I", str(headers), str(SOURCE.resolve()),
                    "-o", str(probe)], check=True, timeout=90)
    digest = hashlib.sha256(driver.read_bytes()).hexdigest()
    results = {}
    for label, folder, disabled, expected in STEPS:
        cache = root / folder
        cache.mkdir(exist_ok=True)
        # Exclude inherited shader overrides and player cache locations.
        env = dict(HOME=str(root), TMPDIR=str(root), PATH="/usr/bin:/bin",
                   KK_COMPILE_STATS="30", MESA_SHADER_CACHE_DIR=str(cache),
                   MESA_SHADER_CACHE_DISABLE="true" if disabled else "false")
        if hashlib.sha256(driver.read_bytes()).hexdigest() != digest:
            raise ValueError("Driver changed during the experiment")
        proc = subprocess.run([str(probe), str(driver)], cwd=root, env=env,
                              capture_output=True, timeout=60)
        if proc.returncode:
            raise ValueError(f"{label} compute probe failed with status {proc.returncode}")
        hits = deserialisations(proc.stdout, proc.stderr)
        results[label] = hits
        if hits != expected:
            raise ValueError(f"{label} expected {expected} cached shader(s), observed {hits}")
        if label == "cold" and not any(p.is_file() and p.stat().st_size for p in cache.rglob("*")):
            raise ValueError("No cache data after cold process exit")
    return dict(workload="synthetic_compute", driver_sha256=digest,
                mesa_shader_deserialisations=results, compiled_metal_reuse="unverified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver", type=Path, help="trusted instrumented KosmicKrisp dylib")
    parser.add_argument("headers", type=Path, help="include folder containing vulkan/vulkan.h")
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="protium-g7-") as folder:
            result = run(args.driver.resolve(strict=True), args.headers.resolve(strict=True), Path(folder))
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error) if isinstance(error, ValueError) else "Check the driver, headers and compiler")
