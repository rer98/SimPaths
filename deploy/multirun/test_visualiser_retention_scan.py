"""(C) Copyright 2026, by Ross Richardson
Validate live metadata, protected commitments and safe fallbacks during cache rotation.
@author ross richardson
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import time
import unittest
from unittest.mock import patch

from jasmine_web.batch.visualiser_summary_retention import _RotationTrace
from . import test_visualiser_summary_holds as fixtures
from . import visualiser_summary_cache as cache
from .visualiser_summary_holds import STATE, scope, SummaryCapacityError


class RetentionScanTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.SummaryHoldTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.c = self.f.cache
        self.key = self.f.publish()
        self.entry = self.c.root/self.key
        self.ledger = self.c.root/STATE

    def review(self, plans=None, *, background=True, check=None, owner_entries=None, scan_check=None):
        self.detail = {}
        trace = _RotationTrace(self.detail)
        self.result = self.c.holds.replace('alice', 'experiment',
            [self.f.pair()] if plans is None else plans, calculation=scope(self.f.calculation),
            owner_entries=owner_entries or self.c.maximum_entries, background=background,
            check=check, trace=trace, wait_seconds=.1, scan_check=scan_check)
        trace.stage(None)
        return self.detail

    def test_large_cold_scan_spreads_deadlines_and_no_hit_renews_them(self):
        scan = self.c._retention_scan()
        for i in range(256):
            scan.next[format(i, '02x')+'0'*62] = (scan.now+60, 'stamp')
        scan.publish()
        deadlines = [hint[0]-scan.now for hint in self.c._withdrawal_hints.values()]
        self.assertEqual((min(deadlines),max(deadlines),len(set(deadlines))), (30,60,256))
        warm = self.c._retention_scan()
        warm.next = dict(warm.old)
        warm.hits = 256
        warm.publish()
        self.assertEqual(warm.old,self.c._withdrawal_hints)

    def test_reason_counts_distinguish_absence_metadata_expiry_and_changed_plan(self):
        self.assertEqual(self.review()['retention_read_absent'],1)
        before = self.c._withdrawal_hints[self.key][0]
        self.assertEqual(self.review()['retention_reuses'],1)
        self.assertEqual(self.c._withdrawal_hints[self.key][0],before)
        path = self.entry/'receipt.json'
        os.utime(path,(10,10))
        self.assertEqual(self.review()['retention_read_metadata'],1)
        with patch.object(cache.time,'monotonic',return_value=self.c._withdrawal_hints[self.key][0]):
            self.assertEqual(self.review()['retention_read_expired'],1)
        self.assertEqual(self.review([])['retention_read_changed_plan'],1)

    def test_interrupted_changed_plan_preserves_original_ledger_and_complete_hints(self):
        self.review()
        old = dict(self.c._withdrawal_hints)
        before = self.ledger.read_bytes()
        def stop():
            raise InterruptedError()
        with self.assertRaises(InterruptedError):
            self.review([],scan_check=stop)
        self.assertEqual(self.ledger.read_bytes(),before)
        self.assertEqual(self.c._withdrawal_hints,old)
        self.assertEqual(self.review([])['retention_read_changed_plan'],1)

    def test_required_checks_never_yield_to_scan_signal(self):
        def stop():
            self.fail('required review interrupted')
        self.review(background=False,scan_check=stop)
        self.review(check=lambda:None,scan_check=stop)

    def test_cannot_yield_after_first_abandoned_directory_cleanup(self):
        pending = self.c.root/'.pending-fixture'
        pending.mkdir(mode=0o700)
        def stop_after_mutation():
            self.assertTrue(pending.exists())
        self.review(scan_check=stop_after_mutation)
        self.assertFalse(pending.exists())
        self.assertTrue(self.ledger.exists())

    def test_same_ledger_no_rename_and_required_review_still_reads_and_writes(self):
        first = self.review()
        self.assertEqual((first['retention_reads'],first['retention_writes']),(1,1))
        before = self.ledger.stat()
        with patch.object(self.c,'_receipt',side_effect=AssertionError), patch('os.replace',side_effect=AssertionError):
            d = self.review()
        self.assertEqual((d['retention_reuses'],d['retention_skipped_writes'],d['retention_writes']),(1,1,0))
        self.assertEqual(self.ledger.stat().st_ino,before.st_ino)
        with patch.object(self.c,'_receipt',wraps=self.c._receipt) as read:
            for opts in (dict(background=False),dict(check=lambda: None)):
                self.assertEqual(self.review(**opts)['retention_writes'],1)
            self.assertEqual(read.call_count,2)

    def test_expirations_and_noncanonical_bytes_are_actually_pruned(self):
        expiry=time.time()+5
        plans=[self.f.pair(), self.f.pair('later',expires=expiry)]
        self.review(plans)
        with patch('time.time',return_value=expiry+1):
            d=self.review(plans)
            self.assertEqual((d['retention_unchanged'], d['retention_writes']),(1,1))
            self.assertEqual(len(json.loads(self.ledger.read_bytes())['holds']),1)
        self.ledger.write_bytes(self.ledger.read_bytes()+b' ')
        self.assertEqual(self.review()['retention_writes'],1)

    def test_missing_and_malformed_ledger(self):
        self.review([])
        self.ledger.unlink()
        self.assertEqual(self.review([])['retention_writes'],1)
        self.ledger.write_bytes(b'bad')
        with self.assertRaises(SummaryCapacityError):
            self.review()
        self.assertEqual(self.ledger.read_bytes(),b'bad')

    def test_changed_commitments_take_one_fresh_pass_and_prime_the_next(self):
        self.review([])
        with patch.object(self.c,'_receipt',wraps=self.c._receipt) as read:
            d = self.review()
            self.assertEqual((d['retention_reads'],d['retention_reuses'],read.call_count),(1,0,1))
            self.assertNotIn('retention_rescans',d)
        self.assertEqual(self.result,dict(admitted=1,deferred=0))
        self.assertEqual(self.review()['retention_reuses'],1)
        self.assertEqual(self.review([])['retention_reads'],1)
        self.assertEqual(self.c.holds.load(),{})

    def test_changed_limit_can_never_break_existing_promise(self):
        self.review()
        before=self.ledger.read_bytes()
        with patch.object(self.c,'_receipt',wraps=self.c._receipt) as read:
            with self.assertRaises(SummaryCapacityError):
                self.review(owner_entries=1)
            self.assertEqual(read.call_count,1)
        self.assertFalse(self.c._withdrawal_hints)
        self.assertEqual(self.ledger.read_bytes(),before)

    def test_pressure_checks_fresh_before_eviction(self):
        self.f.publish('unrelated')
        self.review()
        self.c.maximum_entries=2
        with patch.object(self.c,'_receipt',wraps=self.c._receipt) as read:
            d=self.review()
            self.assertEqual((d['retention_reuses'],d['retention_rescans'],read.call_count),(2,1,2))
        self.assertTrue(self.f.restore())
        self.assertFalse(self.f.restore('unrelated'))

    def test_invalid_new_receipt_same_size_and_mtime(self):
        self.review()
        receipt=self.entry/'receipt.json'
        stamp=receipt.stat().st_mtime_ns
        other=self.entry/'new'
        other.write_bytes(receipt.read_bytes().replace(b'alice',b'carol'))
        other.chmod(0o600)
        os.utime(other,ns=(stamp,stamp))
        os.replace(other,receipt)
        self.assertEqual(self.review()['retention_reuses'],0)
        self.assertFalse(self.entry.exists())

    def test_payload_and_directory_rechecked(self):
        self.review()
        (self.entry/'metrics.json').unlink()
        self.assertEqual(self.review()['retention_reads'],1)
        self.assertFalse(self.entry.exists())
        self.f.publish()
        self.review()
        self.entry.chmod(0o755)
        self.assertEqual(self.review()['retention_reads'],1)
        self.assertFalse(self.entry.exists())

    def test_same_size_payload_corruption_still_fails_restore(self):
        self.review()
        file=self.entry/'metrics.json'
        file.write_bytes(b'z'*file.stat().st_size)
        self.review()
        self.assertFalse(self.f.restore())

    def test_cold_process_and_publication_by_another_writer(self):
        self.review()
        other=cache.SummaryCache(self.c.root,maximum_entries=3,maximum_bytes=cache.MIB,
                                 entry_bytes=self.c.entry_bytes,compression=True)
        with other.entry(self.f.identity('alternate')) as entry:
            self.assertTrue(entry.publish(self.f.source))
        d=self.review()
        self.assertEqual((d['retention_reads'],d['retention_reuses']),(1,1))
        self.assertEqual(self.review()['retention_reuses'],2)
        self.c=other
        self.assertEqual(self.review()['retention_reads'],2)

    def test_withdrawal_of_cached_target_requires_full_read(self):
        self.review()
        d=self.c.prune_deleted_sources([('alice','baseline','job-baseline','attempt-1')])
        self.assertEqual((d['summary_reads'],d['summary_removed']),(1,1))
        self.assertEqual(self.review([])['retention_entries'],0)
        self.assertFalse(self.c.holds.load())

    def test_failed_save_forces_cold_retry(self):
        self.review([])
        with patch('os.replace',side_effect=OSError('fixture')), self.assertRaises(OSError):
            self.review()
        self.assertFalse(self.c._withdrawal_hints)
        self.assertEqual(self.c.holds.load(),{})
        self.assertEqual(self.review()['retention_reads'],1)

    def test_hits_exhaust_original_lifetime_and_memory_is_bounded(self):
        self.f.publish('unrelated')
        with patch.object(cache,'MAX_HINTS',1):
            with patch.object(cache.time,'monotonic',return_value=100):
                self.review()
            with patch.object(cache.time,'monotonic',return_value=159):
                self.assertEqual(self.review()['retention_reuses'],1)
            with patch.object(cache.time,'monotonic',return_value=160):
                self.assertEqual(self.review()['retention_reads'],2)
            self.assertEqual(len(self.c._withdrawal_hints),1)

    def test_held_cache_prevents_warm_scan(self):
        self.review()
        before=self.ledger.read_bytes()
        with ThreadPoolExecutor(1) as pool, self.c._lock('.cache.lock'):
            with self.assertRaises(BlockingIOError):
                pool.submit(self.review).result(timeout=3)
        self.assertEqual(before,self.ledger.read_bytes())

    def test_deferred_becoming_admitted_rechecks_every_entry(self):
        self.review(owner_entries=1)
        self.assertEqual(self.result,dict(admitted=0,deferred=1))
        d=self.review()
        self.assertEqual((d['retention_rescans'],d['retention_rechecked']),(1,1))
        self.assertEqual(self.result,dict(admitted=1,deferred=0))

    def test_full_read_only_inventory_never_uses_hints(self):
        self.review()
        self.review()
        with patch.object(self.c,'_receipt',wraps=self.c._receipt) as read:
            self.assertEqual(len(self.c._entries(read_only=True)),1)
            read.assert_called_once_with(self.entry)

    def test_new_expiry_cannot_extend_existing_expiry(self):
        cutoff=time.time()+600
        self.review([self.f.pair(expires=cutoff)])
        d=self.review()
        self.assertEqual(d['retention_skipped_writes'],1)
        self.assertEqual(next(iter(self.c.holds.load().values()))['expires_at'],cutoff)

    def test_byte_pressure_rechecks_before_eviction(self):
        self.f.publish('unrelated')
        self.review()
        self.c.maximum_bytes=600*1024
        d=self.review()
        self.assertEqual((d['retention_rescans'],d['retention_rechecked']),(1,2))
        self.assertTrue(self.f.restore())
        self.assertFalse(self.f.restore('unrelated'))
