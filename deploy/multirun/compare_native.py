"""(C) Copyright 2026, by Ross Richardson

Run a local public-data native/normalised MultiRun comparison in fresh workspaces.
This is a maintainer proof, not an upload endpoint, queue worker or sandbox.

@author ross richardson
"""

import argparse
from collections import Counter
import csv
from decimal import Decimal
import hashlib
import math
from pathlib import Path
import shutil
import sys
import tempfile

from .artifacts import ArtifactError, canonical, copy_verified, fingerprint, verify, write_attribution, write_json
from .configuration import normalise
from .local_process import java_command, require_local_runtime, run_java
from deploy.uk_training import TRAINING_YEAR
from .prepare_training import RECEIPT_VERSION, UK_RECEIPT_VERSION
from .queue_adapter import read_prepared
from .run_options import read_records, run_options
from .schema import OUTPUT_CONTRACT, SCHEMA_VERSION

HERE = Path(__file__).resolve().parent


YEAR_EXPORTS = frozenset({
    "alignment_wealth_flows.csv", "inheritance_balances.csv", "inheritance_death_events.csv",
    "inheritance_family_links.csv", "inheritance_orphan_exits.csv", "inheritance_orphan_reassignments.csv",
    "inheritance_synthetic_matches.csv", "inheritance_transfers.csv",
})


ANNUAL_EXPORTS = frozenset({
    "AlignmentStatistics.csv", "BenefitUnit.csv", "DemographicStatistics.csv",
    "HealthStatistics.csv", "Household.csv", "LabourStatistics.csv", "Person.csv",
    "WealthIncomeStatistics.csv", "WellbeingByGender.csv",
})


def proof_configuration(start_year=2019):
    if start_year not in (2019, TRAINING_YEAR):
        raise ArtifactError("Unsupported UK training survey")
    # The new wealth projection can leave the previous saving-rate control inactive.
    if start_year == TRAINING_YEAR:
        prefix, parameter, values = "donors", "model_args.donorPoolAveraging", [True, False]
    else:
        prefix, parameter, values = "savings", "model_args.savingRate", [0.04, 0.06]
    return normalise({
        "schema_version": SCHEMA_VERSION, "model_release": "local-pinned-jar",
        "dataset_revision": "local-prepared-public-training",
        "experiment": {"name": "Native compatibility proof"},
        "common": {"country": "UK", "start_year": start_year, "end_year": start_year + 1, "population": 2000},
        "seed_plan": {"mode": "standard", "repetitions": 3},
        "sweep": {"id_prefix": prefix, "combination": "all", "base": {},
                  "parameters": {parameter: values}},
        "output_contract": OUTPUT_CONTRACT,
    })


def csv_summary(path):
    """Exact multiset comparison: ignore only operational 'run'; retain every ID/value."""
    row_hashes, wealth_hashes, years, runs = [], [], set(), set()
    with path.open(newline="", encoding="utf-8") as source:
        reader = csv.reader(source)
        header = next(reader, None)
        year_only = path.name in YEAR_EXPORTS
        if not header or len(set(header)) != len(header):
            raise ArtifactError("Missing or invalid CSV header")
        if year_only:
            if header[0] != "year" or len(header) < 2 or {"run", "time"} & set(header):
                raise ArtifactError("Unexpected event export header")
        elif not {"run", "time"} <= set(header):
            raise ArtifactError("Missing or invalid CSV header")
        keep = [i for i, name in enumerate(header) if name != "run"]
        for row in reader:
            if len(row) != len(header):
                raise ArtifactError("Incomplete CSV record")
            time = Decimal(row[header.index("year" if year_only else "time")])
            if not time.is_finite():
                raise ArtifactError("Non-finite CSV time")
            years.add(format(time.normalize(), "f"))
            if not year_only:
                runs.add(row[header.index("run")])
            row_hashes.append(hashlib.sha256(canonical([row[i] for i in keep]).encode()).digest())
            if "wealthTotValue" in header:
                # Preserve pairing by time/entity, without the operational run ID.
                indices = [i for i, name in enumerate(header)
                           if name in ("time", "wealthTotValue") or name.startswith("id_")]
                wealth_hashes.append(hashlib.sha256(canonical([row[i] for i in indices]).encode()).digest())
    if not year_only and (not row_hashes or len(runs) != 1):
        raise ArtifactError("CSV must contain records for exactly one native run")
    hasher = hashlib.sha256(canonical([header[i] for i in keep]).encode())
    for row_hash in sorted(row_hashes):
        hasher.update(row_hash)
    return {"records": len(row_hashes), "years": sorted(years), "run_values": sorted(runs),
            "scientific_sha256": hasher.hexdigest(),
            "wealth_sha256": hashlib.sha256(b"".join(sorted(wealth_hashes))).hexdigest() if wealth_hashes else None,
            "file": fingerprint(path)}


