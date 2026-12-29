"""(C) Copyright 2026, by Ross Richardson

Disposable upload/preparation/queue proof using public training files as uploads.
No private data, app session, source workbook edits or image rebuilds are needed.
@author ross richardson
"""
import argparse
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from deploy.multirun.artifacts import ArtifactError, fingerprint, write_attribution, write_json
from deploy.multirun.dataset_service import prepare_owned, publish_provider
from deploy.multirun.docker_verification import UnconfirmedVerification
from deploy.multirun.container_adapter import container_submission
from deploy.multirun.compare_native import proof_configuration
from deploy.uk_training import TRAINING_YEAR
from deploy.multirun.run_queue_proof import execute_proof


def public_example_inputs():
    # Include the base-price system even though the experiment starts later.
    policy_years = (2015, TRAINING_YEAR, TRAINING_YEAR + 1)
    files = [ROOT/f'input/InitialPopulations/training/training_population_initial_UK_{TRAINING_YEAR}.csv',
             *(ROOT/f'input/UKMOD/UKMODoutput/training/uk_{year}_std.txt' for year in policy_years)]
    request = dict(year=TRAINING_YEAR, schedule=[
        [f'uk_{year}_std.txt', str(year), str(year), 'Training example'] for year in policy_years])
    return files, request


def receive_public_inputs(service,owner,files,*,output,**preparation):
    """Reject malformed content before replacing its required logical filename."""
    # Simulate an ordinary upload. Only the distributed example has this prefix.
    population_name = files[0].name.removeprefix("training_")
    policies=[]
    for path in files[1:]:
        with path.open('rb') as stream:
            policies.append(service.receive(owner,path.name,stream,expected_bytes=path.stat().st_size))
    print('Checking rejection of an invalid population upload',flush=True)
    body=b'invalid\n1\n'
    invalid=service.receive(owner,population_name,io.BytesIO(body),expected_bytes=len(body))
    try:
        prepare_owned(service,owner,[invalid,*policies],output=output,**preparation)
    except ArtifactError as error:
        log=output/'preparation.log'
        # A filename conflict, missing source, runtime failure or full disk is
        # not evidence that the native population validator rejected the CSV.
        if (str(error)!='Input preparation failed; see preparation.log' or not log.is_file()
                or 'Preparation failed while validating selected files.' not in log.read_text()):
            raise
        if (output/'receipt.json').exists():
            raise RuntimeError('Failed preparation published a receipt')
    else:
        raise RuntimeError('Invalid population was accepted')
    cleared=service.clear_uploads(owner,[invalid])
    if cleared!=dict(removed=[invalid],retained=[]):
        raise RuntimeError('Malformed proof upload was not removed')
    with files[0].open('rb') as stream:
        population=service.receive(owner,population_name,stream,expected_bytes=files[0].stat().st_size)
    return [population,*policies]


def selected_release(state,release_id,image):
    """Verify an immutable staged release; never select a new service default."""
    from deploy.multirun.releases import ReleaseRegistry
    records=ReleaseRegistry(state).inventory()
    if release_id not in records:
        raise ArtifactError('Requested proof release is unavailable')
    record=records[release_id]
    if 'runner' not in record or record['image']!=image:
        raise ArtifactError('Use the frozen release runtime and retained adapters')
    return record


def proof_preflight():
    """Leave preparation, one short-run workspace and fixture-service headroom."""
    directory=Path(tempfile.gettempdir())
    if shutil.disk_usage(directory).free < 6*1024**3:
        raise ArtifactError('This public-input proof needs at least 6 GiB free in its temporary filesystem')
    memory=dict(line.split(':',1) for line in Path('/proc/meminfo').read_text().splitlines())
    if int(memory['MemAvailable'].split()[0])*1024 < 7*1024**3:
        raise ArtifactError('This proof needs at least 7 GiB available RAM for preparation and test services')


