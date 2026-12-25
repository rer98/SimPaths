"""(C) Copyright 2026, by Ross Richardson
Check the SingleRun release manifest, calculator pin and dashboard pairing offline.
@author ross richardson
"""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import bundle


class BundleTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.worker = self.root/'worker'
        self.viewer = self.root/'viewer'
        for name in ('node', 'node.LICENSE', 'web.LICENCE', 'prepare.py', 'read.py', *bundle.NOTICES,
                     'jasmine_web/batch/aggregate_sections.py', 'jasmine_web/batch/visualiser.py'):
            path = self.worker/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('fixture')
        self.viewer.mkdir()
        for name in bundle.VIEWER:
            (self.viewer/name).write_text('fixture')
        (self.viewer/'revision').write_text(bundle.REVISION)
        self.seal()
        self.enterContext(patch.object(bundle, 'NODE_SHA256', hashlib.sha256(b'fixture').hexdigest()))
        self.calculator = self.enterContext(patch.object(bundle, 'verify_calculator'))

    def seal(self):
        (self.root/'SHA256SUMS').write_text(bundle.checksums(self.root))

    def test_modified_files_and_unexpected_worker_data(self):
        self.assertEqual(bundle.verify(self.root), bundle.digest(self.root/'SHA256SUMS'))
        self.calculator.assert_called_once_with(self.worker)
        for path in (self.viewer/'viewer.js', self.worker/'read.py', self.worker/'Person.csv'):
            with self.subTest(path=path):
                present = path.exists()
                path.write_text('changed')
                with self.assertRaisesRegex(ValueError, 'SHA256SUMS'):
                    bundle.verify(self.root)
                if present:
                    path.write_text('fixture')
                else:
                    path.unlink()

    def test_regenerating_manifest_does_not_override_reviewed_versions(self):
        for path in (self.viewer/'revision', self.worker/'node'):
            original = path.read_bytes()
            path.write_text('wrong')
            self.seal()
            with self.assertRaises(ValueError):
                bundle.verify(self.root)
            path.write_bytes(original)
        (self.viewer/'index.css').unlink()
        self.seal()
        with self.assertRaises(ValueError):
            bundle.verify(self.root)

    def test_symlinks_cannot_supply_package_files(self):
        path = self.worker/'read.py'
        path.unlink()
        path.symlink_to('prepare.py')
        with self.assertRaisesRegex(ValueError, 'file type'):
            bundle.verify(self.root)


if __name__ == '__main__':
    unittest.main()
