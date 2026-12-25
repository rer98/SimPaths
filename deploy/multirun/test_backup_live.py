"""(C) Copyright 2026, by Ross Richardson

Online recovery acceptance with fictional SQL rows and immutable native outputs.
No scientific model or email is launched. Shared SingleRun exports are synthetic.
@author ross richardson
"""
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import hashlib
import io
import os
from pathlib import Path
import tarfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4
import zipfile

from . import backup, backup_live, backup_single
from .artifacts import ArtifactError
from .backup_files import file_hash
from .maintenance import GATE, service_state
from .releases import atomic_json
from . import test_backup as fixtures
from .test_backup import DSN, IMAGE


@unittest.skipUnless(DSN,'Use backup_proof.py with disposable PostgreSQL')
class LiveBackupTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.BackupRestoreTests(); self.addCleanup(self.f.doCleanups); self.f.setUp()
        self.q=self.f.q; self.state=self.f.state
        self.q.backup_state=self.state

    def test_capture_waits_for_a_short_file_retirement_then_restores_the_exact_snapshot(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from jasmine_web.batch.backup_guard import file_guard
        import jasmine_web.batch.backup_guard as guards
        waiting=threading.Event();original=guards.file_guard;budgets=[]
        def observed(state,**kwargs):
            if kwargs.get('backup') and Path(state)==self.state:
                budgets.append(kwargs.get('wait_seconds'));waiting.set()
            return original(state,**kwargs)
        with ThreadPoolExecutor(max_workers=1) as worker:
            with patch.object(guards,'file_guard',side_effect=observed):
                with file_guard(self.state):
                    pending=worker.submit(self.save)
                    self.assertTrue(waiting.wait(3));self.assertFalse(pending.done())
                pending.result(timeout=30)
        self.assertEqual(budgets,[60])
        self.assertTrue(self.restore()['inactive'])
        with file_guard(self.state):pass

    def test_persistent_file_conflict_expires_without_taking_a_database_snapshot_or_deleting_old_backup(self):
        from jasmine_web.batch.backup_guard import file_guard,BackupBusy
        import jasmine_web.batch.backup_guard as guards
        previous=self.f.root/'previous-verified.tar.gpg';previous.write_bytes(b'previous verified ciphertext')
        original=guards.file_guard;budgets=[]
        def limited(state,**kwargs):
            if kwargs.get('backup') and Path(state)==self.state:
                budgets.append(kwargs['wait_seconds']);kwargs['wait_seconds']=.05
            return original(state,**kwargs)
        with file_guard(self.state),patch.object(guards,'file_guard',side_effect=limited),patch.object(self.f.tools,'dump') as dump:
            with self.assertRaises(BackupBusy):self.save()
            dump.assert_not_called()
        self.assertEqual(budgets,[60]);self.assertEqual(previous.read_bytes(),b'previous verified ciphertext')
        self.assertFalse(self.f.backup.exists())
        with file_guard(self.state,backup=True):pass


    def test_backup_adapter_waits_for_short_singlerun_reader_before_snapshot(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        schema='fictional_vm_'+uuid4().hex[:12]
        started=threading.Event();acquired=threading.Event()
        def backup():
            started.set()
            with backup_single.schema_guard(self.q.dsn,schema,backup=True):
                acquired.set()
        with ThreadPoolExecutor(max_workers=1) as worker:
            with backup_single.schema_guard(self.q.dsn,schema):
                result=worker.submit(backup)
                self.assertTrue(started.wait(2))
                self.assertFalse(acquired.wait(0.1))
            result.result(timeout=3)
            self.assertTrue(acquired.is_set())

    def active(self):
        lease=self.q.claim('online-writer'); self.q.started(lease)
        work=self.f.executor.workspace(lease)/'work'; work.mkdir(mode=0o700,parents=True)
        (work/'mutable-person.csv').write_bytes(b'partial raw simulation output')
        self.f.f.sql("UPDATE attempts SET created_at=clock_timestamp()-interval '5 seconds',deadline=clock_timestamp()+interval '55 seconds' WHERE id=%s",(lease.attempt_id,))
        return lease

    def save(self, **kwargs):
        with service_state(self.state):
            return backup_live.create(self.q,self.state,self.f.backup,self.f.tools,**kwargs)

    def restore(self, **kwargs):
        return backup.restore(self.f.target_q,self.f.backup,self.f.target,self.f.target_tools,**kwargs)

    def test_completion_validates_rows_before_success_but_live_capture_reuses_exact_receipts(self):
        from . import csv_validation
        original=csv_validation.validate_annual_csv
        phases=[]
        def validate(*args,**kwargs):
            active=self.f.f.sql("SELECT phase,outcome FROM attempts WHERE phase<>'finished'")
            self.assertEqual(active,[dict(phase='running',outcome=None)])
            phases.append(active[0]['phase'])
            return original(*args,**kwargs)
        with patch.object(csv_validation,'validate_annual_csv',side_effect=validate) as parsed:
            completed=self.f.finish()
        self.assertEqual(parsed.call_count,1);self.assertEqual(phases,['running'])
        finished=self.f.f.sql('SELECT phase,outcome FROM attempts WHERE id=%s',(completed.attempt_id,))[0]
        self.assertEqual(finished,dict(phase='finished',outcome='success'))
        receipts=self.f.f.sql('SELECT actual_seed,output_fingerprint FROM repetitions WHERE attempt_id=%s ORDER BY ordinal',
                              (completed.attempt_id,))
        with patch.object(csv_validation,'validate_annual_csv',side_effect=AssertionError('Backup must not reparse validated rows')):
            self.save()
        manifest=backup.verify(self.f.backup)
        key='execution/'+completed.execution_key+'/work/output/run_1/csv/Person.csv'
        self.assertIn(key,manifest['state_tree']['files'])
        self.assertTrue(self.restore()['inactive'])
        with self.f.target_q._connection() as c:
            self.assertEqual(receipts,c.execute('SELECT actual_seed,output_fingerprint FROM repetitions WHERE attempt_id=%s ORDER BY ordinal',
                                               (completed.attempt_id,)).fetchall())
        self.assertEqual((self.state/key).read_bytes(),(self.f.target/key).read_bytes())
        self.assertTrue((self.f.target/GATE).exists())

    def test_first_experiment_can_be_removed_before_second_and_both_restore(self):
        from jasmine_web.batch import backup_guard as guard
        groups={str(self.f.exp):self.f.completed,str(self.f.provider_exp):self.f.provider_completed}
        keys={group:'execution/'+lease.execution_key+'/work/output/run_1/csv/Person.csv'
              for group,lease in groups.items()}
        saved={key:(self.state/key).read_bytes() for key in keys.values()}
        original=guard._OutputRelease.through
        calls=[]
        def copied(reader,group):
            original(reader,group)
            with guard.output_guard(self.state,partial=True) as through:
                self.assertEqual(str(through),group)
                self.assertEqual(group,sorted(groups)[len(calls)])
                calls.append(group)
                if len(calls)==1:
                    (self.state/keys[group]).unlink()
                    self.assertTrue((self.state/keys[max(groups)]).exists())
            with self.assertRaises(guard.BackupBusy),guard.file_guard(self.state):pass
        with patch.object(guard._OutputRelease,'through',copied):
            self.save()
        self.assertEqual(calls,sorted(groups))
        self.assertTrue(self.restore()['inactive'])
        for key,content in saved.items():
            self.assertEqual((self.f.target/key).read_bytes(),content)

    def test_late_removal_cannot_change_the_restored_raw_bytes(self):
        from jasmine_web.batch.backup_guard import BackupBusy,file_guard,output_guard
        from . import backup_visualiser
        key='execution/'+self.f.completed.execution_key+'/work/output/run_1/csv/Person.csv'
        saved=(self.state/key).read_bytes()
        original=backup_visualiser._capture_publications
        def during():
            with self.assertRaises(BackupBusy),output_guard(self.state):pass
        def after(*args,**kwargs):
            with self.assertRaises(BackupBusy),file_guard(self.state):pass
            with output_guard(self.state):
                (self.state/key).unlink()
            return original(*args,**kwargs)
        (self.state/backup_visualiser.ROOT).mkdir(mode=0o700,exist_ok=True)
        with patch.object(backup_visualiser,'_capture_publications',side_effect=after):
            self.save(after_snapshot=during)
        self.assertFalse((self.state/key).exists())
        self.assertTrue(self.restore()['inactive'])
        self.assertEqual((self.f.target/key).read_bytes(),saved)

    def test_completed_output_receipts_use_the_same_exported_snapshot(self):
        attempt=self.f.completed.attempt_id
        before=self.f.f.sql('SELECT actual_seed,output_fingerprint FROM repetitions WHERE attempt_id=%s ORDER BY ordinal',
                            (attempt,))
        def during():
            self.f.f.sql('UPDATE repetitions SET output_fingerprint=%s WHERE attempt_id=%s',('0'*64,attempt))
        with patch('deploy.multirun.csv_validation.validate_annual_csv',side_effect=AssertionError('Do not reparse')):
            self.save(after_snapshot=during)
        self.assertEqual(self.f.f.sql('SELECT output_fingerprint FROM repetitions WHERE attempt_id=%s',(attempt,)),
                         [dict(output_fingerprint='0'*64)])
        self.assertTrue(self.restore()['inactive'])
        with self.f.target_q._connection() as c:
            self.assertEqual(before,c.execute('SELECT actual_seed,output_fingerprint FROM repetitions WHERE attempt_id=%s ORDER BY ordinal',
                                             (attempt,)).fetchall())

    def test_private_chart_sources_reuse_validated_model_receipts_without_reparsing_scientific_rows(self):
        from .backup_output_receipts import verify_completed_output
        from .test_backup_visualiser import NativeVisualiserRestoreTests
        view=NativeVisualiserRestoreTests();view.f=self.f
        service=view.service(self.q,self.state)
        service.results.processing_catalogue=verify_completed_output
        selection=service.results.processing_selection(None,self.f.completed.job_id,owner=self.f.owner)
        with patch('deploy.multirun.csv_validation.validate_annual_csv',side_effect=AssertionError('Do not reparse validated rows')):
            with service.results.processing_sources(selection) as (sources,check,locks):
                check()
                self.assertEqual(len(sources),1)
                self.assertEqual([row['seed'] for row in sources[0]['configuration']['runs']],['606'])
                for row in sources[0]['files']:
                    receipt=file_hash(service.results.executor.root,row['path'])
                    self.assertEqual((receipt['bytes'],receipt['sha256']),(row['bytes'],row['sha256']))

    def assert_failed_output_capture_preserves_state(self,previous,before):
        from jasmine_web.batch.backup_guard import file_guard
        self.assertFalse(self.f.backup.exists())
        self.assertFalse(any(path.name.startswith('.backup-incomplete-') for path in self.f.root.iterdir()))
        self.assertEqual(previous.read_bytes(),b'previous verified ciphertext remains')
        self.assertEqual(self.f.f.sql('SELECT phase,outcome FROM attempts ORDER BY id'),before)
        # A failed validation must release retention locks so both ordinary
        # housekeeping and a later backup can proceed without a service restart.
        with file_guard(self.state):pass
        with file_guard(self.state,backup=True):pass

    def test_changed_raw_bytes_abort_live_capture_and_cleanly_allow_a_verified_retry(self):
        previous=self.f.root/'previous-verified.tar.gpg'
        previous.write_bytes(b'previous verified ciphertext remains')
        path=self.f.executor.workspace(self.f.completed)/'work/output/run_1/csv/Person.csv'
        original=path.read_bytes();path.write_bytes(original.replace(b',1,2',b',1,9'))
        self.assertNotEqual(original,path.read_bytes())
        before=self.f.f.sql('SELECT phase,outcome FROM attempts ORDER BY id')
        with patch('deploy.multirun.csv_validation.validate_annual_csv',side_effect=AssertionError('Do not reparse')):
            with self.assertRaisesRegex(ArtifactError,'differs from its PostgreSQL receipts'):self.save()
        self.assert_failed_output_capture_preserves_state(previous,before)
        path.write_bytes(original)
        with patch('deploy.multirun.csv_validation.validate_annual_csv',side_effect=AssertionError('Do not reparse')):
            self.save()
        self.assertTrue(self.restore()['inactive'])
        self.assertEqual(previous.read_bytes(),b'previous verified ciphertext remains')

    def test_changed_success_receipt_aborts_live_capture_without_changing_source_history(self):
        previous=self.f.root/'previous-verified.tar.gpg'
        previous.write_bytes(b'previous verified ciphertext remains')
        attempt=self.f.completed.attempt_id
        self.f.f.sql('UPDATE repetitions SET output_fingerprint=%s WHERE attempt_id=%s',('0'*64,attempt))
        before=self.f.f.sql('SELECT phase,outcome FROM attempts ORDER BY id')
        with patch('deploy.multirun.csv_validation.validate_annual_csv',side_effect=AssertionError('Do not reparse')):
            with self.assertRaisesRegex(ArtifactError,'differs from its PostgreSQL receipts'):self.save()
        self.assert_failed_output_capture_preserves_state(previous,before)
        self.assertEqual(self.f.f.sql('SELECT output_fingerprint FROM repetitions WHERE attempt_id=%s',(attempt,)),
                         [dict(output_fingerprint='0'*64)])

    def test_running_attempt_new_publication_and_heartbeat_continue_while_snapshot_stays_fixed(self):
        from jasmine_web.batch.backup_guard import BackupBusy
        from jasmine_web.batch.backup import table_inventory
        lease=self.active()
        original=self.f.f.sql('SELECT attempts,spent_seconds FROM jobs WHERE id=%s',(lease.job_id,))[0]
        with self.q._connection() as c: before=table_inventory(c,self.q)
        def during():
            self.q.heartbeat(lease)
            self.f.f.sql("UPDATE jobs SET input_issue='after exported snapshot' WHERE id=%s",(lease.job_id,))
            (self.state/'uploads/new-after-snapshot').write_bytes(b'new unreferenced upload')
            (self.f.executor.workspace(lease)/'work/mutable-person.csv').write_bytes(b'model continues writing')
            with self.assertRaises(BackupBusy): self.f.datasets.clear_uploads(self.f.owner,[])
        self.save(after_snapshot=during)
        manifest=backup.verify(self.f.backup)
        self.assertEqual(before,manifest['database'])
        self.assertNotIn('uploads/new-after-snapshot',manifest['state_tree']['files'])
        self.assertFalse(any(lease.execution_key in k for k in manifest['state_tree']['files']))
        self.assertEqual(original,self.f.f.sql('SELECT attempts,spent_seconds FROM jobs WHERE id=%s',(lease.job_id,))[0])
        self.restore()
        from psycopg import sql
        with self.f.target_q._connection() as c:
            row=c.execute('SELECT * FROM jobs WHERE id=%s',(lease.job_id,)).fetchone()
            self.assertEqual('retry_wait',row['state']); self.assertEqual(1,row['attempts'])
            self.assertGreaterEqual(row['spent_seconds'],5); self.assertLess(row['spent_seconds'],20)
            reps=c.execute('SELECT * FROM repetitions WHERE attempt_id=%s',(lease.attempt_id,)).fetchall()
            self.assertEqual(['606'],[r['expected_seed'] for r in reps])
            self.assertTrue(all(r['actual_seed'] is None for r in reps))
            self.assertEqual(0,c.execute('SELECT count(*) AS n FROM reservations WHERE released_at IS NULL').fetchone()['n'])
        with self.assertRaises(ArtifactError): backup.activate(self.f.target_q,self.f.backup,self.f.target,image_check=lambda _:None)
        with service_state(self.state),self.assertRaises(ArtifactError):
            backup.activate(self.f.target_q,self.f.backup,self.f.target,image_check=lambda _:None,source_isolated=True)
        backup.activate(self.f.target_q,self.f.backup,self.f.target,image_check=lambda _:None,source_isolated=True)
        self.assertFalse((self.f.target/GATE).exists())
        next_attempt=self.f.target_q.claim('recovered-worker')
        self.assertIsNotNone(next_attempt)
        self.assertEqual(lease.job_id,next_attempt.job_id); self.assertNotEqual(lease.attempt_id,next_attempt.attempt_id)
        self.assertEqual(lease.specification['seeds'],next_attempt.specification['seeds'])

    def test_interrupted_restore_is_idempotent_and_never_charges_offline_time(self):
        from jasmine_web.batch.backup import table_inventory
        lease = self.active()
        self.q.apply_queue_timing(lease_seconds=60, retry_delay_seconds=137)
        self.save()
        def interrupt(): raise RuntimeError('fictional interruption after native dump commit')
        with self.assertRaises(RuntimeError): self.restore(after_database=interrupt)
        self.restore(resume=True)
        with self.f.target_q._connection() as c:
            row = c.execute('SELECT j.eligible_at,a.finished_at FROM jobs j JOIN attempts a ON j.id=a.job_id '
                            'WHERE a.id=%s', (lease.attempt_id,)).fetchone()
            self.assertEqual(row['eligible_at']-row['finished_at'], timedelta(seconds=137))
            before=table_inventory(c,self.f.target_q)
        self.restore(resume=True)
        with self.f.target_q._connection() as c: self.assertEqual(before,table_inventory(c,self.f.target_q))

    def test_confirmed_growth_survives_restore_without_replaying_pending_changes(self):
        from jasmine_web.batch.policy import Resources
        from jasmine_web.batch.resource_recovery import RecoveryPolicy, effective
        self.q.cancel(self.f.owner,self.f.f.job(self.f.owner,self.f.queued)['id'])
        run=dict(id='baseline',parameters=self.f.configuration.editable_configuration())
        self.q.submit(self.f.owner,uuid4().hex,label='Growing recovery fixture',model_digest=IMAGE,
            dataset_id=self.f.dataset,seed_plan=['606'],run_sets=[run],resources=Resources(2000,4000,8000),
            resource_recovery=RecoveryPolicy(),heap_limits={'baseline':2048})
        lease=self.active()
        changed=self.q.reserve_resources(lease,'storage')
        lease=self.q.confirm_resources(changed,changed.pending_change['target_resources'])
        self.assertEqual(effective(lease)['storage_mib'],10000)
        pending=self.q.reserve_resources(lease,'memory')
        self.assertIsNotNone(pending.pending_change)
        source=self.f.f.sql('SELECT state,target_resources FROM resource_changes ORDER BY revision')
        self.save(); self.restore()
        with self.f.target_q._connection() as c:
            self.assertEqual(['confirmed','aborted'],[r['state'] for r in c.execute(
                'SELECT state FROM resource_changes ORDER BY revision').fetchall()])
            job=c.execute('SELECT next_resources,next_heap_mib,attempts FROM jobs WHERE id=%s',
                          (lease.job_id,)).fetchone()
            self.assertEqual(job['next_resources'],effective(lease))
            self.assertEqual(job['next_heap_mib'],2048); self.assertEqual(job['attempts'],1)
            self.assertEqual(0,c.execute("SELECT count(*) AS n FROM resource_changes WHERE state='pending'").fetchone()['n'])
        self.assertEqual(source,self.f.f.sql('SELECT state,target_resources FROM resource_changes ORDER BY revision'))
        backup.activate(self.f.target_q,self.f.backup,self.f.target,image_check=lambda _:None,source_isolated=True)
        retry=self.f.target_q.claim('restored-worker')
        self.assertEqual(retry.job_id,lease.job_id)
        self.assertEqual(retry.resources,effective(lease)); self.assertEqual(retry.heap_mib,lease.heap_mib)
        self.assertEqual(retry.specification,lease.specification)
        self.assertIsNone(retry.pending_change)

    def test_preventive_growth_reason_survives_restore_as_history_without_replaying_wait(self):
        from jasmine_web.batch.policy import Resources
        from jasmine_web.batch.resource_recovery import RecoveryPolicy
        self.q.cancel(self.f.owner,self.f.f.job(self.f.owner,self.f.queued)['id'])
        run=dict(id='baseline',parameters=self.f.configuration.editable_configuration())
        self.q.submit(self.f.owner,uuid4().hex,label='Preventive memory request',model_digest=IMAGE,
            dataset_id=self.f.dataset,seed_plan=['606'],run_sets=[run],resources=Resources(2000,4000,8000),
            resource_recovery=RecoveryPolicy(),heap_limits={'baseline':2048})
        lease=self.active()
        with patch.object(self.q,'available_for_batch',return_value=dict(cpu_millis=-2000,memory_mib=512,storage_mib=20000)):
            self.assertIsNone(self.q.reserve_resources(lease,'memory'))
        waiting=self.f.f.sql('SELECT resource_wait FROM jobs WHERE id=%s',(lease.job_id,))[0]['resource_wait']
        self.assertEqual(waiting,dict(kind='memory',reason='capacity',additional=dict(memory_mib=1024),
            available=dict(memory_mib=512),limited_by=['memory_mib']))
        notices=self.f.f.sql('SELECT id,context FROM problem_notifications WHERE job_id=%s ORDER BY id',(lease.job_id,))
        events=self.f.f.sql('SELECT * FROM resource_events WHERE attempt_id=%s ORDER BY id',(lease.attempt_id,))
        self.assertEqual(len(notices),2)
        self.assertTrue(all(row['context']['waiting']=={k:v for k,v in waiting.items() if k!='kind'} for row in notices))
        self.save();self.assertTrue(self.restore()['inactive'])
        with self.f.target_q._connection() as c:
            self.assertEqual(notices,c.execute('SELECT id,context FROM problem_notifications WHERE job_id=%s ORDER BY id',(lease.job_id,)).fetchall())
            self.assertEqual(events,c.execute('SELECT * FROM resource_events WHERE attempt_id=%s ORDER BY id',(lease.attempt_id,)).fetchall())
            job=c.execute('SELECT state,resource_wait,next_resources,next_heap_mib FROM jobs WHERE id=%s',(lease.job_id,)).fetchone()
            self.assertEqual(job['state'],'retry_wait');self.assertIsNone(job['resource_wait'])
            self.assertEqual(job['next_resources'],lease.resources);self.assertEqual(job['next_heap_mib'],2048)
            self.assertEqual(c.execute("SELECT count(*) AS n FROM resource_changes WHERE state='pending'").fetchone()['n'],0)
        self.assertEqual(self.f.f.sql('SELECT resource_wait FROM jobs WHERE id=%s',(lease.job_id,))[0]['resource_wait'],waiting)

    def test_cancel_retry_opt_out_exhaustion_and_revocation_remain_bounded(self):
        for case,expected in [('cancel','cancelled'),('opt-out','review'),('exhausted','review'),('revoked','review')]:
            with self.subTest(case=case):
                f=LiveBackupTests(); f.setUp(); self.addCleanup(f.doCleanups)
                lease=f.active()
                if case=='cancel': f.q.cancel(f.f.owner,lease.job_id)
                elif case=='opt-out': f.f.f.sql('UPDATE jobs SET auto_retry=false WHERE id=%s',(lease.job_id,))
                elif case=='exhausted': f.f.f.sql('UPDATE jobs SET spent_seconds=180 WHERE id=%s',(lease.job_id,))
                else: f.f.f.sql("UPDATE dataset_grants SET valid_until=clock_timestamp()-interval '1 second',follows_account=false WHERE dataset_id=%s",(f.f.dataset,))
                f.save(); f.restore()
                with f.f.target_q._connection() as c:
                    row=c.execute('SELECT state,attempts FROM jobs WHERE id=%s',(lease.job_id,)).fetchone()
                    self.assertEqual(expected,row['state']); self.assertEqual(1,row['attempts'])

    def test_receiving_uploads_are_excluded_and_only_target_receipts_mark_failed(self):
        self.active()
        self.f.f.sql("INSERT INTO uploads(id,pool_id,owner_id,name,reserved_bytes,state) VALUES ('receiving-test',%s,%s,'private.csv',10,'receiving')",(self.q.pool_id,self.f.owner))
        (self.state/'uploads/receiving-test').write_bytes(b'partial')
        self.save(); self.restore()
        with self.f.target_q._connection() as c:
            self.assertEqual('failed',c.execute("SELECT state FROM uploads WHERE id='receiving-test'").fetchone()['state'])
        self.assertEqual('receiving',self.f.f.sql("SELECT state FROM uploads WHERE id='receiving-test'")[0]['state'])
        self.assertNotIn('uploads/receiving-test',backup.verify(self.f.backup)['state_tree']['files'])

    def test_altered_retained_upload_cannot_publish_a_recovery_point(self):
        upload=self.f.f.sql("SELECT id FROM uploads WHERE state='ready'")[0]['id']
        (self.state/'uploads'/upload).chmod(0o600); (self.state/'uploads'/upload).write_bytes(b'changed')
        with self.assertRaises(ArtifactError): self.save()
        self.assertFalse(self.f.backup.exists())

    def test_shared_single_run_ownership_saved_exports_and_inactive_gate_survive_native_restore(self):
        from jasmine_web.vm_state import PostgresVMState, VMStateUnavailable
        from psycopg import sql
        schema='vm_backup_'+uuid4().hex[:12]
        shared=dict(pool_id=self.q.pool_id,schema=self.q.schema)
        vm=PostgresVMState(self.q.dsn,schema=schema,shared_pool=shared); self.addCleanup(vm.close); vm.migrate()
        with self.q._connection() as c:
            self.addCleanup(self.f.f.sql,'DROP SCHEMA '+schema+' CASCADE')
        sid=str(uuid4())
        vm.reserve_session(sid,dict(model_id='fictional',status='starting',memory_bytes=1024,admission_owner='alice',backend_secret='private',
            resources=dict(cpu_millis=1,memory_mib=1,storage_mib=1)),
            limit=10,memory_budget=1024**3,per_client=10,containers=lambda:[])
        original=vm.deployment_id()
        def capture(c,dsn,s,destination,source):
            directory=f'singlerun/{s}/'+hashlib.sha256(sid.encode()).hexdigest()
            root=destination/directory; root.mkdir(mode=0o700,parents=True)
            atomic_json(root/'parameters.json',{'seed':606,'endYear':2026})
            output=root/'output-0000.zip'
            with zipfile.ZipFile(output,'x') as archive: archive.writestr('saved/csv/Person.csv','fictional aggregate test')
            output.chmod(0o400)
            return dict(images=[IMAGE],sessions=[dict(id=sid,directory=directory,archives=[dict(id='output-0000',timestamp='closed-run',file=directory+'/output-0000.zip',**file_hash(root,output.name))],
                parameters=directory+'/parameters.json',active_output_omitted=True,download_allowed=True,expires_at=None)])
        self.active(); self.save(single_capture=capture); self.restore()
        restored=PostgresVMState(self.f.target_q.dsn,schema=schema,shared_pool=shared); self.addCleanup(restored.close)
        with self.assertRaises(VMStateUnavailable): restored.migrate()
        backup.activate(self.f.target_q,self.f.backup,self.f.target,image_check=lambda _:None,source_isolated=True)
        restored.migrate()
        record=restored.peek_session(sid)
        self.assertEqual('failed',record['status']); self.assertNotIn('backend_secret',record)
        self.assertNotEqual(original,restored.deployment_id())
        self.assertEqual(original,vm.deployment_id()); self.assertEqual('starting',vm.peek_session(sid)['status'])
        from jasmine_web.vm_recovery import download,expire_recovery
        response=download(record,'output-0000')
        self.assertEqual(200,response.status_code); response._saved_file.close()
        denied={**record,'recovery':{**record['recovery'],'download_allowed':False}}
        self.assertEqual(404,download(denied,'output-0000').status_code)
        self.assertEqual(404,download(record,'../output-0000').status_code)
        deadline=datetime.fromisoformat(record['recovery']['expires_at']).timestamp()
        self.assertFalse(expire_recovery(restored,sid,record,deadline-1))
        self.assertTrue(expire_recovery(restored,sid,record,deadline+1))
        self.assertIsNone(restored.peek_session(sid))

    def test_singlerun_controls_resume_before_bulk_multirun_verification(self):
        from jasmine_web.vm_state import PostgresVMState,VMStateUnavailable
        schema='vm_backup_'+uuid4().hex[:12]
        vm=PostgresVMState(self.q.dsn,schema=schema,shared_pool=dict(pool_id=self.q.pool_id,schema=self.q.schema))
        self.addCleanup(vm.close);vm.migrate();self.addCleanup(self.f.f.sql,'DROP SCHEMA '+schema+' CASCADE')
        sid=str(uuid4())
        vm.reserve_session(sid,dict(model_id='fictional',status='starting',memory_bytes=1024,admission_owner='alice',
            backend_secret='private',resources=dict(cpu_millis=1,memory_mib=1,storage_mib=1)),
            limit=10,memory_budget=1024**3,per_client=10,containers=lambda:[])
        captured=[];bulk=[]
        def capture(c,dsn,selected,destination,source):
            with self.assertRaises(VMStateUnavailable):
                with backup_single.schema_guard(dsn,selected):pass
            directory=f'singlerun/{selected}/'+hashlib.sha256(sid.encode()).hexdigest()
            (destination/directory).mkdir(mode=0o700,parents=True)
            captured.append(selected)
            return dict(images=[],sessions=[dict(id=sid,directory=directory,archives=[],parameters=None,
                active_output_omitted=False,download_allowed=False,expires_at=None)])
        original=backup_live.selected_files
        def verify(*args):
            self.assertEqual(captured,[schema])
            with backup_single.schema_guard(self.q.dsn,schema):bulk.append(True)
            return original(*args)
        with patch.object(backup_live,'selected_files',side_effect=verify):self.save(single_capture=capture)
        self.assertEqual(bulk,[True]);backup.verify(self.f.backup)
