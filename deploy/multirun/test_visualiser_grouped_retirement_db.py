"""(C) Copyright 2026, by Ross Richardson
Exercise scoped summary cleanup against real review and deletion queries with a disposable database.
@author ross richardson
"""
import sys
from deploy._workflow import frontend_path
frontend=frontend_path()
sys.path.extend([str(frontend),str(frontend/'tests'),str(frontend/'tests/batch')])
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import test_visualiser
from deploy.multirun.visualiser_summary_cache import SummaryCache
from deploy.multirun.visualiser_backend import VisualiserBackend

from unittest import skipUnless
@skipUnless(test_visualiser.test_postgres.DSN,'Use disposable PostgreSQL')
class Retirement(TestCase):
    def test_reviewed_pair_and_chart(self):
        f=test_visualiser.VisualiserTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        v=f.visualiser
        keys=[]
        for baseline in (False,True):
            key=f.request(baseline)['id']
            v.tick()
            self.assertEqual(v.status(f.token,key)['state'],'ready')
            keys.append(key)
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        backend=f.backend
        c=backend.summary_cache=SummaryCache(Path(tmp.name)/'private')
        backend.supports_summary_retention=True
        for method in ('prune_summaries','prune_source_summaries','prune_deleted_sources'):
            setattr(backend,method,getattr(VisualiserBackend,method).__get__(backend))
        # No dependency plans are created by the synthetic calculator.
        v._refresh_summary_retention=lambda:None
        choice=v._record(keys[1])['selection']
        data=Path(tmp.name)/'seed'
        data.write_bytes(b'{}')
        data.chmod(0o600)
        for job in choice['jobs']:
            identity=dict(owner=choice['owner'],configuration=job['configuration'],seed='606',
                execution=dict(job=job['job'],attempt=job['attempt']))
            with c.entry(identity) as e:self.assertTrue(e.publish(data))
        self.assertEqual(len(c._entries()),2)
        for i,job in enumerate((f.first,f.second)):
            review=f.s.outputs.review(f.token,f.csrf,job.attempt_id)
            f.s.submit(f.token,f.csrf,'cleanup-regression-'+str(i),review['review'])
        self.assertEqual(set(v._requested_publications()),set(keys))
        with patch.object(c,'prune_deleted_sources',wraps=c.prune_deleted_sources) as prune:
            for _ in range(4):
                v.retire()
                if not any(v._path(k).exists() for k in keys):break
        self.assertFalse(any(v._path(k).exists() for k in keys))
        self.assertEqual(sum(len(call.args[0]) for call in prune.call_args_list),3)
        self.assertEqual(c._entries(),[])
