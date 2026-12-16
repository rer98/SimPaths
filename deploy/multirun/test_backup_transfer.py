"""(C) Copyright 2026, by Ross Richardson

Exercise stopped donor settlement under the live backup fence. A fictional
Docker daemon and quota broker own only the disposable test workspaces.
@author ross richardson
"""
import sys
import unittest
from unittest.mock import patch

from deploy._workflow import frontend_path
sys.path.insert(0,str(frontend_path()))
sys.path.insert(0,str(frontend_path()/'tests/batch'))
from jasmine_web.batch.backup_guard import file_guard
from jasmine_web.batch.docker_executor import DockerExecutor
from jasmine_web.batch.local_executor import atomic_json, read_json
from jasmine_web.batch.policy import Conflict, Resources, fingerprint
from jasmine_web.batch.visualiser_handover import HandoverWorker
from jasmine_web.batch.workspace_quota import ChartWorkspaces, WorkspaceQuotas, WorkspaceQuotaUnavailable
from . import local_web
from .test_backup import DSN

IMAGE = 'sha256:'+'a'*64


class Fixture:
    def __init__(self, root, visualiser, lease):
        self.v = visualiser
        self.q = visualiser.queue
        self.lease = lease
        self.quotas = WorkspaceQuotas(root, '/fixture/unused')
        self.quotas._request = self.request
        self.connect()
        self.executor = DockerExecutor(root, approved_images=[IMAGE], docker=self,
                                       workspace_quotas=self.quotas)
        self.path = self.executor.workspace(lease)
        self.key = lease.execution_key
        self.removals = 0
        self.source_active = True
        self.grants = set()
        self.interrupt = False
        self.unfunded = False
        self.calls = []
        identifier = fingerprint(self.executor._identity(lease))
        policy = dict(image=IMAGE, resources=lease.resources, mounts=[], pids=128, user='1000')
        labels = {'jasmine.batch.identity':fingerprint(self.executor._identity(lease)),
                  'jasmine.batch.policy':fingerprint(policy)}
        memory = lease.resources['memory_mib'] * 1024**2
        host = dict(NetworkMode='none', Privileged=False, ReadonlyRootfs=True, Memory=memory,
                    MemorySwap=memory, NanoCpus=lease.resources['cpu_millis']*1000000,
                    PidsLimit=128, RestartPolicy=dict(Name='no'), CapDrop=['ALL'],
                    SecurityOpt=['no-new-privileges:true'], IpcMode='private')
        self.container = dict(Id=identifier, Image=IMAGE, Config=dict(User='1000',Labels=labels),
                              HostConfig=host, Mounts=[], State=dict(Status='exited',Running=False,ExitCode=0))
        atomic_json(self.path/'container-policy.json', policy)
        atomic_json(self.path/'create-intent.json', {})
        atomic_json(self.path/'container.json', dict(id=identifier))
        atomic_json(self.path/'exit.json', dict(container_id=identifier, execution_key=self.key,
                                                state='stopped', outcome='success', returncode=0))
        (self.path/'request').mkdir(mode=0o700,exist_ok=True)
        self.input = self.path/'request'/'fixture'
        self.input.write_bytes(b'temporary copy')
        self.input.chmod(0o600)
        self.protected = {p:p.read_bytes() for p in self.path.rglob('*') if p.is_file()}

    def connect(self):
        self.manager = self.quotas.chart_workspaces = self.v.chart_workspaces = ChartWorkspaces(self.quotas,self.v)

    def inspect(self, name):
        return self.container

    def call(self, *args):
        assert args == ('container','rm',self.container['Id'])
        self.container = None
        self.removals += 1

    def request(self, operation, *, key, **args):
        self.calls.append(operation)
        assert key == self.key
        if operation == 'chart_source_status':
            return dict(key=key, active=self.source_active)
        assert self.removals == 1 and self.container is None
        if operation == 'settle':
            self.source_active = False
            return dict(key=key, project_id=1, **args)
        assert operation == 'transfer_chart'
        writer = self.manager.writer_key(key)
        if not self.unfunded:
            assert self.source_active or writer in self.grants
            self.grants.add(writer)
            self.source_active = False
            if self.interrupt:
                self.interrupt = False
                raise WorkspaceQuotaUnavailable('Lost transfer acknowledgement')
        return dict(key=key, writer=writer, state='unfunded' if self.unfunded else 'active',
                    project_id=2, **args)

    def retire(self):
        with self.executor.exclusive():
            local_web.retire_finished(self.q,self.executor)

    def check_preserved(self, test):
        for path, value in self.protected.items():
            test.assertEqual(path.read_bytes(),value,str(path.relative_to(self.path)))
        test.assertFalse((self.path/'payload-retired.json').exists())
        test.assertFalse(self.retired())

    def retired(self):
        with self.q._connection() as c:
            return c.execute('SELECT 1 FROM workspace_retirements WHERE attempt_id=%s',
                             (self.lease.attempt_id,)).fetchone() is not None


