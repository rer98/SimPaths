"""(C) Copyright 2026, by Ross Richardson

Disposable PostgreSQL proof of the actual VM application with a fictional executor.
Checks HTTPS access, worker completion/restart, health and operator pool changes.
@author ross richardson
"""
from contextlib import ExitStack, contextmanager, nullcontext
import io
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from deploy._workflow import frontend_path

FRONTEND = frontend_path()
sys.path.insert(0, str(FRONTEND))
sys.path.insert(0, str(FRONTEND/'tests'/'batch'))
from jasmine_web.batch.local_database import private_directory
from jasmine_web.batch.local_executor import LocalExecutor
from jasmine_web.batch.policy import Conflict, Resources
from jasmine_web.batch.store import Queue
from starlette.testclient import TestClient
from adapter_fixture import DummyAdapter
from browser_fixture import BrowserModel
from . import runtime
from .local_web import parse_args
from .resource_policy import LEGACY_POLICY

DSN = os.environ.get('JASMINE_BATCH_TEST_DSN')


def until(function):
    deadline = time.monotonic()+15
    while time.monotonic() < deadline:
        value = function()
        if value:
            return value
        time.sleep(.05)
    raise AssertionError('VM proof timed out')


class FixtureExecutor(LocalExecutor):
    """A stopped-process cleanup contract for the fictional VM assembly."""
    workspace_quotas=None
    pipeline_storage=None

    def cleanup(self,lease):
        self._require_guard()
        if self.inspect(lease)['state']!='stopped':
            raise Conflict('Fixture process termination is unconfirmed')


def idle_visualiser():
    """A scheduler with no pending chart work still has a processor and cache lifecycle."""
    stop = Event()
    return SimpleNamespace(max_workers=2, prepare_completions=Mock(return_value=False),
        discover=Mock(return_value=0), pending_demand=lambda:dict(queued=0,running=0), completion_handover=Mock(),
        stop=stop, tick=Mock(return_value=False), retire=Mock(return_value=False), close=stop.set)


class NotificationCycleTests(unittest.TestCase):
    def setUp(self):
        self.service = SimpleNamespace(**{name: Mock() for name in (
            'notifications', 'retention', 'completions', 'account_reminders', 'release_retirement')})
        for group in (self.service.notifications, self.service.retention, self.service.completions,
                      self.service.account_reminders):
            group.deliver_one.return_value = False
        for group in (self.service.notifications, self.service.retention, self.service.completions):
            group.deliver_pending.return_value = False
        self.service.completions.reconcile.return_value = False
        self.service.notifications.reconcile.side_effect = self.service.retention.reconcile
        self.capacity = Mock()

    def run_cycle(self):
        runtime.notification_cycle(self.service, self.capacity, 'https://example.org', Event())

    def test_idle_pass_reconciles_retention_once_and_drains_only_busy_queues(self):
        self.service.account_reminders.deliver_one.return_value = True
        self.run_cycle()
        self.service.retention.reconcile.assert_called_once_with()
        self.service.retention.deliver_pending.assert_called_once_with()
        self.service.retention.deliver_one.assert_not_called()
        for group in (self.service.notifications, self.service.completions):
            group.reconcile.assert_called_once_with()
            group.deliver_pending.assert_called_once_with()
            group.deliver_one.assert_not_called()
        self.assertEqual(self.service.account_reminders.deliver_one.call_count, 5)

    def test_full_completion_event_page_keeps_discovering_while_draining(self):
        self.service.completions.reconcile.return_value = True
        self.service.completions.deliver_one.side_effect = [True, False]
        self.run_cycle()
        self.assertEqual(self.service.completions.deliver_one.call_count, 2)
        self.service.completions.deliver_pending.assert_not_called()

    def test_earlier_notifiers_can_deliver_with_only_the_standalone_method(self):
        for group in (self.service.notifications, self.service.completions):
            del group.deliver_pending
        self.run_cycle()
        self.service.notifications.deliver_one.assert_called_once_with()
        self.service.completions.deliver_one.assert_called_once_with()

    def test_failures_are_isolated_and_retried_next_cycle(self):
        self.service.release_retirement.tick.side_effect = RuntimeError('private context')
        self.service.notifications.reconcile.side_effect = ValueError('private context')
        self.service.completions.deliver_pending.side_effect = RuntimeError('private context')
        with patch('sys.stdout', new_callable=io.StringIO) as output:
            self.run_cycle()
        self.assertNotIn('private context', output.getvalue())
        self.assertIn('RuntimeError (release retirement)', output.getvalue())
        self.service.notifications.deliver_pending.assert_not_called()
        self.service.retention.deliver_one.assert_called_once_with()
        self.service.completions.deliver_pending.assert_called_once_with()
        self.service.account_reminders.deliver_one.assert_called_once_with()
        self.service.release_retirement.tick.side_effect = None
        self.service.notifications.reconcile.side_effect = self.service.retention.reconcile
        self.service.completions.deliver_pending.side_effect = None
        self.run_cycle()
        self.service.notifications.deliver_pending.assert_called_once_with()
        self.service.retention.deliver_pending.assert_called_once_with()


class DispatcherHealthTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.health = runtime.DispatcherHealth(clock=lambda: self.now)
        self.queue = Mock()
        self.queue.waiting_candidate.return_value = 'job-a'
        self.busy = type('LockNotAvailable', (Exception,), {'sqlstate': '55P03'})()

    def sample(self, seconds=60):
        self.now += seconds
        self.health.observe(self.queue)
        return self.health.stalled()

    def test_startup_unexpected_failure_and_database_outage_still_fail_closed(self):
        stop = Event()
        db = Mock()
        self.queue._connection.return_value = nullcontext(db)
        def ready():
            return self.health.readiness(self.queue, stop)['ready']
        self.health.failed(self.busy)
        self.assertFalse(ready())
        self.queue._connection.assert_not_called()
        self.health.web = (True, '')
        self.health.failed(self.busy)
        self.assertTrue(ready())
        db.execute.assert_called_once_with('SELECT 1')
        db.execute.side_effect = RuntimeError('private diagnostics')
        self.assertFalse(ready())
        db.execute.side_effect = None
        self.health.failed(RuntimeError())
        self.health.failed(self.busy)
        self.assertFalse(ready())
        self.health.web = (True, '')
        stop.set()
        self.assertFalse(ready())

    def test_only_sustained_observed_demand_warns_and_real_progress_rearms(self):
        self.assertFalse(self.sample(25))
        self.queue.waiting_candidate.assert_not_called()
        self.assertFalse(self.sample(35))
        self.assertFalse(self.sample(5))
        self.queue.waiting_candidate.assert_called_once_with(require_capacity=True)
        self.queue.waiting_candidate.return_value = None
        self.assertFalse(self.sample())
        self.queue.waiting_candidate.return_value = 'job-b'
        for _ in range(10):
            self.assertFalse(self.sample())
        self.assertTrue(self.sample())
        self.health.progress()
        self.assertFalse(self.health.stalled())
        self.assertFalse(self.sample())
        def claim_during_observation(**kwargs):
            self.health.progress()
            return 'job-b'
        self.queue.waiting_candidate.side_effect = claim_during_observation
        self.assertFalse(self.sample())
        self.assertIsNone(self.health.waiting)

    def test_uncertain_read_does_not_confirm_or_rearm_an_incident(self):
        for _ in range(11):
            self.sample()
        self.assertTrue(self.health.stalled())
        self.queue.waiting_candidate.side_effect = RuntimeError()
        with self.assertRaises(RuntimeError):
            self.sample()
        self.assertIsNone(self.health.stalled())
        self.queue.waiting_candidate.side_effect = None
        self.assertTrue(self.sample())
        self.queue.waiting_candidate.return_value = 'job-b'
        self.assertFalse(self.sample())
        self.assertFalse(self.sample(600))  # A gap cannot establish ten minutes of continuous demand.


@unittest.skipUnless(DSN, 'Use disposable PostgreSQL')
class FinishedWorkspaceTests(unittest.TestCase):
    def setUp(self):
        from test_attempt_cleanup import AttemptCleanupTests
        self.f = AttemptCleanupTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()

    def scan(self, cleanup):
        from .local_web import retire_finished
        from jasmine_web.batch.worker import AdmissionTiming
        timing = AdmissionTiming()
        with self.f.executor.exclusive(), patch.object(self.f.executor, 'cleanup', cleanup, create=True):
            retire_finished(self.f.q, self.f.executor, timing=timing)
        return timing

    def test_recovered_marker_needs_no_second_cleanup_and_a_fresh_pass_skips_the_workspace(self):
        from . import local_web
        lease,path,_ = self.f.attempt(outcome='success')
        cleanup = Mock()
        record = local_web._record_workspace_retirements
        def lose_receipt(queue, attempts):
            if attempts:
                raise RuntimeError('Lost database connection')
            record(queue, attempts)
        with patch.object(local_web, '_record_workspace_retirements', side_effect=lose_receipt):
            with self.assertRaisesRegex(RuntimeError, 'Lost database'):
                self.scan(cleanup)
        cleanup.assert_called_once()
        self.assertTrue((path/'payload-retired.json').is_file())
        self.assertFalse((path/'work/input').exists())
        self.assertTrue((path/'work/output/partial.csv').exists())
        self.assertFalse(self.f.sql('SELECT * FROM workspace_retirements'))
        with patch.object(self.f.q, '_lease', side_effect=AssertionError('Loaded settled specification')):
            timing = self.scan(cleanup)
        self.assertEqual(timing.counts['finished_workspace_already_retired'], 1)
        self.assertEqual(self.f.sql('SELECT attempt_id::text AS id FROM workspace_retirements'),[dict(id=lease.attempt_id)])
        with patch.object(self.f.executor, 'workspace', side_effect=AssertionError('Reopened retired workspace')):
            self.assertEqual(self.scan(cleanup).counts['finished_attempt_rows'],0)
        cleanup.assert_called_once()

    def test_selection_waits_for_finished_and_partial_cleanup_and_rechecks_missing_workspaces(self):
        completed,workspace,_ = self.f.attempt(outcome='success')
        partial,partial_path,_ = self.f.attempt('bob',verified=True)
        failed,_,_ = self.f.attempt('carol')
        other = workspace.with_name('temporarily-unavailable')
        workspace.rename(other)
        cleanup = Mock()
        before = self.scan(cleanup)
        self.assertEqual(before.counts['finished_attempt_rows'],1)
        self.assertEqual(before.counts['finished_workspace_missing'],1)
        cleanup.assert_not_called()
        other.rename(workspace)
        self.f.retire()
        self.f.sql('UPDATE reservations SET released_at=NULL WHERE attempt_id=%s',(completed.attempt_id,))
        self.assertEqual(self.scan(cleanup).counts['finished_workspace_retired'],1)
        self.assertTrue((partial_path/'work/output/partial.csv').is_file())
        self.f.sql('UPDATE reservations SET released_at=now() WHERE attempt_id=%s',(completed.attempt_id,))
        self.assertEqual(self.scan(cleanup).counts['finished_workspace_retired'],1)
        confirmed = {row['id'] for row in self.f.sql('SELECT attempt_id::text AS id FROM workspace_retirements')}
        self.assertEqual(confirmed,{completed.attempt_id,partial.attempt_id})
        self.assertNotIn(failed.attempt_id,confirmed)
        self.assertEqual(self.scan(cleanup).counts['finished_attempt_rows'],0)


