"""Check candidate patches against immutable Mac pins in disposable source trees."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

MACOS = Path(__file__).resolve().parents[1]
CANDIDATES = {
    "mesa": ("eb7437e47462ec9133ea29ac424b298a536d066f", "ec4684d47860553b33891d8fe37675d36ad808d1"),
    "dxmt": ("d9437dd7ca971b2bfbe977718502a0a792315bcf", "8215cdb4d075ef992164283e09dd12546d403d02"),
}


def check_cache(git, patches, candidates):
    # Restore only the temporary index before each independent experiment.
    base = subprocess.check_output(git + ["write-tree"], text=True).strip()
    series = sorted(p for p in patches.glob("*.patch") if p.name[:4] in ("0009", "0010", "0011"))
    if [p.name[:4] for p in series] != ["0009", "0010", "0011"]:
        raise ValueError("Expected the three experimental Mesa patches in a separate directory")
    for candidate in [None] + candidates:
        subprocess.run(git + ["read-tree", base], check=True)
        order = ([candidate] if candidate else []) + series
        for patch in order:
            subprocess.run(git + ["apply", "--cached", patch], check=True)
        print("cache series applies after", candidate.stem[:10] if candidate else "local series")


def check(project, repo, folder, tree, cache):
    script = (MACOS / f"build-{project}.sh").read_text()
    match = re.search(r"^" + project.upper() + r"_COMMIT=.*:-([a-f0-9]{40})}", script, re.M)
    if not match:
        raise ValueError(f"Missing {project} pin")
    pin = match[1]
    local = sorted((MACOS / "patches" / project).glob("*.patch"))
    if not local:
        raise ValueError("Missing local series")
    candidates = []
    for sha in CANDIDATES[project]:
        patch = folder / (sha + ".patch")
        if not patch.read_bytes().startswith(f"From {sha} ".encode()):
            raise ValueError(f"Unexpected candidate header for {sha}")
        candidates.append(patch)
    # A private index and object store let us apply the local patch series
    # without touching the source checkout, including any uncommitted work.
    subprocess.run(["git", "init", "-q", tree], check=True)
    objects = subprocess.check_output(
        ["git", "-C", repo, "rev-parse", "--git-path", "objects"], text=True).strip()
    (tree / ".git/objects/info/alternates").write_text(str((repo / objects).resolve()) + "\n")
    git = ["git", "-C", tree]
    subprocess.run(git + ["read-tree", pin], check=True)
    print(project, pin, flush=True)
    for label, series in (("pin", []), ("local", local)):
        for patch in series:
            subprocess.run(git + ["apply", "--cached", patch], check=True)
        for patch in candidates:
            run = subprocess.run(git + ["apply", "--cached", "--check", patch],
                                 capture_output=True, text=True)
            if run.returncode and not any(message in run.stderr for message in
                                          ("patch does not apply", "does not exist in index",
                                           "already exists in index")):
                raise RuntimeError(run.stderr)
            print(label, patch.stem[:10], "requires review" if run.returncode else "applies")
            if run.returncode:
                print(run.stderr.strip())

    if project == "mesa" and cache:
        check_cache(git, cache.resolve(), candidates)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path, help="parent of mesa-src and dxmt-src")
    parser.add_argument("candidates", type=Path, help="directory containing <full SHA>.patch files")
    parser.add_argument("--cache", type=Path, help="separate experimental Mesa patch directory")
    args = parser.parse_args()
    if any(os.getenv(name) for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                                        "GIT_OBJECT_DIRECTORY", "GIT_COMMON_DIR")):
        parser.error("Run outside Git hooks with the default Git paths")
    with tempfile.TemporaryDirectory() as tmp:
        for project in CANDIDATES:
            check(project, args.sources / (project + "-src"), args.candidates.resolve(), Path(tmp) / project, args.cache)


if __name__ == "__main__":
    main()
