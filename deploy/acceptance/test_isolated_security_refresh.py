"""(C) Copyright 2026, by Ross Richardson

Verify isolated candidate clones, protected artifacts and owned-process cleanup.
Tiny local Git fixtures require no Docker, network or scientific simulation.
@author ross richardson
"""
from pathlib import Path
import json
import io
from contextlib import redirect_stdout
import errno
import signal
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from deploy.acceptance import run_isolated_security_refresh as candidate
from deploy.acceptance import isolated_refresh_storage as storage


class IsolatedSecurityRefreshTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)

    def repository(self,name):
        root=self.root/name;root.mkdir()
        def git(*args):
            return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.DEVNULL,text=True).strip()
        git('init','-q')
        for file in ('pom.xml','input/DatabaseCountryYear.xlsx','input/UKMOD/UKMODpolicySchedule.xlsx'):
            path=root/file;path.parent.mkdir(parents=True, exist_ok=True);path.write_text('committed fixture\n')
        git('add','.')
        git('-c','user.name=Fictional test','-c','user.email=test@example.org','commit','-qm','fixture')
        return root

    def test_real_clones_use_selected_committed_files_and_leave_originals_unchanged(self):
        repositories={name:self.repository(name) for name in ('core','model','frontend')}
        workbook=repositories['model']/'input/DatabaseCountryYear.xlsx';workbook.write_text('local uncommitted workbook\n')
        selected=candidate.selected_sources(repositories)
        before={name:candidate.git(path,'status','--porcelain') for name,path in repositories.items()}
        with (self.root/'clone.log').open('w') as log:
            clones=candidate.clone_sources(selected,self.root/'clones',log)
        for name,path in clones.items():
            self.assertEqual(candidate.git(path,'rev-parse','HEAD'),selected[name]['commit'])
            self.assertEqual(candidate.git(path,'status','--porcelain'),'')
            self.assertEqual(candidate.git(repositories[name],'status','--porcelain'),before[name])
        self.assertEqual((clones['model']/'input/DatabaseCountryYear.xlsx').read_text(),'committed fixture\n')
        self.assertEqual(workbook.read_text(),'local uncommitted workbook\n')
        (clones['model']/'singlerun.jar').write_text('new candidate only')
        self.assertFalse((repositories['model']/'singlerun.jar').exists())

    def test_tracked_runtime_source_changes_require_a_commit(self):
        root=self.repository('model')
        (root/'pom.xml').write_text('uncommitted runtime dependency')
        with self.assertRaisesRegex(ValueError,'Commit tracked source'):
            candidate.selected_sources(dict(model=root))

    def test_protected_workbooks_jars_and_catalogue_detect_changes(self):
        repositories=dict(model=self.root/'model',frontend=self.root/'frontend')
        for root,names in [(repositories['model'],('singlerun.jar','multirun.jar','input/DatabaseCountryYear.xlsx','input/UKMOD/UKMODpolicySchedule.xlsx')),
                           (repositories['frontend'],('deploy/simpaths/models.json',))]:
            for name in names:
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('original fixture')
        receipt=candidate.protected_files(repositories)
        candidate.verify_protected(receipt)
        (repositories['model']/'multirun.jar').write_text('changed')
        with self.assertRaises(RuntimeError):candidate.verify_protected(receipt)

    def test_acceptance_is_a_sibling_so_the_heavy_work_lock_is_shared(self):
        clones={name:self.root/name for name in ('core','model','frontend')}
        output=self.root/'candidate'
        command,acceptance=candidate.acceptance_command('/candidate/venv/bin/python',clones,output,self.root/'maven',prune=True)
        self.assertEqual(acceptance.parent,output.parent)
        self.assertEqual(acceptance.name,'candidate-acceptance')
        self.assertEqual(command[0],'/candidate/venv/bin/python')
        self.assertIn(str(clones['model']/'deploy/acceptance/run_security_refresh.py'),command)
        self.assertIn('--prune-build-cache',command)
        self.assertNotIn('--promote',command)
        self.assertNotIn('--resume-from',command)
        self.assertNotIn('quickstart', ' '.join(command))

    def test_dry_run_needs_no_jars_catalogue_or_prepared_images(self):
        repos={name:self.repository(name) for name in ('core','model','frontend')}
        output=self.root/'new'
        args=['--frontend',str(repos['frontend']),'--core',str(repos['core']),
              '--maven-repository',str(self.root),'--output',str(output),'--dry-run']
        with patch.object(candidate,'ROOT',repos['model']), \
             patch.object(candidate.tempfile,'gettempdir',return_value=str(self.root)), \
             redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(candidate.main(args),0)
        plan=json.loads(stream.getvalue())
        self.assertEqual(plan['profile'],'user-data')
        self.assertEqual(plan['java_builds'],['core','simpaths'])
        self.assertFalse(plan['promoted'])
        self.assertFalse(output.exists())

    def test_nonzero_acceptance_is_never_reported_as_success(self):
        process=Mock();process.wait.return_value=1
        with patch.object(candidate.subprocess,'Popen',return_value=process) as start:
            with self.assertRaises(subprocess.CalledProcessError):candidate.run_owned(['proof'],None,environment={})
        self.assertTrue(start.call_args.kwargs['start_new_session'])

    def test_interruption_waits_for_owned_driver_cleanup(self):
        process=Mock();process.wait.side_effect=[KeyboardInterrupt(),0];process.poll.return_value=None
        with patch.object(candidate.subprocess,'Popen',return_value=process),patch.object(candidate.os,'killpg') as kill:
            with self.assertRaises(KeyboardInterrupt):candidate.run_owned(['proof'],None,environment={})
        process.send_signal.assert_called_once_with(signal.SIGINT)
        self.assertEqual(process.wait.call_args.kwargs['timeout'],900)
        kill.assert_not_called()

    def test_stuck_owned_driver_is_killed_and_reaped(self):
        process=Mock(pid=12345);process.poll.return_value=None
        process.wait.side_effect=[KeyboardInterrupt(),subprocess.TimeoutExpired('proof',900),-9]
        with patch.object(candidate.subprocess,'Popen',return_value=process),patch.object(candidate.os,'killpg') as kill:
            with self.assertRaises(KeyboardInterrupt):candidate.run_owned(['proof'],None,environment={})
        kill.assert_called_once_with(12345,signal.SIGKILL)
        self.assertEqual(process.wait.call_args.kwargs['timeout'],30)

    def test_version_check_follows_the_paired_checkout(self):
        (self.root/'constraints-runtime.txt').write_text('oauthlib==4.0.1\n')
        packages = dict(packages=[dict(name='pip',version='26'),dict(name='oauthlib',version='4.0.1')])
        candidate.verify_versions(packages,self.root,'26')
        packages['packages'][1]['version']='4.0.0'
        with self.assertRaises(RuntimeError):
            candidate.verify_versions(packages,self.root,'26')

    def test_clean_checkout_does_not_require_a_prebuilt_jar(self):
        repos = {name:self.repository(name) for name in ('model','frontend')}
        receipt=candidate.protected_files(repos)
        candidate.verify_protected(receipt)
        (repos['model']/'singlerun.jar').write_bytes(b'unexpected build')
        with self.assertRaises(RuntimeError):
            candidate.verify_protected(receipt)

    def test_atomic_checkpoint_does_not_truncate_previous_record_on_a_full_disk(self):
        path=self.root/'report.json';path.write_text('{"previous":true}\n')
        with patch.object(storage.os,'replace',side_effect=OSError(errno.ENOSPC,'full')):
            with self.assertRaises(OSError):storage.checkpoint(path,dict(next=True))
        self.assertEqual(json.loads(path.read_text()),dict(previous=True))
        self.assertEqual(list(self.root.glob('.report.json-*')),[])

    def test_emergency_reserve_allows_one_atomic_checkpoint_retry(self):
        path=self.root/'report.json';storage.checkpoint(path,dict(previous=True))
        reserve=storage.reserve_reports(self.root)
        commit=storage._commit_json;calls=[]
        def fail_once(target,payload):
            calls.append(json.loads(path.read_text()))
            if len(calls)==1:raise OSError(errno.ENOSPC,'full')
            self.assertFalse(reserve.exists())
            return commit(target,payload)
        with patch.object(storage,'_commit_json',side_effect=fail_once):
            storage.checkpoint(path,dict(next=True),reserve=reserve)
        self.assertEqual(calls,[dict(previous=True),dict(previous=True)])
        self.assertEqual(json.loads(path.read_text()),dict(next=True))

    def test_space_monitor_interrupts_and_joins_owned_child_before_reporting_failure(self):
        process=Mock();process.poll.return_value=None
        process.wait.side_effect=[subprocess.TimeoutExpired('build',1),-2]
        with patch.object(candidate.subprocess,'Popen',return_value=process), \
             patch.object(candidate.shutil,'disk_usage',side_effect=[Mock(free=10*storage.GIB),
                 Mock(free=10*storage.GIB),Mock(free=2*storage.GIB)]):
            with self.assertRaisesRegex(RuntimeError,'less than 3 GiB'):
                candidate.run_owned(['build'],None,environment=dict(TMPDIR=str(self.root)))
        process.send_signal.assert_called_once_with(signal.SIGINT)
        self.assertEqual(process.wait.call_args.kwargs['timeout'],900)

    def test_preparation_failure_records_preservation_and_never_starts_acceptance(self):
        repositories={name:self.repository(name) for name in ('core','model','frontend')}
        for name in ('singlerun.jar','multirun.jar'):(repositories['model']/name).write_text('benchmark runtime')
        catalogue=repositories['frontend']/'deploy/simpaths/models.json';catalogue.parent.mkdir(parents=True)
        catalogue.write_text('{"models":[]}')
        maven=self.root/'maven';maven.mkdir()
        output=self.root/'failed'
        args=['--frontend',str(repositories['frontend']),'--core',str(repositories['core']),
              '--maven-repository',str(maven),'--output',str(output)]
        native_run=candidate.subprocess.run
        def only_docker(command,**kwargs):
            return Mock(returncode=0) if command[0]=='docker' else native_run(command,**kwargs)
        with patch.object(candidate,'ROOT',repositories['model']), \
             patch.object(candidate.tempfile,'gettempdir',return_value=str(self.root)), \
             patch.object(candidate.subprocess,'run',side_effect=only_docker), \
             patch.object(candidate.shutil,'disk_usage',return_value=Mock(free=20*1024**3)), \
             patch.object(candidate,'clone_sources',side_effect=RuntimeError('fictional failure')), \
             patch.object(candidate,'run_owned') as run:
            self.assertEqual(candidate.main(args),1)
        report=json.loads((output/'report.json').read_text())
        self.assertFalse(report['passed'])
        self.assertTrue(report['originals_unchanged'])
        self.assertEqual(report['error_type'],'RuntimeError')
        self.assertIn('finished_at',report)
        run.assert_not_called()


if __name__=='__main__':unittest.main()
