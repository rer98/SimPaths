"""(C) Copyright 2026, by Ross Richardson

Verify separated SingleRun rehearsal process ownership and credential isolation.
@author ross richardson
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

from deploy.acceptance._single_rpc import SingleRPCProcesses,public_environment,drain_process,completed_private_evidence
from deploy.acceptance import run_security_refresh as refresh
from deploy.acceptance.run_security_refresh import stages,exclusive_trials,require_browser_space
from deploy.acceptance import run_interactive_rpc_acceptance as interactive


class ProcessIsolation(unittest.TestCase):
    def test_resume_runs_all_browser_cases_against_one_image(self):
        commands,tag=stages(Path('/web'),Path('/core'),Path('/evidence'),Path('/scratch'),Path('/maven'),
                            'security-test',retained_tag='candidate:user-data')
        self.assertEqual([name for name,_,_ in commands],['interactive-browser'])
        self.assertIn(tag,commands[0][2])
        self.assertNotIn('--memory-trial',commands[0][2])

    def test_browser_preparation_requires_free_space_after_images_are_built(self):
        with patch('deploy.acceptance.run_security_refresh.shutil.disk_usage') as usage:
            usage.return_value=SimpleNamespace(free=7.99*1024**3)
            with self.assertRaisesRegex(RuntimeError,'before launch'):require_browser_space('/evidence/new')
            usage.side_effect=[SimpleNamespace(free=9*1024**3),SimpleNamespace(free=7*1024**3)]
            with self.assertRaises(RuntimeError):require_browser_space('/evidence/new')
            usage.side_effect=None;usage.return_value=SimpleNamespace(free=9*1024**3)
            require_browser_space('/evidence/new')

    def test_overlapping_benchmark_or_public_lock_cannot_start_acceptance(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            with exclusive_trials(root):
                with self.assertRaises(BlockingIOError):
                    with exclusive_trials(root):self.fail('Overlapping heavy work was admitted')
            (root/'.simpaths-research-sequence.lock').chmod(0o644)
            with self.assertRaises(ValueError):
                with exclusive_trials(root):self.fail('Public lock was accepted')

    def test_private_shutdown_requires_a_receipt_and_successful_process_drain(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'private.json'
            with self.assertRaises(FileNotFoundError):completed_private_evidence(path)
            for invalid in ({},{'closed':True},{'closed':True,'errors':['Failure']},{'closed':1,'errors':[]}):
                path.write_text(json.dumps(invalid))
                with self.assertRaises(RuntimeError):completed_private_evidence(path)
            path.write_text(json.dumps({'closed':True,'errors':[]}))
            self.assertTrue(completed_private_evidence(path)['closed'])
        process=Mock(returncode=1,poll=Mock(return_value=1))
        with self.assertRaises(RuntimeError):drain_process(process)
        process=Mock(returncode=0,poll=Mock(return_value=None))
        process.wait.side_effect=[subprocess.TimeoutExpired('fixture',90),0]
        with self.assertRaises(RuntimeError):drain_process(process)
        process.kill.assert_called_once()

    def test_refresh_uses_candidate_tags_private_browser_checks_and_no_promotion(self):
        commands,tag=stages(Path('/web'),Path('/core'),Path('/evidence'),Path('/scratch'),Path('/maven'),'security-test')
        self.assertEqual([name for name,_,_ in commands],
                         ['core-build','simpaths-build','interactive-user-data-image','interactive-browser'])
        self.assertEqual(commands[0][1], Path('/core'))
        self.assertEqual(commands[1][1], refresh.ROOT)
        for (_,_,command),goal in zip(commands,('install','package')):
            self.assertEqual(command,['mvn','-o','-Djava.awt.headless=true','-Dmaven.repo.local=/maven',goal])
        flattened=' '.join(part for _,_,command in commands for part in command)
        for flag in ('--promote','--prune-build-cache','training','quickstart'):
            self.assertNotIn(flag,flattened)
        self.assertEqual(tag,'simpaths-interactive:uk-user-data-security-test')
        self.assertIn(tag,commands[-1][2])

    def test_public_environment_excludes_database_signing_and_operator_credentials(self):
        environment=dict(PATH='/bin',LANG='en_GB',VM_POSTGRES_DSN='secret',JASMINE_BATCH_TEST_DSN='secret',
            SESSION_SECRET='secret',PGPASSWORD='secret',ADMIN_PASSWORD='secret',SMTP_PASSWORD='secret',
            DOCKER_HOST='secret',OPENAI_API_KEY='secret',GITHUB_TOKEN='secret',PYTHONPATH='/private')
        self.assertEqual(public_environment(environment),dict(PATH='/bin',LANG='en_GB'))

    def test_public_restart_reuses_private_process_and_only_nonsecret_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            args=SimpleNamespace(frontend=root,nginx=None)
            processes=SingleRPCProcesses(root,root,args)
            private=Mock(pid=123,poll=Mock(return_value=None))
            processes.executor=private
            processes.socket.touch()
            settings=dict(origin='https://localhost:15443',app_port=15001,secret='PRIVATE_CANARY',dsn='PRIVATE_DSN')
            with patch('deploy.acceptance._single_rpc.subprocess.Popen') as spawn:
                processes.start_app(settings,script=root/'fixture.py',workdir=root)
                self.assertEqual(spawn.call_count,1)
                public=json.loads((root/'public-fixture.json').read_text())
                self.assertEqual(set(public),{'origin','port','socket'})
                self.assertNotIn('PRIVATE',json.dumps(public))
                self.assertIs(processes.executor,private)
                self.assertNotIn('JASMINE_BATCH_TEST_DSN',spawn.call_args.kwargs['env'])
            for log in processes.logs:log.close()
            import shutil
            shutil.rmtree(processes.rpc_directory)

    def test_unknown_or_unclean_private_shutdown_cannot_be_reported_as_success(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            processes=SingleRPCProcesses(root,root,SimpleNamespace(frontend=root,nginx=None))
            process=Mock(returncode=0)
            processes.executor=process
            (root/'private-rpc.json').write_text(json.dumps(dict(closed=False,errors=[])))
            with self.assertRaises(RuntimeError):processes.stop_executor()
            import shutil
            shutil.rmtree(processes.rpc_directory)


class InteractiveAcceptanceCleanup(unittest.TestCase):
    def run_fixture(self, missing_receipt, memory=False, bad_case=False):
        """Passing browser results must not hide missing executor-shutdown proof."""
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);frontend=root/'source';output=root/'evidence'
            catalogue=frontend/'deploy/simpaths/models.json'
            catalogue.parent.mkdir(parents=True)
            catalogue.write_text(json.dumps({'models':[
                {'id':name,'name':name,'deployment':{'image':'old'}}
                for name in ('simpaths-uk-user-data',)]}))
            rpc=root/'rpc';rpc.mkdir(mode=0o700)
            client=Mock();client.images.get.return_value.id='sha256:candidate'
            client.containers.list.return_value=[];client.networks.list.return_value=[]
            database=Mock()
            processes=[Mock(returncode=0,poll=Mock(return_value=None)) for _ in range(2)]
            spawned=[]
            def copy(source,destination):destination.mkdir()
            def postgres(client,token,port,work):
                database.labels={'simpaths.acceptance':token}
                dsn=work/'.dsn';dsn.write_text('PRIVATE_DATABASE_CANARY')
                return database,dsn
            def spawn(command,**settings):
                spawned.append(settings)
                return processes[len(spawned)-1]
            def browser(command,log):
                destination=Path(command[command.index('--output')+1])
                case = command[command.index('--case')+1]
                self.assertEqual(case,destination.name)
                self.assertNotIn('--training-image',command)
                destination.mkdir()
                (destination/'report.json').write_text(json.dumps(dict(status='passed',case=case,
                    preparation_last_status={'state':'ready'},page_errors=[],
                    left_session=not (bad_case and case=='mixed'))))
                if not missing_receipt:
                    (output/'private-rpc.json').write_text('{"closed":true,"errors":[]}')
            with patch('docker.from_env',return_value=client),patch('httpx.get',return_value=Mock(status_code=200)), \
                 patch('deploy.acceptance.postgres_fixture.start_postgres',side_effect=postgres), \
                 patch.object(interactive,'free_port',return_value=15001), \
                 patch.object(interactive,'copy_frontend',side_effect=copy), \
                 patch.object(interactive.tempfile,'mkdtemp',return_value=str(rpc)), \
                 patch.object(interactive.subprocess,'Popen',side_effect=spawn), \
                 patch.object(interactive,'run_browser_stage',side_effect=browser):
                arguments=['--frontend',str(frontend),'--user-data-image','candidate-user-data','--output',str(output)]
                if memory:
                    arguments+=['--memory-trial','--preparation-heap-mib','4096']
                code=interactive.main(arguments)
            report=json.loads((output/'report.json').read_text())
            self.assertEqual(code,1 if missing_receipt or bad_case else 0)
            self.assertEqual(report['cleanup'],not missing_receipt)
            self.assertEqual(report['passed'],not (missing_receipt or bad_case))
            self.assertEqual(report['profile'],'user-data')
            expected=['user-data'] if memory else ['defaults'] if bad_case else ['defaults','mixed','user-data']
            self.assertEqual([item['name'] for item in report['checks']],expected)
            client.images.get.assert_called_once_with('candidate-user-data')
            self.assertNotIn('VM_POSTGRES_DSN_FILE',spawned[1]['env'])
            self.assertNotIn('SESSION_SECRET',spawned[1]['env'])
            self.assertTrue(spawned[0]['env']['SESSION_SECRET'])
            for process in processes:process.terminate.assert_called_once()
            database.remove.assert_called_once_with(force=True)

    def test_full_browser_acceptance_still_fails_if_private_cleanup_evidence_is_missing(self):
        self.run_fixture(True)

    def test_full_browser_acceptance_confirms_cleanup_and_keeps_credentials_private(self):
        self.run_fixture(False)

    def test_memory_comparison_runs_just_the_full_upload_case(self):
        self.run_fixture(False,memory=True)

    def test_missing_leave_evidence_stops_the_next_case(self):
        self.run_fixture(False,bad_case=True)


class InteractiveBrowserOwnership(unittest.TestCase):
    def test_success_waits_for_driver_and_nonzero_exit_is_never_accepted(self):
        command=['python','owned-browser.py']
        for code in (0,1):
            with self.subTest(code=code):
                process=Mock(pid=1234)
                process.wait.return_value=code
                log=Mock()
                with patch.object(interactive.subprocess,'Popen',return_value=process) as spawn:
                    if code:
                        with self.assertRaises(subprocess.CalledProcessError) as error:
                            interactive.run_browser_stage(command,log)
                        self.assertEqual(error.exception.returncode,1)
                    else:
                        interactive.run_browser_stage(command,log)
                spawn.assert_called_once_with(command,stdout=log,stderr=subprocess.STDOUT,
                                              start_new_session=True)
                process.wait.assert_called_once_with(timeout=12*60*60)
                process.send_signal.assert_not_called()

    def test_interrupt_waits_for_browser_cleanup_before_returning_to_service_owner(self):
        process=Mock(pid=1234,poll=Mock(return_value=None))
        process.wait.side_effect=[KeyboardInterrupt(),0]
        with patch.object(interactive.subprocess,'Popen',return_value=process), \
             patch.object(interactive.os,'killpg') as kill:
            with self.assertRaises(KeyboardInterrupt):
                interactive.run_browser_stage(['browser'],Mock())
        process.send_signal.assert_called_once_with(signal.SIGINT)
        self.assertEqual([call.kwargs['timeout'] for call in process.wait.call_args_list],
                         [12*60*60,150])
        kill.assert_not_called()

    def test_timeout_and_failed_graceful_cleanup_kill_only_owned_browser_group_and_reap(self):
        process=Mock(pid=1234,poll=Mock(return_value=None))
        process.wait.side_effect=[subprocess.TimeoutExpired('browser',12*60*60),
                                  subprocess.TimeoutExpired('browser',150),-signal.SIGKILL]
        with patch.object(interactive.subprocess,'Popen',return_value=process), \
             patch.object(interactive.os,'killpg') as kill:
            with self.assertRaisesRegex(RuntimeError,'graceful cleanup'):
                interactive.run_browser_stage(['browser'],Mock())
        process.send_signal.assert_called_once_with(signal.SIGINT)
        kill.assert_called_once_with(1234,signal.SIGKILL)
        self.assertEqual([call.kwargs['timeout'] for call in process.wait.call_args_list],
                         [12*60*60,150,10])

    def test_expired_trial_cannot_pass_even_if_interrupt_cleanup_succeeds(self):
        process=Mock(pid=1234,poll=Mock(return_value=None))
        process.wait.side_effect=[subprocess.TimeoutExpired('browser',12*60*60),0]
        with patch.object(interactive.subprocess,'Popen',return_value=process):
            with self.assertRaises(subprocess.TimeoutExpired):
                interactive.run_browser_stage(['browser'],Mock())
        process.send_signal.assert_called_once_with(signal.SIGINT)


class UserDataEvidence(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root=Path(work.name)
        self.client=Mock()
        self.client.images.get.return_value.id='sha256:original'
        self.tag='simpaths-interactive:uk-user-data-security-20261229-123456'
        self.image=dict(tag=self.tag,image_id='sha256:original',runtime_jar_sha256='jar',
                        input_hashes={'input/public.csv':'hash'})
        self.browser=dict(passed=True,cleanup=True,private_rpc=dict(closed=True,errors=[]),
                          memory_trial=False,profile='user-data',images={'test-user-data':'sha256:original'},
                          checks=[dict(name=name,passed=True) for name in ('defaults','mixed','user-data')])
        inventory=self.root/'source-inventory.json'
        inventory.write_text('{"model":"original"}')
        self.report=dict(format=refresh.FORMAT,passed=False,promoted=False,image=self.image,
                         source_inventory_sha256=refresh.checks.digest(inventory),runtime_jar_sha256='jar',
                         stages=[dict(name=name,passed=True) for name in
                                 ['core-build','simpaths-build','interactive-user-data-image']])

    def test_full_rehearsal_and_retry_verify_source_runtime_and_cleanup(self):
        import io
        jar = self.root/'singlerun.jar'
        jar.write_bytes(b'candidate')
        sources={'revision':'reviewed','files':{'app.py':'original'}}
        args=SimpleNamespace(output=self.root/'first',core=self.root/'core',frontend=self.root/'web',resume_from=None)
        completed=[]
        def launch(command, **kwargs):
            completed.append(command)
            if '--user-data-image' in command:
                self.assertEqual(command[command.index('--user-data-image')+1], self.image['image_id'])
                output=Path(command[command.index('--output')+1])
                output.mkdir()
                (output/'report.json').write_text(json.dumps(self.browser))
            return Mock(stdout=io.StringIO(''), wait=Mock(return_value=0))
        def run(output, previous=None):
            args.output=self.root/output
            args.resume_from=previous
            prior, snapshot = refresh.resume_record(previous) if previous else (None,None)
            plan, tag = stages(args.frontend,args.core,args.output,self.root/'work',self.root/'maven',
                               'security-20261229-123456',retained_tag=prior['image']['tag'] if prior else None)
            code=refresh.qualify(args,self.client,plan,tag,prior,snapshot)
            return code, json.loads((args.output/'report.json').read_text())
        with patch.object(refresh,'ROOT',self.root), patch.object(refresh,'require_browser_space'), \
             patch.object(refresh.checks,'source_inventory',return_value=sources), \
             patch.object(refresh.checks,'archive_hash',return_value=refresh.checks.digest(jar)), \
             patch.object(refresh.checks,'archive_content_hashes',return_value={'input/public.csv':'hash'}), \
             patch.object(refresh.subprocess,'Popen',side_effect=launch):
            self.browser['cleanup']=False
            code, first=run('first')
            self.assertEqual(code,1)
            self.assertFalse(first['passed'])
            self.assertEqual(len(completed),4)
            self.assertEqual(first['image']['tag'],self.tag)
            self.browser['cleanup']=True
            before=self.root/'first'
            code, next_report=run('retry',before)
            self.assertEqual(code,0)
            self.assertTrue(next_report['passed'])
            self.assertFalse(next_report['promoted'])
            self.assertEqual(len(completed),5)
            self.assertEqual(next_report['image'],first['image'])
            self.assertEqual(json.loads((before/'report.json').read_text()),first)
            sources['revision']='changed'
            self.assertEqual(run('drift',before)[0],1)
            sources['revision']='reviewed'
            jar.write_bytes(b'changed')
            self.assertEqual(run('changed-jar',before)[0],1)
            self.assertEqual(len(completed),5)

    def test_browser_evidence_must_cover_each_case_once_and_match_image_and_cleanup(self):
        refresh.verify_browser(self.browser,self.image)
        checks=self.browser['checks']
        for change in [dict(checks=checks[:-1]),dict(checks=checks+[checks[0]]),
                       dict(checks=[*checks[:2],dict(name='user-data',passed=False)]),
                       dict(memory_trial=True),dict(images={'test-user-data':'other'}),
                       dict(cleanup=False),dict(private_rpc=dict(closed=False,errors=[])),
                       dict(private_rpc=dict(closed=True,errors=['failed']))]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                refresh.verify_browser({**self.browser,**change},self.image)

    def test_resume_requires_completed_builds_and_intact_sources(self):
        path=self.root/'report.json'
        path.write_text(json.dumps(self.report))
        self.assertEqual(refresh.resume_record(self.root),(self.report,{'model':'original'}))
        for change in [dict(format='legacy'),dict(passed=True),dict(promoted=True),
                       dict(stages=self.report['stages'][:2]),dict(runtime_jar_sha256='changed'),
                       dict(source_inventory_sha256='changed'),dict(image={**self.image,'tag':'other'})]:
            path.write_text(json.dumps({**self.report,**change}))
            with self.subTest(change=change),self.assertRaises(ValueError):
                refresh.resume_record(self.root)

    def test_resume_refuses_changed_image_before_inspection(self):
        self.client.images.get.return_value.id='different'
        with self.assertRaises(ValueError):
            refresh.image_record(self.client,self.tag,'jar',self.image)
        self.client.containers.create.assert_not_called()

    def test_temporary_inspection_always_removed_and_changed_inputs_rejected(self):
        with patch.object(refresh.checks,'archive_hash',return_value='jar') as jar, \
             patch.object(refresh.checks,'archive_content_hashes',return_value=self.image['input_hashes']) as inputs:
            self.assertEqual(refresh.image_record(self.client,self.tag,'jar',self.image),self.image)
            for hashes in ({},{'input/public.csv':'changed'}):
                inputs.return_value=hashes
                with self.assertRaises(ValueError):
                    refresh.image_record(self.client,self.tag,'jar',self.image)
            jar.return_value='different'
            with self.assertRaises(ValueError):
                refresh.image_record(self.client,self.tag,'jar',self.image)
        self.assertEqual(self.client.containers.create.return_value.remove.call_count,4)


if __name__=='__main__':unittest.main()
