"""(C) Copyright 2026, by Ross Richardson

Online PostgreSQL/private-file recovery points with immutable-file retention.
Active model workspaces are excluded; restoration records bounded interruption,
preserves frozen settings and never treats partial output as scientific success.
@author ross richardson
"""
from contextlib import ExitStack
from datetime import datetime, timedelta
import hashlib
import os
from pathlib import Path
import shutil
import stat
import tempfile
from types import SimpleNamespace
from uuid import UUID, uuid4

from .artifacts import ArtifactError, write_attribution
from . import backup_inventory
from .backup_files import copy_selected, copy_tree, file_hash, has_space, publish, reserve_space, walk, sync_tree
from .maintenance import GATE, state_guard
from .releases import ReleaseRegistry, existing_directory

FORMAT = 'simpaths.multirun.backup.v4'


def rows(c, queue, query, tables, args=()):
    from psycopg import sql
    return c.execute(sql.SQL(query).format(*[sql.Identifier(queue.schema,t) for t in tables]),args).fetchall()


def finished_attempts(c, queue):
    """Read each experiment's frozen specification once within the exported snapshot."""
    from psycopg import sql
    tables = ('attempts', 'jobs', 'output_deletions', 'artifact_retention')
    query = sql.SQL('''SELECT a.*,j.experiment_id,j.configuration_id,j.resources,j.dataset_id,j.model_digest,
        j.prepared_fingerprint,j.execution_run,d.requested_at,d.deleted_at,d.reason AS deletion_reason,
        r.state AS retention_state FROM {} a JOIN {} j ON j.id=a.job_id
        LEFT JOIN {} d ON d.attempt_id=a.id LEFT JOIN {} r
          ON r.pool_id=a.pool_id AND r.kind='output' AND r.artifact_id=a.id::text
        WHERE a.pool_id=%s AND a.phase='finished' ORDER BY j.experiment_id,a.id''').format(
            *[sql.Identifier(queue.schema, table) for table in tables])
    specification_query = sql.SQL('SELECT specification FROM {} WHERE id=%s').format(
        sql.Identifier(queue.schema, 'experiments'))
    previous_experiment = None
    with c.cursor(name='backup_finished_attempts', scrollable=False) as attempts:
        attempts.itersize = 8
        attempts.execute(query, (queue.pool_id,))
        for row in attempts:
            if row['experiment_id'] != previous_experiment:
                previous_experiment = row['experiment_id']
                specification = c.execute(specification_query, (previous_experiment,)).fetchone()['specification']
            row['specification'] = specification
            yield row


class SelectedFiles(backup_inventory.DiskMap):
    """Bind workspace names to the same SQL snapshot as their file receipts."""
    def __init__(self):
        super().__init__()
        self.experiments=backup_inventory.DiskMap()

    def register(self, workspace, experiment):
        if workspace in self.experiments:
            raise ArtifactError('Repeated attempt workspace in the backup snapshot')
        self.experiments[workspace]=str(UUID(str(experiment)))


