"""(C) Copyright 2026, by Ross Richardson
Verify the native baseline and both generated donor settings in the packaged launcher.
@author ross richardson
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from .compare_native import proof_configuration
from deploy.uk_training import TRAINING_YEAR

HERE = Path(__file__).resolve().parent
JAR = Path(os.environ.get("SIMPATHS_TEST_MULTIRUN_JAR", HERE.parents[1] / "multirun.jar")).resolve()


class NativeSettingsTest(unittest.TestCase):
    @unittest.skipUnless(JAR.is_file() or "SIMPATHS_TEST_MULTIRUN_JAR" in os.environ,
                         "Package multirun.jar to check native settings")
    def test_training_settings_and_seeds(self):
        self.assertTrue(JAR.is_file())
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            config = folder / "config"
            config.mkdir()
            native = HERE / f"native_reference_{TRAINING_YEAR}.yml"
            (config / native.name).write_bytes(native.read_bytes())
            proof = proof_configuration(TRAINING_YEAR)
            for name in ("donors-0001", "donors-0002"):
                (config / f"{name}.yml").write_text(proof.native_yaml(name))
            subprocess.run(["javac", "-proc:none", "-cp", str(JAR), "-d", root,
                            str(HERE / "NativeSettingsTest.java")], check=True, cwd=root, timeout=60)
            for candidate, expected in [(native.name, "donors-0001.yml"),
                                        ("donors-0001.yml", "donors-0001.yml"),
                                        ("donors-0002.yml", "donors-0002.yml")]:
                with self.subTest(candidate=candidate):
                    result = subprocess.run(["java", "-Xmx512m", "-Djava.awt.headless=true",
                                             "-cp", os.pathsep.join((root, str(JAR))),
                                             "simpaths.experiment.NativeSettingsTest",
                                             candidate, str(config / expected)],
                                            capture_output=True, text=True, cwd=root, timeout=60)
                    self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                    self.assertIn("Verified UK model", result.stdout)
                    self.assertNotIn("Exception", result.stderr)
