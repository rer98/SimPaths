"""(C) Copyright 2026, by Ross Richardson

Private bounded per-seed summaries, with immutable publication and process locks.
Callers verify source authority; raw descriptors are checked before reuse unless
recorded routine expiry explicitly permits retained-summary-only processing.
@author ross richardson
"""
from collections import Counter
from contextlib import ExitStack, contextmanager
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import threading
import time

if __package__:
    from .visualiser_cache_usage import CacheUsage, statistics
    from .visualiser_summary_holds import SummaryHolds, SummaryCapacityError
    from .visualiser_summary_encoding import COMPRESSED, payload, stored, copy_verified
else:
    from visualiser_cache_usage import CacheUsage, statistics
    from visualiser_summary_holds import SummaryHolds, SummaryCapacityError
    from visualiser_summary_encoding import COMPRESSED, payload, stored, copy_verified


MIB = 1024 ** 2
FORMAT = 'simpaths.visualiser.private-summary.v1'
KEY = re.compile(r'[a-f0-9]{64}')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


# In-process, bounded hints for withdrawal and background maintenance only.
# No access, new reservation, eviction, backup or publication depends on them.
# Keys digest the whole immutable identity. Every scan checks the live tree.
MAX_HINTS = 8192
HINT_SECONDS = 60
STAGGER_MINIMUM = 128


def _source(identity):
    execution = identity.get('execution', {})
    return (identity['owner'], identity['configuration'], execution.get('job'), execution.get('attempt'))


def _projection(identity):
    """Bound retained metadata to fields needed by SummaryHolds and CacheUsage."""
    if not isinstance(identity, dict) or 'owner' not in identity or 'configuration' not in identity:
        return None
    execution = identity.get('execution', {})
    if not isinstance(execution, dict):
        return None
    job, attempt = execution.get('job'), execution.get('attempt')
    small = {key: identity[key] for key in ('owner', 'configuration', 'node', 'seed') if key in identity}
    fields = [*small.values(), job, attempt]
    calc = identity.get('calculation')
    if isinstance(calc, dict) and len(calc) <= 8:
        fields.extend(calc.keys())
        fields.extend(calc.values())
    else:
        fields.append(calc)
    if any(value is not None and type(value) not in (int, str) for value in fields):
        return None
    if sum(len(str(value)) for value in fields) > 1024:
        return None
    return dict(small, execution=dict(job=job, attempt=attempt), calculation=calc)


def _fingerprint(path):
    info = os.stat(path, follow_symlinks=False)
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077):
        return None
    receipt = os.stat(path + '/receipt.json', follow_symlinks=False)
    if (not stat.S_ISREG(receipt.st_mode) or receipt.st_uid != os.getuid()
            or receipt.st_nlink != 1 or receipt.st_mode & 0o077):
        return None
    return _stamp(info, receipt)


def _stamp(info, receipt):
    return (info.st_dev, info.st_ino, info.st_ctime_ns, receipt.st_dev, receipt.st_ino,
            receipt.st_ctime_ns, receipt.st_size, receipt.st_mtime_ns)


