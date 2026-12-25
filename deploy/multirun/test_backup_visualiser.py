"""(C) Copyright 2026, by Ross Richardson

Verified retained-summary/chart backup selection, corruption guards, and native
offline/online restoration after routine raw expiry. No scientific simulations.
@author ross richardson
"""
import asyncio
from contextlib import contextmanager,redirect_stderr
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from deploy._workflow import frontend_path
sys.path.insert(0,str(frontend_path()))
sys.path.insert(0,str(frontend_path()/'tests/batch'))
from . import backup_visualiser as archive
from . import backup,backup_live
from .artifacts import ArtifactError
from .releases import atomic_json
from .visualiser_summary_cache import SummaryCache
from .test_backup import DSN
from jasmine_web.batch.downloads import lock


class LiveRawOnlySelectionTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.state=Path(temporary.name)
        self.base=self.state/'execution/batch-fictional'
        self.csv=self.base/'work/output/run_1/csv'
        for directory in (self.state/'execution',self.base,self.base/'work',self.base/'work/output',self.csv.parent,self.csv):
            directory.mkdir(mode=0o700)
        (self.csv/'Person.csv').write_bytes(b'fictional person output')
        (self.csv/'BenefitUnit.csv').write_bytes(b'fictional benefit output')
        (self.base/'work/output/run_1/input').mkdir(mode=0o700)
        (self.base/'work/output/run_1/input/options.txt').write_text('fictional options')
        atomic_json(self.base/'identity.json',dict(fictional=True))
        self.attempt=dict(id='attempt',experiment_id='12345678-0000-4000-8000-000000000001',execution_key='batch-fictional',outcome='success',specification={},
                          requested_at=1,deleted_at=None,deletion_reason='raw_only',retention_state='deleting')
        self.expected=self.catalogue(None,None)

    def catalogue(self,lease,work):
        digest=hashlib.sha256()
        for path in sorted(self.csv.iterdir()):digest.update(path.read_bytes())
        return [dict(seed='606',fingerprint=digest.hexdigest())]

    def selected(self):
        def rows(c,queue,query,tables,args=()):
            if tables[0]=='repetitions':
                return [dict(actual_seed=row['seed'],output_fingerprint=row['fingerprint']) for row in self.expected]
            return []
        with patch.object(backup_live,'rows',side_effect=rows), \
             patch.object(backup_live,'finished_attempts',return_value=[self.attempt]), \
             patch('deploy.multirun.backup_output_receipts._result_configuration',return_value=
                   SimpleNamespace(as_dict=lambda:dict(seed_plan=dict(seeds=['606'])))), \
             patch('deploy.multirun.backup_output_receipts._catalogue_outputs',
                   side_effect=lambda *args,**kwargs:self.catalogue(None,None)):
            # This selection fixture supplies a confirmed successful lease and
            # trusted seed receipts; the real retained-byte verifier still runs.
            lease=SimpleNamespace(phase='finished',configuration_id='baseline')
            return backup_live.selected_files(None,SimpleNamespace(_lease=lambda *args:lease),self.state)[0]

    def test_pending_raw_only_keeps_raw_recovery_files_when_summaries_are_absent(self):
        keys=self.selected()
        self.assertIn('execution/batch-fictional/work/output/run_1/csv/Person.csv',keys)
        self.assertIn('execution/batch-fictional/work/output/run_1/csv/BenefitUnit.csv',keys)
        self.assertIn('execution/batch-fictional/work/output/run_1/input/options.txt',keys)
        self.assertFalse((self.state/archive.ROOT/'summaries').exists())

    def test_pending_raw_only_uses_the_normal_recorded_output_integrity_check(self):
        (self.csv/'Person.csv').write_bytes(b'changed after scientific receipt')
        with self.assertRaisesRegex(ArtifactError,'PostgreSQL receipts'):self.selected()

    def test_pending_raw_only_missing_output_or_workspace_fails_closed(self):
        shutil.rmtree(self.base/'work/output')
        with self.assertRaisesRegex(ArtifactError,'Pending raw-only output is missing'):self.selected()
        shutil.rmtree(self.base)
        with self.assertRaisesRegex(ArtifactError,'Pending raw-only output is missing'):self.selected()

    def test_full_requested_and_expiry_deletions_keep_their_existing_omission(self):
        shutil.rmtree(self.base/'work/output')
        for reason in ('requested','expiry'):
            with self.subTest(reason=reason):
                self.attempt['deletion_reason']=reason
                self.assertFalse(any('/work/output/' in key for key in self.selected()))
        self.attempt.update(deletion_reason='raw_only',deleted_at=2)
        self.assertFalse(any('/work/output/' in key for key in self.selected()))


class VisualiserBackupFilesTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name);self.state=self.root/'state';self.state.mkdir(mode=0o700)
        self.cache=self.state/archive.ROOT;self.cache.mkdir(mode=0o700,parents=True)
        self.key='a'*64;folder=self.cache/self.key;folder.mkdir(mode=0o700)
        body=b'{"fictional":"approved aggregate"}'
        (folder/'published.json').write_bytes(body)
        self.record=dict(state='ready',backend={'revision':'fictional'},expires_at=2000000000,
            artifact_hash_format='aggregate-json-v1',artifact_hash=hashlib.sha256(body).hexdigest(),
            selection=dict(owner='alice',jobs=[dict(attempt=str(uuid4()))]))
        atomic_json(folder/'status.json',self.record)
        self.summary=SummaryCache(self.cache/'summaries')
        self.identity=dict(owner='alice',configuration='baseline',execution={'attempt':str(uuid4())})
        source=self.root/'summary.json';source.write_bytes(b'[{"metric_value":1}]');source.chmod(0o600)
        with self.summary.entry(self.identity) as entry:
            entry.publish(source);self.summary_key=entry.key
        self.target=self.root/'backup-state';self.target.mkdir(mode=0o700)

    def capture(self):
        return archive.capture(self.state,self.target)

    def test_summary_publication_receipts_and_only_committed_data_are_copied(self):
        work=self.cache/self.key/'private';work.mkdir();(work/'person.csv').write_text('PRIVATE')
        pending=self.cache/'summaries/.pending-incomplete';pending.mkdir();(pending/'metrics.json').write_text('partial')
        record=self.capture();self.assertEqual((record['summaries'],record['publications']),(1,1))
        archive.verify(self.target,record)
        self.assertFalse((self.target/archive.ROOT/self.key/'private').exists())
        self.assertFalse((self.target/archive.ROOT/'summaries/.pending-incomplete').exists())
        restored=SummaryCache(self.target/archive.ROOT/'summaries')
        with restored.entry(self.identity) as entry:self.assertTrue(entry.restore(self.root/'restored.json'))
        self.assertEqual((self.root/'restored.json').read_bytes(),b'[{"metric_value":1}]')
        self.assertEqual(json.loads((self.target/archive.ROOT/self.key/'status.json').read_text())['expires_at'],2000000000)

    def test_raw_only_summary_holds_and_original_deadline_survive_file_backup_restoration(self):
        from .visualiser_summary_holds import STATE,canonical,scope
        identity=dict(self.identity,seed='606',execution=dict(self.identity['execution'],job='baseline-job'),
                      calculation={'runner.cjs':'a'*64,'calculation.cjs':'b'*64},node='v22.test')
        source=self.root/'summary.json'
        with self.summary.entry(identity) as entry:self.assertTrue(entry.publish(source))
        created=time.time()-60;deadline=created+7*86400
        plan=dict(comparison=hashlib.sha256(canonical(['retained','baseline-job'])).hexdigest(),
            created_at=created,expires_at=deadline,configurations=[dict(configuration=identity['configuration'],
                job='baseline-job',attempt=identity['execution']['attempt'],seeds=['606'])])
        self.assertEqual(self.summary.holds.replace('alice','experiment',[plan],calculation=scope(identity),owner_entries=2),
                         dict(admitted=1,deferred=0))
        original=(self.summary.root/STATE).read_bytes()
        record=self.capture();archive.verify(self.target,record)
        restored=SummaryCache(self.target/archive.ROOT/'summaries')
        self.assertEqual((restored.root/STATE).read_bytes(),original)
        self.assertEqual(restored.verify_retained([identity]),dict(seeds=1))
        self.assertEqual(next(iter(restored.holds.load().values()))['expires_at'],deadline)
        self.assertEqual(json.loads((self.target/archive.ROOT/self.key/'status.json').read_text())['expires_at'],2000000000)

    def test_active_shared_reader_does_not_prevent_backup(self):
        with lock(self.cache/self.key/'job.lock',shared=True):
            self.assertEqual(self.capture()['publications'],1)

    def test_lock_timing_follows_performance_review_and_covers_failed_capture(self):
        from jasmine_web.batch.performance_review import set_control
        journal = io.StringIO()
        with redirect_stderr(journal):
            self.capture()
        self.assertEqual(journal.getvalue(), '')
        set_control(self.state, True)
        self.target=self.root/'corrupt-backup-state'
        (self.cache/self.key/'published.json').write_bytes(b'corrupt')
        with redirect_stderr(journal), self.assertRaises(ArtifactError):
            self.capture()
        rows = [json.loads(line.removeprefix('multirun_backup_visualiser_lock '))
                for line in journal.getvalue().splitlines()]
        self.assertEqual([r['event'] for r in rows],['publication_windows'])
        self.assertEqual(rows[0]['outcome'],'failed')
        # The first capture established job.lock. Only name enumeration
        # needs maintenance on the second visit to this ready publication.
        self.assertEqual(rows[0]['acquisitions'],1)
        self.assertEqual(rows[0]['shared_ready'],1)
        self.assertGreaterEqual(rows[0]['held_us'],rows[0]['longest_us'])
        self.assertGreaterEqual(rows[0]['wait_us'],0)
        with lock(self.cache/'maintenance.lock'):
            pass

    def test_lock_timing_does_not_report_acquisition_on_timeout(self):
        from jasmine_web.batch.backup_guard import VisualiserBackupBusy
        from jasmine_web.batch.performance_review import set_control
        set_control(self.state, True)
        journal = io.StringIO()
        original = archive.capture_lock
        with (redirect_stderr(journal), lock(self.cache/'maintenance.lock'),
              patch.object(archive, 'capture_lock', lambda path, **kwargs: original(path, seconds=0)),
              self.assertRaises(VisualiserBackupBusy)):
            self.capture()
        self.assertEqual(journal.getvalue(), '')

    def test_bulk_streaming_releases_maintenance_and_retains_the_job_lock(self):
        from jasmine_web.batch.performance_review import set_control
        set_control(self.state, True)
        path = self.cache/'maintenance.lock'
        events = []
        release = {}
        def log(event, **timing):
            if event == 'released':
                with lock(path):
                    pass
                release.update(timing)
            events.append(event)
        def copy(root, destination, keys):
            job=self.cache/self.key/'job.lock'
            access=job.parent/'access.lock'
            if self.key+'/published.json' in keys:
                with self.assertRaises(BlockingIOError), lock(job):
                    pass
                with lock(path),lock(access),lock(job,shared=True):
                    events.append('payload')
            elif self.key+'/status.json' in keys:
                for held in (job,path,access):
                    with self.assertRaises(BlockingIOError),lock(held):pass
                events.append('receipt')
            else:
                with self.assertRaises(BlockingIOError),lock(path):pass
                with self.assertRaises(BlockingIOError),lock(self.cache/'summaries/.cache.lock'):pass
                with lock(job):events.append('remaining')
        with patch.object(archive, '_log_maintenance_lock', side_effect=log):
            archive.capture(self.state, self.target, stream=SimpleNamespace(copy_selected=copy))
        self.assertEqual(events, ['receipt','payload','publication_windows','acquired','remaining','released'])
        self.assertEqual(release['outcome'], 'complete')
        self.assertEqual(release['last_phase'], 'release_locks')
        phases = release['phases_us']
        self.assertEqual(list(phases), ['check_preferences_and_budget',
                                        'wait_for_summary_lock', 'check_summaries', 'stream_files', 'release_locks'])
        # Durations are rounded down individually to whole microseconds.
        self.assertIn(release['held_us'] - sum(phases.values()), range(len(phases)))

    def test_failed_stream_reports_its_phase_without_logging_private_error_detail(self):
        from jasmine_web.batch.performance_review import set_control
        set_control(self.state, True)
        def fail_copy(root,destination,keys):
            if any(k.startswith(self.key+'/') for k in keys):return
            raise OSError('private diagnostic')
        journal = io.StringIO()
        with redirect_stderr(journal), self.assertRaisesRegex(OSError, 'private diagnostic'):
            archive.capture(self.state, self.target, stream=SimpleNamespace(copy_selected=fail_copy))
        self.assertNotIn('private diagnostic', journal.getvalue())
        release = json.loads(journal.getvalue().splitlines()[-1].removeprefix('multirun_backup_visualiser_lock '))
        self.assertEqual((release['event'], release['outcome'], release['last_phase']),
                         ('released', 'failed', 'stream_files'))
        self.assertIn('check_summaries', release['phases_us'])
        self.assertIn('stream_files', release['phases_us'])
        self.assertNotIn('release_locks', release['phases_us'])

    def test_brief_maintenance_and_summary_locks_are_waited_out(self):
        for path in (self.cache/'maintenance.lock',self.cache/'summaries/.cache.lock'):
            with self.subTest(lock=path.name):
                entered=threading.Event();release=threading.Event()
                def housekeeping():
                    with lock(path):entered.set();release.wait(3)
                worker=threading.Thread(target=housekeeping);worker.start()
                try:
                    self.assertTrue(entered.wait(2))
                    original_sleep=time.sleep
                    def pause(seconds):release.set();original_sleep(min(seconds,0.01))
                    destination=self.root/uuid4().hex;destination.mkdir(mode=0o700)
                    with patch.object(archive.time,'sleep',side_effect=pause):
                        result=archive.capture(self.state,destination)
                    archive.verify(destination,result)
                    self.assertEqual((result['publications'],result['summaries']),(1,1))
                finally:release.set();worker.join(3)

    def test_maintenance_wait_budget_is_shared_and_only_charges_excess_wait(self):
        now=0
        waits=iter([10,80,270,40,20])
        allowances=[]
        @contextmanager
        def simulated(path,*,seconds):
            nonlocal now
            allowances.append(seconds)
            now+=next(waits)
            yield
        with patch.object(archive,'capture_lock',simulated), patch.object(archive,'time',SimpleNamespace(monotonic=lambda:now)):
            wait=archive._MaintenanceWait(self.cache)
            for _ in range(5):
                with wait.acquire():
                    now+=2000  # Actual copying never consumes the extra wait allowance.
            self.assertEqual(allowances,[330,330,280,40,30])
            self.assertEqual(archive._MaintenanceWait(self.cache).remaining,300)

    def test_capture_shares_one_maintenance_allowance_and_keeps_nested_lock_limits(self):
        original=archive.capture_lock
        calls=[]
        elapsed=0
        @contextmanager
        def observed(path,*,seconds=archive.LOCK_WAIT_SECONDS):
            nonlocal elapsed
            calls.append((path.name,seconds))
            if path.name=='maintenance.lock':
                elapsed+=50
            with original(path,seconds=seconds):
                yield
        with patch.object(archive,'capture_lock',observed), patch.object(archive.time,'monotonic',lambda:elapsed):
            record=self.capture()
        self.assertEqual(calls,[('maintenance.lock',330),('maintenance.lock',310),
                                ('access.lock',30),('maintenance.lock',290),('.cache.lock',30)])
        archive.verify(self.target,record)

    def test_maintenance_stall_after_streaming_does_not_restart_or_duplicate_payload(self):
        from contextlib import ExitStack
        other='b'*64
        shutil.copytree(self.cache/self.key,self.cache/other)
        copies=[]
        elapsed=0
        with ExitStack() as blocker:
            def stream(root, prefix, keys):
                selected=list(keys)
                copies.extend(selected)
                if elapsed==0 and any(k.endswith('/published.json') for k in selected):
                    blocker.enter_context(lock(self.cache/'maintenance.lock'))
            def pause(seconds):
                nonlocal elapsed
                elapsed+=seconds
                if elapsed>=45:
                    blocker.close()
            with patch.object(archive.time,'monotonic',lambda:elapsed), patch.object(archive.time,'sleep',pause):
                result=archive.capture(self.state,self.target,stream=SimpleNamespace(copy_selected=stream))
        self.assertGreaterEqual(elapsed,45)
        self.assertEqual(result['publications'],2)
        for key in (self.key,other):
            self.assertEqual(copies.count(key+'/published.json'),1)
            self.assertEqual(copies.count(key+'/status.json'),1)

    def test_exhausted_extra_wait_fails_closed_without_skipping_the_busy_publication(self):
        from jasmine_web.batch.backup_guard import VisualiserBackupBusy
        elapsed=0
        def advance(seconds):
            nonlocal elapsed
            elapsed+=seconds
        with (lock(self.cache/'maintenance.lock'),patch.object(archive.time,'monotonic',lambda:elapsed),
                patch.object(archive.time,'sleep',advance),self.assertRaises(VisualiserBackupBusy)):
            self.capture()
        self.assertAlmostEqual(elapsed,330)
        self.assertFalse((self.target/archive.ROOT/self.key/'published.json').exists())
        with lock(self.cache/'maintenance.lock'):
            pass

    def test_cache_lock_wait_remains_bounded(self):
        from jasmine_web.batch.backup_guard import VisualiserBackupBusy
        with lock(self.cache/'maintenance.lock'):
            with self.assertRaises(VisualiserBackupBusy):
                with archive.capture_lock(self.cache/'maintenance.lock',seconds=0):pass

    def test_existing_ready_publications_continue_during_global_maintenance(self):
        from contextlib import ExitStack
        with lock(self.cache/self.key/'job.lock'):
            pass
        for i in range(23):
            shutil.copytree(self.cache/self.key,self.cache/f'{i:064x}')
        seen=set()
        original=archive.copy_selected
        with ExitStack() as busy:
            def copy(source,dest,keys,**options):
                if source==self.cache:
                    self.assertEqual(len(seen),24)
                    with self.assertRaises(BlockingIOError),lock(self.cache/'maintenance.lock'):
                        pass
                else:
                    with self.assertRaises(BlockingIOError),lock(source/'job.lock'):
                        pass
                    if options.get('existing'):
                        self.assertNotIn(source.name,seen)
                        seen.add(source.name)
                        if len(seen)==1:
                            busy.enter_context(lock(self.cache/'maintenance.lock'))
                        elif len(seen)==24:
                            busy.close()
                    else:
                        with self.assertRaises(BlockingIOError),lock(source/'access.lock'):
                            pass
                return original(source,dest,keys,**options)
            with patch.object(archive,'copy_selected',copy),patch.object(archive.time,'sleep',
                    side_effect=AssertionError('Unnecessary maintenance wait')):
                result=self.capture()
        self.assertEqual(result['publications'],24)
        archive.verify(self.target,result)

    def test_replaced_job_lock_rechecked_under_maintenance(self):
        path=self.cache/self.key
        with lock(path/'job.lock'):
            pass
        original=archive.open_file
        def replaced(root,key):
            fd=original(root,key)
            (path/'job.lock').unlink()
            with lock(path/'job.lock'):
                atomic_json(path/'status.json',dict(self.record,state='evicted',evicted_at=1))
            return fd
        def copy(root,prefix,keys):
            if self.key+'/status.json' in keys:
                with self.assertRaises(BlockingIOError),lock(path/'job.lock'):
                    pass
                with self.assertRaises(BlockingIOError),lock(self.cache/'maintenance.lock'):
                    pass
        with patch.object(archive,'open_file',replaced):
            result=archive.capture(self.state,self.target,stream=SimpleNamespace(copy_selected=copy))
        self.assertEqual((result['publications'],result['evictions']),(0,1))

    def test_retired_during_job_open_does_not_recreate_directory(self):
        path=self.cache/self.key
        with lock(path/'job.lock'):
            pass
        original=archive.open_file
        def retired(root,key):
            fd=original(root,key)
            with lock(path/'job.lock'):
                shutil.rmtree(path)
            return fd
        with patch.object(archive,'open_file',retired):
            result=self.capture()
        self.assertEqual(result['publications'],0)
        self.assertFalse(path.exists())

    def test_existing_job_lock_cannot_mask_missing_status(self):
        with lock(self.cache/self.key/'job.lock'):
            pass
        (self.cache/self.key/'status.json').unlink()
        with self.assertRaises(FileNotFoundError):
            self.capture()

    def test_changed_receipt_before_writing_rechecked_under_maintenance(self):
        path=self.cache/self.key
        with lock(path/'job.lock'):
            pass
        original=archive.read_metadata
        def change(file):
            result=original(file)
            if file==path/'status.json' and result['state']=='ready':
                atomic_json(file,dict(result,state='evicted',evicted_at=1))
            return result
        with patch.object(archive,'read_metadata',change):
            result=self.capture()
        self.assertEqual((result['publications'],result['evictions']),(0,1))
        self.assertFalse((self.target/archive.ROOT/self.key/'published.json').exists())

    def test_replaced_receipt_during_stream_aborts_without_replay(self):
        path=self.cache/self.key
        with lock(path/'job.lock'):
            pass
        copies=[]
        def change(root,prefix,keys):
            copies.extend(keys)
            atomic_json(path/'status.json',dict(self.record,state='queued'))
        with self.assertRaisesRegex(ArtifactError,'receipt changed'):
            archive.capture(self.state,self.target,stream=SimpleNamespace(copy_selected=change))
        self.assertEqual(copies,[self.key+'/status.json'])
        with lock(path/'job.lock'),lock(path/'access.lock'),lock(self.cache/'maintenance.lock'):
            pass

    def test_evicted_entry_releases_reader_before_waiting_for_maintenance(self):
        path=self.cache/self.key
        with lock(path/'job.lock'):
            atomic_json(path/'status.json',dict(self.record,state='evicted',evicted_at=1))
        original=archive._MaintenanceWait.acquire
        calls=[]
        @contextmanager
        def observe(wait):
            with lock(path/'job.lock'):
                calls.append('free')
            with original(wait):
                yield
        with patch.object(archive._MaintenanceWait,'acquire',observe):
            result=self.capture()
        self.assertEqual(result['evictions'],1)
        self.assertEqual(len(calls),3)

    def test_ready_publication_still_requires_authorised_snapshot(self):
        with lock(self.cache/self.key/'job.lock'):
            pass
        with patch.object(archive,'known_source',return_value=False) as check:
            result=self.capture()
        self.assertEqual(result['publications'],0)
        self.assertEqual(result['summaries'],0)
        self.assertGreaterEqual(check.call_count,2)

    def test_existing_job_lock_symlink_rejected(self):
        path=self.cache/self.key
        (path/'job.lock').symlink_to(path/'status.json')
        with self.assertRaises((OSError,ArtifactError)):
            self.capture()

    def test_ready_stream_failure_cannot_be_mistaken_for_a_busy_job(self):
        path=self.cache/self.key
        with lock(path/'job.lock'):
            pass
        def fail(root,prefix,keys):
            raise BlockingIOError('stream stopped')
        with self.assertRaisesRegex(BlockingIOError,'stream stopped'):
            archive.capture(self.state,self.target,stream=SimpleNamespace(copy_selected=fail))
        with lock(path/'job.lock'),lock(path/'access.lock'):
            pass

    def test_busy_processor_is_omitted_instead_of_copying_partial_publication(self):
        with lock(self.cache/self.key/'job.lock'):
            record=self.capture()
        self.assertEqual(record['publications'],0);self.assertEqual(record['summaries'],1)

    def test_directory_capture_uses_one_job_lock_even_with_many_skipped_records(self):
        for i in range(48):
            folder=self.cache/f'{i:064x}'
            folder.mkdir(mode=0o700)
            atomic_json(folder/'status.json',dict(state='processing'))
        other=self.cache/('b'*64)
        shutil.copytree(self.cache/self.key,other)
        live=set()
        original=archive.copy_selected

        @contextmanager
        def tracked(path,**options):
            with lock(path,**options) as fd:
                if path.name!='job.lock':
                    yield fd
                    return
                self.assertFalse(live)
                self.assertTrue(options['shared'])
                live.add(path.parent)
                try:yield fd
                finally:live.remove(path.parent)

        def copy(source,*args,**kwargs):
            self.assertEqual(live,set() if source==self.cache else {source})
            return original(source,*args,**kwargs)

        with patch('jasmine_web.batch.downloads.lock',tracked),patch.object(archive,'copy_selected',copy):
            result=self.capture()
        self.assertEqual(result['publications'],2)
        self.assertFalse(live)
        archive.verify(self.target,result)

    def test_composite_requires_every_copied_component_even_if_a_writer_is_busy(self):
        other='b'*64
        composite='0'*64
        shutil.copytree(self.cache/self.key,self.cache/other)
        (self.cache/composite).mkdir(mode=0o700)
        atomic_json(self.cache/composite/'status.json',dict(self.record,components=[self.key,other]))
        with lock(self.cache/other/'job.lock'):
            partial=self.capture()
        self.assertEqual(partial['publications'],1)
        self.assertFalse((self.target/archive.ROOT/composite).exists())
        archive.verify(self.target,partial)
        complete=self.root/'complete'
        result=archive.capture(self.state,complete)
        self.assertEqual(result['publications'],3)
        archive.verify(complete,result)

    def test_deferred_composite_rechecks_receipt_after_relocking(self):
        composite='0'*64
        folder=self.cache/composite
        folder.mkdir(mode=0o700)
        atomic_json(folder/'status.json',dict(self.record,components=[self.key]))
        acquisitions=[]
        @contextmanager
        def changed(path,**options):
            if path==folder/'job.lock':
                if acquisitions:
                    with lock(path):
                        atomic_json(folder/'status.json',dict(self.record,components=['f'*64]))
                acquisitions.append(path)
            with lock(path,**options) as fd:yield fd
        with patch('jasmine_web.batch.downloads.lock',changed):
            result=self.capture()
        self.assertEqual(len(acquisitions),2)
        self.assertEqual(result['publications'],1)
        self.assertFalse((self.target/archive.ROOT/composite).exists())
        archive.verify(self.target,result)

    def test_stream_write_error_is_never_treated_as_a_busy_job_lock(self):
        def fail(root,destination,keys):
            if self.key+'/status.json' in keys:raise BlockingIOError('writer failed')
        with self.assertRaisesRegex(BlockingIOError,'writer failed'):
            archive.capture(self.state,self.target,stream=SimpleNamespace(copy_selected=fail))
        with lock(self.cache/self.key/'job.lock'),lock(self.cache/'maintenance.lock'):
            pass

    def test_other_publications_can_retire_or_arrive_during_copy(self):
        other='b'*64
        late='c'*64
        shutil.copytree(self.cache/self.key,self.cache/other)
        original=archive.copy_selected
        def copy(source,*args,**kw):
            if source==self.cache/self.key and kw.get('existing'):
                with lock(self.cache/'maintenance.lock'),lock(self.cache/other/'job.lock'):
                    shutil.rmtree(self.cache/other)
                    shutil.copytree(self.cache/self.key,self.cache/late)
                with self.assertRaises(BlockingIOError),lock(source/'job.lock'):pass
            return original(source,*args,**kw)
        with patch.object(archive,'copy_selected',copy):
            result=self.capture()
        self.assertTrue((self.cache/late).exists())
        self.assertEqual(result['publications'],1)
        self.assertFalse((self.target/archive.ROOT/late).exists())
        archive.verify(self.target,result)

    def test_missing_status_in_existing_directory_is_not_retirement(self):
        (self.cache/self.key/'status.json').unlink()
        with self.assertRaises(FileNotFoundError):self.capture()

    def test_bulk_write_failure_releases_job_and_does_not_publish(self):
        def fail(root,destination,keys):
            if self.key+'/published.json' in keys:raise BlockingIOError('stream unavailable')
        with self.assertRaisesRegex(BlockingIOError,'stream unavailable'):
            archive.capture(self.state,self.target,stream=SimpleNamespace(copy_selected=fail))
        with lock(self.cache/self.key/'job.lock'),lock(self.cache/'maintenance.lock'):pass

    def test_corrupt_summary_is_rejected(self):
        (self.summary.root/self.summary_key/'metrics.json').write_bytes(b'corrupt')
        with self.assertRaisesRegex(ArtifactError,'receipt'):self.capture()

    def test_corrupt_publication_is_rejected(self):
        (self.cache/self.key/'published.json').write_bytes(b'corrupt')
        with self.assertRaisesRegex(ArtifactError,'receipt'):self.capture()

    def test_unknown_snapshot_sources_are_not_included(self):
        with patch.object(archive,'known_source',return_value=False):
            record=self.capture()
        self.assertEqual((record['publications'],record['summaries']),(0,0))

    def test_chart_index_and_every_section_are_verified(self):
        views=self.cache/self.key/'views';views.mkdir(mode=0o700)
        section='b'*64;content=b'[{"fictional":1}]'
        (views/(section+'.json')).write_bytes(content)
        index=dict(format='simpaths.visualiser.index.v1',publication=self.record['artifact_hash'],
            catalogue={},sections={section:dict(bytes=len(content),sha256=hashlib.sha256(content).hexdigest())})
        atomic_json(views/'index.json',index)
        self.record['index_sha256']=hashlib.sha256((views/'index.json').read_bytes()).hexdigest()
        atomic_json(self.cache/self.key/'status.json',self.record)
        record=self.capture();archive.verify(self.target,record)
        (self.target/archive.ROOT/self.key/'views'/(section+'.json')).write_bytes(b'changed')
        with self.assertRaisesRegex(ArtifactError,'receipt'):archive.verify(self.target,record)

    def test_unexpected_restored_files_are_rejected(self):
        record=self.capture()
        (self.target/archive.ROOT/self.key/'raw.csv').write_bytes(b'private')
        with self.assertRaisesRegex(ArtifactError,'inventory'):archive.verify(self.target,record)

    def test_linked_metrics_are_not_followed(self):
        metrics=self.summary.root/self.summary_key/'metrics.json';metrics.unlink()
        metrics.symlink_to(self.root/'summary.json')
        with self.assertRaises((ArtifactError,OSError)):self.capture()

    def test_eviction_markers_budget_controls_and_user_access_survive_capture(self):
        from jasmine_web.batch.visualiser_storage import BUDGET,FORMAT,budget
        self.record.update(state='evicted',evicted_at=time.time())
        atomic_json(self.cache/self.key/'status.json',self.record)
        # Also exercise recovery of marker-first eviction interrupted before
        # deletion: the stale finished payload must not enter a new backup.
        atomic_json(self.cache/self.key/'access.json',dict(at=time.time()-4*86400))
        control=dict(format=FORMAT,initial_bytes=64*1024**2,capacity_bytes=80*1024**2,
            maximum_bytes=128*1024**2,summary_bytes=2*1024**2,summary_maximum_bytes=4*1024**2,growths=1)
        atomic_json(self.cache/BUDGET,control)
        record=self.capture();archive.verify(self.target,record)
        self.assertEqual((record['publications'],record['evictions'],record['summaries']),(0,1,1))
        restored=self.target/archive.ROOT
        self.assertEqual(budget(restored),control)
        self.assertEqual(json.loads((restored/self.key/'status.json').read_text())['state'],'evicted')
        self.assertTrue((restored/self.key/'access.json').exists())
        self.assertFalse((restored/self.key/'published.json').exists())

    def test_existing_v1_retained_backup_inventory_still_verifies(self):
        record=self.capture();record.pop('evictions');record.pop('experiment_views');record['format']=archive.LEGACY_FORMAT
        archive.verify(self.target,record)

    def test_visualisation_baseline_preferences_are_checked_and_preserved_independently(self):
        from jasmine_web.batch.visualiser_baseline import save,selected,DIRECTORY
        experiment=dict(id='experiment-alice',owner_id='alice',specification=dict(baseline=None,
            run_sets=[dict(id='first'),dict(id='second')]))
        save(self.cache,experiment,'second')
        record=self.capture();self.assertEqual(record['experiment_views'],1)
        self.assertEqual(selected(self.target/archive.ROOT,experiment),'second')
        self.assertIsNone(experiment['specification']['baseline'])
        file=next((self.target/archive.ROOT/DIRECTORY).iterdir())
        value=json.loads(file.read_text());value['owner']='bob';atomic_json(file,value)
        with self.assertRaises(ValueError):archive.verify(self.target,record)

    def test_existing_v2_retained_backup_inventory_still_verifies(self):
        record=self.capture();record.pop('experiment_views');record['format']=archive.PREVIOUS_FORMAT
        archive.verify(self.target,record)


