"""(C) Copyright 2026, by Ross Richardson
Measure coalesced withdrawal signals, background rotation and live cache rechecks.
@author ross richardson
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

from . import test_visualiser_retirement_contention as contention
from . import test_visualiser_summary_holds as seeds
from . import visualiser_summary_cache as cache
from .backup_visualiser import summary_guard
from .visualiser_backend import VisualiserBackend
from jasmine_web.batch import visualiser, visualiser_summary_retention as rotation
import test_batch_visualiser_summary_retention as planning


class Signals(unittest.TestCase):
    def test_first_notification_and_non_overlapping_intervals(self):
        event = visualiser._RetirementSignal()
        with patch.object(visualiser.time, 'perf_counter_ns', side_effect=[
                1000, 2000, 6000, 10000, 15000, 17000, 18000]):
            event.maintenance_phase('visualiser')
            event.set()
            event.set()
            event.maintenance_phase('idle')
            event.maintenance_phase('download')
            event.maintenance_phase('visualiser')
            self.assertEqual(event.consume(), dict(signals=2, signal_us=15,
                signal_visualiser_us=6, signal_idle_us=4, signal_download_us=5))
            self.assertFalse(event.is_set())
            self.assertEqual(event.consume(), {})
            event.set()
            self.assertTrue(event.is_set())

    def test_signal_clear_restarts_timer(self):
        event = visualiser._RetirementSignal()
        event.set()
        event.clear()
        self.assertEqual(event.consume(), {})
        event.set()
        self.assertEqual(event.consume()['signals'], 1)


class Background(unittest.TestCase):
    def setUp(self):
        case = self.case = planning.RetentionPlanningTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        self.v = case.visualiser
        self.backend = case.backend
        self.backend.supports_background_retention = True
        self.backend.summary_retention_experiments.return_value = [('alice','experiment'),('alice','next')]

    def test_listing_is_in_budget_and_first_experiment_still_progresses(self):
        now = [0]
        def slow(**kwargs):
            now[0] += 3
            return [('alice','one'),('alice','two')]
        self.backend.summary_retention_experiments.side_effect = slow
        with patch.object(rotation.time,'monotonic',side_effect=lambda:now[0]), \
                patch.object(self.v,'_sync_summary_retention_locked') as sync:
            detail = self.v._refresh_summary_retention()
            self.assertEqual((detail['retention_listed'],detail['retention_attempts']),(2,1))
            self.assertEqual(detail['retention_sync_us'], detail['retention_max_us'])
            now[0] += 2
            self.v._refresh_summary_retention()
            self.assertEqual([c.args[1] for c in sync.call_args_list], ['one','two'])

    def test_signal_during_listing_yields_and_repeated_signals_cannot_starve_review(self):
        def notify(**kwargs):
            self.v.retirement_ready.set()
            return [('alice','experiment')]
        self.backend.summary_retention_experiments.side_effect = notify
        with patch.object(rotation.time,'monotonic',return_value=100):
            self.assertEqual(self.v._refresh_summary_retention()['retention_yield'],1)
        with patch.object(rotation.time,'monotonic',return_value=114):
            self.v.retirement_ready.set()
            self.v._refresh_summary_retention()
            self.backend.retain_summaries.assert_not_called()
        with patch.object(rotation.time,'monotonic',return_value=115):
            self.v._refresh_summary_retention()
            self.backend.retain_summaries.assert_called_once()

    def test_signal_during_rotation_yields_between_experiments(self):
        def notify(*args, **kwargs):
            self.v.retirement_ready.set()
        with patch.object(self.v,'_sync_summary_retention_locked',side_effect=notify):
            d = self.v._refresh_summary_retention()
        self.assertEqual((d['retention_yield'],d['retention_attempts']),(1,1))
        self.assertTrue(self.v.retirement_ready.is_set())
        self.assertEqual(self.v._summary_retention_offset,1)

    def test_interrupted_publication_retries_the_same_experiment_from_authority(self):
        self.backend.retain_summaries.side_effect = BlockingIOError
        d = self.v._refresh_summary_retention()
        self.assertEqual(d['retention_interrupted'],1)
        self.assertEqual(self.backend.retain_summaries.call_args.kwargs['wait_seconds'],.1)
        self.assertEqual(getattr(self.v,'_summary_retention_offset',0),0)
        self.v._summary_retention_next=0
        self.backend.retain_summaries.side_effect = self.case.retain
        self.v._refresh_summary_retention()
        self.assertEqual([c.args[0] for c in self.case.results.summary_retention_snapshot.call_args_list],
                         ['experiment','experiment','next'])
        self.case.sync()
        self.assertNotIn('wait_seconds',self.backend.retain_summaries.call_args.kwargs)

    def test_busy_listing_does_not_spend_the_withdrawal_deadline(self):
        self.v._requested_pending=['fictional']
        self.v._withdrawal_review_by=1
        self.backend.summary_retention_experiments.return_value=None
        d = self.v._refresh_summary_retention()
        self.assertEqual(d['retention_list_busy'],1)
        self.assertEqual(self.v._withdrawal_review_by,1)
        self.backend.retain_summaries.assert_not_called()


class RealGuard(unittest.TestCase):
    def test_due_rotation_and_pruning_both_yield_then_revalidate(self):
        case = contention.BackupContention()
        self.addCleanup(case.doCleanups)
        case.setUp()
        v = case.v
        # Existing grouped fixtures normally disable the background check.
        del v._refresh_summary_retention
        v.backend.supports_background_retention=True
        v.backend.summary_retention_experiments = VisualiserBackend.summary_retention_experiments.__get__(v.backend)
        keys=[case.case.add(str(i)) for i in range(6)]
        for i in range(6):
            case.h.publish(str(i))
        v._requested_pending=keys.copy()
        v._withdrawal_review_by=1
        output=StringIO()
        with ThreadPoolExecutor(1) as pool, summary_guard(case.state), redirect_stdout(output):
            self.assertTrue(pool.submit(v.retire).result(timeout=3))
            self.assertEqual(v._requested_pending,keys)
            self.assertTrue(all(v._path(key).exists() for key in keys))
        record=json.loads(output.getvalue().split('multirun_retirement ')[1])
        self.assertEqual((record['retention_list_busy'], record['summary_busy']), (1,1))
        self.assertTrue(all(type(x) is int and x>=0 for x in record.values()))
        v._summary_retention_next=0
        with redirect_stdout(StringIO()):
            v.retire()
        self.assertEqual(case.verify.call_count,2)
        self.assertFalse(v._requested_pending)
        self.assertFalse(case.h.cache._entries())


class Scans(unittest.TestCase):
    def setUp(self):
        f=self.f=seeds.SummaryHoldTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.key=f.publish()
        self.c=f.cache

    def test_only_a_possible_hit_needs_a_second_path_lookup(self):
        with patch.object(cache,'_fingerprint',wraps=cache._fingerprint) as check:
            other=[('alice','other','other','1')]
            self.assertEqual(self.c.prune_deleted_sources(other)['summary_reads'],1)
            check.assert_not_called()
            self.assertEqual(self.c.prune_deleted_sources(other)['summary_reuses'],1)
            check.assert_called_once()
            target=[('alice','baseline','job-baseline','attempt-1')]
            self.assertEqual(self.c.prune_deleted_sources(target)['summary_removed'],1)
            self.assertEqual(check.call_count,1)

    def test_descriptor_and_live_metadata_agree(self):
        path=self.c.root/self.key
        *result,stamp=self.c._receipt(path,with_stamp=True)
        self.assertEqual(tuple(result),self.c._receipt(path))
        self.assertEqual(stamp,cache._fingerprint(str(path)))

    def test_capture_between_listing_and_replace_bounds_the_wait_and_preserves_holds(self):
        self.f.retain()
        prior=self.c.holds.load()
        backend=VisualiserBackend.__new__(VisualiserBackend)
        backend.summary_cache=self.c
        backend.identity={'node':'fixture'}
        backend.manifest={'files':{'runner.cjs':'a'*64,'calculation.cjs':'b'*64}}
        self.assertEqual(backend.summary_retention_experiments(background=True),[('alice','experiment')])
        with ThreadPoolExecutor(1) as pool, self.c._lock('.cache.lock'):
            attempt = pool.submit(backend.retain_summaries, 'alice','experiment',[],
                                  owner_entries=3,wait_seconds=rotation.BACKGROUND_LOCK_WAIT_SECONDS)
            with self.assertRaises(BlockingIOError):
                attempt.result(timeout=2)
        self.assertEqual(self.c.holds.load(),prior)
        backend.retain_summaries('alice','experiment',[],owner_entries=3)
        self.assertFalse(self.c.holds.load())

    def test_busy_error_in_ledger_is_not_reported_as_a_contended_lock(self):
        backend=VisualiserBackend.__new__(VisualiserBackend)
        backend.summary_cache=self.c
        with patch.object(self.c.holds,'load',side_effect=BlockingIOError),self.assertRaises(BlockingIOError):
            backend.summary_retention_experiments(background=True)
