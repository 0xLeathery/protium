# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import importlib.util
import os
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


MAC = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('shader_worker', MAC / 'shader_worker.py')
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
BASE = worker.Context(5283790, '25435900', 'DX12', 'default', 'GPU', '27', 'runtime',
                      'flags', 'fixture')
SAFE = worker.Conditions(False, True, True, True, True)
BATTERY = replace(SAFE, idle=False, plugged_in=False)


class Provider:
    current = BASE
    inputs = [hashlib.sha256(unit).hexdigest() for unit in (b'a', b'b')]

    def __init__(self):
        self.calls = []

    def context(self):
        return self.current

    def units(self):
        return self.inputs

    def prepare(self, unit):
        self.calls.append(unit)
        return bytes.fromhex(unit)

    def verify(self, unit, payload):
        return payload == bytes.fromhex(unit)


class WorkerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'cache'
        self.folder = self.root / str(BASE.app)
        self.provider = Provider()
        self.unit = self.provider.inputs[0]

    def advance(self, status=SAFE, **kwargs):
        return worker.step(self.root, self.provider.current, self.provider, lambda: status, **kwargs)

    def load(self):
        return worker.reopen(self.root, self.provider.current, self.provider, self.unit)

    def test_unverified_installs_never_start_work(self):
        for data in (b'', b'KNPS'):
            retail = self.root.parent / 'Retail'
            retail.mkdir(exist_ok=True)
            (retail / 'PipelineCache.bin').write_bytes(data)
            for action in ('status', 'pause', 'resume', 'manual', 'auto'):
                result = worker.command(BASE.app, retail.parent, action)
                self.assertEqual((result['state'], result['pending']), ('unavailable', 0))
                self.assertEqual('cache files' in result['reason'], bool(data))
                self.assertFalse(self.root.exists())
        self.assertEqual(worker.command(1, '', 'invalid')['state'], 'error')

    def test_one_unit_and_reopen(self):
        self.assertEqual(self.advance()['pending'], 1)
        self.assertEqual(self.load(), bytes.fromhex(self.unit))
        self.assertEqual(self.advance()['state'], 'complete')
        self.assertEqual(self.advance()['completed'], 2)
        self.assertEqual(self.provider.calls, self.provider.inputs)
        self.assertEqual(self.folder.stat().st_mode & 0o077, 0)
        self.assertTrue(all(f.stat().st_mode & 0o077 == 0 for f in self.folder.glob('*.g9')))

    def test_invalidation_and_rollback(self):
        self.advance()
        for field in vars(BASE):
            changed = 17 if field == 'app' else 'changed'
            self.provider.current = replace(BASE, **{field: changed})
            self.assertIsNone(self.load(), field)
        self.provider.current = BASE
        self.assertEqual(self.load(), bytes.fromhex(self.unit))

    def test_invalid_context(self):
        for values in ({'app': 0}, {'app': True}, {'gpu': ''}, {'runtime': None}):
            with self.assertRaises(ValueError):
                replace(BASE, **values)
        self.provider.inputs = ['../../invalid']
        self.assertEqual(self.advance()['state'], 'error')
        self.assertFalse(self.provider.calls)

    def test_update_during_work(self):
        def update(unit):
            self.provider.current = replace(BASE, build='next')
            return bytes.fromhex(unit)
        self.provider.prepare = update
        self.assertEqual(self.advance()['state'], 'error')
        self.assertFalse(list(self.folder.glob('*.g9')))

    def test_pause_and_resume(self):
        for signal in (None, replace(SAFE, playing=True), replace(SAFE, thermal_safe=False),
                       replace(SAFE, memory_safe=False), replace(SAFE, playing=None)):
            self.assertEqual(self.advance(signal, manual=True)['state'], 'paused')
        self.assertFalse(self.provider.calls)
        paused = self.advance(BATTERY)
        self.assertTrue(paused['resume_required'])
        self.assertTrue(paused['manual'])
        self.assertEqual(self.advance(BATTERY, resume=True)['completed'], 1)
        self.assertEqual(self.advance(BATTERY)['state'], 'complete')

    def test_ac_resume_manual_and_auto_idle(self):
        for signal in (BATTERY, replace(SAFE, idle=False), replace(SAFE, plugged_in=False)):
            self.assertEqual(self.advance(signal)['state'], 'paused')
        self.assertEqual(self.advance(BATTERY, manual=True)['pending'], 1)
        self.assertEqual(self.advance(replace(SAFE, playing=True))['state'], 'paused')
        self.assertEqual(self.advance(replace(SAFE, idle=False))['state'], 'complete')

    def test_cancel_between_units(self):
        signals = iter((SAFE, replace(SAFE, cancelled=True)))
        result = worker.step(self.root, BASE, self.provider, lambda: next(signals), manual=True)
        self.assertEqual((result['state'], result['completed']), ('paused', 1))
        self.assertEqual(self.load(), bytes.fromhex(self.unit))
        self.assertEqual(self.advance(BATTERY)['state'], 'paused')

    def test_single_writer(self):
        with worker._writer(self.root):
            self.assertEqual(self.advance()['state'], 'busy')
        self.assertFalse(self.provider.calls)

    def test_corrupt_moved_and_unverified(self):
        self.advance()
        entry, = self.folder.glob('*.g9')
        entry.rename(self.folder / (BASE.key(self.provider.inputs[1]) + '.g9'))
        self.assertIsNone(self.load())
        self.assertEqual(self.advance()['pending'], 1)
        entry.write_bytes(b'broken')
        self.assertIsNone(self.load())
        self.assertEqual(self.advance()['pending'], 1)
        self.provider.verify = lambda unit, data: False
        self.assertIsNone(self.load())
        self.assertEqual(self.advance()['state'], 'error')

    def test_failed_write_and_interruption(self):
        with patch.object(os, 'replace', side_effect=OSError()):
            self.assertEqual(self.advance()['state'], 'error')
        self.assertFalse(list(self.folder.iterdir()))
        leftover = self.folder / '.g9-12345678'
        leftover.write_bytes(b'partial')
        self.assertEqual(self.advance()['pending'], 1)
        self.assertFalse(leftover.exists())

    def test_storage_and_eviction(self):
        with patch.object(worker.shutil, 'disk_usage', return_value=SimpleNamespace(free=1)):
            self.assertEqual(self.advance()['state'], 'error')
        self.assertFalse(self.provider.calls)
        self.assertEqual(self.advance(budget=64)['state'], 'pending')
        self.assertEqual(self.advance(budget=64)['state'], 'error')
        self.assertIsNotNone(self.load())
        save = self.folder / 'player.sav'
        save.write_bytes(b'keep')
        self.provider.current = replace(BASE, build='new')
        self.assertEqual(self.advance(budget=64)['state'], 'pending')
        self.assertEqual(save.read_bytes(), b'keep')
        self.assertEqual(len(list(self.folder.glob('*.g9'))), 1)
        self.provider.current = BASE
        self.assertIsNone(self.load())

    def test_linked_folder(self):
        self.root.mkdir(mode=0o700)
        self.folder.symlink_to(self.root.parent)
        self.assertEqual(self.advance()['state'], 'error')
        self.assertIsNone(self.load())

    def test_provider_failure_and_idle_dispatch(self):
        self.assertNotIn(BASE.app, worker.SUPPORTED_APPS)
        with patch.object(self.provider, 'prepare', side_effect=subprocess.TimeoutExpired('compile', 1)):
            self.assertEqual(self.advance()['state'], 'error')
        self.assertIsNone(self.load())
        self.provider.inputs = []
        self.assertEqual(self.advance()['state'], 'unavailable')

    def test_provider_index(self):
        target = self.root.parent / 'shader-apps.txt'
        worker._package_index(target, (123, 5, 123))
        self.assertEqual(target.read_text(), '5\n123\n')
        with self.assertRaises(ValueError):
            worker._package_index(target, (0,))
        worker._package_index(target, ())
        self.assertFalse(target.exists())

    def test_release_and_beta_copy(self):
        bundle = self.root.parent / 'Contents'
        target = bundle / 'Resources' / 'steamplay'
        target.mkdir(parents=True)
        font = self.root.parent / 'fixture-font'
        font.write_bytes(b'fixture')
        subprocess.run(['bash', '-ec', '''
            log() { :; }
            C=$1 SCRIPT_DIR=$2 VERSION=test CHANGELOG=$2/../CHANGELOG.md
            source "$SCRIPT_DIR/release-package.sh"
            copy_steamplay "$3"
        ''', 'copy', str(bundle), str(MAC), str(font)], check=True)
        self.assertFalse((target / 'shader-apps.txt').exists())
        self.assertEqual((target / 'shader_worker.py').read_bytes(), (MAC / 'shader_worker.py').read_bytes())
