"""(C) Copyright 2026, by Ross Richardson

Pair native CSV folders with shared SimPaths settings or older per-run files.
@author ross richardson
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re

from .artifacts import ArtifactError, fingerprint


@dataclass(frozen=True)
class RunOptions:
    folder: Path
    path: Path
    fields: dict
    signature: dict

    @property
    def seed(self):
        return self.fields["randomSeedIfFixed"]

    @property
    def owns_file(self):
        return self.path.parent.parent == self.folder


def read_records(path):
    """Read the dashed separators emitted by SimPathsModel.saveRunParameters."""
    signature = fingerprint(path)
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != signature["sha256"]:
        raise ArtifactError("Native options changed while being read")
    records = []
    fields = None
    for line in data.decode("utf-8").splitlines():
        if line == "-" * 51:
            if fields is not None:
                records.append(fields)
            fields = {}
        elif ": " in line:
            if fields is None:  # Older fixtures have one record with no separator.
                fields = {}
            key, value = line.split(": ", 1)
            if key in fields:
                raise ArtifactError("Duplicate native run metadata")
            fields[key] = value
        elif line.strip():
            raise ArtifactError("Invalid native run metadata")
    if fields is not None:
        records.append(fields)
    if not records or any(not row.get("randomSeedIfFixed") for row in records):
        raise ArtifactError("Missing native seed")
    return records, signature


def run_options(output, seeds=None):
    """Validate a complete native layout before allowing any record to be used.

    In shared mode the native _seed_index suffix binds each CSV directory to
    one record. Timestamp order is unreliable. Keep the original file intact.
    """
    root = Path(output)
    paths = sorted(root.glob("*/input/options.txt"))
    folders = {csv.parent for csv in root.glob("*/csv")}
    if not folders or (seeds is not None and len(folders) != len(seeds)):
        raise ArtifactError("Missing or extra completed repetitions")
    if any(folder.is_symlink() or (folder / "csv").is_symlink() for folder in folders):
        raise ArtifactError("Symlink in native output")
    if len(paths) == 1 and len(folders) > 1:
        path = paths[0]
        records, signature = read_records(path)
        if len(records) != len(folders):
            raise ArtifactError("Missing or extra completed repetitions")
        by_index = {}
        for folder in folders:
            match = re.fullmatch(r".+_(-?\d+)_(0|[1-9]\d*)", folder.name)
            if not match or match[2] in by_index:
                raise ArtifactError("Missing or duplicate native run index")
            by_index[match[2]] = (folder, match[1])
        runs = []
        for index, fields in enumerate(records):
            folder, seed = by_index.get(str(index), (None, None))
            if seed != fields["randomSeedIfFixed"] or (index == 0 and folder != path.parent.parent):
                raise ArtifactError("Native options do not match the seed and run index")
            runs.append(RunOptions(folder, path, fields, signature))
        if seeds is not None and [run.seed for run in runs] != list(seeds):
            raise ArtifactError("Unexpected native seed order")
    else:
        if {path.parent.parent for path in paths} != folders:
            raise ArtifactError("Missing or extra completed repetitions")
        runs = []
        for path in paths:
            records, signature = read_records(path)
            if len(records) != 1:
                raise ArtifactError("Mixed shared and per-run options")
            runs.append(RunOptions(path.parent.parent, path, records[0], signature))
    actual = {run.seed for run in runs}
    if len(actual) != len(runs) or (seeds is not None and actual != set(seeds)):
        raise ArtifactError("Unexpected or repeated native seed")
    return runs
