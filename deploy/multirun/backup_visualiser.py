"""(C) Copyright 2026, by Ross Richardson

Capture committed, verified Visualiser summaries/publications while omitting raw
scratch and live processors. Immutable receipts survive inactive restoration.
@author ross richardson
"""
from contextlib import ExitStack,contextmanager
import fcntl
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import time

from .artifacts import ArtifactError
from .backup_files import copy_selected,file_hash,identity,open_file,read_metadata,walk
from .backup_inventory import DiskMap, FileTree, workspace

FORMAT='simpaths.visualiser.retained-backup.v3'
PREVIOUS_FORMAT='simpaths.visualiser.retained-backup.v2'
LEGACY_FORMAT='simpaths.visualiser.retained-backup.v1'
ROOT='execution/visualiser-cache'
LOCK_WAIT_SECONDS=30
EXTRA_MAINTENANCE_SECONDS=300
HEX=re.compile('[a-f0-9]{64}')


@contextmanager
def capture_lock(path,*,seconds=LOCK_WAIT_SECONDS):
    """Wait for brief cache housekeeping without discarding the streamed backup."""
    from jasmine_web.batch.backup_guard import VisualiserBackupBusy
    from jasmine_web.batch.downloads import lock
    deadline=time.monotonic()+seconds
    with ExitStack() as held:
        while True:
            try:
                held.enter_context(lock(path));break
            except BlockingIOError:
                remaining=deadline-time.monotonic()
                if remaining <= 0:
                    raise VisualiserBackupBusy('Waiting for Visualiser maintenance') from None
                time.sleep(min(0.05,remaining))
        yield


class _MaintenanceWait:
    """Share extra waiting time across the maintenance acquisitions of one capture.

    Only wait longer before acquiring any Visualiser lock. Access and summary
    locks are nested under maintenance and keep their normal short timeout.
    """
    def __init__(self, root):
        self.path=root/'maintenance.lock'
        self.remaining=EXTRA_MAINTENANCE_SECONDS

    @contextmanager
    def acquire(self):
        start=time.monotonic()
        with capture_lock(self.path,seconds=LOCK_WAIT_SECONDS+self.remaining):
            extra=max(0,time.monotonic()-start-LOCK_WAIT_SECONDS)
            self.remaining=max(0,self.remaining-extra)
            yield