def selected_files(c, queue, state):
    """Choose only snapshot-referenced uploads, prepared inputs and settled output."""
    from .queue_adapter import read_prepared
    from .backup_output_receipts import verify_completed_output
    from .prepared_dataset import verify_snapshot
    from .backup import source_roots
    keys = SelectedFiles()
    uploads = rows(c,queue,"SELECT id,bytes,sha256 FROM {} WHERE state='ready'",['uploads'])
    for row in uploads:
        key='uploads/'+row['id']
        actual=file_hash(state,key)
        if (actual['bytes'],actual['sha256']) != (row['bytes'],row['sha256']):
            raise ArtifactError('An upload differs from its PostgreSQL receipt')
        keys.add(key)
    prepared = rows(c,queue,'''SELECT p.location,d.prepared_fingerprint FROM {} p
        JOIN {} d ON d.pool_id=p.pool_id AND d.id=p.dataset_id
        LEFT JOIN {} l ON l.pool_id=p.pool_id AND l.dataset_id=p.dataset_id
        WHERE l.state IS NULL OR l.state NOT IN ('deleting','deleted') ORDER BY p.location''',
        ['prepared_locations','datasets','dataset_lifecycle'])
    for row in prepared:
        path=existing_directory(row['location'])
        receipt=read_prepared(path)
        if receipt['sha256'] != row['prepared_fingerprint']:
            raise ArtifactError('A prepared dataset differs from its PostgreSQL receipt')
        verify_snapshot(path,receipt)
        if path.is_relative_to(state):
            keys.add_all((path.relative_to(state)/key).as_posix() for key,info in walk(path) if stat.S_ISREG(info[2]))
    roots=source_roots(state,[p['location'] for p in prepared])
    for row in finished_attempts(c,queue):
        keys.register(row['execution_key'],row['experiment_id'])
        base=state/'execution'/row['execution_key']
        pending_raw=(row['deletion_reason']=='raw_only' and row['requested_at'] is not None
                     and row['deleted_at'] is None)
        # No unconfirmed/live workspace is read, even if a repetition CSV exists.
        if not base.exists():
            if pending_raw:
                raise ArtifactError('Pending raw-only output is missing; finish deletion before backing up')
            if row['outcome']=='success' and row['specification'].get('operation')!='prepare' and not row['requested_at'] and row['retention_state']!='deleted':
                raise ArtifactError('A retained successful output is missing')
            continue
        for leaf in ('identity.json','exit.json','payload-retired.json'):
            if (base/leaf).exists(): keys.add((base.relative_to(state)/leaf).as_posix())
        diagnostics=base/'diagnostics'
        if diagnostics.exists():
            keys.add_all((diagnostics.relative_to(state)/k).as_posix() for k,v in walk(diagnostics) if stat.S_ISREG(v[2]))
        # A pending raw-only request can remain blocked by a missing summary.
        # Its still-retained raw files are the recovery source until the worker
        # confirms deletion. Never produce a rawless snapshot during that gap.
        if (row['specification'].get('operation')=='prepare' or row['requested_at'] and not pending_raw
                or row['retention_state'] in ('deleting','deleted') and not pending_raw):
            continue
        output=base/'work/output'
        if not output.exists():
            if pending_raw:
                raise ArtifactError('Pending raw-only output is missing; finish deletion before backing up')
            continue
        if row['outcome']=='success':
            lease=queue._lease(row,row)
            expected=rows(c,queue,'SELECT actual_seed,output_fingerprint FROM {} WHERE attempt_id=%s ORDER BY ordinal',
                          ['repetitions'],(row['id'],))
            # These receipts belong to a settled successful attempt in this
            # exported SQL snapshot. Rehash every scientific byte and frozen
            # setting without repeating completion's expensive annual-row scan.
            verify_completed_output(lease,base/'work',expected)
        for run in output.iterdir():
            existing_directory(run)
            csv=run/'csv'
            if csv.exists():
                keys.add_all((csv.relative_to(state)/key).as_posix() for key,info in walk(csv) if stat.S_ISREG(info[2]))
            if (run/'input/options.txt').exists(): keys.add((run/'input/options.txt').relative_to(state).as_posix())
    return keys,roots


def create(queue, state, destination, tools, **kwargs):
    from . import backup
    manifest=_capture(queue,state,destination,tools,**kwargs)
    return backup.summary(manifest,'backup',online=True,
        interrupted_attempts=len(manifest['recovery']['interrupted_attempts']),
        singlerun_sessions=sum(len(v['sessions']) for v in manifest['vm'].values()))


def create_encrypted(queue, state, destination, tools, *, public_key, recipient, **kwargs):
    """Capture directly into the existing encrypted format, with small scratch."""
    from .backup_stream import Archive
    from .backup_transport import seal_stream
    destination=Path(destination).absolute()
    def write(archive):
        return _capture(queue,state,destination.parent/'unused-stream-destination',tools,
                        stream=Archive(archive),**kwargs)
    with reserve_space(kwargs.get('minimum_free_gib',1)*1024**3):
        return seal_stream(destination,write,public_key=public_key,recipient=recipient)


