#!/usr/bin/env python3
"""(C) Copyright 2026, by Ross Richardson

Verify the user-data context excludes existing databases and ordinary private data.

@author ross richardson
"""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

spec = importlib.util.spec_from_file_location('user_data_package', Path(__file__).with_name('package_image.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PackagingTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('dpkg'), 'needs Debian version comparison')
    def test_expat_minimum_for_uk_user_data(self):
        lines = Path(__file__).with_name('Dockerfile').read_text().splitlines()
        guard, = [line.strip().removeprefix('&& ').rstrip(' \\') for line in lines
                  if 'dpkg-query' in line and 'libexpat1' in line]
        for revision, allowed in [('5', False), ('6', True), ('7', True)]:
            with self.subTest(revision=revision):
                command = 'query() { echo "$TEST_VERSION"; }\n' + guard.replace("dpkg-query", "query")
                result = subprocess.run(['sh', '-eu', '-c', command],
                                        env=dict(os.environ, TEST_VERSION='2.7.4-1ubuntu0.' + revision))
                self.assertEqual(result.returncode == 0, allowed)

    @unittest.skipUnless(shutil.which('dpkg'), 'needs Debian version comparison')
    def test_ubuntu_security_update_precedes_install_and_checks_each_floor(self):
        source = Path(__file__).with_name('Dockerfile').read_text()
        block = source.split('# End Ubuntu 26.04 security updates.')[0]
        self.assertEqual(block.count('apt-get '), 2)
        self.assertEqual(block.count('apt-get -o Acquire::Retries=0 '), 2)
        self.assertIn('APT::Update::Error-Mode=any update', block)
        self.assertIn('--no-remove', block)
        self.assertLess(block.index('install -y'), block.index('require_version()'))
        # Exercise only the version checks with a fake package inventory.
        guards = block[block.index('require_version()'):block.index('rm -rf')]
        floors = {
            'apt': '3.2.1ubuntu0.1', 'libapt-pkg7.0': '3.2.1ubuntu0.1',
            'libbrotli1': '1.2.0-3ubuntu0.1',
            **dict.fromkeys(('libc-bin', 'libc-gconv-modules-extra', 'libc6', 'locales'),
                            '2.43-2ubuntu2.8'),
            'login.defs': '1:4.17.4-2ubuntu3.2', 'passwd': '1:4.17.4-2ubuntu3.2',
        }
        with tempfile.TemporaryDirectory() as directory:
            query = Path(directory)/'dpkg-query'
            query.write_text('#!/bin/sh\ncase "$3" in\n' + ''.join(
                f'  {name}) echo {version} ;;\n' for name, version in floors.items()
            ) + '  *) exit 1 ;;\nesac\n')
            query.chmod(0o700)
            env = dict(os.environ, PATH=directory + os.pathsep + os.environ['PATH'])
            def check():
                return subprocess.run(['sh', '-eu', '-c', guards + 'true'], env=env,
                                      text=True, capture_output=True)
            result = check()
            self.assertEqual(result.returncode, 0, result.stderr)
            original = query.read_text()
            for name, version in floors.items():
                with self.subTest(package=name):
                    self.assertIn(name, block.split('--no-remove')[1].split(';')[0].split())
                    query.write_text(original.replace(f'{name}) echo {version} ;',
                                                      f'{name}) echo {version}~old ;'))
                    result = check()
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(name + ' ', result.stderr)

    def test_only_supplied_training_sources_and_workbooks_are_copied(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / 'repo'
            fixtures = ['input/InitialPopulations/training/training_population_initial_UK_2021.csv',
                        'input/UKMOD/UKMODpolicySchedule.xlsx',
                        'input/UKMOD/UKMODoutput/training/UKMODpolicySchedule.xlsx',
                        'input/UKMOD/UKMODoutput/training/uk_2019_std.txt',
                        'input/FILE_DESCRIPTIONS.md', 'input/private.md',
                        'input/input.mv.db', 'input/private.csv', 'input/UKMOD/UKMODoutput/private.txt',
                        'input/scenario/scenario_CPI.xlsx', 'input/InitialPopulations/private.csv', 'input/model_parameters/economic_time_series.xlsx',
                        'webserver.properties', 'license.txt', 'COPYRIGHT.md',
                        'deploy/web-user-data/Dockerfile', 'deploy/web-user-data/README.md']
            fixtures += [f'input/UKMOD/UKMODoutput/training/uk_{year}_std.txt'
                         for year in range(2011, 2027) if year != 2019]
            for relative in fixtures:
                path = repo / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('fixture')
            deploy = Path(__file__).resolve().parents[1]
            dockerfile = (deploy/'web-user-data/Dockerfile').read_text()
            (repo/'deploy/web-user-data/Dockerfile').write_text(dockerfile)
            (repo/'deploy/singlerun').mkdir()
            (repo/'deploy/singlerun/Dockerfile.inc').write_text((deploy/'singlerun/Dockerfile.inc').read_text())
            with zipfile.ZipFile(repo / 'singlerun.jar', 'w') as archive:
                archive.writestr('simpaths/experiment/SimPathsInputCompaction.class', b'fixture')
                archive.writestr('simpaths/experiment/SimPathsUserDataStartup.class', b'fixture')
                archive.writestr('microsim/web/server/DatabaseQueryAccess.class', b'fixture')
                archive.writestr('microsim/web/server/BackendAuth.class', b'fixture')
                archive.writestr('microsim/web/server/WorkbookBudget.class', b'fixture')
            output = root / 'context'
            metadata = repo/'input/UKMOD/UKMODpolicySchedule.xlsx'
            with self.assertRaisesRegex(ValueError, 'verified SingleRun defaults'):
                module.package(repo, output)
            with zipfile.ZipFile(repo/'singlerun.jar', 'a') as archive:
                for name in ('SimPathsDefaultPackage', 'SimPathsPreparedDefaults', 'SimPathsPreparedPopulation',
                             'SimPathsDonorInflation', 'SimPathsPreparedDonors', 'SimPathsPreparedDonors$Reuse', 'SimPathsSampleCheck'):
                    archive.writestr(f'simpaths/experiment/{name}.class', b'fixture')
            for name in ('SimPathsEconomicWorkbook', 'SimPathsEconomicWorkbook$Invalid', 'SimPathsEconomicWorkbook$Observations'):
                with self.assertRaisesRegex(ValueError, 'verified SingleRun defaults'):
                    module.package(repo, output)
                self.assertFalse(output.exists())
                with zipfile.ZipFile(repo/'singlerun.jar', 'a') as archive:
                    archive.writestr(f'simpaths/experiment/{name}.class', b'fixture')
            for name in ('StartupErrors', 'StartupErrors$Input', 'StartupErrors$FileProblem',
                         'StartupErrors$Conflict', 'StartupErrors$Notice'):
                with self.assertRaisesRegex(ValueError, 'startup error handlers'):
                    module.package(repo, output)
                self.assertFalse(output.exists())
                with zipfile.ZipFile(repo/'singlerun.jar', 'a') as archive:
                    archive.writestr(f'microsim/web/server/{name}.class', b'fixture')
            for name in ('microsim/web/server/SessionStorage.class', 'simpaths/experiment/SimPathsQuotaCheck.class'):
                with self.assertRaisesRegex(ValueError, 'Docker quota check'):
                    module.package(repo, output)
                self.assertFalse(output.exists())
                with zipfile.ZipFile(repo/'singlerun.jar', 'a') as archive:
                    archive.writestr(name, b'fixture')
            metadata.unlink()
            with self.assertRaisesRegex(ValueError, 'UKMODpolicySchedule'):
                module.package(repo, output)
            metadata.write_text('fixture')
            module.package(repo, output)
            self.assertIn('ARG USE_PREPARED_SIMULATION_POPULATION=false', dockerfile)
            commands = ['COPY singlerun.jar app.jar', 'export JASMINE_STORAGE_ACCOUNTING=docker-quota',
                        'SimPathsQuotaCheck match;', 'SimPathsQuotaCheck mismatch', 'defaults prepare',
                        'org.jasmine.storage-accounting="quota-v1"']
            offsets = [dockerfile.index(text) for text in commands]
            self.assertEqual(offsets, sorted(offsets))
            self.assertNotIn('ENV JASMINE_STORAGE_', dockerfile)
            self.assertIn('defaults prepare /app/input /app/app.jar', dockerfile)
            self.assertIn('defaults ordinary; defaults save; defaults reload;', dockerfile)
            self.assertIn('defaults publish /opt/simpaths-defaults', dockerfile)
            self.assertIn('chmod 0444 /app/prepared-donor-lookup.bin.gz', dockerfile)
            self.assertTrue((output/'input/InitialPopulations/training/training_population_initial_UK_2021.csv').is_file())
            for relative in ['input/input.mv.db', 'input/private.csv', 'input/UKMOD/UKMODoutput/private.txt',
                             'input/scenario/scenario_CPI.xlsx', 'input/InitialPopulations/private.csv']:
                self.assertFalse((output / relative).exists())
            self.assertTrue((output / 'input/model_parameters/economic_time_series.xlsx').exists())
            self.assertEqual('fixture', (output/'input/FILE_DESCRIPTIONS.md').read_text())
            self.assertFalse((output/'input/private.md').exists())
            self.assertTrue((output / 'input/UKMOD/UKMODoutput/training/uk_2019_std.txt').exists())
            with self.assertRaises(ValueError):
                module.package(repo, output)
            self.assertEqual((output/'Dockerfile').read_text(), dockerfile)
            self.assertFalse((output/'worker').exists())

            bundle = root/'bundle'
            for name in ['worker/prepare.py', 'worker/lib/helper.py', 'viewer/viewer.js']:
                path = bundle/name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('fixture')
            candidate = root/'candidate'
            with self.assertRaisesRegex(ValueError, 'Visualiser'):
                module.package(repo, candidate, bundle)
            with zipfile.ZipFile(repo/'singlerun.jar', 'a') as archive:
                for name in ('simpaths/experiment/SimPathsVisualiser.class',
                             'microsim/web/server/CompletedRun.class',
                             'microsim/web/server/WebBuildQueue.class',
                             'microsim/web/SimulationServer$RunResults.class'):
                    archive.writestr(name, b'fixture')
            verifier = Mock()
            verifier.verify.side_effect = [ValueError('Invalid bundle'), 'a'*64]
            with patch.dict('sys.modules', bundle=verifier):
                with self.assertRaisesRegex(ValueError, 'Invalid bundle'):
                    module.package(repo, candidate, bundle)
                self.assertFalse(candidate.exists())
                module.package(repo, candidate, bundle)
            verifier.verify.assert_called_with(bundle)
            def inventory(directory):
                return {str(p.relative_to(directory)) for p in directory.rglob('*') if p.is_file()}
            self.assertEqual(inventory(candidate), inventory(output) | {'worker/prepare.py', 'worker/lib/helper.py'})
            generated = (candidate/'Dockerfile').read_text()
            self.assertTrue(generated.startswith(dockerfile))
            self.assertIn('simpaths.experiment.SimPathsUserDataStartup', generated)
            self.assertNotIn('--prepare-only', generated)
            self.assertNotIn('SimPathsTrainingStartup', generated)
            self.assertIn('mkdir -m 0700 /app/.simpaths-visualiser', generated)
            self.assertIn('chown 10001:10001 /app/.simpaths-visualiser', generated)
            self.assertIn('ENV SIMPATHS_VISUALISER_HOME=/opt/simpaths-visualiser', generated)
            self.assertIn('org.simpaths.visualiser.bundle="'+'a'*64+'"', generated)
            self.assertEqual(generated.split('USER ')[-1].splitlines()[0], '10001:10001')


if __name__ == '__main__':
    unittest.main()
