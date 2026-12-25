<!-- (C) Copyright 2026, by Ross Richardson
Maintainer checklist and working record for adapting an upstream SimPaths release to SimPaths Online.
@author ross richardson
-->

# Adapting a SimPaths release for SimPaths Online

Use this checklist when a country model changes. Start a record per country and
upstream release. Keep the tested baseline available while qualifying the new
model. The [maintainer guide](MAINTAINER_GUIDE.md) covers building and publishing
images. This page covers what to check and change **before** using those steps.

## Working plan for the next UK release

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

**24 December 2026 · planned.** The current SingleRun demonstration uses the
previous UK model. Keep its Java code, workbooks, input rules, prepared data
and Reset restrictions together. In particular, its donor parser still reads
`system_bu_names.xlsx`. The next release is being checked separately.

**25 December 2026 · source and parameter checks.** Verified release
[2026.12.24](https://github.com/simpaths/SimPaths/releases/tag/2026.12.24)
at `e4bf0127bfa0cddb7bd73c3c63e2ee17fa945455`. The partial checkout
includes the Maven project file, main sources and supplied Excel workbooks.
The model compiled with Java 25 and JAS-mine-core 5.2.0. Full integration,
simulation and deployment of this release are pending.

- The training population is now listed as
  `input/InitialPopulations/training/training_population_initial_UK_2021.csv`.
  Compare the training naming rule with uploads before changing validation.
- The active schedule is `input/UKMOD/UKMODpolicySchedule.xlsx`. The training
  copy is in `input/UKMOD/UKMODoutput/training/`. The economic workbook is
  `input/model_parameters/economic_time_series.xlsx`.
- The donor parser reads `tu_bu_uk_HeadID` directly. Searches of main Java
  sources found no references to `system_bu_names` or `scenario_CPI`.
  The desktop setup still calls the two early loaders. Test their removal
  in the web adaptation.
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
- [ ] Confirm the donor parser reads `tu_bu_uk_HeadID` directly. Then remove
  `system_bu_names.xlsx` from this version's startup choices, mandatory files,
  validation, preparation fingerprints and tests. Keep `economic_time_series.xlsx`
  as the only replaceable parameter workbook required for preparation.
- [ ] Confirm that `scenario_CPI.xlsx` has no reader. Remove obsolete entries
  from this release's file lists, descriptions, examples and replacement choices.
  Preserve the source files required by retained versions.
- [ ] Remove the early calls to `loadTimeSeriesFactorMaps()` and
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
| Inflation through the last selected UKMOD system year, inclusive | Recompute the affected donor tax units, matching keys and lookup. Reuse imported records only if verified against independent preparation. |
| Only later inflation, wages, saving returns or borrowing costs | Test reuse of prepared donor data. Install the new workbook and verify that Build reads the new assumptions. |
| Regression coefficients, alignment targets or run options | Verify the next Build reads the new values and honours the model's parameter constraints. |

Use the **maximum policy system year** in the selected schedule. The policy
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
7. **Promote and record.** Review compatibility, backups and rollback before
   activation. Use the [SingleRun instructions](singlerun/README.md) and the
   [MultiRun operator guide](multirun/VM.md) as applicable. Verify a new session
   or preparation uses the intended version. Record the actual commands, fixes,
   test results and any rollback. Update this checklist with lessons learned.

## Record to complete during each upgrade

Copy this table into the release notes for the country and version. Supplement
the [release inventory](release_record.py) with operational details. Include
reproducible commands and evidence locations, omitting credentials and private data.

| Record | Details to capture |
| --- | --- |
| Scope | Country, affected services, operator, date, previous release, target tag and full commit |
| Source and tools | Branches, commits, dependency versions, build commands, environment and deviations |
| Model differences | Input layout, startup, GUI, preparation rules, Restart semantics, outputs and retained compatibility |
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

The isolated branch is for integration testing. The web tests compile
against the web-enabled core. Full upstream testing, the six-year comparison,
macro parameter handling (including inflation), MultiRun migration and
end-to-end service checks remain release work.
