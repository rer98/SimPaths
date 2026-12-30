"""(C) Copyright 2026, by Ross Richardson

Shared MultiRun registry and supervised application for laptop and native VM hosts.
Authentication delivery, origin and resource policy are supplied by the launcher.
@author ross richardson
"""
import asyncio
from contextlib import asynccontextmanager, nullcontext
from dataclasses import asdict
import json
import os
from pathlib import Path
import signal
import threading
import time
from functools import wraps

from .browser_model import BrowserModel
from .local_web import configuration_runtime, frozen_release, register_training, retire_finished
from .submission_adapter import DispatchAdapter, PreparationAdapter
from jasmine_web.async_cleanup import finish_before_cancelling
from jasmine_web.batch.access import Access
from jasmine_web.batch.attempt_cleanup import AttemptCleanup
from jasmine_web.batch.completion_notifications import CompletionNotifications
from jasmine_web.batch.datasets import Datasets
from jasmine_web.batch.docker_executor import DockerExecutor, DockerCLI
from jasmine_web.batch.local_database import private_directory, secret_file
from jasmine_web.batch.local_executor import atomic_json
from jasmine_web.batch.notifications import Notifications, smtp_sender
from jasmine_web.batch.output_management import OutputManagement
from jasmine_web.batch.policy import Policy, Resources
from jasmine_web.batch.preparation import Preparations
from jasmine_web.batch.results import Results
from jasmine_web.batch.retention import Retention
from jasmine_web.batch.storage import Storage
from jasmine_web.batch.submission_service import Submissions
from jasmine_web.batch.worker import AdmissionTiming, Worker


# Revisit routine cleanup during idle polling and sustained admissions.
DISPATCH_HOUSEKEEPING_SECONDS = 60


class DispatcherHealth:
    """Keep website readiness independent of brief lock waits after startup."""
    sample_seconds = 60
    stall_seconds = 600

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.web = (False, 'Dispatcher is starting.')
        self._probe_log = {}
        self._probe_lock = threading.Lock()
        self._resume_on_poll = False
        self._resumed = False
        self.lock = threading.Lock()
        self.last_progress = clock()
        self.checked = None
        self.waiting = None
        self.since = None
        self.confirmed = False
        self.unknown = False

    def progress(self):
        with self.lock:
            self.last_progress = self.clock()
            self.waiting = self.since = None
            self.confirmed = self.unknown = False

    def completed_pass(self):
        self._resume_on_poll = self._resumed = False
        self.web = (True, '')

    def polled(self):
        # A completed worker poll includes a fresh queue.recover transaction.
        # Every readiness request still checks a separate database connection.
        if self._resume_on_poll:
            self._resume_on_poll = False
            self._resumed = True
            self.web = (True, 'The scheduler is recovering after a database connection timeout.')

    def failed(self, error):
        try:
            from psycopg.errors import ConnectionTimeout
        except ImportError:
            self._resume_on_poll = False
        else:
            self._resume_on_poll = (isinstance(error, ConnectionTimeout)
                                    and self.web[0] and not self._resumed)
        if getattr(error, 'sqlstate', None) == '55P03':
            self.web = (self.web[0], 'The scheduler is retrying a database lock. Submitted jobs remain recorded.')
        else:
            self.web = (False, 'The service is recovering. Your submitted jobs remain recorded.')

    def _probe_event(self, outcome, elapsed):
        # Only fixed categories and durations reach the private journal.
        # Limit repeated failures without taking the dispatcher's progress lock.
        try:
            now = self.clock()
            with self._probe_lock:
                previous, repeats = self._probe_log.get(outcome, (None, 0))
                if previous is not None and now - previous < 60:
                    self._probe_log[outcome] = previous, repeats + 1
                    return
                self._probe_log[outcome] = now, 0
            event = dict(outcome=outcome, suppressed=repeats,
                         elapsed_ms={key:round(value*1000, 2) for key,value in elapsed.items()})
            print('multirun_readiness ' + json.dumps(event, separators=(',', ':')), flush=True)
        except Exception:
            # Diagnostics must not change a readiness decision.
            pass

    def readiness(self, queue, stop):
        can_serve, message = self.web
        if can_serve and not stop.is_set():
            elapsed = {}
            phase = 'open_and_setup'
            start = self.clock()
            try:
                with queue._connection(readiness=True) as connection:
                    now = self.clock()
                    elapsed[phase] = now - start
                    phase, start = 'query', now
                    try:
                        connection.execute('SELECT 1')
                    finally:
                        now = self.clock()
                        elapsed[phase] = now - start
                        start = now
                    phase = 'finish'
            except Exception:
                # A failed SELECT also closes the probe connection before we get here.
                elapsed['finish' if phase == 'query' else phase] = self.clock() - start
                self._probe_event(phase + '_failed', elapsed)
                return dict(ready=False, worker_status='The service is recovering. Your submitted jobs remain recorded.')
            elapsed['finish'] = self.clock() - start
            can_serve, message = self.web
            if can_serve and sum(elapsed.values()) >= 0.5:
                self._probe_event('slow_database_probe', elapsed)
        if not can_serve and not stop.is_set():
            self._probe_event('dispatcher_unready', {})
        return dict(ready=can_serve and not stop.is_set(), worker_status=message)

    def observe(self, queue):
        """Only check demand when dispatch has gone quiet. Never take the pool write lock."""
        now = self.clock()
        with self.lock:
            progress = self.last_progress
            if now - progress < self.sample_seconds or (
                    self.checked is not None and now - self.checked < self.sample_seconds):
                return
            if self.checked is not None and now - self.checked > 3 * self.sample_seconds:
                self.since = None
                self.unknown = True
            self.checked = now
        try:
            candidate = queue.waiting_candidate(require_capacity=True)
        except Exception:
            with self.lock:
                if self.last_progress == progress:
                    self.since = None
                    self.unknown = True
            raise
        with self.lock:
            if self.last_progress != progress:
                return
            self.unknown = False
            if candidate != self.waiting:
                self.waiting = candidate
                self.since = None
                self.confirmed = False
            if candidate is not None:
                if self.since is None:
                    self.since = self.clock()
                elif self.checked - self.since >= self.stall_seconds:
                    self.confirmed = True

    def stalled(self):
        with self.lock:
            if self.unknown or (self.waiting is not None and self.clock() - self.checked > 3 * self.sample_seconds):
                return None  # Keep the existing incident until a fresh observation.
            return self.confirmed