class _MaintenanceScan:
    """One use under the cross-process cache lock. Always enumerate the live directory."""
    def __init__(self, cache, targets):
        self.cache = cache
        self.targets = targets
        self.now = time.monotonic()
        self.old = getattr(cache, '_withdrawal_hints', {})
        cache._withdrawal_hints = {}
        self.next = {}
        self.hits = self.reads = 0

        self.reasons = Counter()
        self.requests_changed = False
        self.scan_check = None

    def checkpoint(self):
        # Only opportunistic reviews can supply this callback. On interruption
        # before any mutation, keep the previous complete set, never a partial
        # scan. Every retry still validates the live tree and original expiry.
        if self.scan_check is not None:
            try:
                self.scan_check()
            except Exception:
                self.cache._withdrawal_hints = self.old
                raise

    def publish(self):
        # A cold scan would otherwise set the same expiry on thousands of
        # receipts. Spread the first deadlines by key, then allow full
        # lifetimes on subsequent individual reads. A hit never renews a hint.
        if not self.hits and len(self.next) >= STAGGER_MINIMUM:
            for key, hint in self.next.items():
                advance = int(key[:2], 16) * (HINT_SECONDS / 2) / 255
                self.next[key] = (hint[0] - advance, *hint[1:])
        self.cache._withdrawal_hints = self.next

    def receipt(self, path):
        key = path.name
        directory = str(path)
        old = self.old.get(key)
        if self.requests_changed:
            reason = 'changed_plan'
        elif len(self.next) >= MAX_HINTS:
            reason = 'limit'
        elif old is None:
            reason = 'absent'
        elif old[3] in self.targets:
            reason = 'target'
        elif old[0] <= self.now:
            reason = 'expired'
        elif old[2] != self.cache.entry_bytes:
            reason = 'entry_limit'
        else:
            reason = 'metadata'
            try:
                stamp = _fingerprint(directory)
            except OSError:
                stamp = None
            if stamp is not None and old[1] == stamp:
                reason = 'payload'
                _, _, _, _, name, size, receipt = old
                try:
                    data = os.stat(directory + '/' + name, follow_symlinks=False)
                except OSError:
                    pass
                else:
                    if (stat.S_ISREG(data.st_mode) and data.st_nlink == 1 and data.st_uid == os.getuid()
                            and not data.st_mode & 0o077 and data.st_size == size):
                        self.next[key] = old
                        self.hits += 1
                        return receipt, size + stamp[-2], stamp[-1]
        self.reasons[reason] += 1
        self.reads += 1
        if len(self.next) >= MAX_HINTS:
            return self.cache._receipt(path)
        # Cold and targeted reads already validate the directory and open
        # receipt. Use that descriptor's identity instead of two more lookups.
        receipt, total, used, stamp = self.cache._receipt(path, with_stamp=True)
        if stamp is not None:
            small = _projection(receipt['identity'])
            if small is not None:
                from_name = payload(receipt)
                size = stored(receipt)[0]
                self.next[key] = (self.now + HINT_SECONDS, stamp, self.cache.entry_bytes,
                                  _source(small), from_name, size, dict(identity=small))
        return receipt, total, used


class SummaryPruneBusy(Exception):
    """The cache lock was unavailable before any retirement changes."""


