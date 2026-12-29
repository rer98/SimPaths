#!/usr/bin/env python3
"""(C) Copyright 2026, by Ross Richardson

Build security candidates in private committed-source clones and a fresh Python
environment, preserving the laptop's scientific JARs, inputs and model catalogue.
Candidate images are never promoted. Existing native acceptance owns cleanup.
@author ross richardson
"""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from deploy._workflow import frontend_path
from deploy.acceptance.run_security_refresh import exclusive_trials
from deploy.acceptance.isolated_refresh_storage import (GIB, RESERVE, checkpoint,
    reserve_reports)

NOTICE = ('<!-- (C) Copyright 2026, by Ross Richardson\n'
          'Isolated security candidate source, dependency and workflow receipts.\n'
          '@author ross richardson -->\n\nThird-party source/packages retain their original licences and provenance.\n')


def digest(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Expected an ordinary protected file')
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def git(root, *arguments):
    return subprocess.check_output(['git', '-C', str(root), *arguments], text=True).strip()


def selected_sources(repositories):
    result = {}
    for name, root in repositories.items():
        revision = git(root, 'rev-parse', '--verify', 'HEAD')
        if not re.fullmatch(r'[a-f0-9]{40,64}', revision):
            raise ValueError('Invalid source commit')
        changed = set(git(root, 'diff', '--name-only', 'HEAD').splitlines())
        allowed = {'input/DatabaseCountryYear.xlsx','input/UKMOD/UKMODpolicySchedule.xlsx'} if name=='model' else set()
        if changed-allowed:
            raise ValueError('Commit tracked source changes before selecting candidates: '+name)
        result[name] = dict(path=str(root), commit=revision,
                            excluded_worktree_changes=sorted(changed))
    return result


def protected_files(repositories):
    model, frontend = repositories['model'], repositories['frontend']
    paths = [model/name for name in ('singlerun.jar','multirun.jar',
             'input/DatabaseCountryYear.xlsx','input/UKMOD/UKMODpolicySchedule.xlsx')]
    paths.append(frontend/'deploy/simpaths/models.json')
    return {str(path): digest(path) if path.exists() or path.is_symlink() else None
            for path in paths}


def verify_protected(receipt):
    if any((Path(path).exists() or Path(path).is_symlink()) if expected is None
           else digest(path) != expected for path, expected in receipt.items()):
        raise RuntimeError('Original scientific JARs, input workbooks or catalogue changed')


def clone_sources(selected, directory, log):
    directory.mkdir(mode=0o700)
    names = dict(core='JAS-mine-core', model='SimPaths', frontend='JAS-mine-web')
    clones = {}
    for name, record in selected.items():
        destination = directory/names[name]
        # Shared Git objects are read from the source repository. Working files,
        # refs and build outputs belong only to the private clone. Never use a
        # worktree, which would write administrative state in the original .git.
        subprocess.run(['git', 'clone', '--shared', '--no-hardlinks', '--no-checkout',
                        '--', record['path'], str(destination)],
                       check=True, stdout=log, stderr=subprocess.STDOUT, timeout=300)
        subprocess.run(['git', '-C', str(destination), '-c', 'core.hooksPath=/dev/null',
                        'checkout', '--detach', record['commit']],
                       check=True, stdout=log, stderr=subprocess.STDOUT, timeout=300)
        if git(destination, 'rev-parse', 'HEAD')!=record['commit'] or git(destination, 'status', '--porcelain'):
            raise RuntimeError('Private clone is not the selected clean commit')
        clones[name] = destination
    return clones


def acceptance_command(python, clones, output, maven, *, prune=False):
    # Sibling output keeps the existing acceptance lock in the SAME temporary
    # directory as quiet scientific campaigns. Nested acceptance output would
    # acquire a different lock and incorrectly permit overlapping heavy work.
    acceptance = output.with_name(output.name+'-acceptance')
    command = [str(python), str(clones['model']/'deploy/acceptance/run_security_refresh.py'),
        '--frontend', str(clones['frontend']), '--core', str(clones['core']),
        '--maven-repository', str(maven), '--output', str(acceptance)]
    if prune:
        command.append('--prune-build-cache')
    return command, acceptance


def run_owned(command, log, *, environment, cwd=None, timeout=None, guard_space=True):
    space=environment.get('TMPDIR') if guard_space else None
    def check_space():
        if space and shutil.disk_usage(space).free<3*GIB:
            raise RuntimeError('Refresh stopped: less than 3 GiB free; owned child cleanup precedes checkpointing')
    check_space()
    process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                               env=environment, cwd=cwd, start_new_session=True)
    deadline=time.monotonic()+timeout if timeout is not None else None
    try:
        while True:
            check_space()
            remaining=None if deadline is None else deadline-time.monotonic()
            if remaining is not None and remaining<=0:raise subprocess.TimeoutExpired(command,timeout)
            try:
                code=process.wait(timeout=min(1,remaining) if space and remaining is not None else
                                  1 if space else remaining)
                break
            except subprocess.TimeoutExpired:
                if not space:raise
    except BaseException:
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=900)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=30)
        raise
    if code:
        raise subprocess.CalledProcessError(code, command)