def saved_options(option_file):
    # The evidence keeps the native file once, under the first seed.
    path = option_file if option_file.exists() else option_file.parents[1] / "606/options.txt"
    records, _ = read_records(path)
    if len(records) == 1 and option_file == path:
        return records[0]
    if [r["randomSeedIfFixed"] for r in records] != ["606", "607", "608"]:
        raise ArtifactError("Missing or reordered native evidence")
    return next(r for r in records if r["randomSeedIfFixed"] == option_file.parent.name)


def option_differences(evidence):
    """Check what Build recorded for each paired seed. Report field names only."""
    differences = {}
    for seed in ("606", "607", "608"):
        native, baseline, scenario = [
            saved_options(Path(evidence) / label / seed / "options.txt")
            for label in ("native-reference", "normalised-baseline", "normalised-scenario")
        ]
        for name, before, after in (("baseline", native, baseline), ("scenario", baseline, scenario)):
            changed = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
            expected = {"donorPoolAveraging"} if name == "scenario" else set()
            if changed != expected:
                differences[f"{seed}/{name}"] = sorted(changed ^ expected)
    return differences


def check_balance_keys(folder):
    """A shared input database must not cause one seed to receive another seed's ledger."""
    def keys(name, year, identifier):
        result = set()
        with (folder / name).open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if not {year, identifier} <= set(reader.fieldnames or []):
                raise ArtifactError(f"Missing balance comparison fields in {name}")
            for row in reader:
                key = Decimal(row[year]), row[identifier]
                if not key[1] or key in result:
                    raise ArtifactError(f"Missing or duplicate benefit unit in {name}")
                result.add(key)
        return result

    units = keys("BenefitUnit.csv", "time", "id_BenefitUnit")
    balances = keys("inheritance_balances.csv", "year", "benefit_unit_id")
    if units != balances:
        raise ArtifactError("Inheritance balances do not match this run's benefit units and years")


def inspect_outputs(output, destination, expected_setting, start_year=2019):
    runs = {}
    for repetition in run_options(output, ["606", "607", "608"]):
        fields = repetition.fields
        seed = repetition.seed
        years = [str(start_year), str(start_year + 1)]
        field = "donorPoolAveraging" if start_year == TRAINING_YEAR else "savingRate"
        expected = {"country": "UK", "startYear": years[0], "endYear": years[1],
                    "popSize": "2000", field: str(expected_setting).lower()}
        if any(fields.get(key) != value for key, value in expected.items()):
            raise ArtifactError("Native run metadata does not match the submitted settings")
        run = repetition.folder
        csvs = {p.name: csv_summary(p) for p in sorted((run / "csv").glob("*.csv"))}
        if start_year == TRAINING_YEAR:
            if not ANNUAL_EXPORTS <= csvs.keys() or any(csvs[n]["years"] != years for n in ANNUAL_EXPORTS):
                raise ArtifactError("Missing or incomplete UK annual export")
            if not YEAR_EXPORTS <= csvs.keys() or any(set(csvs[n]["years"]) - set(years) for n in YEAR_EXPORTS):
                missing = sorted(YEAR_EXPORTS - csvs.keys())
                raise ArtifactError(f"Missing or out-of-range wealth or inheritance export for seed {seed}, missing {missing}")
            check_balance_keys(run / "csv")
        for name in ("Person.csv", "BenefitUnit.csv"):
            if name not in csvs or csvs[name]["years"] != years:
                raise ArtifactError("Required annual microdata missing or incomplete")
        run_evidence = destination / seed
        run_evidence.mkdir(mode=0o700)
        if repetition.owns_file:
            shutil.copy2(repetition.path, run_evidence / "options.txt")
        shutil.copytree(run / "csv", run_evidence / "csv")
        runs[seed] = csvs
    return runs


def same_scientific_outputs(reference, candidate):
    if reference.keys() != candidate.keys():
        raise ArtifactError("Native and normalised seed sets differ")
    differences = []
    for seed in reference:
        if reference[seed].keys() != candidate[seed].keys():
            raise ArtifactError("Native and normalised output file sets differ")
        for name in reference[seed]:
            if reference[seed][name]["scientific_sha256"] != candidate[seed][name]["scientific_sha256"]:
                differences.append(f"{seed}/{name}")
    if differences:
        raise ArtifactError("Scientific CSV differences: " + ", ".join(differences))


