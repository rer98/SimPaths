"""(C) Copyright 2026, by Ross Richardson

SimPaths-owned fields and descriptions for the generic MultiRun browser workflow.
The form exposes fixed configurations and a validated shared seed plan.

@author ross richardson
"""
from .artifacts import ArtifactError, fingerprint
from .configuration import normalise
from .prepare_inputs import POPULATION_FILENAME, UKMOD_BASE_SYSTEM_YEAR
from .prepared_dataset import FORMAT, INPUT_FORMAT, model_parameter_requirements
from .queue_adapter import read_prepared
from .schema import MODEL_FIELDS, OUTPUT_CONTRACT, SCHEMA_VERSION, SEED_PROFILE
from .submission_adapter import SubmissionModel
from .public_workbooks import public_workbooks
from .browser_yaml import BrowserYaml
from .browser_sweep import BrowserSweep
from .browser_copy import BrowserCopy
from .schema import COLLECTOR_FIELDS, REQUIRED_OUTPUT, ConfigurationError, DeploymentLimitError, Limits
from .workload_envelope import MAX_POPULATION, MAX_END_YEAR, validate_workload
from .vm_frontend import SITE


# Older Quick Start receipts identify the shipped schedule by its exact workbook
# contents. The year range alone cannot identify the policy files or tax years.
TRAINING_SCHEDULE_SHA256 = '0c647a4f8a8feb590cc343cb8c64fc7a6f66034e098e035d3e43423983d7b5ee'