@unittest.skipUnless(DSN,'Use the disposable native PostgreSQL proof')
class NativeVisualiserRestoreTests(unittest.TestCase):
    def setUp(self):
        from .test_backup import BackupRestoreTests
        self.f=BackupRestoreTests();self.f.setUp();self.addCleanup(self.f.doCleanups)

    def service(self,queue,state):
        from jasmine_web.batch.access import Access
        from jasmine_web.batch.datasets import Datasets
        from jasmine_web.batch.local_executor import LocalExecutor
        from jasmine_web.batch.results import Results
        from jasmine_web.batch.submission_service import Submissions
        from jasmine_web.batch.visualiser import Visualiser
        from jasmine_web.batch.policy import Resources
        from .browser_model import BrowserModel
        from .queue_adapter import result_catalogue,result_name
        from .releases import ReleaseRegistry
        from test_visualiser import Backend
        access=Access(queue,self.f.secret,self.f.deliver)
        executor=LocalExecutor(state/'execution');queue.bind_executor(executor.identity())
        service=Submissions(access,Datasets(queue,state/'uploads',reserve_bytes=1),
                            BrowserModel(ReleaseRegistry(state).inventory()))
        service.results=Results(service,executor,result_catalogue,name=result_name)
        backend=Backend();backend.root=executor.root;backend.supports_selective_views=True
        service.visualiser=Visualiser(service.results,backend,resources=Resources(1000,1024,16),storage_policy=dict(enabled=True,
            physical=lambda:dict(free_bytes=10**12,committed_bytes=0,growth_committed_bytes=0,reserve_bytes=1)))
        return service

    def check_roundtrip(self,online,*,evicted=False,reason='expiry',pending=False,
                        missing_summary=False,missing_raw=False,automatic=False,started=False,compressed=False):
        from jasmine_web.batch.policy import NotFound
        source=self.service(self.f.q,self.f.state)
        challenge=asyncio.run(source.access.issue('alice@example.org','fictional-client'))['challenge']
        auth=source.access.verify(challenge,self.f.mail['alice@example.org'],'fictional-client')
        v=source.visualiser
        key=v.request(auth['token'],auth['csrf'],self.f.completed.job_id)['id'];v.tick()
        original=v.data_bytes(auth['token'],key)
        q=self.f.q
        from jasmine_web.batch.visualiser_baseline import save as save_baseline,selected as selected_baseline
        exp,_=source.results._snapshot(auth['token'],experiment=self.f.exp)
        save_baseline(v.root,exp,None)
        from .releases import ReleaseRegistry, utc_now
        from .release_retirement import ReleaseRetirement
        from . import release_archives
        from datetime import datetime,timedelta,timezone
        registry=ReleaseRegistry(self.f.state)
        original_default=next(iter(registry.load()))
        jar=self.f.root/'retired-model.jar';jar.write_bytes(b'fictional retired model')
        old=registry.register(image='sha256:'+'e'*64,name='Retired recovery fixture',jar=jar,
            defaults=registry.load()[original_default]['defaults'])
        registry.set_availability(old,'recovery')
        retirement=ReleaseRetirement(q,self.f.state);now=utc_now()
        retirement.tick(force=True,now=now)
        self.assertEqual(retirement.tick(force=True,now=now+timedelta(days=31))['retired'],[old])
        archive_identity=release_archives.verify(registry,old)['archive']
        source_row=self.f.f.sql('SELECT identity FROM visualiser_sources WHERE attempt_id=%s',
                                (self.f.completed.attempt_id,))[0]
        cache=SummaryCache(v.root/'summaries',compression=compressed)
        identity=dict(owner=self.f.owner,configuration='baseline',execution={
            'job':self.f.completed.job_id,'attempt':self.f.completed.attempt_id},seed='606')
        summary=self.f.root/'summary.json'
        summary.write_bytes(json.dumps([dict(year=2019,scenario='baseline',run='606',metric_value=1)]*
                                      (100 if compressed else 1)).encode())
        summary.chmod(0o600)
        with cache.entry(identity) as entry:
            self.assertTrue(entry.publish(summary));summary_key=entry.key
        if compressed:self.assertTrue((cache.root/summary_key/'metrics.json.gz').is_file())
        summary_deadline=None
        if reason=='raw_only':
            from .visualiser_summary_holds import canonical,scope
            created=time.time()-60
            summary_deadline=datetime.fromtimestamp(created+7*86400,timezone.utc)
            plan=dict(comparison=hashlib.sha256(canonical(['retained',self.f.completed.job_id])).hexdigest(),
                created_at=created,expires_at=summary_deadline.timestamp(),configurations=[dict(configuration='baseline',
                    job=self.f.completed.job_id,attempt=self.f.completed.attempt_id,seeds=['606'])])
            self.assertEqual(cache.holds.replace(self.f.owner,self.f.exp,[plan],calculation=scope(identity),owner_entries=2),
                             dict(admitted=1,deferred=0))
        with q._transaction() as (c,_,now):
            c.execute('''INSERT INTO output_deletions(attempt_id,pool_id,owner_id,targets,identity,requested_at,deleted_at,reason,summary_expires_at)
                VALUES (%s,%s,%s,'["output"]',%s::jsonb,%s,%s,%s,%s)''',
                (self.f.completed.attempt_id,q.pool_id,self.f.owner,
                 json.dumps(self.f.executor._identity(self.f.completed)),now,now,reason,summary_deadline))
            if pending:c.execute('UPDATE output_deletions SET deleted_at=NULL WHERE attempt_id=%s',(self.f.completed.attempt_id,))
            if automatic:
                self.assertEqual(reason,'raw_only')
                c.execute('UPDATE experiments SET auto_delete_raw_default=true WHERE id=%s',(self.f.exp,))
                c.execute('UPDATE jobs SET auto_delete_raw=true,raw_deletion_revision=3 WHERE id=%s',
                          (self.f.completed.job_id,))
                c.execute('UPDATE output_deletions SET automatic=true,policy_revision=3,started_at=%s WHERE attempt_id=%s',
                          (now if started else None,self.f.completed.attempt_id))
                expected_policy=c.execute('SELECT automatic,policy_revision,started_at FROM output_deletions WHERE attempt_id=%s',
                                          (self.f.completed.attempt_id,)).fetchone()
        if not pending:shutil.rmtree(self.f.executor.workspace(self.f.completed)/'work/output')
        if missing_summary:
            from jasmine_web.batch.output_management import OutputManagement
            shutil.rmtree(cache.root/summary_key)
            outputs=OutputManagement(source,self.f.executor,lambda _:['output'])
            @contextmanager
            def unavailable(*args,**kwargs):
                with cache._lock('.cache.lock'):
                    cache._verify_retained_locked([identity])
                    yield
            with outputs.executor.exclusive(),patch.object(outputs,'_preserve',side_effect=unavailable):outputs.retire()
            self.assertTrue((self.f.executor.workspace(self.f.completed)/'work/output').exists())
            with q._connection() as c:
                deletion=c.execute('SELECT deleted_at,cleanup_failed FROM output_deletions WHERE attempt_id=%s',
                                   (self.f.completed.attempt_id,)).fetchone()
            self.assertEqual(deletion,dict(deleted_at=None,cleanup_failed=True))
        if missing_raw:shutil.rmtree(self.f.executor.workspace(self.f.completed)/'work/output')
        self.assertEqual(v.data_bytes(auth['token'],key),original)
        from jasmine_web.batch.visualiser_storage import approve,budget
        approved=approve(v.root,maximum_bytes=512*1024**2)
        if evicted:
            record=v._record(key);record.update(state='evicted',evicted_at=time.time())
            atomic_json(v._path(key)/'status.json',record)
            (v._path(key)/'published.json').unlink();shutil.rmtree(v._path(key)/'views')
        if missing_raw:
            with redirect_stderr(io.StringIO()),self.assertRaisesRegex(ArtifactError,'Pending raw-only output is missing'):
                backup_live.create(q,self.f.state,self.f.backup,self.f.tools)
            self.assertFalse(self.f.backup.exists())
            self.assertFalse(list(self.f.backup.parent.glob('.backup-incomplete-*')))
            return
        with redirect_stderr(io.StringIO()):
            if online:backup_live.create(q,self.f.state,self.f.backup,self.f.tools)
            else:self.f.save()
        manifest=backup.verify(self.f.backup)
        self.assertEqual(manifest['visualiser']['summaries'],0 if missing_summary else 1)
        self.assertEqual(manifest['visualiser']['publications'],0 if evicted else 1)
        self.assertEqual(manifest['visualiser']['evictions'],1 if evicted else 0)
        self.assertEqual(manifest['visualiser']['experiment_views'],1)
        backup.restore(self.f.target_q,self.f.backup,self.f.target,self.f.target_tools)
        if automatic:
            with self.f.target_q._connection() as c:
                self.assertEqual(c.execute('SELECT automatic,policy_revision,started_at FROM output_deletions WHERE attempt_id=%s',
                    (self.f.completed.attempt_id,)).fetchone(),expected_policy)
                self.assertEqual(c.execute('SELECT auto_delete_raw,raw_deletion_revision FROM jobs WHERE id=%s',
                    (self.f.completed.job_id,)).fetchone(),dict(auto_delete_raw=True,raw_deletion_revision=3))
                self.assertTrue(c.execute('SELECT auto_delete_raw_default FROM experiments WHERE id=%s',
                    (self.f.exp,)).fetchone()['auto_delete_raw_default'])
        if pending:
            from .maintenance import GATE,service_state
            self.assertTrue((self.f.target/GATE).exists())
            with self.assertRaises(ArtifactError):
                with service_state(self.f.target):self.fail('Inactive restoration must not start workers')
            with self.f.target_q._connection() as c:
                self.assertIsNone(c.execute('SELECT deleted_at FROM output_deletions WHERE attempt_id=%s',
                    (self.f.completed.attempt_id,)).fetchone()['deleted_at'])
            self.assertTrue((self.f.target/'execution'/self.f.completed.execution_key/'work/output').exists())
        if missing_summary:
            restored_cache=SummaryCache(self.f.target/archive.ROOT/'summaries')
            with self.assertRaises(ValueError):restored_cache.verify_retained([identity])
            self.assertFalse((restored_cache.root/summary_key).exists())
            with self.f.target_q._connection() as c:
                deletion=c.execute('SELECT deleted_at,summary_expires_at FROM output_deletions WHERE attempt_id=%s',
                                   (self.f.completed.attempt_id,)).fetchone()
            self.assertEqual(deletion,dict(deleted_at=None,summary_expires_at=summary_deadline))
            return
        backup.activate(self.f.target_q,self.f.backup,self.f.target,image_check=lambda _:None,source_isolated=online)
        if pending:
            with self.f.target_q._connection() as c:
                self.assertIsNone(c.execute('SELECT deleted_at FROM output_deletions WHERE attempt_id=%s',
                    (self.f.completed.attempt_id,)).fetchone()['deleted_at'])
        restored_registry=ReleaseRegistry(self.f.target)
        self.assertEqual(release_archives.verify(restored_registry,old)['archive'],archive_identity)
        self.assertNotIn(old,restored_registry.load())
        restored=self.service(self.f.target_q,self.f.target)
        self.assertIsNone(selected_baseline(restored.visualiser.root,exp))
        self.assertEqual(budget(restored.visualiser.root),approved)
        with patch.object(restored.visualiser.backend,'process',side_effect=AssertionError('Restore must not recalculate')):
            if evicted:
                self.assertEqual(restored.visualiser.status(auth['token'],key)['state'],'evicted')
                self.assertEqual(restored.visualiser._enqueue(restored.visualiser._record(key)['selection'])['state'],'evicted')
            else:
                self.assertEqual(restored.visualiser.data_bytes(auth['token'],key),original)
                catalogue=json.loads(restored.visualiser.catalogue_bytes(auth['token'],key))
                self.assertEqual(catalogue['seeds'],['606'])
        restored_cache=SummaryCache(restored.visualiser.root/'summaries')
        with restored_cache.entry(identity) as entry:self.assertTrue(entry.restore(self.f.root/'restored-summary.json'))
        self.assertEqual((self.f.root/'restored-summary.json').read_bytes(),summary.read_bytes())
        with self.f.target_q._connection() as c:
            self.assertEqual(c.execute('SELECT identity FROM visualiser_sources WHERE attempt_id=%s',
                (self.f.completed.attempt_id,)).fetchone(),source_row)
            deletion=c.execute('SELECT reason,summary_expires_at FROM output_deletions WHERE attempt_id=%s',
                               (self.f.completed.attempt_id,)).fetchone()
        self.assertEqual(deletion,dict(reason=reason,summary_expires_at=summary_deadline))
        if reason=='raw_only':
            self.assertEqual(restored_cache.verify_retained([identity]),dict(seeds=1))
            self.assertEqual(next(iter(restored_cache.holds.load().values()))['expires_at'],summary_deadline.timestamp())
            if pending:
                from jasmine_web.batch.output_management import OutputManagement
                outputs=OutputManagement(restored,restored.results.executor,lambda _:['output'])
                # Even an activated target must repeat the ordinary stopped
                # execution check before entering the scientific summary fence.
                with outputs.executor.exclusive(),patch.object(outputs.executor,'inspect',return_value=dict(state='running')), \
                     patch.object(outputs,'_preserve') as preserve:
                    outputs.retire();preserve.assert_not_called()
                with self.f.target_q._connection() as c:
                    self.assertIsNone(c.execute('SELECT deleted_at FROM output_deletions WHERE attempt_id=%s',
                        (self.f.completed.attempt_id,)).fetchone()['deleted_at'])
                @contextmanager
                def protected(*args,**kwargs):
                    with restored_cache._lock('.cache.lock'):
                        restored_cache._verify_retained_locked([identity])
                        yield dict(expires_at=summary_deadline.isoformat())
                with outputs.executor.exclusive(),patch.object(outputs.executor,'inspect',wraps=outputs.executor.inspect) as stopped, \
                     patch.object(outputs,'_preserve',side_effect=protected) as preserve:
                    outputs.retire();self.assertTrue(stopped.called);preserve.assert_called_once()
                with self.f.target_q._connection() as c:
                    self.assertIsNotNone(c.execute('SELECT deleted_at FROM output_deletions WHERE attempt_id=%s',
                        (self.f.completed.attempt_id,)).fetchone()['deleted_at'])
                self.assertFalse((self.f.target/'execution'/self.f.completed.execution_key/'work/output').exists())
                self.assertEqual(restored_cache.verify_retained([identity]),dict(seeds=1))
            _,row=restored.results._selected(auth['token'],self.f.completed.job_id,processing=True)
            self.assertTrue(row['aggregate_available'])
            self.assertFalse(row['processable'])
            from .visualiser_backend import VisualiserBackend
            lifetime=VisualiserBackend.__new__(VisualiserBackend)
            lifetime.summary_cache=restored_cache;lifetime.summary_retention_seconds=14*86400
            configuration=dict(row['retained_source']['source']['configuration'],
                               summary_expires_at=deletion['summary_expires_at'].isoformat())
            with patch('deploy.multirun.visualiser_backend.time.time',return_value=summary_deadline.timestamp()+1), \
                 self.assertRaisesRegex(ValueError,'summaries have expired'):
                lifetime._require_summary_lifetime(configuration)
        self.f.target_q.grant_dataset(self.f.owner,self.f.dataset,seconds=None)
        with self.assertRaises(NotFound):restored.visualiser.data_bytes(auth['token'],key)

    def test_offline_restore_preserves_summaries_charts_expiry_and_revocation_after_raw_expiry(self):
        self.check_roundtrip(False)

    def test_online_restore_preserves_compressed_summaries_and_original_raw_only_deadline(self):
        self.check_roundtrip(True,reason='raw_only',compressed=True)

    def test_online_restore_preserves_summaries_charts_expiry_and_revocation_after_raw_expiry(self):
        self.check_roundtrip(True)

    def test_offline_restore_preserves_raw_only_deletion_deadline_and_held_summaries(self):
        self.check_roundtrip(False,reason='raw_only')

    def test_online_restore_preserves_raw_only_deletion_deadline_and_held_summaries(self):
        self.check_roundtrip(True,reason='raw_only')

    def test_pending_raw_only_deletion_stays_inactive_until_activation_and_rechecks_worker_guards(self):
        self.check_roundtrip(False,reason='raw_only',pending=True)

    def test_offline_restore_preserves_cancellable_automatic_preference_and_pending_raw_intent(self):
        self.check_roundtrip(False,reason='raw_only',pending=True,automatic=True)

    def test_online_restore_preserves_started_automatic_intent_without_replaying_science(self):
        self.check_roundtrip(True,reason='raw_only',pending=True,automatic=True,started=True)

    def test_online_restored_automatic_intent_with_missing_summary_keeps_raw(self):
        self.check_roundtrip(True,reason='raw_only',pending=True,automatic=True,missing_summary=True)

    def test_online_pending_raw_only_deletion_restores_raw_and_rechecks_worker_guards(self):
        self.check_roundtrip(True,reason='raw_only',pending=True)

    def test_online_pending_raw_only_missing_summary_keeps_raw_in_recovery(self):
        self.check_roundtrip(True,reason='raw_only',pending=True,missing_summary=True)

    def test_online_backup_rejects_pending_raw_only_output_missing_before_acknowledgement(self):
        self.check_roundtrip(True,reason='raw_only',pending=True,missing_raw=True)

    def test_online_backup_rejects_pending_raw_only_when_raw_and_summary_are_missing(self):
        self.check_roundtrip(True,reason='raw_only',pending=True,missing_summary=True,missing_raw=True)

    def test_offline_restore_keeps_eviction_suppression_and_live_approval(self):
        self.check_roundtrip(False,evicted=True)

    def test_online_restore_keeps_eviction_suppression_and_live_approval(self):
        self.check_roundtrip(True,evicted=True)


if __name__=='__main__':unittest.main()
