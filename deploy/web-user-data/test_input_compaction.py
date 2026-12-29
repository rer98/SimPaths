"""(C) Copyright 2026, by Ross Richardson
Run the full H2 preservation/fault-injection checks against the runtime compactor.
@author ross richardson
"""
import importlib.util
import json
import sys
import unittest
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('compaction_checks',
    ROOT/'deploy/singlerun/compaction_checks.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


class RuntimeCompactionTests(fixture.CompactionChecks, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not fixture.JAR.is_file():
            raise RuntimeError('Set SIMPATHS_COMPACTION_TEST_JAR to the existing tested application JAR')
        cls.tools = tempfile.TemporaryDirectory()
        cls.toolroot = Path(cls.tools.name)
        subprocess.run(['javac', '-proc:none', '-cp', str(fixture.JAR), '-d', str(cls.toolroot),
            str(ROOT/'src/main/java/simpaths/experiment/SimPathsInputCompaction.java'),
            str(ROOT/'src/main/java/simpaths/experiment/SimPathsPreparationStorage.java')],check=True,timeout=60)
        cls.cp = str(cls.toolroot)+os.pathsep+str(fixture.JAR.resolve())

    def run_helper(self, cp=None, **options):
        return subprocess.run(['java','-Xmx512m','-cp',cp or self.cp,
            'simpaths.experiment.SimPathsInputCompaction',str(self.base),str(self.receipt),str(self.access)],
            capture_output=True,text=True,timeout=60, **options)

    def test_session_allowance_includes_existing_files_and_one_output_reserve(self):
        (self.root/'other-input.csv').write_bytes(b'x' * 16384)
        used = sum(p.stat().st_size for p in self.root.iterdir() if p.is_file())
        allowance = used + self.db.stat().st_size + (512 << 20)
        before = fixture.digest(self.db)
        env = dict(os.environ, JASMINE_STORAGE_ACCOUNTING='files',
                   JASMINE_STORAGE_BYTES=str(allowance - 1),
                   JASMINE_STORAGE_WARN_BYTES='0', JASMINE_STORAGE_RESERVE_BYTES='0')
        result = self.run_helper(cwd=self.root, env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Insufficient storage for input compaction', result.stderr)
        self.assertEqual(fixture.digest(self.db), before)
        self.assertFalse(self.receipt.exists())
        env['JASMINE_STORAGE_BYTES'] = str(allowance)
        result = self.run_helper(cwd=self.root, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.receipt.read_text())['source_database_sha256'], before)

    def install_faulty_compactor(self, replacement):
        # Only the worker is replaced. The controller must still verify its output.
        source = self.root/'SimPathsInputCompaction$Worker.java'
        source.write_text('''/* (C) Copyright 2026, by Ross Richardson
Faulty output for logical-content rejection. @author ross richardson */
package simpaths.experiment;
import java.nio.file.*;
public class SimPathsInputCompaction$Worker {
 public static void main(String[] args) throws Exception {
  Files.copy(Path.of(REPLACEMENT), Path.of(args[1], "input.mv.db"));
 }
}'''.replace('REPLACEMENT', json.dumps(str(replacement))))
        subprocess.run(['javac', '-d', str(self.root), str(source)], check=True, timeout=30)

    @unittest.skipUnless(sys.platform == 'linux', 'Linux file size limit')
    def test_failed_h2_write_exits_and_preserves_source(self):
        # The compressed SQL fits. H2 hits the per-file limit writing the new database.
        self.sql("CREATE TABLE BULK AS SELECT X ID, SPACE(1000) V FROM SYSTEM_RANGE(1, 20000)")
        before = fixture.digest(self.db)
        # Leave out the query receipt because the fixture has just changed.
        result = subprocess.run([sys.executable, '-c',
            'import os,resource,sys; resource.setrlimit(resource.RLIMIT_FSIZE,(1048576,1048576)); '
            'os.execvp("java",sys.argv[1:])', 'java', '-Xmx512m', '-cp', self.cp,
            'simpaths.experiment.SimPathsInputCompaction', str(self.base), str(self.receipt)],
            capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Input compaction failed before verification', result.stderr)
        self.assertEqual(fixture.digest(self.db), before)
        self.assertFalse(self.receipt.exists())
        self.assertFalse(list(self.root.glob('.input-compaction-*')))