@unittest.skipUnless(DSN, 'Use vm_proof.py with disposable PostgreSQL')
class VMRuntimeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='simpaths-vm-test-')
        self.addCleanup(temporary.cleanup)
        self.state = private_directory(Path(temporary.name)/'private')
        self.schema = 'test_vm_'+uuid4().hex
        self.q = Queue(DSN, 'vm-test', schema=self.schema)
        self.q.migrate()
        self.addCleanup(self.drop_schema)
        self.args = parse_args(['serve', '--console-codes'])
        self.args.state = self.state
        self.mail = {}
        async def deliver(email, code): self.mail[email] = code
        self.deliver = deliver
        self.access, self.datasets, self.preparations, self.keys = runtime.create_registry(
            self.args, self.q, self.state, deliver)
        self.owner = self.access.approve_email('alice@example.org')
        self.image = 'sha256:'+'a'*64
        self.release = {'approved': dict(image=self.image, jar=self.state/'test.jar', defaults=self.state,
                                        resource_policy=LEGACY_POLICY)}
        self.origin = 'https://multirun.example.org'
        self.patches = ExitStack(); self.addCleanup(self.patches.close)
        self.patches.enter_context(patch.object(runtime, 'frozen_release', return_value=self.release))
        self.patches.enter_context(patch.object(runtime, 'BrowserModel', side_effect=lambda *a, **kw: BrowserModel(self.state)))
        self.patches.enter_context(patch.object(runtime, 'DockerExecutor', side_effect=lambda root, **kw: FixtureExecutor(root)))
        adapter = DummyAdapter(delay=.1)
        adapter.preparation = SimpleNamespace(retire_failed=lambda *a, **kw: None)
        self.patches.enter_context(patch.object(runtime, 'DispatchAdapter', return_value=adapter))
        self.patches.enter_context(patch('deploy.multirun.queue_adapter.result_name',
            side_effect=lambda run: run['parameters'].get('name', run['id'])))

    def drop_schema(self):
        from psycopg import sql
        with self.q._connection() as c:
            c.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.schema)))

    def test_registry_restarts_with_operator_applied_queue_timing(self):
        self.args.lease_seconds = 75
        self.args.retry_delay_seconds = 17
        with self.assertRaises(Conflict):
            runtime.create_registry(self.args, self.q, self.state, self.deliver)
        self.q.apply_queue_timing(lease_seconds=75, retry_delay_seconds=17)
        runtime.create_registry(self.args, self.q, self.state, self.deliver)
        with self.q._connection() as c:
            row = c.execute('SELECT policy FROM pools WHERE id=%s', (self.q.pool_id,)).fetchone()
        self.assertEqual((row['policy']['lease_seconds'], row['policy']['retry_delay_seconds']), (75, 17))

    def app(self, **kwargs):
        return runtime.create_application(self.args, self.q, self.state, self.access,
            self.datasets, self.preparations, self.keys, self.image, self.origin, **kwargs)

    def sign_in(self, client):
        client.headers['Origin'] = self.origin
        challenge = client.post('/api/code', json=dict(email='alice@example.org')).json()['challenge']
        result = client.post('/api/verify', json=dict(challenge=challenge, code=self.mail['alice@example.org']))
        self.assertTrue(result.json()['authorised'], result.text)
        client.headers['X-CSRF-Token'] = result.json()['csrf']
        return result

    def test_personal_storage_reader_is_wired_without_requiring_an_administrator_role(self):
        from .account_storage import AccountStorage
        app=self.app()
        self.assertIsInstance(self.access.account_storage_reader,AccountStorage)
        reader=self.access.account_storage_reader
        self.addCleanup(lambda:reader._thread and reader._thread.join(10))
        with TestClient(app,base_url=self.origin) as client:
            self.sign_in(client)
            value=client.get('/api/account/storage')
            self.assertEqual(value.status_code,200,value.text)
            if reader._thread:reader._thread.join(10)
            value=client.get('/api/account/storage').json()
            self.assertIn(value['measure_state'],('ready','incomplete'))
            self.assertEqual(set(value),{'format','observed_at','measure_state','usage'})
            self.assertNotIn(self.owner,str(value))
    def dataset(self, provider=False):
        if provider:
            key = self.datasets.register_provider('b'*64)
            self.q.grant_dataset(self.owner, key)
        else:
            upload = self.datasets.receive(self.owner, 'population.csv', io.BytesIO(b'abc'), expected_bytes=3)
            key = self.datasets.publish(self.owner, 'b'*64, uploads=[upload])
        location = self.state/key; location.mkdir()
        self.preparations.register_location(key, location=str(location), image=self.image)
        return key

    def test_private_executor_constructs_no_http_application_and_owns_processors(self):
        import asyncio
        import threading
        with patch('jasmine_web.batch.browser.create_app',side_effect=AssertionError('No private HTTP app')):
            bundle=self.app(private_service=True)
        self.assertEqual(set(bundle.ready()),{'ready','worker_status'})
        self.assertFalse(bundle.ready()['ready'])
        visualiser=SimpleNamespace(stop=threading.Event(),ticks=0,retired=0)
        def tick():visualiser.ticks+=1
        def retire():visualiser.retired+=1
        visualiser.tick=tick
        visualiser.retire=retire
        visualiser.close=visualiser.stop.set
        bundle.service.visualiser=visualiser
        downloads=bundle.service.results.downloads
        with patch.object(downloads,'retire',wraps=downloads.retire) as retired, \
                patch.object(downloads,'close',wraps=downloads.close) as closed:
            async def exercise():
                async with bundle.lifespan(None):
                    for _ in range(300):
                        if bundle.ready()['ready'] and visualiser.ticks and visualiser.retired:
                            break
                        await asyncio.sleep(.05)
                    self.assertTrue(bundle.ready()['ready'])
                    self.assertGreater(visualiser.ticks,0)
                    self.assertGreater(visualiser.retired,0)
                self.assertTrue(visualiser.stop.is_set())
            asyncio.run(exercise())
            self.assertTrue(retired.called)
            closed.assert_called_once()
        self.assertFalse(any(t.is_alive() and t.name in ('multirun-private-cache','multirun-private-visualiser')
                             for t in threading.enumerate()))

    def test_private_executor_health_hides_database_details(self):
        bundle=self.app(private_service=True)
        import asyncio
        async def exercise():
            async with bundle.lifespan(None):
                for _ in range(300):
                    if bundle.ready()['ready']:break
                    await asyncio.sleep(.05)
                with patch.object(self.q,'_connection',side_effect=RuntimeError('PRIVATE_DSN_SECRET')):
                    result=bundle.ready()
                    self.assertFalse(result['ready'])
                    self.assertNotIn('PRIVATE_DSN_SECRET',json.dumps(result))
        asyncio.run(exercise())

    def test_public_http_rpc_pipeline_and_frontend_restart_preserve_active_job(self):
        """Exercise wire framing and real domain/DB state; native UID checks are separate."""
        import asyncio
        import socket
        import threading
        from jasmine_web.batch import service_rpc as rpc
        from jasmine_web.batch.local_executor import Command
        from jasmine_web.batch.remote_service import RemoteService
        from .vm_frontend import create_public_application

        class PairClient(rpc.RPCClient):
            # Only replace connection establishment. Framing, serialization,
            # upload streaming and the private dispatcher remain production code.
            # socketpair is same-UID: privilege_probe.py checks the installed UIDs.
            def __init__(self, server):
                super().__init__('/unused/socket', os.getuid()+1, timeout=15)
                self.server, self.workers = server, []

            def _connect(self, operation, values, *, deadline=None):
                public, private = socket.socketpair()
                def handle():
                    with private:
                        self.server._handle(private)
                worker = threading.Thread(target=handle, daemon=True)
                self.workers.append(worker)
                worker.start()
                rpc._write_frame(public, json.dumps(dict(operation=operation, values=values)).encode())
                return public

            def drain(self):
                for worker in self.workers:
                    worker.join(5)
                    if worker.is_alive():
                        raise AssertionError('Private RPC operation failed to drain')

        release = self.state/'release-fictional-job'
        class GatedAdapter(DummyAdapter):
            def command(self, lease, work):
                command = super().command(lease, work)
                script = ('import pathlib,runpy,sys,time\n'
                          'deadline=time.monotonic()+30\n'
                          'while not pathlib.Path(sys.argv[1]).exists():\n'
                          ' if time.monotonic()>deadline: raise SystemExit(1)\n'
                          ' time.sleep(.02)\n'
                          'runpy.run_path(sys.argv[2],run_name="__main__")\n')
                return Command((sys.executable, '-c', script, str(release), command.argv[1]), {})
        adapter = GatedAdapter(delay=.01)
        adapter.preparation = SimpleNamespace(retire_failed=lambda *a, **kw: None)
        with patch.object(runtime, 'DispatchAdapter', return_value=adapter):
            bundle = self.app(private_service=True)
        server = rpc.RPCServer(bundle.service, '/unused/socket', web_uid=os.getuid()+1, health=bundle.ready)
        clients = []

        def public_application():
            client = PairClient(server)
            clients.append(client)
            return create_public_application(RemoteService(client), self.origin)

        def attempt_ids(experiment):
            with self.q._connection() as connection:
                return [str(row['id']) for row in connection.execute(
                    'SELECT id FROM attempts WHERE job_id IN '
                    '(SELECT id FROM jobs WHERE experiment_id=%s) ORDER BY id', (experiment,)).fetchall()]

        def workflow():
            with TestClient(public_application(), base_url=self.origin) as public:
                until(lambda: public.get('/healthz').status_code == 200)
                self.sign_in(public)
                self.assertEqual(public.get('/api/dashboard').status_code, 200)
                upload = public.post('/api/uploads', content=b'abc', headers={
                    'Content-Type':'application/octet-stream', 'X-Upload-Name':'population.csv'})
                self.assertEqual(upload.status_code, 201, upload.text)
                # Trusted preparation fixture supplies the small prepared dataset;
                # its source upload reached private storage through the HTTP/RPC path.
                dataset = self.datasets.publish(self.owner, 'b'*64, uploads=[upload.json()['id']])
                location = self.state/dataset
                location.mkdir()
                self.preparations.register_location(dataset, location=str(location), image=self.image)
                form = dict(name='Private executor RPC proof',
                    common=dict(population=20, start_year=2019, end_year=2020), repetitions=2,
                    baseline='first', auto_retry=False,
                    run_sets=[dict(id='first', name='Baseline example', model_args={})])
                review = public.post('/api/review-experiment', json=dict(dataset=dataset, form=form))
                self.assertEqual(review.status_code, 200, review.text)
                submitted = public.post('/api/submit', json=dict(key='rpc-native-proof', review=review.json()['review']))
                self.assertEqual(submitted.status_code, 201, submitted.text)
                experiment = submitted.json()['id']
                def active():
                    status = public.get('/api/experiments/'+experiment).json()
                    return status if status.get('jobs') and status['jobs'][0]['state'] == 'active' else None
                started = until(active)
                selection = public.post('/api/review-experiment-retries', json=dict(experiment=experiment))
                self.assertEqual(selection.status_code, 200, selection.text)
                self.assertEqual(selection.json()['jobs'], [])
                cancellable = public.post('/api/review-experiment-cancellation', json=dict(experiment=experiment))
                self.assertEqual(cancellable.status_code, 200, cancellable.text)
                self.assertEqual([j['id'] for j in cancellable.json()['jobs']], [started['jobs'][0]['id']])
                unconfirmed = '/api/experiment-cancellations/' + cancellable.json()['request_id']
                self.assertEqual(public.get(unconfirmed).status_code, 404)
                original_attempts = attempt_ids(experiment)
                self.assertEqual(len(original_attempts), 1)
                cookies = dict(public.cookies)
            self.assertTrue(bundle.ready()['ready'])
            self.assertFalse(release.exists())
            with TestClient(public_application(), base_url=self.origin) as restarted:
                restarted.cookies.update(cookies)
                restarted.headers['Origin'] = self.origin
                session = restarted.get('/api/session')
                self.assertTrue(session.json()['signed_in'], session.text)
                resumed = restarted.get('/api/experiments/'+experiment)
                self.assertEqual(resumed.status_code, 200, resumed.text)
                self.assertEqual(resumed.json()['jobs'][0]['id'], started['jobs'][0]['id'])
                self.assertEqual(resumed.json()['jobs'][0]['state'], 'active')
                self.assertEqual(attempt_ids(experiment), original_attempts)
                release.touch()
                def completed():
                    status = restarted.get('/api/experiments/'+experiment).json()
                    return status if status.get('jobs') and all(j['state']=='succeeded' for j in status['jobs']) else None
                completed_status = until(completed)
                self.assertEqual(completed_status['jobs'][0]['attempts'], 1)
                self.assertEqual(attempt_ids(experiment), original_attempts)
                self.assertEqual(restarted.get('/api/dashboard').status_code, 200)

        async def exercise():
            async with bundle.lifespan(None):
                try:
                    await asyncio.to_thread(workflow)
                finally:
                    release.touch()
                    for client in clients:
                        client.drain()
        asyncio.run(exercise())

    def test_https_sign_in_secure_cookies_origin_host_and_revocation(self):
        app = self.app()
        self.assertFalse(app.state.submissions.allow_deadline_credit)
        with TestClient(app, base_url=self.origin) as client:
            until(lambda: client.get('/healthz').status_code == 200)
            result = self.sign_in(client)
            cookie = result.headers['set-cookie'].lower()
            for expected in ('secure', 'httponly', 'samesite=strict'): self.assertIn(expected, cookie)
            self.assertFalse(client.get('/api/session').json()['local_codes'])
            self.assertEqual(client.get('/api/session', headers={'Host':'wrong.example.org'}).status_code, 400)
            self.assertEqual(client.post('/api/logout', json={}, headers={'Origin':'https://wrong.example.org'}).status_code, 403)
            self.access.approve_email('alice@example.org', seconds=None)
            self.assertEqual(client.get('/api/dashboard').status_code, 403)

    def test_opt_in_monitor_lifecycle_records_http_and_host_without_owner_data(self):
        from jasmine_web.batch.observability import history
        self.args.operational_metrics=True
        app=self.app()
        monitor=app.state.submissions.monitor
        with TestClient(app,base_url=self.origin) as client:
            until(lambda:client.get('/healthz').status_code==200)
            self.sign_in(client)
            self.assertEqual(client.get('/api/dashboard').status_code,200)
            self.assertEqual(client.get('/api/session?private-canary=secret').status_code,200)
        self.assertFalse(monitor.thread.is_alive())
        record=history(self.q)
        self.assertTrue(record['recorded'])
        self.assertTrue(any(r['kind']=='http' for r in record['measurements']))
        self.assertTrue(any(r['kind']=='host' for r in record['measurements']))
        text=json.dumps(record)
        for value in ('alice@example.org','private-canary','secret',DSN):self.assertNotIn(value,text)

    def test_restore_marker_blocks_application_and_registry_before_assembly_changes(self):
        from .artifacts import ArtifactError
        from .maintenance import GATE
        from jasmine_web.batch.backup import table_inventory
        from jasmine_web.batch.local_executor import atomic_json
        with self.q._connection() as c: before=table_inventory(c,self.q)
        atomic_json(self.state/GATE,dict(phase='verified'))
        with self.assertRaises(ArtifactError):self.app()
        with self.assertRaises(ArtifactError):
            runtime.create_registry(self.args,self.q,self.state,self.deliver)
        with self.q._connection() as c:self.assertEqual(table_inventory(c,self.q),before)
        self.assertFalse((self.state/'operator-settings.json').exists())

    def test_running_application_and_offline_maintenance_exclude_each_other(self):
        from .artifacts import ArtifactError
        from .maintenance import state_guard
        from jasmine_web.batch.backup import database_guard
        with TestClient(self.app(),base_url=self.origin) as client:
            until(lambda:client.get('/healthz').status_code==200)
            with self.assertRaises(ArtifactError):
                with state_guard(self.state,exclusive=True):pass
            with self.assertRaises(Conflict):
                with database_guard(self.q,exclusive=True):pass
        with state_guard(self.state,exclusive=True),self.assertRaises(ArtifactError):self.app()

    @patch('jasmine_web.batch.worker.scheduler_timings_enabled', new=lambda: True)
    def test_drain_skips_candidate_and_quota_work_while_retiring_completed_work(self):
        from jasmine_web.batch.update_admission import request
        from jasmine_web.batch.preparation_scheduler import PreparationScheduler
        app = self.app()
        service = app.state.submissions
        service.visualiser = idle_visualiser()
        service.preparation_scheduler = PreparationScheduler(self.q,service.visualiser)
        request(self.q,'c'*64,mode='drain')
        seen = Event()
        observations = []
        def record(timing, last_idle):
            observations.append((dict(timing.decisions),set(timing.stages)))
            seen.set()
            return last_idle
        with patch.object(runtime.AdmissionTiming,'publish',new=record), TestClient(app,base_url=self.origin):
            self.assertTrue(seen.wait(30))
        decisions,stages = observations[0]
        self.assertEqual(decisions.get('update_pause'),1)
        self.assertTrue({'poll_running','cleanup','visualiser_completions'} <= stages)
        self.assertFalse({'candidate_storage','cpu_rebalance','final_cpu_rebalance','claim'} & stages)

    @patch('jasmine_web.batch.worker.scheduler_timings_enabled', new=lambda: True)
    def test_idle_cleanup_deadline_preserves_admission_and_completion(self):
        from jasmine_web.batch.preparation_scheduler import PreparationScheduler
        dataset = self.dataset(provider=True)
        app = self.app()
        service = app.state.submissions
        visualiser = idle_visualiser()
        service.visualiser = visualiser
        service.preparation_scheduler = PreparationScheduler(self.q, visualiser)
        clock = Mock(return_value=100)
        passes = []
        handovers = []
        visualiser.completion_handover.side_effect = lambda *args: handovers.append(len(passes))

        def record(timing, last_idle):
            passes.append(timing)
            if len(passes) == 2:
                clock.return_value += runtime.DISPATCH_HOUSEKEEPING_SECONDS
            return last_idle

        with patch.object(runtime, 'time', SimpleNamespace(monotonic=clock)), \
                patch.object(runtime.AdmissionTiming, 'publish', new=record), TestClient(app, base_url=self.origin):
            until(lambda: len(passes) >= 4)
            self.assertEqual(['cleanup' in p.stages for p in passes[:4]], [True, False, True, False])
            self.assertEqual(['retention' in p.stages for p in passes[:4]], [True, False, True, False])
            self.assertTrue(all({'poll_running', 'visualiser_completions', 'claim'} <= p.stages.keys()
                                for p in passes[:4]))

            # Keep the cleanup clock frozen while a newly submitted job starts and finishes.
            self.q.submit(self.owner, 'after-idle', label='After idle', model_digest=self.image,
                          dataset_id=dataset, seed_plan=['606'], run_sets=[dict(id='model', parameters={})],
                          resources=Resources(300,128,256))
            until(lambda: handovers and len(passes) > handovers[0])
            launch, = [p for p in passes if 'executor_start' in p.stages]
            self.assertNotIn('cleanup', launch.stages)
            finish = passes[handovers[0]]
            self.assertEqual(finish.counts['finished_attempt_rows'], 1)
            self.assertIn('retention', finish.stages)
            visualiser.completion_handover.assert_called_once()

    @patch('jasmine_web.batch.worker.scheduler_timings_enabled', new=lambda: True)
    def test_scheduled_dispatch_fills_capacity_while_historical_discovery_is_busy(self):
        from jasmine_web.batch.preparation_scheduler import PreparationScheduler
        dataset = self.dataset(provider=True)
        for index in range(7):
            owner = self.access.approve_email(f'owner{index}@example.org')
            self.q.grant_dataset(owner, dataset)
            self.q.submit(owner, f'submission-{index}', label='Capacity test', model_digest=self.image,
                          dataset_id=dataset, seed_plan=['606'], run_sets=[dict(id='model', parameters={})],
                          resources=Resources(300,128,256))
        app = self.app()
        service = app.state.submissions
        visualiser = idle_visualiser()
        service.visualiser = visualiser
        service.preparation_scheduler = PreparationScheduler(self.q,visualiser)
        scanning, release, first_pass = Event(), Event(), Event()
        def scan():
            scanning.set()
            release.wait()
            return 0
        visualiser.discover.side_effect = scan
        observed = []
        def record(timing, last_idle):
            if not first_pass.is_set():
                observed.append((dict(timing.decisions),dict(timing.counts),set(timing.stages),
                                 list(timing.cpu_rounds)))
                first_pass.set()
            return last_idle
        with patch.object(FixtureExecutor,'start',return_value={'state':'running'}), \
                patch.object(FixtureExecutor,'inspect',return_value={'state':'running'}), \
                patch.object(runtime.AdmissionTiming,'publish',new=record), TestClient(app,base_url=self.origin):
            try:
                self.assertTrue(scanning.wait(10))
                self.assertTrue(first_pass.wait(30), 'Capacity checks waited for historical discovery')
                decisions, counts, stages, rounds = observed[0]
                self.assertEqual(decisions.get('started'), 6, decisions)
                self.assertEqual(self.q.occupancy()['attempts'], 6)
                self.assertEqual(counts['visualiser_refreshes'], 7)
                self.assertEqual([r['started_before'] for r in rounds], list(range(7)))
                self.assertTrue(all('storage' in r and 'priority' not in r for r in rounds))
                self.assertEqual(visualiser.discover.call_count, 1)
                self.assertTrue({'poll_running','cleanup','storage_budget','dataset_dependencies',
                                 'visualiser_completions','independent_visualiser_demand'} <= stages)
                self.assertNotIn('visualiser_discovery', stages)
            finally:
                release.set()
        self.assertTrue(visualiser.stop.is_set())

    def test_confirmed_cancellation_survives_closing_public_client(self):
        import asyncio
        from jasmine_web.batch.browser import create_app
        dataset = self.dataset(provider=True)
        adapter = DummyAdapter(delay=60)
        adapter.preparation = SimpleNamespace(retire_failed=lambda *a, **kw: None)
        with patch.object(runtime, 'DispatchAdapter', return_value=adapter):
            bundle = self.app(private_service=True)
        public_app = create_app(bundle.service, origin=self.origin)
        public_closed = Event()
        stop = FixtureExecutor.stop

        def stop_after_close(executor, lease, reason):
            if not public_closed.wait(10):
                raise AssertionError('The browser waited for the model to stop')
            return stop(executor, lease, reason)

        def workflow():
            try:
                with TestClient(public_app, base_url=self.origin) as client:
                    self.sign_in(client)
                    form = dict(name='Background cancellation', common=dict(population=20, start_year=2019, end_year=2020),
                                repetitions=1, baseline='first', auto_retry=False,
                                run_sets=[dict(id='first', name='Baseline', model_args={})])
                    review = client.post('/api/review-experiment', json=dict(dataset=dataset, form=form))
                    self.assertEqual(review.status_code, 200, review.text)
                    submitted = client.post('/api/submit', json=dict(key='background-stop-proof', review=review.json()['review']))
                    self.assertEqual(submitted.status_code, 201, submitted.text)
                    experiment = submitted.json()['id']
                    def running():
                        with self.q._connection() as c:
                            return c.execute("""SELECT a.id FROM attempts a JOIN jobs j ON j.id=a.job_id
                                WHERE j.experiment_id=%s AND a.phase='running'""", (experiment,)).fetchone()
                    attempt = until(running)['id']
                    selection = client.post('/api/review-experiment-cancellation', json=dict(experiment=experiment))
                    self.assertEqual(selection.status_code, 200, selection.text)
                    ticket = selection.json()
                    accepted = client.post('/api/submit', json=dict(key=ticket['request_id'], review=ticket['review']))
                    self.assertEqual(accepted.status_code, 201, accepted.text)
            finally:
                public_closed.set()
            until(lambda: self.q.inspect(self.owner, experiment)['jobs'][0]['state'] == 'cancelled')
            with self.q._connection() as c:
                ended = c.execute('SELECT phase,outcome,stop_evidence FROM attempts WHERE id=%s', (attempt,)).fetchone()
            self.assertEqual((ended['phase'], ended['outcome']), ('finished','cancelled'))
            self.assertTrue(ended['stop_evidence'])
            with TestClient(public_app, base_url=self.origin) as returned:
                self.sign_in(returned)
                receipt = returned.get('/api/experiment-cancellations/' + ticket['request_id'])
                self.assertEqual(receipt.json(), dict(id=ticket['request_id'], experiment=experiment, total=1, requested=1))

        async def exercise():
            async with bundle.lifespan(None):
                await asyncio.to_thread(workflow)
        with patch.object(FixtureExecutor, 'stop', stop_after_close):
            asyncio.run(exercise())

    def test_private_runtime_resumes_accepted_retries_with_the_browser_closed(self):
        import asyncio
        from jasmine_web.batch.browser import create_app
        dataset = self.dataset(provider=True)
        bundle = self.app(private_service=True)
        client = TestClient(create_app(bundle.service, origin=self.origin), base_url=self.origin)
        try:
            self.sign_in(client)
            form = dict(name='Background retry', common=dict(population=20, start_year=2019, end_year=2020),
                        repetitions=1, baseline='first', auto_retry=False,
                        run_sets=[dict(id='first', name='Baseline', model_args={})])
            review = client.post('/api/review-experiment', json=dict(dataset=dataset, form=form))
            self.assertEqual(review.status_code, 200, review.text)
            submitted = client.post('/api/submit', json=dict(key='background-proof', review=review.json()['review']))
            self.assertEqual(submitted.status_code, 201, submitted.text)
            experiment = submitted.json()['id']
            job = self.q.inspect(self.owner, experiment)['jobs'][0]['id']
            self.q.cancel(self.owner, job)
            selection = client.post('/api/review-experiment-retries', json=dict(experiment=experiment))
            self.assertEqual(selection.status_code, 200, selection.text)
            self.assertEqual([item['id'] for item in selection.json()['jobs']], [job])
            accepted = client.post('/api/submit', json=dict(key='confirmed-retry', review=selection.json()['review']))
            self.assertEqual(accepted.status_code, 201, accepted.text)
        finally:
            client.close()

        def progress():
            with self.q._connection() as c:
                return c.execute('SELECT processed,queued FROM experiment_retry_requests WHERE experiment_id=%s',
                                 (experiment,)).fetchone()
        self.assertEqual(progress(), dict(processed=0, queued=0))

        async def run_without_browser():
            async with bundle.lifespan(None):
                await asyncio.to_thread(until, lambda: progress() == dict(processed=1, queued=1))
        asyncio.run(run_without_browser())
        with self.q._connection() as c:
            self.assertEqual(c.execute('SELECT count(*) AS n FROM manual_retries WHERE job_id=%s',
                                       (job,)).fetchone()['n'], 1)

    def test_actual_dispatcher_completes_frozen_runtime_and_provider_download_stays_denied(self):
        dataset = self.dataset(provider=True)
        with TestClient(self.app(), base_url=self.origin) as client:
            self.sign_in(client)
            form = dict(name='Fictional VM comparison', common=dict(population=20, start_year=2019, end_year=2020),
                repetitions=2, baseline='first', auto_retry=True,
                run_sets=[dict(id='first', name='Baseline example', model_args={})])
            review = client.post('/api/review-experiment', json=dict(dataset=dataset, form=form))
            self.assertEqual(review.status_code, 200, review.text)
            submitted = client.post('/api/submit', json=dict(key='vm-proof', review=review.json()['review']))
            self.assertEqual(submitted.status_code, 201, submitted.text)
            experiment = submitted.json()['id']
            def completed():
                current = client.get('/api/experiments/'+experiment).json()
                return current if current.get('jobs') and all(j['state'] == 'succeeded' for j in current['jobs']) else None
            status = until(completed)
            self.assertEqual(status['jobs'][0]['attempts'], 1)
            with self.q._connection() as c:
                policy = c.execute('SELECT policy FROM experiments WHERE id=%s', (experiment,)).fetchone()['policy']
            self.assertEqual(policy['attempt_seconds'], 8100)
            self.assertEqual(policy['total_seconds'], 24300)
            until(lambda:client.get('/healthz').status_code==200)
            job = client.get('/api/results/'+experiment).json()['configurations'][0]['id']
            for headers in ({}, {'Range':'bytes=0-10'}):
                self.assertEqual(client.get('/downloads/'+job, headers=headers).status_code, 403)

    def test_recovery_opt_in_reaches_review_and_dispatch_without_changing_initial_resources(self):
        self.args.recovery_enabled=True
        def model(*args,**kwargs):
            value=BrowserModel(self.state)
            value.heap_limits=lambda spec:{r['id']:2048 for r in spec['run_sets']}
            return value
        dataset=self.dataset()
        with patch.object(runtime,'BrowserModel',side_effect=model),TestClient(self.app(),base_url=self.origin) as client:
            self.sign_in(client)
            form=dict(name='Recovery review',common=dict(population=20,start_year=2019,end_year=2020),
                repetitions=1,baseline='first',auto_retry=True,run_sets=[dict(id='first',name='Baseline',model_args={})])
            response=client.post('/api/review-experiment',json=dict(dataset=dataset,form=form))
            self.assertEqual(response.status_code,200,response.text)
            reviewed=response.json()
            self.assertEqual(reviewed['resource_recovery']['policy']['max_heap_mib'],4096)
            result=client.post('/api/submit',json=dict(key='recovery-vm-proof',review=reviewed['review']))
            self.assertEqual(result.status_code,201,result.text)
            exp=result.json()['id']
            until(lambda:all(j['state']=='succeeded' for j in client.get('/api/experiments/'+exp).json()['jobs']))
            with self.q._connection() as c:
                row=c.execute('SELECT initial_resources,current_resources,heap_mib FROM attempts WHERE job_id IN '
                    '(SELECT id FROM jobs WHERE experiment_id=%s)',(exp,)).fetchone()
                self.assertEqual(row['initial_resources'],reviewed['resources'])
                self.assertEqual(row['current_resources'],reviewed['resources'])
                self.assertEqual(row['heap_mib'],2048)
            until(lambda:client.get('/healthz').status_code==200)

    def test_restart_preserves_session_secret_and_existing_access(self):
        with TestClient(self.app(), base_url=self.origin) as client:
            self.sign_in(client)
            cookies = dict(client.cookies)
            secret = (self.state/'session-secret').read_bytes()
        self.access, self.datasets, self.preparations, self.keys = runtime.create_registry(
            self.args, self.q, self.state, self.deliver)
        with TestClient(self.app(), base_url=self.origin) as restarted:
            restarted.cookies.update(cookies)
            until(lambda: restarted.get('/healthz').status_code == 200)
            self.assertTrue(restarted.get('/api/session').json()['signed_in'])
        self.assertEqual((self.state/'session-secret').read_bytes(), secret)

    def test_readiness_outage_is_not_healthy_and_does_not_expose_connection_details(self):
        with TestClient(self.app(), base_url=self.origin) as client:
            until(lambda: client.get('/healthz').status_code == 200)
            with patch.object(self.q, '_connection', side_effect=RuntimeError('PRIVATE_DSN_SECRET')):
                response = client.get('/healthz')
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), dict(ready=False))
                self.assertNotIn('PRIVATE_DSN_SECRET', response.text)

    def test_dispatch_lock_after_start_keeps_website_ready_with_scheduler_warning(self):
        busy = Event()
        original = runtime.Worker.tick
        def tick(worker, **kwargs):
            if busy.is_set():
                raise type('LockNotAvailable', (Exception,), {'sqlstate': '55P03'})()
            return original(worker, **kwargs)
        with patch.object(runtime.Worker, 'tick', tick), TestClient(self.app(), base_url=self.origin) as client:
            self.sign_in(client)
            until(lambda: client.get('/healthz').status_code == 200)
            busy.set()
            until(lambda: 'database lock' in client.get('/api/dashboard').json()['worker_status'])
            response = client.get('/healthz')
            self.assertEqual((response.status_code, response.json()), (200, {'ready': True}))
            busy.clear()
            until(lambda: client.get('/api/dashboard').json()['worker_status'] == '')

    def test_fatal_dispatcher_requests_supervisor_restart(self):
        class FailedWorker:
            def __init__(self, *a, **kw): pass
            @contextmanager
            def open(self):
                raise Conflict('Dispatcher already held')
                yield
        with patch.object(runtime, 'Worker', FailedWorker), patch.object(runtime.os, 'kill') as kill:
            with TestClient(self.app(terminate_on_dispatch_failure=True), base_url=self.origin) as client:
                until(lambda: kill.called)
                kill.assert_called_once_with(os.getpid(), signal.SIGTERM)
                self.assertEqual(client.get('/healthz').status_code, 503)

    def test_pool_concurrency_and_capacity_changes_cannot_silently_rewrite_existing_limits(self):
        for changes in (dict(capacity=Resources(4000,10240,24576)), dict(per_user_active=2)):
            with self.subTest(changes=changes), self.assertRaises(Conflict):
                runtime.create_registry(self.args, self.q, self.state, self.deliver, **changes)

    def test_operator_launch_settings_record_flags_without_credentials_or_owner_data(self):
        import json
        self.app()
        path=self.state/'operator-settings.json'
        data=json.loads(path.read_text())
        self.assertEqual(data['pool_id'],self.q.pool_id)
        self.assertEqual(data['schema'],self.q.schema)
        self.assertFalse(data['notification_delivery'])
        self.assertFalse(data['retention_cleanup'])
        self.assertFalse(data['lend_idle_interactive_cpu'])
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        for secret in (self.q.dsn,'alice@example.org',str(self.state)):
            self.assertNotIn(secret,path.read_text())

    def test_hot_performance_review_runs_with_baseline_monitoring_disabled_and_joins(self):
        import asyncio
        from jasmine_web.batch.performance_review import set_control, read_status
        from jasmine_web.batch.performance_trace import HTTPReview
        bundle=self.app(private_service=True)
        self.assertIsInstance(bundle.service.monitor,HTTPReview)
        self.assertFalse(bundle.service.monitor.trace.enabled)
        reviewer=bundle.service.performance_review
        with patch.object(reviewer,'reader',return_value={}):
            async def exercise():
                async with bundle.lifespan(None):
                    enabled=set_control(self.state,True,sample_seconds=5)
                    for _ in range(200):
                        if reviewer.control['generation']==enabled['generation']:break
                        await asyncio.sleep(.05)
                    self.assertTrue(reviewer.settings.enabled)
                    disabled=set_control(self.state,False)
                    for _ in range(200):
                        if read_status(self.state).get('generation')==disabled['generation']:break
                        await asyncio.sleep(.05)
                    self.assertFalse(reviewer.settings.enabled)
            asyncio.run(exercise())
        self.assertFalse(reviewer.thread.is_alive())

    def test_export_worker_starts_before_collectors_and_joins_before_state_fences(self):
        import asyncio
        from jasmine_web.batch.performance_exports import set_control,status
        bundle=self.app(private_service=True)
        exporter=bundle.service.performance_exports
        set_control(self.state,enabled=True)
        async def exercise():
            async with bundle.lifespan(None):
                self.assertTrue(status(self.q)['enabled'])
                self.assertTrue(exporter.thread.is_alive())
                exporter.tick(force=True)
                self.assertIsNone(exporter.last_error)
        asyncio.run(exercise())
        self.assertFalse(exporter.thread.is_alive())
        self.assertIsNone(exporter.lock_fd)

    def test_idle_cpu_listener_runs_under_executor_ownership_and_joins_on_shutdown(self):
        import asyncio
        import threading
        from jasmine_web.batch import idle_interactive_cpu as loans
        self.args.lend_idle_interactive_cpu=True
        # No model is running: exercise the production dispatcher's real LISTEN
        # connection and shutdown order without inventing a container adapter.
        with self.q._connection() as c:
            c.execute('UPDATE pools SET hold_cpu=500')
        loans.configure(self.q,True)
        listeners=[]; workers=[]; closed_before_executor_release=[]
        class ObservedWorker(runtime.Worker):
            @contextmanager
            def open(worker):
                with super().open():
                    workers.append(worker)
                    try:yield worker
                    finally:closed_before_executor_release.append(not listeners[0].thread.is_alive())
        class ObservedListener(loans.RecallListener):
            def __enter__(listener):
                listeners.append(listener)
                return super().__enter__()
        bundle=self.app(private_service=True)
        with patch.object(loans,'RecallListener',ObservedListener),patch.object(runtime,'Worker',ObservedWorker):
            async def exercise():
                async with bundle.lifespan(None):
                    for _ in range(200):
                        if listeners and listeners[0].ready.is_set() and bundle.ready()['ready']:break
                        await asyncio.sleep(.05)
                    self.assertTrue(bundle.ready()['ready'])
                    self.assertEqual(len(listeners),1)
                    self.assertTrue(listeners[0].thread.is_alive())
                    self.assertTrue(workers[0].opened)
            asyncio.run(exercise())
        self.assertFalse(listeners[0].thread.is_alive())
        self.assertEqual(closed_before_executor_release,[True])
        self.assertFalse(workers[0].opened)
        self.assertFalse(any(t.name=='interactive-cpu-recall' and t.is_alive() for t in threading.enumerate()))

    def test_database_migrations_and_registry_work_without_cluster_superuser_privileges(self):
        import psycopg
        from psycopg import sql
        from psycopg.conninfo import make_conninfo
        import secrets
        role = 'vm_limited_'+uuid4().hex
        schema = 'test_limited_'+uuid4().hex
        password = secrets.token_hex(32)
        with psycopg.connect(DSN) as admin:
            database = admin.execute('SELECT current_database()').fetchone()[0]
            admin.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS')
                          .format(sql.Identifier(role), sql.Literal(password)))
            admin.execute(sql.SQL('GRANT CREATE ON DATABASE {} TO {}')
                          .format(sql.Identifier(database), sql.Identifier(role)))
        try:
            limited = Queue(make_conninfo(DSN, user=role, password=password), 'limited', schema=schema)
            limited.migrate()
            limited.create_pool(Resources(2000,5120,12288))
            with self.q._connection() as c:
                expected_versions = c.execute('SELECT count(*) AS n FROM schema_version').fetchone()['n']
            with limited._connection() as c:
                flags = c.execute('SELECT rolsuper,rolcreatedb,rolcreaterole,rolbypassrls FROM pg_roles WHERE rolname=current_user').fetchone()
                self.assertFalse(any(flags.values()))
                self.assertEqual(c.execute('SELECT count(*) AS n FROM schema_version').fetchone()['n'], expected_versions)
        finally:
            with psycopg.connect(DSN) as admin:
                admin.execute(sql.SQL('DROP OWNED BY {} CASCADE').format(sql.Identifier(role)))
                admin.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))


if __name__ == '__main__':
    unittest.main()
