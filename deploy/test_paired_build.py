"""(C) Copyright 2027, by Ross Richardson

Check UK paired builds, rejection of stale artifacts and image handoff without Docker.
@author ross richardson
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from deploy import build_local_images
from deploy.singlerun import image_context, paired_build as pair


def archive(path, files):
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "w") as jar:
        for name, data in files.items():
            jar.writestr(name, data)


class ClassChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        core = {name: b"standard" for name in pair.OVERRIDES}
        core["Editor.class"] = b"corrected controller"
        model = {name: b"custom" for name in pair.OVERRIDES}
        archive(self.root/"core/target/JAS-mine-core-test.jar", core)
        archive(self.root/"model/target/model-test.jar", model)
        for name, entry in pair.LAUNCHERS.items():
            archive(self.root/"model"/name, {**core, **model, "META-INF/MANIFEST.MF":
                    "Main-Class: simpaths.experiment." + entry + "\n"})

    def test_both_launchers_use_model_overrides(self):
        self.assertEqual(pair.check_launchers(self.root, []), 3)

    def test_retired_launchers_fail_even_if_present_in_the_model_input(self):
        for retired in ("SimPathsQuickStart", "SimPathsTrainingStartup$Worker", "SimPathsWebBootstrap"):
            with self.subTest(retired):
                for path in [self.root/"model/target/model-test.jar",
                             *(self.root/"model"/name for name in pair.LAUNCHERS)]:
                    with ZipFile(path, "r") as jar:
                        files = {key: jar.read(key) for key in jar.namelist()
                                 if not key.startswith("simpaths/experiment/")}
                    archive(path, {**files, "simpaths/experiment/" + retired + ".class": b"retired"})
                with self.assertRaisesRegex(ValueError, "Retired SingleRun classes"):
                    pair.check_launchers(self.root, [])

    def test_wrong_controller_override_entrypoint_or_resource(self):
        path = self.root/"model/singlerun.jar"
        with ZipFile(path) as jar:
            files = {k: jar.read(k) for k in jar.namelist()}
        for name in ("Editor.class", *pair.OVERRIDES, "META-INF/MANIFEST.MF", "unexpected-service"):
            with self.subTest(name=name):
                archive(path, {**files, name: b"stale"})
                with self.assertRaises(ValueError):
                    pair.check_launchers(self.root, [])

    def test_core_must_come_from_this_reactor(self):
        (self.root/"model/target/runtime.txt").write_text("/cache/old-core.jar")
        with self.assertRaisesRegex(ValueError, "paired core"):
            pair.runtime(self.root, self.root)

    def test_changed_library_bytes(self):
        (self.root/"dependency.jar").write_bytes(b"changed")
        (self.root/"model/target/runtime.txt").write_text(os.pathsep.join(
            str(self.root/name) for name in ("core/target/classes", "dependency.jar")))
        with patch.object(pair, "pinned_runtime", return_value={"dependency.jar": "0"*64}):
            with self.assertRaisesRegex(ValueError, "Changed runtime library"):
                pair.runtime(self.root, self.root)

    def test_skipped_editor_test_is_not_a_pass(self):
        for name in pair.CORE_TESTS:
            xml = self.root/f"core/target/surefire-reports/TEST-{name}.xml"
            xml.parent.mkdir(exist_ok=True)
            xml.write_text('<testsuite tests="3" errors="0" failures="0" skipped="1"/>')
        with self.assertRaisesRegex(ValueError, "skipped"):
            pair.core_tests(self.root)


class ProfileTests(unittest.TestCase):
    def test_no_repository_build_or_retired_profile(self):
        self.assertFalse((pair.ROOT / "Dockerfile").exists())
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "context"
            for profile in ("training", "quickstart"):
                with self.assertRaisesRegex(ValueError, "only user-data"):
                    image_context.package(profile, pair.ROOT, output)
                self.assertFalse(output.exists())


class Handoff(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
             "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", *args],
            cwd=self.repo, text=True).strip()

    def write(self, path):
        target = self.repo/path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root/"model"
        self.repo.mkdir()
        self.git("init", "-q")
        for name in ("pom.xml", "src/main/java/Model.java", pair.ECONOMIC):
            self.write(name)
        self.git("add", ".")
        self.git("commit", "-qm", "upstream")
        self.release = self.git("rev-parse", "HEAD")
        deploy = self.repo/"deploy"
        for name in ("check_model_sources.py", "singlerun/paired_build.py", "web-user-data/package_image.py"):
            (deploy/name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pair.ROOT/"deploy"/name, deploy/name)
        shutil.copytree(pair.FIXTURES, deploy/"singlerun/paired")
        (deploy/"model_sources.tsv").write_text("release\t" + self.release + "\n")
        self.git("add", "deploy")
        self.git("commit", "-qm", "review")
        self.revision = self.git("rev-parse", "HEAD")
        self.output = self.root/"artifacts"
        self.output.mkdir()
        names = ["simpaths/experiment/SimPaths" + name + ".class" for name in (
            "UserDataStartup", "InputCompaction", "DefaultPackage", "PreparedDefaults",
            "DonorInflation", "PreparedPopulation", "PreparedDonors", "PreparedDonors$Reuse",
            "EconomicWorkbook", "EconomicWorkbook$Invalid", "EconomicWorkbook$Observations",
            "SampleCheck", "QuotaCheck")]
        names += ["microsim/web/server/" + name + ".class" for name in (
            "DatabaseQueryAccess", "BackendAuth", "WorkbookBudget", "SessionStorage",
            "StartupErrors", "StartupErrors$Input", "StartupErrors$FileProblem",
            "StartupErrors$Conflict", "StartupErrors$Notice")]
        for jar in pair.LAUNCHERS:
            archive(self.output/jar, {name: b"fixture" for name in names})
        (self.output/"build.log").write_text("verified")
        self.record = pair.identity(self.repo, self.revision)
        self.record["passed"] = dict(classes=len(names), libraries=len(pair.pinned_runtime()),
                                     editors=list(pair.PROBES), core_tests=list(pair.CORE_TESTS))
        self.record["files"] = {name: pair.sha(self.output/name) for name in (*pair.LAUNCHERS, "build.log")}
        self.receipt = self.save()

    def save(self):
        data = json.dumps(self.record).encode()
        receipt = self.output/(hashlib.sha256(data).hexdigest()+".json")
        receipt.write_bytes(data)
        return receipt

    def test_missing_or_changed_artifacts(self):
        for name in self.record["files"]:
            path = self.output/name
            saved = path.read_bytes()
            path.write_bytes(b"substitute")
            with self.assertRaises(ValueError):
                pair.verify(self.repo, self.receipt)
            path.write_bytes(saved)
        self.receipt.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "digest"):
            pair.verify(self.repo, self.receipt)

    def test_rehashed_receipt_wrong_core_or_missing_editor(self):
        self.record["core"] = self.release
        with self.assertRaises(ValueError):
            pair.verify(self.repo, self.save())
        self.record["core"] = pair.CORE
        self.record["passed"]["editors"] = ["web"]
        with self.assertRaises(ValueError):
            pair.verify(self.repo, self.save())

    def test_fail_before_maven_if_model_moved(self):
        with patch.object(pair, "compile_and_exercise") as compile_step:
            with self.assertRaisesRegex(ValueError, "checkout changed"):
                pair.build(self.repo, self.release, self.root, self.root/"new", self.root)
            compile_step.assert_not_called()

    def test_workbook_drift(self):
        (self.repo/pair.ECONOMIC).write_bytes(b"different")
        with self.assertRaises(ValueError):
            pair.verify(self.repo, self.receipt)

    def test_previous_release_comparison(self):
        previous = self.root/"previous.jar"
        archive(previous, {"retired.class": b"removed"})
        with self.assertRaisesRegex(ValueError, "previous release"):
            pair.compare(self.repo, self.receipt, previous, "0"*64)
        delta = pair.compare(self.repo, self.receipt, previous, pair.sha(previous))
        self.assertEqual(delta["removed"], ["retired.class"])
        self.assertEqual(len(delta["added"]), self.record["passed"]["classes"])

    def test_builder_checks_before_shared_docker_tool(self):
        args = ["--repo", str(self.repo), "--paired-build", str(self.receipt), "--tag-suffix", "test",
                "--visualiser-bundle", str(self.root/"viewer")]
        shared = Mock()
        shared.ImageBuild.side_effect = lambda **kw: kw
        with patch.object(build_local_images, "load_web_tool", return_value=shared) as load:
            build_local_images.main(args)
            command = shared.build_images.call_args.args[0][0]["package_command"]
            self.assertEqual(command[-4:], (*args[-2:], "--paired-build", str(self.receipt)))
            load.reset_mock()
            (self.output/"singlerun.jar").write_bytes(b"old")
            with self.assertRaises(ValueError):
                build_local_images.main(args)
            load.assert_not_called()

    def context_files(self):
        for name in ("singlerun.jar", "webserver.properties", "license.txt", "COPYRIGHT.md",
                     "deploy/web-user-data/Dockerfile", "deploy/web-user-data/README.md",
                     "input/InitialPopulations/training/training_population_initial_UK_2021.csv",
                     "input/UKMOD/UKMODpolicySchedule.xlsx",
                     "input/UKMOD/UKMODoutput/training/UKMODpolicySchedule.xlsx"):
            self.write(name)
        for year in range(2011, 2027):
            self.write(f"input/UKMOD/UKMODoutput/training/uk_{year}_std.txt")

    def test_context_ignores_checkout_jar(self):
        self.context_files()
        context = self.root/"context"
        image_context.package("user-data", self.repo, context, paired_build=self.receipt)
        self.assertEqual(pair.sha(context/"singlerun.jar"), self.record["files"]["singlerun.jar"])
        self.assertEqual((self.repo/"singlerun.jar").read_text(), "fixture")
        self.assertFalse((context/"multirun.jar").exists())

    def test_corrupt_copy_never_becomes_the_image_jar(self):
        self.context_files()
        copy = shutil.copy2
        def altered(source, target):
            copy(source, target)
            if source.name == "singlerun.jar":
                target.write_bytes(b"wrong")
        context = self.root/"context"
        with patch.object(shutil, "copy2", side_effect=altered), self.assertRaisesRegex(ValueError, "changed during"):
            image_context.package("user-data", self.repo, context, paired_build=self.receipt)
        self.assertFalse((context/"singlerun.jar").exists())


if __name__ == "__main__":
    unittest.main()
