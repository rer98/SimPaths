"""(C) Copyright 2026, by Ross Richardson
Exercise grouped retirement, source scoping, budget checks and restart after interruption.
@author ross richardson
"""
import sys
from deploy._workflow import frontend_path
frontend=frontend_path()
sys.path.extend([str(frontend),str(frontend/'tests'),str(frontend/'tests/batch')])
from unittest import TestCase
from unittest.mock import patch
import test_batch_visualiser_storage as fixture
from jasmine_web.batch.local_executor import atomic_json
from jasmine_web.batch.downloads import lock
from jasmine_web.batch import visualiser
from jasmine_web.batch.visualiser_storage import STATUS
from deploy.multirun import test_visualiser_summary_holds as seeds
from deploy.multirun.visualiser_backend import VisualiserBackend

class Cleanup(TestCase):
    def setUp(self):
        f=self.f=fixture.StorageTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        v=self.v=f.v
        self.h=seeds.SummaryHoldTests()
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        b=f.backend
        from .visualiser_summary_cache import SummaryPruneBusy
        b.prune_busy_errors=(SummaryPruneBusy,)
        b.summary_cache=self.h.cache
        for method in ('prune_source_summaries','prune_deleted_sources'):
            setattr(b,method,getattr(VisualiserBackend,method).__get__(b))
        b.supports_summary_retention=True
        v._refresh_summary_retention=lambda:None

    def add(self,name,baseline=None,*,denied=True):
        job='job-'+name
        k,r=self.f.ready(job,size=1)
        sel=r['selection']
        sel['jobs'][0].update(attempt='attempt-1',configuration=name)
        if baseline:
            sel.update(baseline='job-'+baseline)
            sel['jobs'].insert(0,dict(configuration=baseline,job=sel['baseline'],attempt='attempt-1'))
        atomic_json(self.v._path(k)/'status.json',r)
        if denied:self.f.denied.add(job)
        return k

    def test_exact_owner_attempt_and_job(self):
        c=self.h.cache
        self.h.publish()
        self.h.publish(owner='bob')
        with c.entry(self.h.identity(attempt='attempt-2')) as e:
            self.assertTrue(e.publish(self.h.source))
            other=e.key
        target=('alice','baseline','job-baseline','attempt-1')
        c.prune_deleted_sources([('alice','baseline','different','attempt-1')])
        self.assertEqual(len(c._entries()),3)
        c.prune_deleted_sources([target,target])
        self.assertFalse(self.h.restore())
        self.assertTrue(self.h.restore(owner='bob'))
        self.assertTrue((c.root/other).exists())
        self.assertEqual(len(c._entries()),2)

    def test_invalid_scope_leaves_all_data(self):
        self.h.publish()
        with self.assertRaises(ValueError):
            self.h.cache.prune_deleted_sources([('alice','baseline','job-baseline','attempt-1'),
                                                 ('alice','other','job-other',None)])
        self.assertTrue(self.h.restore())

    def test_reader_protection_and_one_scan_for_peers(self):
        names=['baseline','a','b']
        keys=[self.add(n) for n in names]
        for name in names:self.h.publish(name)
        v=self.v
        v._requested_pending=keys[::-1]
        c=self.h.cache
        with lock(v._path(keys[1])/'job.lock',shared=True),patch.object(c,'_entries',wraps=c._entries) as scans:
            v.retire()
            self.assertEqual(scans.call_count,1)
        self.assertEqual([v._path(k).exists() for k in keys],[False,True,False])
        self.assertTrue(self.h.restore('a'))
        v.retire()
        self.assertFalse(v._path(keys[1]).exists())
        self.assertFalse(self.h.restore('a'))

    def test_held_live_baseline_with_deleted_alternative_and_stale_hint(self):
        self.h.retain()
        self.h.publish()
        live=self.add('baseline',denied=False)
        pair=self.add('lost','baseline')
        self.v._requested_pending=[live,pair]
        self.v.retire()
        self.assertTrue(self.h.restore())
        self.assertTrue(self.h.cache.holds.load())
        self.assertTrue(self.v._path(live).exists())
        self.assertFalse(self.v._path(pair).exists())

    def test_retry_after_summary_failure_never_drops_publications_first(self):
        keys=[self.add(n) for n in ('a','b')]
        self.v._requested_pending=keys.copy()
        for name in ('a','b'):self.h.publish(name)
        with patch.object(self.h.cache.holds,'save',side_effect=OSError('fixture')):
            with self.assertRaises(OSError):self.v.retire()
        for k in keys:
            with lock(self.v._path(k)/'job.lock'):self.assertTrue(self.v._path(k).exists())
        self.v.retire()
        self.assertFalse(any(self.v._path(k).exists() for k in keys))

    def test_failure_after_summary_removal_resumes(self):
        self.h.publish()
        key=self.add('baseline')
        self.v._requested_pending=[key]
        with patch.object(self.v,'_remove_record',side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):self.v.retire()
        self.assertFalse(self.h.restore())
        self.assertTrue(self.v._path(key).exists())
        self.v.retire()
        self.assertFalse(self.v._path(key).exists())

    def test_budget_and_shutdown_bound_work(self):
        v=self.v
        keys=[self.add(str(i)) for i in range(5)]
        v._requested_pending=keys[::-1]
        with patch.object(visualiser,'RETIRE_BATCH_SECONDS',0):
            v.retire()
        self.assertEqual(len(v._requested_pending),4)
        v.stop.set()
        self.assertFalse(v.retire())
        self.assertEqual(len(v._requested_pending),4)

    def test_concurrent_attempt_cannot_lock_a_batched_publication(self):
        v=self.v
        keys=[self.add('baseline'),self.add('alt','baseline')]
        self.h.publish()
        self.h.publish('alt')
        v._requested_pending=keys.copy()
        original=self.h.cache.prune_deleted_sources
        def during(sources, *, blocking):
            self.assertFalse(blocking)
            self.assertEqual(len(sources),3)
            for k in keys:
                with self.assertRaises(BlockingIOError):
                    with lock(v._path(k)/'job.lock',shared=True):pass
            original(sources,blocking=blocking)
        with patch.object(self.h.cache,'prune_deleted_sources',side_effect=during) as called:
            v.retire()
            called.assert_called_once()
        self.assertEqual(self.h.cache._entries(),[])

    def test_pressure_shortcut_requires_only_owner_waits_and_no_physical_pressure(self):
        v=self.v
        k=self.add('baseline')
        s=v.disk_storage
        v._requested_pending=[k]
        req=s._request(key=k,reason='owner_publication_bytes')
        for extra,pressure,expected in [([],False,0),([],True,1),([s._request(5)],False,2)]:
            atomic_json(v.root/STATUS,dict(blocked_requests=[req]+extra))
            with patch.object(s,'_eviction_needed',return_value=pressure),patch.object(s,'_request_needed',return_value=False) as valid:
                self.assertFalse(s.evict_pressure())
                self.assertEqual(valid.call_count,expected)