@unittest.skipUnless(DSN, 'Use the disposable PostgreSQL suite')
class TransferTests(unittest.TestCase):
    def setUp(self):
        import test_processing_handover
        f = self.f = test_processing_handover.NativeHandoverTests()
        self.addCleanup(f.doCleanups)
        f.setUp(seeds=('606',),model_storage_mib=8192)
        self.addCleanup(f.v.close)
        from jasmine_web.batch.visualiser_storage import VisualiserStorage
        f.v.capacity = 40960*1024**2
        f.v.disk_storage = VisualiserStorage(f.v,enabled=True,physical=lambda:dict(
            free_bytes=10**12,committed_bytes=0,growth_committed_bytes=0,reserve_bytes=1))
        lease, _ = f.finish()
        self.state = f.q.backup_state = f.r.f.root
        self.donor, = f.q.pending_processing_handovers(f.v.handover_prefix)
        self.x = Fixture(f.r.executor.root,f.v,lease)

    def test_donor_builds_under_backup_then_retires_after_release(self):
        x = self.x
        with file_guard(self.state,backup=True):
            with self.assertRaises(BlockingIOError):
                x.manager.path(self.donor)
            x.retire()
            self.assertFalse(x.source_active)
            calls = list(x.calls)
            x.retire()
            self.assertEqual(x.calls,calls)
            self.assertIsNotNone(x.manager.path(self.donor))
            self.f.v._tick(HandoverWorker(self.donor))
            self.assertEqual(self.f.seen,[[x.lease.job_id]])
            self.assertEqual([r["state"] for _,r in x.v._entries()],["ready"])
            self.assertFalse(x.q.processing_handovers(x.v.handover_prefix))
            x.check_preserved(self)
        x.retire()
        self.assertTrue(x.retired())
        self.assertFalse(x.input.exists())
        self.assertTrue((x.path/'work/output-606.csv').exists())
        self.assertEqual(x.removals,1)
        self.assertEqual(len(x.grants),1)

    def test_interrupted_transfer_reconciles_on_restart(self):
        x = self.x
        with file_guard(self.state,backup=True):
            x.interrupt = True
            with self.assertRaisesRegex(WorkspaceQuotaUnavailable,'Lost transfer'):
                x.retire()
            x.connect()
            with self.assertRaises(BlockingIOError):
                x.manager.path(self.donor)
            x.retire()
            self.assertIsNotNone(x.manager.path(self.donor))
            self.assertEqual((x.removals,len(x.grants)),(1,1))
            x.check_preserved(self)

    def test_missing_exit_or_unconfirmed_container_cannot_transfer(self):
        x = self.x
        with file_guard(self.state,backup=True):
            exit_file = x.path/'exit.json'
            exit_file.unlink()
            x.retire()
            self.assertFalse(exit_file.exists())
            exit_file.write_bytes(x.protected[exit_file])
            container = x.container
            x.container = None
            x.retire()
            x.container = container
            for status in ['running','created','paused']:
                container['State'].update(Status=status,Running=status=='running')
                x.retire()
            container['State'].update(Status='exited',Running=False)
            container['HostConfig']['Privileged'] = True
            with self.assertRaises(Conflict):
                x.retire()
            self.assertEqual((x.removals,x.calls),(0,[]))
            x.check_preserved(self)

    def test_without_quota_transfer_the_backup_still_defers_cleanup(self):
        x = self.x
        x.quotas.chart_workspaces = None
        with file_guard(self.state,backup=True):
            x.retire()
            self.assertEqual((x.removals,x.calls),(0,[]))
            x.check_preserved(self)

    def test_reused_container_name_and_wrong_removal_proof_are_rejected(self):
        x = self.x
        with file_guard(self.state,backup=True):
            x.container['Id'] = 'd'*64
            with self.assertRaises(Conflict):
                x.retire()
            x.container = None
            atomic_json(x.path/'removed.json',dict(id='d'*64))
            x.retire()
            self.assertEqual((x.removals,x.calls),(0,[]))
            x.check_preserved(self)

    def test_unfunded_work_does_not_gain_a_workspace(self):
        x = self.x
        with file_guard(self.state,backup=True):
            x.unfunded = True
            x.retire()
            self.assertIsNone(x.manager.path(self.donor))
            self.assertFalse(x.grants)
            self.assertFalse(x.source_active)
            x.check_preserved(self)

    def test_withdrawn_reservation_is_ignored(self):
        x = self.x
        x.q.release_pending_handover(self.donor['processor'])
        with file_guard(self.state,backup=True):
            x.retire()
            self.assertEqual((x.removals,x.calls),(0,[]))
            x.check_preserved(self)

    def prepare_eight(self):
        from uuid import uuid4
        f, x = self.f, self.x
        f.sql('UPDATE pools SET storage_mib=120000, memory_mib=60000')
        f.q.submit(f.r.f.owner,uuid4().hex,label='More fictional donors',
                   model_digest=IMAGE,dataset_id=f.r.dataset,seed_plan=['606'],
                   run_sets=[dict(id='more-'+str(i), parameters={'name':'More '+str(i)}) for i in range(7)],
                   baseline='more-0',resources=Resources(2000,5120,8192))
        donors = {x.key:x}
        for _ in range(7):
            lease, _ = f.finish()
            donors[lease.execution_key] = Fixture(f.r.executor.root,f.v,lease)
        f.sql('UPDATE pools SET cpu_millis=hold_cpu+processing_cpu+8000')
        offers = f.q.pending_processing_handovers(f.v.handover_prefix)
        self.assertEqual(len(offers),8)
        self.assertEqual(sum(o['cpu_millis'] for o in offers),8000)
        self.assertIsNone(f.q.claim('waiting'))
        by_id = {d.container['Id']:d for d in donors.values()}
        x.connect()
        x.quotas._request = lambda op,**args: donors[args['key']].request(op,**args)
        class Daemon:
            def inspect(self,name):
                return (donors[name[8:]] if name.startswith('jasmine-') else by_id[name]).container
            def call(self,*args):
                return by_id[args[-1]].call(*args)
        x.executor.docker = Daemon()
        return donors, offers

    def test_eight_pending_donors_can_free_model_capacity_during_backup(self):
        f, x = self.f, self.x
        donors, offers = self.prepare_eight()
        with file_guard(self.state,backup=True):
            x.retire()
            self.assertTrue(all(x.manager.path(o) for o in offers))
            self.assertTrue(all(d.removals==1 and not d.source_active for d in donors.values()))
            self.assertIsNone(f.q.claim('still-funded'))
            for offer in offers[:2]:
                f.v._tick(HandoverWorker(offer))
            self.assertTrue(f.seen)
            self.assertIsNotNone(f.q.claim('capacity-after-preparation'))
            for d in donors.values():
                d.check_preserved(self)


