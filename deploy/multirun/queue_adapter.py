"""(C) Copyright 2026, by Ross Richardson

Model-owned adapter for an isolated local queue proof with prepared public data.
No upload endpoint or production isolation; the native scientific code is unchanged.

@author ross richardson
"""

from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import shutil
import sys

from .artifacts import (ArtifactError, copy_verified, digest, fingerprint, inventory,
                        verify, write_json)
from .configuration import normalise
from .local_process import java_command, require_local_runtime
from .prepare_training import RECEIPT_VERSION, UK_RECEIPT_VERSION, ROOT
from deploy.uk_training import TRAINING_YEAR, SCHEDULE, ECONOMIC, POLICY_YEARS
from . import prepared_dataset

# These supported model fields are absent from the native options.txt writer.
# Their assignment is covered by the existing Java configuration fixture; do not
# invent completion evidence or change the scientific model merely to export them.
OPTIONS_NOT_EXPORTED = frozenset({"ignoreTargetsAtPopulationLoad",
                                  "lifetimeIncomeImpute"})


@dataclass(frozen=True)
class ExecutionCommand:
    argv: tuple
    env: dict


@dataclass(frozen=True)
class ValidationCommand:
    """Trusted private helper request; the platform enforces its retained budget."""
    argv: tuple
    input: bytes


class WorkspaceSpaceError(ArtifactError):
    """Model workspace preflight with counts for the platform's storage outcome."""
    def __init__(self, required_bytes, available_bytes):
        self.required_bytes, self.available_bytes = required_bytes, available_bytes
        super().__init__("Insufficient space for private inputs, native snapshot and 1 GiB reserve: "
                         f"need {required_bytes / 1024**3:.2f} GiB; available {available_bytes / 1024**3:.2f} GiB")


def read_prepared(prepared):
    prepared = Path(prepared)
    if fingerprint(prepared / "receipt.json")["bytes"] > 1024*1024:
        raise ArtifactError("Prepared receipt exceeds 1 MiB")
    receipt = json.loads((prepared / "receipt.json").read_text())
    identity = receipt["identity"]
    if identity["format"] == prepared_dataset.FORMAT:
        return prepared_dataset.check_receipt(receipt)
    if identity["format"] == prepared_dataset.INPUT_FORMAT:
        return prepared_dataset.check_input_receipt(receipt)
    if identity["format"] == UK_RECEIPT_VERSION:
        year = TRAINING_YEAR
        required = {SCHEDULE, ECONOMIC, f"InitialPopulations/population_initial_UK_{year}.csv"}
        required.update(f"UKMOD/UKMODoutput/uk_{y}_std.txt" for y in POLICY_YEARS)
        sources = identity.get("sources")
        prepared_files = identity.get("prepared")
        prepared_dataset.check_manifest(sources)
        prepared_dataset.check_manifest(prepared_files)
        prepared_dataset.check_manifest({"model.jar": identity.get("model")})
        generated = {"input.mv.db", "DatabaseCountryYear.xlsx", "tax_donor_population_UK.csv"}
        if (not required <= sources.keys() or generated & sources.keys()
                or any(not prepared_files.get(name, {}).get("bytes") for name in generated)
                or not identity["model"]["bytes"] or any(not item["bytes"] for item in sources.values())
                or any(identity["prepared"].get(name) != item for name, item in sources.items())
                or identity.get("policy_years") != [POLICY_YEARS[0], POLICY_YEARS[-1]]):
            raise ArtifactError("Incomplete UK training release")
    elif identity["format"] == RECEIPT_VERSION:
        year = 2019
    else:
        raise ArtifactError("Unsupported training release")
    if (identity["source"] != "bundled-public-training"
            or identity["country"] != "UK" or identity["start_year"] != year
            or digest(identity) != receipt["sha256"]):
        raise ArtifactError("Unsupported or invalid prepared public-data receipt")
    return receipt


def submission_arguments(configuration, prepared):
    """Translate the model normaliser to the generic queue without importing it."""
    normalised = normalise(configuration)
    frozen = normalised.as_dict()
    receipt = read_prepared(prepared)
    common = frozen["common"]
    if receipt["identity"]["format"] == prepared_dataset.FORMAT:
        prepared_dataset.validate_selection(frozen, receipt)
    elif receipt['identity']['format'] == prepared_dataset.INPUT_FORMAT:
        prepared_dataset.validate_input_selection(frozen, receipt)
    elif (common["start_year"] != receipt["identity"]["start_year"] or common["end_year"] != common["start_year"] + 1
            or common["population"] > 2000 or len(frozen["seed_plan"]["seeds"]) > 3):
        raise ArtifactError("Local queue proof supports two years from the survey year, at most 2000 people and three repetitions")
    for run in frozen['run_sets']:
        if (run.get('dataset_revision', frozen['dataset_revision']) != frozen['dataset_revision']
                or run.get('common', common) != common):
            raise ArtifactError('Resolve each configuration through the submission service before queueing')
    runs = []
    for item in frozen["run_sets"]:
        editable = normalised.editable_configuration()
        editable.pop("sweep", None)
        editable["run_sets"] = [item]
        runs.append({"id": item["id"], "parameters": editable})
    return dict(label=frozen["experiment"]["name"],
                model_digest="sha256:" + receipt["identity"]["model"]["sha256"],
                dataset_id=frozen["dataset_revision"], seed_plan=frozen["seed_plan"]["seeds"],
                run_sets=runs)


