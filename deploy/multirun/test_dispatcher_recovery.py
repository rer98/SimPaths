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
