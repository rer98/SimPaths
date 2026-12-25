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
