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

## Storage check during image builds

The UK user-data image requires a newly compiled `singlerun.jar` containing
`SimPathsQuotaCheck` and the matching JAS-mine-core `SessionStorage`.
Before importing any data the Dockerfile runs the packaged server's storage
code twice in Docker quota mode. The first call must report verified capacity
when the allowance equals the build filesystem's size. The second must
refuse Build when the allowance differs by one byte. A missing check, file
accounting fallback or acceptance of mismatched capacity stops the build.
These temporary settings apply only to that build step.

Successful user-data images declare `org.jasmine.storage-accounting=quota-v1`
with or without the Visualiser. The label identifies support for Docker quota
accounting. The deployment catalogue selects the mode. Keep the production
host verifier and private quota reader enabled. Test enforcement and cleanup
on the target host before release.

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

## Independent preparation before the first Build

If complete reuse is unavailable, SingleRun checks the image for the
running model JAR and the last successful preparation in this session.
The source can be different for each attempt. The worker always uses a
private copy from one source. Users cannot upload a database or a prepared
donor CSV. Files with identical names are compared by content.

SingleRun checks the image first, then the last session preparation.
It tries the first two cases for each source before checking for a
reusable survey alone.

| Verified inputs after complete defaults were ruled out | Preparation |
| --- | --- |
| Matching donor inputs with a changed survey CSV or year | Import the selected survey and retain donor tables and CSV. |
| Only `economic_time_series.xlsx` changed among preparation inputs, with unique system years | Keep the survey, donor CSV and imported records. Recalculate tax-unit results and matching keys. |
| Matching survey CSV and year, neither previous case eligible | Keep survey tables and regenerate the donor CSV, donor tables and matching keys. |
| No verified source | Import the survey and prepare donors from scratch. |

A private copy must fit the disk and session budgets while keeping a 2 GiB
working reserve. If a generated donor CSV exceeds the worker's 512 MiB limit
for staged inputs, the worker regenerates it during preparation.
The service checks the database copy against its recorded SHA-256 digest
before opening it read-only. It checks the required tables
and requires an empty `PROCESSED` table. Reusing the survey requires the
same year and population CSV digest.

### Recalculating after an economic workbook change

The imported records depend on the selected UKMOD files, normalised
schedule, benefit-unit mapping and model version. Their hashes or schedule
values must match, as must the survey, start year, database and donor CSV.
The worker validates the selected workbook and reloads the policy schedule
and benefit-unit mapping. It calls the model's usual
`Parameters.loadTimeSeriesFactorForTaxDonor()` and
`TaxDonorDataParser.populateDonorTaxUnitTables()` for all scheduled years.
The latter updates existing tax-unit policies using the imported persons.
No workbook cell comparison or independent calculation of inflation is
needed. Build must create fresh donor indices. This route cannot select
the original lookup or a saved simulation population.

The model retrieves policies by system year. Repeated system years can
make that retrieval ambiguous, so these schedules still use a fresh donor
import after an economic edit. Check these dependencies on each new model
release.

### Replacing the starting population

Reusing donors requires the same normalised schedule, including both year
fields, and matching SHA-256 digests for every selected UKMOD file,
`system_bu_names.xlsx` and `economic_time_series.xlsx`. The copied donor
CSV must also match its recorded digest. A different starting year does
not change the policy system years. The worker rejects saved population
records and unexpected additional UK surveys. It replaces the three UK
survey tables using the model's CSV importer, preserving the schema and
constraints added by donor preparation. It updates the default start year
in `PROCESSED` and writes fresh country and year metadata. This path never
selects a saved simulation sample.

A failed verification discards the incomplete copy. A worker failure stops
preparation and leaves the active inputs in place. Every worker path
validates the inputs and resulting database and provisions query access
before compaction and reversible installation. MultiRun preparations do
not retain these SingleRun receipts.

All worker paths and the offline image build use the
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
assignments and member order.

The UK 2026.12.24 check requires the same 17 named CSVs in both finished
runs. It verifies the file list again when reading the saved comparison
results. Two old nine-file results cannot qualify a sample.