class BrowserModel(BrowserYaml, BrowserSweep, BrowserCopy, SubmissionModel):
    def browser_release(self,key):
        value=self.releases[key]
        return dict(id=key,name=value.get('name','SimPaths UK — uploaded inputs'),
                    workbooks=list(public_workbooks(value['defaults'])),
                    availability=self.release_availability().get(key,'recovery'))

    def configuration_name(self, run):
        data = normalise(run['parameters']).as_dict()
        return next(item['name'] for item in data['run_sets'] if item['id'] == run['id'])

    def browser_form(self):
        repetition_word='repetition' if self.max_repetitions==1 else 'repetitions'
        max_simulations=min(self.max_configurations*self.max_repetitions,self.submission_limits.max_simulations)
        available=self.release_availability()
        return dict(title=SITE['name'], subtitle=SITE['subtitle'],
            max_configurations=self.max_configurations, configuration_ceiling=Limits().max_run_sets,
            max_repetitions=self.max_repetitions, max_yaml_bytes=Limits().max_bytes,
            yaml=True, sweeps=True, first_seed='606',first_seed_label='randomSeedIfFixed',
            releases=[self.browser_release(k) for k in self.releases if available.get(k)=='available'],
            common=[dict(id='population',label=COMMON_LABELS['population'],kind='int',default=20000,min=1,max=MAX_POPULATION),
                    dict(id='start_year',label=COMMON_LABELS['start_year'],kind='int',default=2019,min=2011,max=2024),
                    dict(id='end_year',label=COMMON_LABELS['end_year'],kind='int',default=2026,min=2011,max=MAX_END_YEAR)],
            fields=[dict(id=k,label=LABELS[k],kind=MODEL_FIELDS[k].kind,default=MODEL_FIELDS[k].default)
                    for k in MODEL_FIELD_ORDER],
            collector_fields=[dict(id=k,label=COLLECTOR_LABELS[k],kind=v.kind,default=v.default,
                locked=k in REQUIRED_OUTPUT) for k,v in COLLECTOR_FIELDS.items()],
            preparation=dict(year=2019, minimum_year=2011, maximum_year=2024,
                population_filename=POPULATION_FILENAME,
                help=f"Upload {POPULATION_FILENAME.format(year='YEAR')} with a four-digit year. "
                     'Select only the CSV matching the population first year. Upload the UKMOD text files. '
                     f'For base prices, include a UKMOD file with {UKMOD_BASE_SYSTEM_YEAR} in “Tax system year”. '
                     'The “Applies from” year can be different. Use each filename, policy start year and '
                     'UKMOD system year only once. Replacement parameter workbooks are optional.'),
            note='Configurations inherit the default input dataset, or use their own selected dataset. '
                 'Each configuration uses the same seed sequence, beginning at the selected first random seed and increasing by one. '
                 'Configurations can run in parallel when capacity is available. '
                 f'This deployment supports up to {self.max_repetitions} {repetition_word} per configuration. '
                 f'Experiments can contain up to {self.max_configurations} configurations and {max_simulations:,} simulations in total. '
                 'Completed configurations appear under My jobs → View results.')

    def browser_workbook(self, release, name):
        """Only public parameter defaults, never prepared/provider microdata."""
        if (type(release) is not str or release not in self.releases
                or self.release_availability().get(release) not in ('available','existing')):
            raise ArtifactError('Select an available model release')
        allowed = public_workbooks(self.releases[release]['defaults'])
        if name not in allowed:
            raise ArtifactError('Select an existing replacement parameter workbook')
        return allowed[name]

    def describe_dataset(self,resolved):
        result=self._describe_dataset(resolved)
        result['release_availability']=self.release_availability().get(result['model_release'],'recovery')
        return result

    def _describe_dataset(self, resolved):
        if resolved.get('state')=='pending':
            definition=resolved['definition'];model=definition['model'];year=model['selection']['year']
            return dict(id=resolved['dataset_id'],name=resolved.get('display_name') or 'Your pending UK inputs',
                model_release=model['release'].get('release'),
                values=dict(start_year=year,population=20000,end_year=2026),locked=['start_year'],
                inputs=dict(fingerprint=resolved['definition_hash'],comparison_state='pending',files={},
                    source_files={**model['release']['defaults'],**definition['uploads']},
                    population={k:v for k,v in definition['uploads'].items() if k.endswith('.csv')},
                    workbooks={**model['release']['defaults'],**{k:v for k,v in definition['uploads'].items() if k.endswith(('.xls','.xlsx'))}},
                    schedule=model['selection']['schedule']))
        receipt = read_prepared(resolved['location'])
        if receipt['sha256'] != resolved['prepared_fingerprint']:
            raise ArtifactError('Prepared dataset changed; ask the administrator to check it')
        identity = receipt['identity']
        training = identity['format'] == FORMAT
        if identity['format'] not in (FORMAT, INPUT_FORMAT):
            raise ArtifactError('Unsupported browser dataset')
        name = (f"UK training — {identity['population']:,} people" if training
                else f"Your prepared UK inputs — {identity['start_year']}")
        if 'public_training' in identity:
            from .public_training import NAME, is_public_receipt
            if not is_public_receipt(receipt):raise ArtifactError('Public training inputs need importer verification')
            name=NAME
        values = dict(start_year=identity['start_year'], population=identity.get('population',20000),
                      end_year=2026)
        fixed_model_args=model_parameter_requirements(receipt)
        schedule = identity.get('selection', {}).get('schedule')
        if training and identity['prepared']['EUROMODpolicySchedule.xlsx']['sha256'] == TRAINING_SCHEDULE_SHA256:
            schedule = [[f'uk_{year}_std.txt', str(year), str(year), ''] for year in range(2011, 2027)]
        release=identity.get('release',{}).get('id')
        if release is None:
            release=next((key for key,entry in self.releases.items()
                          if key in self.release_availability() and
                          (entry['identity']['model'] if 'identity' in entry else fingerprint(entry['jar']))==identity['model']),None)
        return dict(id=resolved['dataset_id'],name=resolved.get('display_name') or name,values=values,
                    model_release=release,
                    inputs=dict(fingerprint=receipt['sha256'],comparison_state='prepared',
                        files={k:v for k,v in identity['prepared'].items()
                               if k=='input.mv.db' or k.lower().endswith(('.xlsx','.xls'))},
                        population=identity['prepared'].get('input.mv.db'),
                        workbooks={k: v for k,v in identity['prepared'].items() if k.lower().endswith('.xlsx')},
                        schedule=schedule,
                        policy_years=identity.get('policy_years')),
                    locked=['start_year','population'] if training else ['start_year'],
                    **({'fixed_model_args':fixed_model_args} if fixed_model_args else {}))

    def browser_configuration(self, dataset, form):
        required = {'name','common','repetitions','run_sets','baseline','auto_retry'}
        if (not isinstance(form,dict) or not required <= set(form) or set(form) - required - {'first_seed','model_release'}
                or not isinstance(form['common'],dict) or set(form['common']) != {'population','start_year','end_year'}
                or not isinstance(form['run_sets'],list) or not form['run_sets']
                or type(form['repetitions']) is not int or form['repetitions'] < 1
                or type(form['auto_retry']) is not bool):
            raise ArtifactError(f'Supply the experiment fields, 1–{self.max_configurations} configurations and 1–{self.max_repetitions} repetitions')
        if len(form['run_sets']) > self.max_configurations:
            raise DeploymentLimitError('run_sets',f'this deployment supports at most {self.max_configurations} configurations','configurations')
        if form['repetitions'] > self.max_repetitions:
            raise DeploymentLimitError('seed_plan.repetitions',f'this deployment supports at most {self.max_repetitions} repetitions','repetitions')
        for run in form['run_sets']:
            if not isinstance(run,dict) or set(run) - {'id','name','model_args','collector_args','dataset_revision','common','generation'} or not {'id','name','model_args'} <= set(run):
                raise ArtifactError('Each configuration needs a name and model settings')
        release = form.get('model_release', next(iter(self.releases)))
        if type(release) is not str or release not in self.releases:
            raise ArtifactError('The configuration model release is unavailable on this service')
        if form['baseline'] is not None and (type(form['baseline']) is not str or form['baseline'] not in [r['id'] for r in form['run_sets']]):
            raise ArtifactError('Select a baseline from the experiment configurations')
        first_seed = form.get('first_seed', '606')
        seeds = (dict(mode='standard',profile=SEED_PROFILE) if first_seed == '606'
                 else dict(mode='starting_seed',first_seed=first_seed))
        configuration = dict(schema_version=SCHEMA_VERSION,model_release=release,
            dataset_revision=dataset,experiment=dict(name=form['name']),common=dict(country='UK',**form['common']),
            seed_plan=dict(**seeds,repetitions=form['repetitions']),
            run_sets=form['run_sets'],output_contract=OUTPUT_CONTRACT)
        canonical = normalise(configuration, limits=self.submission_limits).editable_configuration()
        for path, common in [('common', canonical['common'])] + [(f'run_sets[{i}].common', r['common'])
                for i,r in enumerate(canonical['run_sets']) if 'common' in r]:
            validate_workload(common,path)
        return dict(configuration=canonical,baseline=form['baseline'],auto_retry=form['auto_retry'])

    def browser_summary(self, request):
        data = normalise(request['configuration']).as_dict()
        runs = data['run_sets']
        different = [key for key in MODEL_FIELD_ORDER if len({str(r['model_args'][key]) for r in runs}) > 1]
        # Show all settings, including those identical across configurations, so
        # a review remains useful for a single configuration and default values.
        return dict(name=data['experiment']['name'],common=data['common'],
            configurations=[dict(id=r['id'],name=r['name'],settings=r['model_args'],
                collector=r['collector_args'],
                common=r.get('common',data['common']), dataset=r.get('dataset_revision',data['dataset_revision'])) for r in runs],
            different=different,auto_retry=request['auto_retry'])


