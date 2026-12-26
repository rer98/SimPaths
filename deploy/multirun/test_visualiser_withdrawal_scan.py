"""(C) Copyright 2026, by Ross Richardson
Exercise private receipt reuse, current holds, fallback and interrupted withdrawal.
@author ross richardson
"""
import os
from unittest import TestCase
from unittest.mock import patch

from . import test_visualiser_summary_holds as fixtures
from . import visualiser_summary_cache as cache_module


def target(name):
    return ('alice', name, 'job-'+name, 'attempt-1')


class WithdrawalScanTests(TestCase):
    def setUp(self):
        self.f = fixtures.SummaryHoldTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.c = self.f.cache
        self.key = self.f.publish()
        self.path = self.c.root/self.key

    def scan(self, name='other'):
        return self.c.prune_deleted_sources([target(name)])

    def test_only_unrelated_receipts_can_be_reused(self):
        self.f.publish('other')
        self.f.publish(owner='bob')
        self.assertEqual(self.scan('missing')['summary_reads'], 3)
        r = self.scan()
        self.assertEqual((r['summary_reads'],r['summary_reuses'],r['summary_removed']), (1,2,1))
        self.assertEqual(self.scan()['summary_reuses'], 2)
        self.assertTrue(self.f.restore())
        self.assertTrue(self.f.restore(owner='bob'))
        self.assertFalse(self.f.restore('other'))

    def test_new_publication_and_reinstated_holds_are_visible(self):
        self.scan()
        self.f.retain()
        self.scan('baseline')
        self.assertFalse(self.c.holds.load())
        self.f.retain()
        self.f.publish()
        self.assertTrue(self.c.holds.load())
        self.assertEqual(self.scan('baseline')['summary_removed'], 1)
        self.assertFalse(self.c.holds.load())
        self.assertFalse(self.f.restore())

    def test_identical_size_replacement_cannot_hide_an_invalid_receipt(self):
        self.scan()
        p = self.path/'receipt.json'
        stamp = p.stat().st_mtime_ns
        replacement = self.path/'replacement'
        replacement.write_bytes(p.read_bytes().replace(b'alice',b'carol'))
        replacement.chmod(0o600)
        os.utime(replacement,ns=(stamp,stamp))
        os.replace(replacement,p)
        self.assertEqual(self.scan()['summary_reuses'],0)
        self.assertFalse(self.path.exists())

    def test_payload_size_and_links_are_revalidated(self):
        self.scan()
        (self.path/'metrics.json').write_bytes(b'bad')
        self.assertEqual(self.scan()['summary_reuses'],0)
        self.assertFalse(self.path.exists())
        self.f.publish()
        self.scan()
        data = self.path/'metrics.json'
        data.unlink()
        data.symlink_to(self.f.source)
        self.assertEqual(self.scan()['summary_reuses'],0)
        self.assertFalse(self.path.exists())
        self.assertTrue(self.f.source.exists())

    def test_expiry_is_not_renewed_by_hits(self):
        with patch.object(cache_module.time,'monotonic',return_value=10):
            self.scan()
        with patch.object(cache_module.time,'monotonic',return_value=69):
            self.assertEqual(self.scan()['summary_reuses'],1)
        with patch.object(cache_module.time,'monotonic',return_value=70):
            self.assertEqual(self.scan()['summary_reads'],1)

    def test_bound_and_cold_restart(self):
        self.f.publish('next')
        with patch.object(cache_module,'MAX_HINTS',1):
            self.scan()
            self.assertEqual(self.scan()['summary_reuses'],1)
            self.assertEqual(len(self.c._withdrawal_hints),1)
        other = cache_module.SummaryCache(self.c.root,maximum_bytes=self.c.maximum_bytes,
            maximum_entries=self.c.maximum_entries,entry_bytes=self.c.entry_bytes)
        self.assertEqual(other.prune_deleted_sources([target('missing')])['summary_reuses'],0)
        self.assertEqual(self.c._entries(read_only=True),other._entries(read_only=True))

    def test_pressure_uses_a_full_validation_and_retains_live_seed(self):
        self.f.publish('other')
        self.f.retain()
        self.scan('missing')
        self.c.maximum_entries = 2
        with patch.object(self.c,'_receipt',wraps=self.c._receipt) as read:
            self.assertEqual(self.scan('missing')['summary_reuses'],2)
            self.assertEqual(read.call_count,2)
        self.assertTrue(self.f.restore())
        self.assertFalse(self.f.restore('other'))

    def test_failed_prune_discards_all_hints(self):
        self.f.publish('next')
        self.scan()
        with patch.object(self.c,'_remove',side_effect=OSError('fixture')), self.assertRaises(OSError):
            self.scan('next')
        self.assertFalse(self.c._withdrawal_hints)
        self.assertEqual(self.scan('next')['summary_reads'],2)
        self.assertTrue(self.f.restore())

    def test_changed_entry_limit_requires_fresh_validation(self):
        self.scan()
        self.c.entry_bytes=128
        self.assertEqual(self.scan()['summary_reuses'],0)
        self.assertFalse(self.path.exists())

    def test_compressed_receipt_and_unrelated_hold(self):
        self.c.compression = True
        self.f.publish('other')
        self.f.retain()
        self.scan('missing')
        self.assertEqual(self.scan('missing')['summary_reuses'],2)
        self.assertEqual(self.scan()['summary_removed'],1)
        self.assertTrue(self.f.restore())
        self.assertTrue(self.c.holds.load())

    def test_time_fields_are_numeric_and_include_wait(self):
        with patch.object(cache_module.time,'perf_counter_ns',side_effect=[1000,5000,6000,9000,10000,13000]):
            d = self.scan()
        self.assertEqual([d['summary_'+name+'_us'] for name in ('lock','scan','holds','remove','budget')],[4,1,3,1,3])
        self.assertTrue(all(type(n) is int and n>=0 for n in d.values()))
