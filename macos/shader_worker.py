# SPDX-License-Identifier: GPL-3.0-or-later
"""G9 private preparation. No title has an approved replay provider yet.

The launcher can query command() without creating a cache or invoking a
compiler. Trusted providers call step() in a separate utility process. Each
step admits at most one bounded unit. Unknown inputs always allow normal play.
"""
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path


# Enables the launcher to bypass dispatch until real providers are reviewed.
SUPPORTED_APPS = ()


def _status(state, reason, pending=0, completed=0, resume_required=False):
    return dict(state=state, reason=reason, pending=pending, completed=completed,
                resume_required=resume_required, manual=False)


def inventory(app, install):
    """Recognise known files without loading untrusted game data as GPU code."""
    if app == 5283790 and install:
        try:
            retail = Path(install) / 'Retail'
            for name in ('PipelineCache.bin', 'vkd3d-proton.cache'):
                try:
                    info = (retail / name).lstat()
                except FileNotFoundError:
                    continue
                if stat.S_ISREG(info.st_mode) and info.st_size:
                    return _status('unavailable', 'The available cache files do not describe '
                                   'verified Metal pipelines. You can still play.')
        except (OSError, TypeError, ValueError):
            pass
    return _status('unavailable', 'No verified shader inputs are available. You can still play.')


def command(app, install, action):
    # A cache name is not a provider. Never import or execute game-supplied
    # helpers. New providers need a trusted context and live safety signals.
    if action not in ('status', 'auto', 'manual', 'resume', 'pause'):
        return _status('error', 'Unknown preparation request. You can still play.')
    return inventory(app, install)


@dataclass(frozen=True)
class Context:
    app: int
    build: str
    graphics: str
    settings: str
    gpu: str
    os_build: str
    runtime: str
    compiler: str
    provider: str

    def __post_init__(self):
        if type(self.app) is not int or not 0 < self.app < 2**32:
            raise ValueError('Invalid app')
        if any(not isinstance(value, str) or not value.strip()
               for key, value in asdict(self).items() if key != 'app'):
            raise ValueError('Incomplete compatibility information')

    def key(self, identity):
        # Identity includes stage, source, entry point and exact pipeline
        # state. The provider supplies a stable digest of those inputs.
        if not isinstance(identity, str) or not re.fullmatch('[0-9a-f]{64}', identity):
            raise ValueError('Invalid input identity')
        raw = json.dumps([1, asdict(self), identity], sort_keys=True).encode()
        return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class Conditions:
    playing: bool
    memory_safe: bool
    thermal_safe: bool
    plugged_in: bool
    idle: bool
    cancelled: bool = False


# This directory is exclusively for Protium replay. Do not use a game's
# install, save, Steam or driver cache directory as its root.
BUDGET = 256 * 1024**2
RESERVE = 512 * 1024**2
MAX_ENTRY = 32 * 1024**2
ENTRY = re.compile(r'[a-f0-9]{64}\.g9')
TEMP = re.compile(r'\.g9-[a-z0-9_]{8}')


