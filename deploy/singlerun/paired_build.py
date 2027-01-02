#!/usr/bin/env python3
"""(C) Copyright 2027, by Ross Richardson

Build the reviewed UK model and selected web core offline. Check both packaged
launchers and exercise the desktop and web editors before image preparation.
@author ross richardson
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURES = HERE / "paired"
REVIEW = runpy.run_path(str(HERE.parent / "check_model_sources.py"))
# Includes the desktop ParameterEditor correction in bc4338b7.
CORE = "28d937fa59b631aef5701e93aeb3c53d9a02bfe2"
CORE_TESTS = ("microsim.gui.shell.ParameterEditorTest", "microsim.data.GUIParameterHistoryTest",
              "microsim.web.StartupResponsesTest", "microsim.web.server.WebStartupSessionTest",
              "microsim.web.server.StartupUploadsTest")
OBJENESIS = "org/objenesis/objenesis/3.3/objenesis-3.3.jar"
OBJENESIS_SHA = "02dfd0b0439a5591e35b708ed2f5474eb0948f53abf74637e959b8e4ef69bfeb"
ECONOMIC = "input/model_parameters/economic_time_series.xlsx"
LAUNCHERS = {"singlerun.jar": "SimPathsStart", "multirun.jar": "SimPathsMultiRun"}
RETIRED_LAUNCHERS = {"simpaths/experiment/" + name for name in
                     ("SimPathsQuickStart", "SimPathsTrainingStartup", "SimPathsWebBootstrap")}
OVERRIDES = {"microsim/gui/shell/parameter/" + name + ".class"
             for name in ("ParameterFrame", "ParameterInspector")}
PROBES = {"desktop": ("ModelParameterProbe", "PASS desktop Save recorded the end year once"),
          "web": ("simpaths.experiment.WebUpdateProbe", "PASS rejected new start year, no changes to 26 fields, recorded endYear once")}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    require(path.is_file() and not path.is_symlink(), f"Expected a regular file at {path}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(repo, revision):
    sources = REVIEW["check"](repo, candidate=revision)
    tools = [Path(__file__), HERE.parent / "check_model_sources.py",
             *(FIXTURES / name for name in ("pom.xml", "runtime.tsv", "ModelParameterProbe.java", "WebUpdateProbe.java"))]
    return {"format": 1, "model": sources, "core": CORE,
            "checks": {p.name: sha(p) for p in tools}, "workbook": sha(repo / ECONOMIC)}


def extract(repo, revision, dest, extra):
    """Read committed Git blobs directly. Never copy build products or working files."""
    files = REVIEW["tree"](repo, revision)
    for name in extra:
        files[name] = REVIEW["git"](repo, "rev-parse", revision + ":" + name).strip()
    for name, oid in files.items():
        require(REVIEW["OID"].fullmatch(oid), f"Invalid source ID for {name}")
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as target:
            subprocess.run(["git", "--no-replace-objects", "-c", "protocol.allow=never", "-C", repo,
                            "cat-file", "blob", oid], stdout=target, check=True, timeout=30,
                           env=dict(os.environ, GIT_NO_LAZY_FETCH="1"))
        got = REVIEW["git"](repo, "hash-object", "--no-filters", str(path)).strip()
        require(got == oid, f"Extracted source changed at {name}")


def inventory(jar, *, classes=False):
    entries = {}
    with ZipFile(jar) as archive:
        for item in archive.infolist():
            name = item.filename
            if item.is_dir() or (classes and not is_class(name)):
                continue
            require(name not in entries, f"Repeated entry {name} in {jar}")
            entries[name] = hashlib.sha256(archive.read(item)).digest()
    return entries


def is_class(name):
    return name.endswith(".class") and name.rsplit("/", 1)[-1] != "module-info.class"


def pinned_runtime():
    pinned = {}
    for line in (FIXTURES / "runtime.tsv").read_text().splitlines():
        if line and not line.startswith("#"):
            checksum, name = line.split("\t")
            require(name not in pinned, f"Repeated dependency {name}")
            pinned[name] = checksum
    require(pinned, "Missing runtime inventory")
    return pinned


def runtime(root, m2):
    pinned = pinned_runtime()
    cp = (root / "model/target/runtime.txt").read_text().strip().split(os.pathsep)
    core = str(root / "core/target/classes")
    require(cp.count(core) == 1, "Maven did not use the paired core classes")
    cp.remove(core)
    expected = {str(m2 / name): checksum for name, checksum in pinned.items()}
    require(len(cp) == len(expected) and set(cp) == expected.keys(),
            f"Review runtime dependency changes {sorted(set(cp) ^ expected.keys())}")
    for path in cp:
        require(sha(Path(path)) == expected[path], f"Changed runtime library {path}")
    return [Path(path) for path in cp]


def check_launchers(root, libraries):
    """Account for every Java class and the two intended SimPaths GUI overrides."""
    model = root / "model"
    core_jar, = (root / "core/target").glob("JAS-mine-core-*.jar")
    model_jar, = (model / "target").glob("model-*.jar")
    expected = inventory(core_jar, classes=True)
    local = inventory(model_jar, classes=True)
    require(expected.keys() & local.keys() == OVERRIDES, "Review overlapping model and core classes")
    expected.update(local)
    for path in libraries:
        entries = inventory(path, classes=True)
        require(not expected.keys() & entries.keys(), f"Unexpected overlapping classes in {path}")
        expected.update(entries)
    previous = None
    for name, entry in LAUNCHERS.items():
        jar = model / name
        contents = inventory(jar)
        with ZipFile(jar) as archive:
            main = archive.read("META-INF/MANIFEST.MF").decode().splitlines()
        require([line for line in main if line.startswith("Main-Class:")] ==
                ["Main-Class: simpaths.experiment." + entry], f"Wrong launcher in {name}")
        actual = {k: v for k, v in contents.items() if is_class(k)}
        retired = [path for path in actual if path.removesuffix(".class").split("$", 1)[0] in RETIRED_LAUNCHERS]
        require(not retired, f"Retired SingleRun classes in {name}: {retired}")
        require(actual == expected, f"Packaged classes differ from inputs in {name}")
        del contents["META-INF/MANIFEST.MF"]
        require(previous is None or previous == contents, "Launcher resources differ")
        previous = contents
    return len(expected)


def core_tests(root):
    for name in CORE_TESTS:
        report = root / f"core/target/surefire-reports/TEST-{name}.xml"
        result = ET.parse(report).getroot()
        require(int(result.get("tests", "0")) > 0 and
                all(result.get(k) == "0" for k in ("errors", "failures", "skipped")),
                f"Missing, failed or skipped tests in {name}")


def compile_and_exercise(root, m2, log):
    def run(*args):
        subprocess.run(args, cwd=root, check=True, stdout=log, stderr=subprocess.STDOUT,
                       timeout=600, env=dict(os.environ, JAVA_TOOL_OPTIONS="-Djava.awt.headless=true "
                                            "-XX:ActiveProcessorCount=2 -Xmx768m"))

    obj = m2 / OBJENESIS
    require(sha(obj) == OBJENESIS_SHA, "Check the Objenesis test dependency")
    mvn = ["mvn", "-o", "-B", "-ntp", f"-Dmaven.repo.local={m2}"]
    run(*mvn, "-version")
    run(*mvn, "package")
    core_tests(root)
    run(*mvn, "compile", "org.apache.maven.plugins:maven-dependency-plugin:2.8:build-classpath",
        "-DincludeScope=runtime", "-Dmdep.outputFile=target/runtime.txt")
    libs = runtime(root, m2)
    count = check_launchers(root, libs)
    jar = root / "model/singlerun.jar"
    probes = root / "probes"
    probes.mkdir()
    run("javac", "-proc:none", "-cp", os.pathsep.join(map(str, (jar, obj))), "-d", probes,
        FIXTURES / "ModelParameterProbe.java", FIXTURES / "WebUpdateProbe.java")
    for label, (main, marker) in PROBES.items():
        dest = root / label
        dest.mkdir()
        paths = [probes, jar] + ([obj] if label == "desktop" else [])
        start = log.tell()
        run("java", "-cp", os.pathsep.join(map(str, paths)), main, dest)
        log.seek(start)
        require(marker.encode() in log.read().splitlines(), f"Incomplete {label} parameter check")
    return {"classes": count, "libraries": len(libs), "core_tests": list(CORE_TESTS),
            "editors": list(PROBES)}


def build(repo, revision, core, output, m2):
    candidate = identity(repo, revision)
    for source in (repo, core, m2):
        require(not output.resolve().is_relative_to(source.resolve()), "Use a separate output directory")
    output.mkdir(mode=0o700, parents=True)
    print(f"Build log {output / 'build.log'}", file=sys.stderr)
    with TemporaryDirectory(dir=output) as tmp, (output / "build.log").open("x+b", buffering=0) as log:
        root = Path(tmp)
        shutil.copyfile(FIXTURES / "pom.xml", root / "pom.xml")
        tests = ["src/test/java/" + name.replace(".", "/") + ".java" for name in CORE_TESTS]
        extract(core, CORE, root / "core", tests)
        extract(repo, revision, root / "model", [ECONOMIC])
        workbook = root / "model" / ECONOMIC
        require(sha(workbook) == candidate["workbook"], "Restore the reviewed economic workbook")
        (root / ECONOMIC).parent.mkdir(parents=True)
        workbook.rename(root / ECONOMIC)
        checked = compile_and_exercise(root, m2, log)
        require(identity(repo, revision) == candidate, "Review inputs changed during the build")
        for jar in LAUNCHERS:
            (root / "model" / jar).rename(output / jar)
    candidate["passed"] = checked
    candidate["files"] = {name: sha(output / name) for name in (*LAUNCHERS, "build.log")}
    data = (json.dumps(candidate, sort_keys=True, indent=2) + "\n").encode()
    receipt = output / (hashlib.sha256(data).hexdigest() + ".json")
    with receipt.open("xb") as stream:
        stream.write(data)
    return receipt


def verify(repo, receipt):
    """Validate a locally trusted receipt and return the exact SingleRun input and digest."""
    require(not receipt.is_symlink() and receipt.is_file() and receipt.stat().st_size <= 65536,
            "Select a regular paired build receipt")
    data = receipt.read_bytes()
    require(receipt.name == hashlib.sha256(data).hexdigest() + ".json", "Incorrect paired build receipt digest")
    record = json.loads(data)
    expected = identity(repo, None)
    files = {name: sha(receipt.parent / name) for name in (*LAUNCHERS, "build.log")}
    passed = record.get("passed", {}) if isinstance(record, dict) else {}
    require(isinstance(passed, dict) and type(passed.get("classes")) is int and passed["classes"] > 0,
            "Incomplete paired build checks")
    expected["passed"] = dict(classes=passed["classes"], libraries=len(pinned_runtime()),
                              core_tests=list(CORE_TESTS), editors=list(PROBES))
    expected["files"] = files
    require(record == expected, "Paired build does not match the checkout, checks or artifacts")
    for name in LAUNCHERS:
        with ZipFile(receipt.parent / name) as jar:
            require(sum(map(is_class, jar.namelist())) == passed["classes"], f"Wrong class count in {name}")
    return receipt.parent / "singlerun.jar", files["singlerun.jar"]


def compare(repo, receipt, previous, previous_sha256):
    candidate, checksum = verify(repo, receipt)
    require(sha(previous) == previous_sha256, "Check the previous release JAR against its deployment record")
    before, after = inventory(previous), inventory(candidate)
    require(sha(previous) == previous_sha256 and sha(candidate) == checksum, "JAR changed during comparison")
    return {"previous": previous_sha256, "candidate": checksum,
            "added": sorted(after.keys() - before.keys()),
            "removed": sorted(before.keys() - after.keys()),
            "changed": sorted(k for k in before.keys() & after.keys() if before[k] != after[k])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    make = actions.add_parser("build")
    make.add_argument("--core", type=Path, required=True, help="Local repository containing the pinned core revision")
    make.add_argument("--model-commit", required=True, help="Full expected SimPaths checkout commit")
    make.add_argument("--output", type=Path, required=True, help="New directory outside both repositories")
    make.add_argument("--maven-repo", type=Path, default=Path.home()/".m2/repository")
    actions.add_parser("verify").add_argument("receipt", type=Path)
    diff = actions.add_parser("compare", help="List changes from an archived SingleRun JAR")
    diff.add_argument("receipt", type=Path)
    diff.add_argument("--previous", type=Path, required=True)
    diff.add_argument("--previous-sha256", required=True)
    args = parser.parse_args()
    if args.action == "build":
        receipt = build(ROOT, args.model_commit, args.core.resolve(), args.output.absolute(), args.maven_repo.resolve())
        verify(ROOT, receipt)
        print(receipt)
    elif args.action == "compare":
        print(json.dumps(compare(ROOT, args.receipt.absolute(), args.previous, args.previous_sha256), indent=2))
    else:
        path, checksum = verify(ROOT, args.receipt.absolute())
        print("Verified paired build", path, checksum)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, BadZipFile, ET.ParseError, subprocess.SubprocessError) as error:
        sys.exit(f"Stopped paired build check. {error}")
