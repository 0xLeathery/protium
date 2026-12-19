#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Standalone local worker and cross-process native Metal replay test."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import shader_worker as worker


class MetalFixture:
    def __init__(self, directory):
        self.exe = directory / 'replay'
        source = HERE / 'shader-replay.m'
        subprocess.run(['xcrun', 'clang', '-O2', '-fobjc-arc', '-Wall', '-Werror',
                        '-framework', 'Foundation', '-framework', 'Metal',
                        str(source), '-o', str(self.exe)], check=True)
        self.unit = hashlib.sha256(source.read_bytes()).hexdigest()
        self.builds = 0

    def context(self):
        gpu = subprocess.check_output([self.exe, 'device'], text=True).strip()
        os_build = subprocess.check_output(['sw_vers', '-buildVersion'], text=True).strip()
        return worker.Context(1, 'fixture-v1', 'compute', '1024x1', gpu, os_build,
                              self.unit, 'default', 'native-test')

    def units(self):
        return [self.unit]

    def prepare(self, unit):
        if unit != self.unit:
            raise ValueError('unrecognised unit')
        self.builds += 1
        with tempfile.TemporaryDirectory(dir=self.exe.parent) as directory:
            archive = Path(directory) / 'output'
            subprocess.run([self.exe, 'build', archive], check=True)
            return archive.read_bytes()

    def verify(self, unit, data):
        with tempfile.TemporaryDirectory(dir=self.exe.parent) as directory:
            archive = Path(directory) / 'input'
            archive.write_bytes(data)
            subprocess.run([self.exe, 'verify', archive], check=True)
        return unit == self.unit


def main():
    with tempfile.TemporaryDirectory() as directory:
        fixture = MetalFixture(Path(directory))
        root = Path(directory) / 'cache'
        context = fixture.context()
        safe = worker.Conditions(False, True, True, True, True)
        for _ in range(2):
            result = worker.step(root, context, fixture, lambda: safe)
            if result['state'] != 'complete' or fixture.builds != 1:
                raise RuntimeError(result)
        if not worker.reopen(root, context, fixture, fixture.unit):
            raise RuntimeError('separate Metal process could not replay the entry')
        print('PASS single build, separate process, required archive hit, 1024 correct words')


if __name__ == '__main__':
    main()
