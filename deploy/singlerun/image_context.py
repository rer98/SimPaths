"""(C) Copyright 2026, by Ross Richardson

Create UK SingleRun Docker contexts for training and user-supplied data.

@author ross richardson
"""
import argparse
import runpy
from pathlib import Path
import shutil
import sys
import zipfile


STARTUP = {
    'training': 'SimPathsTrainingStartup',
    'user-data': 'SimPathsUserDataStartup',
}


def package(profile, repo, output, visualiser_bundle=None, paired_build=None):
    startup = STARTUP[profile]
    repo, output = repo.resolve(), output.resolve()
    if output.exists() or output.is_relative_to(repo) or repo.is_relative_to(output):
        raise ValueError('Use a new context directory outside the repository')
    jar = repo / 'singlerun.jar'
    if paired_build:
        if profile != 'user-data':
            raise ValueError('Paired builds are for the UK user-data profile')
        paired = runpy.run_path(str(Path(__file__).with_name('paired_build.py')))
        jar, jar_digest = paired['verify'](repo, paired_build)
    with zipfile.ZipFile(jar) as archive:
        if not {f'simpaths/experiment/{startup}.class',
                'simpaths/experiment/SimPathsInputCompaction.class',
                'microsim/web/server/DatabaseQueryAccess.class',
                'microsim/web/server/BackendAuth.class',
                'microsim/web/server/WorkbookBudget.class'}.issubset(archive.namelist()):
            raise ValueError('Build the updated SimPaths jar first')
        if profile == 'user-data' and not {
                'simpaths/experiment/SimPathsDefaultPackage.class',
                'simpaths/experiment/SimPathsPreparedDefaults.class',
                'simpaths/experiment/SimPathsDonorInflation.class',
                'simpaths/experiment/SimPathsPreparedPopulation.class',
                'simpaths/experiment/SimPathsPreparedDonors.class',
                'simpaths/experiment/SimPathsPreparedDonors$Reuse.class',
                'simpaths/experiment/SimPathsSampleCheck.class'}.issubset(archive.namelist()):
            raise ValueError('Rebuild SimPaths with verified SingleRun defaults')
        if profile == 'user-data' and not {
                'simpaths/experiment/SimPathsQuotaCheck.class',
                'microsim/web/server/SessionStorage.class'}.issubset(archive.namelist()):
            raise ValueError('Rebuild the UK user-data JAR with the Docker quota check and matching JAS-mine-core')
        if visualiser_bundle and not {
                'simpaths/experiment/SimPathsVisualiser.class',
                'microsim/web/server/CompletedRun.class',
                'microsim/web/server/WebBuildQueue.class',
                'microsim/web/SimulationServer$RunResults.class'}.issubset(archive.namelist()):
            raise ValueError('Rebuild SimPaths with the SingleRun Visualiser and matching JAS-mine-core')
    if visualiser_bundle:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        try:
            from bundle import verify
        finally:
            sys.path.pop(0)
        visualiser_bundle = visualiser_bundle.expanduser().absolute()
        if output.is_relative_to(visualiser_bundle.resolve()):
            raise ValueError('Keep the context outside the Visualiser bundle')
        manifest = verify(visualiser_bundle)
    # Use the release survey. DatabaseCountryYear describes an already prepared database.
    source = repo / 'input'
    profile_files = runpy.run_path(str(Path(__file__).resolve().parents[1] / "uk_training.py"))
    _, examples = profile_files["training_files"](source)
    active = source / profile_files["SCHEDULE"]
    if not active.is_file():
        raise ValueError(f"Missing supplied training file: {active.name}")
    selected = [active, *examples.values()]
    if profile == 'user-data' and (source / 'FILE_DESCRIPTIONS.md').is_file():
        selected.append(source / 'FILE_DESCRIPTIONS.md')
    deployment = repo / f'deploy/web-{profile}'
    copies = [(p, p.relative_to(repo)) for p in selected]
    copies += [(repo / name, Path(name)) for name in ['webserver.properties', 'license.txt', 'COPYRIGHT.md']]
    copies.append((jar, Path('singlerun.jar')))
    copies += [(deployment / name, Path(name)) for name in ['Dockerfile', 'README.md']]
    if visualiser_bundle:
        # Keep the dashboard out of the image and the worker out of the web directory.
        copies.extend((p, p.relative_to(visualiser_bundle))
                      for p in (visualiser_bundle/'worker').rglob('*') if p.is_file())
    for source, _ in copies:
        if source.is_symlink() or not source.is_file():
            raise ValueError(f'Expected regular file: {source}')
    size = sum(source.stat().st_size for source, _ in copies)
    ancestor = output.parent
    while not ancestor.exists():
        ancestor = ancestor.parent
    if shutil.disk_usage(ancestor).free < size:
        raise ValueError(f'Context requires at least {size / 1024**3:.2f} GiB free, plus Docker preparation space')
    output.mkdir(parents=True)
    for source, relative in copies:
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if paired_build and relative == Path('singlerun.jar'):
            pending = target.with_suffix('.pending')
            shutil.copy2(source, pending)
            if paired['sha'](pending) != jar_digest:
                raise ValueError('SingleRun JAR changed during context creation')
            pending.rename(target)
        else:
            shutil.copy2(source, target)
    if visualiser_bundle:
        fragment = (repo/'deploy/singlerun/Dockerfile.inc').read_text()
        with (output/'Dockerfile').open('a') as dockerfile:
            dockerfile.write('\n' + fragment + f'\nLABEL org.simpaths.visualiser.bundle="{manifest}"\n')
    print(f'Context ready: {output}')
    if profile == 'training':
        print('Image preparation needs additional Docker storage and at least 3 GiB Java heap.')
    else:
        print('Image preparation uses a 3 GiB JVM and a separate worker with a 4 GiB default heap. Allow space for staging and compaction.')


def main(profile, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--visualiser-bundle', type=Path, help='Include the verified private SingleRun worker')
    if profile == 'user-data':
        parser.add_argument('--paired-build', type=Path, help='Use the JAR from a verified paired build receipt')
    args = parser.parse_args()
    receipt = getattr(args, 'paired_build', None)
    package(profile, Path(__file__).resolve().parents[2], args.output.expanduser(), args.visualiser_bundle,
            receipt.expanduser().absolute() if receipt else None)