class SummaryCache:
    """Disk budgets cover data and receipts; locks occupy a fixed, bounded set.

    Calculation runs under one of 64 striped locks, so concurrent requests for
    the same seed compute once. A separate short lock covers reads, eviction and
    publication. Numeric usage/history has its own fixed 512-KiB metadata bound.
    No database, raw data copy, or authority token is stored here.
    """
    def __init__(self, root, *, maximum_bytes=2 * 1024 ** 3, maximum_entries=256,
                 entry_bytes=64 * MIB, compression=False):
        if (type(maximum_bytes) is not int or not MIB <= maximum_bytes <= 64 * 1024 ** 3
                or type(maximum_entries) is not int or not 1 <= maximum_entries <= 32768
                or type(compression) is not bool
                or type(entry_bytes) is not int or not 1 <= entry_bytes <= 64 * MIB):
            raise ValueError('Invalid private summary cache budget')
        self.root = Path(root).absolute()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = self.root.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError('Summary cache must be a private owned directory')
        # Reject symlink ancestors too; the configured service directory is trusted.
        if self.root.resolve(strict=True) != self.root:
            raise ValueError('Summary cache directory must not contain symlinks')
        self.maximum_bytes, self.maximum_entries = maximum_bytes, maximum_entries
        self.entry_bytes = entry_bytes
        self.compression = compression
        self.usage = CacheUsage(self.root)
        self.holds = SummaryHolds(self)
        self._read_budget = None
        self._lock_owner = threading.local()
        self._snapshot_receipts = {}

    def statistics(self):
        """Read cumulative numeric usage; the operator needs no raw-file access."""
        return statistics(self.root)

    def preflight_entry(self, identity):
        """Apply dependency backpressure before expensive raw-source hash reads."""
        with self._lock('.cache.lock'):
            records = self.holds.load()
            if not records:
                return
            self.holds.require_admitted(identity, records)
            key = hashlib.sha256(canonical(identity)).hexdigest()
            try:
                receipt,_,_=self._receipt(self.root/key)
                present=receipt['identity']==identity
            except (OSError,ValueError,KeyError,TypeError):present=False
            if not present:
                self.holds.before_raw(identity, records)

    def _check_read_budget(self):
        """Reading a retained seed adds no cache bytes or entries.

        Check the full budget on startup or a policy change. Every writer and
        dependency change still performs complete admission/eviction accounting;
        every reuse verifies its own file and identity, without a sweep scan.
        Caller holds the cache lock. No authority or integrity result is cached.
        """
        budget=(self.maximum_bytes,self.maximum_entries,self.entry_bytes)
        if self._read_budget!=budget:
            self._evict(self._entries())
            self._read_budget=budget

    def verify_retained(self, identities, *, check=None):
        """Atomically verify every exact summary and its live admitted hold.

        This read-only snapshot releases its lock on return. Raw deletion uses
        the backend's preservation context to keep that lock through removal.
        Never refresh access timestamps, renew a dependency, evict entries or
        fall back to raw-source processing.
        """
        with self._lock('.cache.lock',check=check):
            return self._verify_retained_locked(identities,check=check)

    def _verify_retained_locked(self, identities, *, require_held=True, check=None):
        """Caller holds the cache lock through any dependent physical deletion."""
        def protection():
            admitted = self.holds.units(self.holds.load())
            if require_held and any(not self.holds.matches(identity, admitted) for identity in identities):
                raise SummaryCapacityError('Summary storage is not reserved for every retained seed')
        return self._verify_bundle_locked(identities, protection, check=check)

    def _verify_bundle_locked(self, identities, protection, *, check=None):
        """Verify immutable bytes between two checks of the caller's retention policy."""
        if (not isinstance(identities, list) or not 1 <= len(identities) <= self.maximum_entries
                or any(not isinstance(identity, dict) or not identity.get('owner')
                       or not identity.get('configuration') for identity in identities)):
            raise ValueError('Invalid retained summary verification request')
        encoded = [canonical(identity) for identity in identities]
        if any(len(value) > 64 * 1024 for value in encoded):
            raise ValueError('Retained summary identity exceeds its bound')
        keys = [hashlib.sha256(value).hexdigest() for value in encoded]
        if len(set(keys)) != len(keys):
            raise ValueError('Retained summary verification requires distinct seeds')
        protection()
        for identity, key in zip(identities, keys):
            if check is not None:check()
            try:
                directory = self.root / key
                receipt, _, _ = self._receipt(directory)
                if receipt['identity'] != identity:
                    raise ValueError('Private summary identity changed')
                copy_verified(self, directory, receipt, check=check)
            except (OSError, ValueError, KeyError, TypeError) as error:
                raise ValueError('Retained summaries are unavailable; prepare all compatible seed summaries first') from error
        # Hashing a full set can cross a fixed deadline. An initially live
        # promise is insufficient if it expires before verification ends.
        protection()
        return dict(seeds=len(keys))

    @contextmanager
    def _lock(self, name, *, check=None, blocking=True):
        fd = os.open(self.root / name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077):
                raise ValueError('Unsafe private summary lock')
            if not blocking:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            elif check is None:
                fcntl.flock(fd, fcntl.LOCK_EX)
            else:
                while True:
                    check()
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        time.sleep(.05)
            if name=='.cache.lock':
                self._lock_owner.cache=True
            try:
                yield
            finally:
                if name=='.cache.lock':
                    self._lock_owner.cache=False
        finally:
            os.close(fd)

    @contextmanager
    def running_snapshot_lock(self):
        """Read numeric commitments during a worker checkpoint, including a held source proof."""
        if getattr(self._lock_owner,'cache',False):
            yield
        else:
            with self._lock('.cache.lock',blocking=False):
                yield

    @contextmanager
    def entry(self, identity, *, check=None, checkpoint=None):
        encoded = canonical(identity)
        if len(encoded) > 64 * 1024 or not identity.get('owner') or not identity.get('configuration'):
            raise ValueError('Summary identity must include its owner and configuration')
        key = hashlib.sha256(encoded).hexdigest()
        with self._lock('.seed-' + str(int(key[:2], 16) % 64) + '.lock', check=check):
            yield SummaryEntry(self, key, identity, check=check, checkpoint=checkpoint)

    @staticmethod
    def _checked_fd(path):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077):
                raise ValueError('Unsafe private summary file')
            return fd, info
        except BaseException:
            os.close(fd)
            raise

    @staticmethod
    def _open(path):
        fd, _ = SummaryCache._checked_fd(path)
        try:
            return os.fdopen(fd, 'rb')
        except BaseException:
            os.close(fd)
            raise

    def _decode_receipt(self, directory, encoded):
        receipt = json.loads(encoded)
        if (receipt.get('format') not in (FORMAT,COMPRESSED) or receipt.get('key') != directory.name
                or hashlib.sha256(canonical(receipt['identity'])).hexdigest() != directory.name
                or type(receipt.get('bytes')) is not int or not 0 < receipt['bytes'] <= self.entry_bytes
                or not isinstance(receipt.get('sha256'), str) or not KEY.fullmatch(receipt['sha256'])):
            raise ValueError('Invalid private summary receipt')
        if receipt['format']==COMPRESSED and (type(receipt.get('stored_bytes')) is not int
                or not 0 < receipt['stored_bytes'] < receipt['bytes']
                or not isinstance(receipt.get('stored_sha256'),str) or not KEY.fullmatch(receipt['stored_sha256'])):
            raise ValueError('Invalid compressed summary receipt')
        return receipt

    def _snapshot_receipt(self, directory, encoded, snapshot):
        """Reuse only the decoded fields needed for numeric occupancy.

        The directory key, complete receipt content and current entry bound
        must all match. Never use withdrawal hints or remember file sizes
        as evidence that a payload still exists.
        """
        if len(snapshot) >= MAX_HINTS:
            return self._decode_receipt(directory, encoded)
        key = directory.name
        digest = hashlib.sha256(encoded).digest()
        previous = self._snapshot_receipts.get(key)
        if previous and previous[0] == digest and previous[1] == self.entry_bytes:
            snapshot[key] = previous
            return previous[2]
        receipt = self._decode_receipt(directory, encoded)
        small = _projection(receipt['identity'])
        if small is not None:
            fields = {name: receipt[name] for name in ('format', 'bytes', 'sha256')}
            if receipt['format'] == COMPRESSED:
                fields.update(stored_bytes=receipt['stored_bytes'], stored_sha256=receipt['stored_sha256'])
            fields['identity'] = small
            snapshot[key] = (digest, self.entry_bytes, fields)
        return receipt

    def _receipt(self, directory, *, with_stamp=False, snapshot=None):
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError('Unsafe private summary directory')
        with self._open(directory / 'receipt.json') as source:
            encoded = source.read(64 * 1024 + 1)
            if with_stamp or snapshot is not None:
                receipt_info = os.fstat(source.fileno())
        if len(encoded) > 64 * 1024:
            raise ValueError('Summary receipt exceeds bound')
        if snapshot is None:
            receipt = self._decode_receipt(directory, encoded)
        else:
            receipt = self._snapshot_receipt(directory, encoded, snapshot)
        fd, data = self._checked_fd(directory / payload(receipt))
        os.close(fd)
        if data.st_size != stored(receipt)[0]:
            raise ValueError('Private summary size changed')
        total = stored(receipt)[0] + len(encoded)
        if with_stamp:
            stamp = _stamp(info, receipt_info) if len(encoded) == receipt_info.st_size else None
            return receipt, total, receipt_info.st_mtime_ns, stamp
        if snapshot is not None:
            return receipt, total, receipt_info.st_mtime_ns
        return receipt, total, (directory / 'receipt.json').stat().st_mtime_ns

    @staticmethod
    def _remove(path):
        if path.is_symlink() or not path.is_dir():
            path.unlink(missing_ok=True)
        else:
            shutil.rmtree(path)

    def _retention_scan(self):
        # Share the withdrawal hint bound and original expiry, under .cache.lock.
        return _MaintenanceScan(self, frozenset())

    def _storage_entries(self, *, read_only):
        # Called under .cache.lock. Rebuild from the live directory each
        # time, dropping old keys. Only this path can see reduced identities.
        snapshot = {}
        entries = self._entries(read_only=read_only, snapshot=snapshot)
        self._snapshot_receipts = snapshot
        return entries

    def _entries(self, *, read_only=False, scan=None, snapshot=None):
        entries = []
        rejected = []
        for index, path in enumerate(self.root.iterdir()):
            if scan is not None and scan.scan_check is not None and index % 16 == 0:
                scan.checkpoint()
            if path.name.startswith(('.pending-', '.holds-')):
                # Publication holds the global lock while creating pending files,
                # so any pending directory found under this lock is abandoned.
                if read_only:
                    raise ValueError('Private summary observation requires writer cleanup')
                if scan is not None: scan.scan_check = None
                self._remove(path)
            elif KEY.fullmatch(path.name):
                try:
                    if snapshot is not None:
                        receipt, size, used = self._receipt(path, snapshot=snapshot)
                    else:
                        receipt, size, used = scan.receipt(path) if scan else self._receipt(path)
                    entries.append((used, path.name, size, receipt))
                except (OSError, ValueError, KeyError, TypeError):
                    if snapshot is not None:
                        snapshot.pop(path.name, None)
                    if read_only:
                        raise ValueError('Private summary observation could not verify an entry') from None
                    if scan is not None: scan.scan_check = None
                    self._remove(path)
                    rejected.append((path.name, None, 'rejected'))
        if scan is not None: scan.checkpoint()
        if rejected:
            self.usage.update(dict(rejections=len(rejected)), markers=rejected)
        return sorted(entries)

    def _evict(self, entries, needed_bytes=0, needed_entries=0, *, holds=None, incoming=None):
        holds = self.holds.load() if holds is None else holds
        retained = list(entries)
        def occupancy():
            total, count, protected = self.holds.occupancy(holds, retained,
                incoming=incoming, incoming_bytes=needed_bytes)
            if incoming is None:
                total += needed_bytes
                count += needed_entries
            return total, count, protected
        evicted = []
        removed_bytes = 0
        while True:
            total, count, protected = occupancy()
            if total <= self.maximum_bytes and count <= self.maximum_entries:
                break
            candidate = next((entry for entry in retained if entry[1] not in protected), None)
            if candidate is None:
                raise SummaryCapacityError('Summary storage is reserved for pending comparisons')
            retained.remove(candidate)
            evicted.append(candidate)
        for _, key, size, receipt in evicted:
            self._remove(self.root / key)
            removed_bytes += size
        if evicted:
            self.usage.update(dict(evictions=len(evicted), evicted_bytes=removed_bytes),
                markers=[(key, receipt['identity'], 'evicted') for _, key, _, receipt in evicted])
        return dict(entries=len(retained), bytes=sum(entry[2] for entry in retained))

    @contextmanager
    def _prune_lock(self, blocking):
        # Only contention on entry is safe to report as a deferred scan.
        # Never turn a write error after acquiring the lock into a busy signal.
        with ExitStack() as locks:
            try:
                locks.enter_context(self._lock('.cache.lock', blocking=blocking))
            except BlockingIOError as error:
                if blocking:
                    raise
                raise SummaryPruneBusy from error
            yield

    def prune_deleted_sources(self, sources, *, blocking=True):
        """Remove exact, independently withdrawn sources in a single locked scan."""
        targets=set()
        for owner, configuration, job, attempt in sources:
            if not all(isinstance(field,str) and field for field in (owner,configuration,job,attempt)):
                raise ValueError('Incomplete retired source')
            targets.add((owner,configuration,job,attempt))
        if not targets:
            return
        started = time.perf_counter_ns()
        with self._prune_lock(blocking):
            locked = time.perf_counter_ns()
            scan = _MaintenanceScan(self, targets)
            entries = self._entries(scan=scan)
            scanned = time.perf_counter_ns()
            original = self.holds.load()
            # One pass over the live ledger, including any holds recreated
            # since a previous group. A shared baseline outside the exact
            # (owner, configuration, job, attempt) set remains protected.
            holds = {k:r for k,r in original.items() if not any(
                (r['owner'], c['configuration'], c['job'], c['attempt']) in targets
                for c in r['configurations'])}
            self.holds.save(holds)  # Also commit expirations filtered by load().
            planned = time.perf_counter_ns()
            retained = []
            invalidated = []
            for entry in entries:
                identity = entry[3]['identity']
                if _source(identity) in targets:
                    self._remove(self.root / entry[1])
                    scan.next.pop(entry[1], None)
                    invalidated.append((entry[1], identity, 'invalidated'))
                else:
                    retained.append(entry)
            if invalidated or not scan.hits:
                self.usage.update(dict(invalidations=len(invalidated)), markers=invalidated)
            removed = time.perf_counter_ns()
            # Never select an eviction victim from a hint. Under pressure,
            # use the original full receipt check before any eviction.
            rechecked = 0
            if scan.hits:
                total, count, _ = self.holds.occupancy(holds, retained)
                if total > self.maximum_bytes or count > self.maximum_entries:
                    fresh = self._entries()
                    rechecked = len(fresh)
                    self._evict(fresh, holds=holds)
                    scan.next.clear()
            else:
                self._evict(retained, holds=holds)
            scan.publish()
            finished = time.perf_counter_ns()
        return dict(summary_lock_us=(locked-started)//1000,
                    summary_scan_us=(scanned-locked)//1000,
                    summary_holds_us=(planned-scanned)//1000,
                    summary_remove_us=(removed-planned)//1000,
                    summary_budget_us=(finished-removed)//1000,
                    summary_reads=scan.reads, summary_reuses=scan.hits,
                    summary_removed=len(invalidated), summary_rechecked=rechecked,
                    **{'summary_read_'+k:v for k,v in scan.reasons.items()})

    def prune(self, *, owner=None, configuration=None, job=None, attempt=None, unless_held=False, blocking=True):
        """Enforce budgets, or explicitly invalidate an owner's/config's entries."""
        if configuration is not None and owner is None:
            raise ValueError('Configuration invalidation requires an owner')
        scoped = job is not None or attempt is not None
        if scoped and (not owner or not configuration or not isinstance(job,str) or not job
                       or not isinstance(attempt,str) or not attempt):
            raise ValueError('Source invalidation requires owner, configuration, job and attempt')
        with self._prune_lock(blocking):
            entries = self._entries()
            holds = self.holds.load()
            if owner is not None:
                if not unless_held:
                    holds = self.holds.invalidate(holds, owner, configuration, job=job, attempt=attempt)
                    self.holds.save(holds)
                protected = self.holds.occupancy(holds, entries)[2] if unless_held else set()
                retained = []
                invalidated = []
                for entry in entries:
                    identity = entry[3]['identity']
                    execution = identity.get('execution', {})
                    if (identity['owner'] == owner and (configuration is None or identity['configuration'] == configuration)
                            and (not scoped or execution.get('job') == job and execution.get('attempt') == attempt)
                            and entry[1] not in protected):
                        self._remove(self.root / entry[1])
                        invalidated.append((entry[1], identity, 'invalidated'))
                    else:
                        retained.append(entry)
                entries = retained
                self.usage.update(dict(invalidations=len(invalidated)), markers=invalidated,
                                  invalidate=(owner, configuration) if not unless_held and not scoped else None)
            return self._evict(entries, holds=holds)


