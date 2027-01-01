<!-- (C) Copyright 2026, by Ross Richardson
Maintainer checklist and working record for adapting an upstream SimPaths release to SimPaths Online.
@author ross richardson
-->

# Adapting a SimPaths release for SimPaths Online

Use this checklist when a country model changes. Start a record per country and
upstream release. Keep the tested baseline available while qualifying the new
model. The [maintainer guide](MAINTAINER_GUIDE.md) covers building and publishing
images. This page covers what to check and change **before** using those steps.

## UK SingleRun deployment record, 26 December 2026

UK SingleRun opened for public launches at 23:50:41 UTC with SimPaths
[2026.12.24](https://github.com/simpaths/SimPaths/releases/tag/2026.12.24),
the 2021 UK survey and the paired Visualiser. MultiRun retained its existing
services and dataset. Keep the 25 December release for rollback.

See [production verification](#production-verification) for the active image,
checks performed and remaining scientific questions. Earlier entries below
record what was known at each step of the upgrade.

## UK upgrade plan and previous release

The UK service activated on 25 December 2026 uses model commit
`8d92fc433416e929352a8efc797dba0b00f0fefb` and web commit
`b1ce5061b6cd9eb511f990d6ac517235ea228c96`. Preserve its image and
rollback directory throughout qualification.

1. Establish a desktop reference with the unmodified 2026.12.24 model,
   its own public data and default settings. Record any upstream failures.
2. Port the web changes in a separate checkout. Compare with that desktop
   reference using the same release, country, inputs and options. Keep
   experimental fixes in separate commits and trials.
3. Qualify the supported features before switching the public service.
   If optional optimisation remains unreliable, verify that unsupported
   settings cannot be selected or submitted through the API. If that is
   impractical, resolve the affected behaviour before promotion.
4. Reproduce each proposed upstream issue on the release. Check the target
   development branch for intervening fixes and contribution requirements.
   Rebase and retest each relevant proposal against the agreed target.
   Keep the release reproduction and the development-branch results distinct.

**24 December 2026 · planned.** The demonstration at this stage used the
previous UK model. Keep its Java code, workbooks, input rules, prepared data
and Reset restrictions together. In particular, its donor parser still reads
`system_bu_names.xlsx`. The next release was checked separately.

**25 December 2026 · source and parameter checks.** Verified release
[2026.12.24](https://github.com/simpaths/SimPaths/releases/tag/2026.12.24)
at `e4bf0127bfa0cddb7bd73c3c63e2ee17fa945455`. The partial checkout
includes the Maven project file, main sources and supplied Excel workbooks.
The model compiled with Java 25 and JAS-mine-core 5.2.0. Integration, simulation and deployment followed this check.

- The training population is now listed as
  `input/InitialPopulations/training/training_population_initial_UK_2021.csv`.
  Compare the training naming rule with uploads before changing validation.
- The active schedule is `input/UKMOD/UKMODpolicySchedule.xlsx`. The training
  copy is in `input/UKMOD/UKMODoutput/training/`. The economic workbook is
  `input/model_parameters/economic_time_series.xlsx`.
- The donor parser reads `tu_bu_uk_HeadID` directly. Searches of main Java
  sources found no references to `system_bu_names` or `scenario_CPI`.
  The desktop setup still calls the two early loaders. See the local
  SingleRun preparation checks below for the web adaptation.
- Review the new unemployment process, public health spending, population
  and regression updates against web controls, output coverage and baselines.

The following actions reflect UK model maintainer guidance received on
24 December. Verify them in the selected release and record the outcomes below.

- [ ] Compare the simplified desktop startup and Restart screens with the
  online startup page, parameter sidebar, Input Files and Reset. Check defaults,
  editable fields, start-year locking, file descriptions and explanatory text.
- [ ] Trace the population CSV, UKMOD outputs and active policy schedule from
  review to preparation and Build. Confirm filenames and folders, including
  the transition from `EUROMODpolicySchedule.xlsx` to `UKMODpolicySchedule.xlsx`.
  Distinguish the active schedule from training examples.
- [x] Confirm the donor parser reads `tu_bu_uk_HeadID` directly. Then remove
  `system_bu_names.xlsx` from this version's startup choices, mandatory files,
  validation, preparation fingerprints and tests. Keep `economic_time_series.xlsx`
  as the only replaceable parameter workbook required for preparation.
- [x] Confirm that `scenario_CPI.xlsx` has no reader. Remove obsolete entries
  from this release's file lists, descriptions, examples and replacement choices.
  Preserve the source files required by retained versions.
- [x] Remove the early calls to `loadTimeSeriesFactorMaps()` and
  `instantiateAlignmentMaps()` from web preparation after confirming that
  `loadTimeSeriesFactorForTaxDonor()` independently loads and rebases inflation.
  Keep the full Build parameter load. Compare independent preparations with
  and without the calls, including invalid and missing inflation inputs.
- [ ] Verify the reuse rules below before changing the economic workbook
  fingerprint. Confirm which parameters Build reloads after Reset, including
  regression coefficients, alignment targets, economic series and run options.
  Preserve per-run input snapshots, results and exports.
- [x] Reproduce the release's rate-loading issues. The first optional
  optimisation load requested inflation for year 60 before the birth-year
  bounds were assigned. Isolated checks exposed empty debt rows and stale
  averages for saving and both borrowing rates. Default parameter loading
  completed with optimisation off.
- [x] Tested a separate diagnostic patch against `e4bf0127`. In five
  parameter loads the three annual rates and three means matched all 30
  reference values. This does not establish full simulation equivalence.
- [ ] Resolve or clearly restrict affected options before exposing them.
  Repeat fresh and repeated Build comparisons, including start-year overrides,
  changes of run years and a complete optimised simulation. See the local
  SimPaths issue drafts 03, 04 and 07 in the contribution review repository.
- [ ] Keep UKMOD changes after Reset locked unless a supported process reloads
  the schedule, donors and all matching indices consistently. A new session
  remains the supported way to change UKMOD scenarios after Build. Ask upstream
  whether support for a refreshed lookup on Restart would be welcome.

### Which UK inputs can be reused?

Assume a compatible, verified package, the same model version and unchanged
inputs except where stated. Reuse here concerns the **imported survey tables**,
not the sampled simulation population. Keep saved simulation population reuse
disabled until independently qualified.

| Change | Expected preparation work to verify |
| --- | --- |
| Starting population or first year | Import the required population. Reuse donor data only if all donor dependencies still match. |
| Policy schedule or UKMOD outputs | Retain the unchanged population tables. Prepare donor data again and invalidate the old lookup. |
| Inflation through the last selected UKMOD system year or 2017, whichever is later | Recompute the affected donor tax units, matching keys and lookup. Reuse imported records only if verified against independent preparation. |
| Only later inflation, wages, saving returns or borrowing costs | Test reuse of prepared donor data. Install the new workbook and verify that Build reads the new assumptions. |
| Regression coefficients, alignment targets or run options | Verify the next Build reads the new values and honours the model's parameter constraints. |

Use the **maximum policy system year** in the selected schedule, with a
minimum cutoff of 2017 for UK 2026.12.24. The policy
start year and simulation end year answer different questions. For a final
system year of 2026, test 2026 and 2027 separately. Repeat with a shorter
schedule. Include the base-price year and any observations needed for
rebasing, interpolation or extrapolation. Fail safely on missing, duplicated,
ambiguous or invalid inputs. If equivalence cannot be proved, use the existing
recalculation path. Test that a failed replacement leaves the active inputs intact.

## Automation to assess during the port

Aim for one repeatable qualification command per country and release.
Record the actual commands and expected results as each step is tested.
Reuse [release_record.py](release_record.py) for artifact identities and
the existing build, packaging and acceptance tools for their respective
checks. The following additions are planned.

| Step | What to automate | What a maintainer decides |
| --- | --- | --- |
| Compare releases | Resolve tags to commits in isolated checkouts. Inventory public paths, dependency versions, workbook sheets and columns, GUI defaults and output headers. Report missing data separately from removed data. | Interpret renamed inputs, changed defaults, units and intended model changes. |
| Check the web port | Check patch applicability and compile against the selected core version. List conflicts and changes to country-specific validation. | Decide whether each adaptation is still needed. |
| Compare results | Run small public examples with fixed settings, compare fresh and repeated Builds and check charts and exports. Store input digests, seeds, versions, timings and machine-readable differences. | Assess scientific significance, expected variation and acceptable tolerances. |
| Assemble evidence | Produce a summary of passed, failed and skipped checks, image identifiers, previous release and rollback instructions. | Decide which options are supported and whether to activate. |

Keep qualification independent of public activation. Start with a read-only
comparison. Prove it detects the UK training population, schedule path and
workbook changes in this release. Keep private data out of reports. Use
per-country settings for filenames, input years, policy coverage and test
cases. Mark incomplete checkouts explicitly so missing evidence cannot pass.

### Compare two releases before editing the adapter

Use [compare_upstream.py](compare_upstream.py) with Python 3.11 or later
and Git. Supply three full commit IDs. The **base** is the upstream tree from
which the deployed web adaptation started. The **deployed** commit is the
model source in the active image. The **release** is the verified upstream
tag's commit in a separate checkout. Use the actual fork point for the port
under review. Do not assume that the current branch tip is the deployed model.

For the first UK comparison, set `SOURCE` to the 2026.12.24 checkout and
`OUT` to a new directory outside both checkouts. Run from the web model repo.

```bash
python3 -I -B deploy/compare_upstream.py \
  --base b223738b9cdf1d814cc3c6f09b04bc4930d3c667 \
  --deployed 8d92fc433416e929352a8efc797dba0b00f0fefb \
  --source "$SOURCE" --release e4bf0127bfa0cddb7bd73c3c63e2ee17fa945455 \
  --out "$OUT"
```

The comparison stays offline and reads Git objects, ignoring local edits.
It writes `README.md` and `comparison.json`. Exit 2 means incomplete local
objects were reported. Missing source files needed to parse the POM or GUI
can stop the comparison earlier. Exit 0 covers the requested inventory or
export only. Review ambiguous renames, effective GUI defaults, workbook
columns, transitive dependencies and behavioural changes separately. A text
merge with zero conflicts still needs a source review and tests.

After reviewing the source and public input list, repeat with a fresh output
path and `--stage` to export `pom.xml`, `src/main` and the release's Excel,
CSV and text inputs into `desktop/`. Add `--fetch-missing` to let curl fetch
missing inputs from the official SimPaths GitHub repository at the specified
commit. The exporter first checks for an identical committed public input in
the deployed model. It verifies Git blob IDs and records SHA-256 hashes and
origins in `staged.json` only after every file has passed. The checkout
inventory can still show missing objects because the export is separate.
Discard an unfinished export. Never build from a partial directory. Review
other input formats and country-specific requirements before using this
procedure for another model.

### Check SingleRun storage on every release

1. Keep the full reference run folder with saved options and CSVs. Check
   the population year, end year, seed, active collectors, output frequency
   and database export setting. Include the default and a smaller run.
2. Follow the web repository's `docs/session-storage.md` and run
   `scripts/check_singlerun_storage.py` against each reference. Include
   additional ledgers, empty event files, input copies, peak working space
   and chart publication. Investigate changes to the CSV schema or size
   before selecting a calibration for the new image. A different country
   needs its own evidence.
3. Check the default preview, both Build routes, the 512 MiB reserve,
   warnings below 1 GiB, recovery and unsupported settings. In an isolated
   quota-backed session sample actual space through preparation, Build,
   simulation, publication, Reset and a second Build with retained outputs.
   Compare additional usage against the prediction for each Build.
   Record versions, peaks, profile limits and cleanup with the release.
4. Cover longer horizons and larger populations separately before widening
   the measured range. Carry the minimum-space guard for unmeasured inputs.

### UK comparison on 25 December 2026

- The release has 53 workbooks, 16 public UKMOD outputs and three CSVs.
  All 16 UKMOD outputs match the deployed files byte for byte at new paths.
  The two standard schedule copies have the same Git blob. Training setup
  copies its schedule over the active one. Use a disposable input tree.
- Six Java files and the POM changed on both sides. Git reported 22 textual
  conflicts across six files. The population parser merged cleanly as text.
  Review the 21 web-only Java sources as well, particularly the schedule
  reader, prepared donor lookup, startup hooks and survey replacement.
- Relative to the web model, 22 GUI fields appear, 39 disappear and four
  have changed declarations. All 13 collector controls lost their annotations.
  CSV export still defaults to true. Test the storage estimator, Visualiser,
  retained options and API validation against the new controls. The model
  constructor reads macro values from the selected year's workbook, so Java
  field initialisers alone cannot establish their effective defaults.
- The default start year resolves before training mode is detected.
  Specify 2021 for the supplied survey. The intended reference uses the
  upstream defaults of 50,000 people, seed 606, end year 2026 and optimisation
  disabled.
- A clean offline build used the same dependencies as the earlier release
  checks. A separate build of the two prototype classes reproduced all 30
  recorded rate values. The local export check verified 263 files including
  all 16 UKMOD inputs. The reference run verified the remaining three CSVs and completed all six
  years, producing 17 CSV exports.

Compile in the disposable desktop directory with Java 25 and the dependencies
from its own Maven project. In a prepared Maven environment run

```bash
mvn -o -q compile dependency:build-classpath -Dmdep.outputFile=target/classpath.txt
java -Xmx4096m -XX:ActiveProcessorCount=2 -Djava.awt.headless=true \
  -Dh2.bindAddress=127.0.0.1 -cp "target/classes:$(cat target/classpath.txt)" \
  simpaths.experiment.SimPathsStart -g false -c UK -s 2021
```

Verify the options file, all six completed years, the final completion
message and the Person, Household and BenefitUnit exports for every year.
Retain the exact settings, logs, dependency versions, donor CSV digest and
export headers and hashes. Compare against this same-release reference
before evaluating the effects of experimental patches.

## Repeatable upgrade procedure

1. **Identify the baseline and target.** Record the installed version and
   rollback artifacts. Resolve the published tag to a full commit in a separate
   checkout. Read its release notes and compare the source, build dependencies,
   country configuration, public input inventory and output schema. Check whether
   existing web patches and proposed upstream fixes have already been incorporated.
2. **Trace the country-specific workflow.** Run the unmodified desktop model
   with public data. Record the input paths, required columns, permitted years,
   policy schedule semantics, base year, preparation dependencies, GUI defaults
   and Restart behaviour. Repeat for each additional country. Confirm the
   national tax-benefit model, currency, price indices and data permissions.
   Do not infer these from the UK checklist.
3. **Adapt the integration.** Port the necessary model changes to a separate
   branch. Keep country-specific filename templates, workbook rules, parameter
   ranges and policy validation in the model adapter. Check SingleRun and
   MultiRun separately, including training inputs, user uploads, the
   [prepared defaults](web-user-data/DEFAULTS.md) and the Visualiser's input
   columns and labels. Record changes to database or receipt formats.
   [Review MultiRun's parameter list](MAINTAINER_GUIDE.md#which-parameters-does-multirun-expose)
   against the previous adapter and the target Java model. For the UK port,
   agree additions, removals and sweep choices with Matteo and David.
   Before building, complete the mandatory [source comparison](#check-the-ported-model-against-the-release).
   Get explicit approval for each change to simulation behaviour.
4. **Build clean artifacts.** Follow the [build guide](MAINTAINER_GUIDE.md).
   Pin model, core, web and Visualiser revisions, toolchains and dependencies.
   Regenerate the JAR, prepared examples, donor lookup and affected images using
   committed public inputs. Record the checksums and review dependency findings.
   Never include private uploads or user outputs in the release.
5. **Compare like with like.** Compare the new online build with a fresh process
   running the same new release, inputs, seed and options. Check survey and
   donor rows, keys, ordered matching lists, tax calculations and selected
   outputs. Treat changes between model versions separately from differences
   introduced by the web adaptation. Record known variability and investigate
   unexplained differences before enabling reuse.
6. **Rehearse the services.** Run the [deployment checks](DEPLOYMENT_CHECKLIST.md)
   and [Visualiser checks](acceptance/VISUALISER_COVERAGE.md). Cover defaults,
   uploads, mixed sources where supported, bad filenames, replacement and retry,
   Reset, two Builds, retained exports, access control, quota, memory and cleanup.
   Exercise an isolated gateway with the production resource limits. For
   MultiRun, [register and qualify a separate release](multirun/RELEASES.md)
   and verify that existing jobs, datasets and retries retain their versions.
   For UK 2026.12.24, complete the [MultiRun output and download checks](UK_2026_12_24_SOURCE_REVIEW.md#uk-multirun-output-and-download-checks)
   with the team responsible for the service.
7. **Promote and record.** Review compatibility, backups and rollback before
   activation. Use the [SingleRun instructions](singlerun/README.md) and the
   [MultiRun operator guide](multirun/VM.md) as applicable. Verify a new session
   or preparation uses the intended version. Record the actual commands, fixes,
   test results and any rollback. Update this checklist with lessons learned.

### Check the ported model against the release

Use this check after resolving conflicts and again on the final combined
commit. The earlier release inventory supports planning. This check also
covers clean merges and later edits inside files that already differ.
See the [UK conflict review and MultiRun handover](UK_2026_12_24_SOURCE_REVIEW.md).

Set `RELEASE` to the full upstream commit selected in step 1. From the
candidate checkout, inspect every difference, including deletions and
new files. Inventory mode reads committed files only and cannot pass a release.

```bash
git diff --no-ext-diff --no-textconv --no-renames "$RELEASE" HEAD -- pom.xml src/main
python3 -I -B deploy/check_model_sources.py --release "$RELEASE" --inventory
```

For each difference record the exact path, upstream Git blob ID, candidate
blob ID and reason in [model_sources.tsv](model_sources.tsv), separated by
tabs. A dash represents an absent file. Update the release line, remove
obsolete entries and have a maintainer review the changes. Never accept a
whole file just because an earlier version needed an adaptation. Look for
transactions that now write, stale defaults, new annotations, changes in
donor ordering and exports that should follow each repetition.

Commit the review and run the following command from a clean source checkout
with both revisions available locally.

```bash
python3 -I -B deploy/check_model_sources.py --release "$RELEASE"
```

Stop on unreviewed changes, stale entries or an incomplete checkout.
The tool never edits the review. New `release_record.py capture` records
require this comparison and include the pinned upstream and candidate
commits. Verification repeats it for version 2 records. Version 1 records
remain useful for historical verification only. The check covers the POM,
Java and resources under `src/main`. Check model inputs, the web core,
packaging, compiled artifact provenance and runtime behaviour separately.

For UK SingleRun, follow [Check the paired UK build](WEB_IMAGES.md#check-the-paired-uk-build).
Run the source review first. Check the core selection and runtime inventory
when changing releases. Test the desktop Save controller with the packaged
SimPaths parameter window and test web updates against the same JAR. Preserve
the receipt, comparison with the previous release and the agreed exclusions.
The MultiRun launcher comparison covers packaging only. Coordinate its
separate acceptance and rollout with the MultiRun maintainer.

## Record to complete during each upgrade

Copy this table into the release notes for the country and version. Supplement
the [release inventory](release_record.py) with operational details. Include
reproducible commands and evidence locations, omitting credentials and private data.

| Record | Details to capture |
| --- | --- |
| Scope | Country, affected services, operator, date, previous release, target tag and full commit |
| Source and tools | Branches, commits, dependency versions, build commands, environment and deviations |
| Model differences | Input layout, startup, GUI, preparation rules, Restart semantics, outputs and retained compatibility |
| MultiRun parameters | Who reviewed the list and when, fields added, removed or deferred, defaults, allowed values, scope, sweep eligibility, dataset restrictions and evidence of the effect in a run |
| Decisions | Patches retained, retired or proposed upstream, approvals and unresolved questions |
| Artifacts | Public input hashes, JAR, lookup, image ID and digest, viewer bundle and MultiRun release ID |
| Evidence | Exact test commands, baseline, comparisons, resource peaks, failed trials, fixes and rerun reports |
| Activation | Backup, previous configuration, rollback steps, activation time, service checks and outcome |

## UK 2026.12.24 integration checkpoint

The desktop reference and the separate rate prototype use release
`e4bf0127bfa0cddb7bd73c3c63e2ee17fa945455`. The web comparison keeps the
released rate calculations. Use seed 606, target 50,000, years 2021–2026
and intertemporal optimisation disabled. Compare the recorded settings,
donor CSV, export headers and all rows, retaining duplicate rows and ignoring
only row order and the operational run identifier. Investigate any differences.

### Where the initial year comes from

1. Establish the survey year before preparing a database. In this release
   there is one bundled file, `training_population_initial_UK_2021.csv`.
   For uploads require the selected year to match `population_initial_UK_YEAR.csv`.
   UKMOD policy dates serve a different purpose.
2. On preparation the worker writes the chosen year to
   `input/DatabaseCountryYear.xlsx`. Desktop SingleRun reads that record.
   The MultiRun launcher reads it as a default before applying explicit settings.
   The extra workbook under `UKMOD/UKMODoutput/training` says 2019 and
   must not select the survey. Test with a stale or absent workbook.
3. Online SingleRun locks the year to the prepared session. Online MultiRun
   records the selection in the dataset receipt and carries the year into
   each run configuration. Uploaded datasets use the same Java review and
   preparation methods. SingleRun may also reuse verified session inputs.
4. Before migrating MultiRun, version the bundled dataset, its approved
   file hashes, directory layout and allowed settings together. Preserve
   2019 receipts and existing jobs. Test the 2021 profile independently,
   including the prepared workbook, receipt and effective simulation year.

### Evidence from the first six-year comparison

The unmodified desktop release and integration checkpoint
`2d51598c1d9bb498d6192c044d0734c2e7e61b79` completed the reference case
with two active processors and donor pool averaging enabled. The web run
used the Java adapter directly. The prepared donor CSV matched byte for byte.
All 17 exports matched in columns and counts. After matching rows as above,
15 agreed throughout. All monetary fields agreed.

The financial comparison passed for this case. Exact reproduction remains
open. The two remaining files differed only in benefit receipt indicators
from 2022 onward. Across 175,445 benefit unit observations, 11,514 UC and
3,421 legacy indicators differed. Across 305,314 person observations,
26,381 UC and 8,151 non-UC indicators differed. These counts overlap.
Retain all four fields in future comparisons and check the impact on
statistics based on receipt. The draft for SimPaths issue #530 describes
the evaluation order experiment. Neither the ordering prototype nor the
separate rate prototype belongs in this checkpoint.

Two separate desktop runs using only the ordered labour loop produced
byte-identical copies of all 17 CSV files, including the indicators. Both
used seed 606 and two processors. They took 2,155.88 and 1,840.67 seconds
including setup, compared with 1,676.90 seconds for the original run.
The separate parallel prototype then matched all 17 ordered CSV hashes
for seed 606 with two active processors and seed 607 with two and four.
These desktop runs used fresh JVMs with employment alignment and
intertemporal optimisation off. Background activity varied, so the timings
are preliminary. Keep the change experimental pending broader testing
and agreement on the intended draw behaviour.

### Local MultiRun checks

SingleRun packaging and the local MultiRun proof share the example file
selection in [uk_training.py](uk_training.py). The 2021 proof writes a
versioned preparation receipt. The existing 2019 proof remains readable.
The two-year 2021 proof compares a separately written native baseline with
generated settings for seeds 606–608. It then varies donor pool averaging
and checks 2022 monthly disposable income for matched benefit units in each
seed. This is a test scenario only. Do not infer a model default from it.
Include the eight year-based wealth and inheritance exports, even when an
event file contains only its header.

The verified release file `config/default.yml` imports successfully. It
specifies 2019–2022 and has an empty `wealth_args` section. Its dates are
example run options. The bundled survey still starts in 2021. Reject
populated wealth sections until settings can be validated, mapped to the
wealth module and verified on export.

Both JARs built offline from the isolated model and web core. The packaged
MultiRun schedule validator accepted 2015, 2021 and 2022 and rejected a
missing 2015 system year. The upload fixture presents the training survey
under its logical name, `population_initial_UK_2021.csv`. The packaged
labour and imputation classes match the integration checkpoint. Neither
diagnostic patch is included. At this stage, hosted MultiRun migration, fresh input preparation
and end-to-end checks for both services were still pending. Review the workbook reuse rules
and full upstream tests separately. Keep the running service on its
qualified version while these checks are open.

### Check the packaged launcher's defaults before running simulations

After building the candidate on Java 25, run this from the model repository
with the comparison tools installed. The test uses the local multirun.jar.
For an out-of-tree build set SIMPATHS_TEST_MULTIRUN_JAR to its full path.

```bash
SIMPATHS_TEST_MULTIRUN_JAR="$PWD/multirun.jar" python3 -B -m unittest -v deploy.multirun.test_native_settings
```

The test compiles a small Java probe against the selected package and starts
three fresh JVMs. The UK 2021 reference YAML intentionally leaves many fields
at their native defaults. Check that the launcher and collector agree with
the explicit settings generated for the first run set. Check both generated
run sets too, including the switch in donor pool averaging and the actual
seed sequence from the launcher. A mismatch can signal a changed upstream
default. Check the intended model behaviour before adjusting either file.

The 26 December local check passed for the UK integration at `2d51598c1`.
It stops before Build. Database selection, effective options after Build,
the simulation outputs and hosted execution need separate checks. Keep the experimental benefit
receipt change outside this comparison.

### MultiRun export ownership, UK 2026.12.24

Check all repetitions after each upgrade. With native `-P root`, repetitions
can use the first run's database while writing to separate seed-specific
output folders. Derive the ledger directory from the current experiment's
`getOutputFolder()`, as for annual exports. Keep the settings for all
repetitions together in the first run's `input/options.txt`.

On 26 December the first local test produced 17, 9 and 9 CSVs for seeds
606, 607 and 608. The eight wealth and inheritance CSVs were all written
to seed 606's directory. The balance file there matched all 1,202 benefit
unit and year pairs from seed 608. Against 606's own 1,203 observations
it was missing 100 pairs and contained 99 others. All eight files were
byte-identical to the corrected seed 608 exports. Two were header-only
in all three runs. A successful exit or a count of files in the first
directory would have missed this error.

The integration changes only the destination for those eight exports.
The local checker now pairs the balances with the benefit units for each
seed, requires both years of all nine annual files and checks recorded
options against the native reference. Use the [comparison command](multirun/README.md#local-preparation-and-native-execution-proof)
with `--repeat-native` to measure independent native variation.

This check used private copies of the prepared public UK database from
the 2021 integration reference, the release workbooks and all 16 policy
systems. It used two active processors, a 3,900 MiB Java heap and embedded
H2 because the test environment cannot open local sockets. The test class
files were checked against the package for byte equality apart from the
`AUTO_SERVER` connection setting. The packaged JAR retains its normal H2
settings. This exercise covers simulation after preparation. Keep the
separate clean preparation and hosted checks in the upgrade plan.

### Native comparison results, 26 December 2026

**Exact agreement failed on four receipt indicators.** The corrected
package completed 12 simulations and produced 204 CSVs. The 17 files for
each seed passed the export checks, including a one-to-one match between
annual benefit units and the inheritance balance records. All four JVMs
started with 985 people in 630 units for target 2,000. The next two
repetitions in each JVM loaded the processed population.

The independent YAML, generated baseline and independent repeat gave
identical saved settings for each seed (64 fields). All 2021 records
agreed. In 2022 all monetary amounts, donor IDs and other fields agreed
after matching rows, excluding the operational run column. The table
counts differing indicator values across seeds 606, 607 and 608. One
observation can contribute to multiple columns.

| Comparison against the first native launch | Unit UC | Unit legacy | Person UC | Person non-UC |
|---|---:|---:|---:|---:|
| Generated baseline | 119 | 64 | 289 | 155 |
| Same native YAML repeated | 115 | 68 | 268 | 160 |

The native repeat demonstrates variation without configuration conversion.
It does not establish the cause of each discrepancy. Retain the strict
check and treat counts of benefit recipients as sensitive to this variation.
The separate experimental draw and rate changes were excluded.

The generated scenario changed only `donorPoolAveraging` from true to
false. No matched 2021 monthly disposable incomes changed. In 2022 the
numbers of changed benefit unit observations were 568 of 568 for seed
606, 565 of 566 for 607 and 566 of 566 for 608. The matching unit IDs
also had the same `statSeed`. This checks that the scenario setting reached
the model. It makes no judgement about which setting to use for research.

The packaged MultiRun JAR SHA-256 was
`6ae439b4c006c1682b6f7bc14c3ee4eba5cc83c734aad8bdc7c55fbf62130f8e`.

### Local SingleRun preparation checks, 26 December 2026

The 2026.12.24 desktop startup offers a start year, population import,
UKMOD Light, import of tax and benefit data, and policy selection.
Online users select a population and UKMOD files independently. They
generate any additional UKMOD outputs externally. Preparation writes
`input/DatabaseCountryYear.xlsx` and `input/UKMOD/UKMODpolicySchedule.xlsx`.
The latter records the filename, policy start year, system year and
description. Keep the supplied training schedule separate.

The desktop model has four general controls, twelve alignment controls
and ten starting macroeconomic values. The web model also exposes the
existing fixed-seed switch. The user-data profile fixes the prepared
population year. It fixes the start-year inflation index when that year
is within the protected interval, including on direct Build requests.
Other starting macro values remain editable. The release defaults to
intertemporal optimisation off. The model field is absent from the web
controls and the Build type check rejects it. After the first Build,
changing the survey, UKMOD inputs or whole economic workbook still
requires a fresh session. Reset leaves these inputs locked.

The UK parser uses `tu_bu_uk_HeadID` directly. Only
`model_parameters/economic_time_series.xlsx` is replaceable at startup.
The UK web preparation paths omit the two early loaders. The tax donor
loader reads its own inflation index. Build retains its full parameter
load. Leave the desktop launcher and older release profiles intact.

For future ports, check the TaxDonor branch of
`Parameters.getTimeSeriesVariable`, the rebasing year in `Parameters`
and the matching reference year in `KeyFunction4` before reusing this
rule. Prepared receipt version 2 records numeric inflation observations
through the latest system year, covering at least 2015 and 2017. Keep
the whole workbook hash as well. Require exact equality of the protected
observations, schedule and selected UKMOD inputs for reuse across
workbook edits. Missing coverage or gaps disable this shortcut. Reject
malformed inflation data and ambiguous headers. Rebuild older packages
when moving to this receipt version. Keep saved population reuse off.

For each new release, compare `SimPathsEconomicWorkbook` with the sheets
and columns read by `Parameters.readEconomicTimeSeriesStartValues` and
`loadTimeSeriesFactorMaps`. Run `SimPathsEconomicWorkbookTest` and check
the [workbook instructions](web-user-data/README.md#parameter-workbooks-and-later-input-changes)
against the supplied example. Exercise both packaged adapters with shifted
and duplicated headings, cached formulas, numeric text, notes, stored
blank rows and omitted years. Verify that a refused upload preserves the
previous candidate and that a changed staged copy cannot reuse prepared
data. Check the worksheet and cell reported to the user in each service.

#### Repeating the comparison

1. Use isolated directories. Prepare a fresh control with the early calls
   and repeat without them. Compare logical rows in every table, the donor
   CSV, the recorded country and year, donor contents and ordered matching
   lists. Ignore only storage order of unique policies within each donor.
2. Multiply the 2026 inflation observation by 1.05. Compare selective
   recalculation with a fresh import using the same edited workbook.
   Check that the prior lookup is invalidated.
3. Starting again from the control, multiply 2027 inflation, 2021 wage
   growth and the three 2022 rates (saving, low and high borrowing) by
   1.05. Test both package and previous-session reuse against independent
   preparation. Check the installed workbook bytes and read back the
   effective model values. Compare each rate by name.
4. Run the prepared-defaults and startup tests for shorter schedules,
   different policy start and system years, missing coverage, invalid
   workbooks, rollback and direct parameter overrides.

The local comparison used embedded H2 with automatic server mode off,
compiled development classes and a reduced public sample. It used the
first 200 households of an earlier public UK 2021 survey (464 people)
and the first 200 households in each of the 16 release UKMOD files.
The available December survey copy contained only a header.

Keep the packaged JAR as the source of persistence metadata in both arms.
Putting the entire Maven classes directory before it changed entity discovery
in one repeat. The two empty JAS-mine experiment tables were absent. Using
the JAR with only the changed classes on the test classpath restored all
26 tables. Require the same table inventory in both arms.

| Trial | Observed result |
| --- | --- |
| Omit the early calls | All 26 tables (20,054 rows), donor CSV, country and year agreed. The lookup contained 226 donors, 3,616 policy records and 4,952 matching lists. Policy storage order varied. The ordered matching lists agreed. |
| Change 2026 inflation | Eight matching-key rows changed in DONORTAXUNITPOLICY. The recalculation and fresh import agreed, including the 4,950 matching lists. |
| Change later inflation and other series | Both reuse paths agreed with fresh preparation. The model read the changed wage, inflation and three annual rates. |

These checks cover preparation and selected value loading. They do not
resolve the separate questions about rate averages or optimised simulations.
The focused checks passed 105 Java tests, 79 MultiRun tests, four image
packaging tests, nine web rendering and startup tests and 51 JavaScript
tests. Chromium exited before opening the fixture in the restricted local
environment. The later browser checks are recorded below.

### Packaged SingleRun and desktop Restart, 26 December 2026

The full public UK 2021 survey was retrieved and verified against the
desktop reference and upstream Git. A local image with all 16 policies
passed a Chromium trial for 2021–22, target 5,000, seed 607. It covered
startup, Leave, the locked population year, Build, Start, a live Plotly
chart, the Visualiser, Reset, reopening tabs and XLSX and PNG downloads.

For the six-year test, run **two simulations in each interface**. Use the
same inputs for both Builds, UK 2021–26, target 50,000, seed 606, employment
alignment and intertemporal optimisation off. Run the unmodified desktop
engine headlessly in one JVM with Restart. Exercise the packaged SingleRun
API in one session with Reset. Keep the original ID counters and benefit
draws. Compare first Build with first Build and second with second. Keep a
separate comparison between Builds within each interface.

The donor CSV matched. The historical comparison used `false` for the
port-only `printSBAMMatchingMatrix` option, which the desktop omits.
The port now defaults to `true` to preserve desktop SBAM printing.
For new comparisons, check that option separately against the launch profile.
Hosted MultiRun explicitly sets it to `false`. Both historical pairs agreed
on the remaining saved options, column names, row counts and all compared
values outside the four receipt flags.
All 17 CSVs were checked, including the eight supplementary exports. Check
run numbers separately where present and ignore row order while preserving
duplicates. Match receipt flags by year and ID. Every key matched in each
corresponding pair. The counts below are differing observations per field
and can overlap.

| Desktop vs SingleRun | Person-years | UC flag | Non-UC flag | Benefit-unit-years | UC flag | Legacy flag |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First Build | 305,314 | 26,031 | 8,168 | 175,445 | 11,437 | 3,430 |
| Second Build | 305,330 | 25,805 | 7,714 | 175,493 | 11,327 | 3,261 |

**Restart changed results in both interfaces.** Fifteen exports differed
between Builds. The generated IDs shifted, so a direct year and ID join
between Builds found no matches. For diagnosis, match unique statistical
seeds within year and check for missing and ambiguous keys. Both interfaces
showed the same shift of 57,185 for all 49,610 matched people in 2021.
Of 422 synthetic inheritance shares, 421 changed recipient and all kept
the same amount. Non-pension wealth changed for 777 people, all among
the affected recipients. In 2022, monthly disposable income changed for
769 of 28,313 matched benefit units. For research comparisons, repeat the
baseline and record run order. Use the first Build of a fresh session for
each scenario to avoid this Restart effect. Receipt flags still need review.

Both web runs returned 16 live chart series and passed all 215 Visualiser
checks for each year from 2022 through 2026. The second Reset retained both
publications and 34 CSV files. The disposable container was removed.

### UK startup selection and preparation, 26 December 2026

Check selection separately from preparation. The candidate JAR accepted
all 16 full-sized public UKMOD files through the Java startup session.
For each population source (bundled or uploaded), check bundled, uploaded
and mixed policies. All six selections resolved each file to the requested
source. The test changed a 2026 upload with the same filename as a bundled
file. It also reviewed a new filename with a 2028 policy start and a 2026
system year. Discarding candidates restored the default selection and
preserved the hashes of the active files.

The direct preparation trial used the full survey of 34,329 people in
15,657 households. To shorten the initial comparisons, it used the first
200 households of each UKMOD file, giving 226 donor tax units. The
test classpath used embedded H2 connections in three classes to avoid
starting network listeners. Keep this evidence separate from the full
packaged service tests.

| Change in a disposable copy | Observed result |
| --- | --- |
| Remove one two-person household | Only the three survey tables changed. The donor CSV and all 4,952 matching lists agreed with the control. |
| Increase one 2026 UKMOD disposable income by 10 | The mixed selection and uploading all 16 files gave identical results across 26 tables, the donor CSV and the lookup. |
| Make both edits | The survey tables matched the population-only case. The donor data and lookup matched the UKMOD-only case. |
| Select the 2015 system and apply the 2026 system from 2023 | The installed schedule retained both years as specified. Donor policy rows fell from 3,616 to 452. |
| Increase 2026 inflation by 5% | The donor tax unit policy table and lookup changed. The raw donor CSV and survey tables stayed the same. |
| Increase 2027 inflation, 2021 wages and all three 2022 rates by 5% | Verified defaults were reused. The replacement workbook was installed, and the model read the revised values. |

Two independent fresh imports confirmed the selective results for the
edited schedule and for the 2026 inflation change. Each matched all 26
table digests, the CSV and the regenerated lookup, including all 623 and
4,950 ordered matching lists respectively.

Check failures at each stage. The tests rejected wrong file categories,
a mismatched survey year, missing policies, duplicate start years, an empty
schedule and an expired confirmation. An invalid replacement left the previous
candidate intact. A negative inflation index prevented preparation and
blocked Build. After discarding the failed candidate the defaults installed
successfully. A separate file conflict forced installation to fail after
both a replacement and an addition. Rollback restored the original file
and removed the addition.

### Full UK startup trials through the packaged Java API, 26 December 2026

All 11 laptop cases passed using 34,329 people and the complete set of 16
public UKMOD files. The default lookup covered 22,260 donor tax units and
39,438 matching lists. The launcher ran each case in its own networkless
container. For each independent import it mounted an empty temporary
directory over the prepared defaults. The application JAR was unchanged.

Compare the installed survey, selected UKMOD files and economic workbook
against their intended source bytes. Read back the country, year and
policy schedule. Check the preparation worker mode and independently
compare the columns, row counts and row digests of all 26 public tables,
the donor CSV and the regenerated lookup. Preserve donor order and the
order of each matching list. Normalise only the order of policy records
within a donor after checking unique system years.

| Selective case | Selective (s) | Fresh (s) | Result of comparing both preparations |
| --- | ---: | ---: | --- |
| Edited schedule | 113.7 | 224.4 | Agreed on 44,520 donor policy rows and 4,942 matching lists. |
| Uploaded population | 280.8 | 607.7 | Agreed on 34,327 people, 19,320 benefit units and 15,656 households. Only the three survey tables changed from the control. |
| Mixed UKMOD | 466.1 | 576.0 | One edited upload and 15 bundled files agreed with an independent import of all 16 uploads, including the edited file. |
| 2026 inflation | 352.2 | 546.1 | Only DONORTAXUNITPOLICY and the lookup changed. Both paths produced the same 39,431 matching lists. |

All four pairs agreed on every compared table, donor CSV and lookup.
The combined upload reproduced the population-only survey tables and the
mixed-policy donor results. Changing 2027 inflation, 2021 wage growth and
the three 2022 rates preserved the default database and lookup. The
model read all five revised values. The invalid-input case confirmed
that a failed preparation preserved the active data. Discarding the
candidates and preparing defaults again returned the session to ready.
A separate mid-install failure tested rollback using disposable files.

Times include startup and verification. Each case ran once. The laptop
used two CPUs and a 9 GiB memory limit including a RAM-backed workspace
with a 10 GiB size ceiling. Peak charge was 8,496 MiB for the fresh import
of 16 uploads. No container reported a memory limit event or out-of-memory
kill. All 11 containers were removed. Measure resource use again with the
server's disk-backed quota and actual memory limit.

These tests start at the Java API. Repeat through the browser and gateway
with a clean distribution image, including the researcher guidance, before
promotion. Check dependencies on the final image and retain the desktop
Restart and receipt-flag caveats.

Local image ID `sha256:e0ee0da8568668f58630aff0883843b225eda980ee47aeedd0a9bd29f3cab070`

Trial report SHA-256 `ac14ec54e2d0b3c70a010517c7786f46089a546eea120cd040d3353ba70d4be5`


### Clean image preflight for UK 2026.12.24

Keep the original laptop trial guide with its input hashes. The distribution
guide now explains why repeated Builds can differ and how to compare fresh
sessions. The packager verified 171 files against the trial manifest with
only this guide changed. No simulation code was changed for this step.

The release build starts from the pinned Temurin base. Install the verified
25.0.5.1+2 JRE before invoking Java, use Node 22.24.0 and prepare the public
database afresh. A compressed copy of the input directory and temporary
storage in memory reduce the space needed on the build machine. Verify
every input after unpacking. The image must include the worker and the
matching dashboard must be staged separately.

The offline check accounted for all 36,537 Java class files. The upstream
model and JAS-mine-core both provide `ParameterFrame` and
`ParameterInspector`. The final JAR uses both SimPaths versions. Check the
two project archives and verify the classes chosen by the packaging step
when the next release arrives. A new overlap or changed dependency needs
review.

The 102 external Maven archives matched the earlier qualification by
SHA-256. The 23 emitted Visualiser dependencies, compiler lock, browser
assets and Python versions also matched. This establishes the inventory.
Run a fresh advisory scan with the finished image's Ubuntu package list,
then repeat the browser and private gateway tests on that exact build.
Record its image ID, config digest, layers and viewer manifest before
preparing a switch. Keep the deployed image and rollback files separately.

### UK SingleRun laptop acceptance, 26 December 2026

The clean UK 2026.12.24 image passed local checks. BuildKit completed
the export and unpacking but ran out of disk space while writing its
metadata file. The recovery record ties the build log, Dockerfile, build
context and 171-file manifest to the inspected image. The original
BuildKit metadata remains unavailable. Preserve the recovery record
alongside the test report.

| Item | Verified value |
| --- | --- |
| Local image | `simpaths-interactive:uk-2021-release-366ad022a43a` |
| Manifest list SHA-256 | `e22b7eeadd057182a56ab4d0e205109ab50e3df5079d5f627e82ec166a2c76cd` |
| Image config SHA-256 | `4729cf84da6a158a64c00c25e4a51ef7cca17fd4f526cae82cb673b4f0e4ed42` |
| Runtime configuration and 21 ordered layers, SHA-256 | `47860b4fe2f659a790cfc5333db4ddac4a40a89d6f15f5be2208e4992e8d28ca` |
| Visualiser SHA256SUMS digest | `27975e080be2fd4829796eb2d961169254fdf79606136b269896bbaed3d8231e` |
| Laptop passed.json SHA-256 | `72cc89c0f966e1e9495434cd63912c22f7814f5fc4c6d85e966d3eaa3f2a1926` |

The 26 December Trivy database (19:10 UTC) produced the same findings
as the previous rollout. Ubuntu had 129 medium and seven low findings
with no listed fixes. The other five inventories had no matches. Refresh
the scan before promotion if the inputs or advisory data change.

Chromium exercised a UK 2021–22 run with a target of 5,000 and seed 607.
Checks covered the locked start year, prepared lookup, Plotly rendering,
215 Visualiser views, retained results, XLSX and PNG downloads, Reset,
tab reopening, final close and Leave. The earlier 11 preparation cases
were verified from saved evidence. The full desktop Restart comparison
above used the earlier trial image.

Before a hosted trial, check the current SingleRun service directories,
active catalogue, image and web assets against the previous deployment.
Recheck MultiRun activity, reservations, storage and backup timing at
launch. Verify the imported config digest, ordered layers and matching
dashboard before starting a private session. Exercise the hosted limits
of two CPUs, a 4 GiB heap, a 5 GiB container and a 10 GiB disk quota.
The laptop trial used an in-memory workspace. Record private test and
cleanup results separately before considering a production switch.

### Private UK SingleRun VPS acceptance, 26 December 2026

Trial `ee5e56145e12448acab013d7` started at 22:47 UTC. The VPS verified the
21-layer image recorded above by its configuration digest and ordered
layer fingerprint. The private gateway served 444 verified static responses
at concurrency levels of six and twelve. All four browser cases passed
under the hosted limits. No public session was launched.

| Case | Observed result |
| --- | --- |
| Mixed UKMOD review and Leave | Confirmed both same-name sources, cleared and restored the schedule, discarded the upload and released the slot. The sample stopped at review. |
| Bundled 2021 population | First storage estimate after 17.0 seconds. Build took 177.9 seconds. Checked the Visualiser, Reset, retained results, tab reopening and final closure. |
| Uploaded 2021 population | Omitted one household from the public training survey. Fresh import and first estimate took 434.3 seconds. Builds took 138.7 and 116.0 seconds. Verified both publications, changed the baseline and downloaded XLSX and PNG files. |
| Idle expiry | Verified automatic removal with one inactive tab and a shortened idle timeout. |

All three simulations used a target of 5,000 people for 2021–22. Each
Build retained the read-only 2021 start year and inflation index of 111.6.
The largest reported quota reading was 2,792.2 MiB of 10 GiB. These
readings are samples. The longer desktop comparison remains separate.

Each session released its container and network. The final check confirmed
removal of the temporary PostgreSQL database, browser, code, credentials
and sockets. The candidate remains in Docker. The production service
continued using its 25 December release.

| Evidence | SHA-256 |
| --- | --- |
| Private trial report | `857dc9da01dde99589a702075414be94ed389f0797dcd779a7b3b9c3c93d6889` |
| Tested file manifest | `6ca32958bbabd4b97437fbfee55a9778a20049584b008dbb6db597c2b2a26a15` |
| Reconstructed 472-member application archive | `99d174429cd72550888a84d9b46c73b7bcf0a96cff6e9cf9ef50b7bb656bb007` |

For this upgrade the web base remained `b1ce5061b6cd9eb511f990d6ac517235ea228c96`.
The tested package replaced `jasmine_web/parameters.py`,
`static/jasmine_model_startup.js` and `jasmine_web/single_results.py`,
and paired the dashboard with Visualiser revision
`3de0493b363b0977310c348c9be312ed309e688a`. Use the archive receipt's
individual hashes to identify the complete build. The base revision
alone does not describe it.

For subsequent upgrades, resolve the active catalogue from the installed
SingleRun executor settings and verify both service overrides. Keep
the active release and its private environment files available for
rollback. Stage a separate directory and compare every catalogue field.
Only the UK model image ID changes in this upgrade. Rehearse activation
and rollback separately after checking the staging receipt.

### Rehearsing a second SingleRun deployment

On 26 December 2026 at 23:30 UTC, staging verified all 472 archive
members under `/opt/simpaths-online/singlerun-4729cf84da6a` and recorded
11 original files for rollback. The staging receipt was
`ce485725c728ed39f0328406bbd1da012cb9058b8136cdd6e0db964de1b6d3ff`.
The active release remained `singlerun-3d4b7ae9174f`.

1. Verify the receipt, archive, catalogue, rollback copies and service
   identities before and after rehearsal. Investigate any drift.
2. In disposable copies of the executor and frontend unit directories,
   replace each previous release drop-in with the proposed one. Preserve
   unrelated overrides. Leaving both release drop-ins in place can cause
   systemd to load both environment files.
3. Simulate interruption after one replacement and completion of both.
   In each case remove the new drop-ins from the copies, restore the
   previous ones from backup and compare the resulting definitions
   byte for byte with the originals. Check both sets with
   `systemd-analyze verify`.
4. Test launch restrictions and operator access using an isolated nginx
   instance and a dummy upstream. Check the live HTTPS endpoints and
   active assets without starting a model. Record the outcome separately
   from activation and repeat host readiness checks before switching.

The operator confirmed the VPS rehearsal passed at 23:36 UTC on
26 December 2026. Both services still used the previous release.
For activation, run the switch and browser checks in a detached service
on the host. Give the operator a way to reconnect to the same report.
Check the image ID of the running model container, the release-specific
startup defaults and the release of the shared reservation before reopening
launches. If restoring the previous release, verify the running container
against the previous image ID. Keep both releases and the recovery records
until the outcome has been confirmed.


### Production verification

Activation `c6b5d19a05758b93ac56a72d` ran from 23:44:26 to 23:50:41
UTC on 26 December 2026. Both SingleRun services ran from
`/opt/simpaths-online/singlerun-4729cf84da6a/web`. The model container
matched image configuration
`sha256:4729cf84da6a158a64c00c25e4a51ef7cca17fd4f526cae82cb673b4f0e4ed42`.
The dashboard, three replaced web files and Python packages are identified
by the 472-member archive recorded above.

The operator's Chromium session used the public HTTPS route while new
public launches were paused. It verified all 16 policies, the read-only
2021 start year, an inflation index of 111.6 and the 10 GiB quota. The
first storage estimate arrived after 23.8 seconds. Build took 161 seconds
for 5,000 people through 2022 with seed 607. The Visualiser displayed the
results, Reset retained them, and either tab could reopen the other.
Closing the final tab released the session, container, network and shared
reservation. The launch route reopened and both HTTPS services passed
their health checks. MultiRun and nginx retained their service identities.

The public check covered one short simulation. The six-year comparison
and the 215-view audit are separate tests described above. The web release
preserves the upstream Restart behaviour. For independent repetitions use
fresh sessions. Differences in the four benefit-receipt flags and the
effects of identifiers on inheritance remain upstream review items.

The activation report SHA-256 is
`82e69ee0c13d6e1cd0f8f2c04af888be1da6adc0e796e3326644d6fec03392d8`.
Keep the previous image, previous release directory and the new release's
private rollback directory. The public service can now have active users.
Any subsequent rollback requires a fresh activity check and a planned
maintenance window.