class SimPathsLocalAdapter:
    def __init__(self, prepared):
        self.prepared = Path(prepared).absolute()
        self.receipt = read_prepared(self.prepared)

    def _configuration(self, lease):
        spec = lease.specification
        if (spec["prepared_fingerprint"] != self.receipt["sha256"]
                or spec["model_digest"] != "sha256:" + self.receipt["identity"]["model"]["sha256"]):
            raise ArtifactError("Queued model or prepared inputs do not match the approved revision")
        item = next(item for item in spec["run_sets"] if item["id"] == lease.configuration_id)
        config = normalise(item["parameters"])
        translated = submission_arguments(config.editable_configuration(), self.prepared)
        if (translated["seed_plan"] != spec["seeds"] or translated["dataset_id"] != spec["dataset_id"]
                or [r["id"] for r in translated["run_sets"]] != [lease.configuration_id]):
            raise ArtifactError("Model configuration differs from the queued Run Set or seeds")
        return config

    def command(self, lease, work):
        if self.receipt['identity']['format'] == prepared_dataset.INPUT_FORMAT:
            raise ArtifactError('Selected user/provider inputs require the container adapter')
        config = self._configuration(lease)
        # All expensive copying/hashing runs under the supervisor's deadline.
        write_json(work / "request.json", dict(prepared=str(self.prepared),
            prepared_fingerprint=self.receipt["sha256"], configuration=config.editable_configuration(),
            run_set_id=lease.configuration_id))
        return ExecutionCommand((sys.executable, "-m", "deploy.multirun.queue_adapter", "--execute"),
                                {"PYTHONPATH": str(ROOT)})

    def validate(self, lease, work):
        config = self._configuration(lease)
        return validate_outputs(work / "output", config, lease.configuration_id)

    def validation_command(self, lease, work, *, workers):
        """Build the bounded validation request without reading scientific rows.

        The caller starts this command in the stopped model's retained resource
        allocation, supervises its complete process tree, and checks its receipts.
        """
        if type(workers) is not int or workers not in (1, 2):
            raise ArtifactError('Use one or two bounded output validation workers')
        config = self._configuration(lease)
        request = json.dumps(dict(output=str((Path(work) / 'output').absolute()),
            configuration=config.editable_configuration(), run_set_id=lease.configuration_id,
            workers=workers), allow_nan=False, separators=(',', ':')).encode('utf-8')
        if len(request) > 1024**2:
            raise ArtifactError('Output validation request exceeds its private limit')
        return ValidationCommand((sys.executable, '-I', '-B',
            str(Path(__file__).with_name('output_validation.py').resolve())), request)


def _equals(actual, expected):
    if isinstance(expected, bool):
        return actual == str(expected).lower()
    if isinstance(expected, (int, float)):
        try:
            return Decimal(actual) == Decimal(str(expected))
        except (InvalidOperation, TypeError):
            return False
    return actual == str(expected)


def require_workspace_space(identity, workspace, *, minimum_bytes=0):
    """Allow for the private copy and the native first-run input snapshot.

    ExperimentManager.setupExperiment copies only top-level .xls/.xlsx/.db
    entries. MultiRun disables further snapshots after the first repetition.
    The minimum includes a 1 GiB reserve. Scaled allocations also require their
    full working allowance to be free before copying. Neither check is a physical
    disk quota; the executor separately monitors the running workspace's size.
    """
    required = max(workspace_required_bytes(identity),minimum_bytes)
    available = shutil.disk_usage(workspace).free
    if available < required:
        raise WorkspaceSpaceError(required, available)


def workspace_required_bytes(identity):
    """Same minimum estimate for admission and the final launch check."""
    inputs = identity["prepared"]
    native_copy = sum(item["bytes"] for name, item in inputs.items()
                      if "/" not in name and name.endswith((".xls", ".xlsx", ".db")))
    return (sum(item["bytes"] for item in inputs.values()) + native_copy
            + identity["model"]["bytes"] + 1024**3)


