"""(C) Copyright 2026, by Ross Richardson

Exercise public frontend startup with a delayed private executor and the installed unit commands.
@author ross richardson
"""
import asyncio
from configparser import ConfigParser
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import shlex
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

import httpx

from deploy._workflow import frontend_path
from . import privilege_config, vm_frontend


class FrontendStartupTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(sys, 'path', [str(frontend_path()), *sys.path]))
        from jasmine_web.batch.service_rpc import RPCClient
        self.rpc = stack.enter_context(patch.object(RPCClient, 'call', autospec=True))
        self.sleep = stack.enter_context(patch.object(vm_frontend, 'sleep'))
        self.log = stack.enter_context(redirect_stderr(StringIO()))
        stack.enter_context(redirect_stdout(StringIO()))
        stack.enter_context(patch.object(privilege_config, 'trusted_installation'))
        stack.enter_context(patch.object(privilege_config, 'trusted_python'))
        stack.enter_context(patch.object(privilege_config, 'public_identity_check',
                                         return_value=SimpleNamespace(pw_uid=os.getuid()+1)))
        templates = Path(__file__).with_name('vm')
        self.config = str(templates/'public.toml.example')
        self.unit = ConfigParser(strict=False, interpolation=None)
        self.unit.read(templates/'simpaths-multirun.service')

    def unit_command(self, directive):
        args = shlex.split(self.unit['Service'][directive])
        self.assertEqual(args[1:3], ['-m', vm_frontend.__name__])
        self.assertEqual(args[-2:], ['--config', '/etc/simpaths-online/public.toml'])
        return vm_frontend.main([*args[3:-1], self.config])

    def test_delayed_executor_recovers_in_one_start_and_serves_healthy_http(self):
        from jasmine_web.batch.service_rpc import RPCRemoteError
        self.assertEqual(self.unit['Service']['TimeoutStartSec'], 'infinity')
        # Delay beyond even the five-minute service start-limit window. The socket
        # then appears before the executor's workers and database are ready.
        attempts = [FileNotFoundError()] * 65 + [ConnectionRefusedError(),
                    RPCRemoteError(503, 'unavailable'), {'ready': False}, {'ready': True}]
        replies = [{'ready': True, 'worker_status': 'Retrying a scheduler lock.'},
                   ConnectionRefusedError(), {'ready': False}, {'ready': True}]
        self.rpc.side_effect = attempts + [{'visualiser': False, 'monitoring': False}, *replies]
        # The peer is scripted, so execute its health call in-process too.
        with patch('uvicorn.run') as serve, patch('starlette.concurrency.run_in_threadpool',
                                                  side_effect=lambda fn: fn()):
            self.assertEqual(self.unit_command('ExecStartPre'), 0)
            serve.assert_not_called()
            self.assertEqual(self.sleep.call_args_list,
                             [call(vm_frontend.RETRY_INTERVAL_SECONDS)] * (len(attempts)-1))
            self.assertEqual(self.log.getvalue().count('FileNotFoundError'), 1)
            self.assertIn('ready=false', self.log.getvalue())
            self.assertEqual(self.unit_command('ExecStart'), 0)
            app = serve.call_args.args[0]
            async def get_health():
                async with app.router.lifespan_context(app), httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app), base_url='https://multirun.example.org'
                ) as browser:
                    return [await browser.get('/healthz') for _ in replies]

            probes = asyncio.run(get_health())
            self.assertEqual([(r.status_code, r.json()) for r in probes],
                             [(200, {'ready': True}), (503, {'ready': False}),
                              (503, {'ready': False}), (200, {'ready': True})])
        operations = [entry.args[1] for entry in self.rpc.call_args_list]
        self.assertEqual(operations, ['health'] * len(attempts) + ['metadata'] + ['health'] * len(replies))
        self.assertEqual(self.rpc.call_args_list[0].args[0].timeout, vm_frontend.PROBE_TIMEOUT_SECONDS)
        self.assertGreater(self.rpc.call_args_list[-1].args[0].timeout, vm_frontend.PROBE_TIMEOUT_SECONDS)

    def test_installer_preflight_is_one_shot_and_checks_capabilities(self):
        self.rpc.side_effect = [{'ready': False}, {'ready': True},
                                {'visualiser': True, 'monitoring': False}]
        args = ['preflight', '--config', self.config]
        self.assertEqual(vm_frontend.main(args), 1)
        self.assertEqual(vm_frontend.main(args), 0)
        self.assertEqual([entry.args[1] for entry in self.rpc.call_args_list],
                         ['health', 'health', 'metadata'])
        self.sleep.assert_not_called()

    def test_startup_rejects_untrusted_peer_and_malformed_health_without_retry(self):
        for reply in (PermissionError('private detail'), ValueError('private detail'), {'ready': 1}):
            with self.subTest(reply=type(reply).__name__):
                self.rpc.side_effect = [reply]
                self.assertEqual(self.unit_command('ExecStartPre'), 1)
        self.sleep.assert_not_called()
        self.assertIn('probing private executor readiness', self.log.getvalue())
        self.assertNotIn('private detail', self.log.getvalue())

    def test_failure_in_local_installation_never_enters_executor_wait(self):
        with patch.object(privilege_config, 'trusted_installation', side_effect=FileNotFoundError):
            self.assertEqual(self.unit_command('ExecStartPre'), 1)
        self.assertIn('verifying the public installation', self.log.getvalue())
        self.rpc.assert_not_called()
        self.sleep.assert_not_called()