# Presentation order follows SimPathsModel declarations, including supported
# fields without @GUIparameter. Keep it separate from the execution schema:
# changing presentation must not change frozen experiment identities/defaults.
MODEL_FIELD_ORDER = (
    'maxAge', 'fixTimeTrend', 'timeTrendStopsIn', 'timeTrendStopsInMonetaryProcesses',
    'savingRate',
    'initialisePotentialEarningsFromDatabase', 'useWeights', 'ignoreTargetsAtPopulationLoad',
    'projectMortality', 'alignPopulation', 'alignFertility',
    'alignInSchool', 'alignCohabitation', 'alignEmployment',
    'addRegressionStochasticComponent', 'fixRegressionStochasticComponent',
    'labourMarketCovid19On', 'projectFormalChildcare', 'donorPoolAveraging',
    'taxDonorUpratingByWage', 'projectSocialCare', 'flagSuppressChildcareCosts',
    'flagSuppressSocialCareCosts', 'flagDefaultToTimeSeriesAverages',
)


# Retain model-owned display mappings independently of execution/YAML identifiers.
# SingleRun displays source names. Earlier descriptive wording is retained in Git
# history and can be restored here without changing the form/renderer contract.
COMMON_LABELS = dict(population='popSize',start_year='startYear',end_year='endYear')
LABELS = {name:name for name in MODEL_FIELD_ORDER}
COLLECTOR_LABELS = {name:name for name in COLLECTOR_FIELDS}
