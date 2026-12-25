# (C) Copyright 2026, by Ross Richardson
# Verify SingleRun aggregate checks and optionally read every view of a local publication.
# @author ross richardson

from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from read import read as read_chart
from prepare import configuration, check_baseline, verify_calculator, FILES, REVISION


class PreparationTests(unittest.TestCase):
    def test_signed_seed_never_acquires_an_incorrect_unsigned_label(self):
        self.assertEqual(configuration('id', 1, '-606')['runs'], [])
        self.assertEqual(configuration('id', 1, '606')['runs'], [dict(seed='606')])
        self.assertEqual(configuration('id', 1, '0')['runs'], [dict(seed='0')])

    def test_must_cover_every_post_initial_year(self):
        row = dict(scenario='baseline', n_runs=1, year=2020, min_sample=20, mean_value=1)
        check_baseline([row, dict(row, year=2021)], 2019, 2021)
        for years in ([], [2019, 2020, 2021], [2020], [2021], [2020, 2022]):
            with self.assertRaises(ValueError):
                check_baseline([dict(row, year=y) for y in years], 2019, 2021)

    def test_single_run_and_small_samples(self):
        row = dict(scenario='baseline', n_runs=1, year=2020, min_sample=19, mean_value=None)
        check_baseline([row], 2019, 2020)
        for changes in (dict(n_runs=2), dict(scenario='scenario'), dict(mean_value=12), dict(min_sample=-1)):
            with self.assertRaises(ValueError):
                check_baseline([dict(row, **changes)], 2019, 2020)

    def test_manifest_alone_cannot_approve_modified_calculator(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / 'build.json').write_text(json.dumps(dict(revision=REVISION, files=FILES)))
            for name in FILES:
                (home / name).write_text('changed')
            with self.assertRaises(ValueError):
                verify_calculator(home)


def verify_views(root, sections):
    root = root.resolve(strict=True)
    receipt_bytes = (root / 'receipt.json').read_bytes()
    digest = hashlib.sha256(receipt_bytes).hexdigest()
    receipt = json.loads(receipt_bytes)
    try:
        read_chart(root, '0'*64, {}, sections)
    except ValueError:
        pass
    else:
        raise AssertionError('Accepted a changed receipt')
    content = (root / 'published.json').read_bytes()
    if hashlib.sha256(content).hexdigest() != receipt['sha256'] or receipt['run_id'] != root.name:
        raise ValueError('Changed publication or wrong run')
    expected = json.loads(content)['data']['rows']
    with ExitStack() as stack:
        fd = os.open(root / 'sections', os.O_DIRECTORY | os.O_RDONLY)
        stack.callback(os.close, fd)
        index = sections.private_file(fd, 'index.json')
        stack.callback(os.close, index)

        def read(**args):
            os.lseek(index, 0, 0)
            return json.loads(sections.execute(dict(args, sources=[index, fd],
                              sha256=receipt['sha256'], index_sha256=receipt['index_sha256'],
                              publication_limits=receipt['publication_limits'])))

        catalogue = read(operation='catalogue')
        if json.loads(read_chart(root, digest, {}, sections)) != catalogue:
            raise AssertionError('Different catalogue returned by session reader')
        count = 0
        rows = 0
        for variable in catalogue['variables']:
            for view in variable['views']:
                selection = dict(configurations=[root.name], variable=variable['name'],
                                 kind=view['kind'], stratifier=view['stratifier'])
                data = read(operation='view', selection=selection)
                selection.pop('configurations')
                if json.loads(read_chart(root, digest, selection, sections)) != data:
                    raise AssertionError('Session reader changed the selected data')
                values = data['series'][0]['rows']
                if len(values) != view['rows'] or not all(
                        r['variable'] == variable['name'] and r['stratifier'] == view['stratifier']
                        and r['n_runs'] == 1 for r in values):
                    raise ValueError('Incorrect chart selection')
                rows += len(values)
                count += 1
        if count != receipt['sections'] or rows != receipt['rows'] or rows != len(expected):
            raise ValueError('Incomplete result')
        print(f'{root.name} passed with {count} views and {rows} rows')


if __name__ == '__main__':
    if sys.argv[1:2] == ['--views'] and len(sys.argv) > 3:
        sys.path.insert(0, sys.argv[2])
        from jasmine_web.batch import aggregate_sections
        for publication in sys.argv[3:]:
            verify_views(Path(publication), aggregate_sections)
    else:
        unittest.main()