def notification_cycle(service, capacity_monitor, origin, stop):
    """Refresh each queue and deliver its notices without blocking unrelated mail."""
    def checked(stage, operation):
        try:
            return True, operation()
        except Exception as error:
            # Exception text can contain private mail, database or credential details.
            print(f'Notification checks waiting for recovery: {type(error).__name__} ({stage})', flush=True)
            return False, None

    health = getattr(service, 'dispatcher_health', None)
    if health is not None and service.notifications.sender and service.notifications.admin_email:
        checked('dispatcher observation', lambda: health.observe(service.queue))
    capacity_ok, _ = checked('capacity observation', capacity_monitor.tick)
    # Notifications.reconcile also reconciles retention for newly failed jobs.
    problems_ok, _ = checked('problem and retention reconciliation', service.notifications.reconcile)
    completions_ok, full_event_page = checked('completion reconciliation', service.completions.reconcile)
    accounts_ok, _ = checked('account reconciliation', lambda: service.account_reminders.reconcile(timed=True))
    checked('release retirement', service.release_retirement.tick)

    def pending(notifier):
        # Earlier frontend versions provide only the standalone delivery method.
        return getattr(notifier, 'deliver_pending', notifier.deliver_one)

    deliveries = []
    if problems_ok and capacity_ok:
        deliveries.append(('problem delivery', pending(service.notifications)))
    if problems_ok:
        deliveries.append(('retention delivery', pending(service.retention)))
    else:
        # A problem check may fail before retention is refreshed. Its standalone
        # delivery path can discover and recheck notices independently.
        deliveries.append(('retention delivery', service.retention.deliver_one))
    if completions_ok:
        deliver = service.completions.deliver_one if full_event_page else pending(service.completions)
        deliveries.append(('completion delivery', deliver))
    if accounts_ok:
        deliveries.append(('account delivery', service.account_reminders.deliver_one))
    if getattr(service, 'administration', None) is not None:
        from jasmine_web.batch.visualiser_updates import deliver_one
        deliveries.append(('Visualiser update delivery', lambda: deliver_one(
            service.administration, service.notifications.sender, origin)))

    for _ in range(5):
        if stop.is_set():
            break
        remaining = []
        for stage, deliver in deliveries:
            ok, sent = checked(stage, deliver)
            if ok and sent:
                remaining.append((stage, deliver))
        if not remaining:
            break
        deliveries = remaining


def maintenance_guard(operation):
    @wraps(operation)
    def guarded(args,q,state,*values,**settings):
        from .maintenance import service_state
        from jasmine_web.batch.backup import database_guard
        with service_state(state), database_guard(q):
            return operation(args,q,state,*values,**settings)
    return guarded


def _maintenance_pause(stop, ready, started, pending, progress, interruptible):
    """Wait outside cache locks. Shorten only ordinary pauses on notification."""
    if pending and (progress or not interruptible or ready is None):
        # Keep the existing busy/failure backoff and grouped removal cadence.
        stop.wait(.25 if progress else 1)
    elif ready is None:
        stop.wait(30)
    elif ready.wait(1 if pending else 30) and not stop.is_set():
        # Bound repeated wakeups, including replayed reviews. The next
        # discovery consumes the notification after downloads are checked.
        remaining=1-(time.monotonic()-started)
        if remaining>0:stop.wait(remaining)


@asynccontextmanager
async def private_processors(service, stop):
    """Keep private cache and source guards until every background worker stops."""
    ready=getattr(getattr(service,'visualiser',None),'retirement_ready',None)
    phase = getattr(ready, 'maintenance_phase', None)
    def maintain():
        while not stop.is_set():
            started=time.monotonic()
            pending=False
            progress=False
            interruptible=False
            try:
                if phase:phase('download')
                service.results.downloads.retire()
                if hasattr(service,'visualiser'):
                    if phase:phase('visualiser')
                    pending=bool(service.visualiser.retire())
                    progress=getattr(service.visualiser,'retirement_progress',False) is True
                    interruptible=getattr(service.visualiser,'retirement_interruptible',False) is True
            except Exception as error:
                print('Private cache cleanup waiting: '+type(error).__name__,flush=True)
            finally:
                if phase:phase('idle')
            if stop.is_set():break
            _maintenance_pause(stop,ready,started,pending,progress,interruptible)
    def process(slot):
        while not service.visualiser.stop.is_set():
            try:
                if slot==0:
                    service.visualiser.tick()
                else:
                    service.visualiser.tick(slot)
            except Exception as error:
                print('Private Visualiser processor waiting: '+type(error).__name__,flush=True)
            service.visualiser.stop.wait(1)
    def handovers():
        while not service.visualiser.stop.is_set():
            try:service.visualiser.handover_tick()
            except Exception as error:
                print('Private handover admission waiting: '+type(error).__name__,flush=True)
            service.visualiser.stop.wait(1)
    maintenance=threading.Thread(target=maintain,name='multirun-private-cache',daemon=True)
    processors=([threading.Thread(target=process,args=(slot,),
                    name='multirun-private-visualiser'+('-'+str(slot) if slot else ''),daemon=True)
                 for slot in range(getattr(service.visualiser,'max_workers',1))]
                if hasattr(service,'visualiser') else [])
    if processors and hasattr(service.visualiser, 'entry_waits'):
        processors.append(threading.Thread(target=service.visualiser.entry_waits.run,
            name='multirun-publication-entry-retry', daemon=True))
    if processors and getattr(service.visualiser,'handover_enabled',False):
        processors.append(threading.Thread(target=handovers,name='multirun-private-handovers',daemon=True))
    try:
        maintenance.start()
        for processor in processors:
            processor.start()
        yield
    finally:
        async def shutdown():
            stop.set()
            if ready is not None:ready.set()
            if processors:
                service.visualiser.close()
            # close() now joins builders. Run it off the event loop and retain
            # ownership even if the enclosing shutdown is cancelled again.
            await asyncio.to_thread(service.results.downloads.close)
            if maintenance.ident is not None:
                await asyncio.to_thread(maintenance.join)
            for processor in processors:
                if processor.ident is not None:
                    await asyncio.to_thread(processor.join)
            if hasattr(service,'visualiser') and hasattr(service.visualiser,'join_handovers'):
                await asyncio.to_thread(service.visualiser.join_handovers)
        await finish_before_cancelling(asyncio.create_task(shutdown()))