OUTPUT_CSV_FILES = frozenset({
    'Person.csv', 'BenefitUnit.csv', 'Household.csv', 'WealthIncomeStatistics.csv',
    'DemographicStatistics.csv', 'AlignmentStatistics.csv', 'LabourStatistics.csv',
    'HealthStatistics.csv', 'WellbeingByGender.csv',
})


def result_name(run):
    data = normalise(run['parameters']).as_dict()
    return next(r['name'] for r in data['run_sets'] if r['id'] == run['id'])


def result_deletion_targets(lease):
    """Scientific run outputs; diagnostics outside output/ remain separately held."""
    if lease.specification.get('operation') == 'prepare':
        raise ArtifactError('Prepared inputs require dataset lifecycle management')
    return ['output']


def result_catalogue(lease, work):
    """Recheck retained outputs without needing the original prepared inputs.

    JAS-mine-web compares these fingerprints with the successful attempt's
    PostgreSQL receipts. Export named scientific CSVs and each run's options.txt.
    """
    config = _result_configuration(lease)
    return validate_outputs(work / 'output', config, lease.configuration_id, include_files=True)


def _result_configuration(lease):
    """Frozen settings and seed identity shared by strict and receipt-bound reads."""
    run = next(r for r in lease.specification['run_sets'] if r['id'] == lease.configuration_id)
    config = normalise(run['parameters'])
    if config.as_dict()['seed_plan']['seeds'] != lease.specification['seeds']:
        raise ArtifactError('Result seed plan differs from the submitted configuration')
    return config


def result_settings(lease):
    """Full frozen configuration supplements fields omitted by options.txt."""
    run=next(r for r in lease.specification['run_sets'] if r['id']==lease.configuration_id)
    config=normalise(run['parameters'])
    return dict(configuration=config.as_dict(),native_configuration=config.native_configuration(lease.configuration_id))


def result_inputs(lease, resolved):
    """Receipt-bound prepared inputs; the platform separately enforces ownership.

    Export never opens the H2 database. Database re-upload remains unsupported.
    Source files, prepared database and workbooks are copied as verified bytes.
    """
    root=Path(resolved['location'])
    receipt=read_prepared(root)
    identity=receipt['identity']
    # Selected inputs run in containers: the queue pins the image, not the JAR.
    # The separately recorded JAR checksum is bound by the prepared receipt hash.
    if (identity['format']!=prepared_dataset.INPUT_FORMAT
            or receipt['sha256']!=lease.specification['prepared_fingerprint']
            or resolved['prepared_fingerprint']!=receipt['sha256']
            or resolved['dataset_id']!=lease.specification['dataset_id']
            or identity['source_image']!=lease.specification['model_digest']
            or resolved['model_digest']!=lease.specification['model_digest']):
        raise ArtifactError('Prepared inputs differ from this configuration')
    allowed={'input.mv.db','tax_donor_population_UK.csv','DatabaseCountryYear.xlsx','EUROMODpolicySchedule.xlsx'}
    allowed.update(identity['sources']['defaults'])
    for name in identity['sources']['uploads']:
        allowed.add(('InitialPopulations/' if name.endswith('.csv') else
                     'EUROMODoutput/' if name.endswith('.txt') else '')+name)
    # Diagnostic/lock files are not reusable scientific inputs. Do not silently
    # export an unexpected new file type merely because it is beneath input/.
    excluded={'input.trace.db','input.lock.db','input.mv.db.lock'}
    if set(identity['prepared'])-allowed-excluded:
        raise ArtifactError('Prepared input export contains unsupported files')
    verify(root/'input',identity['prepared'])
    return dict(files=[dict(name=name,path='input/'+name,**entry)
                       for name,entry in sorted(identity['prepared'].items()) if name in allowed],
                metadata=dict(format='simpaths-prepared-input-export-v1',country=identity['country'],
                    start_year=identity['start_year'],source_image=identity['source_image'],
                    selection=identity['selection']))


def validate_outputs(output, configuration, run_set_id, *, include_files=False, workers=1):
    """Verify actual seeds, settings and required annual CSVs, then hash outputs.

    This checks completion against the submission, not equality between repeated
    scientific executions; it does not waive the known receipt-flag RNG issue.
    """
    return _catalogue_outputs(output, configuration, run_set_id,
                              include_files=include_files, validate_rows=True, workers=workers)


