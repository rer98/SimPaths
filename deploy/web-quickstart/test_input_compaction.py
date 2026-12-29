"""(C) Copyright 2026, by Ross Richardson
Exercise real H2 compaction, full-value preservation and refusal of unsafe inputs.
Use a local existing application JAR; never run a scientific model or Docker.
@author ross richardson
"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('compaction_checks', HERE.parent/'singlerun/compaction_checks.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
JAR = fixture.JAR

spec = importlib.util.spec_from_file_location('compaction_packager', HERE/'package_image.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class CompactionTests(fixture.CompactionChecks, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not JAR.is_file():
            raise RuntimeError('Set SIMPATHS_COMPACTION_TEST_JAR to the existing tested application JAR')
        cls.tools = tempfile.TemporaryDirectory()
        cls.toolroot = Path(cls.tools.name)
        p.compile_compactor(cls.toolroot, JAR)
        cls.cp = os.pathsep.join((str(cls.toolroot/'input-compactor.jar'), str(JAR)))

    def run_helper(self, cp=None):
        return subprocess.run(['java', '-Xmx512m', '-cp', cp or self.cp,
            'simpaths.packaging.CompactInputDatabase', str(self.base), str(self.access), str(self.receipt)],
            capture_output=True, text=True, timeout=60)

    def install_faulty_compactor(self, replacement):
        source=self.root/'MVStoreTool.java'
        source.write_text('''/* (C) Copyright 2026, by Ross Richardson
Faulty compactor fixture for logical-content rejection. @author ross richardson */
package org.h2.mvstore;
public class MVStoreTool {
 public static void compactCleanUp(String file) { }
 public static void compact(String file, boolean compression) throws Exception {
  java.nio.file.Files.copy(java.nio.file.Path.of(REPLACEMENT), java.nio.file.Path.of(file),
      java.nio.file.StandardCopyOption.REPLACE_EXISTING);
 }
}'''.replace('REPLACEMENT',json.dumps(str(replacement))))
        subprocess.run(['javac','--release','17','-d',str(self.root),str(source)],check=True,timeout=30)


if __name__ == '__main__':
    unittest.main()
