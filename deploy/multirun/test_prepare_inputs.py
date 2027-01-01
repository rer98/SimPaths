"""(C) Copyright 2026, by Ross Richardson

Selected-input validation, receipt publication, failure cleanup and adapter tests.
Native parsing/database preparation is exercised by the explicit container proof.
@author ross richardson
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from deploy.multirun.artifacts import ArtifactError, copy_verified, digest, fingerprint, inventory
from deploy.multirun.compare_native import proof_configuration
from deploy.multirun.container_adapter import SimPathsContainerAdapter, container_submission
from deploy.multirun.dataset_service import prepare_owned
from deploy.multirun.docker_verification import UnconfirmedVerification
from deploy.multirun.prepare_inputs import prepare, selected_sources, selection
from deploy.multirun.prepared_dataset import check_input_receipt, verify_snapshot
from deploy.multirun.queue_adapter import SimPathsLocalAdapter, result_inputs
from deploy.multirun.run_input_proof import public_example_inputs

IMAGE='sha256:'+'a'*64


class InputPreparationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.defaults=self.root/'defaults'
        self.defaults.mkdir()
        (self.defaults/'parameters.xlsx').write_bytes(b'parameters')
        self.jar=self.root/'model.jar'
        self.jar.write_bytes(b'jar')
        self.uploads={}
        for name in ('population_initial_UK_2019.csv','policy.txt'):
            p=self.root/name
            p.write_bytes(b'source')
            self.uploads[name]=p
        self.request=dict(year=2019,schedule=[['policy.txt','2019','2015','Baseline']])
        self.output=self.root/'prepared'

    def worker(self, staged, request, image, output, frontend, timeout):
        self.assertFalse((output/'receipt.json').exists())
        destination=output/'input'
        shutil.copytree(staged/'defaults',destination)
        for p in (staged/'uploads').iterdir():
            rel=('InitialPopulations/' if p.suffix=='.csv' else 'EUROMODoutput/' if p.suffix=='.txt' else '')+p.name
            target=destination/rel
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(p,target)
        for name in ('input.mv.db','tax_donor_population_UK.csv','DatabaseCountryYear.xlsx','EUROMODpolicySchedule.xlsx'):
            (destination/name).write_bytes(b'generated')

    def prepare(self, worker=None):
        with patch('deploy.multirun.prepare_inputs.docker',return_value=json.dumps([{'Id':IMAGE,'Config':{}}])), \
             patch('deploy.multirun.prepare_inputs.run_container',side_effect=worker or self.worker), \
             patch('deploy.multirun.prepare_inputs.shutil.disk_usage',return_value=SimpleNamespace(free=100<<30)):
            return prepare(self.defaults,self.uploads,self.request,self.jar,IMAGE,self.output,self.root)

    def test_preparation_publishes_last_and_removes_temporary_sources(self):
        receipt=self.prepare()
        self.assertEqual(check_input_receipt(receipt),receipt)
        verify_snapshot(self.output,receipt)
        self.assertFalse((self.output/'sources').exists())
        self.assertTrue((self.output/'receipt.json').exists())
        original=inventory(self.output/'input')
        for i in range(2):
            copy_verified(self.output/'input',original,self.root/f'run{i}')
            (self.root/f'run{i}/input.mv.db').write_bytes(b'changed')
            verify_snapshot(self.output,receipt)

    def test_population_selection_and_policy_errors_are_separate(self):
        request=selection(self.request)
        for names in ([], ['survey.csv'], ['population_initial_UK_2018.csv'],
                      ['population_initial_UK_2018.csv','population_initial_UK_2019.csv']):
            uploads={name:self.jar for name in ['policy.txt', *names]}
            with self.subTest(names=names), self.assertRaisesRegex(ArtifactError, r'population_initial_UK_2019\.csv'):
                selected_sources(self.defaults,uploads,request)
        with self.assertRaisesRegex(ArtifactError,'UKMOD'):
            selected_sources(self.defaults,{'population_initial_UK_2019.csv':self.jar},request)

    def test_policy_identity_and_base_use_active_rows_only(self):
        base = ['base.txt','2020','2015','Base prices']
        reform = ['reform.txt','2022','2021','Reform']
        omitted = ['base.txt','','2015','']
        rows = [omitted,base,reform]
        self.assertEqual(selection(dict(year=2021,schedule=rows))['schedule'],[base,reform])
        for field, extra in (
                ('filename', ['base.txt','2023','2015','Reversion']),
                ('policy start year', ['other.txt','2020','2023','']),
                ('UKMOD system year', ['other.txt','2023','2015',''])):
            with self.subTest(field=field), self.assertRaisesRegex(ArtifactError,'rows 2 and 4 use the same '+field):
                selection(dict(year=2021,schedule=rows+[extra]))
        with self.assertRaisesRegex(ArtifactError,'system year 2015'):
            selection(dict(year=2021,schedule=[omitted,['reform.txt','2015','2021','']]))

    def test_legacy_schedule_is_readable_but_cannot_start_a_new_experiment(self):
        from .queue_adapter import read_prepared
        from .prepared_dataset import validate_input_selection
        receipt = self.prepare()
        identity = receipt['identity']
        rows = identity['selection']['schedule']
        rows.append(['policy.txt','2023','2015','Reversion'])
        receipt.update(sha256=digest(identity),revision='inputs-'+digest(identity))
        archive = self.root/'archive'
        archive.mkdir()
        (archive/'receipt.json').write_text(json.dumps(receipt))
        self.assertEqual(read_prepared(archive),receipt)
        with self.assertRaisesRegex(ArtifactError,'same filename'):
            validate_input_selection({},receipt)
        rows[1][1] = rows[0][1]
        receipt.update(sha256=digest(identity),revision='inputs-'+digest(identity))
        (archive/'receipt.json').write_text(json.dumps(receipt))
        with self.assertRaisesRegex(ArtifactError,'same policy start year'):
            read_prepared(archive)

    def test_policy_filenames_match_the_uk_reader(self):
        for name in ('baseline_txt_reform.txt','atxt.txt','txttxt.txt'):
            with self.subTest(name=name), self.assertRaisesRegex(ArtifactError,'row 1'):
                selection(dict(year=2021,schedule=[[name,'2020','2015','']]))
        for name in ('txt.txt','txtfile.txt','baseline_TXT_reform.txt','normal.txt'):
            rows = [[name,'2020','2015','']]
            self.assertEqual(selection(dict(year=2021,schedule=rows))['schedule'],rows)

    def test_selected_files_and_schedule_reject_unsupported_inputs(self):
        for name in ('input.mv.db','../evil.csv','DatabaseCountryYear.xlsx','unknown.xlsx','wrong.csv'):
            with self.subTest(name=name),self.assertRaises(ArtifactError):
                selected_sources(self.defaults,{**self.uploads,name:self.jar},selection(self.request))
        for change in (dict(year=True),dict(year=1900),dict(extra='bad'),dict(schedule=[]),
                       dict(schedule=[['../policy.txt','2019','2019','']]),
                       dict(schedule=self.request['schedule']*2)):
            with self.subTest(change=change),self.assertRaises(ArtifactError):
                selection({**self.request,**change})

    def export_request(self, receipt):
        configuration=proof_configuration().editable_configuration()
        configuration['dataset_revision']='owned'
        frozen=container_submission(configuration,self.output,IMAGE)
        frozen['prepared_fingerprint']=receipt['sha256']
        frozen['seeds']=frozen.pop('seed_plan')
        resolved={key:frozen[key] for key in ('dataset_id','prepared_fingerprint','model_digest')}
        return SimpleNamespace(specification=frozen),dict(resolved,location=str(self.output))

    def test_input_export_checks_runtime_image_separately_from_model_jar(self):
        receipt=self.prepare()
        lease,resolved=self.export_request(receipt)
        jar_digest='sha256:'+receipt['identity']['model']['sha256']
        self.assertEqual(lease.specification['model_digest'],IMAGE)
        self.assertNotEqual(IMAGE,jar_digest)
        self.assertTrue(result_inputs(lease,resolved)['files'])
        # A JAR identity must not be accepted as an alternative container image.
        wrong=SimpleNamespace(specification={**lease.specification,'model_digest':jar_digest})
        with self.assertRaises(ArtifactError):
            result_inputs(wrong,{**resolved,'model_digest':jar_digest})
        with self.assertRaises(ArtifactError):
            result_inputs(lease,{**resolved,'model_digest':'sha256:'+'f'*64})

    def test_input_export_contains_sealed_sources_database_schedule_and_workbooks(self):
        receipt=self.prepare()
        lease,resolved=self.export_request(receipt)
        result=result_inputs(lease,resolved)
        expected=set(receipt['identity']['prepared'])
        self.assertEqual({f['name'] for f in result['files']},expected)
        self.assertIn('input.mv.db',expected)
        self.assertIn('EUROMODoutput/policy.txt',expected)
        self.assertIn('InitialPopulations/population_initial_UK_2019.csv',expected)
        self.assertIn('parameters.xlsx',expected)
        self.assertEqual(result['metadata']['selection']['schedule'],self.request['schedule'])
        for entry in result['files']:
            self.assertEqual(fingerprint(self.output/entry['path']),{k:entry[k] for k in ('bytes','sha256')})
        self.assertNotIn(str(self.root),json.dumps(result))
        verify_snapshot(self.output,receipt)

    def test_input_export_rejects_changed_identity_bytes_or_links(self):
        receipt=self.prepare()
        lease,resolved=self.export_request(receipt)
        for key,value in [('dataset_id','different'),('model_digest','sha256:'+'f'*64),
                          ('prepared_fingerprint','f'*64)]:
            altered=SimpleNamespace(specification={**lease.specification,key:value})
            with self.subTest(key=key),self.assertRaises(ArtifactError):
                result_inputs(altered,resolved)
        source=self.output/'input/input.mv.db'
        source.chmod(0o600)
        source.write_bytes(b'tampered')
        with self.assertRaises(ArtifactError):
            result_inputs(lease,resolved)
        source.unlink()
        source.symlink_to(self.jar)
        with self.assertRaises(ArtifactError):
            result_inputs(lease,resolved)

    def test_input_export_excludes_diagnostics_and_rejects_unrecognised_files(self):
        def worker(*args):
            self.worker(*args)
            (self.output/'input/input.trace.db').write_bytes(b'diagnostics')
        receipt=self.prepare(worker)
        lease,resolved=self.export_request(receipt)
        self.assertNotIn('input.trace.db',{f['name'] for f in result_inputs(lease,resolved)['files']})
        extra=self.output/'input/private.log'
        extra.write_bytes(b'not scientific input')
        receipt['identity']['prepared']=inventory(self.output/'input')
        receipt['sha256']=digest(receipt['identity'])
        receipt['revision']='inputs-'+receipt['sha256']
        (self.output/'receipt.json').chmod(0o600)
        (self.output/'receipt.json').write_text(json.dumps(receipt))
        lease,resolved=self.export_request(receipt)
        with self.assertRaises(ArtifactError):
            result_inputs(lease,resolved)

    def test_blank_policy_year_is_omitted_and_missing_active_input_rejected(self):
        request=deepcopy(self.request)
        request['schedule'].append(['unused.txt','','',''])
        self.assertEqual(selection(request)['schedule'],self.request['schedule'])
        with self.assertRaises(ArtifactError):
            selected_sources(self.defaults,{},selection(request))

    def test_failed_preparation_retains_no_ready_receipt_or_large_copies(self):
        def fail(*args):
            self.worker(*args)
            raise ArtifactError('Invalid workbook')
        with self.assertRaises(ArtifactError):
            self.prepare(fail)
        self.assertFalse((self.output/'receipt.json').exists())
        self.assertFalse((self.output/'input').exists())
        self.assertFalse((self.output/'sources').exists())

    def test_uncertain_container_state_retains_sources_and_no_receipt(self):
        def fail(*args):
            raise UnconfirmedVerification('No stop confirmation')
        with self.assertRaises(UnconfirmedVerification):
            self.prepare(fail)
        self.assertTrue((self.output/'sources').exists())
        self.assertFalse((self.output/'receipt.json').exists())

    def test_changed_input_and_added_link_never_publish(self):
        def change(*args):
            self.worker(*args)
            (self.output/'input/InitialPopulations/population_initial_UK_2019.csv').write_bytes(b'changed')
        with self.assertRaises(ArtifactError):
            self.prepare(change)
        self.assertFalse((self.output/'receipt.json').exists())

    def test_wrong_start_year_or_image_rejected_and_large_run_gets_larger_heap(self):
        receipt=self.prepare()
        config=proof_configuration().editable_configuration()
        config['dataset_revision']='server-issued-dataset'
        config['common']['population']=50000
        args=container_submission(config,self.output,IMAGE)
        self.assertEqual(args['dataset_id'],'server-issued-dataset')
        args['prepared_fingerprint']=receipt['sha256']
        with self.assertRaises(ArtifactError):
            SimPathsLocalAdapter(self.output).command(None, self.root)
        lease=SimpleNamespace(specification=args,configuration_id=args['run_sets'][0]['id'],
            resources=dict(cpu_millis=2000,memory_mib=5120,storage_mib=10240))
        # Queue changes seed_plan to seeds in its frozen specification.
        lease.specification['seeds']=lease.specification.pop('seed_plan')
        directory=self.root/'command'
        directory.mkdir()
        lease.resources['memory_mib']=4096
        with self.assertRaises(ArtifactError):
            SimPathsContainerAdapter(self.output,IMAGE).container_command(lease,directory)
        lease.resources['memory_mib']=5120
        with patch('deploy.multirun.container_adapter.require_workspace_space'):
            command=SimPathsContainerAdapter(self.output,IMAGE).container_command(lease,directory)
        self.assertEqual(command.argv[-1],'3g')
        config['common']['start_year']=2018
        with self.assertRaises(ArtifactError):
            container_submission(config,self.output,IMAGE)
        with self.assertRaises(ArtifactError):
            SimPathsContainerAdapter(self.output,'sha256:'+'b'*64)

    def test_model_and_schedule_changes_require_new_identity(self):
        receipt=self.prepare()
        changed=deepcopy(receipt)
        changed['identity']['selection']['schedule'][0][2]='2020'
        with self.assertRaises(ArtifactError):
            check_input_receipt(changed)
        (self.output/'model.jar').chmod(0o600)
        (self.output/'model.jar').write_bytes(b'other')
        with self.assertRaises(ArtifactError):
            verify_snapshot(self.output,receipt)

    def test_platform_bridge_checks_upload_hashes_before_publication(self):
        receipt=self.prepare()
        service=Mock()
        service.resolve_uploads.return_value={name:dict(path=path,**fingerprint(path)) for name,path in self.uploads.items()}
        service.publish.return_value='dataset-opaque'
        with patch('deploy.multirun.dataset_service.prepare',return_value=receipt):
            result=prepare_owned(service,'alice',['id-a','id-b'],defaults=self.defaults,
                request=self.request,jar=self.jar,image=IMAGE,output=self.output,frontend=self.root)
            self.assertEqual(result['dataset_id'],'dataset-opaque')
            service.publish.assert_called_once_with('alice',receipt['sha256'],uploads=['id-a','id-b'])
            service.reset_mock()
            receipt['identity']['sources']['uploads']['policy.txt']['sha256']='b'*64
            with self.assertRaises(ArtifactError):
                prepare_owned(service,'alice',['id-a','id-b'],defaults=self.defaults,
                    request=self.request,jar=self.jar,image=IMAGE,output=self.output,frontend=self.root)
            service.publish.assert_not_called()

    @unittest.skipUnless(shutil.which('javac') and shutil.which('java')
                         and (Path(__file__).resolve().parents[2]/'multirun.jar').is_file(),
                         'Requires Java and the current multirun.jar')
    def test_proof_schedule_matches_native_base_price_requirement(self):
        files, request = public_example_inputs()
        names = {p.name for p in files[1:]}
        self.assertEqual(names, {row[0] for row in request['schedule']})
        self.assertTrue(all(path.is_file() for path in files))
        directory = self.root/'native-schedule'
        directory.mkdir()
        path = self.root/'selection.json'
        path.write_text(json.dumps(request))
        source = Path(__file__).resolve().parent
        jar = source.parents[1]/'multirun.jar'
        result = subprocess.run(['javac', '-proc:none', '-cp', str(jar), '-d', str(directory),
            str(source/'PrepareDataset.java'), str(source/'PrepareDatasetScheduleTest.java')],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        result = subprocess.run(['java', '-Xmx512m', '-Djava.awt.headless=true', '-cp',
            os.pathsep.join((str(directory), str(jar))), 'simpaths.experiment.PrepareDatasetScheduleTest',
            str(directory), str(path)], cwd=self.root, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertIn('corrected proof schedule is valid', result.stdout)
