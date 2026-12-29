#!/usr/bin/env python3
"""(C) Copyright 2026, by Ross Richardson

Build isolated security-update candidates and run SingleRun private-boundary acceptance.
Records exact sources, runtime hashes and image identities; never promotes a catalogue.
@author ross richardson
"""
import argparse
from contextlib import contextmanager
from datetime import datetime,timezone
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import signal
import stat

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from deploy._workflow import frontend_path

from deploy.singlerun import release_checks as checks
from deploy.acceptance.isolated_refresh_storage import checkpoint, reserve_reports
from deploy.acceptance.run_interactive_rpc_acceptance import CASES

FORMAT = 'simpaths.user-data-refresh.v1'


def stages(frontend, core, output, work, maven_repository, stamp, *,
           prune_build_cache=False, retained_tag=None):
    tag = retained_tag or 'simpaths-interactive:uk-user-data-' + stamp
    maven = ['mvn', '-o', '-Djava.awt.headless=true', '-Dmaven.repo.local=' + str(maven_repository)]
    commands = [] if retained_tag else [
        ('core-build', core, [*maven, 'install']),
        ('simpaths-build', ROOT, [*maven, 'package']),
        ('interactive-user-data-image', ROOT, [
            sys.executable, str(ROOT/'deploy/build_local_images.py'),
            '--frontend', str(frontend), '--work-root', str(work), '--docker-storage-path', '/',
            '--profile', 'user-data', '--tag-suffix', stamp,
            *(['--prune-build-cache'] if prune_build_cache else [])]),
    ]
    commands.append(('interactive-browser', ROOT, [
        sys.executable, str(ROOT/'deploy/acceptance/run_interactive_rpc_acceptance.py'),
        '--frontend', str(frontend), '--user-data-image', tag, '--output', str(output/'interactive')]))
    return commands, tag


def image_record(client, tag, runtime, expected=None):
    image = client.images.get(tag)
    if expected and image.id != expected['image_id']:
        raise ValueError('Retained image tag changed')
    container = client.containers.create(image.id)
    try:
        if checks.archive_hash(container, '/app/app.jar') != runtime:
            raise ValueError('User-data image contains a different JAR')
        inputs = checks.archive_content_hashes(container, '/app/input')
        if not inputs:
            raise ValueError('Image has no input files')
    finally:
        container.remove()
    record = dict(tag=tag, image_id=image.id, runtime_jar_sha256=runtime, input_hashes=inputs)
    if expected is not None and record != expected:
        raise ValueError('Retained image inputs or identity changed')
    return record


def resume_record(directory):
    report = json.loads((directory/'report.json').read_text())
    if (report.get('format') != FORMAT or report.get('promoted') is not False
            or report.get('passed') is not False):
        raise ValueError('Resume requires a failed user-data rehearsal')
    completed = [s['name'] for s in report['stages'][:3] if s.get('passed') is True]
    if completed != ['core-build', 'simpaths-build', 'interactive-user-data-image']:
        raise ValueError('Resume requires both Java builds and the user-data image')
    record = report['image']
    if (not re.fullmatch(r'simpaths-interactive:uk-user-data-security-[0-9-]+', record['tag'])
            or not record['input_hashes'] or record['runtime_jar_sha256'] != report['runtime_jar_sha256']):
        raise ValueError('Invalid user-data image receipt')
    path = directory/'source-inventory.json'
    if checks.digest(path) != report['source_inventory_sha256']:
        raise ValueError('Retained source inventory changed')
    return report, json.loads(path.read_text())


def verify_browser(browser, image):
    private = browser.get('private_rpc') or {}
    if (browser.get('passed') is not True or browser.get('cleanup') is not True
            or browser.get('profile') != 'user-data' or browser.get('memory_trial') is not False
            or private.get('closed') is not True or private.get('errors') != []
            or list(browser.get('images', {}).values()) != [image['image_id']]):
        raise ValueError('Browser image, private shutdown or cleanup was not verified')
    results = browser.get('checks', [])
    if ([item['name'] for item in results] != list(CASES)
            or any(item.get('passed') is not True for item in results)):
        raise ValueError('All user-data browser cases must pass')


def require_browser_space(output,minimum_gib=8):
    """Preparation needs working space after image builds have consumed disk space."""
    for path in (Path(output).parent,Path('/')):
        free=shutil.disk_usage(path).free/1024**3
        if free<minimum_gib:
            raise RuntimeError(f'Browser preparation needs at least {minimum_gib:g} GiB free before launch; '
                               f'{path} has {free:.2f} GiB. No interactive acceptance models were started.')