def _capture(queue, state, destination, tools, *, after_snapshot=None, single_capture=None,
             minimum_free_gib=1, stream=None):
    from jasmine_web.batch.backup import online_database, table_inventory
    from jasmine_web.batch.backup_guard import file_guard
    from . import backup
    from .backup_single import discover, capture, schema_guard
    state=existing_directory(state)
    destination=Path(destination).absolute(); parent=existing_directory(destination.parent)
    if destination.exists() or destination.is_symlink():
        raise ArtifactError('Choose a new backup destination; existing files are never replaced')
    if destination.is_relative_to(state) or state.is_relative_to(destination):
        raise ArtifactError('Keep backups outside service state')
    staging=Path(tempfile.mkdtemp(prefix='.backup-incomplete-',dir=parent))
    try:
        with reserve_space(minimum_free_gib*1024**3),backup_inventory.workspace(parent),state_guard(state),file_guard(state,backup=True,wait_seconds=60) as raw_copied,ExitStack() as stack:
            if (state/GATE).exists(): raise ArtifactError('Activate or finish the inactive restoration first')
            registry=ReleaseRegistry(state)
            stack.enter_context(registry.locked())
            releases=registry.inventory()
            from .release_archives import inventory as archived_inventory
            archived_inventory(registry)
            # VM removals/proxy mutations use a separate shared PostgreSQL fence.
            vm_schemas=discover(queue)
            from .backup_visualiser import summary_guard, capture_summaries
            # Lock before the database snapshot. An upgrade from raw-only
            # deletion can withdraw protected summaries at any later point.
            summary_locks=stack.enter_context(ExitStack())
            summaries=summary_locks.enter_context(summary_guard(state))
            vm_guards=stack.enter_context(ExitStack())
            for schema in vm_schemas: vm_guards.enter_context(schema_guard(queue.dsn,schema,backup=True))
            with online_database(queue) as (c,snapshot):
                from psycopg import sql
                from jasmine_web.batch.backup import schema_tables
                # Match the SingleRun migration mutex as well as its ordinary
                # control/removal fence. ACCESS SHARE allows status heartbeats.
                for schema in vm_schemas:
                    if not c.execute('SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0)) AS held',
                                     ('jasmine-vm:'+schema,)).fetchone()['held']:
                        raise ArtifactError('A SingleRun migration is in progress')
                    c.execute(sql.SQL('LOCK TABLE {} IN ACCESS SHARE MODE').format(sql.SQL(',').join(
                        sql.Identifier(schema,t) for t in schema_tables(c,SimpleNamespace(schema=schema)))))
                # Reject a registry created between discovery and the snapshot.
                from .backup_single import discover as discover_at_snapshot
                if discover_at_snapshot(queue,connection=c)!=vm_schemas:
                    raise ArtifactError('Shared SingleRun registries changed; retry the recovery point')
                bound=rows(c,queue,'SELECT identity FROM {} WHERE pool_id=%s',['executor_bindings'],(queue.pool_id,))
                if bound:
                    root=existing_directory(state/'execution'); info=root.stat()
                    expected=dict(root=str(root),host=Path('/etc/machine-id').read_text().strip(),device=info.st_dev,inode=info.st_ino)
                    if any(bound[0]['identity'].get(k)!=v for k,v in expected.items()):
                        raise ArtifactError('Backup state does not match the queue executor binding')
                version=tools.check(c)
                captured=c.execute('SELECT transaction_timestamp() AS time').fetchone()['time'].isoformat()
                active=rows(c,queue,"SELECT id::text AS id FROM {} WHERE phase<>'finished' ORDER BY id",['attempts'])
                receiving=rows(c,queue,"SELECT id FROM {} WHERE state='receiving' ORDER BY id",['uploads'])
                vm={schema:{} for schema in vm_schemas}
                # Capture the SingleRun registry/closed exports against this SQL
                # snapshot first. Its controls need protection only while those
                # files are read, not during the later bulk MultiRun capture.
                images={r['image'] for r in releases.values()}
                single_state=staging/('single-state' if stream is None else 'state')
                single_state.mkdir(mode=0o700)
                for schema in vm_schemas:
                    options=dict(stream=stream) if stream is not None and single_capture is None else {}
                    vm[schema].update((single_capture or capture)(c,queue.dsn,schema,single_state,state,**options))
                    images.update(vm[schema]['images'])
                vm_guards.close()
                # Do not keep SingleRun controls fenced while reading summaries.
                # Release the cache before any bulk file or publication walks.
                finish_visualiser=capture_summaries(state,staging,c,queue,summaries,stream=stream)
                summary_locks.close()
                # These hashes only require the retained SQL snapshot.
                database=table_inventory(c,queue)
                for schema in vm_schemas:
                    vm[schema]['database']=table_inventory(c,SimpleNamespace(schema=schema))
                if after_snapshot: after_snapshot()
                keys,roots=selected_files(c,queue,state)
                if any(destination.is_relative_to(Path(p['source'])) or Path(p['source']).is_relative_to(destination) for p in roots):
                    raise ArtifactError('Keep backups outside prepared input storage')
                # Release bundles/secrets are fixed; operator release changes are
                # fenced separately. Receiving uploads/new workspaces stay writable.
                for folder in ('releases','release'):
                    if (state/folder).exists():
                        keys.add_all(folder+'/'+k for k,v in walk(state/folder)
                            if stat.S_ISREG(v[2]) and not any(p.startswith('.pending-') for p in Path(k).parts))
                for key in ('session-secret','administrator-password.json','training-imports.json','.performance-fingerprint-key','performance-platform.json',
                            'release-retirement-policy.json','release-retirement.json',
                            'storage-budget.json','storage-budget-status.json'):
                    if (state/key).exists(): keys.add(key)
                estimate=0
                if stream is None:
                    estimate=sum((state/k).stat().st_size for k in keys)
                    estimate+=sum(v[3] for p in roots for _,v in walk(p['source']) if stat.S_ISREG(v[2]))
                if not has_space(parent,estimate):
                    raise ArtifactError('Insufficient free space for the complete online backup')
                tools.dump(staging/'database.dump',schema=[queue.schema,*vm_schemas],snapshot=snapshot)
                through=getattr(raw_copied,'through',None)
                if stream is None:
                    copy_selected(state,staging/'state',keys,through=through)
                    for entry in single_state.iterdir():os.rename(entry,staging/'state'/entry.name)
                    single_state.rmdir()
                else:
                    if 'training-imports.json' in keys:
                        # Validate the exact captured import metadata later, not
                        # a second read of a potentially newer live file.
                        file_hash(state,'training-imports.json',destination=staging/'state/training-imports.json')
                        del keys['training-imports.json']
                    stream.copy_selected(state,'state',keys,through=through)
                # Both paths have finished reading the selected live workspaces.
                # All subsequent reads use staged copies or other protected trees.
                if raw_copied is not None:
                    raw_copied()
                from .backup_visualiser import inventory as visualiser_inventory
                visualiser=finish_visualiser()
                for key in ('uploads','artifacts','execution'):
                    (staging/'state'/key).mkdir(mode=0o700,exist_ok=True)
                    if stream is not None: stream.mkdir('state/'+key)
                (staging/'prepared').mkdir(mode=0o700)
                if stream is not None: stream.mkdir('prepared')
                for root in roots:
                    if stream is None: root['tree'],_=copy_tree(Path(root['source']),staging/root['directory'],indexed=True)
                    else: root['tree']=stream.copy_tree(Path(root['source']),root['directory'])
                images.update(r['model_digest'] for r in rows(c,queue,'SELECT model_digest FROM {}',['prepared_locations']))
                # SingleRun exports are new backup-owned files, so inventory them
                # after capture without following unselected live container paths.
                if stream is None: tree=visualiser_inventory(staging/'state')
                else: tree=stream.copy_tree(staging/'state','state')
                manifest=dict(format=FORMAT,id=uuid4().hex,created_at=backup.utc(),pool_id=queue.pool_id,
                    schema=queue.schema,postgres_major=version,state_source=str(state),state_tree=tree,
                    prepared=roots,database=database,dump=file_hash(staging,'database.dump'),images=sorted(images),
                    default_release=next(iter(releases)),release_ids=list(releases),
                    omitted_caches=['download-cache','visualiser-working-files'],visualiser=visualiser,
                    recovery=dict(captured_at=captured,interrupted_attempts=[r['id'] for r in active],
                                  receiving_uploads=[r['id'] for r in receiving]),vm=vm)
                backup.training_imports(staging,manifest,state)
                write_attribution(staging); (staging/'COPYRIGHT.md').chmod(0o600)
                manifest['attribution']=file_hash(staging,'COPYRIGHT.md')
                if stream is None:
                    backup_inventory.write(staging,manifest)
                    backup.verify(staging); sync_tree(staging); publish(staging,destination)
                else:
                    stream.finish(staging,manifest)
        return manifest
    finally:
        if staging.exists(): shutil.rmtree(staging)


