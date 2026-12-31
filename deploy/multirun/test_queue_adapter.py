"""(C) Copyright 2026, by Ross Richardson

Model-owned queue adapter tests: frozen inputs, native settings and output evidence.

@author ross richardson
"""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from deploy.multirun.artifacts import ArtifactError, digest, fingerprint, write_json
from deploy.multirun.compare_native import proof_configuration
from deploy.multirun.prepare_training import RECEIPT_VERSION, UK_RECEIPT_VERSION
from deploy.multirun.queue_adapter import (OPTIONS_NOT_EXPORTED, SimPathsLocalAdapter,
    execute, read_prepared, require_workspace_space, submission_arguments, validate_outputs,
    result_catalogue, result_name, result_settings)


class QueueAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.prepared = self.root / "prepared"
        self.prepared.mkdir()
        identity = dict(format=RECEIPT_VERSION, source="bundled-public-training", country="UK",
                        start_year=2019, model={"sha256": "a" * 64, "bytes": 1}, prepared={})
        write_json(self.prepared / "receipt.json", {"identity": identity, "sha256": digest(identity)})
        self.configuration = proof_configuration()
        self.arguments = submission_arguments(self.configuration.editable_configuration(), self.prepared)
        self.spec = dict(self.arguments, seeds=self.arguments["seed_plan"], prepared_fingerprint=digest(identity))
        self.lease = SimpleNamespace(specification=self.spec, configuration_id="savings-0001")
        self.work = self.root / "work"
        self.work.mkdir()

    def test_uk_training_receipt_requires_matching_survey_schedule_and_generated_data(self):
        from deploy.multirun.run_queue_proof import proof_execution
        item = {"sha256": "b"*64, "bytes": 123}
        schedule = "UKMOD/UKMODpolicySchedule.xlsx"
        names = [schedule, "InitialPopulations/population_initial_UK_2021.csv",
                 "model_parameters/economic_time_series.xlsx"]
        names.extend(f"UKMOD/UKMODoutput/uk_{year}_std.txt" for year in range(2011, 2027))
        sources = dict.fromkeys(names, item)
        prepared = sources | dict.fromkeys(["input.mv.db", "DatabaseCountryYear.xlsx", "tax_donor_population_UK.csv"], item)
        identity = dict(format=UK_RECEIPT_VERSION, source="bundled-public-training", country="UK",
                        start_year=2021, policy_years=[2011, 2026], model=item, sources=sources, prepared=prepared)

        def save(data):
            (self.prepared / "receipt.json").write_text(json.dumps({"identity": data, "sha256": digest(data)}))

        save(identity)
        configuration, _ = proof_execution(read_prepared(self.prepared))
        self.assertEqual(configuration["common"]["start_year"], 2021)
        self.assertEqual(configuration["common"]["end_year"], 2022)
        submission = submission_arguments(configuration, self.prepared)
        self.assertEqual([run["parameters"]["run_sets"][0]["model_args"]["donorPoolAveraging"]
                          for run in submission["run_sets"]], [True, False])
        with self.assertRaises(ArtifactError):
            submission_arguments(self.configuration.editable_configuration(), self.prepared)
        for changes in ({"start_year": 2019}, {"prepared": prepared | {schedule: item | {"bytes": 1}}},
                        {"sources": {name: item for name in names if "2024" not in name}},
                        {"prepared": sources}, {"prepared": prepared | {"input.mv.db": item | {"bytes": 0}}}):
            save(identity | changes)
            with self.assertRaises(ArtifactError):
                read_prepared(self.prepared)

    def outputs(self):
        native = self.configuration.native_configuration("savings-0001")
        settings = dict(country="UK", startYear=2019, endYear=2020, popSize=2000, **native["model_args"])
        settings = {key: value for key, value in settings.items() if key not in OPTIONS_NOT_EXPORTED}
        for seed in self.spec["seeds"]:
            run = self.work / "output" / seed
            (run / "input").mkdir(parents=True)
            (run / "csv").mkdir()
            fields = settings | {"randomSeedIfFixed": seed}
            (run / "input/options.txt").write_text("\n".join(
                f"{key}: {str(value).lower() if isinstance(value, bool) else value}" for key, value in fields.items()))
            for name in ("Person.csv", "BenefitUnit.csv"):
                (run / "csv" / name).write_text(f"run,time,id,value\nrun-{seed},2019,1,2\nrun-{seed},2020,1,3\n")

    def validate(self):
        return validate_outputs(self.work / "output", self.configuration, "savings-0001")

    def test_translation_freezes_each_fixed_configuration_with_same_seed_plan(self):
        self.assertEqual(self.arguments["seed_plan"], ["606", "607", "608"])
        self.assertEqual(len(self.arguments["run_sets"]), 2)
        for item in self.arguments["run_sets"]:
            self.assertEqual(len(item["parameters"]["run_sets"]), 1)
            self.assertNotIn("sweep", item["parameters"])

    def test_command_uses_internal_module_and_only_explicit_environment(self):
        command = SimPathsLocalAdapter(self.prepared).command(self.lease, self.work)
        self.assertEqual(command.argv[-2:], ("deploy.multirun.queue_adapter", "--execute"))
        self.assertEqual(set(command.env), {"PYTHONPATH"})
        request = json.loads((self.work / "request.json").read_text())
        self.assertEqual(request["run_set_id"], "savings-0001")

    def test_local_queue_execution_opts_in_before_the_java_main_class(self):
        (self.prepared / "model.jar").write_bytes(b"fictional model jar")
        (self.prepared / "input").mkdir()
        identity = read_prepared(self.prepared)["identity"]
        identity["model"] = fingerprint(self.prepared / "model.jar")
        (self.prepared / "receipt.json").unlink()
        write_json(self.prepared / "receipt.json", {"identity": identity, "sha256": digest(identity)})
        arguments = submission_arguments(self.configuration.editable_configuration(), self.prepared)
        lease = SimpleNamespace(specification={**arguments, "seeds": arguments["seed_plan"],
                                "prepared_fingerprint": digest(identity)}, configuration_id="savings-0001")
        SimPathsLocalAdapter(self.prepared).command(lease, self.work)
        with patch("deploy.multirun.queue_adapter.require_local_runtime"), \
             patch("deploy.multirun.queue_adapter.Path.cwd", return_value=self.work), \
             patch("deploy.multirun.queue_adapter.shutil.disk_usage", return_value=SimpleNamespace(free=1 << 40)), \
             patch("deploy.multirun.local_process.shutil.which", return_value="/usr/bin/java"), \
             patch("deploy.multirun.queue_adapter.os.execv") as launched:
            execute()
        executable, command = launched.call_args.args
        self.assertEqual(executable, command[0])
        option = "-Djasmine.memory.monitor.enabled=true"
        self.assertEqual(command.count(option), 1)
        self.assertLess(command.index(option), command.index("-cp"))
        self.assertEqual(command[-5:], ["simpaths.experiment.SimPathsMultiRun", "-config", "run.yml", "-P", "root"])
        self.assertEqual((self.work / "config/run.yml").read_text(),
                         self.configuration.native_yaml("savings-0001"))

    def test_wrong_dataset_model_seed_or_run_identity_rejected(self):
        adapter = SimPathsLocalAdapter(self.prepared)
        for key, value in (("prepared_fingerprint", "b" * 64), ("model_digest", "sha256:" + "b" * 64),
                           ("seeds", ["600"]), ("dataset_id", "different")):
            original = self.spec[key]
            self.spec[key] = value
            with self.assertRaises(ArtifactError):
                adapter.command(self.lease, self.work)
            self.spec[key] = original

    def test_unsupported_proof_profile_and_receipt_tampering_rejected(self):
        document = self.configuration.editable_configuration()
        document["common"]["population"] = 50000
        with self.assertRaises(ArtifactError):
            submission_arguments(document, self.prepared)
        receipt = json.loads((self.prepared / "receipt.json").read_text())
        receipt["identity"]["source"] = "unapproved-dataset"
        (self.prepared / "receipt.json").write_text(json.dumps(receipt))
        with self.assertRaises(ArtifactError):
            read_prepared(self.prepared)

    def combine_options(self):
        # Run IDs need not be in timestamp order.
        runs, blocks = [], []
        for index, seed in enumerate(self.spec["seeds"]):
            run = self.work / "output" / seed
            option = run / "input/options.txt"
            blocks.append("-" * 51 + "\n" + option.read_text() + "\n")
            option.unlink()
            if index:
                option.parent.rmdir()
            runs.append(run.rename(run.with_name(f"trial{3-index}_{seed}_{index}")))
        (runs[0] / "input/options.txt").write_text("".join(blocks))
        return runs, blocks

    def test_shared_settings_are_exported_once_in_seed_order(self):
        self.outputs()
        runs, blocks = self.combine_options()
        path = runs[0] / "input/options.txt"
        rows = result_catalogue(self.lease, self.work)
        self.assertEqual([r["seed"] for r in rows], self.spec["seeds"])
        self.assertEqual([len(r["metadata"]) for r in rows], [1, 0, 0])
        self.assertEqual(self.work / rows[0]["metadata"][0]["path"], path)
        for run, row in zip(runs, rows):
            for file in row["files"]:
                self.assertEqual((self.work / file["path"]).parent, run / "csv")
        self.assertEqual(validate_outputs(self.work / "output", self.configuration,
                                         "savings-0001", workers=2), self.validate())
        self.assertEqual(path.read_text(), "".join(blocks))

    def test_shared_settings_require_one_correct_record_per_folder(self):
        self.outputs()
        runs, blocks = self.combine_options()
        path = runs[0] / "input/options.txt"
        original = "".join(blocks)
        for content in ("".join(blocks[:2]), original + blocks[-1], "".join(reversed(blocks)),
                        original.replace("607", "606"), original.replace("savingRate: 0.04", "savingRate: 0.07"),
                        original + "randomSeedIfFixed: 608\n", original + "-" * 51):
            with self.subTest(content=content), self.assertRaises(ArtifactError):
                path.write_text(content)
                self.validate()
        path.write_text(original)
        extra = runs[1] / "input/options.txt"
        extra.parent.mkdir()
        extra.write_text(blocks[1])
        with self.assertRaises(ArtifactError):
            self.validate()
        extra.unlink()
        path.rename(extra)
        with self.assertRaises(ArtifactError):
            self.validate()
        extra.rename(path)
        runs[1].rename(runs[1].with_name("trial_608_1"))
        with self.assertRaises(ArtifactError):
            self.validate()

    def test_output_validation_requires_exact_seed_plan_and_settings(self):
        self.outputs()
        receipts = self.validate()
        self.assertEqual([item["seed"] for item in receipts], ["606", "607", "608"])
        path = self.work / "output/606/input/options.txt"
        original = path.read_text()
        for updated in (original.replace("randomSeedIfFixed: 606", "randomSeedIfFixed: 607"),
                        original.replace("savingRate: 0.04", "savingRate: 0.07"),
                        original + "\nrandomSeedIfFixed: 606"):
            path.write_text(updated)
            with self.assertRaises(ArtifactError):
                self.validate()
        path.write_text(original)
        path.unlink()
        with self.assertRaises(ArtifactError):
            self.validate()

    def test_collision_resistant_native_run_names_preserve_seed_and_export_validation(self):
        self.outputs()
        for index,seed in enumerate(self.spec['seeds']):
            identifier=f'20261014120000-{18446744073709551615-index}'
            directory=self.work/'output'/seed
            for name in ('Person.csv','BenefitUnit.csv'):
                path=directory/'csv'/name
                path.write_text(path.read_text().replace(f'run-{seed}',identifier))
            directory.rename(directory.with_name(f'{identifier}_{seed}_{index}'))
        self.assertEqual([item['seed'] for item in self.validate()],self.spec['seeds'])
        exported=result_catalogue(self.lease,self.work)
        self.assertEqual([item['seed'] for item in exported],self.spec['seeds'])
        self.assertTrue(all('20261014120000-' in entry['path']
            for run in exported for entry in run['files']+run['metadata']))

    def test_empty_truncated_missing_year_and_mixed_run_csvs_rejected(self):
        self.outputs()
        path = self.work / "output/606/csv/Person.csv"
        for contents in ("", "run,time,id\n", "run,time,id\nx,2019\n", "run,time,id\nx,2019,1\n",
                         "run,time,id\nx,2019,1\ny,2020,1\n", "run,time,id\nx,NaN,1\n",
                         "run,time,id\nx,not-a-year,1\n"):
            path.write_text(contents)
            with self.subTest(contents=contents), self.assertRaises(ArtifactError):
                self.validate()

    def test_output_symlinks_rejected(self):
        self.outputs()
        path = self.work / "output/606/csv/Person.csv"
        target = self.root / "other.csv"
        path.rename(target)
        path.symlink_to(target)
        with self.assertRaises(ArtifactError):
            self.validate()

    def test_download_catalogue_matches_recorded_outputs_without_prepared_inputs(self):
        self.outputs()
        (self.work/'output/606/csv/debug.csv').write_text('Not an approved export')
        before = self.validate()
        (self.prepared/'receipt.json').unlink()
        result = result_catalogue(self.lease,self.work)
        self.assertEqual([{k:r[k] for k in ('seed','fingerprint')} for r in result],before)
        self.assertEqual([r['seed'] for r in result],['606','607','608'])
        for repetition in result:
            self.assertEqual({f['name'] for f in repetition['files']},{'Person.csv','BenefitUnit.csv'})
            self.assertEqual([f['name'] for f in repetition['metadata']],['input/options.txt'])
            for entry in repetition['files']+repetition['metadata']:
                self.assertEqual(fingerprint(self.work/entry['path']),{k:entry[k] for k in ('bytes','sha256')})
        self.assertTrue(result_name(self.spec['run_sets'][0]))
        saved=result_settings(self.lease)
        self.assertEqual(saved['configuration']['seed_plan']['seeds'],self.spec['seeds'])
        self.assertTrue(OPTIONS_NOT_EXPORTED <= saved['native_configuration']['model_args'].keys())
        (self.work/'output/606/csv/Person.csv').write_text('run,time,id,value\nrun-606,2019,1,9\nrun-606,2020,1,3\n')
        self.assertNotEqual(result_catalogue(self.lease,self.work)[0]['fingerprint'],before[0]['fingerprint'])

    def test_download_catalogue_requires_submitted_seed_sequence(self):
        self.outputs()
        self.spec['seeds']=['606']
        with self.assertRaises(ArtifactError):
            result_catalogue(self.lease,self.work)

    def test_space_admission_counts_native_snapshot_and_preserves_reserve(self):
        gib = 1024**3
        identity = {"model": {"bytes": 64 * 1024**2}, "prepared": {
            "input.mv.db": {"bytes": gib},
            "parameters.xlsx": {"bytes": 1024**2},
            "legacy.xls": {"bytes": 1024**2},
            "EUROMODoutput/donors.txt": {"bytes": gib},
            "InitialPopulations/population.csv": {"bytes": 20 * 1024**2},
            "tax_donor_population_UK.csv": {"bytes": 30 * 1024**2},
        }}
        # All inputs get one private copy; only the DB and two workbooks get
        # another native output copy. Model JAR and a full GiB remain budgeted.
        required = 4 * gib + (64 + 4 + 20 + 30) * 1024**2
        with patch("deploy.multirun.queue_adapter.shutil.disk_usage") as usage:
            usage.return_value.free = required
            require_workspace_space(identity, self.work)
            usage.return_value.free = required - 1
            with self.assertRaisesRegex(ArtifactError, "need .* GiB; available .* GiB"):
                require_workspace_space(identity, self.work)


if __name__ == "__main__":
    unittest.main()
