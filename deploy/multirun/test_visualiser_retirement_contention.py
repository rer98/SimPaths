"""(C) Copyright 2026, by Ross Richardson
Check retirement under the actual summary backup guard with fictional publications.
@author ross richardson
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
import io
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from . import test_visualiser_grouped_retirement as fixture
from .backup_visualiser import ROOT, summary_guard
from .visualiser_summary_cache import SummaryCache, MIB
from jasmine_web.batch.downloads import lock


class BackupContention(TestCase):
    def setUp(self):
        self.case = fixture.Cleanup()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.v = self.case.v
        self.h = self.case.h
        self.state = self.h.root
        cache = self.state / ROOT
        cache.mkdir(parents=True, mode=0o700)
        self.h.cache = self.case.f.backend.summary_cache = SummaryCache(
            cache / 'summaries', maximum_bytes=8*MIB, maximum_entries=32, entry_bytes=256*1024)
        self.verify = self.v.results.requested_retirements = Mock(return_value=True)

    def exercise(self, keys, *, admission=False, ordinary=False):
        v = self.v
        queue = [] if ordinary else keys[::-1]
        v._requested_pending = queue.copy()
        receipt = {k:(v._path(k)/'status.json').read_bytes() for k in keys}
        output = io.StringIO()

        def sweep():
            if admission:
                with v.mutex.hold('test'), lock(v.root/'maintenance.lock'):
                    v.disk_storage.expire_locked()
                    return v.disk_storage.expiry_pending
            return v.retire()

        # Release the guard before joining on timeout, including on unmodified code.
        with ThreadPoolExecutor(max_workers=1) as worker, summary_guard(self.state) as root:
            self.assertEqual(root, self.h.cache.root)
            old = {p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
            with redirect_stdout(output):
                self.assertTrue(worker.submit(sweep).result(timeout=3))
            self.assertFalse(getattr(v,'retirement_progress',False))
            self.assertEqual(v._requested_pending,queue)
            self.assertEqual(v._retirement_offset,0)
            self.assertEqual(getattr(v,'_requested_streak',0),0)
            self.assertTrue(v.mutex.acquire(blocking=False))
            try:
                with lock(v.root/'maintenance.lock'):
                    for key in keys:
                        with lock(v._path(key)/'job.lock',shared=True):
                            self.assertEqual((v._path(key)/'status.json').read_bytes(),receipt[key])
            finally:
                v.mutex.release()
            self.assertEqual(old,{p:p.read_bytes() for p in root.rglob('*') if p.is_file()})
        if not admission and not ordinary:
            record=json.loads(output.getvalue().split('multirun_retirement ')[1])
            self.assertEqual(record['summary_busy'],1)
            self.assertEqual(record['remaining'],len(keys))
            self.assertNotIn('incomplete',record)

    def test_priority_group_rechecks_before_removal(self):
        keys=[self.case.add(str(i)) for i in range(6)]
        for i in range(6):self.h.publish(str(i))
        self.exercise(keys)
        self.verify.assert_called_once()
        self.v.retire()
        self.assertEqual(self.verify.call_count,2)
        self.assertFalse(any(self.v._path(k).exists() for k in keys))
        self.assertFalse(self.h.cache._entries())

    def test_small_batch_preserves_queue_and_checks_changed_authority(self):
        keys=[self.case.add(n) for n in ('a','b')]
        self.h.publish('a')
        self.h.publish('b')
        self.exercise(keys)
        self.case.f.denied.remove('job-a')
        self.v.retire()
        self.assertTrue(self.v._path(keys[0]).is_dir())
        self.assertFalse(self.v._path(keys[1]).exists())
        self.assertTrue(self.h.restore('a'))
        self.assertFalse(self.h.restore('b'))

    def test_partial_withdrawal_keeps_protected_baseline(self):
        self.h.retain()
        self.h.publish()
        self.h.publish('lost')
        self.case.add('baseline',denied=False)
        key=self.case.add('lost','baseline')
        self.exercise([key])
        self.v.retire()
        self.assertTrue(self.h.restore())
        self.assertTrue(self.h.cache.holds.load())
        self.assertFalse(self.h.restore('lost'))
        self.assertFalse(self.v._path(key).exists())

    def test_ordinary_cursor_retries(self):
        key=self.case.add('baseline')
        self.h.publish()
        self.exercise([key],ordinary=True)
        self.v.retire()
        self.assertFalse(self.v._path(key).exists())
        self.assertFalse(self.h.restore())

    def test_admission_expires_later(self):
        key=self.case.add('baseline')
        self.h.publish()
        self.exercise([key],admission=True)
        self.v.disk_storage.expiry_checked=0
        with self.v.mutex.hold('test'), lock(self.v.root/'maintenance.lock'):
            self.v.disk_storage.expire_locked()
        self.assertFalse(self.v._path(key).exists())

    def test_non_backup_cache_writer_also_defers(self):
        key=self.case.add('baseline')
        self.v._requested_pending=[key]
        with ThreadPoolExecutor(max_workers=1) as worker, self.h.cache._lock('.cache.lock'):
            self.assertTrue(worker.submit(self.v.retire).result(timeout=3))
            self.assertTrue(self.v._path(key).exists())
        self.v.retire()
        self.assertFalse(self.v._path(key).exists())

    def test_write_failure_is_not_a_busy_lock(self):
        key=self.case.add('baseline')
        self.h.publish()
        self.v._requested_pending=[key]
        # Exercise the locked path directly. The outer service separately
        # handles general filesystem errors.
        with patch.object(self.h.cache.holds,'save',side_effect=BlockingIOError('write')):
            with self.assertRaisesRegex(BlockingIOError,'write'):
                self.v._retire_locked()
        self.assertEqual(self.v._requested_pending,[key])
        self.assertTrue(self.v._path(key).exists())
        self.assertTrue(self.h.restore())

    def test_busy_after_one_source_does_not_unlink_pair(self):
        from .visualiser_summary_cache import SummaryPruneBusy
        self.h.retain()
        self.h.publish()
        self.h.publish('lost')
        self.case.add('baseline',denied=False)
        key=self.case.add('lost','baseline')
        self.v._requested_pending=[key]
        original=self.h.cache.prune
        def contend(**kwargs):
            if kwargs['configuration']=='lost':
                raise SummaryPruneBusy()
            return original(**kwargs)
        with patch.object(self.h.cache,'prune',side_effect=contend):
            self.assertTrue(self.v.retire())
        self.assertEqual(self.v._requested_pending,[key])
        self.assertTrue(self.v._path(key).is_dir())
        self.assertTrue(self.h.restore('lost'))
        self.v.retire()
        self.assertTrue(self.h.restore())
        self.assertFalse(self.v._path(key).exists())