class SummaryEntry:
    def __init__(self, cache, key, identity, *, check=None, checkpoint=None):
        self.cache, self.key, self.identity = cache, key, identity
        self.check = checkpoint or check or (lambda: None)
        self.wait_check = check
        self.miss_reason = 'unknown'

    @contextmanager
    def raw_processing(self, input_bytes):
        """Count only actual CSV parsing, never summary replay or aggregation.

        The input size is logical CSV bytes offered to the parser, not measured
        physical disk I/O. A killed parent can leave an unmatched start; do not
        disguise it as a completed parse or fabricate its duration.
        """
        if type(input_bytes) is not int or not 0 <= input_bytes < 2**63:
            raise ValueError('Invalid raw summary input size')
        prefixes = ['raw_'] + (['eviction_raw_'] if self.miss_reason == 'evicted' else [])
        with self.cache._lock('.cache.lock', check=self.wait_check):
            self.cache.holds.before_raw(self.identity)
            self.cache.usage.update({prefix + suffix: amount for prefix in prefixes
                                     for suffix, amount in (('started', 1), ('input_bytes', input_bytes))})
        started = time.monotonic_ns()
        completed = False
        try:
            yield
            completed = True
        finally:
            elapsed = max(0, time.monotonic_ns() - started)
            with self.cache._lock('.cache.lock'):
                self.cache.usage.update({prefix + suffix: amount for prefix in prefixes
                    for suffix, amount in (('completed' if completed else 'failed', 1), ('elapsed_ns', elapsed))})

    def restore(self, output):
        """Verify and copy one bounded summary into the current private workspace."""
        cache = self.cache
        with cache._lock('.cache.lock', check=self.wait_check):
            cache._check_read_budget()
            directory = cache.root / self.key
            if not directory.exists():
                self.miss_reason = cache.usage.update(lookup=(self.key, False)) or 'unknown'
                return False
            temporary = None
            try:
                receipt, _, _ = cache._receipt(directory)
                if receipt['identity'] != self.identity:
                    raise ValueError('Private summary identity changed')
                fd, temporary = tempfile.mkstemp(prefix='.summary-', dir=Path(output).parent)
                with os.fdopen(fd, 'wb') as target:
                    copy_verified(cache,directory,receipt,target,self.check)
                os.replace(temporary, output)
                temporary = None
                os.utime(directory / 'receipt.json', None, follow_symlinks=False)
                self.miss_reason = None
                cache.usage.update(lookup=(self.key, True), forget=(self.key,))
                return True
            except (OSError, ValueError, KeyError, TypeError):
                cache._remove(directory)
                cache.usage.update(dict(rejections=1), markers=[(self.key, self.identity, 'rejected')])
                self.miss_reason = cache.usage.update(lookup=(self.key, False)) or 'unknown'
                return False
            finally:
                if temporary is not None:
                    Path(temporary).unlink(missing_ok=True)

    def publish(self, source):
        if self.cache.compression:
            return self._publish_encoded(source)
        return self._publish(source)

    def _publish_encoded(self, source):
        """Compression uses the already admitted private seed workspace, outside the cache lock."""
        cache=self.cache
        fd,temporary=tempfile.mkstemp(prefix='.compressed-summary-',dir=Path(source).parent)
        try:
            with os.fdopen(fd,'wb') as target,cache._open(source) as data:
                before=os.fstat(data.fileno())
                if not 0<before.st_size<=cache.entry_bytes:raise ValueError('Private summary exceeds entry budget')
                digest=hashlib.sha256();size=0
                with gzip.GzipFile(filename='',mode='wb',fileobj=target,compresslevel=6,mtime=0) as encoded:
                    while chunk:=data.read(MIB):
                        self.check();size+=len(chunk)
                        if size>before.st_size:raise ValueError('Summary changed during compression')
                        digest.update(chunk);encoded.write(chunk)
                after=os.fstat(data.fileno())
                if size!=before.st_size or (before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(
                        after.st_size,after.st_mtime_ns,after.st_ctime_ns):
                    raise ValueError('Summary changed during compression')
            if os.stat(temporary).st_size>=size:return self._publish(source)
            return self._publish(temporary,raw=dict(bytes=size,sha256=digest.hexdigest()))
        finally:Path(temporary).unlink(missing_ok=True)

    def _publish(self, source, *, raw=None):
        cache = self.cache
        with cache._open(source) as data:
            size = os.fstat(data.fileno()).st_size
            if not 0 < size <= cache.entry_bytes:
                raise ValueError('Private summary exceeds entry budget')
            digest = hashlib.sha256()
            while chunk := data.read(MIB):
                self.check()
                digest.update(chunk)
            value=dict(format=FORMAT,key=self.key,identity=self.identity,bytes=size,sha256=digest.hexdigest())
            if raw is not None:value.update(format=COMPRESSED,stored_bytes=size,stored_sha256=digest.hexdigest(),**raw)
            receipt = canonical(value)
            if size + len(receipt) > cache.maximum_bytes:
                return False
            with cache._lock('.cache.lock', check=self.wait_check):
                entries = cache._entries()
                if (cache.root / self.key).exists():
                    return False
                cache._evict(entries, size + len(receipt), 1, incoming=self.identity)
                temporary = Path(tempfile.mkdtemp(prefix='.pending-', dir=cache.root))
                try:
                    data.seek(0)
                    copied = 0
                    copied_hash = hashlib.sha256()
                    with open(temporary / payload(value), 'xb') as target:
                        os.chmod(temporary / payload(value), 0o600)
                        while chunk := data.read(MIB):
                            self.check()
                            copied += len(chunk)
                            if copied > size:
                                raise ValueError('Summary changed during publication')
                            copied_hash.update(chunk)
                            target.write(chunk)
                        target.flush(); os.fsync(target.fileno())
                    if copied != size or copied_hash.hexdigest() != digest.hexdigest():
                        raise ValueError('Summary changed during publication')
                    with open(temporary / 'receipt.json', 'xb') as target:
                        os.chmod(temporary / 'receipt.json', 0o600)
                        target.write(receipt); target.flush(); os.fsync(target.fileno())
                    directory = os.open(temporary, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                    try:
                        os.fsync(directory)
                    finally:
                        os.close(directory)
                    os.rename(temporary, cache.root / self.key)
                    directory = os.open(cache.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                    try:
                        os.fsync(directory)
                    finally:
                        os.close(directory)
                    cache.usage.update(forget=(self.key,))
                    return True
                finally:
                    if temporary.exists():
                        shutil.rmtree(temporary)
