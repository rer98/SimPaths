#!/usr/bin/env python3
"""(C) Copyright 2026, by Ross Richardson

Verify the training context excludes existing databases and ordinary private data.

@author ross richardson
"""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

spec = importlib.util.spec_from_file_location('training_package', Path(__file__).with_name('package_image.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PackagingTests(unittest.TestCase):
    def test_only_supplied_training_sources_and_workbooks_are_copied(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / 'repo'
            fixtures = ['input/UKMOD/UKMODpolicySchedule.xlsx',
                        'input/InitialPopulations/training/training_population_initial_UK_2021.csv',
                        'input/UKMOD/UKMODoutput/training/UKMODpolicySchedule.xlsx',
                        'input/UKMOD/UKMODoutput/training/uk_2019_std.txt',
                        'input/input.mv.db', 'input/private.csv', 'input/UKMOD/UKMODoutput/private.txt',
                        'input/InitialPopulations/private.csv', 'input/model_parameters/economic_time_series.xlsx',
                        'webserver.properties', 'license.txt', 'COPYRIGHT.md',
                        'deploy/web-training/Dockerfile', 'deploy/web-training/README.md']
            fixtures += [f'input/UKMOD/UKMODoutput/training/uk_{year}_std.txt'
                         for year in range(2011, 2027) if year != 2019]
            for relative in fixtures:
                path = repo / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('fixture')
            with zipfile.ZipFile(repo / 'singlerun.jar', 'w') as archive:
                archive.writestr('simpaths/experiment/SimPathsInputCompaction.class', b'fixture')
                archive.writestr('simpaths/experiment/SimPathsTrainingStartup.class', b'fixture')
                archive.writestr('microsim/web/server/DatabaseQueryAccess.class', b'fixture')
                archive.writestr('microsim/web/server/BackendAuth.class', b'fixture')
                archive.writestr('microsim/web/server/WorkbookBudget.class', b'fixture')
            output = root / 'context'
            module.package(repo, output)
            for relative in ['input/input.mv.db', 'input/private.csv', 'input/UKMOD/UKMODoutput/private.txt',
                             'input/InitialPopulations/private.csv']:
                self.assertFalse((output / relative).exists())
            self.assertFalse((output/'worker').exists())
            self.assertEqual((output/'Dockerfile').read_text(), 'fixture')
            with self.assertRaisesRegex(ValueError, 'Visualiser'):
                module.package(repo, root/'candidate', root/'bundle')
            self.assertTrue((output / 'input/model_parameters/economic_time_series.xlsx').exists())
            self.assertTrue((output / 'input/UKMOD/UKMODoutput/training/uk_2019_std.txt').exists())
            with self.assertRaises(ValueError):
                module.package(repo, output)

            # A matched candidate adds only the worker to the usual context.
            with zipfile.ZipFile(repo/'singlerun.jar', 'a') as archive:
                for name in ('simpaths/experiment/SimPathsVisualiser.class',
                             'microsim/web/server/CompletedRun.class',
                             'microsim/web/server/WebBuildQueue.class',
                             'microsim/web/SimulationServer$RunResults.class'):
                    archive.writestr(name, b'fixture')
            fragment = repo/'deploy/singlerun/Dockerfile.inc'
            fragment.parent.mkdir()
            fragment.write_text(Path(__file__).resolve().parents[1].joinpath('singlerun/Dockerfile.inc').read_text())
            bundle = root/'bundle'
            for path in (bundle/'worker/prepare.py', bundle/'viewer/viewer.js'):
                path.parent.mkdir(parents=True)
                path.write_text('fixture')
            verifier = Mock()
            verifier.verify.return_value = 'a'*64
            candidate = root/'candidate'
            with patch.dict('sys.modules', bundle=verifier):
                module.package(repo, candidate, bundle)
            verifier.verify.assert_called_once_with(bundle)
            self.assertTrue((candidate/'worker/prepare.py').is_file())
            self.assertFalse((candidate/'viewer').exists())
            dockerfile = (candidate/'Dockerfile').read_text()
            self.assertIn('mkdir -m 0700 /app/.simpaths-visualiser', dockerfile)
            self.assertIn('chown 10001:10001 /app/.simpaths-visualiser', dockerfile)
            self.assertIn('ENV SIMPATHS_VISUALISER_HOME=', dockerfile)
            self.assertEqual(dockerfile.split('USER ')[-1].splitlines()[0], '10001:10001')
            self.assertIn('org.simpaths.visualiser.bundle="'+'a'*64+'"', dockerfile)


if __name__ == '__main__':
    unittest.main()
