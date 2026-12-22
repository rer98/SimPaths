<!-- (C) Copyright 2026, by Ross Richardson
Preparing and verifying the public UK SingleRun example for a release.
@author ross richardson
-->

# UK SingleRun defaults

Use a clean release checkout with approved public training data and workbooks.
Build the matching SingleRun JAR first. Follow [Web images](../WEB_IMAGES.md)
to generate a new user-data context. The packager excludes working databases,
uploads, saved populations and previously generated lookups. Use a unique
candidate tag and leave published aliases unchanged during acceptance.

## Standard image

The user-data Dockerfile runs `SimPathsDefaultPackage` in an empty temporary
directory. It gets the start year and schedule from the public training
workbooks, then uses the interactive preparation worker in user-data mode.
The worker has a 4 GiB heap limit and the parent a 3 GiB limit. Budget space
for Docker layers, a staged copy of the public sources, the database and
compaction working files. The image build fails if preparation, query grants,
database validation, compaction or lookup generation fails.

Only the compacted database, generated metadata and donor CSV, plus a receipt,
are retained under `/opt/simpaths-defaults`. The lookup is a read-only file in
`/app`. The database contains no processed sample. A normal image omits the
separate sample file altogether.

On **Continue**, both **Starting population** and **UKMOD output files**
must use the supplied training files for complete database reuse. The year,
normalised schedule, model JAR and selected file inventory must match the receipt. The
service compares SHA-256 digests of the selected population, UKMOD files,
`system_bu_names.xlsx` and `economic_time_series.xlsx` after applying the
workbook choices. Selecting active workbooks is compatible with reuse.
Unselected uploads do not influence this check.

## Reusing just the starting population

When the complete database is ineligible, the service checks the last
successful preparation in this session, then the image for the same model
JAR and year. The selected population CSV must match the recorded SHA-256
digest byte for byte. This applies to uploaded CSVs too. Reuse requires space
for a private database copy within the disk and session budgets, keeping the
2 GiB working reserve. The service checks the copied database digest, opens
it read-only, checks the required tables and requires an empty `PROCESSED`
table. An invalid or missing copy, a different year or a different population
leads to ordinary import if no other source qualifies.

The worker skips only the population importer. It validates the inputs,
loads the selected workbooks and generates a new donor CSV. It recreates
the donor tables and matching keys for the confirmed schedule, including
when only inflation changes. Build constructs a new donor lookup and samples
the population normally. The worker never substitutes a previous donor result
when preparation fails. Installation still requires successful validation,
query grants and compaction. Only the current session and the read-only image
can supply a database. A user cannot upload one.

Both worker paths and the offline image build use the
[verified input compactor](../multirun/INPUT_COMPACTION.md). For an
uncompacted database of size D it checks for D + 512 MiB of additional free
space. During interactive preparation this comes from the same 10 GiB
SingleRun session allowance as uploads, staging and outputs. A Docker build
uses the builder's filesystem, which can also hold the build context and
image layers. Reusing verified defaults skips compaction.

Changes to other parameter workbooks retain the prepared tables. Changed
workbooks must still pass the workbook limits. Their full digests remain in
the receipt for the separate saved sample check. Review the two workbook
dependencies against the model when upgrading SimPaths. The service checks
the copied outputs and database tables before the usual reversible installation.
The image files are never edited. Storage errors still stop preparation. At Build,
the lookup must also match the donor tables, base price year and schedule.
A missing or incompatible lookup is rebuilt in memory from the selected database.

## Optional saved sample

Leave `USE_PREPARED_SIMULATION_POPULATION=false` until upstream reproducibility
work has been reviewed. No member-order correction is applied by the service.
Changing the runtime variable alone cannot activate a sample in a standard image.

After integrating an upstream correction, use a separate candidate to run the
additional checks. From the directory containing the generated context, supply
its path as `user_data_context` and use a new local tag.

```bash
docker build --build-arg USE_PREPARED_SIMULATION_POPULATION=true \
    -t simpaths-interactive:uk-user-data-sample-candidate "$user_data_context"
```

This build launches three independent JVMs. The first runs an ordinary
simulation to End. The second builds and saves the default sample. The third
loads a copy and runs to End. The comparison requires identical model settings,
initial household and benefit-unit membership, person and source IDs, seed
assignments and member order. It checks all nine annual CSV files including
benefit-receipt flags. It normalises column order and the recorded origin
of initial people (`ProcessedInputData` versus `InputData`). It retains row order.
An incomplete simulation, changed inventory or mismatch stops the build.
Investigate differences before enabling reuse. In particular, the benefit
flags in [SimPaths issue #530](https://github.com/simpaths/SimPaths/issues/530)
can still prevent verification after member order is corrected. Keep those
flags in the comparison. If the upstream release changes
its exports, review the comparison explicitly.

Only a successful comparison allows the image to include a sample digest,
settings and separate `sample.mv.db`. On each Build the application rechecks
the effective model parameters, including seed, size, weights, target settings,
start and end years, and the active parameter workbooks. Other configurations
sample normally. Restoring the exact defaults permits reuse again. The sample
has a private session copy and cannot be overwritten by ordinary Builds.
Setting the runtime variable to `false` in the candidate disables reuse.

## Acceptance before promotion

1. Confirm the public inputs, JAR and receipt belong to the candidate. Verify
   the image runs as UID 10001 and the packaged files are read-only.
2. Review unchanged defaults and confirm that installation reports verified UK
   defaults. Check the console for the prepared UKMOD lookup. In the standard
   image, confirm ordinary sampling, including after Reset.
3. Change regression and alignment inputs through **Input Files**, reopen
   startup and retain active workbooks with the same public inputs. Confirm
   the verified database is installed and Build uses the edits. In separate
   sessions test a changed preparation workbook, changed schedule and uploaded
   dataset. Check both combinations of one upload and one supplied source,
   including matching filenames in both locations. Confirm the isolated
   worker runs for each of those cases.
   For the same population file and year, look for **Reusing verified starting
   population tables** and fresh donor preparation. Compare all logical tables,
   matching keys, schema and donor CSV with an independent full preparation.
   For a changed CSV, check for **Importing the starting population**. Test
   a failed replacement and verify that the active database is unchanged.
4. In an optional sample candidate, check the processed-dataset message, then
   change the seed, population target and an editable workbook on separate
   Builds. Each change must trigger ordinary sampling. Repeat the comparison
   against a standard image before promotion.
5. Run the existing upload, Visualiser and storage acceptance checks. The
   release simulation comparison runs only during an opt-in image build.

## Local workbook checks on 22 December 2026

Before narrowing the startup upload control, we exercised the existing startup
JavaScript in jsdom with the Java provider's form definition. We used the
review selections for an isolated preparation and Build check with 502 public
2019 population records and reduced extracts for all 16 UKMOD years. The
local test used embedded H2 because the sandbox prevents opening a listener.

Replacing `reg_wages.xlsx` and `alignment_targets_employment.xlsx`, individually
and together, installed byte-identical copies of the prepared database, donor
CSV and country/year metadata. No preparation worker ran for these changes.
With both replacements, a Build at seed 607 loaded the prepared donor lookup.
Adding 0.01 to the W1mb wage coefficient for `labWageHrlyLogL1` and the 2019
Single_male employment target increased each corresponding model value by
0.01 relative to the control Build, within floating-point precision.

With the simplified form, retaining the same edits as active workbooks gave
the same Build values. Changing the file contents of `economic_time_series.xlsx`
triggered the isolated preparation worker. This check used a metadata edit,
so it also confirms the check covers the entire workbook. These local checks
leave the packaged image and native browser acceptance checks outstanding.
