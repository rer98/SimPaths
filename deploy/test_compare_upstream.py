"""(C) Copyright 2026, by Ross Richardson
Check offline release comparisons, partial source trees and verified public exports.
@author ross richardson
"""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from deploy import compare_upstream as compare


class ComparisonTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.write("pom.xml", "<project><properties><jvm>25</jvm></properties></project>")
        self.model = "src/main/java/simpaths/" + compare.MANAGERS[0]
        self.write(self.model, "@GUIparameter private Integer year = 2019;")
        self.write("src/main/java/simpaths/" + compare.MANAGERS[1], "// @GUIparameter int ignore;")
        self.write("input/training/uk_2011_std.txt", "public donor")
        self.workbook("input/rates.xlsx", "old")
        self.base = self.commit()
        self.write(self.model, "@GUIparameter(runtimeModifiable=false) private Integer year = 2019;")
        self.write("src/main/java/Web.java", "class Web {}")
        self.deployed = self.commit()
        self.git("checkout", "-q", "--detach", self.base)
        self.write(self.model, '@GUIparameter(name = "Year (start)") private Integer year = 2021;')
        self.git("mv", "input/training", "input/UKMOD")
        self.git("rm", "-q", "input/rates.xlsx")
        self.workbook("input/parameters/rates.xlsx", "new")
        self.population = "input/training_population_initial_UK_2021.csv"
        self.write(self.population, "public survey")
        self.release = self.commit()
        self.write(self.population, "private edit")
        self.out = self.root / "report"

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.repo, *args]).decode().strip()

    def write(self, path, data):
        file = self.repo / path
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text(data)

    def workbook(self, path, sheet):
        self.write(path, "")
        with ZipFile(self.repo / path, "w") as archive:
            archive.writestr("xl/workbook.xml", f'<workbook><sheets><sheet name="{sheet}"/></sheets></workbook>')

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.org", "commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def invoke(self, *extra):
        argv = ["compare", "--repository", str(self.repo), "--source", str(self.repo),
                "--base", self.base, "--deployed", self.deployed, "--release", self.release,
                "--out", str(self.out), *extra]
        with patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            return compare.main()

    def test_compare(self):
        self.assertEqual(self.invoke(), 0)
        data = json.loads((self.out / "comparison.json").read_text())
        self.assertEqual(data["web_and_upstream_edits"], [self.model])
        self.assertEqual(data["text_merge_conflicts"], {self.model: 1})
        self.assertEqual(data["web_only_sources"], ["src/main/java/Web.java"])
        self.assertEqual(data["identical_local_inputs"], ["input/UKMOD/uk_2011_std.txt"])
        self.assertEqual(data["workbooks"]["input/parameters/rates.xlsx"]["before"], ["old"])
        self.assertEqual(data["workbooks"]["input/parameters/rates.xlsx"]["after"], ["new"])
        self.assertEqual(list(data["gui_from_deployed"]), ["SimPathsModel.year"])
        self.assertEqual(data["gui_from_deployed"]["SimPathsModel.year"][1]["initialiser"], "2021")
        self.assertEqual(data["qualification"], "pending")

    def test_no_workspace_files_or_overwrites(self):
        self.assertEqual(self.invoke("--stage"), 0)
        self.assertEqual((self.out / "desktop" / self.population).read_text(), "public survey")
        self.assertEqual((self.repo / self.population).read_text(), "private edit")
        with self.assertRaises(FileExistsError):
            self.invoke("--stage")

    def test_incomplete_checkout(self):
        oid = self.git("rev-parse", self.release + ":" + self.population)
        (self.repo / ".git" / "objects" / oid[:2] / oid[2:]).unlink()
        self.assertEqual(self.invoke(), 2)
        data = json.loads((self.out / "comparison.json").read_text())
        self.assertEqual(data["missing"]["release"], [self.population])
        self.assertFalse((self.out / "staged.json").exists())

    def test_reuse_only_matching_blob(self):
        old, new = (compare.Tree(self.repo, rev) for rev in (self.deployed, self.release))
        new.available.remove(new.inputs["input/UKMOD/uk_2011_std.txt"])
        receipt = compare.stage(old, new, self.out, False)
        self.assertEqual(receipt["input/UKMOD/uk_2011_std.txt"]["origin"], "identical deployed input")
        new.available.remove(new.inputs[self.population])
        with self.assertRaisesRegex(ValueError, "Missing 1"):
            compare.stage(old, new, self.root / "other", False)

    def test_reject_corrupt_download(self):
        old, new = (compare.Tree(self.repo, rev) for rev in (self.deployed, self.release))
        new.available.remove(new.inputs[self.population])
        original = subprocess.run

        def fake(args, **kwargs):
            if args[0] == "curl":
                self.assertTrue(args[-1].endswith(new.revision + "/" + self.population))
                args[-2].write_text("wrong survey")
                return
            return original(args, **kwargs)
        with patch.object(subprocess, "run", fake), self.assertRaisesRegex(ValueError, "Unexpected contents"):
            compare.stage(old, new, self.out, True)

    def test_annotation_and_revision_guards(self):
        with self.assertRaisesRegex(ValueError, "GUI annotation"):
            compare.fields("@GUIparameter() public void unknown() {}")
        with self.assertRaisesRegex(ValueError, "full commit"):
            compare.Tree(self.repo, "HEAD")


if __name__ == "__main__":
    unittest.main()
