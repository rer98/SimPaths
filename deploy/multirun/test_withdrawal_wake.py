"""(C) Copyright 2026, by Ross Richardson
Test wake propagation, bounded yielding, discovery races and idle shutdown.
@author ross richardson
"""
import asyncio
from contextlib import redirect_stdout
from io import StringIO
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
from .runtime import private_processors
from jasmine_web.batch import visualiser
import test_batch_visualiser_retirement_groups as fixtures


class Wake(unittest.TestCase):
    def setUp(self):
        self.f=f=fixtures.Groups()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.v=f.v
        self.ready=self.v.retirement_ready

    def test_idle_and_signalled_discovery(self):
        v=self.v
        v._requested_pending=[]
        v._requested_refresh=float('inf')
        with patch.object(v,'_requested_publications',return_value=['fresh']) as lookup:
            self.assertFalse(v._refresh_retirement_priority())
            lookup.assert_not_called()
            for _ in range(50):self.ready.set()
            self.assertTrue(v._refresh_retirement_priority())
            self.assertEqual(v._requested_pending,['fresh'])
            self.assertFalse(self.ready.is_set())
            lookup.assert_called_once()

    def test_signal_preserved_during_existing_group_and_discovery(self):
        v=self.v
        self.ready.set()
        with patch.object(v,'_requested_publications',side_effect=lambda:self.ready.set() or []) as lookup:
            self.assertFalse(v._refresh_retirement_priority())
            lookup.assert_not_called()
            self.assertTrue(self.ready.is_set())
            v._requested_pending=[]
            self.assertTrue(v._refresh_retirement_priority())
            self.assertTrue(self.ready.is_set())
            lookup.side_effect=None
            lookup.return_value=['b']
            self.assertTrue(v._refresh_retirement_priority())
            self.assertFalse(self.ready.is_set())
            self.assertEqual(v._requested_pending,['b'])

    def test_progress_needs_real_removal(self):
        v=self.v
        with patch.object(visualiser,'RETIRE_UNLINK_SECONDS',0),patch.object(v,'_refresh_summary_retention'), \
                patch.object(v,'disk_storage',None,create=True),redirect_stdout(StringIO()):
            original=v._retire_group_locked
            def group(*args):
                success=original(*args)
                if success:v.stop.set()
                return success
            with patch.object(v,'_retire_group_locked',side_effect=group):
                v.retire()
            self.assertTrue(v.retirement_progress)
            self.assertEqual(len(v._requested_pending),15)
            v.stop.clear()
            with patch.object(v,'_retire_locked',return_value=True):
                v.retire()
            self.assertFalse(v.retirement_progress)

    def test_failed_read_falls_back_to_periodic_lookup(self):
        v=self.v
        self.ready.set()
        v._requested_pending=[]
        with patch.object(v,'_requested_publications',side_effect=[RuntimeError(),['fresh']]) as lookup:
            with self.assertLogs(visualiser.LOG,level='WARNING'):
                v._refresh_retirement_priority()
            self.assertFalse(self.ready.is_set())
            v._requested_refresh=0
            v._refresh_retirement_priority()
            self.assertEqual(lookup.call_count,2)
            self.assertEqual(v._requested_pending,['fresh'])


class Maintenance(unittest.IsolatedAsyncioTestCase):
    def service(self):
        v=SimpleNamespace(stop=threading.Event(),max_workers=0,retirement_ready=threading.Event())
        return SimpleNamespace(visualiser=v,results=SimpleNamespace(downloads=Mock()))

    async def test_commit_wakes_idle_service_and_shutdown_wakes_wait(self):
        s=self.service()
        v=s.visualiser
        idle=threading.Event()
        done=threading.Event()
        wait=v.retirement_ready.wait
        def waiting(delay):
            idle.set()
            return wait(delay)
        def visit():
            if v.retirement_ready.is_set():
                v.retirement_ready.clear()
                done.set()
            return False
        v.retire=visit
        with patch.object(v.retirement_ready,'wait',side_effect=waiting):
            async with private_processors(s,threading.Event()):
                self.assertTrue(await asyncio.to_thread(idle.wait,2))
                v.retirement_ready.set()
                self.assertTrue(await asyncio.to_thread(done.wait,3))
        self.assertEqual(s.results.downloads.retire.call_count,2)

    async def test_delay_only_shortened_for_progress(self):
        s=self.service()
        v=s.visualiser
        stop=threading.Event()
        sequence=iter([True,False])
        def visit():
            v.retirement_progress=next(sequence)
            return True
        v.retire=visit
        waits=[]
        def wait(delay):
            waits.append(delay)
            if len(waits)==2:stop.set()
        with patch.object(stop,'wait',side_effect=wait):
            async with private_processors(s,stop):
                for _ in range(100):
                    if stop.is_set():break
                    await asyncio.sleep(.01)
        self.assertEqual(waits,[.25,1])