@maintenance_guard
def create_registry(args,q,state,send_mail,*,capacity=Resources(2000,5120,12288),per_user_active=1,
                    send_link_mail=None):
    q.backup_state=state
    from .storage_budget import bootstrap as storage_budget
    storage_override=storage_budget(args,q,state)
    q.create_pool(capacity,holdback=getattr(args,'holdback',None),policy=Policy(per_user_active=per_user_active,
        per_user_unfinished=args.max_unfinished_jobs,pool_unfinished=args.pool_unfinished_jobs,
        **{key:getattr(args,key) for key in ('lease_seconds','retry_delay_seconds') if hasattr(args,key)}),
        update_admission_limits=True,
        allow_compute_budget=True,
        storage_mode=getattr(args,'storage_mode','shared'),
        **({'storage_budget_mib':storage_override} if storage_override is not None else {}))
    protected=(Resources(getattr(args,'visualiser_cpu_millis',1000),args.visualiser_memory_mib,
                         getattr(args,'visualiser_storage_mib',512))
               if getattr(args,'visualiser_protected',False) else None)
    q.configure_processing(protected,growth_memory_mib=getattr(args,'growth_memory_mib',0))
    from jasmine_web.batch.idle_interactive_cpu import configure as configure_idle_cpu
    configure_idle_cpu(q,getattr(args,'lend_idle_interactive_cpu',False))
    from .compute_capacity import bootstrap as compute_bootstrap
    compute_bootstrap(args,q,capacity)
    access=Access(q,secret_file(state/'session-secret'),send_mail,
                  **(dict(sign_in_origin=args.origin,send_link_mail=send_link_mail)
                     if send_link_mail is not None else {}))
    datasets=Datasets(q,state/'uploads',owner_limit=args.upload_allowance_gib << 30)
    preparations=Preparations(datasets)
    imports=state/'training-imports.json'
    paths=json.loads(imports.read_text()) if imports.exists() else []
    paths=list(dict.fromkeys(paths+[str(p.absolute()) for p in args.prepared]))
    keys=[]
    if args.command=='serve':
        print(f'Retained upload allowance: {args.upload_allowance_gib} GiB per user',flush=True)
        print(f'Configuration runtime: {args.runtime_setup_minutes} minutes setup + '
              f'{args.runtime_per_repetition_minutes} minutes per repetition; cumulative budget '
              f'{args.runtime_budget_multiplier} × one attempt allowance; at most 3 attempts',flush=True)
        for p in paths:
            print('Verifying prepared training inputs: '+p,flush=True)
            keys.append(register_training(datasets,preparations,Path(p)))
        atomic_json(imports,paths)
    else:
        email=args.email or input('Email address: ').strip()
        if args.command=='approve':
            # Approval must not accidentally grant a future confidential provider
            # dataset. Only these explicitly verified public training imports.
            from .queue_adapter import read_prepared
            from .prepared_dataset import FORMAT, verify_snapshot
            from .public_training import is_public_receipt
            for p in paths:
                receipt=read_prepared(Path(p))
                if receipt['identity']['format']!=FORMAT and not is_public_receipt(receipt):
                    raise ValueError('Approval grants only verified public training inputs')
                verify_snapshot(Path(p),receipt)
                keys.append(receipt['revision'])
        permanent=bool(getattr(args,'permanent',False)) and args.command=='approve'
        days=getattr(args,'approval_days',30)
        owner=access.approve_email(email,seconds=days*86400 if args.command=='approve' and not permanent else None,
                                   permanent=permanent)
        if args.command=='approve':
            for key in keys:
                with q._transaction() as (c,_,_):
                    c.execute('UPDATE datasets SET public_training=true WHERE pool_id=%s AND id=%s',(q.pool_id,key))
        description=('approved without an expiry.' if permanent else f'approved for {days} days.')
        print('MultiRun access '+(description if args.command=='approve' else 'revoked.'),flush=True)
        return access,datasets,preparations,keys
    # register_training marks only verified public examples as available to all
    # approved accounts. No independent expiry or confidential grant is inferred.
    return access,datasets,preparations,keys


_CHART_TRIAL_DIRECTORY = '/run/simpaths-monitoring-r25-s063-rnmg'


