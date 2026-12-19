"""Prepare Wine source edits before rsync and source generation.

Recreate touched files from the origin on every build. Exclude them from
both rsync passes so they never become persistent generated files. Restore
retired edits with a fresh mtime so make cannot reuse patched objects.
"""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def prepare(origin, mirror, patches, manifest):
    files = sorted(patches.glob("*.patch"))
    previous = set(manifest.read_text().splitlines()) if manifest.exists() else set()
    current = set()
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)
        # TMPDIR can be inside a checkout. Keep git apply rooted at the stage.
        if files:
            subprocess.run(["git", "init", "-q"], cwd=stage, check=True)
        for patch in files:
            stats = subprocess.check_output(
                ["git", "apply", "--numstat", "-z", str(patch)], cwd=stage
            )
            if not stats:
                raise ValueError(f"No source edits in {patch}")
            for record in stats.decode().rstrip("\0").split("\0"):
                name = record.split("\t", 2)[2]
                current.add("/" + name)

        # Limit overlays to ordinary source edits with literal rsync paths.
        for key in sorted(previous | current):
            name = key[1:]
            if not re.fullmatch(r"/[a-zA-Z0-9._/-]+", key) or any(
                part in ("", ".", "..", ".git") for part in name.split("/")
            ):
                raise ValueError(f"Unsupported Wine patch path {key!r}")
            src = origin / name
            if key not in current and not src.exists():
                continue  # rsync --delete will remove the retired file
            if not src.is_file() or src.is_symlink() or origin.resolve() not in src.resolve().parents:
                raise ValueError(f"Expected existing Wine source file {src}")
            (stage / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, stage / name)

        for patch in files:
            print(f":: applying {patch.name}", flush=True)
            subprocess.run(["git", "apply", str(patch)], cwd=stage, check=True)

        # Check the entire series before touching the working mirror.
        for key in sorted(current):
            if not (stage / key[1:]).is_file():
                raise ValueError(f"Wine patches must edit existing files ({key})")
        for key in sorted(previous | current):
            src, dst = stage / key[1:], mirror / key[1:]
            if not src.exists():
                continue
            if dst.is_symlink() or mirror.resolve() not in dst.resolve().parents:
                raise ValueError(f"Unsafe Wine mirror path {dst}")
            if not dst.exists() or src.read_bytes() != dst.read_bytes():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(src, dst)
        manifest.write_text("".join(key + "\n" for key in sorted(current)))


if __name__ == "__main__":
    origin, mirror, patches, manifest = map(Path, sys.argv[1:])
    if manifest.is_symlink() or origin.resolve() == mirror.resolve():
        raise ValueError("Wine requires a separate build mirror")
    prepare(origin.resolve(), mirror.resolve(), patches.resolve(), manifest)