@unittest.skipUnless(DSN, 'Use disposable native PostgreSQL with dump and restore tools')
class CaptureTests(unittest.TestCase):
    def test_transfer_after_snapshot_preserves_restorable_output(self):
        from . import backup_live, test_backup_handover
        from .maintenance import service_state
        h = test_backup_handover.NativeHandoverRecoveryTests()
        self.addCleanup(h.doCleanups)
        h.setUp()
        f = h.f
        v = h.service(h.q,f.state).visualiser
        self.addCleanup(v.close)
        h.q.cancel(f.owner,f.f.job(f.owner,f.queued)['id'])
        h.submit('Snapshot donor',['baseline','alternative'],Resources(2000,4000,8000))
        finish = h.q.finish
        def complete(*args,**kwargs):
            return finish(*args,**kwargs,handover=v.completion_handover)
        with patch.object(h.q,'finish',side_effect=complete):
            lease = f.finish()
        donor, = h.q.pending_processing_handovers(v.handover_prefix)
        x = Fixture(f.executor.root,v,lease)
        def transfer():
            x.retire()
            self.assertIsNotNone(x.manager.path(donor))
            x.check_preserved(self)
        with service_state(f.state):
            backup_live.create(h.q,f.state,f.backup,f.tools,after_snapshot=transfer)
        self.assertEqual(x.removals,1)
        self.assertTrue(f.restore()['inactive'])
        restored = f.target/'execution'/x.key
        for name in ('identity.json','exit.json','work/output/run_1/input/options.txt',
                     'work/output/run_1/csv/Person.csv','work/output/run_1/csv/BenefitUnit.csv'):
            self.assertEqual((restored/name).read_bytes(),x.protected[x.path/name])
        self.assertFalse((restored/'removed.json').exists())
        self.assertFalse((f.target/'execution'/x.manager.writer_key(x.key)).exists())
        self.assertFalse(f.target_q.processing_handovers(v.handover_prefix))
