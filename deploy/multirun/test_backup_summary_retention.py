"""(C) Copyright 2026, by Ross Richardson

Fixed summary deadlines survive capture/restore without accepting partial holds.
Fictional metrics only; no model execution or real recovery copies.
@author ross richardson
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from contextlib import redirect_stderr

from .artifacts import ArtifactError
from .backup_summary_retention import verify_bundles
from .visualiser_backend import VisualiserBackend
from .visualiser_summary_cache import SummaryCache, canonical
from .visualiser_summary_holds import scope


class FixedSummaryRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name)
        self.root = self.state/'execution/visualiser-cache/summaries'
        self.root.mkdir(parents=True, mode=0o700)
        self.cache = SummaryCache(self.root)
        self.now = time.time()
        self.deadline = datetime.fromtimestamp(self.now+30*86400,timezone.utc).timestamp()
        self.files = {'runner.cjs':'a'*64, 'calculation.cjs':'b'*64}
        self.description = dict(calculation=dict(mode='development-paired',files=self.files),node='v22.fixture')
        identity = dict(job='job',attempt='attempt',execution_key='execution',prepared='prepared',
                        configuration='baseline',repetitions=[dict(seed='606'),dict(seed='607')])
        configuration = dict(id='baseline',model='model',dataset='dataset',prepared_fingerprint='prepared',
                             runs=[dict(seed='606',folder='Scenario/run_1'),
                                   dict(seed='607',folder='Scenario/run_2')])
        files = [dict(name=f'Scenario/run_{number}/csv/{kind}.csv',path=f'run_{number}/{kind}.csv',
                      bytes=10,sha256=hashlib.sha256(kind.encode()).hexdigest())
                 for number in (1,2) for kind in ('Person','BenefitUnit')]
        source = dict(configuration=configuration, files=files,owner='alice',identity=identity)
        adapter = SimpleNamespace(manifest=dict(files=self.files),identity=dict(node='v22.fixture'))
        self.identities = [VisualiserBackend._summary_identity(adapter,source,run,
            VisualiserBackend._summary_inputs(source,run)) for run in configuration['runs']]
        metric = self.state/'fictional.json'
        metric.write_bytes(b'[{"metric_value":1}]');metric.chmod(0o600)
        for value in self.identities:
            with self.cache.entry(value) as entry:
                self.assertTrue(entry.publish(metric))
        self.created = self.now-10
        self.hold(self.deadline)
        self.row = dict(owner_id='alice',identity=identity,source=source,
            summary_protected_at=datetime.fromtimestamp(self.created,timezone.utc),
            summary_expires_at=datetime.fromtimestamp(self.deadline,timezone.utc),
            summary_backend=self.description)

    def hold(self, deadline):
        plan = dict(comparison='c'*64,created_at=self.created,expires_at=deadline,
            configurations=[dict(configuration='baseline',job='job',attempt='attempt',seeds=['606','607'])])
        self.cache.holds.replace('alice','experiment',[plan],calculation=scope(self.identities[0]),owner_entries=4)

    def verify(self, rows=None):
        return verify_bundles(self.state,[self.row] if rows is None else rows,now=self.now)

    def test_complete_matching_set_preserves_all_deadlines_and_files(self):
        before = {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(self.verify(),dict(sources=1,seeds=2))
        after = {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(after,before)
        self.assertEqual(self.row['summary_expires_at'].timestamp(),self.deadline)

    def test_hold_that_is_live_today_but_ends_early_cannot_activate(self):
        self.hold(self.now+86400)
        with self.assertRaises(ArtifactError):self.verify()

    def test_one_missing_seed_refuses_recovery_even_with_protected_companion(self):
        key=hashlib.sha256(canonical(self.identities[-1])).hexdigest()
        (self.root/key/'metrics.json').unlink()
        with self.assertRaises(ArtifactError):self.verify()

    def test_corrupt_seed_and_changed_calculation_are_refused(self):
        row=deepcopy(self.row)
        row['summary_backend']['calculation']['files']['runner.cjs']='c'*64
        with self.assertRaises(ArtifactError):self.verify([row])
        key=hashlib.sha256(canonical(self.identities[0])).hexdigest()
        (self.root/key/'metrics.json').write_bytes(b'corrupt')
        with self.assertRaises(ArtifactError):self.verify()

    def test_one_hold_inventory_for_different_sql_deadlines(self):
        from .visualiser_summary_holds import SummaryHolds
        other=deepcopy(self.row)
        other['summary_expires_at']=datetime.fromtimestamp(self.deadline-30,timezone.utc)
        with patch.object(SummaryHolds,'load',autospec=True,side_effect=SummaryHolds.load) as read:
            self.assertEqual(self.verify([self.row,other]),dict(sources=2,seeds=4))
            self.assertEqual(read.call_count,1)
        self.hold(self.deadline-10)
        with self.assertRaises(ArtifactError):self.verify([other,self.row])

    def test_overlapping_holds_maintain_the_longest_exact_seed_deadline(self):
        from .visualiser_summary_holds import digest
        records=self.cache.holds.load()
        extra=deepcopy(next(iter(records.values())))
        extra.update(comparison='b'*64,expires_at=self.deadline-30)
        key=digest([extra['owner'],extra['experiment'],extra['comparison']])
        records[key]=extra
        self.cache.holds.save(records)
        self.assertEqual(self.verify(),dict(sources=1,seeds=2))
        for record in records.values():
            if record is not extra:record['configurations'][0]['seeds']=['606']
        self.cache.holds.save(records)
        with self.assertRaises(ArtifactError):self.verify()

    def test_expiry_while_hashing_is_detected_without_a_second_inventory(self):
        from . import visualiser_summary_cache as cache
        clock=[self.now]
        original=cache.copy_verified
        def copy(*args,**kwargs):
            result=original(*args,**kwargs)
            clock[0]=self.deadline
            return result
        with patch.object(cache,'copy_verified',copy),patch.object(time,'time',lambda:clock[0]):
            with self.assertRaises(ArtifactError):self.verify()
        self.assertEqual(clock[0],self.deadline)

    def test_unadmitted_or_different_attempt_cannot_cover_a_retained_seed(self):
        original=self.cache.holds.load()
        for attempt,admitted in [('other',True),(None,True),('attempt',False)]:
            with self.subTest(attempt=attempt,admitted=admitted):
                records=deepcopy(original)
                hold=next(iter(records.values()))
                hold['admitted']=admitted
                hold['configurations'][0]['attempt']=attempt
                self.cache.holds.save(records)
                with self.assertRaises(ArtifactError):self.verify()

    def test_expired_promise_is_not_renewed_or_required_for_activation(self):
        self.row['summary_expires_at']=datetime.fromtimestamp(self.now-1,timezone.utc)
        self.assertEqual(self.verify(),dict(sources=0,seeds=0))
        self.assertLess(self.row['summary_expires_at'].timestamp(),self.now)


    def _retire_during_copy(self,stream):
        from . import backup_visualiser as archive,backup_summary_retention as retention
        from jasmine_web.batch.downloads import lock
        self.root.parent.chmod(0o700)
        staging=self.state/'staging'
        staging.mkdir(mode=0o700)
        expected=(self.root/'.summary-holds.json').read_bytes()
        with (patch.object(retention,'source_rows',return_value=[self.row]) as rows,
              patch.object(archive,'known_source',return_value=True)):
            with archive.summary_guard(self.state) as summaries:
                with self.assertRaises(BlockingIOError),lock(self.root/'.cache.lock'):pass
                with lock(self.root.parent/'maintenance.lock'):
                    finish=archive.capture_summaries(self.state,staging,object(),object(),summaries,stream=stream)
            self.cache.prune_deleted_sources([('alice','baseline','job','attempt')])
            self.assertFalse(self.cache.holds.load())
            with self.assertRaises(ArtifactError):self.verify()
            result=finish()
            rows.assert_called_once()
            self.assertEqual(result['summaries'],2)
        return staging,expected,result

    def test_directory_copy_survives_retirement_with_old_sql_snapshot(self):
        from . import backup_visualiser as archive
        staging,expected,result=self._retire_during_copy(None)
        archive.verify(staging/'state',result)
        self.assertEqual((staging/'state'/archive.ROOT/'summaries/.summary-holds.json').read_bytes(),expected)
        self.assertEqual(verify_bundles(staging/'state',[self.row]),dict(sources=1,seeds=2))

    def test_streamed_copy_survives_retirement_and_never_reopens_old_files(self):
        from . import backup_visualiser as archive
        from .backup_stream import Archive
        import tarfile
        buf=io.BytesIO()
        with tarfile.open(fileobj=buf,mode='w|') as tar:
            staging,expected,result=self._retire_during_copy(Archive(tar))
        self.assertFalse((staging/'summary-snapshot').exists())
        buf.seek(0)
        with tarfile.open(fileobj=buf,mode='r:') as tar:
            names=tar.getnames()
            self.assertEqual(len(names),len(set(names)))
            self.assertEqual(tar.extractfile('backup/state/'+archive.ROOT+'/summaries/.summary-holds.json').read(),expected)
            tar.extractall(staging,filter='data')
        recovered=staging/'backup/state'
        # The tar data filter defaults to public directory modes. Restore the
        # private owner modes used by the real unseal path for this fixture.
        for directory in (recovered,*recovered.rglob('*')):
            directory.chmod(0o700 if directory.is_dir() else 0o600)
        archive.verify(recovered,result)
        self.assertEqual(verify_bundles(recovered,[self.row]),dict(sources=1,seeds=2))

    def test_missing_protection_before_snapshot_still_fails_and_releases_lock(self):
        from . import backup_visualiser as archive,backup_summary_retention as retention
        from jasmine_web.batch.downloads import lock
        self.cache.prune_deleted_sources([('alice','baseline','job','attempt')])
        from .backup_schedule import failure_diagnostic
        with (patch.object(retention,'source_rows',return_value=[self.row]),
              self.assertRaises(ArtifactError),archive.summary_guard(self.state) as summaries):
            try:
                archive.capture_summaries(self.state,self.state,object(),object(),summaries,stream=None)
            except ArtifactError as error:
                diagnostic=failure_diagnostic(error,'capturing')
                self.assertEqual(diagnostic['sites'][-1]['module'],'backup_summary_retention.py')
                self.assertNotIn(str(self.state),json.dumps(diagnostic))
                raise
        with lock(self.root/'.cache.lock'):pass
        self.assertFalse((self.state/'summary-snapshot').exists())

    def test_online_guard_covers_snapshot_and_releases_before_database_hashing(self):
        from contextlib import contextmanager
        from . import backup_live,backup_summary_retention,backup_single,backup_visualiser
        from jasmine_web.batch import backup
        from jasmine_web.batch.downloads import lock
        self.root.parent.chmod(0o700)
        events=[]
        class EndOfProof(Exception):pass
        @contextmanager
        def snapshot(queue):
            with self.assertRaises(BlockingIOError),lock(self.root/'.cache.lock'):pass
            events.append('snapshot')
            yield unittest.mock.MagicMock(), 'snapshot'
        def hash_tables(*args,**kwargs):
            with lock(self.root/'.cache.lock'):pass
            events.append('hash')
            raise EndOfProof()
        with tempfile.TemporaryDirectory() as tmp:
            with (patch.object(backup_live,'ReleaseRegistry') as registry,
                  patch('deploy.multirun.release_archives.inventory'),
                  patch.object(backup_single,'discover',return_value=[]),
                  patch.object(backup,'online_database',side_effect=snapshot),
                  patch.object(backup,'table_inventory',side_effect=hash_tables),
                  patch.object(backup_live,'rows',return_value=[]),
                  patch.object(backup_summary_retention,'source_rows',return_value=[self.row]),
                  patch.object(backup_visualiser,'known_source',return_value=True)):
                registry.return_value.inventory.return_value={}
                with self.assertRaises(EndOfProof):
                    backup_live.create(SimpleNamespace(pool_id='fixture'),self.state,Path(tmp)/'backup',unittest.mock.Mock())
            self.assertEqual(events,['snapshot','hash'])
            self.assertFalse(list(Path(tmp).iterdir()))
        with lock(self.root/'.cache.lock'):pass

    def test_raw_review_sees_a_summary_backup_only_during_the_guard(self):
        from types import SimpleNamespace
        from jasmine_web.batch.backup_guard import summary_backup_active
        from jasmine_web.batch.policy import Conflict
        from jasmine_web.batch.visualiser_summary_retention import SummaryRetention
        from . import backup_visualiser as archive
        target=SimpleNamespace(root=self.root.parent,backend=unittest.mock.Mock())
        self.assertFalse(summary_backup_active(target.root))
        with archive.summary_guard(self.state):
            self.assertTrue(summary_backup_active(target.root))
            with self.assertRaisesRegex(Conflict,'Raw files have been kept'), \
                    SummaryRetention.preserve_output_summaries(target,'alice','job','attempt'):
                self.fail('No deletion approval during summary capture')
        self.assertFalse(summary_backup_active(target.root))

    def test_both_online_copies_release_only_after_capturing_the_live_file(self):
        from contextlib import contextmanager
        from types import SimpleNamespace
        import io,tarfile
        from jasmine_web.batch import backup
        from jasmine_web.batch.backup_guard import BackupBusy,file_guard,output_guard
        from . import backup_live,backup_single,backup_visualiser,backup_stream,backup_inventory
        class Done(Exception):pass
        @contextmanager
        def snapshot(queue):
            yield unittest.mock.MagicMock(), 'snapshot'
        key='execution/fixture.csv'
        live=self.state/key
        self.root.parent.chmod(0o700)
        live.parent.chmod(0o700)
        def selected(*args):
            with self.assertRaises(BackupBusy),output_guard(self.state):pass
            keys=backup_inventory.DiskMap()
            keys.add(key)
            return keys,[]
        def finish():
            with self.assertRaises(BackupBusy),file_guard(self.state):pass
            with output_guard(self.state):live.unlink()
            if not streaming:self.assertEqual((stage/'state'/key).read_bytes(),b'frozen')
            raise Done()
        def early(state,staging,*args,**kwargs):
            nonlocal stage
            stage=staging
            return finish
        for streaming in [False,True]:
            stage=None
            live.write_bytes(b'frozen');live.chmod(0o600)
            data=io.BytesIO()
            with (tempfile.TemporaryDirectory() as tmp,tarfile.open(mode='w',fileobj=data) as tar,
                  patch.object(backup_live,'ReleaseRegistry') as registry,
                  patch('deploy.multirun.release_archives.inventory'),
                  patch.object(backup_single,'discover',return_value=[]),
                  patch.object(backup,'online_database',side_effect=snapshot),
                  patch.object(backup,'table_inventory',return_value={}),
                  patch.object(backup_live,'rows',return_value=[]),
                  patch.object(backup_live,'selected_files',side_effect=selected),
                  patch.object(backup_visualiser,'capture_summaries',side_effect=early)):
                registry.return_value.inventory.return_value={}
                with self.assertRaises(Done),backup_inventory.workspace(Path(tmp)):
                    stream=backup_stream.Archive(tar) if streaming else None
                    backup_live._capture(SimpleNamespace(pool_id='fixture',schema='fictional'),self.state,
                                         Path(tmp)/'backup',unittest.mock.Mock(),stream=stream)
            if streaming:
                data.seek(0)
                with tarfile.open(fileobj=data) as archive:
                    self.assertEqual(archive.extractfile('backup/state/'+key).read(),b'frozen')
            self.assertFalse(live.exists())

    def test_new_summary_root_after_guard_retries(self):
        from . import backup_visualiser as archive
        from jasmine_web.batch.backup_guard import VisualiserBackupBusy
        with tempfile.TemporaryDirectory() as tmp:
            with archive.summary_guard(tmp) as summaries:
                self.assertIsNone(summaries)
                (Path(tmp)/archive.ROOT/'summaries').mkdir(parents=True,mode=0o700)
                with self.assertRaises(VisualiserBackupBusy):
                    archive.capture_summaries(tmp,Path(tmp),object(),object(),summaries,stream=None)


@unittest.skipUnless(os.environ.get('JASMINE_BATCH_TEST_DSN'), 'Use disposable PostgreSQL')
class NativeFixedSummaryRestoreTests(unittest.TestCase):
    def setUp(self):
        from .test_backup import BackupRestoreTests
        self.f=BackupRestoreTests();self.f.setUp();self.addCleanup(self.f.doCleanups)

    def roundtrip(self, *, online, withdraw=False):
        from .test_backup_visualiser import NativeVisualiserRestoreTests
        from . import backup, backup_live
        from jasmine_web.batch.visualiser_sources import commit_retention, retention
        import asyncio
        service=NativeVisualiserRestoreTests.service(self,self.f.q,self.f.state)
        challenge=asyncio.run(service.access.issue('alice@example.org','fictional-client'))['challenge']
        auth=service.access.verify(challenge,self.f.mail['alice@example.org'],'fictional-client')
        visualiser=service.visualiser
        visualiser.request(auth['token'],auth['csrf'],self.f.completed.job_id);visualiser.tick()
        with self.f.q._connection() as c:
            row=c.execute('SELECT identity,source FROM visualiser_sources WHERE attempt_id=%s',
                          (self.f.completed.attempt_id,)).fetchone()
        source=dict(row['source'],owner=self.f.owner,identity=row['identity'])
        files={'runner.cjs':'a'*64,'calculation.cjs':'b'*64}
        description=dict(calculation=dict(mode='development-paired',files=files),node='v22.fixture')
        adapter=SimpleNamespace(manifest=dict(files=files),identity=dict(node='v22.fixture'))
        identities=[VisualiserBackend._summary_identity(adapter,source,run,
            VisualiserBackend._summary_inputs(source,run)) for run in source['configuration']['runs']]
        cache=SummaryCache(visualiser.root/'summaries')
        metric=self.f.root/'fictional-fixed-summary.json'
        metric.write_bytes(b'[{"metric_value":1}]');metric.chmod(0o600)
        for identity in identities:
            with cache.entry(identity) as entry:self.assertTrue(entry.publish(metric))
        created=datetime.now(timezone.utc).timestamp()
        deadline=datetime.fromtimestamp(created+30*86400,timezone.utc)
        value=dict(protected_at=datetime.fromtimestamp(created,timezone.utc).isoformat(),
                   expires_at=deadline.isoformat(),backend=description)
        plan=dict(comparison='d'*64,created_at=created,expires_at=deadline.timestamp(),
            configurations=[dict(configuration=self.f.completed.configuration_id,
                job=self.f.completed.job_id,attempt=self.f.completed.attempt_id,
                seeds=[str(run['seed']) for run in source['configuration']['runs']])])
        cache.holds.replace(self.f.owner,self.f.exp,[plan],calculation=scope(identities[0]),owner_entries=4)
        with cache._lock('.cache.lock'):
            commit_retention(service.results,self.f.owner,row['identity'],value)
        with self.f.q._transaction() as (c,_,now):
            c.execute('''INSERT INTO output_deletions(attempt_id,pool_id,owner_id,targets,identity,
                requested_at,deleted_at,reason,summary_expires_at)
                VALUES (%s,%s,%s,'["output"]',%s::jsonb,%s,%s,'raw_only',%s)''',
                (self.f.completed.attempt_id,self.f.q.pool_id,self.f.owner,
                 json.dumps(self.f.executor._identity(self.f.completed)),now,now,deadline))
        shutil.rmtree(self.f.executor.workspace(self.f.completed)/'work/output')
        def delete_after_snapshot():
            with self.f.q._transaction() as (c,_,now):
                c.execute("UPDATE output_deletions SET reason='requested',summary_expires_at=NULL WHERE attempt_id=%s",
                          (self.f.completed.attempt_id,))
            cache.prune_deleted_sources([(self.f.owner,self.f.completed.configuration_id,
                                         self.f.completed.job_id,self.f.completed.attempt_id)])
            self.assertFalse(cache.holds.load())
            visualiser.retire()
            self.assertFalse(visualiser._requested_publications())
        with redirect_stderr(io.StringIO()):
            if online:backup_live.create(self.f.q,self.f.state,self.f.backup,self.f.tools,
                                         after_snapshot=delete_after_snapshot if withdraw else None)
            else:self.f.save()
        backup.restore(self.f.target_q,self.f.backup,self.f.target,self.f.target_tools)
        backup.activate(self.f.target_q,self.f.backup,self.f.target,image_check=lambda _:None,
                        source_isolated=online)
        with self.f.target_q._connection() as c:
            restored=c.execute('SELECT * FROM visualiser_sources WHERE attempt_id=%s',
                               (self.f.completed.attempt_id,)).fetchone()
        self.assertEqual(retention(restored),value)
        self.assertFalse((self.f.target/'execution'/self.f.completed.execution_key/'work/output').exists())

    def test_online_restore_after_full_withdrawal_during_capture(self):
        self.roundtrip(online=True,withdraw=True)

    def test_offline_restore_keeps_fixed_thirty_day_source_promise_without_raw(self):
        self.roundtrip(online=False)

    def test_online_restore_keeps_fixed_thirty_day_source_promise_without_raw(self):
        self.roundtrip(online=True)


if __name__=='__main__':unittest.main()
