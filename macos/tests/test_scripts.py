"""Exercise the macOS shell tools with local fixtures. No games, remote calls or signing.

SPDX-License-Identifier: GPL-3.0-or-later
"""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


HERE = Path(__file__).resolve().parent


def executable(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


class BetaBuild(unittest.TestCase):
    def refused(self, version, *args, **extra):
        with tempfile.TemporaryDirectory() as root:
            result = subprocess.run(["/bin/bash", str(HERE.parent / "make-beta.sh"), *args],
                                    env=dict(HOME=root, RUNNER_TEMP=root, PATH="/usr/bin:/bin",
                                             VERSION=version, **extra), capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((Path(root) / "release").exists())
            self.assertFalse((Path(root) / "local-test").exists())
            return result.stderr

    def test_only_reviewed_beta_series_and_numbers(self):
        for version in ("0.7.3-beta.1", "0.7.5", "0.7.5-beta.0", "0.7.5-beta.01", "0.7.5-beta.256"):
            with self.subTest(version=version):
                self.assertIn("expected 0.7.5-beta.N", self.refused(version, "--prepare"))
        for number in (1, 255):
            self.assertIn("MACOS_CERTIFICATE_P12_BASE64", self.refused("0.7.5-beta.%d" % number))

    def test_local_app_cannot_replace_a_release_job(self):
        self.assertIn("local app preparation", self.refused("0.7.5-beta.1", "--prepare", GITHUB_ACTIONS="true"))
        self.assertIn("usage:", self.refused("0.7.5-beta.1", "--prepare", "--publish"))


class ReleaseNotes(unittest.TestCase):
    """A tiny tagged checkout, an offline replacement for gh and a fake disk image."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = dict(PATH=str(self.root) + ":/usr/bin:/bin", HOME=str(self.root),
                        GIT_CONFIG_NOSYSTEM="1", VERSION="0.7.3", RELEASE_DIR=str(self.root))
        for script in ("release-notes.sh", "publish-release.sh"):
            (self.root / "macos").mkdir(exist_ok=True)
            shutil.copy(HERE.parent / script, self.root / "macos")
        self.dmg = self.root / "Protium-0.7.3.dmg"
        self.notes = self.root / "Protium-0.7.3.notes.md"
        self.dmg.write_bytes(b"test image")
        (self.root / "CHANGELOG.md").write_text("## [0.7.3] - 2026-12-17\n\nThis release\n\n## [0.7.2]\nOld release\n")
        executable(self.root / "gh", 'test "$1" = pr && cat "$HOME/prs"')
        executable(self.root / "xcrun", "exit 1")  # publishing must stop before reaching any network command
        (self.root / "prs").write_text("")
        self.git("init", "-q")
        self.git("commit", "--allow-empty", "-qm", "previous")
        self.previous = self.git("rev-parse", "HEAD")
        self.git("commit", "--allow-empty", "-qm", "current")
        self.head = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "user.email=test@example.invalid", "-c", "user.name=Test", *args],
                                       env=self.env, cwd=self.root, text=True).strip()

    def script(self, name, *args):
        return subprocess.run(["/bin/bash", str(self.root / "macos" / name), *args], env=self.env,
                              cwd=self.root, stdin=subprocess.DEVNULL, capture_output=True, text=True)

    def test_missing_tag_or_changelog_leaves_no_partial_output(self):
        for version, expected in (("0.7.3", "no earlier v* tag"), ("0.7.4", "no changes")):
            result = self.script("release-notes.sh", version, str(self.dmg))
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertIn(expected, result.stderr)

    def test_failed_pr_lookup_preserves_existing_file(self):
        self.git("tag", "v0.7.2", self.previous)
        self.notes.write_text("earlier notes")
        executable(self.root / "gh", "exit 1")
        self.assertNotEqual(self.script("release-notes.sh", "0.7.3", "--check").returncode, 0)
        result = self.script("release-notes.sh", "0.7.3", str(self.dmg), str(self.notes))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("could not list", result.stderr)
        self.assertEqual(self.notes.read_text(), "earlier notes")
        self.assertEqual(result.stdout, "")

    def test_only_this_releases_prs_and_matching_notes_can_reach_notarization_check(self):
        self.git("tag", "v0.7.2", self.previous)
        self.git("tag", "v0.7.3", self.head)
        (self.root / "prs").write_text("%s\t2\tuser\tNew PR\n%s\t1\tuser\tEarlier PR\n" % (self.head, self.previous))
        result = self.script("release-notes.sh", "0.7.3", str(self.dmg), str(self.notes))
        self.assertEqual(result.returncode, 0, result.stderr)
        notes = self.notes.read_text()
        self.assertIn("This release\n\n## Pull requests", notes)
        self.assertIn("- #2 New PR, by @user", notes)
        self.assertNotIn("Earlier PR", notes)
        self.assertNotIn("Old release", notes)
        self.assertLess(notes.index("Sign in to Steam for Mac"), notes.index("Set up Steam"))
        self.assertIn("```sh\nshasum -a 256 %s\n```" % self.dmg.name, notes)
        self.assertIn("```text\n%s\n```" % hashlib.sha256(self.dmg.read_bytes()).hexdigest(), notes)
        self.assertIn("not notarized", self.script("publish-release.sh").stderr)
        self.notes.write_text(notes.split("## Source")[0])
        self.assertIn("incomplete", self.script("publish-release.sh").stderr)
        self.notes.write_text(notes)
        self.dmg.write_bytes(b"changed")
        self.assertIn("SHA-256", self.script("publish-release.sh").stderr)

    def test_beta_is_a_prerelease_and_does_not_become_the_previous_stable(self):
        self.git("tag", "v0.7.2", self.previous)
        self.git("tag", "v0.7.3-beta.1", self.head)
        (self.root / "prs").write_text("%s\t2\tuser\tNew PR\n" % self.head)
        stable = self.script("release-notes.sh", "0.7.3", str(self.dmg))
        self.assertIn("Merged since v0.7.2", stable.stdout)
        version = "0.7.3-beta.2"
        self.env.update(VERSION=version, REMOTE="origin")
        self.git("remote", "add", "origin", str(self.root))
        dmg = self.root / ("Protium-%s.dmg" % version)
        notes = self.root / ("Protium-%s.notes.md" % version)
        self.dmg.rename(dmg)
        (self.root / "CHANGELOG.md").write_text("## [%s]\n\nBeta changes\n" % version)
        result = self.script("release-notes.sh", version, str(dmg), str(notes))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Include beta updates", notes.read_text())
        executable(self.root / "xcrun", "exit 0")
        executable(self.root / "spctl", "exit 0")
        executable(self.root / "gh", """
case "$*" in
    "release view "*--json*) exit 0 ;;
    "release view "*) exit 1 ;;
    "release create "*) echo "$@" > "$HOME/created" ;;
    *) exit 2 ;;
