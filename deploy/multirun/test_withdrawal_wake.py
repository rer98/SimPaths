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


class OrdinarySweep(unittest.TestCase):
    def setUp(self):
        f=fixtures.Groups()
        self.addCleanup(f.doCleanups)
        f.setUp()
        v=self.v=f.v
        v._requested_pending=[]
        v._requested_refresh=float('inf')
        v._retirement_pending=['one','two','three']
        v._retirement_offset=0
        self.ready=v.retirement_ready

    def test_new_signal_yields_after_current_entry_and_replays_do_not_starve_expiry(self):
        v=self.v
        visited=[]
        def visit(path):
            visited.append(path.name)
            for _ in range(10):self.ready.set()
        with patch.object(v,'_retire_entry_locked',side_effect=visit), \
                patch.object(v,'_requested_publications',return_value=[]) as lookup, \
                patch.object(v,'_refresh_summary_retention'):
            for n in (1,2,3):
                self.assertEqual(v.retire(), n<3)
                self.assertEqual(visited,['one','two','three'][:n])
                self.assertEqual(lookup.call_count,n-1)
                self.assertTrue(self.ready.is_set())
                self.assertEqual(v.retirement_interruptible,n<3)
            self.assertIsNone(v._retirement_pending)
            self.assertEqual(v._retirement_offset,0)

    def test_admission_is_independent(self):
        v=self.v
        self.ready.set()
        with patch.object(v,'_retire_entry_locked') as visit:
            self.assertFalse(v._retire_locked())
        self.assertEqual(visit.call_count,3)
        self.assertTrue(self.ready.is_set())

    def test_busy_keeps_cursor_and_backoff_even_after_a_previous_yield(self):
        v=self.v
        v.retirement_interruptible=True
        v.backend.prune_busy_errors=(BlockingIOError,)
        def busy(path):
            self.ready.set()
            raise BlockingIOError()
        with patch.object(v,'_retire_entry_locked',side_effect=busy),patch.object(v,'_refresh_summary_retention'):
            self.assertTrue(v.retire())
        self.assertEqual(v._retirement_offset,0)
        self.assertFalse(v.retirement_interruptible)
        self.assertTrue(self.ready.is_set())

    def test_priority_keeps_fairness_and_pending_signal(self):
        v=self.v
        v._requested_pending=['next']
        v._requested_streak=3
        self.ready.set()
        calls=[]
        def group(requested,*args):
            calls.append(requested.pop())
        with patch.object(v,'_retire_entry_locked',side_effect=lambda p:calls.append(p.name)), \
                patch.object(v,'_retire_requested_locked',side_effect=group), \
                patch.object(v,'_refresh_summary_retention'),redirect_stdout(StringIO()):
            v.retire()
        self.assertEqual(calls,['one','next','two','three'])
        self.assertTrue(self.ready.is_set())
        self.assertFalse(v.retirement_interruptible)

    def test_signal_during_entry_reports_ordinary_work_at_next_discovery(self):
        v=self.v
        def visit(path):
            self.ready.set()
        with patch.object(v,'_retire_entry_locked',side_effect=visit), \
                patch.object(v,'_refresh_summary_retention'), \
                patch.object(v,'_requested_publications',return_value=['one']), \
                redirect_stdout(StringIO()) as out:
            self.assertTrue(v.retire())
            self.ready.maintenance_phase('idle')
            with patch.object(v,'_retire_locked',return_value=True):
                v.retire()
        self.assertIn('"signal_ordinary_us"',out.getvalue())
        self.assertFalse(self.ready.is_set())


class NotificationPause(unittest.TestCase):
    def pause(self,elapsed,pending=True,progress=False,interruptible=True,notified=True):
        from . import runtime
        stop,ready=Mock(),Mock()
        stop.is_set.return_value=False
        ready.wait.return_value=notified
        with patch.object(runtime.time,'monotonic',return_value=elapsed):
            runtime._maintenance_pause(stop,ready,0,pending,progress,interruptible)
        return stop.wait,ready.wait

    def test_long_ordinary_sweep_skips_remaining_sleep(self):
        wait,event=self.pause(4.477)
        event.assert_called_once_with(1)
        wait.assert_not_called()

    def test_replay_rate_bound(self):
        wait,event=self.pause(.25)
        event.assert_called_once_with(1)
        wait.assert_called_once_with(.75)

    def test_no_signal_keeps_one_second_pause(self):
        wait,event=self.pause(.25,notified=False)
        event.assert_called_once_with(1)
        wait.assert_not_called()

    def test_busy_and_group_cadence(self):
        for progress,delay in ((True,.25),(False,1)):
            wait,event=self.pause(2,progress=progress,interruptible=False)
            wait.assert_called_once_with(delay)
            event.assert_not_called()

    def test_nested_intervals_are_part_of_visualiser_total(self):
        signal=visualiser._RetirementSignal()
        with patch.object(visualiser.time,'perf_counter_ns',side_effect=range(0,100000,1000)):
            signal.set()
            for part in ('lookup','retention','pressure','locks','ordinary','priority'):
                signal.maintenance_phase('visualiser_'+part)
            signal.maintenance_phase('idle')
            data=signal.consume()
        self.assertEqual(data['signal_us'],8)
        self.assertEqual(data['signal_visualiser_us'],6)
        for part in ('lookup','retention','pressure','locks','ordinary','priority'):
            self.assertEqual(data['signal_'+part+'_us'],1)
