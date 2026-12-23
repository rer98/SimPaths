"""(C) Copyright 2026, by Ross Richardson

Create UK SingleRun Docker contexts for training and user-supplied data.

@author ross richardson
"""
import argparse
from pathlib import Path
import shutil
import sys
import zipfile


STARTUP = {
    'training': 'SimPathsTrainingStartup',
    'user-data': 'SimPathsUserDataStartup',
}


def package(profile, repo, output, visualiser_bundle=None):
    startup = STARTUP[profile]
    repo, output = repo.resolve(), output.resolve()
    if output.exists() or output.is_relative_to(repo) or repo.is_relative_to(output):
        raise ValueError('Use a new context directory outside the repository')
    jar = repo / 'singlerun.jar'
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
    selected = list((repo / 'input').glob('*.xlsx')) + list((repo / 'input').glob('*.xls'))
    for directory, suffixes in [('InitialPopulations/training', {'.csv'}),
                                ('EUROMODoutput/training', {'.txt', '.xlsx'})]:
        selected.extend(p for p in (repo / 'input' / directory).iterdir() if p.suffix.lower() in suffixes)
    # The configurable training profile is fixed to 2019. User-data startup
    # reads its example year from the supplied UK metadata and checks the CSV.
    required_files = ['EUROMODoutput/training/EUROMODpolicySchedule.xlsx']
    if profile == 'training':
        required_files.append('InitialPopulations/training/population_initial_UK_2019.csv')
    else:
        required_files.append('EUROMODoutput/training/DatabaseCountryYear.xlsx')
        guide = repo / 'input' / 'FILE_DESCRIPTIONS.md'
        if guide.exists():
            selected.append(guide)
        if not any(p.match('population_initial_UK_[0-9][0-9][0-9][0-9].csv') for p in selected):
            raise ValueError('Missing supplied training population')
    for required in required_files:
        if repo / 'input' / required not in selected:
            raise ValueError(f'Missing supplied training file: {required}')
    deployment = repo / f'deploy/web-{profile}'
    copies = [(p, p.relative_to(repo)) for p in selected]
    copies += [(repo / name, Path(name)) for name in ['singlerun.jar', 'webserver.properties', 'license.txt', 'COPYRIGHT.md']]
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
    args = parser.parse_args()
    package(profile, Path(__file__).resolve().parents[2], args.output.expanduser(), args.visualiser_bundle)