def _catalogue_outputs(output, configuration, run_set_id, *, include_files, validate_rows, workers=1):
    """Hash exact CSV/options bytes and check native settings and seed identity.

    Every completion and ordinary result read requests row validation. The sole
    caller allowed to omit that repeated scan is the completed-output receipt verifier,
    which must match these hashes to already validated successful SQL receipts
    before accepting any file for capture.
    """
    if type(workers) is not int or workers not in (1, 2):
        raise ArtifactError('Use one or two bounded output validation workers')
    data = configuration.as_dict()
    seeds = data["seed_plan"]["seeds"]
    native = configuration.native_configuration(run_set_id)
    expected = {"country": "UK", "startYear": native["startYear"], "endYear": native["endYear"],
                "popSize": native["popSize"], **native["model_args"]}
    expected = {key: value for key, value in expected.items() if key not in OPTIONS_NOT_EXPORTED}
    options = sorted(Path(output).glob("*/input/options.txt"))
    if len(options) != len(seeds):
        raise ArtifactError("Missing or extra completed repetitions")
    repetitions, seen = [], set()
    for path in options:
        fingerprint(path)
        fields = {}
        for line in path.read_text().splitlines():
            if ": " in line:
                key, value = line.split(": ", 1)
                if key in fields:
                    raise ArtifactError("Duplicate run metadata")
                fields[key] = value
        seed = fields.get("randomSeedIfFixed")
        if seed not in seeds or seed in seen:
            raise ArtifactError("Unexpected or repeated native seed")
        if any(not _equals(fields.get(key), value) for key, value in expected.items()):
            raise ArtifactError("Actual model settings differ from the submitted configuration")
        seen.add(seed)
        repetitions.append((path, seed))

    def validate_repetition(repetition):
        path, seed = repetition
        csv_dir = path.parent.parent / "csv"
        manifest = inventory(csv_dir)
        years_expected = set(range(native["startYear"], native["endYear"] + 1))
        for name in ("Person.csv", "BenefitUnit.csv"):
            if name not in manifest:
                raise ArtifactError("Required scientific output missing")
        if validate_rows:
            from .csv_validation import validate_annual_csv
            validate_annual_csv([csv_dir/name for name in ("Person.csv","BenefitUnit.csv")],years_expected)
        result = {"seed": seed, "fingerprint": digest({"options": fingerprint(path), "csv": manifest})}
        if include_files:
            # options.txt is already included in the recorded repetition hash.
            # Other native snapshot copies and logs are never read for export.
            result['files'] = [dict(name=name,
                path=(csv_dir / name).relative_to(Path(output).parent).as_posix(), **manifest[name])
                for name in sorted(OUTPUT_CSV_FILES & manifest.keys())]
            result['metadata'] = [dict(name='input/options.txt',
                path=path.relative_to(Path(output).parent).as_posix(),**fingerprint(path))]
        return result

    if workers == 1:
        validated = [validate_repetition(item) for item in repetitions]
    else:
        # Independent repetitions retain exactly the same per-run checks and
        # fingerprints. The supervising platform bounds all helper descendants
        # together; no new model execution or scientific calculation is started.
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix='output-validation') as executor:
            validated = list(executor.map(validate_repetition, repetitions))
    results = {item['seed']: item for item in validated}
    return [results[seed] for seed in seeds]


def execute():
    require_local_runtime()
    work = Path.cwd()
    request = json.loads((work / "request.json").read_text())
    prepared = Path(request["prepared"])
    receipt = read_prepared(prepared)
    if receipt['identity']['format'] == prepared_dataset.INPUT_FORMAT:
        raise ArtifactError('Selected user/provider inputs require container execution')
    if receipt["sha256"] != request["prepared_fingerprint"]:
        raise ArtifactError("Prepared dataset revision changed before execution")
    config = normalise(request["configuration"])
    # Recheck the restricted local-proof profile inside the supervised program.
    submission_arguments(config.editable_configuration(), prepared)
    identity = receipt["identity"]
    require_workspace_space(identity, work)
    if fingerprint(prepared / "model.jar", work / "model.jar") != identity["model"]:
        raise ArtifactError("Model JAR changed before execution")
    copy_verified(prepared / "input", identity["prepared"], work / "input")
    (work / "config").mkdir(mode=0o700)
    (work / "tmp").mkdir(mode=0o700)
    (work / "config/run.yml").write_text(config.native_yaml(request["run_set_id"]))
    from .workload_envelope import initial_heap_mib
    command = java_command(work / "model.jar", "simpaths.experiment.SimPathsMultiRun",
                           "-config", "run.yml", "-P", "root",
                           heap=str(initial_heap_mib(config.as_dict()['common'])//1024)+'g',
                           monitor_memory=True)
    # Keep the supervised PID and its parent-death guard when replacing Python.
    os.execv(command[0], command)


if __name__ == "__main__":
    if sys.argv[1:] != ["--execute"]:
        raise SystemExit("Use the local queue proof command; this is an internal adapter")
    execute()