esac""")
        result = self.script("publish-release.sh", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        created = (self.root / "created").read_text()
        self.assertIn("release create v" + version, created)
        self.assertIn("--prerelease --latest=false", created)

    def test_invalid_beta_numbers_are_refused_before_publishing(self):
        for version in ("0.7.3-beta.0", "0.7.3-beta.256", "0.7.3-rc.1", "0.7.3-beta.01"):
            self.env["VERSION"] = version
            self.assertIn("invalid release version", self.script("publish-release.sh").stderr)
            self.assertIn("invalid release version", self.script("release-notes.sh", version, "--check").stderr)

    def test_no_merged_prs_is_a_valid_release(self):
        self.git("tag", "v0.7.2", self.previous)
        check = self.script("release-notes.sh", "0.7.3", "--check")
        self.assertEqual((check.returncode, check.stdout), (0, ""), check.stderr)
        result = self.script("release-notes.sh", "0.7.3", str(self.dmg))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("## Pull requests", result.stdout)
        self.assertIn("This release\n\n## Requirements", result.stdout)


class Direct3D9Overlay(unittest.TestCase):
    """Stand-ins produce the Metal and Wine messages that check-overlay.sh judges."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.env = dict(HOME=str(root), EVIDENCE_DIR=str(root / "test results"), PREFIX=str(root),
                        TOOLCHAIN_DIR=str(root), WINE=str(root / "wine"), PATH="/usr/bin:/bin")
        library = root / "Library/Application Support/Steam/Steam.AppBundle/Steam/Contents/MacOS/gameoverlayrenderer.dylib"
        library.parent.mkdir(parents=True)
        library.touch()
        executable(root / "test results/overlay_probe", """
case "$*" in
    late) ;;
    "picture=with spaces") [ "$#" = 1 ] || exit 1 ;;
    *) exit 1 ;;
esac
echo "overlay probe: all facts hold" """)
        executable(root / "bin/x86_64-w64-mingw32-clang", "exit 0")
        executable(root / "wine", r"""
test -f "$WINE_STEAM_OVERLAY" || exit 1
case "$MTLD3D_CONFIG" in
    color.space=passthrough) exit 1 ;;
    color.space=accurate) ;;
    *) exit 2 ;;
esac
echo "Overlay: (d3d9_window_test.exe, pid 42): Valve's library loaded in 50 ms, ${HOOKS:-3} of 3 hooks" >&2
printf 'd3d9 window: mtld3d %s, device 0, 640x360, presented %s/120\r\n' "${RENDERER:-1}" "${FRAMES:-120}"
exit "${STATUS:-0}" """)

    def probe(self, **changes):
        return subprocess.run(["/bin/bash", str(HERE / "check-overlay.sh"), "d3d9", "picture=with spaces"],
                              env=dict(self.env, **changes), capture_output=True, text=True)

    def test_only_the_named_colour_space_has_to_pass(self):
        result = self.probe()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PASS Direct3D 9 accurate", result.stdout)
        self.assertIn("note Direct3D 9 passthrough", result.stdout)

    def test_frames_alone_do_not_prove_the_overlay_worked(self):
        for change in ({"STATUS": "1"}, {"RENDERER": "0"}, {"HOOKS": "2"}, {"FRAMES": "119"}):
            result = self.probe(**change)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("FAIL Direct3D 9 accurate", result.stdout)

    def test_no_runtime_is_a_skip(self):
        result = self.probe(WINE="/missing-wine")
        self.assertEqual(result.returncode, 3, result.stdout)
        self.assertIn("overlay probe SKIP", result.stdout)
        self.assertNotIn("overlay probe PASS", result.stdout)
