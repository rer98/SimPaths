"""(C) Copyright 2026, by Ross Richardson
Test private experiment selection and the funded MultiRun CPU handover with disposable state.
@author ross richardson
"""
from collections import Counter
from contextlib import contextmanager
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from deploy._workflow import frontend_path

sys.path.insert(0, str(frontend_path()/'tests/batch'))
import test_pending_chart_cpu as fixture
from . import runtime
from jasmine_web.batch.handover_cpu import ChartCPULoans
from jasmine_web.batch.policy import Conflict
from jasmine_web.batch.store import Queue


def options():
    return SimpleNamespace(adaptive_cpu=True, lend_idle_interactive_cpu=True,
                           visualiser_automatic=True, visualiser_hard_limits=True,
                           visualiser_handover=True)


class TrialFixture(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.file = self.root/'pending-chart-cpu'
        self.exp = uuid4()
        self.start_patch(patch.object(runtime, '_CHART_TRIAL_DIRECTORY', str(self.root)))
        self.file_uid = self.dir_uid = 0
        fstat = os.fstat

        def simulated_owner(fd):
            info = fstat(fd)
            # Leave all database, logging and library descriptors untouched.
            if not (os.path.samestat(info, self.root.stat()) or
                    (self.file.exists() and os.path.samestat(info, self.file.stat()))):
                return info
            return SimpleNamespace(st_uid=self.dir_uid if stat.S_ISDIR(info.st_mode) else self.file_uid,
                                   st_mode=info.st_mode, st_size=info.st_size, st_nlink=info.st_nlink)

        # Only the trust owner is simulated. Use real opens, permissions and links.
        self.start_patch(patch('os.fstat', side_effect=simulated_owner))

    def start_patch(self, p):
        result = p.start()
        self.addCleanup(p.stop)
        return result

    def issue(self, exp=None, issued=None):
        self.file.unlink(missing_ok=True)
        self.file.write_text(f'{exp or self.exp} {issued if issued is not None else time.monotonic_ns()}\n')
        self.file.chmod(0o440)


class PermitTests(TrialFixture):
    def test_absent_invalid_expired_future_and_replaced(self):
        self.assertIsNone(runtime._pending_chart_trial())
        now = time.monotonic_ns()
        for stamp in (now-7200*10**9, now+600*10**9, 0):
            self.issue(issued=stamp)
            self.assertIsNone(runtime._pending_chart_trial())
        for raw in ('bad', '00000000-0000-0000-0000-000000000000', 'x'*80,
                    '12345678-1234-4ABC-8123-123456789ABC', str(self.exp)+' 99'):
            self.issue(exp=raw)
            self.assertIsNone(runtime._pending_chart_trial())
        self.issue()
        self.assertEqual(runtime._pending_chart_trial().experiment, self.exp)
        self.file.unlink()
        self.assertIsNone(runtime._pending_chart_trial())

    def test_untrusted_file_directory_mode_or_owner(self):
        self.issue()
        self.file_uid = 123
        self.assertIsNone(runtime._pending_chart_trial())
        self.file_uid, self.dir_uid = 0, 123
        self.assertIsNone(runtime._pending_chart_trial())
        self.dir_uid = 0
        self.root.chmod(0o775)
        self.assertIsNone(runtime._pending_chart_trial())
        self.root.chmod(0o755)
        for mode in (0o644, 0o444, 0o660):
            self.file.chmod(mode)
            self.assertIsNone(runtime._pending_chart_trial())

    def test_symlinks_hardlinks_and_pipe_are_ignored(self):
        self.issue()
        other = self.root/'other'
        other.hardlink_to(self.file)
        self.assertIsNone(runtime._pending_chart_trial())
        self.file.unlink()
        self.file.symlink_to(other)
        self.assertIsNone(runtime._pending_chart_trial())
        self.file.unlink()
        os.mkfifo(self.file, 0o440)
        self.assertIsNone(runtime._pending_chart_trial())
        other.rename(self.file)
        link = self.root/'dir'
        link.symlink_to(self.root)
        with patch.object(runtime, '_CHART_TRIAL_DIRECTORY', str(link)):
            self.assertIsNone(runtime._pending_chart_trial())

    def test_only_the_funded_private_adaptive_executor_reads_the_permit(self):
        self.issue()
        args = options()
        enabled = dict(funded=True, private_service=True, local_codes=False)
        for key in (*vars(args), *enabled):
            q = Queue('fixture', 'fixture')
            settings = enabled.copy()
            if key in settings:
                settings[key] = not settings[key]
            with patch.dict(vars(args), {key: False} if key not in settings else {}):
                manager = runtime._chart_loans(q, 'fixture-', args, **settings)
            self.assertIsNone(q.pending_chart_loans)
            self.assertEqual(manager.lend, settings['funded'])
        q = Queue('fixture', 'fixture')
        manager = runtime._chart_loans(q, 'fixture-', args, **enabled)
        self.assertIs(q.pending_chart_policy()[0], manager)
        self.assertEqual(q.pending_chart_policy()[1].experiment, self.exp)

    def test_reject_unscoped_flags_duplicate_manager_or_unfunded_transfer(self):
        q = Queue('fixture', 'fixture')
        for lend, choice in ((True, True), (False, runtime._pending_chart_trial)):
            with self.assertRaises(ValueError):
                ChartCPULoans(q, 'fixture-', lend=lend, pending_trial=choice)
        ChartCPULoans(q, 'fixture-', lend=True, pending_trial=lambda: True)
        self.assertEqual(q.pending_chart_policy(), (None, None))
        with self.assertRaises(ValueError):
            ChartCPULoans(q, 'fixture-', lend=True, pending_trial=runtime._pending_chart_trial)


@unittest.skipUnless(fixture.test_postgres.DSN, 'Requires isolated PostgreSQL')
class TrialQueueTests(TrialFixture):
    def setUp(self):
        super().setUp()
        f = self.f = fixture.PendingCPU()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.exp, self.q = f.exp, f.q
        self.manager = runtime._chart_loans(self.q, f.prefix, options(), funded=True,
                                             private_service=True, local_codes=False)

    def test_activation_and_release_across_plan_and_claim(self):
        before = self.f.rows()
        self.assertIsNone(self.q.claim('disabled'))
        self.issue(exp=uuid4())
        reasons = Counter()
        self.assertIsNone(self.q.claim('unrelated', decisions=reasons))
        self.assertEqual(reasons['pending_chart_checked'], 0)
        self.issue()
        self.assertEqual([n for _, n in self.q.plan_cpu(self.f.running)], [1000, 1000])
        self.file.unlink()
        self.assertIsNone(self.q.claim('disabled-again'))
        self.assertEqual(self.f.rows(), before)
        self.issue()
        lease = self.q.claim('trial', decisions=reasons)
        self.assertEqual(lease.configuration_id, 'config-8')
        self.assertEqual(reasons['pending_chart_committed'], 1)
        self.assertEqual(reasons['pending_chart_checked'], 1)
        self.file.unlink()
        self.assertTrue(self.manager.reconsider())
        self.assertEqual(self.q.claim_processing_handover(self.f.key, self.exp), self.f.base)

    def test_an_unrelated_permit_cannot_restore_a_parked_chart(self):
        self.issue()
        self.assertIsNotNone(self.q.claim('trial'))
        self.issue(exp=uuid4())
        self.q.release_processing(self.f.ids[0])
        # A fourth 5000 MiB model needs more than the fixture's remaining 4040 MiB.
        self.f.sql("UPDATE pools SET memory_mib=45568")
        self.assertIsNotNone(self.q.claim('ordinary'))
        self.assertEqual(self.f.rows()[-1]['cpu_millis'], 0)
        self.assertTrue(self.manager.reconsider())

    def test_expiry_after_selection_returns_to_ordinary_admission(self):
        self.issue()
        before = self.f.rows()
        original = self.manager.park
        def late(*args):
            with patch('time.monotonic_ns', return_value=time.monotonic_ns()+7300*10**9):
                return original(*args)
        with patch.object(self.manager, 'park', late):
            self.assertIsNone(self.q.claim('expired'))
        self.assertEqual(self.f.rows(), before)

    def test_expiry_while_waiting_for_lock(self):
        before = self.f.rows()
        self.issue()
        original = self.q._transaction
        @contextmanager
        def late():
            with original() as tx, patch('time.monotonic_ns',return_value=time.monotonic_ns()+7300*10**9):
                yield tx
        with patch.object(self.q, '_transaction', late):
            self.assertIsNone(self.q.claim('expired'))
        self.assertEqual(self.f.rows(), before)

    def test_tentative_transfer_is_separate_from_a_committed_claim(self):
        self.issue()
        before = self.f.rows()
        reasons = Counter()
        original = self.q._transaction
        @contextmanager
        def aborted():
            with original() as tx:
                yield tx
                raise Conflict('fixture abort')
        with patch.object(self.q, '_transaction', aborted), self.assertRaisesRegex(Conflict, 'fixture abort'):
            self.q.claim('aborted', decisions=reasons)
        self.assertEqual(reasons['pending_chart_cpu'], 1)
        self.assertEqual(reasons['pending_chart_committed'], 0)
        self.assertEqual(self.f.rows(), before)

    def test_single_run_recall_vetoes_a_matched_trial(self):
        self.issue()
        before = self.f.rows()
        self.f.sql("UPDATE pools SET interactive_cpu_recall_until=clock_timestamp()+interval '1 minute'")
        self.assertIsNone(self.q.claim('recalling'))
        self.f.sql("UPDATE pools SET interactive_cpu_recall_until=NULL")
        self.f.sql("""INSERT INTO interactive_reservations
            (pool_id,vm_schema,session_id,deployment_id,cpu_millis,memory_mib,storage_mib)
            VALUES ('test','fictional','ready','00000000-0000-4000-8000-000000000001',1000,512,16)""")
        self.assertIsNone(self.q.claim('reserved'))
        self.assertEqual(self.f.rows(), before)
