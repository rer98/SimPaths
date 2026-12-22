"""(C) Copyright 2026, by Ross Richardson

Exercise the release launcher with fictional services, a busy Visualiser
and the real admission controls on a disposable test database.
@author ross richardson
"""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from subprocess import CompletedProcess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from deploy import follow_multirun_update as follow

CANDIDATE = 'a' * 64
PACKAGE = '/opt/simpaths-online/application-updates/' + CANDIDATE
REFERENCE = '00000000-0000-4000-8000-000000000001'
STAGED = dict(candidate=CANDIDATE, package=PACKAGE, mode='drain')
BUSY = dict(paused=False, active=False, waiting={'chart_processors': 2}, row=None, pending=False, due=5000)
COMPLETE = dict(reference=REFERENCE, state='complete', finished_at='2026-12-22T15:00:00+00:00',
                verification='b' * 64, started_at='2026-12-22T14:59:00+00:00')
DRAIN = dict(BUSY, paused=True, active=True, row=dict(reference=REFERENCE, state='draining', started_at=None))


class LauncherTests(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.upload = Path(stack.enter_context(TemporaryDirectory()))
        self.receipt = self.upload / 'verified.json'
        self.output = stack.enter_context(redirect_stdout(StringIO()))
        self.snapshot = stack.enter_context(patch.object(follow, 'snapshot'))
        self.sleep = stack.enter_context(patch.object(follow.time, 'sleep'))
        self.clock = stack.enter_context(patch.object(follow.time, 'time', return_value=120))
        self.run = stack.enter_context(patch.object(follow.subprocess, 'run', side_effect=self.command))
        self.read = stack.enter_context(patch.object(follow.subprocess, 'check_output', return_value='inactive'))
        self.actions = []

    def command(self, args, **kwargs):
        if args[0] == 'systemctl' or args == ['sudo', '-v']:
            return CompletedProcess(args, 0, stdout='active')
        self.assertEqual(args[:2 + len(follow.CLI)], ['sudo', '--', *follow.CLI])
        action = args[2 + len(follow.CLI)]
        self.assertIn(action, ('stage', 'start'))
        self.actions.append(action)
        self.assertEqual(args[-2:], ['--candidate', CANDIDATE])
        return CompletedProcess(args, 0, stdout=json.dumps(STAGED if action == 'stage' else DRAIN))

    def launch(self, mode='start'):
        follow.main([mode, CANDIDATE, str(self.upload), *follow.CLI])

    def test_busy_pool_stages_and_requests_drain_before_any_sleep(self):
        self.snapshot.side_effect = [BUSY, BUSY, DRAIN, dict(BUSY, row=COMPLETE)]
        self.launch()
        self.assertEqual(self.actions, ['stage', 'start'])
        self.sleep.assert_called_once_with(30)  # Only after the admission pause.
        self.assertIn('admissions paused', self.output.getvalue())
        self.assertEqual(json.loads(self.receipt.read_text())['candidate'], CANDIDATE)

    def test_model_upload_cleanup_and_pending_handover_are_coordinator_decisions(self):
        state = dict(BUSY, waiting=dict(models=3, pending_handovers=4, receiving_uploads=1, deleting_artifacts=2))
        self.snapshot.side_effect = [state, state, dict(BUSY, row=COMPLETE)]
        self.launch()
        self.assertEqual(self.actions, ['stage', 'start'])
        self.sleep.assert_not_called()

    def test_backup_checked_before_staging_and_again_before_start(self):
        self.snapshot.side_effect = [dict(BUSY, pending=True), BUSY, dict(BUSY, due=240), BUSY,
                                     dict(BUSY, row=COMPLETE)]
        self.sleep.side_effect = lambda delay: self.assertEqual(len(self.actions), self.sleep.call_count - 1)
        self.launch()
        self.assertEqual(self.sleep.call_count, 2)
        self.assertEqual(self.actions, ['stage', 'start'])

    def test_backup_service_and_timer_gap_are_respected(self):
        self.read.side_effect = ['active', 'inactive', 'inactive', 'inactive']
        self.clock.return_value = 40
        self.sleep.side_effect = lambda seconds: setattr(self.clock, 'return_value', 120 if seconds != 60 else 40)
        self.snapshot.side_effect = [BUSY] * 4 + [dict(BUSY, row=COMPLETE)]
        self.launch()
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [60, 56])
        self.assertEqual(self.actions, ['stage', 'start'])

    def test_competing_pause_after_staging_prevents_start(self):
        self.snapshot.side_effect = [BUSY, dict(BUSY, paused=True)]
        with self.assertRaises(SystemExit):
            self.launch()
        self.assertEqual(self.actions, ['stage'])
        self.assertFalse(self.receipt.exists())

    def test_non_drain_or_changed_package_cannot_start(self):
        for result in (dict(STAGED, mode='live'), dict(STAGED, candidate='c'*64), dict(STAGED, package='/tmp')):
            self.actions.clear()
            self.snapshot.return_value = BUSY
            self.run.side_effect = None
            self.run.return_value = CompletedProcess([], 0, stdout=json.dumps(result))
            self.run.reset_mock()
            with self.assertRaises(SystemExit):
                self.launch()
            self.assertFalse(any('start' in c.args[0] for c in self.run.call_args_list))

    def test_failed_start_acknowledgement_follows_the_recorded_candidate_once(self):
        def lost_reply(args, **kwargs):
            result = self.command(args, **kwargs)
            if 'start' in args:
                return CompletedProcess(args, 1, stderr='lost response')
            return result

        self.run.side_effect = lost_reply
        self.snapshot.side_effect = [BUSY, BUSY, DRAIN, dict(BUSY, row=COMPLETE)]
        self.launch()
        self.assertEqual(self.actions, ['stage', 'start'])
        self.assertTrue(self.receipt.exists())

    def test_lock_retry_rechecks_backup_and_never_replays_installation(self):
        def locked(args, **kwargs):
            result = self.command(args, **kwargs)
            if 'stage' in args:
                return CompletedProcess(args, 1, stderr='Application-update operation failed: BlockingIOError. '
                                        'Inspect private update status and its journal before retrying.')
            return result

        self.run.side_effect = locked
        self.snapshot.side_effect = [BUSY, BUSY, dict(BUSY, pending=True), DRAIN, dict(BUSY, row=COMPLETE)]
        self.launch()
        self.assertEqual(self.actions, ['stage'])
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [30, 60])

    def test_unrelated_operator_command_is_rejected_before_sudo(self):
        with self.assertRaises(SystemExit):
            follow.main(['start', CANDIDATE, str(self.upload), 'another-command'])
        self.run.assert_not_called()

    def test_reconnect_follows_drain_without_repeating_stage_or_start(self):
        self.snapshot.side_effect = [DRAIN, DRAIN, dict(BUSY, row=COMPLETE)]
        self.launch()
        self.assertEqual(self.actions, [])
        self.assertTrue(self.receipt.exists())

    def test_unknown_failed_changed_or_unverified_update_never_generates_receipt(self):
        for row in (None, dict(COMPLETE, state='failed', reason='launch_failed'),
                    dict(COMPLETE, reference='00000000-0000-4000-8000-000000000002'),
                    dict(COMPLETE, verification=None), dict(COMPLETE, state='cancelled')):
            self.snapshot.side_effect = [DRAIN, dict(BUSY, row=row)]
            with self.assertRaises(SystemExit):
                self.launch('existing')
            self.assertFalse(self.receipt.exists())
            self.assertEqual(self.actions, [])

    def test_prepare_freezes_a_standalone_script_without_replacing_existing_evidence(self):
        follow.main(['prepare', str(self.upload)])
        source = (self.upload / 'follow.py').read_bytes()
        self.assertEqual(source, Path(follow.__file__).read_bytes())
        compile(source, 'follow.py', 'exec')
        compile(follow.LOOKUP, 'lookup', 'exec')
        with self.assertRaises(FileExistsError):
            follow.main(['prepare', str(self.upload)])
        self.run.assert_not_called()