| Exports | Coverage required |
| --- | --- |
| Nine scheduled exports for people, benefit units, households and statistics | Each year in `time`, with `run` present. Check the initial population origin in `Person.csv` and require both receipt flags in each of `Person.csv` and `BenefitUnit.csv`. |
| `inheritance_balances.csv` | Each simulation year in `year`. |
| `inheritance_family_links.csv` | One audit row for the starting year. |
| Wealth alignment flows, deaths, transfers, synthetic matches, orphan exits and reassignments | A header even when no event occurred. Each recorded `year` must fall within the simulation. |

[SimPathsSampleCheck](../../src/main/java/simpaths/experiment/SimPathsSampleCheck.java)
compares every heading and value, including all four benefit flags, and
retains row order. It normalises column order and the recorded origin of
initial people (`ProcessedInputData` versus `InputData`).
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
   Run the [paired preparation checks](#paired-preparation-checks).
   Test a failed replacement and verify that the active files are unchanged,
   Build is blocked until a successful retry and the retry uses the intended inputs.
4. In an optional sample candidate, check the processed-dataset message, then
   change the seed, population target and an editable workbook on separate
   Builds. Each change must trigger ordinary sampling. Repeat the comparison
   against a standard image before promotion.
5. Run the existing upload, Visualiser and storage acceptance checks. The
   release simulation comparison runs only during an opt-in image build.

## Paired preparation checks

Use the same immutable candidate, session limits and approved public inputs
for each pair. Use two fresh disposable sessions per case.
In the first, allow normal reuse. In the control, hide the packaged defaults
from that container only, for example by adding the following option to its
local Docker launch.

```text
--tmpfs /opt/simpaths-defaults:ro,nosuid,nodev,noexec,size=1m,mode=0755
```

Check that the control has no receipt or previous session preparation and
imports both the population and donors. Keep the original image intact.
Do not assume that hiding the defaults removes the separate lookup in
`/app`. Regenerate the comparison lookup from each prepared database
independently, in a writable test directory. Check actual lookup selection
at Build separately.

| Case | Expected behaviour with reuse |
| --- | --- |
| Select both supplied sources with unchanged defaults | Install verified defaults without a preparation worker. Build loads the verified donor lookup and samples the population. |
| Remove one complete household from a copy of the survey | Import the survey and retain donor tables and CSV. Check the household and person counts. Repeat with a compatible different survey year when available. |
| Retain two policies including the base price year | Reuse the survey. Check that excluded policies disappear from the active schedule and donor records. |
| Upload all UKMOD files with one changed outcome and the original schedule | Reuse the survey and rebuild donors. Verify that the donor CSV reflects the test edit. |
| Change inflation for a UKMOD system year with known matching-key changes | Keep the donor CSV and imported records. Recalculate tax units and matching keys and verify a fresh lookup at Build. Repeat with the original workbook restored. |

For the current public examples the schedule test keeps 2015 and 2019.
The UKMOD test adds 10 to one positive `ils_dispy` in a disposable copy of
`uk_2026_std.txt`. The inflation test raises the 2026 index by 5%. Recheck
these examples when the model or inputs change.

Compare the selected input contents, normalised schedule and country/year
settings. Compare every logical table, including duplicate rows, matching keys,
schema, constraints and indexes. Verify the donor CSV checksum, donor order,
policy values by system year and each ordered matching list. Preserve the
original databases throughout the audit. A mismatch blocks reuse for that
case until resolved. Record confirmation-to-ready time separately from Build,
peak disk use and memory pressure. These comparisons establish input
equivalence for the tested cases. Test simulation reproducibility separately.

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

## Maintaining the Input Files guide

The user-data image can include the optional UTF-8 file
`input/FILE_DESCRIPTIONS.md` (up to 64 KiB). Write one bullet per line.
Plain bullets appear in **About these input files**. For a row description,
put the exact path relative to `input/` in backticks before the description.

- `reg_wages.xlsx` Coefficients for wage equations.
- `EUROMODoutput/training` Public example UKMOD files and schedule.

Use forward slashes for folders. Descriptions appear as plain text. Missing
entries leave the description blank. This public guide has no effect on
file permissions, model parameters or dataset preparation.
