# (C) Copyright 2026, by Ross Richardson
# Prepare and validate one private SingleRun publication inside the session.
# @author ross richardson

import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
from contextlib import ExitStack

HOME = Path(__file__).resolve().parent
MIB = 1024**2
# Pin both parts of the locally tested calculator. A manifest supplied with
# an alternative build is not sufficient to approve a different calculation.
REVISION = 'ab1c3370ac78bb63fb403c2ef31a790df05f0a36'
FILES = {
    'calculation.cjs': 'e9acb0dc4dbf6a934a6c9ff4c5c03d8cad2908d1f81bc58377da08fa48f8b49c',
    'runner.cjs': '7092eb2963c0effe429f13feef272ba5ef13285e065d7ab4b39d26ad30be22c6',
}


def verify_calculator(home):
    manifest = json.loads((home / 'build.json').read_bytes())
    if manifest['revision'] != REVISION:
        raise ValueError('Unexpected calculator revision')
    for name, expected in FILES.items():
        if (manifest['files'][name] != expected
                or hashlib.sha256((home / name).read_bytes()).hexdigest() != expected):
            raise ValueError('Unexpected calculator files')


def calculate(csv, work, seed):
    request = work / 'request.json'
    metrics, rows = work / 'metrics.json', work / 'rows.json'

    def invoke(value, descriptors=()):
        request.write_text(json.dumps(value), encoding='utf-8')
        subprocess.run(['node', '--max-old-space-size=384', str(HOME / 'runner.cjs'), str(request)],
                       pass_fds=descriptors, check=True, timeout=300, cwd=work,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    with ExitStack() as stack:
        def source(name):
            fd = os.open(csv / name, os.O_RDONLY | os.O_NOFOLLOW)
            stack.callback(os.close, fd)
            return fd
        person, unit = source('Person.csv'), source('BenefitUnit.csv')
        invoke(dict(operation='run', person_fd=person, benefit_fd=unit, role='baseline',
                    run=seed, output=str(metrics)), (person, unit))
    invoke(dict(operation='aggregate', metrics=[str(metrics)],
                outputs=[dict(role='baseline', path=str(rows))]))
    metrics.unlink()
    request.unlink()
    if rows.stat().st_size > 96 * MIB:
        raise ValueError('Excessive aggregate size')
    # Apply this after Node exits, before loading the aggregate rows.
    resource.setrlimit(resource.RLIMIT_AS, (896*MIB, 896*MIB))
    result = json.loads(rows.read_bytes())
    rows.unlink()
    return result


def check_baseline(rows, start, end):
    years = set()
    for row in rows:
        if (row['scenario'] != 'baseline' or row['n_runs'] != 1
                or type(row['year']) is not int or not start < row['year'] <= end
                or type(row['min_sample']) is not int or row['min_sample'] < 0
                or (row['min_sample'] < 20 and row['mean_value'] is not None)):
            raise ValueError('Invalid SingleRun aggregate')
        years.add(row['year'])
    if not years or len(years) != end - start:
        raise ValueError('Unexpected result years')


def configuration(run_id, number, seed):
    # The shared chart index accepts unsigned seed labels only. Keep signed
    # Java seeds in the private receipt instead of changing their value.
    runs = [] if int(seed) < 0 else [dict(seed=seed)]
    return dict(id=run_id, role='Baseline', name=f'Run {number}', runs=runs)


def publish(work, rows, run_id, number, seed, start, end):
    # Reuse only the file format, validation and chart reader. No database,
    # scheduling service or shared results directory is involved.
    sys.path.insert(0, str(HOME))
    from jasmine_web.batch import aggregate_sections as sections
    from jasmine_web.batch.aggregate_limits import AggregateLimits
    from jasmine_web.batch.visualiser import publication_bytes, validate_publication

    limits = AggregateLimits(artifact_bytes=96*MIB, comparison_bytes=128*MIB,
                             rows_per_series=200000, comparison_rows=400000)
    data = validate_publication(dict(rows=rows, notice='SingleRun simulation',
                                     comparison_available=False), limits=limits)
    check_baseline(rows, start, end)
    config = configuration(run_id, number, seed)
    public = dict(format='simpaths.visualiser.v1', configurations=[config], data=data)
    blob = publication_bytes(public, limits=limits)
    sha = hashlib.sha256(blob).hexdigest()
    result = work / 'result'
    result.mkdir()
    (result / 'published.json').write_bytes(blob)
    directory = result / 'sections'
    directory.mkdir()
    with ExitStack() as stack:
        fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
        stack.callback(os.close, fd)
        index = sections.build(public, sha, fd, maximum_bytes=96*MIB)
        if index.get('publication_space_exhausted'):
            raise ValueError('Chart storage limit')
        source = sections.private_file(fd, 'index.json')
        stack.callback(os.close, source)
        query = dict(publication_limits=limits.describe(), index_sha256=index['index_sha256'],
                     sha256=sha, sources=[source, fd])
        catalogue = json.loads(sections.execute(dict(query, operation='catalogue')))
        if not catalogue['variables'] or any(
                view['rows'] > sections.VIEW_ROWS or view['bytes'] > sections.VIEW_LIMIT
                for variable in catalogue['variables'] for view in variable['views']):
            raise ValueError('Chart outside reader bounds')
    receipt = dict(run_id=run_id, seed=seed, calculator=REVISION, sha256=sha, index_sha256=index['index_sha256'],
                   sections=index['sections'], rows=len(rows), publication_limits=limits.describe())
    (result / 'receipt.json').write_text(json.dumps(receipt), encoding='utf-8')


def main(csv, run_id, number, seed, start, end):
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (96*MIB, 96*MIB))
    verify_calculator(HOME)
    work = Path.cwd()
    rows = calculate(Path(csv), work, seed)
    publish(work, rows, run_id, int(number), seed, int(start), int(end))


if __name__ == '__main__':
    main(*sys.argv[1:])
