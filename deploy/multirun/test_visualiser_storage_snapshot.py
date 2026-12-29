"""(C) Copyright 2026, by Ross Richardson

Read-only Visualiser storage observations preserve summaries and writer history.
Fictional tiny files only; no calculation build, network, database or simulation.
@author ross richardson
"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
import os
import tempfile
import time
from unittest.mock import patch
from types import SimpleNamespace
import unittest

from . import test_visualiser_summary_holds as fixtures
from . import visualiser_summary_cache as summaries
from .visualiser_summary_holds import STATE, RECEIPT_BYTES, SummaryCapacityError
from .visualiser_backend import VisualiserBackend
from .visualiser_summary_cache import MIB, SummaryCache


class StorageSnapshotTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.cache=SummaryCache(self.root/'summaries',maximum_bytes=MIB,maximum_entries=4)
        self.backend=SimpleNamespace(summary_cache=self.cache)
        source=self.root/'fictional.json';source.write_bytes(b'{"fictional":true}');source.chmod(0o600)
        with self.cache.entry(dict(owner='fictional',configuration='one',seed='606')) as entry:
            entry.publish(source)
            self.key=entry.key

    def files(self):
        return {str(path.relative_to(self.cache.root)):(path.read_bytes(),path.stat().st_mode,path.stat().st_mtime_ns)
                for path in self.cache.root.rglob('*') if path.is_file()}

    def snapshot(self):
        return VisualiserBackend.storage_readonly_snapshot(self.backend)

    def test_valid_observation_keeps_summary_bytes_history_and_allowances(self):
        before=self.files();limits=(self.cache.maximum_bytes,self.cache.maximum_entries)
        result=self.snapshot()
        self.assertEqual(result['entries'],1)
        self.assertEqual(result['deferred'],0)
        self.assertEqual(self.files(),before)
        self.assertEqual((self.cache.maximum_bytes,self.cache.maximum_entries),limits)

    def test_running_check_reuses_own_source_lock_and_never_waits_for_another_worker(self):
        expected=self.snapshot()
        def running():return VisualiserBackend.running_storage_snapshot(self.backend)
        with ThreadPoolExecutor(max_workers=1) as worker:
            with self.cache._lock('.cache.lock'):
                self.assertEqual(running(),expected)
                with self.assertRaises(BlockingIOError):worker.submit(running).result(timeout=2)
            self.assertEqual(worker.submit(running).result(timeout=2),expected)

    def test_incomplete_writer_directory_is_left_for_the_writer_to_clean(self):
        pending=self.cache.root/'.pending-fictional';pending.mkdir(mode=0o700)
        (pending/'metrics.json').write_bytes(b'fictional unfinished write')
        before=self.files()
        with self.assertRaisesRegex(ValueError,'writer cleanup'):self.snapshot()
        self.assertEqual(self.files(),before)
        VisualiserBackend.storage_snapshot(self.backend)
        self.assertFalse(pending.exists())

    def test_invalid_summary_is_not_deleted_or_recorded_as_rejected_by_observation(self):
        receipt=self.cache.root/self.key/'receipt.json';receipt.write_bytes(b'{"invalid":true}')
        before=self.files()
        with self.assertRaisesRegex(ValueError,'verify an entry'):self.snapshot()
        self.assertEqual(self.files(),before)
        self.cache._entries()
        self.assertFalse((self.cache.root/self.key).exists())

    def test_changed_file_size_is_unavailable_without_discarding_the_summary(self):
        metrics=self.cache.root/self.key/'metrics.json';metrics.write_bytes(b'x')
        before=self.files()
        with self.assertRaises(ValueError):self.snapshot()
        self.assertEqual(self.files(),before)

    def test_no_cache_has_the_existing_empty_numeric_snapshot(self):
        result=VisualiserBackend.storage_snapshot(SimpleNamespace(summary_cache=None))
        self.assertEqual(result['bytes'],0);self.assertEqual(result['deferred'],0)


class ReceiptReuseTests(unittest.TestCase):
    """Exercise numeric snapshots with real receipts, holds and changing limits."""

    def setUp(self):
        self.f = fixtures.SummaryHoldTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.c = self.f.cache
        self.backend = SimpleNamespace(summary_cache=self.c)
        self.key = self.f.publish()
        self.directory = self.c.root/self.key
        self.receipt = self.directory/'receipt.json'
        self.payload = self.directory/'metrics.json'
        self.initial = self.snapshot()
        self.promise = self.c.entry_bytes + RECEIPT_BYTES

    def snapshot(self):
        return VisualiserBackend.storage_readonly_snapshot(self.backend)

    def test_burst_rechecks_every_file_and_ledger_but_matches_once(self):
        self.f.retain()
        holds = self.c.holds
        with patch.object(holds, 'occupancy', wraps=holds.occupancy) as match, \
             patch.object(holds, '_ledger_body', wraps=holds._ledger_body) as read, \
             patch.object(self.c, '_receipt', wraps=self.c._receipt) as receipt:
            expected = self.snapshot()
            self.assertEqual(VisualiserBackend.storage_snapshot(self.backend), expected)
            self.assertEqual(VisualiserBackend.running_storage_snapshot(self.backend), expected)
            self.assertEqual(self.snapshot(), expected)
            self.assertEqual((receipt.call_count, read.call_count, match.call_count), (4, 4, 1))

    def test_same_length_hold_edit_and_disappearance(self):
        self.f.retain()
        path = self.c.root/STATE
        self.assertEqual(self.snapshot()['promised_entries'], 2)
        stat = path.stat()
        before = path.read_bytes()
        path.write_bytes(before.replace(b'attempt-1', b'attempt-2'))
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(self.snapshot()['promised_entries'], 3)
        path.unlink()
        self.assertEqual(self.snapshot(), self.initial)
        path.write_bytes(b'')
        path.chmod(0o600)
        with self.assertRaises(SummaryCapacityError):
            self.snapshot()

    def test_deferred_expiry_and_clock_reversal(self):
        end = time.time()+60
        self.f.retain([self.f.pair(expires=end)])
        records = self.c.holds.load()
        next(iter(records.values()))['admitted'] = False
        self.c.holds.save(records)
        with patch.object(time, 'time', return_value=end-1) as now:
            self.assertEqual(self.snapshot()['deferred'], 1)
            now.return_value = end
            self.assertEqual(self.snapshot()['deferred'], 0)
            now.return_value = end-0.1
            self.assertEqual(self.snapshot()['deferred'], 1)

    def test_same_count_same_size_different_summary(self):
        self.f.retain()
        expected = self.snapshot()
        self.c._remove(self.directory)
        self.f.publish('scenario')
        current = self.snapshot()
        self.assertEqual(current['bytes'], expected['bytes'])
        self.assertEqual(current['promised_bytes'], expected['promised_bytes']+self.promise)

    def test_changing_entry_allowance_updates_the_missing_promise(self):
        self.f.retain()
        expected = self.snapshot()
        self.c.entry_bytes += 1
        self.assertEqual(self.snapshot(), dict(expected, promised_bytes=expected['promised_bytes']+1))

    def test_incomplete_receipt_set_never_reuses_counts(self):
        self.f.retain()
        holds = self.c.holds
        expected = self.snapshot()
        with patch.object(summaries, 'MAX_HINTS', 0), patch.object(holds, 'occupancy', wraps=holds.occupancy) as match:
            self.assertEqual(self.snapshot(), expected)
            self.assertEqual(self.snapshot(), expected)
            self.assertEqual(match.call_count, 2)

    def test_warm_ledger_still_checks_permissions_and_writer_reads(self):
        self.f.retain()
        self.snapshot()
        path = self.c.root/STATE
        path.chmod(0o640)
        with self.assertRaises(SummaryCapacityError):
            self.snapshot()
        path.chmod(0o600)
        holds = self.c.holds
        with patch.object(holds, '_validate', wraps=holds._validate) as validate:
            with self.c._lock('.cache.lock'):
                self.assertEqual(len(holds.load()), 1)
            validate.assert_called_once()

    def test_only_numeric_snapshots_reuse_decoding(self):
        with patch.object(self.c,'_decode_receipt',wraps=self.c._decode_receipt) as decode:
            self.assertEqual(VisualiserBackend.storage_snapshot(self.backend), self.initial)
            self.assertEqual(VisualiserBackend.running_storage_snapshot(self.backend), self.initial)
            decode.assert_not_called()
            with self.c._lock('.cache.lock'):
                self.c._entries(read_only=True)
            decode.assert_called_once()
        self.assertFalse(getattr(self.c, '_withdrawal_hints', {}))

    def test_warm_receipt_cannot_hide_same_size_edit_with_original_time(self):
        before = self.receipt.stat()
        body = self.receipt.read_bytes()
        changed = body.replace(b'attempt-1', b'attempt-2')
        self.assertNotEqual(body, changed)
        self.receipt.write_bytes(changed)
        os.utime(self.receipt, ns=(before.st_atime_ns, before.st_mtime_ns))
        with self.assertRaisesRegex(ValueError,'verify an entry'):
            self.snapshot()
        self.assertEqual(self.receipt.read_bytes(),changed)
        self.assertEqual(VisualiserBackend.storage_snapshot(self.backend)['entries'],0)
        self.assertFalse(self.directory.exists())
        self.assertFalse(self.c._snapshot_receipts)

    def test_valid_receipt_reformat_and_changed_payload_are_recounted(self):
        self.receipt.write_bytes(self.receipt.read_bytes()+b' ')
        self.assertEqual(self.snapshot()['bytes'],self.initial['bytes']+1)
        other = SummaryCache(self.c.root,maximum_bytes=MIB,maximum_entries=3,entry_bytes=self.c.entry_bytes)
        other.prune(owner='alice')
        self.assertEqual(self.snapshot()['bytes'],0)
        self.assertFalse(self.c._snapshot_receipts)
        self.f.source.write_bytes(b'new')
        self.assertEqual(self.f.publish(), self.key)
        self.assertEqual(self.snapshot()['bytes'],3+self.receipt.stat().st_size)

    def test_new_directory_reusing_receipt_must_match_identity(self):
        wrong = self.c.root/('c'*64)
        self.directory.rename(wrong)
        with self.assertRaises(ValueError):
            self.snapshot()

    def test_readonly_warm_snapshot_still_rejects_unsafe_paths(self):
        for path in (self.directory, self.receipt, self.payload):
            mode = path.stat().st_mode
            with self.subTest(path=path.name):
                try:
                    path.chmod(mode|0o040)
                    with self.assertRaises(ValueError):
                        self.snapshot()
                finally:
                    path.chmod(mode)
        for path in (self.payload, self.receipt):
            outside = self.f.root/'other'
            path.rename(outside)
            with self.assertRaises(ValueError):
                self.snapshot()
            path.symlink_to(outside)
            with self.assertRaises(ValueError):
                self.snapshot()
            path.unlink()
            path.hardlink_to(outside)
            with self.assertRaises(ValueError):
                self.snapshot()
            outside.unlink()
            self.assertEqual(self.snapshot(), self.initial)

    def test_size_changes_detected_on_reused_receipt(self):
        self.payload.write_bytes(b'x')
        with self.assertRaises(ValueError):
            self.snapshot()
        self.assertTrue(self.payload.exists())

    def test_restore_still_verifies_content_of_same_size_payload(self):
        self.payload.write_bytes(b'y'*self.payload.stat().st_size)
        self.assertEqual(self.snapshot(), self.initial)
        self.assertFalse(self.f.restore())
        self.assertEqual(self.snapshot()['entries'],0)

    def test_entry_limit_and_total_ceiling_are_live(self):
        self.c.maximum_bytes *= 2
        self.c.maximum_entries += 2
        result = self.snapshot()
        self.assertEqual((result['maximum_bytes'],result['maximum_entries']),(2*MIB,5))
        self.c.entry_bytes = 100
        with self.assertRaises(ValueError):
            self.snapshot()

    def test_holds_and_attempt_changes_take_effect_between_scans(self):
        self.f.retain()
        expected = self.initial['bytes']+self.promise
        for _ in range(2):
            result = self.snapshot()
            self.assertEqual((result['promised_bytes'],result['promised_entries']),(expected,2))
        records = self.c.holds.load()
        row = next(iter(records.values()))
        row['configurations'][0]['attempt'] = 'new'
        self.c.holds.save(records)
        self.assertEqual(self.snapshot()['promised_bytes'],expected+self.promise)
        row['admitted'] = False
        self.c.holds.save(records)
        self.assertEqual(self.snapshot(),dict(self.initial, deferred=1))

    def test_missing_partner_arrives_and_is_removed(self):
        pair = self.f.pair()
        pair['configurations'][1]['attempt'] = 'attempt-1'
        self.f.retain([pair])
        self.assertEqual(self.snapshot()['promised_bytes'],self.initial['bytes']+self.promise)
        key = self.f.publish('alternative')
        now = self.snapshot()
        self.assertEqual(now['promised_bytes'],now['bytes'])
        self.assertEqual(now['promised_entries'],2)
        self.c._remove(self.c.root/key)
        self.assertEqual(self.snapshot()['promised_bytes'],self.initial['bytes']+self.promise)

    def test_expiry_without_ledger_write(self):
        end = time.time()+60
        self.f.retain([self.f.pair(expires=end)])
        self.assertEqual(self.snapshot()['promised_entries'],2)
        with patch.object(time,'time',return_value=end):
            self.assertEqual(self.snapshot(),self.initial)

    def test_corrupt_commitments_do_not_return_previous_occupancy(self):
        self.f.retain()
        self.assertEqual(self.snapshot()['promised_entries'],2)
        (self.c.root/STATE).write_bytes(b'bad')
        with self.assertRaises(SummaryCapacityError):
            self.snapshot()

    def test_cache_bound_and_fallback_keep_correct_total(self):
        self.f.publish('second')
        with patch.object(summaries,'MAX_HINTS',1):
            expected = self.snapshot()
            with patch.object(self.c,'_decode_receipt',wraps=self.c._decode_receipt) as decode:
                self.assertEqual(self.snapshot(),expected)
                decode.assert_called_once()
            self.assertEqual(len(self.c._snapshot_receipts),1)
        with patch.object(summaries,'MAX_HINTS',0):
            self.assertEqual(self.snapshot(),expected)
            self.assertFalse(self.c._snapshot_receipts)

    def test_complex_identity_uses_full_decoding(self):
        identity = dict(self.f.identity('other'), calculation={'nested':{'name':'file'}})
        with self.c.entry(identity) as entry:
            self.assertTrue(entry.publish(self.f.source))
        expected = self.snapshot()
        self.assertEqual(expected['entries'],2)
        self.assertNotIn(entry.key,self.c._snapshot_receipts)
        self.assertEqual(self.snapshot(),expected)

    def test_compressed_and_plain_sizes_use_actual_stored_bytes(self):
        self.c.compression = True
        key = self.f.publish('other')
        compressed = self.c.root/key
        receipt = compressed/'receipt.json'
        payload = compressed/'metrics.json.gz'
        self.assertEqual(json.loads(receipt.read_bytes())['stored_bytes'],payload.stat().st_size)
        size = self.initial['bytes']+receipt.stat().st_size+payload.stat().st_size
        for _ in range(2):
            self.assertEqual(self.snapshot()['bytes'],size)
        payload.write_bytes(b'bad')
        with self.assertRaises(ValueError):
            self.snapshot()


if __name__=='__main__':unittest.main()