@contextmanager
def exclusive_trials(directory):
    """Use the quiet benchmark's private lock; refuse overlapping heavy work."""
    fd=os.open(directory/'.simpaths-research-sequence.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode & 0o077:
            raise ValueError('Expected a private benchmark lock owned by the current user')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:os.close(fd)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frontend', type=Path, default=frontend_path())
    parser.add_argument('--core', type=Path, default=ROOT.parent/'JAS-mine-core')
    parser.add_argument('--maven-repository', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--resume-from', type=Path,
                        help='Verify a failed run’s completed user-data image and rerun every browser case')
    parser.add_argument('--prune-build-cache', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    for name in ('frontend','core','maven_repository'):
        setattr(args,name,getattr(args,name).expanduser().resolve(strict=True))
    args.output = args.output.expanduser().absolute()
    prior = prior_sources = None
    if args.resume_from:
        args.resume_from = args.resume_from.expanduser().resolve(strict=True)
        prior, prior_sources = resume_record(args.resume_from)
    stamp = 'security-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
    commands, tag = stages(args.frontend, args.core, args.output,
        args.output.parent/'security-image-contexts', args.maven_repository, stamp,
        prune_build_cache=args.prune_build_cache, retained_tag=prior['image']['tag'] if prior else None)
    if args.dry_run:
        print(json.dumps(dict(stages=commands, candidates=[tag], promote=False, cases=CASES), default=str, indent=2))
        return 0
    import docker
    client = docker.from_env()
    client.ping()
    os.umask(0o077)
    with exclusive_trials(args.output.parent):
        return qualify(args, client, commands, tag, prior, prior_sources)


def qualify(args, client, commands, tag, prior, prior_sources):
    args.output.mkdir(mode=0o700, exist_ok=False)
    reserve = reserve_reports(args.output)
    report = dict(format=FORMAT, passed=False, promoted=False,
                  started=datetime.now(timezone.utc).isoformat(), stages=[])
    def save():
        checkpoint(args.output/'report.json', report, reserve=reserve)
    def inventory():
        return {name: checks.source_inventory(repo, include_inputs=True)
                for name, repo in dict(core=args.core, simpaths=ROOT, frontend=args.frontend).items()}
    jar = ROOT/'singlerun.jar'
    try:
        (args.output/'COPYRIGHT.md').write_text(
            '<!-- (C) Copyright 2026, by Ross Richardson\n'
            'User-data refresh manifests, source inventories and browser evidence.\n'
            '@author ross richardson\n-->\n')
        sources = inventory()
        path = args.output/'source-inventory.json'
        checkpoint(path, sources, reserve=reserve)
        report['source_inventory_sha256'] = checks.digest(path)
        if prior:
            if prior_sources != sources or checks.digest(jar) != prior['runtime_jar_sha256']:
                raise ValueError('Retained sources, inputs or runtime changed')
            report['runtime_jar_sha256'] = prior['runtime_jar_sha256']
            report['image'] = image_record(client, tag, report['runtime_jar_sha256'], prior['image'])
            report['resumed_from'] = str(args.resume_from)
            report['stages'] = prior['stages'][:3]
        save()
        for name, cwd, command in commands:
            if inventory() != sources:
                raise RuntimeError('Source files changed during security refresh')
            if name == 'interactive-browser':
                require_browser_space(args.output)
                image_id = report['image']['image_id']
                if client.images.get(tag).id != image_id or checks.digest(jar) != report['runtime_jar_sha256']:
                    raise ValueError('Candidate image or runtime changed before browser acceptance')
                # Bind the browser to the inspected image even if someone later retags it.
                command = list(command)
                command[command.index('--user-data-image') + 1] = image_id
            print('Starting '+name+'; log: '+str(args.output/(name+'.log')),flush=True)
            detail = dict(name=name, passed=False, command=command, cwd=str(cwd))
            report['stages'].append(detail)
            save()
            with (args.output/(name+'.log')).open('w') as log:
                process=subprocess.Popen(command,cwd=cwd,env=dict(os.environ,TMPDIR=str(args.output.parent)),
                    stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,start_new_session=True)
                try:
                    for line in process.stdout:
                        log.write(line);log.flush();print(line,end='',flush=True)
                    if process.wait():raise RuntimeError(name+' failed; inspect its log')
                except BaseException:
                    if process.poll() is None:
                        # Only this owned stage has a new process group. Let its
                        # Python fixtures run their cleanup before escalation.
                        os.killpg(process.pid,signal.SIGINT)
                        try:process.wait(timeout=720)
                        except subprocess.TimeoutExpired:
                            os.killpg(process.pid,signal.SIGKILL);process.wait()
                    raise
                finally:process.stdout.close()
            if name == 'simpaths-build':
                report['runtime_jar_sha256'] = checks.digest(jar)
            elif name == 'interactive-user-data-image':
                report['image'] = image_record(client, tag, report['runtime_jar_sha256'])
            elif name == 'interactive-browser':
                browser = json.loads((args.output/'interactive/report.json').read_text())
                verify_browser(browser, report['image'])
                report['interactive'] = browser
                report['acceptance_checks'] = browser['checks']
            detail['passed'] = True
            save()
        if (inventory() != sources or checks.digest(jar) != report['runtime_jar_sha256']
                or client.images.get(tag).id != report['image']['image_id']):
            raise RuntimeError('Source, runtime or image changed during acceptance')
        report['interactive_image_ids'] = {tag: report['image']['image_id']}
        report['interactive_input_hashes'] = {tag: report['image']['input_hashes']}
        report['passed'] = True
    except (Exception,KeyboardInterrupt) as error:
        report['error_type']=type(error).__name__
        if isinstance(error,(ValueError,RuntimeError)):
            report['error']=str(error)
        print('STOPPED: '+type(error).__name__+'; candidate images and evidence retained.',file=sys.stderr)
    finally:
        report['finished']=datetime.now(timezone.utc).isoformat()
        save()
        print(('PASSED: ' if report['passed'] else 'FAILED: ')+str(args.output/'report.json'),flush=True)
    return 0 if report['passed'] else 1


if __name__=='__main__':
    def interrupted(signum,frame):raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupted)
    raise SystemExit(main())
