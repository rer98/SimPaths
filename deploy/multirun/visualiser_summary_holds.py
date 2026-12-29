"""(C) Copyright 2026, by Ross Richardson

Bounded, persistent comparison dependencies for private per-seed summaries.
The caller holds the summary cache lock; these records never confer read access.
@author ross richardson
"""
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import tempfile
import time
from typing import NamedTuple


FORMAT = 'simpaths.visualiser.summary-holds.v1'
STATE = '.summary-holds.json'
MAX_BYTES = 16 * 1024**2
MAX_HOLDS = 8192
MAX_SECONDS = 365 * 86400
RECEIPT_BYTES = 64 * 1024


class SummaryCapacityError(RuntimeError):
    """Private preparation must wait; existing retention promises stay intact."""


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def text(value):
    return isinstance(value, str) and 0 < len(value) <= 256 and not any(ord(c) < 32 for c in value)


def timestamp(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def scope(identity):
    return digest({key: identity.get(key) for key in ('calculation', 'node')})


def unit(owner, configuration, job, seed, calculation):
    return digest([owner, configuration, job, str(seed), calculation])


def statistics(root):
    """Atomic read-only numeric snapshot; no owners, keys or file contents."""
    from types import SimpleNamespace
    from .visualiser_summary_cache import SummaryCache
    root = Path(root).absolute()
    try:
        info = root.lstat()
        if (root.resolve(strict=True) != root or not stat.S_ISDIR(info.st_mode)
                or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077):
            raise ValueError('Unsafe summary dependency location')
        (root/STATE).lstat()
    except FileNotFoundError:
        return dict(available=False, recorded=False)
    except (OSError, ValueError):
        return dict(available=False, recorded=True)
    try:
        reader = SummaryHolds(SimpleNamespace(root=root, _open=SummaryCache._open))
        records = reader.load()
        admitted = reader.units(records)
        wanted = reader.units(records, admitted=False)
        pairs=[r for r in records.values() if len(r['configurations'])==2]
        retained=[r for r in records.values() if len(r['configurations'])==1]
        return dict(available=True, recorded=True, pending_comparisons=len(pairs),
                    admitted_comparisons=sum(r['admitted'] for r in pairs),
                    deferred_comparisons=sum(not r['admitted'] for r in pairs),
                    retained_configurations=len(retained),
                    admitted_configurations=sum(r['admitted'] for r in retained),
                    deferred_configurations=sum(not r['admitted'] for r in retained),
                    retained_seed_slots=len(admitted), deferred_seed_slots=len(set(wanted)-set(admitted)),
                    earliest_expiry=min((r['expires_at'] for r in records.values()),default=None),
                    maximum_hold_seconds=MAX_SECONDS, metadata_byte_limit=MAX_BYTES)
    except (OSError, ValueError, TypeError, SummaryCapacityError):
        return dict(available=False, recorded=True)


class _StorageCounts(NamedTuple):
    signature: tuple
    checked_at: float
    expires_at: float
    promised_bytes: int
    promised_entries: int
    deferred: int


class SummaryHolds:
    def __init__(self, cache):
        self.cache = cache
        self._last_storage = None

    @staticmethod
    def _validate(key, record):
        if (not isinstance(record, dict) or set(record) != {
                'owner', 'experiment', 'comparison', 'created_at', 'expires_at',
                'scope', 'configurations', 'admitted'}
                or any(not text(record[k]) for k in ('owner', 'experiment', 'comparison', 'scope'))
                or key != digest([record['owner'], record['experiment'], record['comparison']])
                or not timestamp(record['created_at']) or not timestamp(record['expires_at'])
                or not record['created_at'] < record['expires_at'] <= record['created_at'] + MAX_SECONDS
                or type(record['admitted']) is not bool
                or not isinstance(record['configurations'], list) or len(record['configurations']) not in (1,2)):
            raise ValueError('Invalid summary dependency')
        seen = set()
        for configuration in record['configurations']:
            if (not isinstance(configuration, dict) or set(configuration) != {'configuration', 'job', 'attempt', 'seeds'}
                    or any(not text(configuration[k]) for k in ('configuration', 'job'))
                    or configuration['attempt'] is not None and not text(configuration['attempt'])
                    or not isinstance(configuration['seeds'], list)
                    or not 1 <= len(configuration['seeds']) <= 100
                    or any(not text(seed) for seed in configuration['seeds'])
                    or len(set(configuration['seeds'])) != len(configuration['seeds'])):
                raise ValueError('Invalid summary dependency configuration')
            if configuration['job'] in seen:
                raise ValueError('Comparison must contain different configurations')
            seen.add(configuration['job'])
        if len(record['configurations'])==2 and record['configurations'][0]['seeds'] != record['configurations'][1]['seeds']:
            raise ValueError('Summary dependencies require matching seeds')

    def load(self):
        return self._read_ledger()[0]

    def _ledger_body(self):
        try:
            with self.cache._open(self.cache.root / STATE) as source:
                body = source.read(MAX_BYTES + 1)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            raise SummaryCapacityError('Summary dependency metadata requires operator review') from error
        if len(body) > MAX_BYTES:
            raise SummaryCapacityError('Summary dependency metadata exceeds its bound')
        return body

    def _live_records(self, body):
        if body is None:
            return {}, time.time()
        try:
            value = json.loads(body)
            if (not isinstance(value, dict) or set(value) != {'format', 'holds'}
                    or value['format'] != FORMAT or not isinstance(value['holds'], dict)
                    or len(value['holds']) > MAX_HOLDS):
                raise ValueError('Invalid summary dependency metadata')
            for key, record in value['holds'].items():
                self._validate(key, record)
        except (ValueError, TypeError, KeyError, RecursionError) as error:
            raise SummaryCapacityError('Summary dependency metadata requires operator review') from error
        now = time.time()
        return {key: record for key, record in value['holds'].items() if record['expires_at'] > now}, now

    def _read_ledger(self):
        """Keep exact bytes for same-lock comparison, including any expired rows."""
        body = self._ledger_body()
        records, _ = self._live_records(body)
        return records, body

    def storage_occupancy(self, *, read_only):
        """Numeric reporting only, under the caller's summary cache lock.

        Always verify live paths and sizes and read the complete ledger. Reuse
        only the promised and deferred totals while all receipt digests match
        and the clock remains inside the same set of unexpired commitments.
        Writers, eviction and source checks always load their own records.
        """
        entries = self.cache._storage_entries(read_only=read_only)
        body = self._ledger_body()
        receipts = self.cache._snapshot_receipts
        size = sum(entry[2] for entry in entries)
        signature = None
        # Oversized inventories and complex identities lack full coverage.
        if len(receipts) == len(entries):
            signature = (self.cache.entry_bytes, size,
                         hashlib.sha256(body).digest() if body is not None else None,
                         {key: item[0] for key, item in receipts.items()})
        previous = self._last_storage
        if (previous is not None and signature == previous.signature
                and previous.checked_at <= time.time() < previous.expires_at):
            return size, len(entries), previous.promised_bytes, previous.promised_entries, previous.deferred

        records, now = self._live_records(body)
        promised, count, _ = self.occupancy(records, entries)
        deferred = sum(not record['admitted'] for record in records.values())
        self._last_storage = None
        if signature is not None:
            expiry = min((r['expires_at'] for r in records.values()), default=math.inf)
            self._last_storage = _StorageCounts(signature, now, expiry, promised, count, deferred)
        return size, len(entries), promised, count, deferred

    def save(self, records):
        self._save(records)

    def _save(self, records, *, previous=None):
        body = canonical(dict(format=FORMAT, holds=records))
        if len(records) > MAX_HOLDS or len(body) > MAX_BYTES:
            raise SummaryCapacityError('Summary dependency metadata allowance is full')
        if previous == body:
            return False
        fd, path = tempfile.mkstemp(prefix='.holds-', dir=self.cache.root)
        try:
            with os.fdopen(fd, 'wb') as target:
                target.write(body)
                target.flush()
                os.fsync(target.fileno())
            os.replace(path, self.cache.root / STATE)
            directory = os.open(self.cache.root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            if os.path.exists(path):
                os.unlink(path)
        return True

    @staticmethod
    def units(records, *, admitted=True):
        result = {}
        for record in records.values():
            if admitted and not record['admitted']:
                continue
            for configuration in record['configurations']:
                for seed in configuration['seeds']:
                    key = unit(record['owner'], configuration['configuration'], configuration['job'], seed, record['scope'])
                    result.setdefault(key, []).append(configuration['attempt'])
        return result

    @staticmethod
    def configurations(records):
        return {(record['owner'], configuration['configuration'], configuration['job'], record['scope'])
                for record in records.values() if record['admitted']
                for configuration in record['configurations']}

    @staticmethod
    def identity_unit(identity):
        execution = identity.get('execution', {})
        if not isinstance(execution, dict) or not execution.get('job') or 'seed' not in identity:
            return None
        return unit(identity['owner'], identity['configuration'], execution['job'], identity['seed'], scope(identity))

    def matches(self, identity, units):
        key = self.identity_unit(identity)
        attempts = units.get(key, [])
        # An unfinished/retried partner reserves a full future slot. Summaries
        # from its older attempts cannot satisfy or shrink that reservation.
        return key if any(attempt is not None and attempt == identity.get('execution', {}).get('attempt')
                          for attempt in attempts) else None

    def occupancy(self, records, entries, *, incoming=None, incoming_bytes=0):
        """Reserve missing partners at the maximum supported summary size.

        Already published summaries use their actual sizes. Shared baseline
        seeds count once across comparisons; unrelated writers cannot consume
        space promised to a missing counterpart.
        """
        units = self.units(records)
        protected = set()
        present = set()
        for _, key, _, receipt in entries:
            selected = self.matches(receipt['identity'], units)
            if selected:
                protected.add(key)
                present.add(selected)
        missing = set(units) - present
        total = sum(entry[2] for entry in entries)
        count = len(entries)
        if incoming is not None:
            selected = self.matches(incoming, units)
            if selected in present:
                raise SummaryCapacityError('A retained seed identity changed; refresh its comparison dependencies')
            missing.discard(selected)
            total += incoming_bytes
            count += 1
        total += len(missing) * (self.cache.entry_bytes + RECEIPT_BYTES)
        count += len(missing)
        return total, count, protected

    def fits(self, records, entries):
        _, _, protected = self.occupancy(records, entries)
        retained = [entry for entry in entries if entry[1] in protected]
        size, count, _ = self.occupancy(records, retained)
        return size <= self.cache.maximum_bytes and count <= self.cache.maximum_entries

    def replace(self, owner, experiment, comparisons, *, calculation, owner_entries,check=None,wait_seconds=None,trace=None,background=False,scan_check=None):
        if (not text(owner) or not text(experiment) or not text(calculation)
                or type(owner_entries) is not int or not 1 <= owner_entries <= self.cache.maximum_entries
                or not isinstance(comparisons, list) or len(comparisons) > MAX_HOLDS):
            raise ValueError('Invalid summary dependency request')
        if (check is not None and not callable(check) or wait_seconds is not None and
                (type(wait_seconds) not in (int,float) or not math.isfinite(wait_seconds)
                 or not 0<wait_seconds<=15)):
            raise ValueError('Invalid summary dependency lock wait')
        waiting=True
        deadline=None if wait_seconds is None else time.monotonic()+wait_seconds
        def checkpoint():
            if check is not None:check()
            if waiting and deadline is not None and time.monotonic()>=deadline:
                raise BlockingIOError('Summary dependency lock is in use')
        if trace is not None: trace.stage('cache_lock')
        with self.cache._lock('.cache.lock',check=checkpoint if check is not None or deadline is not None else None):
            waiting=False
            checkpoint()
            if trace is not None: trace.stage('load')
            # Required preparation and any caller with a cancellation guard
            # always take the fully verified path. Tracing never enables reuse.
            reuse = background is True and check is None
            records, original = self._read_ledger() if reuse else (self.load(), None)
            scan = self.cache._retention_scan() if reuse else None
            if scan and scan.old and not self._same_requests(records, owner, experiment, comparisons, calculation):
                # Known plan changes must read all receipts. Avoid paying for
                # an initial hinted pass, but keep the fresh stamps for later.
                scan.requests_changed = True
            if scan is not None:
                scan.scan_check = scan_check
            while True:
                if trace is not None: trace.stage('entries')
                entries = self.cache._entries(scan=scan) if scan else self.cache._entries()
                if trace is not None:
                    if reuse and scan is None:
                        trace.count('rechecked', len(entries))
                    else:
                        trace.count('entries', len(entries))
                    if scan:
                        trace.count('reads', scan.reads)
                        trace.count('reuses', scan.hits)
                        for reason, count in scan.reasons.items():
                            trace.count('read_' + reason, count)
                    trace.stage('allocation')
                hinted = scan is not None and scan.hits > 0
                try:
                    retained, requested = self._plan(records, entries, owner, experiment,
                        comparisons, calculation, owner_entries, checkpoint)
                except SummaryCapacityError:
                    if not hinted:
                        raise
                else:
                    if not hinted:
                        break
                    if records == retained:
                        size, count, _ = self.occupancy(retained, entries)
                        if size <= self.cache.maximum_bytes and count <= self.cache.maximum_entries:
                            break
                # No decision changing a hold or evicting a seed from hints.
                # Rebuild the entire allocation with full receipts under this lock.
                if trace is not None: trace.count('rescans')
                scan = None
            checkpoint()
            if trace is not None:
                trace.count('unchanged', int(records == retained))
                trace.stage('save')
            # load() filters expired records. Only byte equality permits a skip.
            if reuse:
                written = self._save(retained, previous=original)
            else:
                self.save(retained)
                written = True
            if trace is not None:
                trace.count('writes', int(written))
                trace.count('skipped_writes', int(not written))
                trace.stage('evict')
            if not hinted:  # A hinted scan already proved zero eviction above.
                self.cache._evict(entries, holds=retained)
            if scan is not None:
                scan.publish()
            return dict(admitted=sum(retained[key]['admitted'] for key in requested),
                        deferred=sum(not retained[key]['admitted'] for key in requested))

    @staticmethod
    def _same_requests(records, owner, experiment, comparisons, calculation):
        """Conservative shortcut selector only. _plan still checks every request."""
        previous = {r['comparison']: r for r in records.values()
                    if r['owner'] == owner and r['experiment'] == experiment}
        for plan in comparisons:
            if not isinstance(plan, dict) or not isinstance(plan.get('comparison'), str):
                return False
            old = previous.pop(plan['comparison'], None)
            if old is None or old['scope'] != calculation or any(
                    old[k] != plan.get(k) for k in ('created_at', 'expires_at', 'configurations')):
                return False
        # Fixed source guarantees survive even when absent from a fresh plan.
        return all(key.startswith('source-retained:') for key in previous)

    def _plan(self, records, entries, owner, experiment, comparisons, calculation, owner_entries, checkpoint):
        """Compute the proposed ledger without changing cache or holds."""
        previous = {key: record for key, record in records.items()
                    if record['owner'] == owner and record['experiment'] == experiment}
        # A canonical source guarantee survives baseline changes and
        # housekeeping snapshots. Only explicit source invalidation or its
        # fixed deadline releases it, never a comparison-plan refresh.
        retained = {key: record for key, record in records.items() if key not in previous
                    or record['comparison'].startswith('source-retained:')}
        requested = {}
        for comparison in comparisons:
            checkpoint()
            record = dict(comparison, owner=owner, experiment=experiment, scope=calculation, admitted=False)
            key = digest([owner, experiment, record['comparison']])
            self._validate(key, record)
            if key in requested:
                raise ValueError('Duplicate comparison dependency')
            if record['expires_at'] > time.time():
                requested[key] = record
        # Existing promises lead; new work cannot evict a still-needed seed.
        order = sorted(requested, key=lambda key: (not previous.get(key, {}).get('admitted', False),
                                                   requested[key]['created_at'], key))
        # Account each admitted seed incrementally. Large sweeps must not
        # reconstruct all earlier dependencies for every new configuration.
        allocation = _Allocation(self, retained, entries, owner)
        for key in order:
            checkpoint()
            record = requested[key]
            if key in previous:
                if previous[key]['comparison'].startswith('source-retained:') and record['scope']!=previous[key]['scope']:
                    from jasmine_web.batch.visualiser_sources import SummaryCalculationMismatch
                    raise SummaryCalculationMismatch()
                if (previous[key]['comparison'].startswith('source-retained:')
                        and any(record[k]!=previous[key][k]
                                for k in ('created_at','expires_at','configurations'))):
                    raise SummaryCapacityError('A canonical source guarantee requires reviewed migration')
                record = dict(record, expires_at=min(record['expires_at'], previous[key]['expires_at']))
            if allocation.admit(record,owner_entries):
                record = dict(record, admitted=True)
            elif previous.get(key, {}).get('admitted'):
                raise SummaryCapacityError('Configured summary allowance cannot honour existing dependencies')
            retained[key] = record
        if not self.fits(retained, entries):
            raise SummaryCapacityError('Existing retained summaries exceed the configured allowance')
        return retained, requested

    def preserve(self, owner, experiment, comparison, *, calculation, owner_entries):
        """Admit one verified source without replacing other dependency plans.

        The caller holds the cache lock until raw retirement finishes. A live
        existing promise keeps its earlier deadline; capacity failure leaves all
        existing promises untouched.
        """
        if (not text(owner) or not text(experiment) or not text(calculation)
                or type(owner_entries) is not int or not 1 <= owner_entries <= self.cache.maximum_entries):
            raise ValueError('Invalid summary dependency request')
        records=self.load()
        record=dict(comparison,owner=owner,experiment=experiment,scope=calculation,admitted=True)
        key=digest([owner,experiment,record['comparison']])
        self._validate(key,record)
        if key in records:
            record=dict(record,expires_at=min(record['expires_at'],records[key]['expires_at']))
        self._validate(key,record)
        if record['expires_at']<=time.time():
            raise SummaryCapacityError('Retained summary deadline has expired')
        candidate=dict(records,**{key:record})
        entries=self.cache._entries()
        owned={k:r for k,r in candidate.items() if r['owner']==owner}
        if len(self.configurations(owned))>owner_entries or not self.fits(candidate,entries):
            raise SummaryCapacityError('Configured summary allowance cannot preserve this source')
        self.save(candidate)
        self.cache._evict(entries,holds=candidate)
        return record['expires_at']

    def preserve_many(self, owner, experiment, comparisons, *, calculation, owner_entries, qualification=False,
                      before_save=None):
        """Atomically fund complete canonical sources without renewing any hold.

        The backend verifies every exact seed before entering here. The caller
        owns the cache guard throughout verification, admission and dependent
        file work. A partial owner/capacity failure saves no new promise.
        """
        if (not text(owner) or not text(experiment) or not text(calculation)
                or type(owner_entries) is not int or not 1 <= owner_entries <= self.cache.maximum_entries
                or not isinstance(comparisons,list) or not 1 <= len(comparisons) <= MAX_HOLDS):
            raise ValueError('Invalid complete-source dependency request')
        records=self.load();candidate=dict(records);deadlines=[];seen=set()
        for comparison in comparisons:
            record=dict(comparison,owner=owner,experiment=experiment,scope=calculation,admitted=True)
            key=digest([owner,experiment,record['comparison']])
            self._validate(key,record)
            if key in seen:raise ValueError('Duplicate complete-source dependency')
            seen.add(key)
            if key in records:
                previous=records[key]
                if record['scope']!=previous['scope']:
                    from jasmine_web.batch.visualiser_sources import SummaryCalculationMismatch
                    raise SummaryCalculationMismatch()
                if (record['configurations']!=previous['configurations']
                        or not qualification and any(record[k]!=previous[k] for k in ('created_at','expires_at'))
                        or qualification and record['expires_at']<previous['expires_at']):
                    raise SummaryCapacityError('A canonical summary source changed')
            if record['expires_at']<=time.time():
                raise SummaryCapacityError('Retained summary deadline has expired')
            candidate[key]=record;deadlines.append(record['expires_at'])
        entries=self.cache._entries()
        owned={k:r for k,r in candidate.items() if r['owner']==owner}
        if len(self.configurations(owned))>owner_entries or not self.fits(candidate,entries):
            raise SummaryCapacityError('Configured summary allowance cannot preserve complete sources')
        if before_save is not None:before_save()
        self.save(candidate)
        self.cache._evict(entries,holds=candidate)
        return deadlines

    def invalidate(self, records, owner, configuration=None, *, job=None, attempt=None):
        return {key: record for key, record in records.items()
                if not (record['owner'] == owner and (configuration is None or
                    any(c['configuration'] == configuration and (job is None or
                        c['job'] == job and c['attempt'] == attempt) for c in record['configurations'])))}

    def require_admitted(self, identity, records=None):
        records = self.load() if records is None else records
        admitted = self.units(records)
        wanted = self.units(records, admitted=False)
        key = self.identity_unit(identity)
        if key in wanted and not self.matches(identity, admitted):
            raise SummaryCapacityError('Waiting for summary storage reserved for pending comparisons')
        return self.matches(identity, admitted)

    def before_raw(self, identity, records=None):
        records = self.load() if records is None else records
        admitted = self.require_admitted(identity, records)
        if not records or admitted:
            return
        # Backpressure unrelated misses before expensive CSV parsing when every
        # remaining byte/entry is promised. No summary is silently discarded.
        entries = self.cache._entries()
        size = min(self.cache.maximum_bytes, self.cache.entry_bytes + RECEIPT_BYTES)
        self.cache._evict(entries, size, 1, holds=records, incoming=identity)


class _Allocation:
    """Linear admission accounting, equivalent to protected-only occupancy.

    Unknown seeds keep the full uncompressed worst-case reservation. Only an
    existing verified receipt reduces that reservation to actual stored bytes.
    """
    def __init__(self, holds, records, entries, owner):
        self.holds,self.owner=holds,owner
        self.entries={}
        for _,key,size,receipt in entries:
            identity=receipt['identity'];unit_key=holds.identity_unit(identity)
            if unit_key is not None:
                self.entries.setdefault(unit_key,{}).setdefault(identity.get('execution',{}).get('attempt'),[]).append((key,size))
        self.units={key:set(attempts) for key,attempts in holds.units(records).items()}
        self.configurations=holds.configurations({key:r for key,r in records.items() if r['owner']==owner})
        costs=[self.cost(key,attempts) for key,attempts in self.units.items()]
        self.bytes=sum(cost[0] for cost in costs);self.count=sum(cost[1] for cost in costs)

    def cost(self,key,attempts):
        entries=[item for attempt,items in self.entries.get(key,{}).items() if attempt is not None and attempt in attempts for item in items]
        return (sum(size for _,size in entries),len(entries)) if entries else (self.holds.cache.entry_bytes+RECEIPT_BYTES,1)

    def admit(self,record,owner_entries):
        wanted=self.holds.units({'candidate':dict(record,admitted=True)})
        updates={key:self.units.get(key,set())|set(attempts) for key,attempts in wanted.items()}
        total,count=self.bytes,self.count
        for key,attempts in updates.items():
            old=self.cost(key,self.units[key]) if key in self.units else (0,0)
            new=self.cost(key,attempts)
            total+=new[0]-old[0];count+=new[1]-old[1]
        configs=self.configurations|self.holds.configurations({'candidate':dict(record,admitted=True)})
        if len(configs)>owner_entries or total>self.holds.cache.maximum_bytes or count>self.holds.cache.maximum_entries:
            return False
        self.units.update(updates);self.configurations=configs;self.bytes,self.count=total,count
        return True