@skipUnless(os.environ.get('JASMINE_BATCH_TEST_DSN'), 'Requires disposable PostgreSQL')
class BusyPoolTests(TestCase):
    def test_real_queue_drains_two_charts_before_install_with_queued_work_remaining(self):
        from deploy._workflow import frontend_path
        from deploy.multirun import application_update, backup_schedule
        with patch.object(sys, 'path', [str(frontend_path()), str(frontend_path()/'tests/batch'), *sys.path]):
            import test_postgres
            from jasmine_web.batch import update_admission
            from jasmine_web.batch.policy import Resources
        fixture = test_postgres.PostgresQueueTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        q = fixture.q
        resources = Resources(1000, 1024, 1024)
        for processor in ('first', 'second'):
            self.assertTrue(q.reserve_processing(processor, resources))
        queued = fixture.submit()
        before = fixture.job('alice', queued)
        events = []

        def lookup(candidate, mode):
            # Execute the same read-only query used on the server, with a fictional schedule.
            cfg = dict(backup=dict(directory='/fixture', interval_hours=24), _digest='test')
            backup = dict(incident=None, current=None, last_success=dict(config='test',
                          finished_at='2026-12-21T19:25:00+00:00'))
            with ExitStack() as stack:
                stack.enter_context(patch.object(application_update, 'configured_queue', return_value=(None, q)))
                stack.enter_context(patch.object(backup_schedule, 'load_config', return_value=cfg))
                stack.enter_context(patch.object(backup_schedule, 'load_status', return_value=backup))
                stack.enter_context(patch.object(backup_schedule, 'existing_directory'))
                stack.enter_context(patch.object(sys, 'path', list(sys.path)))
                stack.enter_context(patch.object(sys, 'argv', ['-c', candidate, mode]))
                out = stack.enter_context(redirect_stdout(StringIO()))
                exec(follow.LOOKUP, {})
                return json.loads(out.getvalue())

        def fenced():
            self.assertTrue(lookup(CANDIDATE, 'existing')['paused'])
            self.assertFalse(q.reserve_processing('next', resources))
            self.assertIsNone(q.claim('new-worker'))
            self.assertEqual(fixture.job('alice', queued), before)

        def finish_chart(seconds):
            fenced()
            name = ('first', 'second')[len(events)]
            q.release_processing(name)
            events.append(name)

        def install():
            fenced()
            self.assertEqual(events, ['first', 'second'])
            events.append('installed')

        def verify():
            fenced()
            events.append('verified')
            return 'b'*64

        def command(args, **kwargs):
            if 'stage' in args:
                return CompletedProcess(args, 0, stdout=json.dumps(STAGED))
            self.assertIn('start', args)
            self.assertEqual(update_admission.status(q)['waiting']['chart_processors'], 2)
            ref = update_admission.request(q, CANDIDATE, mode='drain')['reference']
            application_update.coordinate(q, ref, CANDIDATE, install=install, verify=verify, sleep=finish_chart)
            return CompletedProcess(args, 0, stdout='started')

        self.assertEqual(lookup(CANDIDATE, 'start')['waiting'], {'chart_processors': 2})
        with patch.object(follow, 'snapshot', side_effect=lookup), patch.object(follow, 'backup_clear', return_value=True), \
                patch.object(follow.time, 'time', return_value=120), patch.object(follow.subprocess, 'run', side_effect=command):
            follow.request(CANDIDATE, Path('/fictional'), PACKAGE)
        self.assertEqual(events, ['first', 'second', 'installed', 'verified'])
        self.assertEqual(lookup(CANDIDATE, 'existing')['row']['state'], 'complete')
        self.assertTrue(q.reserve_processing('next', resources))
        q.release_processing('next')
        self.assertIsNotNone(q.claim('new-worker'))