def _pending_chart_trial():
    """Read a short-lived, root-issued experiment permit before taking the pool lock."""
    import stat
    from uuid import UUID
    from jasmine_web.batch.handover_cpu import PendingChartTrial

    try:
        directory = os.open(_CHART_TRIAL_DIRECTORY, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
        try:
            parent = os.fstat(directory)
            if parent.st_uid != 0 or parent.st_mode & 0o022:
                return None
            fd = os.open('pending-chart-cpu', os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK,
                         dir_fd=directory)
        finally:
            os.close(directory)
        with os.fdopen(fd, 'rb') as source:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_nlink != 1
                    or stat.S_IMODE(info.st_mode) != 0o440 or not 0 < info.st_size <= 80):
                return None
            data = source.read(81)
        raw_id, stamp = data.decode('ascii').split()
        experiment = UUID(raw_id)
        issued = int(stamp)
        if (data != f'{experiment} {issued}\n'.encode() or experiment.version != 4
                or not 0 < issued <= time.monotonic_ns()):
            return None
        trial = PendingChartTrial(experiment, issued + 7200 * 10**9)
        return trial if trial.active() else None
    except (OSError, ValueError):
        # Ordinary scheduling remains available without the observer.
        return None


def _chart_loans(q, prefix, args, *, funded, private_service, local_codes):
    from jasmine_web.batch.handover_cpu import ChartCPULoans
    trial = (funded is True and private_service is True and local_codes is False
             and all(getattr(args, name, False) is True for name in
                     ('adaptive_cpu', 'lend_idle_interactive_cpu', 'visualiser_automatic',
                      'visualiser_hard_limits', 'visualiser_handover')))
    return ChartCPULoans(q, prefix, lend=funded, pending_trial=_pending_chart_trial if trial else None)