def keyed_rows(path):
    """Read retained local proof CSVs without discarding duplicate entity/time keys."""
    with Path(path).open(newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        header = reader.fieldnames or []
        identifiers = [name for name in header if name.startswith("id_")]
        if len(header) != len(set(header)) or len(identifiers) != 1 or "time" not in header:
            raise ArtifactError("Expected one entity ID and time in proof CSV")
        rows = {}
        for row in reader:
            if None in row or None in row.values():
                raise ArtifactError("Incomplete proof CSV record")
            key = (row["time"], row[identifiers[0]])
            if key in rows:
                raise ArtifactError("Duplicate entity/time in proof CSV")
            rows[key] = row
    return header, rows


def differing_columns(reference, candidate):
    """Summarise differences without putting row contents/identifiers in diagnostics."""
    before_header, before = keyed_rows(reference)
    after_header, after = keyed_rows(candidate)
    columns, by_time = Counter(), {}
    for key in before.keys() & after.keys():
        for column in (set(before_header) & set(after_header)) - {"run"}:
            if before[key][column] != after[key][column]:
                columns[column] += 1
                by_time.setdefault(key[0], Counter())[column] += 1
    return {"reference_rows": len(before), "candidate_rows": len(after),
            "missing_entity_times": len(before.keys() - after.keys()),
            "added_entity_times": len(after.keys() - before.keys()),
            "missing_columns": sorted(set(before_header) - set(after_header)),
            "added_columns": sorted(set(after_header) - set(before_header)),
            "columns": dict(sorted(columns.items())),
            "by_time": {key: dict(sorted(value.items())) for key, value in sorted(by_time.items())}}


def scenario_income_changes(evidence, start_year=2019):
    if start_year == TRAINING_YEAR:
        entity, field = "BenefitUnit", "yDispMonth"
    else:
        entity, field = "Person", "yMiscPersGrossMonth"
    year = start_year + 1
    result = {}
    for seed in ("606", "607", "608"):
        tables = []
        for label in ("normalised-baseline", "normalised-scenario"):
            header, rows = keyed_rows(Path(evidence) / label / seed / f"csv/{entity}.csv")
            if field not in header:
                raise ArtifactError(f"Missing scenario field {field}")
            tables.append(rows)
        before, after = tables
        matched = changed = 0
        for key in before.keys() & after.keys():
            if Decimal(key[0]) != year:
                continue
            try:
                values = [float(table[key][field]) for table in tables]
            except ValueError:
                continue  # Native missing values are not evidence of an income effect.
            if all(math.isfinite(value) for value in values):
                matched += 1
                changed += values[0] != values[1]
        result[seed] = {f"matched_finite_{year}_records": matched, "changed_records": changed}
    return {"field": f"{entity}.{field}", "by_seed": result,
            "passed": all(item["changed_records"] > 0 for item in result.values())}


def scientific_differences(reference, candidate, evidence, label):
    """Count changed scientific fields by seed against the first native launch."""
    differences = {}
    for seed in reference.keys() & candidate.keys():
        for name in reference[seed].keys() & candidate[seed].keys():
            if reference[seed][name]["scientific_sha256"] != candidate[seed][name]["scientific_sha256"]:
                if name in YEAR_EXPORTS:
                    differences[f"{seed}/{name}"] = {"event_export_changed": True}
                    continue
                differences[f"{seed}/{name}"] = differing_columns(
                    Path(evidence) / "native-reference" / seed / "csv" / name,
                    Path(evidence) / label / seed / "csv" / name)
    return differences


def check_results(attempts, evidence, report, start_year=2019):
    # Record independent checks even when baseline equality fails; do not hide
    # real scientific differences by excluding further fields from comparison.
    if start_year == TRAINING_YEAR:
        report["unexpected_option_differences"] = option_differences(evidence)
    report["scenario_effect"] = scenario_income_changes(evidence, start_year)
    reference, candidate = attempts["native-reference"]["runs"], attempts["normalised-baseline"]["runs"]
    report["csv_differences"] = scientific_differences(reference, candidate, evidence, "normalised-baseline")
    if "native-repeat" in attempts:
        repeat = attempts["native-repeat"]["runs"]
        report["native_repeat_differences"] = scientific_differences(reference, repeat, evidence, "native-repeat")
        for seed in reference.keys() & repeat.keys():
            before, after = [saved_options(Path(evidence) / label / seed / "options.txt")
                             for label in ("native-reference", "native-repeat")]
            if before != after:
                raise ArtifactError(f"Native repeat changed saved options for seed {seed}")
    if report.get("unexpected_option_differences"):
        raise ArtifactError("Unexpected differences in saved UK options")
    same_scientific_outputs(reference, candidate)
    if "native-repeat" in attempts:
        same_scientific_outputs(reference, repeat)
    if not report["scenario_effect"]["passed"]:
        if start_year == TRAINING_YEAR:
            raise ArtifactError("Donor averaging scenario has no exported disposable income effect")
        raise ArtifactError("Saving-rate scenario has no exported non-labour income effect")


def compare(prepared, output, timeout_seconds=1200, *, repeat_native=False):
    require_local_runtime()
    if timeout_seconds <= 0:
        raise ValueError("A positive execution deadline is required")
    prepared, output = Path(prepared).absolute(), Path(output).absolute()
    output.mkdir(mode=0o700)
    report = {"passed": False, "scope": "local public training, 2000 people, three repetitions",
              "persistence": "root", "ignored_csv_columns": ["run"], "attempts": {}}
    try:
        write_attribution(output)
        receipt = read_prepared(prepared)
        identity = receipt["identity"]
        if identity["format"] not in (RECEIPT_VERSION, UK_RECEIPT_VERSION):
            raise ArtifactError("Invalid local preparation receipt")
        if fingerprint(prepared / "model.jar") != identity["model"]:
            raise ArtifactError("Prepared model JAR has changed")
        verify(prepared / "input", identity["prepared"])
        report["prepared_sha256"] = receipt["sha256"]
        report["model"] = identity["model"]
        year = identity["start_year"]
        report["years"] = [year, year + 1]
        snapshot = proof_configuration(year)
        write_json(output / "configuration.json", snapshot.as_dict())
        report["configuration_sha256"] = snapshot.configuration_sha256
        reference = "native_reference_2021.yml" if year == TRAINING_YEAR else "native_reference.yml"
        field = "donorPoolAveraging" if year == TRAINING_YEAR else "savingRate"
        baseline, scenario = snapshot.as_dict()["run_sets"]
        configurations = [("native-reference", (HERE / reference).read_text(), baseline["model_args"][field]),
                          ("normalised-baseline", snapshot.native_yaml(baseline["id"]), baseline["model_args"][field]),
                          ("normalised-scenario", snapshot.native_yaml(scenario["id"]), scenario["model_args"][field])]
        if repeat_native:
            configurations.append(("native-repeat", configurations[0][1], baseline["model_args"][field]))
        for label, configuration, setting in configurations:
            print(f"Running {label}: seeds 606, 607, 608", flush=True)
            evidence = output / label
            evidence.mkdir(mode=0o700)
            (evidence / "native.yml").write_text(configuration)
            size = sum(item["bytes"] for item in identity["prepared"].values())
            # Native MultiRun additionally copies workbooks/DB for its first run.
            if shutil.disk_usage(output).free < 2 * size + 1024**3:
                raise ArtifactError("Insufficient space for a run workspace and native output copy")
            with tempfile.TemporaryDirectory(prefix="attempt-", dir=output) as temporary:
                workspace = Path(temporary)
                copy_verified(prepared / "input", identity["prepared"], workspace / "input")
                (workspace / "config").mkdir()
                (workspace / "config" / "proof.yml").write_text(configuration)
                # Explicitly preserve native root population reuse within each
                # Run Set; each independent Run Set starts from a fresh copy.
                seconds = run_java(java_command(prepared / "model.jar",
                                   "simpaths.experiment.SimPathsMultiRun", "-config", "proof.yml", "-P", "root"),
                                   workspace, evidence / "native.log", timeout_seconds)
                runs = inspect_outputs(workspace / "output", evidence, setting, year)
            report["attempts"][label] = {"seconds": seconds, "runs": runs}
        verify(prepared / "input", identity["prepared"])
        if fingerprint(prepared / "model.jar") != identity["model"]:
            raise ArtifactError("Model JAR changed during proof")
        check_results(report["attempts"], output, report, year)
        report["passed"] = True
    except Exception as error:
        report["error"] = str(error)
        raise
    finally:
        write_json(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout-seconds", type=int, default=1200)
    parser.add_argument("--repeat-native", action="store_true",
                        help="Repeat the independent native baseline in another fresh JVM")
    args = parser.parse_args()
    try:
        compare(args.prepared, args.output, args.timeout_seconds, repeat_native=args.repeat_native)
    except (ArtifactError, RuntimeError, OSError) as error:
        print(f"FAILED: {error}. Evidence: {args.output}", file=sys.stderr)
        return 1
    print(f"PASS: native outputs match and scenario changes output. Evidence: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
