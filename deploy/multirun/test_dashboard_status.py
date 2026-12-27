"""(C) Copyright 2026, by Ross Richardson
Exercise public dashboard status, independent readiness, and authenticated database reads.
@author ross richardson
"""
import asyncio
import os
import sys
from contextlib import asynccontextmanager
from types import SimpleNamespace
from threading import Event
import unittest
from unittest.mock import Mock, patch

import httpx
from deploy._workflow import frontend_path
FRONTEND=frontend_path()
sys.path[:0]=[str(FRONTEND),str(FRONTEND/'tests'),str(FRONTEND/'tests'/'batch')]
from jasmine_web.batch.remote_service import RemoteService
from jasmine_web.batch.service_rpc import RPCServer
from test_batch_service_rpc import Service, PairClient
from .runtime import DispatcherHealth
from .vm_frontend import create_public_application


class ExecutorStatus(unittest.IsolatedAsyncioTestCase):
    async def test_executor_wires_two_independent_callbacks(self):
        from . import vm_executor
        @asynccontextmanager
        async def lifespan(app):
            yield
        bundle=SimpleNamespace(service=Service(),lifespan=lifespan,ready=Mock(),worker_status=Mock())
        bundle.service.queue=SimpleNamespace(browser_read_connections=Mock())
        loop=asyncio.get_running_loop()
        def stop_on_start(sig,callback):
            callback()
        with patch.object(loop,'add_signal_handler',side_effect=stop_on_start), \
                patch.object(loop,'remove_signal_handler'), \
                patch('jasmine_web.batch.service_rpc.RPCServer') as server:
            await vm_executor.serve_private(bundle,'/unused/socket',os.getuid()+1)
        self.assertIs(server.call_args.kwargs['health'],bundle.ready)
        self.assertIs(server.call_args.kwargs['worker_status'],bundle.worker_status)
        self.assertIs(server.call_args.kwargs['read_connections'],bundle.service.queue.browser_read_connections)
        server.return_value.close.assert_called_once()


class DashboardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.service=Service()
        self.snapshot={'experiments':[]}
        self.service.dashboard=Mock(return_value=self.snapshot)
        self.health=Mock(return_value={'ready':True,'worker_status':'legacy'})
        self.status=Mock(return_value='')
        self.server=RPCServer(self.service,'/unused/socket',web_uid=os.getuid()+1,
                              health=self.health,worker_status=self.status)
        transport=PairClient(self.server)
        self.addCleanup(transport.drain)
        app=create_public_application(RemoteService(transport),'http://localhost')
        self.client=httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
            base_url='http://localhost',cookies={'jasmine_batch_session':'session'})
        self.addAsyncCleanup(self.client.aclose)

    async def test_poll_and_foreground_with_live_status_including_empty(self):
        for label in ['','The scheduler is retrying a database lock.','', 'x'*180]:
            self.status.return_value=label
            for headers in ({},{'x-multirun-poll':'1'}):
                r=await self.client.get('/api/dashboard?jobs_offset=50',headers=headers)
                self.assertEqual(r.status_code,200,r.text)
                self.assertEqual(r.json(),dict(self.snapshot,worker_status=label[:128]))
                self.service.dashboard.assert_called_with(token='session',jobs_offset=50)
        self.assertEqual(self.status.call_count,8)
        self.assertNotIn('worker_status',self.snapshot)
        self.health.assert_not_called()

    async def test_rejected_session_never_gets_status(self):
        self.service.access.revoked=True
        r=await self.client.get('/api/dashboard')
        self.assertEqual(r.status_code,403)
        self.service.dashboard.assert_not_called()
        self.status.assert_not_called()
        self.health.assert_not_called()

    async def test_legacy_peer_and_independent_health_checks(self):
        self.server.worker_status=None
        self.assertEqual((await self.client.get('/api/dashboard')).json()['worker_status'],'legacy')
        self.server.worker_status=self.status
        self.health.return_value={'ready':False,'worker_status':'failure'}
        r=await self.client.get('/healthz')
        self.assertEqual((r.status_code,r.json()),(503,{'ready':False}))
        self.health.return_value={'ready':True,'worker_status':''}
        r=await self.client.get('/healthz')
        self.assertEqual((r.status_code,r.json()),(200,{'ready':True}))
        self.assertEqual(self.health.call_count,3)
        self.status.assert_not_called()


@unittest.skipUnless(os.environ.get('JASMINE_BATCH_TEST_DSN'),'Disposable database required')
class DashboardSQL(unittest.TestCase):
    def test_connection_counts_and_revocation(self):
        import psycopg
        from test_submission import SubmissionTests
        f=SubmissionTests()
        self.addCleanup(f.doCleanups)
        if os.environ["JASMINE_BATCH_TEST_DSN"] == "embedded":
            # The one-backend fixture cannot take a second session lock during initial email approval.
            from contextlib import nullcontext
            with patch("jasmine_web.batch.account_reminders.approval_guard",return_value=nullcontext()):
                f.setUp()
        else:
            f.setUp()
        f.s.model.browser_form=lambda:{}
        health=DispatcherHealth()
        health.completed_pass()
        stop=Event()
        probe=Mock(side_effect=lambda:health.readiness(f.q,stop))
        status=Mock(side_effect=lambda:health.web[1])
        server=RPCServer(f.s,'/unused/socket',web_uid=os.getuid()+1,health=probe)
        client=PairClient(server)
        self.addCleanup(client.drain)
        app=create_public_application(RemoteService(client),'http://localhost')

        async def check():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://localhost',
                    cookies={'jasmine_batch_session':f.auth['token']}) as browser:
                for callback,expected in ((None,4),(status,3)):
                    server.worker_status=callback
                    for headers in ({},{'x-multirun-poll':'1'}):
                        with patch.object(psycopg,'connect',wraps=psycopg.connect) as connect:
                            response=await browser.get('/api/dashboard',headers=headers)
                            self.assertEqual(response.status_code,200,response.text[:100])
                            self.assertEqual(response.json()['worker_status'],'')
                            self.assertEqual(connect.call_count,expected)
                self.assertEqual(probe.call_count,2)
                with patch.object(psycopg,'connect',wraps=psycopg.connect) as connect:
                    self.assertEqual((await browser.get('/healthz')).status_code,200)
                    self.assertEqual(connect.call_count,1)
                def revoke():
                    f.a.logout(f.auth['token'],f.auth['csrf'])
                    return {}
                f.s.model.browser_form=revoke
                self.assertEqual((await browser.get('/api/dashboard')).status_code,403)
                self.assertEqual(status.call_count,2)
                self.assertEqual(probe.call_count,3)
        asyncio.run(check())