def execute(output):
    from jasmine_web.batch.datasets import Datasets
    from jasmine_web.batch.policy import Resources, NotFound
    from jasmine_web.batch.store import Queue
    from psycopg import sql
    output.mkdir(mode=0o700)
    write_attribution(output)
    work=Path(tempfile.mkdtemp(prefix='simpaths-upload-proof-'))
    queue=Queue(os.environ['JASMINE_BATCH_TEST_DSN'],'inputs',schema='proof_inputs_'+uuid4().hex)
    report=dict(passed=False,workspace=str(work),cleanup=False)
    safe=True
    try:
        release_id=os.environ.get('SIMPATHS_INPUT_RELEASE_ID')
        release_state=os.environ.get('SIMPATHS_INPUT_RELEASE_STATE')
        if bool(release_id)!=bool(release_state):
            raise ArtifactError('Supply both proof release state and ID')
        retained=selected_release(release_state,release_id,os.environ['SIMPATHS_INPUT_IMAGE']) if release_state else None
        if retained:
            report.update(release_id=release_id,model=fingerprint(retained['jar']),
                          runtime_image_id=retained['image'])
        queue.migrate()
        queue.create_pool(Resources(**retained['resource_policy']['preparation']) if retained
                          else Resources(2000,5120,12288))
        queue.approve('owner')
        service=Datasets(queue,work/'uploads')
        files,request=public_example_inputs()
        kwargs=dict(defaults=retained['defaults'] if retained else ROOT/'input',request=request,
                    jar=retained['jar'] if retained else ROOT/'multirun.jar',
                    image=os.environ['SIMPATHS_INPUT_IMAGE'],frontend=Path(os.environ['SIMPATHS_INPUT_FRONTEND']))
        ids=receive_public_inputs(service,'owner',files,output=work/'invalid',**kwargs)
        report['invalid_population_rejected']=True
        print('Preparing uploaded public examples with the existing validators',flush=True)
        if os.environ.get('SIMPATHS_QUEUED_PREPARATION') == '1':
            from deploy.multirun.queued_preparation_proof import prepare_queued
            options=dict(retained_release=(release_id,retained)) if retained else {}
            result=prepare_queued(service,'owner',ids,output=work/'prepared',**kwargs,**options)
            report['preparation_dispatcher_restart']=result['dispatcher_restart']
            report['preparation_temporary_payload_removed']=json.loads(
                (work/'prepared/preparation-cleanup.json').read_text())['temporary_payload_removed']
        else:
            if retained:raise ArtifactError('Frozen release proof requires queued preparation')
            result=prepare_owned(service,'owner',ids,output=work/'prepared',**kwargs)
        prepared=result['prepared']
        receipt=result['receipt']
        report['prepared_fingerprint']=receipt['sha256']
        # Exercise the model/platform boundary using the actual prepared receipt.
        config=proof_configuration(request['year']).editable_configuration()
        if retained:config['model_release']=release_id
        config['dataset_revision']=result['dataset_id']
        args=container_submission(config,prepared,receipt['identity']['source_image'])
        experiment=queue.submit('owner','owned-example',**args,resources=Resources(2000,4096,10240))
        raw=service.register_artifact(experiment,'a'*64)
        assert service.download('owner',raw)=='a'*64
        provider=publish_provider(service,prepared)
        queue.grant_dataset('owner',provider)
        config['dataset_revision']=provider
        args=container_submission(config,prepared,receipt['identity']['source_image'])
        exp2=queue.submit('owner','provider-example',**args,resources=Resources(2000,4096,10240))
        raw2=service.register_artifact(exp2,'b'*64)
        try:
            service.download('owner',raw2)
        except NotFound:
            report['provider_raw_download_denied']=True
        else:
            raise RuntimeError('Provider artifact was exposed')
        # Native runs use a second disposable queue and the same retained original.
        os.environ['SIMPATHS_QUEUE_PREPARED']=str(prepared)
        os.environ['SIMPATHS_QUEUE_PROOF_IMAGE']=receipt['identity']['source_image']
        safe=False
        try:
            queued=execute_proof(output/'queued-runs')
        finally:
            status=output/'queued-runs/report.json'
            if status.is_file():
                safe=json.loads(status.read_text()).get('workspaces_cleaned') is True
        report['queued_runs_passed']=queued['passed']
        if not queued['workspaces_cleaned']:
            safe=False
            raise RuntimeError('Queue workspace cleanup was not confirmed')
        report['passed']=True
    except UnconfirmedVerification:
        safe=False
        raise
    finally:
        for sub in ('invalid','prepared'):
            if (work/sub).is_dir():
                evidence=output/sub
                evidence.mkdir(exist_ok=True)
                for name in ('preparation.log','compile.log','receipt.json','preparation-cleanup.json'):
                    if (work/sub/name).is_file():
                        shutil.copyfile(work/sub/name,evidence/name)
                if (work/sub/'attempt-diagnostics').is_dir():
                    shutil.copytree(work/sub/'attempt-diagnostics',evidence/'attempt-diagnostics')
        if safe:
            shutil.rmtree(work)
            with queue._connection() as c:
                c.execute(sql.SQL('DROP SCHEMA IF EXISTS {} CASCADE').format(sql.Identifier(queue.schema)))
            report['cleanup']=True
        write_json(output/'report.json',report)
    print(f"PASSED: {output}/report.json")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frontend',type=Path)
    parser.add_argument('--image',help='Installed runtime image; defaults to the selected release or legacy user-data tag')
    parser.add_argument('--release-state',type=Path,help='Private staged release registry to verify, without changing its default')
    parser.add_argument('--release',help='Content-based retained release ID to validate')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--queued-preparation',action='store_true',help='Also prove durable preparation and dispatcher replacement')
    parser.add_argument('--proof-only',action='store_true',help='Skip the separately tested generic queue suite; run the native model proof only')
    parser.add_argument('--execute-proof',action='store_true',help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.execute_proof:
        execute(args.output)
        return 0
    if not args.frontend:
        parser.error('--frontend is required')
    if bool(args.release_state)!=bool(args.release):
        parser.error('--release-state and --release must be supplied together')
    if args.release_state and not args.queued_preparation:
        parser.error('Use --queued-preparation to test the retained release adapters')
    proof_preflight()
    env=dict(os.environ)
    for name in ('SIMPATHS_INPUT_RELEASE_STATE','SIMPATHS_INPUT_RELEASE_ID'):
        env.pop(name,None)
    if args.release_state:
        from deploy.multirun.releases import ReleaseRegistry
        state=args.release_state.expanduser().resolve(strict=True)
        records=ReleaseRegistry(state).inventory()
        if args.release not in records:parser.error('Requested staged release is unavailable')
        selected=records[args.release]['image']
        image=subprocess.check_output(['docker','image','inspect',args.image or selected,'--format','{{.Id}}'],text=True).strip()
        selected_release(state,args.release,image)
        env.update(SIMPATHS_INPUT_RELEASE_STATE=str(state),SIMPATHS_INPUT_RELEASE_ID=args.release)
    else:
        image=subprocess.check_output(['docker','image','inspect',args.image or 'simpaths-interactive:uk-user-data',
                                       '--format','{{.Id}}'],text=True).strip()
    env.update(SIMPATHS_INPUT_IMAGE=image,SIMPATHS_INPUT_FRONTEND=str(args.frontend.resolve()),
               SIMPATHS_QUEUED_PREPARATION='1' if args.queued_preparation else '0')
    command=[sys.executable,str(args.frontend.resolve()/'scripts/test_batch_queue.py'),
        '--output',str(args.output.resolve()),'--docker-tests','--proof-script',str(Path(__file__).resolve()),
        '--proof-requirements',str(Path(__file__).with_name('requirements.txt'))]
    if args.proof_only:command.append('--proof-only')
    return subprocess.call(command,env=env)


if __name__=='__main__':
    raise SystemExit(main())
