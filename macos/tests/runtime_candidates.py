# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare committed runtime inputs and require a decision per changed component."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
PIN = re.compile(r'^([A-Z0-9_]+)_COMMIT=\$\{\1_COMMIT:-([a-f0-9]{40})\}$', re.M)
REQUIRED = {'dxmt', 'mesa', 'llvm15', 'vkd3d-proton', 'fex', 'vulkan',
            'wine', 'ffmpeg', 'gst-orc', 'gstreamer'}


def inventory(revision):
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=ROOT, text=True).strip()

    sha = git('rev-parse', '--verify', '--end-of-options', revision + '^{commit}')
    components = {}
    for row in git('ls-tree', '-r', sha, '--', 'macos', 'wine', 'ffmpeg',
                   'gst-orc', 'gstreamer').splitlines():
        meta, path = row.split('\t', 1)
        mode, _, blob = meta.split()
        build = re.fullmatch(r'macos/build-([\w-]+)\.sh', path)
        patch = re.fullmatch(r'macos/patches/([^/]+)/([^/]+\.patch)', path)
        if mode == '160000':
            components.setdefault(path, {})['gitlink'] = blob
        elif build:
            pins = PIN.findall(git('show', sha + ':' + path))
            if pins or build[1] in REQUIRED:
                group = components.setdefault(build[1], {})
                group['recipe'] = blob
                if pins:
                    group['pins'] = dict(pins)
        elif patch:
            components.setdefault(patch[1], {}).setdefault('patches', {})[patch[2]] = blob
    for name in REQUIRED:
        group = components.get(name, {})
        if not ('gitlink' in group or group.get('pins')):
            raise ValueError('missing runtime pin for ' + name)
    if set(components['vulkan']['pins']) != {'VULKAN_HEADERS', 'VULKAN_LOADER'}:
        raise ValueError('incomplete Vulkan pins')
    return sha, components


def compare(previous, candidate, review):
    old, before = previous
    new, after = candidate
    if review and (review.get('previous'), review.get('candidate')) != (old, new):
        raise ValueError('review belongs to different revisions')
    decisions = review.get('decisions', {})
    changes = {}
    for name in sorted(before.keys() | after.keys()):
        if before.get(name) == after.get(name):
            continue
        entry = decisions.get(name, {})
        decision = entry.get('decision', 'untested')
        if decision not in ('adopt', 'hold', 'reject', 'untested'):
            raise ValueError('unknown decision for ' + name)
        fields = ('baseline', 'candidate', 'controls', 'rollback')
        if decision == 'adopt' and not all(isinstance(entry.get(f), str)
                                           and entry[f].strip() for f in fields):
            raise ValueError('missing comparative evidence or rollback for ' + name)
        changes[name] = {'previous': before.get(name), 'decision': decision,
                         'review': entry}
    if decisions.keys() - changes.keys():
        raise ValueError('review includes unchanged or unknown components')
    return {'previous': old, 'candidate': new, 'components': after, 'changes': changes,
            'blocked': [n for n, item in changes.items() if item['decision'] != 'adopt']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('previous')
    parser.add_argument('candidate', nargs='?', default='HEAD')
    parser.add_argument('--review', type=Path)
    args = parser.parse_args()
    try:
        review = json.loads(args.review.read_text()) if args.review else {}
        report = compare(inventory(args.previous), inventory(args.candidate), review)
    except (OSError, subprocess.CalledProcessError, ValueError, TypeError, AttributeError) as exc:
        print('Invalid runtime comparison:', exc, file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(bool(report['blocked']))


if __name__ == '__main__':
    sys.exit(main())
