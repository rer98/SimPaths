"""(C) Copyright 2026, by Ross Richardson

Pinned Visualiser adapter: private VM aggregation, approved vocabulary and charts.
Own-input/public previews use upstream seed-paired multi-scenario calculations;
restricted provider results still require approved disclosure controls.
@author ross richardson
"""
from contextlib import ExitStack, contextmanager, nullcontext
from copy import copy
from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import tempfile
import time


class VisualiserBackend:
    supports_bounded_summary_retention=True
    supports_background_retention=True
    supports_retention_trace=True
    supports_retention_reuse=True
    supports_retention_scan_yield=True
    supports_parallel_seeds=True
    supports_source_ready=True
    # One <=64-MiB seed output, one atomic cache copy, <=64-MiB diagnostics
    # and bounded metadata. Existing/durable cache bytes are separate.
    summary_scratch_bytes=256*1024**2
    # Explicit public resources from the trusted application, never a public-dir
    # glob that could also expose bundled simulation data or server calculations.
    APPLICATION_ASSETS=frozenset({'index.html','visualiser.js','visualiser.css',
        'pmh_logo.png','UKRILogo.png','Interpreting-results.html','Interpreting-results.css',
        'citation.html','citation.css','funders.html','funders.css','SimPaths-logo-transparent.png'})

    def __init__(self, build, execution_root, *, public_datasets=(), memory_mib=1024,
                 summary_cache_root=None, summary_cache_bytes=2*1024**3,
                 summary_cache_entries=256):
        from jasmine_web.batch.results import open_output
        self.build=Path(build).resolve(strict=True)
        self.root=Path(execution_root)
        self.memory=memory_mib
        if memory_mib<256 or memory_mib>16384:
            raise ValueError('Visualiser memory must be 256–16384 MiB')
        self.node=shutil.which('node')
        if not self.node or not shutil.which('timeout'):
            raise ValueError('Visualiser processing requires Node and GNU timeout')
        version=subprocess.check_output([self.node,'--version'],text=True,timeout=10,
            env={'PATH':os.defpath,'LANG':'C.UTF-8'}).strip()
        if not re.fullmatch(r'v\d+\.\d+\.\d+',version) or int(version[1:].split('.')[0])<18:
            raise ValueError('Visualiser processing requires Node 18 or later')
        with open_output(self.build,'build.json') as source:
            manifest=json.loads(source.read(1024**2))
        if (manifest.get('format')!='simpaths.visualiser.build.v1' or
                manifest.get('mode') not in ('development-levels','development-paired')):
            raise ValueError('Use a reviewed development Visualiser build')
        if not re.fullmatch('[a-f0-9]{40}',manifest['revision']):
            raise ValueError('Invalid Visualiser revision')
        required={'index.html','visualiser.js','visualiser.css','runner.cjs','calculation.cjs'}
        if not required<=set(manifest['files']):
            raise ValueError('Incomplete Visualiser build')
        self.assets={}
        for name,digest in manifest['files'].items():
            if not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',name):
                raise ValueError('Invalid Visualiser asset')
            with open_output(self.build,name) as source:
                content=source.read(8*1024**2+1)
            if len(content)>8*1024**2 or hashlib.sha256(content).hexdigest()!=digest:
                raise ValueError('Visualiser build has changed')
            if (name in self.APPLICATION_ASSETS or
                    re.fullmatch(r'\d+\.visualiser\.js',name) or name.endswith('.LICENSE.txt')):
                self.assets[name]=content
        if 'Interpreting-results.html' in self.assets:
            self.assets['interpreting-results.html']=self.assets['Interpreting-results.html']
        self.manifest=manifest
        from .visualiser.browser_assets import retained_index
        self.retained_browser_files=retained_index(self.build)
        self.supports_summary_cache=(b'simpaths.visualiser.role-independent-metrics.v1'
                                     in (self.build/'runner.cjs').read_bytes())
        self.supports_file_outputs=b'if(request.outputs)' in (self.build/'runner.cjs').read_bytes()
        self.summary_cache=None
        self.source_checks=OrderedDict()
        self.source_check_mutex=threading.Lock()
        if summary_cache_root is not None:
            if not self.supports_summary_cache:
                raise ValueError('Summary reuse requires a reviewed build with role-independent metrics')
            from .visualiser_summary_cache import SummaryCache, SummaryPruneBusy
            self.prune_busy_errors=(SummaryPruneBusy,)
            self.summary_cache=SummaryCache(summary_cache_root, maximum_bytes=summary_cache_bytes,
                                            maximum_entries=summary_cache_entries,compression=True)
        from .visualiser_summary_holds import SummaryCapacityError
        self.supports_summary_retention=self.summary_cache is not None
        self.supports_summary_preparation=self.summary_cache is not None
        self.summary_retention_seconds=30*86400
        self.capacity_errors=(SummaryCapacityError,)
        self.paired=manifest['mode']=='development-paired'
        # Advertise a set only when the verified application bundle includes
        # its v2 reader. Older pinned builds still support the original pair.
        self.supports_selective_views=b'simpaths.visualiser.catalogue.v1' in self.assets['visualiser.js']
        self.supports_comparison_sets=self.supports_selective_views or b'simpaths.visualiser.v2' in self.assets['visualiser.js']
        self.public_datasets=frozenset(public_datasets)
        self.identity=dict(build=manifest,publication='own-and-public-preview-v1',
                           public_datasets=sorted(self.public_datasets),node=version,memory_mib=memory_mib)

        from .visualiser_editions import historical_editions
        calculators=[]
        for edition,prefix in historical_editions(manifest):
            if self.summary_cache and version==edition['node']:
                archived=copy(self)
                archived.manifest=dict(format=manifest['format'],mode='development-paired',
                    files=edition['files'],revision=edition['revision'])
                archived.identity=dict(self.identity,build=archived.manifest)
                archived.historical_revision=edition['revision']
                archived.archive_prefix=prefix
                calculators.append(archived)
        self.historical_calculators=tuple(calculators)

    def retained_browser_asset(self, digest, name):
        from jasmine_web.batch.results import open_output
        from .visualiser.browser_assets import MAX_BYTES
        for file in self.retained_browser_files.get(digest+'.'+name, ()):
            try:
                with open_output(file.parent,file.name) as stream:
                    body=stream.read(MAX_BYTES+1)
            except FileNotFoundError:
                continue
            if len(body)<=MAX_BYTES and hashlib.sha256(body).hexdigest()==digest:
                return body
        return None

    def in_workspace(self,work):
        """Give this worker an isolated copy of the matched historical Node modules."""
        if not getattr(self,'historical_revision',None):return self
        from jasmine_web.batch.results import open_output
        archived=copy(self)
        archived.build=Path(work)/'calculator'
        archived.build.mkdir(mode=0o700)
        for name,digest in self.manifest['files'].items():
            with open_output(self.build,self.archive_prefix+name) as source:
                content=source.read(8*1024**2+1)
            if hashlib.sha256(content).hexdigest()!=digest:
                raise ValueError('Historical calculator failed verification')
            (archived.build/name).write_bytes(content)
        return archived

    @staticmethod
    def calculation_identity(identity):
        """Presentation changes do not invalidate unchanged aggregate calculations.

        Current dataset grants and the public-training allowlist are checked on
        every read separately. Keep the calculation bytes, runtime and limits
        bound, including when reading publications from an older UI build.
        """
        build=identity.get('build',{})
        if build.get('format')!='simpaths.visualiser.build.v1':
            return identity
        files=build.get('files',{})
        if any(not re.fullmatch('[a-f0-9]{64}',str(files.get(name)))
               for name in ('runner.cjs','calculation.cjs')):
            return identity
        return {**{k:v for k,v in identity.items() if k not in ('build','public_datasets')},
                'calculation':dict(mode=build.get('mode'),
                    files={name:files[name] for name in ('runner.cjs','calculation.cjs')})}

    def prune_summaries(self, *, owner=None, configuration=None, unless_held=False):
        if self.summary_cache is None:
            return dict(entries=0,bytes=0)
        return self.summary_cache.prune(owner=owner,configuration=configuration,unless_held=unless_held)

    def prune_deleted_sources(self, sources):
        """The caller holds the corresponding publication locks through retirement."""
        if self.summary_cache is not None:
            # A backup can hold this lock throughout summary capture. Yield
            # before mutation so unrelated publications can use maintenance.
            return self.summary_cache.prune_deleted_sources(sources, blocking=False)

    def prune_source_summaries(self, *, owner, configuration, job, attempt, unless_held=False):
        """Retire one source without discarding another experiment's baseline."""
        if self.summary_cache is None:
            return dict(entries=0,bytes=0)
        return self.summary_cache.prune(owner=owner,configuration=configuration,job=job,
                                       attempt=attempt,unless_held=unless_held,blocking=False)

    def retain_summaries(self, owner, experiment, comparisons, *, owner_entries,check=None,wait_seconds=5,trace=None,background=False,scan_check=None):
        """Retain authorised dependency plans, independently of worker resources."""
        from .visualiser_summary_holds import scope
        if self.summary_cache is None:
            return dict(admitted=0,deferred=0)
        options = {} if trace is None else {'trace': trace}
        if background:
            options['background'] = True
            if scan_check is not None:
                options['scan_check'] = scan_check
        return self.summary_cache.holds.replace(owner,experiment,comparisons, **options,
            calculation=scope(dict(calculation={key:self.manifest['files'][key]
                for key in ('runner.cjs','calculation.cjs')},node=self.identity['node'])),
            owner_entries=min(owner_entries,self.summary_cache.maximum_entries),check=check,wait_seconds=wait_seconds)

    def summary_retention_experiments(self, *, background=False):
        if self.summary_cache is None:
            return []
        # Only entry contention can postpone background work. A failed
        # ledger read must never look like a successful empty inventory.
        with ExitStack() as guard:
            try:
                guard.enter_context(self.summary_cache._lock('.cache.lock', blocking=not background))
            except BlockingIOError:
                if background:
                    return None
                raise
            records=self.summary_cache.holds.load()
        return sorted({(r['owner'],r['experiment']) for r in records.values()})

    def storage_snapshot(self,*,read_only=False,running=False):
        """Bounded numeric occupancy and missing-summary promises, without paths."""
        cache=self.summary_cache
        if cache is None:
            return dict(bytes=0,entries=0,maximum_bytes=0,maximum_entries=1,
                        promised_bytes=0,promised_entries=0,deferred=0)
        with (cache.running_snapshot_lock() if running else cache._lock('.cache.lock')):
            entries=cache._storage_entries(read_only=read_only);holds=cache.holds.load()
            promised,count,_=cache.holds.occupancy(holds,entries)
            return dict(bytes=sum(e[2] for e in entries),entries=len(entries),
                maximum_bytes=cache.maximum_bytes,maximum_entries=cache.maximum_entries,
                promised_bytes=promised,promised_entries=count,
                deferred=sum(not record['admitted'] for record in holds.values()))

    def storage_readonly_snapshot(self):
        """Alert observations never remove interrupted files or update history."""
        return VisualiserBackend.storage_snapshot(self,read_only=True)

    def running_storage_snapshot(self):
        """An over-budget worker may already hold a source proof inside the summary cache."""
        return VisualiserBackend.storage_snapshot(self,read_only=True,running=True)

    def check_summary_dependencies(self, selection):
        """Reject deferred comparisons before catalogue/source hash passes."""
        if self.summary_cache is None:
            return
        with self.summary_cache._lock('.cache.lock'):
            records=self.summary_cache.holds.load()
            for job in selection['jobs']:
                for repetition in job['repetitions']:
                    identity=dict(owner=selection['owner'],configuration=job['configuration'],
                        seed=str(repetition['seed']),execution={k:job[k] for k in ('job','attempt')},
                        calculation={k:self.manifest['files'][k] for k in ('runner.cjs','calculation.cjs')},
                        node=self.identity['node'])
                    self.summary_cache.holds.require_admitted(identity,records)

    def _summary_identity(self, source, run, inputs):
        """Selection role and display names never identify scientific summaries."""
        configuration=source['configuration']
        owner=source.get('owner')
        if not isinstance(owner,str) or not owner or len(owner)>256:
            raise ValueError('Private summary reuse requires the verified owner identity')
        selected=source.get('identity',{})
        return dict(owner=owner,configuration=configuration['id'],seed=str(run['seed']),
                    model=configuration['model'],dataset=configuration['dataset'],
                    prepared=configuration.get('prepared_fingerprint'),
                    execution={key:selected[key] for key in ('job','attempt','execution_key','prepared')
                               if key in selected},
                    files=[{key:item[key] for key in ('path','bytes','sha256')} for item in inputs],
                    calculation={key:self.manifest['files'][key] for key in ('runner.cjs','calculation.cjs')},
                    node=self.identity['node'])

    @staticmethod
    def _summary_inputs(source, run):
        selected=[f for f in source['files'] if f['name'].startswith(run['folder']+'/csv/')]
        def one(kind):
            files=[f for f in selected if kind in Path(f['name']).name.lower()]
            if len(files)!=1:raise ValueError('Need one person and benefit file per run')
            return files[0]
        return [one('person'),one('benefit')]

    def _summary_deadline(self, configuration):
        from datetime import datetime
        retained=configuration.get('summary_retention')
        if retained is not None:
            from jasmine_web.batch.visualiser_sources import SummaryCalculationMismatch, validate_retention
            _,deadline=validate_retention(retained)
            if retained['backend']!=self.calculation_identity(self.identity):
                raise SummaryCalculationMismatch()
            return deadline
        window=configuration.get('summary_legacy_seconds',self.summary_retention_seconds)
        if type(window) not in (int,float) or not 0<window<=365*86400:
            raise ValueError('Invalid legacy summary retention window')
        deadline=datetime.fromisoformat(configuration['completed_at']).timestamp()+window
        promised=configuration.get('summary_expires_at')
        if promised is not None:
            if isinstance(promised,str):promised=datetime.fromisoformat(promised).timestamp()
            if type(promised) not in (int,float) or not math.isfinite(promised):
                raise ValueError('Invalid retained summary deadline')
            deadline=min(deadline,promised)
        if not math.isfinite(deadline):raise ValueError('Invalid retained summary deadline')
        return deadline

    @contextmanager
    def preserve_summary_sources(self, owner, experiment, plans, *, owner_entries, check=None, qualification=False,
                                 before_admission=None):
        """Protect exact complete canonical seed sets through dependent commits.

        All content hashes are checked before any promise is admitted. This
        worker-only operation never parses raw data or resets a fixed deadline.
        Qualified installation may explicitly extend a reviewed legacy promise;
        ordinary workers leave `qualification` false.
        """
        from .visualiser_summary_cache import canonical
        from .visualiser_summary_holds import scope,digest
        from jasmine_web.batch.visualiser_sources import validate_retention
        cache=self.summary_cache
        if (cache is None or not isinstance(plans,list) or not plans
                or len(plans)>100 or type(qualification) is not bool):
            raise ValueError('Require complete retained summary sources')
        identities=[];comparisons=[];deadlines=[]
        for plan in plans:
            identity=plan['identity'];source=dict(plan['source'],owner=owner,identity=identity)
            configuration=source['configuration'];retained=configuration['summary_retention']
            protected_at,expires_at=validate_retention(retained)
            self._require_summary_lifetime(configuration)
            runs=configuration['runs']
            if (identity.get('configuration')!=configuration['id'] or not isinstance(runs,list)
                    or not 1<=len(runs)<=100 or len({str(run['seed']) for run in runs})!=len(runs)
                    or [str(run['seed']) for run in runs]!=[str(run['seed']) for run in identity['repetitions']]):
                raise ValueError('Retained summary source seeds changed')
            identities.extend(self._summary_identity(source,run,self._summary_inputs(source,run)) for run in runs)
            hold_key=['retained',identity['job'],identity['attempt']]
            if plan.get('additional_calculation'):
                hold_key.append(scope(identities[-1]))
            comparisons.append(dict(comparison='source-retained:'+hashlib.sha256(canonical(hold_key)).hexdigest(),
                created_at=protected_at,expires_at=expires_at,configurations=[dict(configuration=configuration['id'],
                    job=identity['job'],attempt=identity['attempt'],seeds=[str(run['seed']) for run in runs])]))
            deadlines.append(expires_at)
        with cache._lock('.cache.lock',check=check):
            # Admission can commit just before a controller/SQL failure. Reuse
            # that exact first deadline on retry, never a newly calculated one.
            existing=cache.holds.load()
            for plan,comparison in zip(plans,comparisons):
                key=digest([owner,experiment,comparison['comparison']])
                previous=existing.get(key)
                if previous is not None and not plan.get('established',True) and not qualification:
                    if (previous['scope']!=scope(identities[0])
                            or previous['configurations']!=comparison['configurations']):
                        raise ValueError('The admitted source guarantee changed')
                    comparison.update(created_at=previous['created_at'],expires_at=previous['expires_at'])
                    from datetime import datetime,timezone
                    plan['source']['configuration']['summary_retention'].update(
                        protected_at=datetime.fromtimestamp(previous['created_at'],timezone.utc).isoformat(),
                        expires_at=datetime.fromtimestamp(previous['expires_at'],timezone.utc).isoformat())
            proof=cache._verify_retained_locked(identities,require_held=False,check=check)
            # Start a new policy's clock only after its entire seed set has
            # passed verification. Legacy or crash-recovered dates stay fixed.
            for plan,comparison in zip(plans,comparisons):
                key=digest([owner,experiment,comparison['comparison']])
                if plan.get('anchor_on_protection') and key not in existing and not plan.get('established',True):
                    from datetime import datetime,timezone
                    window=comparison['expires_at']-comparison['created_at']
                    protected_at=time.time();expires_at=protected_at+window
                    comparison.update(created_at=protected_at,expires_at=expires_at)
                    plan['source']['configuration']['summary_retention'].update(
                        protected_at=datetime.fromtimestamp(protected_at,timezone.utc).isoformat(),
                        expires_at=datetime.fromtimestamp(expires_at,timezone.utc).isoformat())
                    # SQL and filesystem holds use the same microsecond clock.
                    comparison.update(created_at=datetime.fromisoformat(plan['source']['configuration']['summary_retention']['protected_at']).timestamp(),
                        expires_at=datetime.fromisoformat(plan['source']['configuration']['summary_retention']['expires_at']).timestamp())
            deadlines=[comparison['expires_at'] for comparison in comparisons]
            actual=cache.holds.preserve_many(owner,experiment,comparisons,calculation=scope(identities[0]),
                owner_entries=min(owner_entries,cache.maximum_entries),qualification=qualification,
                before_save=before_admission)
            if actual!=deadlines:raise ValueError('Canonical summary deadline changed')
            if check is not None:check()
            for plan in plans:self._require_summary_lifetime(plan['source']['configuration'])
            entries=cache._entries(read_only=True);holds=cache.holds.load()
            promised,count,_=cache.holds.occupancy(holds,entries)
            snapshot=dict(bytes=sum(e[2] for e in entries),entries=len(entries),
                maximum_bytes=cache.maximum_bytes,maximum_entries=cache.maximum_entries,
                promised_bytes=promised,promised_entries=count,
                deferred=sum(not r['admitted'] for r in holds.values()))
            yield dict(configurations=len(plans),expires_at=min(deadlines),storage_snapshot=snapshot,**proof)

    def _require_summary_lifetime(self, configuration):
        if self.summary_cache is None or self._summary_deadline(configuration)<=time.time():
            raise ValueError('Retained intermediate summaries have expired')

    def verify_retained_summaries(self, sources, *, checkpoint=None):
        """Verify raw retirement preserves all authorised compatible seed summaries.

        Front supplies its locked, currently authorised processing sources with
        owner and immutable execution identity attached. Verification uses stored
        catalogue descriptors after raw deletion too, and cannot prepare missing
        summaries or extend the original completion-based retention deadline.
        Physical deletion requires the preserve_source_summaries context below.
        """
        if self.summary_cache is None:
            raise ValueError('Private retained summaries are unavailable')
        if not isinstance(sources, list) or not sources:
            raise ValueError('Retained summary verification requires sources')
        identities=[]
        for source in sources:
            configuration=source['configuration']
            self._require_summary_lifetime(configuration)
            runs=configuration['runs']
            if (not isinstance(runs,list) or not 1<=len(runs)<=100
                    or len({str(run['seed']) for run in runs})!=len(runs)):
                raise ValueError('Retained summary verification requires distinct seeds')
            identities.extend(self._summary_identity(source,run,self._summary_inputs(source,run)) for run in runs)
        result=self.summary_cache.verify_retained(identities,check=checkpoint)
        for source in sources:
            self._require_summary_lifetime(source['configuration'])
        return dict(configurations=len(sources),**result)

    @contextmanager
    def preserve_source_summaries(self, owner, experiment, identity, source, *,
                                  created_at, expires_at, owner_entries, check=None):
        """Keep all exact source summaries locked through physical raw deletion.

        Front holds its retention and source-output locks, supplies a currently
        authorised catalogue and freezes the returned original expiry in SQL.
        This operation never parses CSVs or creates missing scientific summaries.
        """
        from .visualiser_summary_cache import canonical
        from .visualiser_summary_holds import scope
        cache=self.summary_cache
        if cache is None:raise ValueError('Private retained summaries are unavailable')
        selected=dict(source,owner=owner,identity=identity)
        configuration=selected['configuration']
        if identity.get('configuration')!=configuration['id']:
            raise ValueError('Retained summary source identity changed')
        self._require_summary_lifetime(configuration)
        runs=configuration['runs']
        if (not isinstance(runs,list) or not 1<=len(runs)<=100
                or len({str(run['seed']) for run in runs})!=len(runs)
                or [str(run['seed']) for run in runs]!=[str(run['seed']) for run in identity['repetitions']]):
            raise ValueError('Retained summary source seeds changed')
        identities=[self._summary_identity(selected,run,self._summary_inputs(selected,run)) for run in runs]
        comparison=dict(comparison=hashlib.sha256(canonical(['retained',identity['job']])).hexdigest(),
            created_at=created_at,expires_at=min(expires_at,self._summary_deadline(configuration)),
            configurations=[dict(configuration=configuration['id'],job=identity['job'],
                attempt=identity['attempt'],seeds=[str(run['seed']) for run in runs])])
        with cache._lock('.cache.lock',check=check):
            result=cache._verify_retained_locked(identities,require_held=False,check=check)
            if check is not None:check()
            deadline=cache.holds.preserve(owner,experiment,comparison,calculation=scope(identities[0]),
                                         owner_entries=min(owner_entries,cache.maximum_entries))
            if check is not None:check()
            self._require_summary_lifetime(configuration)
            if deadline<=time.time():raise ValueError('Retained intermediate summaries have expired')
            yield dict(configurations=1,expires_at=deadline,**result)

    def allowed(self,origins,owner):
        return bool(origins) and all(origin==['user',owner] or
            len(origin)==2 and origin[0]=='provider' and origin[1] in self.public_datasets
            for origin in origins)

    def _verify_code(self):
        from jasmine_web.batch.results import verified_file
        for name in ('runner.cjs','calculation.cjs'):
            file=self.build/name
            with verified_file(self.build,dict(path=name,bytes=file.stat().st_size,
                                              sha256=self.manifest['files'][name])):
                pass

    @contextmanager
    def _verified_source(self, entry, *, check=None):
        """Reuse a successful hash only for the exact unchanged open file.

        Metadata is held in bounded process memory, never trusted from disk or
        browser input. Replacement, size, modification/change time, expected
        hash or inode changes require a fresh hash. Restart starts empty.
        """
        from jasmine_web.batch.results import open_output, OutputUnavailable
        checkpoint=check or (lambda:None)
        checkpoint()
        if self.summary_cache is None and check is None:
            from jasmine_web.batch.results import verified_file
            with verified_file(self.root,entry) as source:
                yield source
            return
        with open_output(self.root,entry['path']) as source:
            def stamp():
                info=os.fstat(source.fileno())
                if info.st_size!=entry['bytes'] or info.st_nlink!=1:
                    raise OutputUnavailable()
                return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns)
            initial=stamp()
            key=(entry['sha256'],initial)
            with self.source_check_mutex:
                known=self.summary_cache is not None and key in self.source_checks
                if known:self.source_checks.move_to_end(key)
            if not known:
                digest=hashlib.sha256()
                while chunk:=source.read(1024**2):
                    checkpoint();digest.update(chunk)
                if stamp()!=initial or digest.hexdigest()!=entry['sha256']:
                    raise OutputUnavailable()
                if self.summary_cache is not None:
                    with self.source_check_mutex:
                        self.source_checks[key]=True
                        self.source_checks.move_to_end(key)
                        while len(self.source_checks)>4096:self.source_checks.popitem(last=False)
            source.seek(0)
            yield source
            if stamp()!=initial:
                raise OutputUnavailable()

    def process(self,sources,work,command,progress,*,comparison_set=False,seed_workers=1,resource_budget=None,
                source_ready=None):
        """Dictionary compatibility for calculation tests and trusted tooling."""
        from jasmine_web.batch.visualiser import artifact
        files=self.process_files(sources,work,command,progress,comparison_set=comparison_set,
                                 seed_workers=seed_workers,resource_budget=resource_budget,source_ready=source_ready)
        result=dict(comparison_available=files.comparison_available,notice=files.notice)
        if comparison_set:
            result['series']=[dict(configuration=c['configuration']['id'],rows=artifact(path))
                              for c,path in zip(sources,files.paths)]
        else:
            result['rows']=artifact(files.paths[0])
        return result

    def prepare_summaries(self,sources,work,command,progress,*,resource_budget,source_ready=None):
        """Create protected seed summaries without allocating a chart publication.

        The caller admits the scratch contract through the shared disk broker,
        retains summary dependencies, holds authorised sources, and supplies the
        same finite cancellable CPU/RAM scope as ordinary preparation. This
        method reads raw files in place and never removes raw output. It makes
        no change to the pinned scientific calculations.

        One seed runs at a time. The reviewed runner checks its 64-MiB result
        bound before writing; the cache makes one bounded atomic copy. The
        workspace copy is removed before the next seed, so its peak does not
        scale with repetitions. The shared cache and its promises are separate
        from this scratch contract. A kernel quota on the caller's workspace
        and bounded command diagnostics must enforce the admitted allowance.
        """
        from jasmine_web.batch.policy import Resources
        if not self.supports_summary_preparation or self.summary_cache is None:
            raise ValueError('Protected summary preparation is unavailable')
        if (not isinstance(resource_budget,Resources) or resource_budget.cpu_millis<1000
                or resource_budget.memory_mib<1280
                or resource_budget.storage_mib*1024**2<self.summary_scratch_bytes):
            raise ValueError('Summary preparation requires an admitted finite scratch budget')
        if not isinstance(sources,list) or not 1<=len(sources)<=100:
            raise ValueError('Summary preparation requires bounded authorised sources')
        self._verify_code()
        # Validate every source and its protected dependency before raw parsing.
        identities=[]
        for source in sources:
            configuration=source['configuration']
            self._require_summary_lifetime(configuration)
            runs=configuration['runs']
            if (not isinstance(runs,list) or not 1<=len(runs)<=100
                    or len({str(run['seed']) for run in runs})!=len(runs)):
                raise ValueError('Summary preparation requires distinct bounded seeds')
            selected=[self._summary_identity(source,run,self._summary_inputs(source,run)) for run in runs]
            with self.summary_cache._lock('.cache.lock',check=getattr(command,'check',None)):
                records=self.summary_cache.holds.load()
                for identity in selected:
                    if not self.summary_cache.holds.require_admitted(identity,records):
                        from .visualiser_summary_holds import SummaryCapacityError
                        raise SummaryCapacityError('Every compact summary seed requires a protected storage promise')
            identities.append(selected)
        heap=max(128,resource_budget.memory_mib-1024)
        completed=0
        with tempfile.TemporaryDirectory(prefix='.summary-stage-',dir=work) as directory:
            output=Path(directory)/'seed.json'
            request=output.with_suffix('.request.json')
            for source,selected in zip(sources,identities):
                for run,identity in zip(source['configuration']['runs'],selected):
                    with self.summary_cache._lock('.cache.lock',check=getattr(command,'check',None)):
                        if not self.summary_cache.holds.require_admitted(identity):
                            from .visualiser_summary_holds import SummaryCapacityError
                            raise SummaryCapacityError('The compact summary storage promise is no longer available')
                    try:
                        self._seed(source,run,output,'baseline',command,heap)
                    finally:
                        output.unlink(missing_ok=True)
                        output.with_name(output.name+'.pending').unlink(missing_ok=True)
                        request.unlink(missing_ok=True)
                    completed+=1
                    progress(completed)
                # Hash all exact entries under the cache lock and check their
                # live holds again. A callback cannot turn a partial seed set
                # into authority to retire raw output.
                check=getattr(command,'check',None)
                if check is not None:check()
                self.verify_retained_summaries([source],checkpoint=getattr(command,'checkpoint',None))
                if check is not None:check()
                if source_ready is not None:source_ready(str(source['identity']['job']))
        return dict(configurations=len(sources),seeds=completed)

    def _seed(self,configuration,run,output,role,command,heap):
        """One immutable run request; its files and descriptors are never shared."""
        from jasmine_web.batch.local_executor import atomic_json
        check=getattr(command,'check',None)
        if check is not None:check()
        config=configuration['configuration']
        inputs=self._summary_inputs(configuration,run)
        identity=self._summary_identity(configuration,run,inputs) if self.summary_cache is not None else None
        if self.summary_cache is not None:self.summary_cache.preflight_entry(identity)
        with ExitStack() as stack:
            retained=configuration.get('retained_only',False) or bool(getattr(self,'historical_revision',None))
            if getattr(self,'historical_revision',None) and not config.get('summary_retention'):
                raise ValueError('Historical preparation requires a protected summary')
            if retained:
                self._require_summary_lifetime(config)
            descriptors=[] if retained else [stack.enter_context(self._verified_source(item,check=check)) for item in inputs]
            before=[os.fstat(f.fileno()) for f in descriptors]
            cached=(self.summary_cache.entry(identity,check=check,checkpoint=getattr(command,'checkpoint',None))
                    if self.summary_cache is not None else nullcontext(None))
            with cached as entry:
                cache_hit=entry is not None and entry.restore(output)
                review=getattr(command,'performance',lambda *a,**k:None)
                review('cache',hits=int(cache_hit),misses=int(not cache_hit),
                    input_bytes=sum(item['bytes'] for item in inputs),job=configuration.get('identity',{}).get('job'))
                if not cache_hit:
                    if retained:
                        raise ValueError('Retained summaries are unavailable; expired raw output cannot be reparsed')
                    request=output.with_suffix('.request.json')
                    atomic_json(request,dict(operation='run',person_fd=descriptors[0].fileno(),benefit_fd=descriptors[1].fileno(),
                        role='baseline' if entry is not None else role,run=run['seed'],output=str(output)))
                    measured=entry.raw_processing(sum(item['bytes'] for item in inputs)) if entry is not None else nullcontext()
                    with measured:
                        measured_start=time.monotonic_ns()
                        command([self.node,'--max-old-space-size='+str(heap),str(self.build/'runner.cjs'),str(request)],
                                pass_fds=tuple(f.fileno() for f in descriptors))
                        self._unchanged(before,descriptors)
                        review('cache',raw_completed=1,raw_elapsed_ns=time.monotonic_ns()-measured_start,
                            job=configuration.get('identity',{}).get('job'))
                    if entry is not None:entry.publish(output)
            self._unchanged(before,descriptors)
        return dict(path=str(output),role=role,seed=str(run['seed']),canonical=True) if self.summary_cache is not None else str(output)

    @staticmethod
    def _unchanged(before,descriptors):
        from jasmine_web.batch.results import OutputUnavailable
        for initial,source in zip(before,descriptors):
            after=os.fstat(source.fileno())
            if (initial.st_size,initial.st_mtime_ns,initial.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns):
                raise OutputUnavailable()

    def _seeds(self,tasks,command,progress,workers,heap,source_ready=None):
        """Bound submissions, retain run order, report completion on the caller."""
        remaining=Counter(id(task[0]) for task in tasks)
        def completed(index):
            source=tasks[index][0];remaining[id(source)]-=1
            if remaining[id(source)]==0 and source_ready is not None:
                source_ready(str(source['identity']['job']))
        if workers==1:
            result=[]
            for index,task in enumerate(tasks):
                result.append(self._seed(*task,command,heap));progress(len(result));completed(index)
            return result
        executor=ThreadPoolExecutor(max_workers=workers,thread_name_prefix='visualiser-seed')
        pending={};next_task=0;done_count=0;result=[None]*len(tasks)
        try:
            while next_task<len(tasks) or pending:
                command.check()
                while next_task<len(tasks) and len(pending)<workers:
                    pending[executor.submit(self._seed,*tasks[next_task],command,heap)]=next_task;next_task+=1
                ready,_=wait(pending,timeout=.1,return_when=FIRST_COMPLETED)
                for future in ready:
                    index=pending.pop(future);result[index]=future.result()
                    done_count+=1;progress(done_count);completed(index)
            return result
        except BaseException:
            command.abort()
            raise
        finally:
            # Joining includes workers hashing inputs or waiting on a seed
            # cache lock. Their cooperative checks observe command.abort().
            executor.shutdown(wait=True,cancel_futures=True)

    def process_files(self,sources,work,command,progress,*,comparison_set=False,seed_workers=1,resource_budget=None,
                      source_ready=None):
        """Leave bounded JSON rows private for the platform's aggregate helper."""
        from jasmine_web.batch.aggregate_io import AggregateFiles
        from jasmine_web.batch.local_executor import atomic_json
        from jasmine_web.batch.policy import Resources
        if type(seed_workers) is not int or not 1<=seed_workers<=2:
            raise ValueError('Use one or two seed workers')
        if resource_budget is not None and not isinstance(resource_budget,Resources):
            raise ValueError('Use an admitted preparation resource budget')
        if seed_workers>1 and (not isinstance(resource_budget,Resources) or
                resource_budget.cpu_millis<2000 or resource_budget.memory_mib<5120 or
                not getattr(command,'parallel_safe',False) or not callable(getattr(command,'check',None))
                or not callable(getattr(command,'abort',None))):
            raise ValueError('Parallel seeds require an admitted 5 GiB / 2-vCPU group and cancellable commands')
        heap=max(128,self.memory-256) if resource_budget is None else max(128,resource_budget.memory_mib//seed_workers-1024)
        if comparison_set and not self.supports_comparison_sets:
            raise ValueError('This Visualiser build supports single/pair results only')
        self._verify_code()
        groups=[];tasks=[];series=[]
        for configuration_index,configuration in enumerate(sources):
            config=configuration['configuration']
            role=('baseline' if configuration_index==0 else 'scenario_'+str(configuration_index)) if comparison_set and self.paired else config['role'].lower()
            for index,run in enumerate(config['runs']):
                output=work/('configuration-'+str(configuration_index)+'-run-'+str(index)+'.json')
                tasks.append((configuration,run,output,role))
        prepared=self._seeds(tasks,command,progress,min(seed_workers,len(tasks)) if tasks else 1,heap,source_ready)
        getattr(command,'performance',lambda *a,**k:None)('comparisons',completed=len(prepared))
        offset=0
        for configuration_index,configuration in enumerate(sources):
            count=len(configuration['configuration']['runs'])
            configuration_metrics=prepared[offset:offset+count];offset+=count;groups.append(configuration_metrics)
            if comparison_set:
                output=work/('configuration-'+str(configuration_index)+'-aggregate.json')
                if not self.paired:
                    # Retained older builds aggregate one alternative at a time.
                    atomic_json(work/'request.json',dict(operation='aggregate',metrics=configuration_metrics,output=str(output)))
                    command([self.node,'--max-old-space-size='+str(heap),
                             str(self.build/'runner.cjs'),str(work/'request.json')])
                series.append(output)
        notice='Development preview using Visualiser revision '+self.manifest['revision'][:12]+(
            '. Policy impacts and uncertainty use runs with matching random seeds.' if self.paired else
            '. Baseline and scenario levels are shown. Paired impact calculations will use the updated Visualiser release.')
        if getattr(self,'historical_revision',None):
            notice='Historical Visualiser calculator '+self.historical_revision[:12]+'. '+notice
        if comparison_set:
            if self.paired:
                # Accumulator memory scales with one baseline/alternative pair,
                # independent of the number of alternatives in the experiment.
                # The first pair writes the common baseline; later pairs only
                # write their alternative. Scientific calculations are unchanged.
                for index in range(1,max(2,len(groups))):
                    metrics=groups[0]+(groups[index] if index<len(groups) else [])
                    outputs=([dict(path=str(series[0]),role='baseline')] if index==1 else [])
                    if index<len(groups):
                        outputs.append(dict(path=str(series[index]),role='scenario_'+str(index)))
                    atomic_json(work/'request.json',dict(operation='aggregate',metrics=metrics,outputs=outputs))
                    command([self.node,'--max-old-space-size='+str(heap),
                             str(self.build/'runner.cjs'),str(work/'request.json')])
            return AggregateFiles(tuple(series),notice,comparison_available=self.paired)
        output=work/'aggregate.json'
        request=dict(operation='aggregate',metrics=[m for group in groups for m in group])
        if len(sources)==1 and self.supports_file_outputs:
            # Reuse the pinned runner's larger bounded per-configuration route.
            # Its legacy single-file route has a fixed 16 MiB ceiling, even
            # when the platform admits a larger long-horizon publication.
            request['outputs']=[dict(path=str(output),role=sources[0]['configuration']['role'].lower())]
        else:request['output']=str(output)
        atomic_json(work/'request.json',request)
        command([self.node,'--max-old-space-size='+str(heap),
                 str(self.build/'runner.cjs'),str(work/'request.json')])
        return AggregateFiles((output,),notice,comparison_available=self.paired and len(sources)>1)