def _log_maintenance_lock(event, **timing):
    record = dict(event=event, at_us=time.time_ns() // 1000, **timing)
    try:
        print('multirun_backup_visualiser_lock', json.dumps(record), file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass  # Diagnostics must not interrupt a backup if its journal stream closes.


@contextmanager
def _maintenance_lock(state, maintenance):
    from jasmine_web.batch.performance_review import read_control
    try:
        trace = read_control(state)['enabled']
    except (OSError, ValueError, TypeError, KeyError):
        trace = False
    if not trace:
        with maintenance.acquire():
            yield lambda name: None
        return

    started = time.monotonic_ns()
    acquired = None
    phase = 'check_preferences_and_budget'
    phase_start = None
    phases_us = {}
    outcome = 'failed'

    def start_phase(name):
        nonlocal phase, phase_start
        now = time.monotonic_ns()
        phases_us[phase] = (now - phase_start) // 1000
        phase, phase_start = name, now

    try:
        with maintenance.acquire():
            phase_start = acquired = time.monotonic_ns()
            _log_maintenance_lock('acquired', wait_us=(acquired - started) // 1000)
            yield start_phase
        outcome = 'complete'
    finally:
        if acquired is not None:
            end = time.monotonic_ns()
            phases_us[phase] = (end - phase_start) // 1000
            _log_maintenance_lock('released', held_us=(end - acquired) // 1000,
                                  phases_us=phases_us, last_phase=phase, outcome=outcome)


def inventory(root):
    directories, files = DiskMap(), DiskMap()
    for key,info in walk(root):
        if stat.S_ISDIR(info[2]):
            directories.add(key)
        else:
            files[key]=file_hash(root,key,expected_identity=info)
    return FileTree(directories,files)


def checked_hash(root,name,expected):
    actual=file_hash(root,name)
    if actual['sha256']!=expected['sha256'] or ('bytes' in expected and actual['bytes']!=expected['bytes']):
        raise ArtifactError('Retained Visualiser content differs from its receipt')


def _metadata(root,key,record):
    if (record.get('state') not in ('ready','evicted') or not isinstance(record.get('selection'),dict)
            or not isinstance(record.get('backend'),dict)):
        raise ArtifactError('Invalid ready Visualiser provenance')
    keys={key+'/status.json'}
    access=Path(root)/key/'access.json'
    if access.exists():
        value=read_metadata(access)
        if (set(value)!={'at'} or type(value['at']) not in (int,float) or
                not math.isfinite(value['at']) or value['at']<0):
            raise ArtifactError('Invalid Visualiser user access timestamp')
        keys.add(key+'/access.json')
    if record['state']=='evicted':
        at=record.get('evicted_at')
        if record.get('components') or type(at) not in (int,float) or not math.isfinite(at) or at<=0:
            raise ArtifactError('Invalid Visualiser eviction marker')
        return keys
    if record.get('components'):
        if (not isinstance(record['components'],list) or not record['components']
                or any(not isinstance(k,str) or not HEX.fullmatch(k) for k in record['components'])):
            raise ArtifactError('Invalid composite Visualiser dependencies')
        return keys
    return keys


def _payload(root,key,record):
    keys=set()
    if record.get('artifact_hash_format')!='aggregate-json-v1':
        raise ArtifactError('Reprepare legacy Visualiser files before including them in a new backup')
    checked_hash(root,key+'/published.json',dict(sha256=record['artifact_hash']))
    keys.add(key+'/published.json')
    if record.get('index_sha256'):
        index_name=key+'/views/index.json'
        checked_hash(root,index_name,dict(sha256=record['index_sha256']))
        index=read_metadata(root/index_name)
        if (index.get('format')!='simpaths.visualiser.index.v1'
                or index.get('publication')!=record['artifact_hash'] or not isinstance(index.get('sections'),dict)
                or len(index['sections'])>25000):
            raise ArtifactError('Invalid retained chart index')
        keys.add(index_name)
        for section,expected in index['sections'].items():
            if not HEX.fullmatch(section):raise ArtifactError('Invalid retained chart filename')
            name=key+'/views/'+section+'.json';checked_hash(root,name,expected);keys.add(name)
    return keys


def publication(root,key,record):
    keys=_metadata(root,key,record)
    if record['state']=='ready' and not record.get('components'):
        keys.update(_payload(root,key,record))
    return keys


def summary(root,key):
    prefix='summaries/'+key
    receipt=read_metadata(root/(prefix+'/receipt.json'))
    from .visualiser_summary_cache import FORMAT as SUMMARY_FORMAT,canonical,SummaryCache
    from .visualiser_summary_encoding import COMPRESSED,payload,stored,copy_verified
    import hashlib
    if (receipt.get('format') not in (SUMMARY_FORMAT,COMPRESSED) or receipt.get('key')!=key
            or not isinstance(receipt.get('identity'),dict)
            or hashlib.sha256(canonical(receipt['identity'])).hexdigest()!=key
            or type(receipt.get('bytes')) is not int or not 0<receipt['bytes']<=64*1024**2):
        raise ArtifactError('Invalid retained summary identity')
    if receipt['format']==COMPRESSED and (type(receipt.get('stored_bytes')) is not int
            or not 0<receipt['stored_bytes']<receipt['bytes'] or not isinstance(receipt.get('stored_sha256'),str)
            or not HEX.fullmatch(receipt['stored_sha256'])):
        raise ArtifactError('Invalid compressed summary receipt')
    size,digest=stored(receipt)
    checked_hash(root,prefix+'/'+payload(receipt),dict(bytes=size,sha256=digest))
    # Backup verification also proves the bounded decompressed canonical bytes.
    try:copy_verified(SummaryCache,root/prefix,receipt)
    except (OSError,ValueError) as error:raise ArtifactError('Retained summary encoding is corrupt') from error
    return {prefix+'/receipt.json',prefix+'/'+payload(receipt)},receipt['identity']


def known_source(c,queue,owner,attempt,identity=None):
    if c is None:return True  # File-only regression fixtures; production passes its SQL snapshot.
    from psycopg import sql
    row=c.execute(sql.SQL('SELECT identity FROM {} WHERE pool_id=%s AND owner_id=%s AND attempt_id=%s').format(
        sql.Identifier(queue.schema,'visualiser_sources')),(queue.pool_id,owner,attempt)).fetchone()
    return bool(row and (identity is None or row['identity']==identity))


def _pin_ready(path, guard):
    """Read only an established publication under its existing reader lock.

    Never create a lock in a directory being retired. A name may have been
    recycled between opening and flock, so verify the linked inode afterwards.
    On uncertainty release the descriptor before taking maintenance in the
    usual order. No archive bytes have been written at this point.
    """
    with ExitStack() as probe:
        try:
            try:
                job = probe.enter_context(open_file(path, 'job.lock'))
            except ArtifactError:
                # Retirement can unlink an open descriptor before validation.
                # Revalidate the directory and lock under maintenance.
                return None
            fcntl.flock(job, fcntl.LOCK_SH | fcntl.LOCK_NB)
            locked = os.fstat(job.fileno())
            if locked.st_nlink != 1 or not os.path.samestat(locked, (path/'job.lock').lstat()):
                return None
            receipt = path/'status.json'
            version = identity(receipt.lstat())
            record = read_metadata(receipt)
            if record.get('state') != 'ready' or version != identity(receipt.lstat()):
                return None
        except (FileNotFoundError, BlockingIOError):
            return None
        guard.enter_context(probe.pop_all())
        return record, version


def _capture_publications(root,destination,c,queue,stream,result,maintenance):
    """Freeze names and pin one publication at a time.

    Processing, retirement and eviction need exclusive ownership of job.lock.
    Admission can independently replace an eviction marker. Keep maintenance
    for those records, legacy entries and races, and verify the precise ready
    receipt survives metadata capture on the shared-reader path.
    """
    from jasmine_web.batch.downloads import lock
    from jasmine_web.batch.performance_review import read_control
    try:
        trace=read_control(root.parents[1])['enabled']
    except (OSError,ValueError,TypeError,KeyError):
        trace=False
    names,copied,deferred=DiskMap(),DiskMap(),DiskMap()
    count=held=longest=waited=shared_ready=0

    @contextmanager
    def pin():
        nonlocal count,held,longest,waited
        started=time.monotonic_ns()
        acquired=None
        try:
            with maintenance.acquire():
                acquired=time.monotonic_ns()
                yield
        finally:
            if acquired is not None:
                duration=time.monotonic_ns()-acquired
                count+=1
                held+=duration
                longest=max(longest,duration)
                waited+=acquired-started

    def copy(key,keys,*,existing=False):
        if stream is None:
            copy_selected(root/key,destination/key,(name[len(key)+1:] for name in keys),existing=existing)
        else:
            stream.copy_selected(root,'state/'+ROOT,keys)

    def capture_one(key,*,composite=False):
        nonlocal shared_ready
        path=root/key
        with ExitStack() as guard:
            # Recheck deferred comparisons under maintenance after components.
            ready = None if composite else _pin_ready(path, guard)
            with ExitStack() as metadata:
                if ready is not None:
                    shared_ready += 1
                    record, version = ready
                else:
                    metadata.enter_context(pin())
                    try:info=path.lstat()
                    except FileNotFoundError:
                        # A completed retirement between visits is allowed. A
                        # missing receipt in a surviving directory is still fatal.
                        root.stat()
                        return
                    if not stat.S_ISDIR(info.st_mode):raise ArtifactError('Invalid Visualiser publication directory')
                    try:guard.enter_context(lock(path/'job.lock',shared=True))
                    except BlockingIOError:return
                    record=read_metadata(path/'status.json')
                if record.get('state') not in ('ready','evicted'):return
                if record.get('components') and not composite:
                    deferred.add(key)
                    return
                selected=record.get('selection',{})
                if not isinstance(selected.get('jobs'),list) or not selected['jobs']:
                    raise ArtifactError('Missing retained publication source identities')
                if not all(known_source(c,queue,selected.get('owner'),job.get('attempt'),job)
                           for job in selected['jobs']):
                    return
                # Explicit authorised reads may refresh access.json even
                # under a shared job lock. Exclude them only for metadata.
                with capture_lock(path/'access.lock'):
                    keys=_metadata(root,key,record)
                    if any(child not in copied for child in record.get('components',[])):return
                    copy(key,keys)
                    if ready is not None and identity((path/'status.json').lstat()) != version:
                        raise ArtifactError('Visualiser receipt changed during backup')
            if record['state']=='ready' and not record.get('components'):
                copy(key,_payload(root,key,record),existing=True)
            if not record.get('components'):copied.add(key)
            result['evictions' if record['state']=='evicted' else 'publications']+=1

    outcome='failed'
    try:
        with pin(),os.scandir(root) as entries:
            names.add_all(entry.name for entry in entries if HEX.fullmatch(entry.name))
        for key in names:capture_one(key)
        for key in deferred:capture_one(key,composite=True)
        outcome='complete'
    finally:
        if trace and count:
            _log_maintenance_lock('publication_windows', acquisitions=count, shared_ready=shared_ready,
                held_us=held//1000, longest_us=longest//1000, wait_us=waited//1000, outcome=outcome)


@contextmanager
def summary_guard(state, start_phase=lambda phase: None):
    """Pin the summary generation before exporting the online SQL snapshot."""
    from .releases import existing_directory
    root=Path(state)/ROOT
    summaries=root/'summaries'
    if root.is_symlink() or summaries.is_symlink():
        raise ArtifactError('Linked Visualiser summary storage')
    if not summaries.exists():
        yield None
        return
    existing_directory(summaries)
    start_phase('wait_for_summary_lock')
    from jasmine_web.batch.backup_guard import SUMMARY
    from jasmine_web.batch.downloads import lock
    with capture_lock(summaries/'.cache.lock'), ExitStack() as message:
        # A concurrent Storage status read must never add a lock wait or
        # abort capture. The cache lock alone protects the snapshot.
        try:
            message.enter_context(lock(summaries/SUMMARY))
        except BlockingIOError:
            pass
        yield summaries


def _summary_keys(state,summaries,c,queue,keys,start_phase):
    root=Path(state)/ROOT
    count=0
    if summaries is not None:
        start_phase('check_summaries')
        for path in sorted(summaries.iterdir()):
            if not HEX.fullmatch(path.name):continue
            selected,identity=summary(root,path.name)
            attempt=identity.get('execution',{}).get('attempt')
            if known_source(c,queue,identity.get('owner'),attempt):
                keys.add_all(selected);count+=1
        for name in ('.summary-holds.json','.cache-usage.json'):
            if (summaries/name).exists():
                read_metadata(summaries/name);keys.add('summaries/'+name)
    elif (root/'summaries').exists() or (root/'summaries').is_symlink():
        # The cache appeared between taking the guard and exporting SQL.
        # Never read a new generation without its lock.
        from jasmine_web.batch.backup_guard import VisualiserBackupBusy
        raise VisualiserBackupBusy('Summary cache appeared during snapshot')
    if c is not None:
        from .backup_summary_retention import verify as verify_retention
        start_phase('verify_retention')
        checked=verify_retention(c,queue,state)
        if summaries is None and checked['sources']:
            raise ArtifactError('Promised summaries were not pinned at snapshot')
    return count


def capture_summaries(state,staging,c,queue,summaries,*,stream):
    """Caller holds summary_guard from before SQL export until these copies finish."""
    keys=DiskMap()
    count=_summary_keys(state,summaries,c,queue,keys,lambda phase: None)
    saved=None
    if summaries is not None:
        if stream is None:
            saved=staging/'summary-snapshot'
            copy_selected(Path(state)/ROOT,saved,keys)
        else:
            stream.copy_selected(Path(state)/ROOT,'state/'+ROOT,keys)

    # Bind the early files and count to this SQL connection and archive.
    # A caller cannot skip verification by passing a count to capture().
    def finish():
        if summaries is not None and not (Path(state)/ROOT).is_dir():
            raise ArtifactError('Visualiser root disappeared after snapshot')
        return _capture(state,staging/'state',c,queue,stream,count,saved)
    return finish


def capture(state,destination,c=None,queue=None,*,stream=None):
    return _capture(state,destination,c,queue,stream,None,None)


def _capture(state,destination,c,queue,stream,snapshot_count,saved):
    root=Path(state)/ROOT
    result=dict(format=FORMAT,publications=0,summaries=snapshot_count or 0,evictions=0,experiment_views=0)
    if not root.exists():
        if c is not None and snapshot_count is None:
            from .backup_summary_retention import verify as verify_retention
            verify_retention(c,queue,state)
        return result
    if root.is_symlink():raise ArtifactError('Linked Visualiser storage')
    destination=Path(destination)/ROOT
    destination.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with workspace(destination.parent), ExitStack() as guards:
        if stream is None:
            destination.mkdir(mode=0o700)
            if saved is not None:
                if (saved/'summaries').exists():
                    os.rename(saved/'summaries',destination/'summaries')
                saved.rmdir()
        maintenance=_MaintenanceWait(root)
        _capture_publications(root,destination,c,queue,stream,result,maintenance)
        keys=DiskMap()
        start_phase = guards.enter_context(_maintenance_lock(state, maintenance))
        from jasmine_web.batch.visualiser_storage import BUDGET,budget
        if (root/BUDGET).exists():
            budget(root);keys.add(BUDGET)
        from jasmine_web.batch.visualiser_baseline import DIRECTORY,validate
        preferences=root/DIRECTORY
        if preferences.exists():
            if preferences.is_symlink():raise ArtifactError('Linked visualisation preferences')
            for path in sorted(preferences.iterdir()):
                value=validate(read_metadata(path),path.name)
                if c is not None:
                    from psycopg import sql
                    if not c.execute(sql.SQL('SELECT 1 FROM {} WHERE pool_id=%s AND id=%s AND owner_id=%s').format(
                        sql.Identifier(queue.schema,'experiments')),
                        (queue.pool_id,value['experiment'],value['owner'])).fetchone():continue
                keys.add(DIRECTORY+'/'+path.name);result['experiment_views']+=1
        if snapshot_count is None:
            summaries=guards.enter_context(summary_guard(state,start_phase))
            result['summaries']=_summary_keys(state,summaries,c,queue,keys,start_phase)
        start_phase('copy_files' if stream is None else 'stream_files')
        if stream is None:
            copy_selected(root,destination,keys,existing=True)
        else:
            # Publications were already streamed under their individual locks.
            # Keep the remaining metadata pinned through streaming.
            stream.copy_selected(root,'state/'+ROOT,keys)
        start_phase('release_locks')
    if stream is None:verify(Path(destination).parents[1],result)
    return result


def verify(state,expected):
    fields={'format','publications','summaries'}
    if isinstance(expected,dict) and expected.get('format') in (FORMAT,PREVIOUS_FORMAT):fields.add('evictions')
    if isinstance(expected,dict) and expected.get('format')==FORMAT:fields.add('experiment_views')
    if (not isinstance(expected,dict) or set(expected)!=fields
            or expected['format'] not in (FORMAT,PREVIOUS_FORMAT,LEGACY_FORMAT) or any(type(expected[k]) is not int or expected[k]<0
                                                for k in fields-{'format'})):
        raise ArtifactError('Invalid Visualiser backup inventory')
    root=Path(state)/ROOT
    if not root.exists():
        if any(expected[k] for k in fields-{'format'}):raise ArtifactError('Missing retained Visualiser files')
        return
    keys=DiskMap();counts={k:0 for k in fields-{'format'}};records=DiskMap()
    from jasmine_web.batch.visualiser_storage import BUDGET,budget
    from jasmine_web.batch.visualiser_baseline import DIRECTORY,validate
    for path in root.iterdir():
        if path.name=='summaries':continue
        if path.name==DIRECTORY and expected['format']==FORMAT:
            if path.is_symlink():raise ArtifactError('Linked visualisation preferences')
            for preference in path.iterdir():
                validate(read_metadata(preference),preference.name)
                keys.add(DIRECTORY+'/'+preference.name);counts['experiment_views']+=1
            continue
        if path.name==BUDGET and expected['format'] in (FORMAT,PREVIOUS_FORMAT):
            budget(root);keys.add(BUDGET);continue
        if not HEX.fullmatch(path.name):raise ArtifactError('Unexpected Visualiser backup entry')
        record=read_metadata(path/'status.json');records[path.name]=record
        if record['state']=='evicted' and expected['format'] not in (FORMAT,PREVIOUS_FORMAT):
            raise ArtifactError('Legacy backup cannot contain Visualiser eviction markers')
        keys.add_all(publication(root,path.name,record))
        counts['evictions' if record['state']=='evicted' else 'publications']+=1
    for record in records.values():
        if any(k not in records for k in record.get('components',[])):
            raise ArtifactError('Missing retained composite component')
    summaries=root/'summaries'
    if summaries.exists():
        for path in summaries.iterdir():
            if path.name in ('.summary-holds.json','.cache-usage.json'):
                read_metadata(path);keys.add('summaries/'+path.name);continue
            if not HEX.fullmatch(path.name):raise ArtifactError('Unexpected summary backup entry')
            selected,_=summary(root,path.name);keys.add_all(selected);counts['summaries']+=1
    actual=0
    for key,info in walk(root):
        if stat.S_ISREG(info[2]):
            if key not in keys: raise ArtifactError('Unexpected file in retained Visualiser inventory')
            actual+=1
    if actual!=len(keys) or any(counts[k]!=expected[k] for k in counts):
        raise ArtifactError('Retained Visualiser inventory differs')