@maintenance_guard
def create_application(args,q,state,access,datasets,preparations,keys,image,origin,*,
                       local_codes=False,terminate_on_dispatch_failure=False,private_service=False):
    q.backup_state=state
    releases=frozen_release(state,image)
    default=next(iter(releases))
    print('Default model release: '+releases[default].get('name',default)+
          f' ({default}); {len(releases)} retained version(s)',flush=True)
    storage=releases[default]['resource_policy']['simulation']['storage']
    profiled=releases[default]['resource_policy'].get('profiles')
    if profiled and releases[default]['resource_policy'].get('fallback'):
        print(f'Starting resources: {len(profiled)} workload profiles based on laptop measurements; '
              'other supported settings use the bounded reference allowance',flush=True)
    elif profiled:
        print(f'Starting resources: {len(profiled)} tested workload profiles; unmatched settings require operator review',flush=True)
    else:
        print(f"Default working storage: {storage['setup_mib']/1024:g} GiB fixed + "
              f"{storage['per_repetition_mib']} MiB per repetition"+
              ('; larger input copies can raise the fixed term' if storage['per_repetition_mib'] else '; retained fixed policy'),
              flush=True)
    adapter=DispatchAdapter(PreparationAdapter(datasets,releases,state/'artifacts'))
    execution=private_directory(state/'execution')
    with q._connection() as c:
        locations=c.execute('SELECT location,model_digest FROM prepared_locations WHERE pool_id=%s',(q.pool_id,)).fetchall()
    images={r['image'] for r in releases.values()}|{r['model_digest'] for r in locations}
    quotas=None
    if getattr(args,'dedicated_storage',False):
        from .vm_web import workspace_quotas
        quotas=workspace_quotas(args)
        quotas.guard(); quotas.preflight()
    executor=DockerExecutor(execution,approved_images=images,workspace_quotas=quotas,
        input_roots=[execution,state/'artifacts',*[Path(p['location']) for p in locations]])
    stop=threading.Event()
    from .storage_budget import controller as storage_controller
    storage_budget=storage_controller(args,q,state)
    if getattr(args,'storage_mode','shared')=='filesystem' and not storage_budget.tick(force=True):
        raise ValueError('Filesystem storage admission is unavailable')
    health = DispatcherHealth()
    def dispatch():
        try:
            def retire_finished_work(*, include_retention=False):
                with timing.stage('failed_attempt_cleanup'):
                    service.attempt_cleanup.retire(timing=timing)
                if service.stops_ready.is_set():
                    return
                with timing.stage('finished_attempt_cleanup'):
                    retire_finished(q,executor,timing=timing)
                if include_retention:
                    service.retention.retire()
                with timing.stage('dataset_retirement'):
                    service.lifecycle.retire(state/'artifacts')
                with timing.stage('output_retirement'):
                    service.outputs.retire()

            def before_claim():
                nonlocal housekeeping_due, next_housekeeping
                if stop.is_set():
                    timing.decisions['shutdown'] += 1
                    return False
                if scheduler is not None and not housekeeping_due and time.monotonic() >= next_housekeeping:
                    # admit_ready already maintains the leases around this callback.
                    with timing.stage('cleanup'), timing.stage('cleanup_work'):
                        retire_finished_work()
                    housekeeping_due = True
                if service.stops_ready.is_set():
                    return False
                if housekeeping_due and executor.pipeline_storage is not None:
                    with timing.stage('retire_pipeline'):
                        executor.pipeline_storage.retire_failed(q)
                with timing.stage('storage_budget'):
                    if not storage_budget.tick():
                        timing.decisions['storage_budget_unavailable'] += 1
                        return False
                if housekeeping_due:
                    with timing.stage('retention'):
                        if scheduler is None:
                            retire_finished_work(include_retention=True)
                        else:
                            service.retention.retire()
                    housekeeping_due = scheduler is None
                    next_housekeeping = time.monotonic() + DISPATCH_HOUSEKEEPING_SECONDS
                if service.stops_ready.is_set():
                    return False
                with timing.stage('dataset_dependencies'):
                    service.lifecycle.reconcile()
                if scheduler is not None:
                    with timing.stage('visualiser_refresh'):
                        scheduler.refresh(timing=timing)
                # Keep completion delivery, retention and retirement running during
                # a drain. Candidate disk checks and quota changes serve new starts.
                with q._connection() as c:
                    available = c.execute('SELECT update_admission_allowed FROM pools WHERE id=%s',
                                          (q.pool_id,)).fetchone()['update_admission_allowed']
                if not available:
                    timing.decisions['update_pause'] += 1
                    return False
            scheduler=getattr(service,'preparation_scheduler',None)
            def claimed(lease):
                health.progress()
                if scheduler is not None:
                    scheduler.claimed(lease)

            worker=Worker(q,executor,adapter,'local-browser-worker' if local_codes else 'vm-browser-worker',
                          before_claim=before_claim,
                          cpu_hold=scheduler.cpu_hold if scheduler else None,
                          admission_guard=(lambda:scheduler.guard) if scheduler else None,
                          admission_check=(lambda:scheduler.admit(worker, decisions=timing.decisions,
                                                                  defer_model_cpu=True)) if scheduler else None,
                          after_claim=claimed,
                          completion_handover=service.visualiser.completion_handover if scheduler else None,
                          poll_during_checks=scheduler is not None,
                          validation_scope=getattr(service,'validation_scope',None),
                          validation_timeout_seconds=getattr(args,'validation_timeout_seconds',10800),
                          stops_ready=service.stops_ready)
            from jasmine_web.batch.idle_interactive_cpu import RecallListener
            chart_loans = getattr(getattr(service,'visualiser',None),'chart_cpu_loans',None)
            def recall_cpu():
                try:
                    models_ready = worker.rebalance_cpu(reserve_cpu_millis=0,allow_queued=False)
                finally:
                    charts_ready = chart_loans.recall() if chart_loans is not None else True
                return models_ready and charts_ready
            recall=(RecallListener(q,recall_cpu)
                    if chart_loans is not None or getattr(args,'lend_idle_interactive_cpu',False) else nullcontext())
            discovery = scheduler.historical_discovery() if scheduler is not None else nullcontext()
            with worker.open(), recall, discovery:
                last_idle = None
                next_housekeeping = 0
                while not stop.is_set():
                    timing = AdmissionTiming()
                    delay = 1
                    try:
                        with q.dispatcher_connections(stop, timing.counts, reuse=True):
                            with timing.stage('poll_running'):
                                completed = worker.tick(claim_new=False)
                            health.polled()
                            if completed:
                                health.progress()
                            if completed or worker.leases:
                                next_housekeeping = 0
                            if service.stops_ready.is_set():
                                continue
                            housekeeping_due = time.monotonic() >= next_housekeeping
                            if housekeeping_due:
                                def cleanup():
                                    with timing.stage('cleanup_work'):
                                        retire_finished_work()
                                with timing.stage('cleanup'):
                                    if worker.run_cleanup(cleanup, timing, stop.is_set):
                                        health.progress()
                            if scheduler is not None:
                                if worker.admit_ready(max_claims=None, timing=timing, follow_running_only=True,
                                                      stop_requested=stop.is_set):
                                    health.progress()
                            else:
                                if worker.tick(max_claims=32):
                                    health.progress()
                            health.completed_pass()
                            if timing.decisions.keys() & {'no_eligible_candidate', 'update_pause'}:
                                health.progress()
                    except Exception as error:
                        timing.decisions['dispatcher_error'] += 1
                        health.failed(error)
                        # Database/connection exceptions can carry credentials.
                        print('Worker waiting for recovery: '+type(error).__name__,flush=True)
                        delay = 6
                    finally:
                        # Only carry the deadline after a confirmed empty claim.
                        # A blocked admission, interrupted pass or failure retries cleanup.
                        if timing.decisions != {'no_eligible_candidate': 1}:
                            next_housekeeping = 0
                        if scheduler is not None:
                            last_idle = timing.publish(last_idle)
                    if not stop.is_set():
                        service.stops_ready.wait(delay)
        except Exception as error:
            health.web = (False, 'The dispatcher stopped. Submitted jobs remain recorded.')
            print('Worker stopped: '+type(error).__name__+'. Check that another worker is not running.',flush=True)
            try:
                service.notifications.dispatcher_stopped()
            except Exception as notice_error:
                print('Dispatcher stop notification unavailable: '+type(notice_error).__name__, flush=True)
            if terminate_on_dispatch_failure:
                os.kill(os.getpid(),signal.SIGTERM)
    @asynccontextmanager
    async def lifespan(app):
        from .maintenance import service_state
        from jasmine_web.batch.backup import database_guard
        # Covers hosts embedding this application as well as native launchers.
        with service_state(state), database_guard(q):
            exports=getattr(service,'performance_exports',None)
            try:
                if exports is not None:exports.start()
                async with running(app):
                    if private_service:
                        async with private_processors(service,stop):
                            yield
                    else:
                        yield
            finally:
                if exports is not None:await finish_before_cancelling(asyncio.create_task(asyncio.to_thread(exports.close)))
    @asynccontextmanager
    async def running(app):
        service.performance_review.start()
        if hasattr(service,'monitor'):
            service.monitor.start()
        thread=threading.Thread(target=dispatch,name='multirun-dispatcher',daemon=True)
        thread.start()
        def notify():
            from jasmine_web.batch.compute_capacity import Monitor
            capacity_monitor=Monitor(q)
            while not stop.is_set():
                try:
                    notification_cycle(service, capacity_monitor, origin, stop)
                except Exception as error:
                    print('Notification checks waiting for recovery: '+type(error).__name__+' (poll setup)',flush=True)
                stop.wait(5)
        def retries():
            from jasmine_web.batch.retries import process_experiment_retry
            while not stop.is_set():
                service.retry_requests_ready.clear()
                try:
                    if process_experiment_retry(q):continue
                except Exception as error:
                    print('Experiment retries waiting for recovery: '+type(error).__name__,flush=True)
                    stop.wait(5)
                    continue
                if not stop.is_set():service.retry_requests_ready.wait(60)
        retry_worker=threading.Thread(target=retries,name='multirun-reviewed-retries',daemon=True)
        retry_worker.start()
        notifications=threading.Thread(target=notify,name='multirun-notifications',daemon=True)
        notifications.start()
        try:
            yield
        finally:
            async def shutdown():
                stop.set()
                service.retry_requests_ready.set()
                await asyncio.to_thread(retry_worker.join)
                # Keep lifecycle fences until in-flight publication/cleanup finishes.
                # Containers retain independent deadlines and survive this process.
                await asyncio.to_thread(thread.join)
                await asyncio.to_thread(notifications.join)
                if hasattr(service,'monitor'):
                    await asyncio.to_thread(service.monitor.close)
                await asyncio.to_thread(service.performance_review.close)
            await finish_before_cancelling(asyncio.create_task(shutdown()))
            print(('Executor' if private_service else 'Frontend')+' stopped. Submitted jobs remain recorded; restart the service to resume dispatch.',flush=True)
    # Explicit, reviewed local recovery from laptop suspension/reconciliation
    # delay. Hosted services keep this disabled unless their operator opts in.
    from .resource_recovery_settings import policy as recovery_policy
    recovery=recovery_policy(args)
    recovery_storage_ceiling=(executor.workspace_quotas.recovery_ceiling()
                              if recovery is not None and executor.workspace_quotas is not None else None)
    adaptive=None
    if getattr(args,'adaptive_cpu',False):
        from jasmine_web.batch.adaptive_cpu import AdaptiveCPUPolicy
        adaptive=AdaptiveCPUPolicy(cooldown_seconds=getattr(args,'cpu_cooldown_seconds',30))
    service=Submissions(access,datasets,BrowserModel(releases,max_repetitions=args.max_repetitions,
                        max_configurations=args.max_configurations),
                        allow_deadline_credit=local_codes,runtime_allowance=configuration_runtime(args),
                        resource_recovery=recovery,recovery_storage_ceiling_mib=recovery_storage_ceiling,
                        adaptive_cpu=adaptive)
    administration = getattr(args, 'administration', {'enabled':False})
    if administration['enabled']:
        from jasmine_web.batch.administration import Administration
        from jasmine_web.batch.administrator_password import read_credential
        from .vm_web import administrator_verification_mail
        service.administration = Administration(access, administration['emails'],
            read_credential(state/'administrator-password.json'), administrator_verification_mail, sign_in_origin=origin)
        # Project-managed report signing key, provisioned separately from admin sign-in.
        from .vm_web import private_text
        key_path = state/'visualiser-report-key'
        if key_path.exists():
            from .visualiser.report_delivery import signing_key
            service.administration.visualiser_report_key = signing_key(private_text(key_path))
    print('Automatic resource recovery: '+('enabled for new reviews; frozen ceilings and original retry/time budgets apply'
                                          if recovery else 'disabled'),flush=True)
    from jasmine_web.batch.performance_review import PerformanceReview
    from jasmine_web.batch.observability import model_reader,shared_reader
    from jasmine_web.batch.performance_trace import ReviewTrace,interactive_reader,service_groups
    from .performance_review import application_fingerprint
    trace=ReviewTrace(q,state,application_code_fingerprint=application_fingerprint())
    if getattr(executor,'docker',None) is not None:
        trace.single_reader=interactive_reader(q,executor.docker)
    trace.services=service_groups()
    executor.performance=trace
    native_reader=shared_reader(model_reader(q,executor))
    service.performance_review=PerformanceReview(q,state,native_reader,trace=trace)
    from jasmine_web.batch.performance_exports import PerformanceExports,Settings as ExportSettings,set_control as export_control,smtp_sender as export_sender
    export_settings=ExportSettings(**getattr(args,'monitoring_exports',{}))
    if not (state/'performance-exports.json').exists():export_control(state,**asdict(export_settings))
    service.performance_exports=PerformanceExports(q,state,recipient=args.admin_email,
        sender=export_sender(os.environ['SMTP_FROM_EMAIL']) if args.notification_emails else None)
    if administration['enabled']:
        service.administration.performance_health_reader=service.performance_exports.health
    if getattr(args,'operational_metrics',False):
        from jasmine_web.batch.observability import OperationalMonitor, Settings, model_reader
        service.monitor=OperationalMonitor(q,state,settings=Settings(
            sample_seconds=getattr(args,'metrics_sample_seconds',15),
            retention_days=getattr(args,'metrics_retention_days',30),
            max_rows=getattr(args,'metrics_max_rows',20000)),model_reader=native_reader)
        service.monitor.performance=trace
        print('Operational metrics: background numeric summaries enabled',flush=True)
    else:
        from jasmine_web.batch.performance_trace import HTTPReview
        service.monitor=HTTPReview(trace)
    from .queue_adapter import result_catalogue, result_name, result_deletion_targets, result_inputs, result_settings
    from .backup_output_receipts import verify_completed_output
    from jasmine_web.batch.output_management import OutputManagement
    service.results=Results(service,executor,result_catalogue,name=result_name,
                            inputs=result_inputs,settings=result_settings,processing_catalogue=verify_completed_output,
                            downloads=dict(threshold=args.download_threshold_mib*1024**2,
                                           capacity=args.download_cache_gib*1024**3,
                                           lifetime=args.download_cache_hours*3600))
    if args.visualiser_preview:
        from .visualiser_backend import VisualiserBackend
        from jasmine_web.batch.visualiser import Visualiser
        automatic=getattr(args,'visualiser_automatic',False)
        scoped=getattr(args,'visualiser_hard_limits',False)
        if (automatic or scoped) and not private_service:
            raise ValueError('Bounded automatic preparation requires the separated private executor')
        scopes=None
        workers=getattr(args,'visualiser_max_workers',1)
        seed_workers=getattr(args,'visualiser_seed_workers',1)
        if scoped:
            from jasmine_web.batch.processing_scope import DelegatedScopes
            group_memory=max(args.visualiser_memory_mib,5120) if seed_workers>1 else args.visualiser_memory_mib
            validation=getattr(args,'validation_enabled',False)
            handed=getattr(args,'visualiser_handover',False)
            minimum=(args.capacity['memory_mib']+2048 if validation or handed else workers*group_memory+2048)
            scopes=DelegatedScopes(minimum_memory_mib=minimum)
            if validation or handed:
                # Validators and donated chart groups reuse model reservations;
                # the parent must cover that pool rather than a two-slot cap.
                quota=(scopes.root/'cpu.max').read_text().split()
                required=args.capacity['cpu_millis']+1000
                if quota[0]!='max' and int(quota[0])*1000<int(quota[1])*required:
                    raise ValueError('Private service CPU ceiling cannot cover retained model allocations')
                if validation:service.validation_scope=scopes
            if getattr(scopes,'root',None) is not None:
                trace.services.append(('private-manager',scopes.root/'manager'))
        backend_options={}
        if getattr(args,'visualiser_summaries',False):
            backend_options=dict(summary_cache_root=execution/'visualiser-cache'/'summaries',
                summary_cache_bytes=getattr(args,'visualiser_summary_cache_mib',2048)*1024**2,
                summary_cache_entries=getattr(args,'visualiser_summary_cache_entries',16384))
        backend=VisualiserBackend(args.visualiser_build,execution,public_datasets=keys,
            memory_mib=max(256,args.visualiser_memory_mib-768) if scoped else args.visualiser_memory_mib,
            **backend_options)
        backend.summary_retention_seconds=getattr(args,'visualiser_summary_hours',720)*3600
        if backend.summary_cache is not None:
            from .visualiser_cache_usage import statistics
            from jasmine_web.batch.performance_trace import NUMBERS
            trace.cache_reader=lambda:{key:value for key,value in statistics(backend.summary_cache.root).get('counters',{}).items()
                                       if key in NUMBERS}
        from jasmine_web.batch.aggregate_limits import AggregateLimits
        limits=AggregateLimits(getattr(args,'visualiser_artifact_mib',16)*1024**2,
            getattr(args,'visualiser_comparison_mib',64)*1024**2,
            getattr(args,'visualiser_rows_per_series',50000),getattr(args,'visualiser_comparison_rows',200000))
        storage_policy=None
        if getattr(args,'visualiser_storage_pressure',False):
            from jasmine_web.batch.visualiser_storage import DiskHeadroom
            storage_policy=dict(enabled=True,
                maximum_bytes=(getattr(args,'visualiser_cache_max_mib',0) or args.visualiser_cache_mib)*1024**2,
                summary_maximum_bytes=(getattr(args,'visualiser_summary_cache_max_mib',0) or args.visualiser_summary_cache_mib)*1024**2,
                idle_seconds=getattr(args,'visualiser_idle_hours',168)*3600,
                warning_seconds=getattr(args,'visualiser_warning_seconds',300),
                physical=DiskHeadroom(q,executor,reserve_bytes=getattr(args,'visualiser_filesystem_headroom_mib',16384)*1024**2))
        pipeline=None
        if getattr(args,'visualiser_pipeline_storage',False):
            from jasmine_web.batch.pipeline_storage import PipelineStorage
            if quotas is None:raise ValueError('Pipeline storage requires administrator workspace quotas')
            status=quotas.pipeline_ready()
            if status['pipeline_floor_bytes']<getattr(args,'visualiser_filesystem_headroom_mib',16384)*1024**2:
                raise ValueError('Pipeline broker must preserve the approved Visualiser service floor')
            pipeline=PipelineStorage(quotas,state/'artifacts')
            executor.pipeline_storage=pipeline
        service.visualiser=Visualiser(service.results,backend,
            resources=Resources(getattr(args,'visualiser_cpu_millis',1000),args.visualiser_memory_mib,
                                getattr(args,'visualiser_storage_mib',512)),
            runtime=args.visualiser_timeout_seconds,automatic=automatic,max_workers=workers,
            automatic_limit=getattr(args,'visualiser_automatic_limit',9),
            seed_workers=seed_workers,
            handover=getattr(args,'visualiser_handover',False),
            resource_scope=scopes,bounded_comparisons=getattr(args,'visualiser_bounded_comparisons',False),
            capacity=getattr(args,'visualiser_cache_mib',256)*1024**2,
            lifetime=getattr(args,'visualiser_cache_hours',720)*3600,
            max_entries=getattr(args,'visualiser_max_entries',64),
            retain_completed_summaries=getattr(args,'visualiser_retain_completed_summaries',True),
            per_owner_entries=getattr(args,'visualiser_per_owner_entries',256) if automatic else 10,
            per_owner_publication_bytes=(getattr(args,'visualiser_per_owner_publication_mib',0) * 1024**2 or None),
            per_owner_summary_configurations=getattr(args,'visualiser_per_owner_summary_configurations',2048),
            publication_limits=limits,storage_policy=storage_policy,
            compact_summaries=getattr(args,'visualiser_compact_summaries',False),pipeline_storage=pipeline)
        service.visualiser.performance=trace
        if (quotas is not None and storage_policy and getattr(args,'visualiser_handover',False)
                and quotas.root.stat().st_dev==service.visualiser.root.stat().st_dev
                and quotas.ready().get('chart_workspace_transfer') is True):
            from jasmine_web.batch.workspace_quota import ChartWorkspaces
            transfers=ChartWorkspaces(quotas,service.visualiser)
            service.visualiser.chart_workspaces=transfers
            quotas.chart_workspaces=transfers
        if scoped and service.visualiser.handover_enabled:
            funded = getattr(service.visualiser,'chart_workspaces',None) is not None
            prefix = service.visualiser.handover_prefix
            # A change of workspace policy may leave a parked donation to recover.
            if funded or any(row.get('chart_cpu_floor') for row in q.processing_handovers(prefix)):
                service.visualiser.chart_cpu_loans = _chart_loans(
                    q, prefix, args, funded=funded, private_service=private_service, local_codes=local_codes)
        if getattr(service,'administration',None) is not None:
            from .visualiser_editions import calculator_usage, installed_reference
            service.administration.visualiser_reference_reader = lambda name, expected: installed_reference(
                q, backend.build, name, expected)
            service.administration.visualiser_usage_reader = lambda connection: calculator_usage(
                connection, q.pool_id, backend)
        if automatic:
            from jasmine_web.batch.preparation_scheduler import PreparationScheduler
            service.preparation_scheduler=PreparationScheduler(q,service.visualiser,
                priority_seconds=getattr(args,'preparation_priority_seconds',60))
            service.visualiser.processing_admission=service.preparation_scheduler.reserve
        print('Online Visualiser: bounded selected-chart delivery'+
              ('; automatic configuration/baseline preparation enabled' if automatic else ''),flush=True)
    service.outputs=OutputManagement(service,executor,result_deletion_targets)
    service.attempt_cleanup=AttemptCleanup(q,executor,outputs=result_deletion_targets,
                                           failed_preparation=adapter.preparation.retire_failed)
    service.storage=Storage(service,execution)
    from .account_storage import AccountStorage
    service.access.account_storage_reader=AccountStorage(service,state,executor)
    if getattr(service,'administration',None) is not None:
        from .operator_status import AdministratorStorage
        from .storage_budget import docker_storage_root
        from .update_package import backup_running
        service.administration.storage_reader=AdministratorStorage(service,state,executor,
            docker_root=docker_storage_root if getattr(args,'storage_mode','shared')=='filesystem' else None)
        service.administration.account_storage_reader=service.access.account_storage_reader
        service.administration.backup_running_reader=lambda:backup_running(seconds=2)
    service.dispatcher_health = health
    service.notifications=Notifications(service,admin_email=args.admin_email,
        sender=smtp_sender(os.environ['SMTP_FROM_EMAIL']) if args.notification_emails else None,
        storage_wait_emails=getattr(args,'storage_wait_emails',False),
        storage_wait_hours=getattr(args,'storage_wait_hours',6))
    service.retention=Retention(service,origin=origin,cleanup_enabled=args.retention_cleanup,
        sender=smtp_sender(os.environ['SMTP_FROM_EMAIL']) if args.notification_emails else None)
    service.completions=CompletionNotifications(service,origin=origin,
        sender=smtp_sender(os.environ['SMTP_FROM_EMAIL']) if args.notification_emails else None)
    from jasmine_web.batch.account_reminders import AccountReminders
    service.account_reminders=AccountReminders(service,origin=origin,admin_email=args.admin_email,
        sender=smtp_sender(os.environ['SMTP_FROM_EMAIL']) if args.notification_emails else None)
    from .release_retirement import ReleaseRetirement
    service.release_retirement=ReleaseRetirement(q,state,protected=(default,))
    service.retention.reconcile()
    service.completions.reconcile()
    print('Automatic expiry deletion: '+('enabled' if args.retention_cleanup else 'disabled; dates and notices recorded locally'),flush=True)
    print('Completion, problem and expiry email delivery: '+('enabled' if args.notification_emails else 'disabled; notices recorded locally'),flush=True)
    from datetime import datetime, timezone
    atomic_json(state/'operator-settings.json',dict(format='simpaths.operator.settings.v1',
        pool_id=q.pool_id,schema=q.schema,recorded_at=datetime.now(timezone.utc).isoformat(),
        model_release=default,notification_delivery=args.notification_emails,
        retention_cleanup=args.retention_cleanup,visualiser_enabled=args.visualiser_preview,
        adaptive_cpu=adaptive is not None,visualiser_automatic=getattr(args,'visualiser_automatic',False),
        lend_idle_interactive_cpu=getattr(args,'lend_idle_interactive_cpu',False),
        visualiser_workers=getattr(args,'visualiser_max_workers',1),
        visualiser_seed_workers=getattr(args,'visualiser_seed_workers',1),
        visualiser_handover=getattr(args,'visualiser_handover',False),
        growth_memory_mib=getattr(args,'growth_memory_mib',0)))
    def ready():
        return health.readiness(q, stop)
    if private_service:
        from types import SimpleNamespace
        return SimpleNamespace(service=service,lifespan=lifespan,ready=ready,
                               worker_status=lambda:health.web[1])
    from jasmine_web.batch.browser import create_app
    from .vm_frontend import FOOTER, SITE
    app=create_app(service,origin=origin,local_codes=local_codes,
                   lifespan=lifespan,worker_status=lambda:health.web[1],
                   site=SITE,footer_links=FOOTER)
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    from starlette.concurrency import run_in_threadpool
    async def healthz(request):
        status = await run_in_threadpool(ready)
        return JSONResponse({'ready':status['ready']},status_code=200 if status['ready'] else 503)
    app.router.routes.append(Route('/healthz',healthz,methods=['GET']))
    app.state.submissions=service
    return app
