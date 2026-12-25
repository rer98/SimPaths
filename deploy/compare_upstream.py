#!/usr/bin/env python3
"""(C) Copyright 2026, by Ross Richardson
Compare pinned public SimPaths trees before porting the web integration.
@author ross richardson
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from urllib.parse import quote
from zipfile import ZipFile

MANAGERS = ("model/SimPathsModel.java", "experiment/SimPathsCollector.java")
SUFFIXES = (".xlsx", ".csv", ".txt")


def git(repo, *args, output=subprocess.PIPE):
    # Even an incomplete promisor checkout must stay offline during review.
    return subprocess.run(["git", "-C", repo, "-c", "protocol.allow=never", *args],
                          env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1"),
                          stdin=subprocess.DEVNULL, stdout=output, check=True).stdout


class Tree:
    def __init__(self, repo, revision):
        if not re.fullmatch("[a-f0-9]{40}", revision):
            raise ValueError("Use full commit IDs")
        self.repo, self.revision = Path(repo), revision
        if git(repo, "cat-file", "-t", revision) != b"commit\n":
            raise ValueError("Expected a commit")
        self.files = {}
        for line in git(repo, "ls-tree", "-rz", revision, "--", "pom.xml", "input", "src/main").split(b"\0"):
            if not line:
                continue
            info, path = line.decode().split("\t", 1)
            mode, kind, oid = info.split()
            if mode not in ("100644", "100755") or kind != "blob":
                raise ValueError(f"Review special input or source file {path}")
            self.files[path] = oid
        self.inputs = {p: oid for p, oid in self.files.items()
                       if p.startswith("input/") and p.lower().endswith(SUFFIXES)}
        if not self.inputs or "pom.xml" not in self.files:
            raise ValueError("Expected public inputs and pom.xml")
        # Enumerate local IDs because older Git may abort batch-check on a missing blob.
        ids = git(repo, "cat-file", "--batch-all-objects", "--unordered", "--batch-check=%(objectname)")
        self.available = set(self.files.values()).intersection(ids.decode().splitlines())
        self.missing = sorted(p for p, oid in self.files.items() if oid not in self.available)

    def read(self, path):
        if path in self.missing:
            raise ValueError(f"Missing object for {path}")
        return git(self.repo, "cat-file", "blob", self.files[path])


def changes(before, after):
    return {key: [before.get(key), after.get(key)] for key in sorted(before.keys() | after.keys())
            if before.get(key) != after.get(key)}


def sheets(blob):
    with ZipFile(io.BytesIO(blob)) as archive:
        if archive.getinfo("xl/workbook.xml").file_size > 4 * 1024 * 1024:
            raise ValueError("Oversized workbook manifest")
        root = ET.fromstring(archive.read("xl/workbook.xml"))
        names = [node.attrib["name"] for node in root.findall("./{*}sheets/{*}sheet")]
        if not names:
            raise ValueError("Workbook has no sheet names")
        return names


def workbook_diff(old, new):
    # Only pair relocated workbooks when the basename is unique on both sides.
    def names(tree):
        return [Path(p).name for p in tree.inputs if p.endswith(".xlsx")]
    left, right = names(old), names(new)
    result = {}
    for path in sorted(new.inputs):
        if not path.endswith(".xlsx"):
            continue
        name = Path(path).name
        previous = path if path in old.inputs else None
        if previous is None and left.count(name) == right.count(name) == 1:
            previous = next(p for p in old.inputs if Path(p).name == name)
        if previous == path and old.inputs[path] == new.inputs[path]:
            continue
        if path in new.missing or previous in old.missing:
            result[path] = {"previous": previous, "status": "missing workbook"}
            continue
        result[path] = {"previous": previous, "before": sheets(old.read(previous)) if previous else None,
                        "after": sheets(new.read(path))}
    return result


def pom(blob):
    root = ET.fromstring(blob)
    entries = {}
    for prop in root.findall("./{*}properties/*"):
        entries["property " + prop.tag.split("}")[-1]] = prop.text
    for kind, prefix in (("direct", "./{*}dependencies/{*}dependency"),
                         ("managed", "./{*}dependencyManagement/{*}dependencies/{*}dependency"),
                         ("plugin", "./{*}build/{*}plugins/{*}plugin")):
        for node in root.findall(prefix):
            key = kind + " " + node.findtext("{*}groupId", "") + ":" + node.findtext("{*}artifactId")
            if key in entries:
                raise ValueError("Review duplicate Maven entry " + key)
            entries[key] = [node.findtext("{*}version", "inherited"), node.findtext("{*}scope", "")]
    return entries


def fields(source):
    # A source inventory only. Preserve quoted descriptions while removing comments.
    code = re.sub(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/',
                  lambda m: m[0] if m[0].startswith('"') else " ", source, flags=re.S)
    matches = re.finditer(r'@GUIparameter\b', code)
    result = {}
    for mark in matches:
        field = re.match(r'\s*(\((?:[^()"]|"(?:\\.|[^"\\])*")*\))?\s*'
                         r'(?:(?:public|private|protected|static|final|transient|volatile)\s+)*'
                         r'([\w.]+)\s+(\w+)\s*(?:=\s*([^;]+))?;', code[mark.end():])
        if not field or field[3] in result:
            raise ValueError("Review GUI annotation near line " + str(code.count("\n", 0, mark.start()) + 1))
        result[field[3]] = {"type": field[2], "initialiser": (field[4] or "").strip(),
                            "annotation": (field[1] or "").strip()}
    return result


def managers(tree):
    return {Path(path).stem + "." + key: value for path in MANAGERS
            for key, value in fields(tree.read("src/main/java/simpaths/" + path).decode()).items()}


def merge_checks(base, deployed, release, shared):
    """Count textual conflicts in temporary files. A clean merge still needs review."""
    results = {}
    with tempfile.TemporaryDirectory() as folder:
        for path in shared:
            candidates = (release, base, deployed)
            if not path.endswith((".java", ".xml")):
                continue
            if any(path not in tree.files or path in tree.missing for tree in candidates):
                results[path] = None
                continue
            copies = [Path(folder) / name for name in ("new", "base", "web")]
            for tree, copy in zip(candidates, copies):
                copy.write_bytes(tree.read(path))
            check = subprocess.run(["git", "merge-file", "-p", *copies], cwd=folder, stdout=subprocess.DEVNULL)
            if not 0 <= check.returncode <= 127:
                raise ValueError("Cannot perform text merge check for " + path)
            results[path] = check.returncode
    return results


def review(base, deployed, release):
    upstream = changes(base.files, release.files)
    web = changes(base.files, deployed.files)
    shared = sorted(p for p in upstream.keys() & web.keys() if upstream[p] != web[p])
    unavailable = {name: sorted(p for p in tree.missing if p in tree.inputs or not p.startswith("input/"))
                   for name, tree in (("base", base), ("deployed", deployed), ("release", release))}
    public = set(deployed.inputs.values()) & deployed.available
    return {
        "status": "incomplete" if any(unavailable.values()) else "inventory complete",
        "qualification": "pending",
        "commits": {"base": base.revision, "deployed": deployed.revision, "release": release.revision},
        "missing": unavailable,
        "identical_local_inputs": sorted(p for p in release.inputs if release.inputs[p] in public),
        "release_inputs": release.inputs,
        "input_changes_from_deployed": changes(deployed.inputs, release.inputs),
        "workbooks": workbook_diff(deployed, release),
        "web_and_upstream_edits": shared,
        "text_merge_conflicts": merge_checks(base, deployed, release, shared),
        "web_only_sources": sorted(p for p in web if p.startswith("src/main/") and p not in release.files
                                   and p not in base.files),
        "upstream_changes": upstream,
        "gui_from_deployed": changes(managers(deployed), managers(release)),
        "gui_from_upstream": changes(managers(base), managers(release)),
        "maven_from_deployed": changes(pom(deployed.read("pom.xml")), pom(release.read("pom.xml"))),
        "maven_from_upstream": changes(pom(base.read("pom.xml")), pom(release.read("pom.xml"))),
    }


def summary(report):
    lines = ["# SimPaths upgrade comparison", "", report["status"] + ". Qualification pending.",
             "Only committed files were examined. No model, tests or build plugins were run.", ""]
    for label, commit in report["commits"].items():
        lines.append(f"- {label} `{commit}`")

    def section(title, items):
        items = sorted(items)
        lines.extend(["", f"## {title} ({len(items)})", ""])
        lines.extend(f"- `{item}`" for item in items)

    for label, paths in report["missing"].items():
        section("Missing local objects in " + label, paths)
    section("Files edited both upstream and for the web", report["web_and_upstream_edits"])
    section("Text merge conflict counts for Java and XML",
            [f"{p} — {count if count is not None else 'unavailable'}"
             for p, count in report["text_merge_conflicts"].items()])
    section("Web sources to port", report["web_only_sources"])
    section("Release inputs already available in deployed Git history", report["identical_local_inputs"])
    for label, key in (("Input paths", "input_changes_from_deployed"), ("GUI fields", "gui_from_deployed"),
                       ("Maven declarations", "maven_from_deployed")):
        for status, index in (("added", 0), ("removed", 1), ("changed", None)):
            section(label + " " + status + " relative to deployment",
                    [p for p, pair in report[key].items() if (None not in pair if index is None else pair[index] is None)])
    section("Existing workbooks with different sheet lists",
            [p for p, w in report["workbooks"].items() if w.get("before") and w["before"] != w["after"]])
    lines.extend(["", "Missing objects refer to the source repositories. If requested, staged.json records a separate verified export.",
                  "Review comparison.json for hashes, sheet lists, source initialisers and Maven declarations.",
                  "Renames can appear as removals and additions. GUI declarations do not establish effective runtime values."])
    return "\n".join(lines) + "\n"


def stage(deployed, release, destination, fetch):
    """Export public main sources and data into an empty directory, checking each blob."""
    selected = {p: oid for p, oid in release.files.items()
                if p == "pom.xml" or p.startswith("src/main/") or p in release.inputs}
    public = set(deployed.inputs.values()) & deployed.available
    unavailable = [p for p, oid in selected.items() if oid not in release.available
                   and not (p in release.inputs and oid in public)]
    if any(p not in release.inputs for p in unavailable):
        raise ValueError("Fetch missing main sources and pom.xml in the release checkout first")
    if unavailable and not fetch:
        raise ValueError(f"Missing {len(unavailable)} public input files. See the comparison report.")
    destination.mkdir(mode=0o700)
    records = {}
    # Check missing files first, before materialising large local UKMOD inputs.
    for p in sorted(selected, key=lambda p: (p not in unavailable, p)):
        oid = selected[p]
        path = destination / p
        if Path(p).is_absolute() or ".." in Path(p).parts or ".git" in Path(p).parts:
            raise ValueError("Unexpected path in release")
        path.parent.mkdir(exist_ok=True, parents=True)
        if p in unavailable:
            print("Downloading pinned public input", p, flush=True)
            url = "https://raw.githubusercontent.com/simpaths/SimPaths/" + release.revision + "/" + quote(p)
            subprocess.run(["curl", "-q", "--proto", "=https", "--fail", "--silent", "--show-error",
                            "--max-time", "300", "--retry", "2", "--output", path, url], check=True)
            origin = "upstream download"
        else:
            tree = release if oid in release.available else deployed
            with path.open("xb") as stream:
                git(tree.repo, "cat-file", "blob", oid, output=stream)
            origin = "release" if tree is release else "identical deployed input"
        if git(release.repo, "hash-object", "--no-filters", "--", path.resolve()).decode().strip() != oid:
            raise ValueError(f"Unexpected contents for {p}")
        with path.open("rb") as stream:
            if stream.read(44).startswith(b"version https://git-lfs.github.com/spec/"):
                raise ValueError(f"Resolve Git LFS for {p} before qualification")
            stream.seek(0)
            records[p] = {"origin": origin, "git_blob": oid,
                          "sha256": hashlib.file_digest(stream, "sha256").hexdigest()}
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, default=Path(__file__).resolve().parents[1])
    for arg in ("base", "deployed", "source", "release", "out"):
        parser.add_argument("--" + arg, required=True)
    parser.add_argument("--stage", action="store_true", help="Export public sources and inputs under OUT/desktop")
    parser.add_argument("--fetch-missing", action="store_true", help="Fetch missing public inputs at the pinned release")
    args = parser.parse_args()
    if args.fetch_missing and not args.stage:
        parser.error("--fetch-missing requires --stage")
    base, deployed = Tree(args.repository, args.base), Tree(args.repository, args.deployed)
    release = Tree(args.source, args.release)
    report = review(base, deployed, release)
    out = Path(args.out).resolve()
    out.mkdir(mode=0o700)
    (out / "COPYRIGHT.md").write_text("(C) Copyright 2026, by Ross Richardson\n\n"
                                      "Generated SimPaths public release comparison.\n\n@author ross richardson\n")
    (out / "comparison.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    (out / "README.md").write_text(summary(report))
    if args.stage:
        records = stage(deployed, release, out / "desktop", args.fetch_missing)
        receipt = {"release": args.release, "files": records, "qualification": "pending"}
        (out / "staged.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
        print(f"Verified {len(records)} staged files. Source checkout remains unchanged.")
        if not report["missing"]["base"] and not report["missing"]["deployed"]:
            return 0
    print(report["status"], "–", out / "README.md")
    return 2 if report["status"] == "incomplete" else 0


if __name__ == "__main__":
    raise SystemExit(main())
