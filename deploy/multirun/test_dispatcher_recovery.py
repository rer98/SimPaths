"""(C) Copyright 2026, by Ross Richardson
Verify readiness after a dispatcher connection failure, including repeated outages.
@author ross richardson
"""
from contextlib import nullcontext
from threading import Event
import unittest
from unittest.mock import Mock
from .runtime import DispatcherHealth

try:
    from psycopg.errors import ConnectionTimeout
except ImportError:
    ConnectionTimeout = None


@unittest.skipUnless(ConnectionTimeout, 'Requires the optional PostgreSQL driver')
class Recovery(unittest.TestCase):
    def setUp(self):
        self.h = DispatcherHealth()
        self.queue = Mock()
        self.db = Mock()
        self.queue._connection.return_value = nullcontext(self.db)
        self.stop = Event()

    def ready(self):
        return self.h.readiness(self.queue, self.stop)['ready']

    def test_only_after_poll_and_fresh_database_check(self):
        self.h.completed_pass()
        self.h.failed(ConnectionTimeout('PRIVATE'))
        self.h.progress()
        self.assertFalse(self.ready())
        self.queue._connection.assert_not_called()
        self.h.polled()
        self.assertTrue(self.ready())
        self.db.execute.assert_called_once_with('SELECT 1')
        self.assertNotIn('PRIVATE', self.h.web[1])
        self.assertTrue(self.h.web[1])
        self.queue._connection.side_effect = ConnectionTimeout()
        self.assertFalse(self.ready())
        self.queue._connection.side_effect = None
        self.stop.set()
        self.assertFalse(self.ready())

    def test_startup_and_unrelated_errors_stay_unready(self):
        self.h.failed(ConnectionTimeout())
        self.h.polled()
        self.assertFalse(self.ready())
        for error in (RuntimeError(), TimeoutError(), type('ConnectionTimeout', (Exception,), {})()):
            self.h.completed_pass()
            self.h.failed(error)
            self.h.polled()
            self.assertFalse(self.ready())

    def test_repeated_timeouts_require_complete_pass(self):
        for intermediate_poll in (True, False):
            self.h.completed_pass()
            self.h.failed(ConnectionTimeout())
            if intermediate_poll:
                self.h.polled()
            self.h.failed(ConnectionTimeout())
            self.h.polled()
            self.assertFalse(self.ready())
            self.h.completed_pass()
            self.assertTrue(self.ready())
            self.assertEqual(self.h.web[1], '')


class ProbeEvents(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.now = 0
        self.h = DispatcherHealth(clock=lambda:self.now)
        self.h.completed_pass()
        self.queue = Mock()
        self.db = Mock()
        self.stop = Event()
        self.queue._connection.return_value = nullcontext(self.db)
        self.log = self.enterContext(patch('builtins.print'))

    def probe(self):
        return self.h.readiness(self.queue,self.stop)

    def event(self):
        import json
        line, = self.log.call_args.args
        self.assertNotIn('PRIVATE',line)
        self.assertTrue(line.startswith('multirun_readiness '))
        return json.loads(line.split(' ',1)[1])

    def test_no_probe_when_stopped_and_quiet_fast_success(self):
        self.assertEqual(self.probe(),dict(ready=True,worker_status=''))
        self.stop.set()
        self.assertFalse(self.probe()['ready'])
        self.queue._connection.assert_called_once_with(readiness=True)
        self.log.assert_not_called()

    def test_slow_success_breakdown_without_extra_sql(self):
        from contextlib import contextmanager
        @contextmanager
        def connection(*, readiness):
            self.assertTrue(readiness)
            self.now += .125
            yield self.db
            self.now += .25
        self.db.execute.side_effect=lambda sql:setattr(self,'now',self.now+.625)
        self.queue._connection.side_effect=connection
        self.assertEqual(self.probe(),dict(ready=True,worker_status=''))
        self.db.execute.assert_called_once_with('SELECT 1')
        self.assertEqual(self.event(),dict(outcome='slow_database_probe',suppressed=0,
            elapsed_ms=dict(open_and_setup=125,query=625,finish=250)))

    def test_distinct_failures_redaction_and_repeated_probe(self):
        from contextlib import contextmanager
        self.queue._connection.side_effect = RuntimeError('PRIVATE')
        self.assertFalse(self.probe()['ready'])
        self.assertEqual(self.event()['outcome'],'open_and_setup_failed')
        self.queue._connection.side_effect = None
        self.db.execute.side_effect = RuntimeError('PRIVATE')
        for _ in range(3):
            result = self.probe()
            self.assertFalse(result['ready'])
            self.assertNotIn('PRIVATE',str(result))
        self.assertEqual(self.log.call_count,2)
        self.assertEqual(self.event()['outcome'],'query_failed')
        self.now = 60
        self.assertFalse(self.probe()['ready'])
        self.assertEqual(self.event()['suppressed'],2)
        self.assertEqual(self.db.execute.call_count,4)
        @contextmanager
        def failed_end(*, readiness):
            self.assertTrue(readiness)
            yield self.db
            raise RuntimeError('PRIVATE')
        self.db.execute.side_effect = None
        self.queue._connection.side_effect = failed_end
        self.assertFalse(self.probe()['ready'])
        self.assertEqual(self.event()['outcome'],'finish_failed')

    def test_dispatcher_failure_during_probe_and_log_failure(self):
        self.db.execute.side_effect = lambda sql:self.h.failed(ValueError('PRIVATE'))
        self.assertFalse(self.probe()['ready'])
        self.assertEqual(self.event()['outcome'],'dispatcher_unready')
        self.now = 61
        self.log.side_effect = OSError('PRIVATE')
        self.assertFalse(self.probe()['ready'])
        self.queue._connection.assert_called_once_with(readiness=True)
