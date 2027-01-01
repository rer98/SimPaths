"""(C) Copyright 2026, by Ross Richardson

Model form translation, immutable dataset defaults and local cleanup regressions.

@author ross richardson
"""
from copy import deepcopy
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

from deploy._workflow import frontend_path
from deploy.multirun.artifacts import ArtifactError
from deploy.multirun.browser_model import BrowserModel
from deploy.multirun.schema import ConfigurationError, DeploymentLimitError, MODEL_FIELDS
from deploy.multirun.vm_frontend import SITE
from deploy.multirun import test_prepared_dataset as prepared_fixture


class BrowserModelTests(unittest.TestCase):
    def setUp(self):
        self.fixture=prepared_fixture.PreparedDatasetTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.path,self.receipt=self.fixture.dataset()
        defaults=self.fixture.root/'defaults'
        defaults.mkdir()
        (defaults/'scenario_CPI.xlsx').write_bytes(b'parameter example')
        self.model=BrowserModel({'approved':dict(image=prepared_fixture.IMAGE,jar=self.path/'model.jar',defaults=defaults)})
        self.resolved=dict(location=str(self.path),dataset_id=self.receipt['revision'],
                           prepared_fingerprint=self.receipt['sha256'],model_digest=prepared_fixture.IMAGE)
        self.form=dict(name='Comparison',common=dict(population=20000,start_year=2019,end_year=2020),
            repetitions=3,run_sets=[dict(id='baseline',name='Baseline',model_args=dict(savingRate=.04)),
                                   dict(id='comparison',name='Comparison',model_args=dict(savingRate=.06))],
            baseline='baseline',auto_retry=True)

    def test_ukmod_help_distinguishes_system_and_start_years(self):
        help_text = self.model.browser_form()['preparation']['help']
        self.assertIn('2015 in “Tax system year”',help_text)
        self.assertIn('“Applies from” year can be different',help_text)
        self.assertNotIn('starting in 2015',help_text)

    def test_form_keeps_seed_sequence_and_explicit_settings(self):
        request=self.model.browser_configuration(self.receipt['revision'],self.form)
        old=list(sys.path)
        self.addCleanup(lambda:setattr(sys,'path',old))
        sys.path.insert(0,str(frontend_path()))
        plan=self.model.experiment(self.resolved,request)
        self.assertEqual(plan['seed_plan'],['606','607','608'])
        self.assertEqual(plan['baseline'],'baseline')
        self.assertEqual(plan['resources'].memory_mib,4096)
        summary=self.model.browser_summary(request)
        self.assertEqual(summary['different'],['savingRate'])
        self.assertEqual(len(summary['configurations']),2)

    def test_signed_in_header_matches_the_public_simpaths_brand(self):
        form = self.model.browser_form()
        self.assertEqual((form['title'], form['subtitle']), ('SimPaths', 'Life Course Microsimulation'))
        self.assertEqual((form['title'], form['subtitle']), (SITE['name'], SITE['subtitle']))
        self.assertEqual(SITE['logo'], '/static/simpaths-logo.svg')

    def test_population_filename_rule_matches_the_preparation_contract(self):
        from deploy.multirun.prepare_inputs import selected_sources
        prep=self.model.browser_form()['preparation']
        template=prep['population_filename']
        self.assertEqual(template, 'population_initial_UK_{year}.csv')
        self.assertIn(template.format(year='YEAR'), prep['help'])
        for year in (2019,2020):
            files={template.format(year=year):None, 'policy.txt':None}
            selected_sources(self.model.releases['approved']['defaults'], files,
                             dict(year=year, schedule=[['policy.txt','2015','2015','']]))

    def test_new_experiments_and_prepared_inputs_default_to_2026(self):
        self.assertEqual(next(f for f in self.model.browser_form()['common'] if f['id']=='end_year')['default'],2026)
        self.assertEqual(self.model.describe_dataset(self.resolved)['values']['end_year'],2026)

    def test_database_export_control_is_locked_and_a_forged_form_is_rejected(self):
        field=next(f for f in self.model.browser_form()['collector_fields'] if f['id']=='exportToDatabase')
        self.assertTrue(field['locked']);self.assertFalse(field['default'])
        form=deepcopy(self.form);form['run_sets'][0]['collector_args']={'exportToDatabase':True}
        with self.assertRaisesRegex(ConfigurationError,'database export is disabled'):
            self.model.browser_configuration(self.receipt['revision'],form)

    def test_browser_workbooks_require_public_names_not_just_excel_extensions(self):
        from deploy.multirun.prepare_inputs import selected_sources
        defaults=self.model.releases['approved']['defaults']
        excluded=('Zeta.xls','alpha.xlsx','population.xlsx','reg_private.xlsx',
                  'DatabaseCountryYear.xlsx','EUROMODpolicySchedule.xlsx','notes.txt','input.mv.db','population.csv')
        for name in (*excluded,'social_care_parameters.xlsx'):
            (defaults/name).write_bytes(b'example')
        # An allowed name cannot make a symlink to private content public.
        linked='scenario_retirementAgeFixed.xlsx'
        (defaults/linked).symlink_to(defaults/'population.xlsx')
        (defaults/'private').mkdir()
        (defaults/'private/scenario_CPI.xlsx').write_bytes(b'private version')
        names=self.model.browser_form()['releases'][0]['workbooks']
        self.assertEqual(names,['scenario_CPI.xlsx','social_care_parameters.xlsx'])
        selected,_=selected_sources(defaults,{'population_initial_UK_2019.csv':None,'policy.txt':None},
            dict(year=2019,schedule=[['policy.txt','2019','2015','']]))
        self.assertTrue(set(names)<=selected.keys())
        self.assertIn('population.xlsx',selected)  # Preparation inventory is not a publication list.
        for name in names:
            self.assertEqual(self.model.browser_workbook('approved',name),defaults/name)
        for name in (*excluded,linked,'../scenario_CPI.xlsx','SCENARIO_CPI.xlsx',
                     'private/scenario_CPI.xlsx',str(defaults/'private/scenario_CPI.xlsx')):
            with self.assertRaises(ArtifactError):self.model.browser_workbook('approved',name)
        with self.assertRaises(ArtifactError):self.model.browser_workbook('private-dataset','scenario_CPI.xlsx')

    def test_public_workbook_roots_cannot_follow_directory_symlinks(self):
        link=self.fixture.root/'linked-defaults'
        link.symlink_to(self.model.releases['approved']['defaults'],target_is_directory=True)
        self.model.releases['approved']['defaults']=link
        with self.assertRaisesRegex(ArtifactError,'symlinks'):self.model.browser_form()
        with self.assertRaisesRegex(ArtifactError,'symlinks'):self.model.browser_workbook('approved','scenario_CPI.xlsx')

    def test_different_populations_freeze_separate_inputs_and_native_settings(self):
        from deploy.multirun.configuration import normalise
        other, receipt = self.fixture.dataset(50000)
        alternative = dict(location=str(other),dataset_id=receipt['revision'],
            prepared_fingerprint=receipt['sha256'],model_digest=prepared_fixture.IMAGE)
        form=deepcopy(self.form)
        form['run_sets'][1].update(dataset_revision=receipt['revision'],
            common=dict(country='UK',population=50000,start_year=2019,end_year=2025))
        # Input changes alone constitute a distinct configuration.
        form['run_sets'][1]['model_args']=form['run_sets'][0]['model_args'].copy()
        request=self.model.browser_configuration(self.receipt['revision'],form)
        snapshot=normalise(request['configuration'])
        from deploy.multirun.configuration import normalise_yaml
        self.assertEqual(normalise_yaml(snapshot.editable_yaml()).as_dict(),snapshot.as_dict())
        self.assertEqual(self.model.dataset_ids(request),{self.receipt['revision'],receipt['revision']})
        old=list(sys.path)
        self.addCleanup(lambda:setattr(sys,'path',old))
        sys.path.insert(0,str(frontend_path()))
        resolved=dict(self.resolved,datasets={self.receipt['revision']:self.resolved,receipt['revision']:alternative})
        plan=self.model.experiment(resolved,request)
        self.assertEqual([r['execution']['resources']['memory_mib'] for r in plan['run_sets']],[4096,5120])
        for run,population,end_year,dataset in zip(plan['run_sets'],[20000,50000],[2020,2025],
                                                  [self.receipt['revision'],receipt['revision']]):
            config=normalise(run['parameters'])
            self.assertEqual(config.as_dict()['dataset_revision'],dataset)
            native=config.native_configuration(run['id'])
            self.assertEqual((native['popSize'],native['endYear'],native['randomSeed']),(population,end_year,606))
            self.assertEqual(config.as_dict()['seed_plan']['seeds'],['606','607','608'])
        self.assertEqual(normalise(request['configuration']).native_configuration('comparison')['popSize'],50000)
        self.assertEqual(self.model.browser_summary(request)['configurations'][1]['common']['population'],50000)
        with self.assertRaisesRegex(ArtifactError,'unavailable'):
            self.model.experiment(self.resolved,request)
        alternative['prepared_fingerprint']='0'*64
        with self.assertRaisesRegex(ArtifactError,'changed'):
            self.model.experiment(resolved,request)

    def test_dataset_name_and_safe_input_comparison_metadata(self):
        description=self.model.describe_dataset(dict(self.resolved,display_name='Baseline policies'))
        self.assertEqual(description['name'],'Baseline policies')
        self.assertIsNotNone(description['inputs']['population'])
        self.assertIn('EUROMODpolicySchedule.xlsx',description['inputs']['workbooks'])
        self.assertNotIn(str(self.path),str(description))
        self.assertEqual(description['inputs']['comparison_state'],'prepared')
        self.assertEqual(description['inputs']['files'],self.receipt['identity']['prepared'])
        self.assertIsNone(description['inputs']['schedule'])

    def test_legacy_training_schedule_matches_the_shipped_workbook(self):
        from .artifacts import fingerprint
        receipt=deepcopy(self.receipt)
        # The 24 December release moved this workbook without changing its contents.
        workbook=Path(__file__).resolve().parents[2]/'input/UKMOD/UKMODoutput/training/UKMODpolicySchedule.xlsx'
        receipt['identity']['prepared']['EUROMODpolicySchedule.xlsx']=fingerprint(workbook)
        with patch('deploy.multirun.browser_model.read_prepared',return_value=receipt):
            rows=self.model.describe_dataset(self.resolved)['inputs']['schedule']
        self.assertEqual(rows,[[f'uk_{year}_std.txt',str(year),str(year),''] for year in range(2011,2027)])

    def test_pending_input_comparison_exposes_sources_without_claiming_prepared_files(self):
        defaults={'parameters.xls':dict(bytes=12,sha256='a'*64)}
        uploads={'population_initial_UK_2019.csv':dict(bytes=34,sha256='b'*64),
                 'uk_2019_std.txt':dict(bytes=56,sha256='c'*64)}
        definition=dict(uploads=uploads,model=dict(release=dict(defaults=defaults),
            selection=dict(year=2019,schedule=[['uk_2019_std.txt',2019,2019,'']])))
        pending=dict(state='pending',dataset_id='pending-owned',definition=definition,definition_hash='d'*64)
        with patch('deploy.multirun.browser_model.read_prepared',side_effect=AssertionError('Not prepared yet')):
            description=self.model.describe_dataset(pending)
        self.assertEqual(description['inputs']['comparison_state'],'pending')
        self.assertEqual(description['inputs']['files'],{})
        self.assertEqual(description['inputs']['source_files'],{**defaults,**uploads})
        self.assertEqual(description['inputs']['schedule'],definition['model']['selection']['schedule'])
        self.assertEqual(description['values']['end_year'],2026)

    def test_file_comparison_includes_legacy_workbooks_without_exposing_unrelated_files(self):
        receipt=deepcopy(self.receipt)
        manifest=receipt['identity']['prepared']
        manifest['parameters.xls']=dict(bytes=12,sha256='a'*64)
        manifest['private-notes.txt']=dict(bytes=34,sha256='b'*64)
        with patch('deploy.multirun.browser_model.read_prepared',return_value=receipt):
            description=self.model.describe_dataset(self.resolved)
        self.assertEqual(description['inputs']['files']['parameters.xls'],manifest['parameters.xls'])
        self.assertNotIn('private-notes.txt',description['inputs']['files'])

    def test_unknown_fields_and_unsupported_repetitions_rejected(self):
        for change in ({'owner':'other'},{'image':'evil'},{'auto_retry':'yes'},
                       {'runtime_allowance':{}},{'attempt_seconds':999999},{'total_seconds':999999}):
            with self.assertRaises(ArtifactError):
                self.model.browser_configuration('dataset',{**self.form,**change})
        with self.assertRaises(DeploymentLimitError) as rejected:
            self.model.browser_configuration('dataset',{**self.form,'repetitions':4})
        self.assertEqual(rejected.exception.supported_limit,'repetitions')
        malicious=deepcopy(self.form)
        malicious['run_sets'][0]['model_args']['class']='java.lang.Runtime'
        with self.assertRaises(ConfigurationError):
            self.model.browser_configuration('dataset',malicious)

    def test_launcher_runtime_settings_scale_and_reject_invalid_budgets_before_startup(self):
        old=list(sys.path)
        self.addCleanup(lambda:setattr(sys,'path',old))
        sys.path.insert(0,str(frontend_path()))
        from deploy.multirun.local_web import configuration_runtime, parse_args
        from jasmine_web.batch.policy import Policy
        args=parse_args(['serve','--console-codes'])
        self.assertEqual((args.runtime_setup_minutes,args.runtime_per_repetition_minutes,
                          args.runtime_budget_multiplier),(15,60,3))
        allowance=configuration_runtime(args)
        self.assertEqual(allowance.describe(3,Policy())['attempt_seconds'],11700)
        self.assertEqual(allowance.describe(12,Policy())['total_seconds'],132300)
        largest=parse_args(['serve','--console-codes','--max-repetitions','1000'])
        self.assertEqual(configuration_runtime(largest).describe(1000,Policy())['attempt_seconds'],3600900)
        custom=parse_args(['serve','--console-codes','--runtime-setup-minutes','0',
            '--runtime-per-repetition-minutes','10','--runtime-budget-multiplier','2'])
        self.assertEqual(configuration_runtime(custom).describe(3,Policy())['total_seconds'],3600)
        for option,values in (('--runtime-setup-minutes',('-1','1441','1.5')),
                              ('--runtime-per-repetition-minutes',('0','1441','1.5')),
                              ('--runtime-budget-multiplier',('0','4','1.5'))):
            for value in values:
                with self.subTest(option=option,value=value),redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                    parse_args(['serve','--console-codes',option,value])
        too_large=parse_args(['serve','--console-codes','--max-repetitions','1000',
                             '--runtime-per-repetition-minutes','1440'])
        with self.assertRaises(ValueError):configuration_runtime(too_large)

    def test_deployment_repetition_limit_controls_description_form_and_direct_submission(self):
        old=list(sys.path)
        self.addCleanup(lambda:setattr(sys,'path',old))
        sys.path.insert(0,str(frontend_path()))
        self.assertEqual(self.model.browser_form()['max_repetitions'],3)
        for limit in (1,6,1000):
            with self.subTest(limit=limit):
                model=BrowserModel(self.model.releases,max_repetitions=limit)
                descriptor=model.browser_form()
                self.assertEqual(descriptor['max_repetitions'],limit)
                word='repetition' if limit==1 else 'repetitions'
                self.assertIn(f'up to {limit} {word} per configuration',descriptor['note'])
                form=deepcopy(self.form)
                form['repetitions']=limit
                request=model.browser_configuration(self.resolved['dataset_id'],form)
                plan=model.experiment(self.resolved,request)
                self.assertEqual(plan['seed_plan'],[str(606+i) for i in range(limit)])
                form['repetitions']=limit+1
                with self.assertRaises(DeploymentLimitError) as rejected:
                    model.browser_configuration(self.resolved['dataset_id'],form)
                self.assertEqual(rejected.exception.supported_limit,'repetitions')
                # The service also checks its trusted setting when bypassing
                # the browser-form translator with a configuration document.
                request['configuration']['seed_plan']['repetitions']=limit+1
                with self.assertRaises(ConfigurationError):
                    model.experiment(self.resolved,request)

    def test_invalid_operator_limit_and_launch_arguments_fail_early(self):
        from deploy.multirun.local_web import MAX_UPLOAD_ALLOWANCE_GIB, parse_args
        for value in (0,-1,1001,True,3.5,'6',None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                BrowserModel(self.model.releases,max_repetitions=value)
        self.assertEqual(parse_args(['serve','--console-codes']).max_repetitions,3)
        self.assertEqual(parse_args(['serve','--console-codes']).max_configurations,100)
        self.assertEqual(parse_args(['serve','--console-codes']).max_unfinished_jobs,110)
        self.assertEqual(parse_args(['serve','--console-codes']).pool_unfinished_jobs,220)
        for value in (0,-1,1026,True,3.5,'27',None):
            with self.subTest(configurations=value),self.assertRaises(ValueError):
                BrowserModel(self.model.releases,max_configurations=value)
        for value in ('0','1026','many'):
            with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                parse_args(['serve','--console-codes','--max-configurations',value])
        for arguments in (['--max-unfinished-jobs','99'],['--pool-unfinished-jobs','109'],
                          ['--max-unfinished-jobs','10001','--pool-unfinished-jobs','10001']):
            with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                parse_args(['serve','--console-codes',*arguments])
        for limit in (1,6,1000):
            self.assertEqual(parse_args(['serve','--console-codes','--max-repetitions',str(limit)]).max_repetitions,limit)
        for value in ('0','-1','1001','1.5','many'):
            with self.subTest(value=value), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as result:
                parse_args(['serve','--console-codes','--max-repetitions',value])
            self.assertEqual(result.exception.code,2)
        self.assertEqual(parse_args(['serve','--console-codes']).upload_allowance_gib,2)
        self.assertFalse(parse_args(['serve','--console-codes']).retention_cleanup)
        self.assertTrue(parse_args(['serve','--console-codes','--retention-cleanup','--notification-emails']).retention_cleanup)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            parse_args(['serve','--console-codes','--retention-cleanup'])
        args=parse_args(['serve','--console-codes'])
        self.assertFalse(args.storage_wait_emails)
        self.assertEqual(args.storage_wait_hours,6)
        self.assertTrue(parse_args(['serve','--console-codes','--notification-emails',
                                   '--storage-wait-emails','--storage-wait-hours','24']).storage_wait_emails)
        for flags in (['--storage-wait-emails'],['--storage-wait-hours','0'],
                      ['--storage-wait-hours','721'],['--storage-wait-hours','1.5']):
            with self.subTest(flags=flags),redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                parse_args(['serve','--console-codes',*flags])
        for limit in (1,4,MAX_UPLOAD_ALLOWANCE_GIB):
            self.assertEqual(parse_args(['serve','--console-codes','--upload-allowance-gib',str(limit)]).upload_allowance_gib,limit)
        for value in ('0','-1','1.5','many',str(MAX_UPLOAD_ALLOWANCE_GIB+1)):
            with self.subTest(upload_allowance=value), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as result:
                parse_args(['serve','--console-codes','--upload-allowance-gib',value])
            self.assertEqual(result.exception.code,2)

    def test_accepted_quickstart_job_retains_repetitions_after_admission_limit_is_lowered(self):
        from deploy.multirun.configuration import normalise
        from deploy.multirun.container_adapter import SimPathsContainerAdapter
        old=list(sys.path)
        self.addCleanup(lambda:setattr(sys,'path',old))
        sys.path.insert(0,str(frontend_path()))
        larger=BrowserModel(self.model.releases,max_repetitions=6)
        form=deepcopy(self.form)
        form['repetitions']=6
        request=larger.browser_configuration(self.resolved['dataset_id'],form)
        plan=larger.experiment(self.resolved,request)
        with self.assertRaises(ConfigurationError):
            self.model.experiment(self.resolved,request)
        bound,resources=self.model.bind_run(self.resolved,plan['run_sets'][0],plan['seed_plan'])
        self.assertEqual(normalise(bound['parameters']).as_dict()['seed_plan']['seeds'],plan['seed_plan'])
        spec=dict(plan,seeds=plan['seed_plan'],prepared_fingerprint=self.receipt['sha256'])
        lease=SimpleNamespace(specification=spec,configuration_id=bound['id'],resources=resources.__dict__)
        work=self.fixture.root/'larger-request'
        work.mkdir()
        adapter=SimPathsContainerAdapter(self.path,prepared_fixture.IMAGE)
        with patch('deploy.multirun.container_adapter.require_workspace_space'):
            adapter.container_command(lease,work)
        self.assertEqual((work/'run.yml').read_text(),normalise(bound['parameters']).native_yaml(bound['id']))
        self.assertEqual(normalise(bound['parameters']).native_configuration(bound['id'])['maxNumberOfRuns'],6)

    def test_hundred_configurations_round_trip_and_freeze_with_bounded_queue_payload(self):
        from jasmine_web.batch.policy import canonical, submission
        model=BrowserModel(self.model.releases)
        form=deepcopy(self.form)
        form['run_sets']=[dict(id=f'configuration-{i}',name=f'Policy {i}',model_args=dict(savingRate=i/10000)) for i in range(1,101)]
        form['baseline']='configuration-1'
        request=model.browser_configuration(self.resolved['dataset_id'],form)
        self.assertEqual(model.browser_form()['max_configurations'],100)
        exported=model.browser_export_yaml(self.resolved['dataset_id'],form)
        self.assertGreater(len(exported['text'].encode()),65536)
        imported=model.browser_import_yaml(exported['text'],dataset=self.resolved['dataset_id'],name='Import')
        self.assertEqual(imported['form']['run_sets'],request['configuration']['run_sets'])
        plan=model.experiment(self.resolved,request)
        frozen=submission(plan['label'],plan['model_digest'],plan['dataset_id'],plan['seed_plan'],plan['run_sets'],plan['baseline'])
        frozen['browser_settings']=model.browser_snapshot(request)
        self.assertEqual(len(frozen['run_sets']),100)
        self.assertGreater(len(canonical(frozen).encode()),262144)
        smaller=BrowserModel(self.model.releases,max_configurations=10)
        with self.assertRaises(DeploymentLimitError) as rejected:
            smaller.browser_configuration(self.resolved['dataset_id'],form)
        self.assertEqual(rejected.exception.supported_limit,'configurations')
        with self.assertRaises(ConfigurationError):smaller.experiment(self.resolved,request)
        # New admission settings never change already accepted execution units.
        run,_=smaller.bind_run(self.resolved,plan['run_sets'][-1],plan['seed_plan'])
        self.assertEqual(run['id'],'configuration-100')

    def test_form_covers_supported_model_fields_in_java_declaration_order(self):
        fields=self.model.browser_form()['fields']
        names=[field['id'] for field in fields]
        self.assertEqual(len(names),len(set(names)))
        self.assertEqual(set(names),set(MODEL_FIELDS))
        source=(Path(__file__).resolve().parents[2]/'src/main/java/simpaths/model/SimPathsModel.java').read_text()
        source=re.sub(r'/\*.*?\*/|//[^\n]*','',source,flags=re.S)
        declared=re.findall(r'\b(?:private|public|protected)\s+\w+\s+(\w+)\s*=',source)
        self.assertEqual(names,[name for name in declared if name in MODEL_FIELDS])
        # Presentation changes preserve every submitted model default.
        form=deepcopy(self.form)
        form['run_sets']=form['run_sets'][:1]
        form['run_sets'][0]['model_args']={field['id']:field['default'] for field in fields}
        request=self.model.browser_configuration(self.receipt['revision'],form)
        self.assertEqual(request['configuration']['run_sets'][0]['model_args'],
                         {key:field.default for key,field in MODEL_FIELDS.items()})

    def test_duplicate_cards_require_a_real_parameter_difference(self):
        form=deepcopy(self.form)
        form['run_sets'][1]['model_args']=form['run_sets'][0]['model_args']
        with self.assertRaisesRegex(ConfigurationError,'duplicate effective'):
            self.model.browser_configuration('dataset',form)

    def test_prepared_defaults_lock_year_and_population_without_paths(self):
        description=self.model.describe_dataset(self.resolved)
        self.assertEqual(description['values']['population'],20000)
        self.assertEqual(description['locked'],['start_year','population'])
        self.assertNotIn(str(self.path),str(description))
        with self.assertRaises(ArtifactError):
            self.model.describe_dataset({**self.resolved,'prepared_fingerprint':'0'*64})

    def test_local_retirement_requires_removal_and_preserves_results(self):
        old=list(sys.path)
        self.addCleanup(lambda:setattr(sys,'path',old))
        sys.path.insert(0,str(frontend_path()))
        from deploy.multirun.local_web import retire_finished
        from jasmine_web.batch.worker import AdmissionTiming
        timing = AdmissionTiming()
        root=self.fixture.root/'attempt'
        for name in ('request/source.csv','work/input/input.mv.db','work/output/run/input/input.mv.db',
                     'work/output/run/input/options.txt','work/output/run/csv/Person.csv','execution.log'):
            p=root/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text('retained evidence' if name.endswith(('Person.csv','options.txt','execution.log')) else 'temporary')
        queue=Mock(spec=['_connection','_lease','pool_id','backup_state'],backup_state=self.fixture.root)
        queue._connection.return_value.__enter__=Mock(return_value=Mock())
        queue._connection.return_value.__exit__=Mock(return_value=False)
        queue._connection.return_value.__enter__.return_value.execute.return_value.fetchall.return_value=[
            dict(id='example',execution_key='example',prepared=False)]
        executor=Mock()
        executor.workspace.return_value=root
        executor.cleanup.side_effect=RuntimeError('Unconfirmed stop')
        with self.assertRaises(RuntimeError):
            retire_finished(queue,executor,timing=timing)
        self.assertEqual(timing.failed_stages, {'finished_workspace_cleanup': 1})
        self.assertEqual(timing.counts['finished_workspace_retired'],0)
        self.assertTrue((root/'request/source.csv').exists())
        executor.cleanup.side_effect=None
        retire_finished(queue,executor,timing=timing)
        self.assertFalse((root/'request').exists())
        self.assertFalse((root/'work/input').exists())
        self.assertFalse((root/'work/output/run/input/input.mv.db').exists())
        for name in ('work/output/run/csv/Person.csv','work/output/run/input/options.txt','execution.log'):
            self.assertEqual((root/name).read_text(),'retained evidence')
        self.assertTrue((root/'payload-retired.json').exists())
        executor.cleanup.reset_mock()
        retire_finished(queue,executor,timing=timing)
        executor.cleanup.assert_not_called()
        self.assertEqual(timing.counts, dict(finished_attempt_rows=3,
            finished_workspace_retired=1, finished_workspace_already_retired=1))
        connection = queue._connection.return_value.__enter__.return_value
        connection.execute.side_effect = RuntimeError('private database detail')
        with self.assertRaises(RuntimeError):
            retire_finished(queue,executor,timing=timing)
        self.assertEqual(timing.failed_stages['finished_attempt_query'],1)
        executor.cleanup.assert_not_called()

    def test_old_preparation_cleanup_marker_removes_only_successful_upload_copies(self):
        old=list(sys.path)
        self.addCleanup(lambda:setattr(sys,'path',old))
        sys.path.insert(0,str(frontend_path()))
        from deploy.multirun.local_web import retire_finished
        root=self.fixture.root/'old-preparation'
        upload=root/'work/startup/uploads/population.csv'
        upload.parent.mkdir(parents=True)
        upload.write_text('disposable preparation copy')
        marker=root/'payload-retired.json'
        marker.write_text('{"temporary_inputs_removed":true,"outputs_retained":true}')
        diagnostic=root/'work/startup/preparation.log'
        diagnostic.write_text('private diagnostic')
        retained=self.fixture.root/'retained-artifact'
        retained.write_text('published dataset and original uploads are outside the attempt')
        row=dict(id='preparation',execution_key='preparation',prepared=True)
        queue=Mock(spec=['_connection','_lease','pool_id','backup_state'],backup_state=self.fixture.root)
        connection=Mock()
        queue._connection.return_value.__enter__=Mock(return_value=connection)
        queue._connection.return_value.__exit__=Mock(return_value=False)
        connection.execute.return_value.fetchall.return_value=[]
        executor=Mock()
        executor.workspace.return_value=root
        # Failed preparation retains its files for investigation.
        retire_finished(queue,executor)
        self.assertTrue(upload.exists())
        executor.cleanup.assert_not_called()
        connection.execute.return_value.fetchall.return_value=[row]
        executor.cleanup.side_effect=RuntimeError('Unconfirmed container removal')
        with self.assertRaises(RuntimeError):
            retire_finished(queue,executor)
        self.assertTrue(upload.exists())
        executor.cleanup.side_effect=None
        retire_finished(queue,executor)
        self.assertFalse(upload.parent.exists())
        self.assertEqual(diagnostic.read_text(),'private diagnostic')
        self.assertTrue(retained.exists())
        self.assertTrue(json.loads(marker.read_text())['preparation_uploads_removed'])
        executor.cleanup.reset_mock()
        retire_finished(queue,executor)
        executor.cleanup.assert_not_called()


if __name__=='__main__':
    unittest.main()