def verify_versions(packages, frontend, installer):
    versions = {item['name'].lower(): item['version'] for item in packages['packages']}
    pins = (frontend/'constraints-runtime.txt').read_text()
    oauth, = re.findall(r'^oauthlib==([^\s#]+)', pins, re.MULTILINE | re.IGNORECASE)
    if versions.get('pip') != installer or versions.get('oauthlib') != oauth:
        raise RuntimeError('Candidate installer or OAuth library differs from the reviewed pins')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frontend', type=Path, default=frontend_path())
    parser.add_argument('--core', type=Path, default=ROOT.parent/'JAS-mine-core')
    parser.add_argument('--maven-repository', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--prune-build-cache', action='store_true',
                        help='Explicitly allow the existing interactive builder to prune unused shared build cache')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    repositories = dict(core=args.core.expanduser().resolve(strict=True), model=ROOT,
                        frontend=args.frontend.expanduser().resolve(strict=True))
    maven = args.maven_repository.expanduser().resolve(strict=True)
    output = args.output.expanduser().absolute()
    if output.parent.resolve()!=Path(tempfile.gettempdir()).resolve():
        parser.error('Put --output directly inside TMPDIR so quiet trials share the same heavy-work lock')
    acceptance = output.with_name(output.name+'-acceptance')
    if any(path.exists() or path.is_symlink() for path in (output, acceptance)):
        parser.error('Choose a new output and acceptance directory')
    selected = selected_sources(repositories)
    if args.dry_run:
        print(json.dumps(dict(sources=selected, minimum_initial_free_gib=14,
            source_policy='committed files only; existing uncommitted workbooks are preserved',
            output=str(output), acceptance=str(output.with_name(output.name+'-acceptance')),
            profile='user-data', java_builds=['core','simpaths'],
            original_jars_overwritten=False, promoted=False), indent=2))
        return 0
    subprocess.run(['docker','info','--format','{{.ServerVersion}}'], check=True, timeout=30,
                   stdout=subprocess.DEVNULL)
    initial=14
    if shutil.disk_usage(output.parent).free<initial*GIB:
        raise RuntimeError('Need '+str(initial)+' GiB free initially; per-stage preparation/build/browser guards also apply')
    os.umask(0o077)
    originals = protected_files(repositories)
    report = dict(format='simpaths.isolated-security-refresh.v2', passed=False, promoted=False,
                  started_at=datetime.now(timezone.utc).isoformat(), sources=selected,
                  protected=originals, driver_sha256=digest(Path(__file__)),maven_repository=str(maven),
                  storage_helper_sha256=digest(Path(__file__).with_name('isolated_refresh_storage.py')),
                  profile='user-data')
    def save(path,value):checkpoint(path,value,reserve=output/RESERVE)
    with exclusive_trials(output.parent):
        output.mkdir(mode=0o700,exist_ok=False)
        reserve_reports(output)
        (output/'COPYRIGHT.md').write_text(NOTICE)
        try:
            with (output/'source-clones.log').open('x') as log:
                clones = clone_sources(selected, output/'sources', log)
            report['clones']={name:str(path) for name,path in clones.items()}
            save(output/'report.json',report)
            spec = importlib.util.spec_from_file_location('candidate_python_environment',
                clones['frontend']/'scripts/python_environment.py')
            helper = importlib.util.module_from_spec(spec); spec.loader.exec_module(helper)
            requirements = [clones['frontend']/name for name in
                ('requirements-vm-migration.txt','requirements-cloudrun.txt','tests/browser/requirements-batch.txt')]
            requirements.append(clones['model']/'deploy/multirun/requirements.txt')
            with (output/'dependencies.log').open('x') as log:
                python, packages = helper.create_environment(output/'venv', requirements, log, root=clones['frontend'])
            verify_versions(packages, clones['frontend'], helper.installer_version(clones['frontend']))
            save(output/'python-packages.json',packages)
            report['python_packages_sha256']=digest(output/'python-packages.json')
            save(output/'report.json',report)
            command, acceptance = acceptance_command(python, clones, output, maven, prune=args.prune_build_cache)
            report.update(command=command,acceptance=str(acceptance))
            verify_protected(originals)
        except BaseException as error:
            report['error_type']=type(error).__name__
            if isinstance(error,(ValueError,RuntimeError,OSError)):report['error']=str(error)
            try:
                verify_protected(originals)
                report['originals_unchanged']=True
            except Exception:
                report['originals_unchanged']=False
            report['finished_at']=datetime.now(timezone.utc).isoformat()
            save(output/'report.json',report)
            print('STOPPED: '+type(error).__name__+'; '+report.get('error','inspect private preparation logs')+'. Evidence retained.',flush=True)
            print('FAILED: '+str(output/'report.json'),flush=True)
            return 1
        save(output/'report.json',report)
    # The existing acceptance now acquires this same lock itself. If another
    # campaign starts in the small transition gap it refuses to run, never overlaps.
    print('Running isolated image/browser qualification; log: '+str(output/'acceptance.log'), flush=True)
    try:
        with (output/'acceptance.log').open('x') as log:
            run_owned(command, log, environment=dict(os.environ,TMPDIR=str(output.parent),
                                                     JASMINE_WEB_REPO=str(clones['frontend'])))
        native = json.loads((acceptance/'report.json').read_text())
        if (native.get('format') != 'simpaths.user-data-refresh.v1'
                or native.get('passed') is not True or native.get('promoted') is not False):
            raise RuntimeError('Candidate image/browser acceptance is incomplete')
        report['acceptance_sha256']=digest(acceptance/'report.json')
        report['passed']=True
    except (Exception, KeyboardInterrupt) as error:
        report['error_type']=type(error).__name__
        print('STOPPED: '+type(error).__name__+'; private clones, images and evidence retained.',flush=True)
    finally:
        try:
            verify_protected(originals)
            report['originals_unchanged']=True
        except Exception:
            report['originals_unchanged']=False;report['passed']=False
        report['finished_at']=datetime.now(timezone.utc).isoformat()
        save(output/'report.json',report)
    print(('PASSED: ' if report['passed'] else 'FAILED: ')+str(output/'report.json'),flush=True)
    return 0 if report['passed'] else 1


if __name__=='__main__':
    def interrupted(signum,frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupted)
    raise SystemExit(main())
