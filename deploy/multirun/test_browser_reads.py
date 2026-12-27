"""(C) Copyright 2026, by Ross Richardson
Compare authenticated browser reads and exercise request isolation with disposable PostgreSQL.
@author ross richardson
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
import os
from statistics import median
import sys
from threading import Barrier, Event
from time import monotonic_ns
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from deploy._workflow import frontend_path
WEB = frontend_path()
sys.path[:0] = [str(WEB),str(WEB/'tests'),str(WEB/'tests'/'batch')]
from browser_fixture import BrowserModel
from jasmine_web.batch.policy import NotFound
from jasmine_web.batch.remote_service import RemoteService
from jasmine_web.batch.service_rpc import RPCServer
from jasmine_web.batch.store import Queue
from test_batch_service_rpc import PairClient
import test_submission
from .runtime import DispatcherHealth
from .vm_frontend import create_public_application

DSN = os.environ.get('JASMINE_BATCH_TEST_DSN')


class Fixture:
    def setUp(self):
        f = self.f = test_submission.SubmissionTests()
        self.addCleanup(f.doCleanups)
        self.guard = (lambda: patch('jasmine_web.batch.account_reminders.approval_guard',
                                   return_value=nullcontext())) if DSN == 'embedded' else nullcontext
        with self.guard():
            f.setUp()
        self.keys = [str(f.s.submit(f.auth['token'], f.auth['csrf'], 'prepare-'+str(i), f.review()))
                     for i in range(4)]
        self.assertEqual(len(set(self.keys)),4)
        f.s.model = BrowserModel()
        self.q = f.q
        self.token = f.auth['token']
        self.health = DispatcherHealth()
        self.health.completed_pass()
        self.server = RPCServer(f.s,'/unused/socket',web_uid=os.getuid()+1,
                                worker_status=lambda:self.health.web[1],
                                health=lambda:self.health.readiness(self.q,Event()),
                                read_connections=self.q.browser_read_connections)

    def other_owner(self):
        with self.guard():
            self.f.a.approve_email('bob@example.org')
        return self.f.login('bob@example.org','bob-local')['token']

    def application(self):
        transport = PairClient(self.server)
        self.addCleanup(transport.drain)
        return httpx.AsyncClient(transport=httpx.ASGITransport(
            app=create_public_application(RemoteService(transport),'http://localhost')),
            base_url='http://localhost',cookies={'jasmine_batch_session':self.token})


@unittest.skipUnless(DSN, 'Disposable PostgreSQL required')
class BrowserReads(Fixture,unittest.TestCase):
    def test_http_equivalence_and_opens(self):
        import psycopg
        driver = psycopg.connect
        handles, transactions = [], []
        def trace(*args,**kwargs):
            handle = driver(*args,**kwargs)
            handles.append(handle)
            return handle
        original = self.q._connection
        @contextmanager
        def count(**kw):
            with original(**kw) as c:
                transactions.append(c)
                yield c
        async def check():
            async with self.application() as browser:
                for path,expected in [('session',2),('dashboard',3),('experiments/'+self.keys[0],5),
                        ('experiment-statuses?experiments='+self.keys[0],5),
                        ('experiment-statuses?experiments='+','.join(self.keys),5)]:
                    for headers in ({},{'x-multirun-poll':'1'}):
                        responses = []
                        for reusable in (False,True):
                            self.server.read_connections = self.q.browser_read_connections if reusable else nullcontext
                            handles.clear()
                            transactions.clear()
                            with patch.object(psycopg,'connect',side_effect=trace), patch.object(self.q,'_connection',count):
                                response = await browser.get('/api/'+path,headers=headers)
                            self.assertEqual(response.status_code,200,response.text[:100])
                            self.assertEqual(len(handles),1 if reusable else expected)
                            self.assertEqual(len(transactions),expected)
                            self.assertTrue(all(c.closed for c in handles))
                            responses.append(response.json())
                        self.assertEqual(*responses)
                        if path.startswith('experiment-statuses'):
                            items = responses[0]['items']
                            self.assertEqual(len(items),path.count(',')+1)
                            self.assertTrue(all('status' in item for item in items))
                handles.clear()
                with patch.object(psycopg,'connect',side_effect=trace):
                    self.assertEqual((await browser.get('/healthz')).status_code,200)
                self.assertEqual(len(handles),1)
                self.assertTrue(handles[0].closed)
        asyncio.run(check())
        print('Read comparison opens session 2/1, dashboard 3/1, single and batched statuses 5/1, health 1. Replies and transaction counts match.')

    def test_handshake_failure_returns_503_and_next_request_recovers(self):
        import psycopg
        async def check():
            async with self.application() as browser:
                with patch.object(psycopg,'connect',side_effect=psycopg.errors.ConnectionTimeout()) as connect:
                    response = await browser.get('/api/dashboard')
                    self.assertEqual(response.status_code,503)
                    self.assertNotIn('experiments',response.json())
                    connect.assert_called_once()
                self.assertEqual((await browser.get('/api/dashboard')).status_code,200)
        asyncio.run(check())

    def test_logout_before_final_status_check(self):
        original = self.f.s._status_context
        def after_metadata(*args):
            value = original(*args)
            with ThreadPoolExecutor(max_workers=1) as other:
                other.submit(self.f.a.logout,self.token,self.f.auth['csrf']).result(10)
            return value
        async def check():
            async with self.application() as browser:
                with patch.object(self.f.s,'_status_context',side_effect=after_metadata) as context:
                    response = await browser.get('/api/experiment-statuses?experiments='+','.join(self.keys))
                    context.assert_called_once()
                self.assertEqual(response.status_code,403)
                self.assertNotIn('items',response.json())
                self.assertFalse((await browser.get('/api/session')).json()['signed_in'])
        asyncio.run(check())

    def test_approval_expires_during_dashboard(self):
        def expire():
            with self.q._transaction() as (c,_,_):
                c.execute("""UPDATE principals SET approved_until=clock_timestamp()-interval '1 second',
                             permanent=false WHERE pool_id=%s AND id=%s""",(self.q.pool_id,self.f.owner))
        def during():
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(expire).result(10)
            return {}
        with patch.object(self.f.s.model,'browser_form',side_effect=during) as form, self.assertRaises(NotFound):
            self.server.dispatch('service.dashboard',dict(token=self.token,poll=True))
        form.assert_called_once()

    def test_fresh_read_only_transactions_and_failed_read(self):
        import psycopg
        with self.q.browser_read_connections():
            with self.q._connection() as first:
                self.assertEqual(first.execute('SHOW transaction_read_only').fetchone()['transaction_read_only'],'on')
                first.execute("SET application_name='browser_probe'")
                first.execute("SET LOCAL statement_timeout='1s'")
                txid = first.execute('SELECT txid_current() AS id').fetchone()['id']
            with self.q._connection() as second:
                self.assertIs(first,second)
                second.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                self.assertNotEqual(second.execute('SELECT txid_current() AS id').fetchone()['id'],txid)
                self.assertNotEqual(second.execute('SHOW application_name').fetchone()['application_name'],'browser_probe')
                self.assertEqual(second.execute('SHOW statement_timeout').fetchone()['statement_timeout'],'15s')
            with self.assertRaises(psycopg.errors.ReadOnlySqlTransaction), self.q._connection() as failed:
                failed.execute('UPDATE pools SET cpu_millis=cpu_millis WHERE false')
            self.assertTrue(failed.closed)
            with self.q._connection() as fresh:
                self.assertIsNot(fresh,failed)
                fresh.execute('SELECT 1')
        self.assertTrue(fresh.closed)

    def test_different_accounts_on_one_thread(self):
        other = self.other_owner()
        for token,allowed in ((self.token,True),(other,False),(self.token,True)):
            value = self.server.dispatch('service.statuses',dict(token=token,experiments=self.keys))
            self.assertEqual(len(value['items']),4)
            for item in value['items']:
                self.assertEqual('status' in item,allowed)
                if not allowed:
                    self.assertEqual(item['error'],403)


@unittest.skipUnless(DSN and DSN!='embedded','Native disposable PostgreSQL required')
class NativeBrowserReads(Fixture,unittest.TestCase):
    def test_concurrent_accounts_while_pool_locked(self):
        other = self.other_owner()
        barrier = Barrier(4,timeout=12)
        original = self.f.s.model.browser_form
        def meet():
            barrier.wait()
            return original()
        def read(i):
            token = other if i%2 else self.token
            return self.server.dispatch('service.dashboard',dict(token=token))
        with ThreadPoolExecutor(max_workers=4) as pool, patch.object(self.f.s.model,'browser_form',side_effect=meet):
            with self.q._transaction():
                pending = [pool.submit(read,i) for i in range(4)]
                for i,future in enumerate(pending):
                    actual = {item['id'] for item in future.result(18)['experiments']}
                    self.assertEqual(actual,set() if i%2 else set(self.keys))

    def test_lost_idle_backend(self):
        marker = 'browser_'+uuid4().hex
        with self.q.browser_read_connections():
            with self.q._connection() as c:
                c.execute("SELECT set_config('application_name',%s,false)",(marker,))
                pid = c.info.backend_pid
            control = Queue(self.q.dsn,self.q.pool_id,schema=self.q.schema)
            with control._connection() as check:
                row = check.execute("""SELECT pg_terminate_backend(pid,5000) AS done
                    FROM pg_stat_activity WHERE datname=current_database() AND pid=%s
                    AND application_name=%s AND state='idle'""",(pid,marker)).fetchone()
                self.assertTrue(row and row['done'])
            with self.q._connection() as fresh:
                self.assertNotEqual(fresh.info.backend_pid,pid)
                self.assertTrue(c.closed)
                fresh.execute('SELECT 1')
        self.assertTrue(fresh.closed)

    def test_alternating_read_timings(self):
        for operation,extra in [('service.dashboard',dict(poll=True)),('service.statuses',dict(experiments=self.keys))]:
            times = {'separate':[], 'shared':[]}
            for i in range(11):
                replies = []
                for name in (list(times) if i%2 else list(reversed(times))):
                    self.server.read_connections = self.q.browser_read_connections if name=='shared' else nullcontext
                    start = monotonic_ns()
                    replies.append(self.server.dispatch(operation,dict(token=self.token,**extra)))
                    elapsed = (monotonic_ns()-start)/1e6
                    if i:
                        times[name].append(round(elapsed,3))
                self.assertEqual(*replies)
            print('Read comparison',operation,'local private calls ms',times)
            print('Read comparison',operation,'median ms',{key:median(v) for key,v in times.items()})