def recover_database(c, queue, manifest, target):
    """One deterministic, transactional conversion, only in an inactive target."""
    from psycopg import sql
    from jasmine_web.batch.policy import Policy, canonical, next_state
    from .backup_single import recover
    captured=datetime.fromisoformat(manifest['recovery']['captured_at'])
    c.execute(sql.SQL('SET LOCAL search_path TO {},pg_catalog').format(sql.Identifier(queue.schema)))
    active=rows(c,queue,'''SELECT a.*,j.state,j.auto_retry,j.cancel_requested,j.attempts,j.spent_seconds,
        j.retry_credit_seconds,j.stop_reason,e.policy,(p.policy->>'retry_delay_seconds')::integer AS retry_delay_seconds,
        e.owner_id,j.dataset_id,
        v.model_finished_at,v.deadline AS validation_deadline FROM {} a JOIN {} j ON j.id=a.job_id
        JOIN {} e ON e.id=j.experiment_id LEFT JOIN {} v ON v.attempt_id=a.id
        JOIN {} p ON p.id=a.pool_id
        WHERE a.phase<>'finished' ORDER BY a.id''',['attempts','jobs','experiments','attempt_validations','pools'])
    if [str(r['id']) for r in active] != manifest['recovery']['interrupted_attempts']:
        raise ArtifactError('Interrupted attempt inventory differs from the recovery snapshot')
    for row in active:
        at=max(captured,row['created_at'])
        spent=row['spent_seconds']+max(0,((row.get('model_finished_at') or at)-row['created_at']).total_seconds())
        policy=Policy(**row['policy'])
        authorised=queue._authorised(c,row['owner_id'],row['dataset_id'],at)
        outcome=('cancelled' if row['cancel_requested'] else row['stop_reason'] or ('revoked' if not authorised else
                 'time_limit' if at>=row['deadline'] or spent-row['retry_credit_seconds']>=policy.total_seconds else 'transient')
                 )
        state=next_state(outcome=outcome,cancelled=row['cancel_requested'],authorised=authorised,
            auto_retry=row['auto_retry'],attempts=row['attempts'],max_attempts=policy.max_attempts,
            spent_seconds=max(0,spent-row['retry_credit_seconds']),total_seconds=policy.total_seconds)
        if row.get('validation_deadline') and state!='cancelled':
            # A live snapshot omits unfinished private outputs. Preserve review
            # and validation history; never rerun its completed scientific model.
            state='review'
        evidence=hashlib.sha256((manifest['id']+':restored-interruption:'+str(row['id'])).encode()).hexdigest()
        c.execute(sql.SQL("UPDATE {} SET phase='finished',finished_at=%s,outcome=%s,stop_evidence=%s WHERE id=%s").format(
            sql.Identifier(queue.schema,'attempts')),(at,outcome,evidence,row['id']))
        c.execute(sql.SQL('UPDATE {} SET state=%s,spent_seconds=%s,eligible_at=%s WHERE id=%s').format(
            sql.Identifier(queue.schema,'jobs')),(state,spent,at+timedelta(seconds=row['retry_delay_seconds']),row['job_id']))
        # Live output is intentionally omitted. Keep confirmed growth for the
        # next attempt, but never replay an external change in the inactive copy.
        c.execute(sql.SQL("UPDATE {} SET state='aborted',finished_at=%s WHERE attempt_id=%s AND state='pending'").format(
            sql.Identifier(queue.schema,'resource_changes')),(at,row['id']))
        if row['current_resources']:
            c.execute(sql.SQL('UPDATE {} SET next_resources=%s::jsonb,next_heap_mib=%s,resource_wait=NULL WHERE id=%s').format(
                sql.Identifier(queue.schema,'jobs')),(canonical(row['current_resources']),row['heap_mib'],row['job_id']))
        # Partial scientific receipts cannot expose output omitted from this backup.
        c.execute(sql.SQL('UPDATE {} SET actual_seed=NULL,output_fingerprint=NULL WHERE attempt_id=%s').format(
            sql.Identifier(queue.schema,'repetitions')),(row['id'],))
    c.execute(sql.SQL('UPDATE {} SET released_at=%s WHERE released_at IS NULL').format(sql.Identifier(queue.schema,'reservations')),(captured,))
    for table in ('executor_bindings','processing_reservations','interactive_reservations'):
        c.execute(sql.SQL('DELETE FROM {}').format(sql.Identifier(queue.schema,table)))
    c.execute(sql.SQL('UPDATE {} SET interactive_cpu_recall_until=NULL').format(sql.Identifier(queue.schema,'pools')))
    c.execute(sql.SQL("UPDATE {} SET state='failed' WHERE state='receiving'").format(sql.Identifier(queue.schema,'uploads')))
    for schema,record in manifest['vm'].items(): recover(c,schema,record,target,manifest['id'],captured)


def recovery_inventory(c, queue, manifest, target):
    """Journal allowed conversion before commit, only from the exact native dump.

    Triggers can record transaction-time events. Hash the actual transaction,
    rather than running it twice and assuming both clocks will be identical.
    """
    from jasmine_web.batch.backup import table_inventory
    from .backup import mappings,relocate
    locations=rows(c,queue,'SELECT location FROM {}',['prepared_locations'])
    reverse=[(new,old) for old,new in mappings(manifest,target)]
    original={r['location']:relocate(r['location'],reverse) for r in locations}
    return dict(batch=table_inventory(c,queue,original_locations=original),
                vm={s:table_inventory(c,SimpleNamespace(schema=s)) for s in manifest['vm']})
