"""Exercise the signed 0.7.3 updater on disposable copies without opening either app.

python3 -IB macos/tests/check-beta-update.py --base-dmg PATH --version 0.7.5-beta.3 --preflight
For the release check replace --preflight with --release-dir DIR --commit FULL_SHA.
The release listing and download are local. Only the successful startup receipt is simulated.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time


BASE = "0.7.3"
BASE_SHA256 = "6a42f53a650cf6d134f720bfe69e103123a6b8abc26c970532da131e45b7f7b0"
RELEASES = "https://github.com/0xLeathery/protium/releases"
RESOURCES = Path("Contents/Resources/steamplay")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def manifest(app):
    files = {}
    for path in app.rglob("*"):
        if path.is_symlink():
            value = os.readlink(path)
        elif path.is_file():
            value = digest(path)
        else:
            require(path.is_dir(), f"Unexpected file type at {path}")
            value = None
        files[path.relative_to(app)] = (path.lstat().st_mode, value)
    return files


def verify_app(app, version):
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app], check=True)
    subprocess.run(["/usr/sbin/spctl", "--assess", "--type", "execute", app], check=True)
    require((app / RESOURCES / "VERSION").read_text().strip() == version, f"Expected {version}")


def release(version):
    return {"tag_name": "v" + version, "prerelease": "-beta." in version,
            "html_url": f"{RELEASES}/tag/v{version}",
            "assets": [{"browser_download_url": f"{RELEASES}/download/v{version}/Protium-{version}.dmg"}]}


def check_notes(image, commit):
    notes = image.with_suffix(".notes.md").read_text()
    checksum = digest(image)
    require(f"shasum -a 256 {image.name}" in notes.splitlines() and checksum in notes.splitlines(),
            "Release notes do not match the DMG and its SHA-256")
    revision = re.search(r"This release is built from `([0-9a-f]{8,40})` of this repository", notes)
    require(revision and commit.startswith(revision[1]), "Wrong source commit in release notes")
    subprocess.run(["/usr/bin/xcrun", "stapler", "validate", image], check=True)
    subprocess.run(["/usr/sbin/spctl", "-a", "-t", "open", "--context", "context:primary-signature", image], check=True)
    print(f"PASS  {image.name} {checksum} and notes for {commit}")
    return checksum


def wait_for(condition, message):
    deadline = time.monotonic() + 60
    while not condition():
        require(time.monotonic() < deadline, message)
        time.sleep(0.25)


def exercise(root, args, image, checksum, rollback):
    apps = root / "Applications"
    apps.mkdir()
    app = apps / "Protium.app"
    old = apps / ".Protium-old.app"
    state, cache, feed = root / "state", root / "cache", root / "releases.json"
    pending = state / "update-pending.json"
    version = args.version
    beta = release(version)
    feed.write_text(json.dumps([beta, release(BASE)]))
    # Use a fresh absolute path. The stock timeout helper looks for a process
    # under that app path. No GUI, game, Steam, or login service is started.
    env = dict(PATH="/usr/bin:/bin:/usr/sbin:/sbin", HOME=str(root), CFFIXED_USER_HOME=str(root),
               TMPDIR=str(root), STEAM_ROOT=str(root / "Steam"), STEAMPLAY_HOME=str(state),
               STEAMPLAY_TOOLS_DIR=str(root / "tools"), STEAMPLAY_FAKE_STEAM="1",
               PROTIUM_RELEASES_API=str(feed), PROTIUM_UPDATE_IMAGE=str(image),
               PROTIUM_UPDATE_CACHE=str(cache), PROTIUM_UPDATE_NO_OPEN="1")

    def updater(*options, refusal=None):
        command = [app / "Contents/SharedSupport/python/bin/python3", "-IB", app / RESOURCES / "steamplay", *options]
        result = subprocess.run(command, env=env, cwd=root, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=180)
        require(result.returncode == (1 if refusal else 0) and
                (not refusal or "refused: " + refusal in result.stdout),
                f"{' '.join(options)} gave {result.returncode}: {result.stdout.strip()}")
        return result.stdout.splitlines()

    def offer(enabled):
        lines = updater("version", "--check", "--now")
        expected = version if enabled else BASE
        require(("beta on" if enabled else "beta off") in lines and
                ("newer yes" if enabled else "newer no") in lines and
                f"latest {expected} {RELEASES}/tag/v{expected}" in lines and
                [line[9:] for line in lines if line.startswith("download ")] ==
                ([beta["assets"][0]["browser_download_url"]] if enabled else []),
                f"Unexpected update offer: {lines}")

    mount = root / "base"
    mount.mkdir()
    subprocess.run(["/usr/bin/hdiutil", "attach", "-quiet", "-readonly", "-nobrowse", "-noautoopen",
                    "-mountpoint", mount, args.base_dmg], check=True)
    try:
        subprocess.run(["/usr/bin/ditto", mount / "Protium.app", app], check=True)
    finally:
        subprocess.run(["/usr/bin/hdiutil", "detach", "-quiet", mount], check=True)
    verify_app(app, BASE)
    before = manifest(app)
    if not rollback:
        offer(False)
        updater("updates", "beta", "on")
        offer(True)
        updater("updates", "beta", "off")
        offer(False)
        updater("update", "--fetch", version, refusal="there is no newer version")
        updater("update", "--install", str(image), version, refusal="beta updates are turned off")
        print("PASS  Local feed hides the beta by default and after opt-out, offers it on opt-in")
    updater("updates", "beta", "on")
    if args.preflight:
        updater("update", "--fetch", version, refusal=f"it is version {BASE}, not the {version}")
        require(not pending.exists() and not (cache / f"Protium-{version}.dmg").exists()
                and manifest(app) == before, "Refused image changed the installation or left an update pending")
        verify_app(app, BASE)
        print("PASS  The signed 0.7.3 updater refused a stable DMG offered as a beta")
        print("BLOCKED  Actual swap and automatic rollback require the notarised beta DMG and notes")
        return

    updater("update", "--fetch", version)
    downloaded = cache / image.name
    require(digest(downloaded) == checksum, "Downloaded DMG differs from the verified image")
    updater("update", "--install", str(downloaded), version)
    wait_for(lambda: old.is_dir() and (app / RESOURCES / "VERSION").is_file(), "No app swap")
    require((app / RESOURCES / "VERSION").read_text().strip() == version, "Wrong beta after swap")
    source = (app / "Contents/SharedSupport/licenses/SOURCE.txt").read_text().partition("\n")[0]
    require(source.endswith("/commit/" + args.commit), "Installed source differs from the reviewed commit")
    receipt = json.loads(pending.read_text())
    require(receipt == {"old": BASE, "new": version}, "Wrong pending update")
    if rollback:
        # Withhold startup confirmation and let the unmodified updater restore the app.
        wait_for(lambda: not old.exists() and pending.is_file() and '"failed"' in pending.read_text(),
                 "No failed-start rollback")
        verify_app(app, BASE)
        require(manifest(app) == before, "Rollback changed the original app")
        print(f"PASS  Automatic rollback restored all {len(before)} paths, modes, file contents and links")
    else:
        receipt["started"] = version
        staged = state / "started.tmp"
        staged.write_text(json.dumps(receipt))
        staged.replace(pending)
        wait_for(lambda: not old.exists(), "Old app remains after simulated startup")
        verify_app(app, version)
        subprocess.run(["/usr/bin/xcrun", "stapler", "validate", app], check=True)
        for name in ("runtime", "python"):
            folder = Path("Contents/SharedSupport") / name
            baseline = {p.relative_to(folder): data for p, data in before.items() if folder in p.parents}
            require(baseline and manifest(app / folder) == baseline, f"Changed {name} in the installed beta")
            print(f"PASS  {len(baseline)} {name} paths match signed 0.7.3")
        print("PASS  Installed the verified beta on a private copy with a simulated startup receipt")
    require(list(apps.iterdir()) == [app] and not downloaded.exists(), "Updater left temporary files")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dmg", type=Path, required=True)
    parser.add_argument("--version", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--release-dir", type=Path)
    parser.add_argument("--commit")
    args = parser.parse_args()
    number = re.fullmatch(r"0\.7\.5-beta\.([1-9][0-9]{0,2})", args.version)
    if not number or int(number[1]) > 255:
        parser.error("Expected 0.7.5-beta.N with N from 1 to 255")
    if args.preflight and args.commit or not args.preflight and not re.fullmatch("[0-9a-f]{40}", args.commit or ""):
        parser.error("Use --commit FULL_SHA only with --release-dir, where it is required")
    args.base_dmg = args.base_dmg.resolve(strict=True)
    require(digest(args.base_dmg) == BASE_SHA256, "Expected the signed public 0.7.3 disk image")
    image, checksum = args.base_dmg, None
    if args.release_dir:
        image = args.release_dir.resolve(strict=True) / f"Protium-{args.version}.dmg"
        checksum = check_notes(image, args.commit)
    for rollback in ([False] if args.preflight else [False, True]):
        with tempfile.TemporaryDirectory(prefix="protium-beta-", dir="/private/tmp") as scratch:
            exercise(Path(scratch), args, image, checksum, rollback)
    print("UNTESTED  Public feed, GUI relaunch, Steam, running helper, games and player settings")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        raise SystemExit(f"FAIL  {error}")