def _private(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('Unsafe cache directory')


@contextmanager
def _writer(root):
    # One utility job globally, including across simultaneous app/Steam requests.
    _private(root)
    with os.fdopen(os.open(root / '.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW |
                           os.O_NONBLOCK, 0o600), 'r+b') as lock:
        if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
            raise ValueError('Unsafe lock')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.g9-', delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def _read(path):
    """Bind bytes to the context & unit key, including after an interrupted update."""
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or not 32 < info.st_size <= MAX_ENTRY + 32:
                return None
            digest, payload = f.read(32), f.read(MAX_ENTRY + 1)
            if len(payload) == info.st_size - 32 and digest == _checksum(path, payload):
                return payload
    except OSError:
        pass
    return None


def _checksum(path, payload):
    h = hashlib.sha256(path.stem.encode())
    h.update(payload)
    return h.digest()


def _make_room(folder, protected, needed, budget):
    # Per-game quota includes older builds. Never evict units still needed
    # by this job, or any file outside the dedicated entry namespace.
    old, used = [], 0
    for path in folder.iterdir():
        if not ENTRY.fullmatch(path.name):
            continue
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('Unexpected cache entry')
        used += info.st_size
        if path not in protected:
            old.append((info.st_mtime_ns, path, info.st_size))
    if needed > budget or shutil.disk_usage(folder).free < needed + RESERVE:
        raise OSError('Insufficient storage')
    if used + needed - sum(item[2] for item in old) > budget:
        raise OSError('Job exceeds quota')
    for _, path, size in sorted(old):
        if used + needed <= budget:
            break
        path.unlink()
        used -= size


def _safety(folder, context, conditions, manual, resume, pending, done):
    signal = conditions()
    marker = folder / '.manual-paused'
    reason = None
    if not isinstance(signal, Conditions) or any(type(x) is not bool for x in asdict(signal).values()):
        reason = 'Waiting for Mac status.'
    elif signal.cancelled:
        (folder / '.manual-job').unlink(missing_ok=True)
        marker.unlink(missing_ok=True)
        return _status('paused', 'Preparation cancelled.', pending, done)
    elif signal.playing:
        reason = 'Waiting for gameplay to end.'
    elif not signal.memory_safe or not signal.thermal_safe:
        reason = 'Waiting for safe memory and temperature.'
    elif not manual and not (signal.idle and signal.plugged_in):
        reason = 'Waiting for idle time on external power.'
    if reason:
        if manual and not marker.exists():
            _atomic(marker, context.key('0' * 64).encode())
        return _status('paused', reason, pending, done)
    if manual:
        if marker.exists() and not signal.plugged_in and not resume:
            return _status('paused', 'Resume to continue on battery.', pending, done, True)
        marker.unlink(missing_ok=True)
    return None


def step(root, context, provider, conditions, manual=False, resume=False, budget=BUDGET):
    """Run one trusted unit. The scheduler rechecks user preferences between calls.

    provider.context() returns live Context. units() returns a bounded list of
    identities. prepare(identity) returns bytes, verify(identity, bytes) must
    validate semantics, including actual reopen and known output where relevant.
    """
    try:
        if not isinstance(context, Context) or provider.context() != context:
            return _status('unavailable', 'Game or runtime changed. You can still play.')
        root = Path(root)
        with _writer(root):
            folder = root / str(context.app)
            _private(folder)
            for path in folder.iterdir():
                if TEMP.fullmatch(path.name):
                    path.unlink()
            units = provider.units()
            if not units:
                return _status('unavailable', 'No verified work. You can still play.')
            entries = {folder / (context.key(unit) + '.g9'): unit for unit in units}
            missing = []
            for path, unit in entries.items():
                payload = _read(path)
                if payload is None:
                    missing.append((path, unit))
            mode = folder / '.manual-job'
            paused_marker = folder / '.manual-paused'
            mode_key = context.key('0' * 64).encode()
            if mode.exists():
                if (not stat.S_ISREG(mode.lstat().st_mode) or mode.lstat().st_size != 64
                        or mode.read_bytes() != mode_key):
                    mode.unlink()
                    paused_marker.unlink(missing_ok=True)
                else:
                    manual = True
            done = len(entries) - len(missing)
            if not missing:
                mode.unlink(missing_ok=True)
                paused_marker.unlink(missing_ok=True)
                return _status('complete', 'All known work was prepared.', 0, done)
            if manual and not mode.exists():
                _atomic(mode, mode_key)
            paused = _safety(folder, context, conditions, manual, resume, len(missing), done)
            if paused:
                return dict(paused, manual=mode.exists())
            path, unit = missing[0]
            if provider.context() != context:
                return _status('unavailable', 'Game or runtime changed. You can still play.')
            if shutil.disk_usage(folder).free < RESERVE:
                raise OSError('Insufficient free storage')
            payload = provider.prepare(unit)
            if not isinstance(payload, bytes) or not 0 < len(payload) <= MAX_ENTRY:
                raise ValueError('Invalid result')
            if not provider.verify(unit, payload) or provider.context() != context:
                return _status('error', 'The prepared result could not be verified. You can still play.')
            if path.exists() and _read(path) is None:
                if not stat.S_ISREG(path.lstat().st_mode):
                    raise ValueError('Unsafe entry')
                path.unlink()
            _make_room(folder, entries, len(payload) + 32, budget)
            _atomic(path, _checksum(path, payload) + payload)
            if provider.context() != context:
                return _status('unavailable', 'Game or runtime changed. You can still play.')
            remaining = len(missing) - 1
            if remaining:
                paused = _safety(folder, context, conditions, manual, False, remaining, done + 1)
                progress = paused or _status('pending', 'More known work remains.', remaining, done + 1)
                return dict(progress, manual=mode.exists())
            mode.unlink(missing_ok=True)
            paused_marker.unlink(missing_ok=True)
            return _status('complete', 'All known work was prepared.', 0, done + 1)
    except BlockingIOError:
        return _status('busy', 'Preparation is already running.')
    except (OSError, ValueError, RuntimeError, TypeError, subprocess.SubprocessError):
        return _status('error', 'Preparation unavailable. You can still play.')


def reopen(root, context, provider, unit):
    """Return only compatible, independently verified bytes or a normal miss."""
    try:
        if provider.context() != context or unit not in provider.units():
            return None
        path = Path(root) / str(context.app) / (context.key(unit) + '.g9')
        if path.parent.is_symlink() or path.parent.parent.is_symlink():
            return None
        payload = _read(path)
        if payload and provider.verify(unit, payload) and provider.context() == context:
            return payload
    except (OSError, ValueError, RuntimeError, TypeError, subprocess.SubprocessError):
        pass
    return None


def _package_index(path, apps):
    if not apps:
        path.unlink(missing_ok=True)
        return
    if any(type(app) is not int or not 0 < app < 2**32 for app in apps):
        raise ValueError('Invalid provider app')
    path.write_text(''.join(f'{app}\n' for app in sorted(set(apps))), encoding='ascii')


if __name__ == '__main__':
    import sys
    if sys.argv[1:] != ['--package-index']:
        raise SystemExit('The shader worker is part of Protium.')
    _package_index(Path(__file__).with_name('shader-apps.txt'), SUPPORTED_APPS)
