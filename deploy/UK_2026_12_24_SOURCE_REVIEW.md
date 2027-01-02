<!-- (C) Copyright 2026, by Ross Richardson
Review of the UK 24 December 2026 SimPaths port and the MultiRun handover.
@author ross richardson
-->

# UK SimPaths source review, 30 December 2026

The port kept an old rollback in a method that now deletes incompatible
saved populations. The corrected model at `a28e5f5853708be18b8eee9b04ba568a9f27bbe8`
commits a successful lookup as upstream does. An exception still rolls back
an active transaction and the entity manager closes in either case.
This is a local integration result. Deployment requires separate qualification.

## What was compared

| Role | Git commit |
| --- | --- |
| Original upstream base | `b223738b9cdf1d814cc3c6f09b04bc4930d3c667` |
| Web input to the port | `8d92fc433416e929352a8efc797dba0b00f0fefb` |
| UK upstream release | `e4bf0127bfa0cddb7bd73c3c63e2ee17fa945455` |
| First integration checkpoint | `2d51598c1` |
| Before the transaction correction | `ac4392131` |

Recreate each conflict by extracting the same path from the release, base
and web input into three temporary files. Run `git merge-file -p --diff3`
on those files in that order. The numbers below count conflicts within
each file from the top. Check the final diff too, since edits continued
after the initial resolution.

| File and conflicts | Review of the final source |
| --- | --- |
| pom.xml 1–2 | Retained web dependency management and the Mockito test agent. The build targets the web core and updates Log4j. Check these dependencies with each release. |
| SimPathsStart 1–2 | Kept upstream desktop training input selection and policy schedule generation. Converter registration moved to a helper with the same default. Web launch attaches a profile and applies input constraints. |
| DonorTaxImputation 1 | The ordering comment came from upstream. The complete file matches upstream. |
| Parameters 1–2 | The default UKMOD path and sheet selection match the release. A separate helper reads an explicitly selected candidate workbook. |
| SimPathsModel 1–7 | The later GUI correction restored all 26 upstream annotations and corresponding fields. The collector matches upstream and has no GUI annotations. The initial port suppressed SBAM output. The 30 December revision restores printing by default when SBAM runs. Hosted MultiRun still overrides the switch to false. |
| SimPathsModel 8–9 | Hooks select prepared data for web builds. The diagnostic switch controls printing of adjusted partnership frequencies. The matching code below it is unchanged. |
| SimPathsModel 10–11 | The user-data path reads a verified private sample when supplied and avoids saving over it. Native MultiRun still uses the upstream persistence flag. The later upstream save location is retained. |
| SimPathsModel 12–13 | Kept upstream donor reconstruction for ordinary MultiRun and upstream removal of the old lifetime-income helper. SingleRun keeps its separate prepared lookup and fallback. |
| SimPathsModel 14 | The old success rollback undid the deletion introduced upstream. Restored the commit. The separate starting-household query only reads and initialises collections, with no deletion to persist. |
| TaxDonorDataParser 1–5 | Kept the UK head column and policy selection. The web code validates headers and row widths, quotes imported identifiers and CSV fields, and closes resources. Invalid inputs can fail earlier than on desktop. |

The [per-file review](model_sources.tsv) covers the whole of `src/main` and
`pom.xml`. Seven existing Java files and the POM differ, 19 Java files were
added and no upstream files in scope were removed. Resources match. Three
modified files outside the conflict list deserve particular attention.
`DataParser` supports replacement of a single survey in a disposable,
unprocessed database and reports parser success. `KeyFunction4` exposes the
same income reference year, 2017, for the inflation reuse check.
`SimPathsObserver` also has a web-only chart registration path.

## Differences to carry forward

- Check each active UKMOD filename, policy start year and system year for
  uniqueness. Keep blank start years omitted. A file generated for the base
  price year (2015) may start later. Keep the interim checks for names that
  the 24 December reader would truncate until the deployed reader is fixed.
  The isolated worker compares the reviewed names and years with the model
  reader before preparing or reusing tables. Rebuild and verify the packaged
  example with the same JAR before qualifying **Use defaults**.

- Check UKMOD person order at online review and again on the staged files
  before reusing inputs. The earliest active policy supplies the reference
  IDs. Where a later file omits `idperson`, check the row count and retain
  the model requirement that each row represents the same person. A count
  alone cannot confirm identity. Test a row swap and an outputs-only file
  in each packaged service. Include `SimPathsPolicyOrder` in the full build.

- Retain the upstream append to the first run’s `input/options.txt` for
  repetitions sharing the input database. Check seed order against the
  native folder suffixes. Each run must keep its own eight wealth and
  inheritance CSVs and `inheritance_method.txt` with its annual CSVs.
  The web core preserves the experiment folder. For the 24 December
  release with core 5.2.0 use the actual CSV destination, as OutputReadme does.
- The web donor loader builds matching groups independently. Previous tests
  on the bundled UK data compared 22,260 donors and 6,000 serial imputations.
  Repeat those tests when matching rules change. The desktop method can
  leave a partial lookup after failure. Keep failure and retry tests before
  considering a shared implementation.
- On 1 January the UK upgrade removed the fixed and configurable training
  launchers and their model hooks. Check that the user-data entry point
  still handles **Use defaults**, uploads and mixed inputs. Keep the public
  survey, policy files, converter registration and prepared donor lookup.
  The upstream desktop training workflow remains independent.
- Before switching MultiRun, follow the 1 January handover in
  `solveit_SimPathsWeb/MULTIRUN_PLAN.md`. The 2019 prepared-image importer
  depends on its historical model JAR. The current batch input adapter uses
  `SimPathsUserDataStartup`. Rebuild the public example from reviewed sources
  for the new release and check permissions and per-seed outputs.
- The review found no second lost write in the conflict resolutions. It
  cannot establish equivalence for every upload, database or stochastic
  outcome. Preserve the upstream benefit flags and ID counters.

## Handover before MultiRun integration

1. Agree a common revision with the session responsible for MultiRun service
   changes. Record its runner, frontend, database schema, image and rollback
   revisions. Compare overlapping changes in a separate integration checkout.
2. Run the [source comparison](UPSTREAM_MODEL_UPGRADE.md#repeatable-upgrade-procedure)
   on the combined revision. Obtain approval before changing model behaviour.
   Build a fresh JAR from the agreed checkout and record its provenance.
3. Exercise valid, absent, obsolete and mixed populations on private copies.
   Check write failures, storage limits and first-seed latency. Confirm that
   later seeds reuse the replacement and that shared inputs remain unchanged.
4. Complete the [UK output and download checks](#uk-multirun-output-and-download-checks).
   Check household links and benefit flags separately. Rehearse queue recovery,
   retained releases, permissions and rollback with the service changes.
   Keep current jobs, retries and prepared data pinned to their original
   releases. Agree a deployment window and one operator before switching.

### UK MultiRun output and download checks

**Agreed 31 December 2026. Pending coordination with the MultiRun team.**
Implement these changes in the online adapter during the UK 2026.12.24
upgrade, before enabling that release. The older live model has nine
standard CSVs. Leave its service and the SimPaths simulation code alone.

In a local replay of the UK 2021–22 example (target 2,000, seeds 606–608),
each seed produced 17 scientific CSVs. The detailed ZIP included nine per
seed. The queue accepted an inventory with the eight new CSVs omitted at
first validation. A later check against a complete saved receipt detected
the omission. The [native comparison](multirun/compare_native.py) and
[queue checks](multirun/queue_adapter.py) serve different purposes.

- [ ] Check the output expected for this release and collector settings
  before marking a repetition successful. With the standard profile require
  all nine annual CSVs, `alignment_wealth_flows.csv` and all seven
  inheritance CSVs listed in `YEAR_EXPORTS`. Select files by their exact
  names. Respect deliberately disabled optional exports.
- [ ] Match the year and benefit unit ID pairs in `inheritance_balances.csv`
  to that repetition's `BenefitUnit.csv`. Check `matching_seed` in
  `inheritance_method.txt`. Allow header-only event files when no events
  occurred. Test missing, duplicate and wrong-seed data, including a ledger
  swapped between otherwise complete runs.
- [ ] Include the approved scientific CSVs, `csv/inheritance_method.txt`
  and the web core's `GUIparameters.csv` per repetition in authorised
  detailed downloads. Verify the GUI history includes the ten starting
  macroeconomic values. Keep one combined `input/options.txt` in the first
  repetition's folder per configuration and verify all seeds in order.
- [ ] Cover every downloadable file in the completion receipt, including
  the GUI history outside `csv/`. Recheck integrity on download and restore.
  Exercise single and comparison ZIPs with and without inputs. Confirm
  restricted datasets still cannot yield unauthorised detailed files.
- [ ] Record the selected revisions, test evidence and rollout decision.
  Existing web results are test runs. Maintaining full download compatibility
  for them is optional. They can be regenerated for testing. Do not delete
  them as part of this work or reinterpret an old receipt as a new one.
  Keep active jobs, retries and rollback safe during the transition.

## Local regression evidence

The new H2 regression failed on the pre-correction model and passed after
the change. A second connection sees only the valid population after two
successive lookups with the same key. All ten database resource tests passed.

The native test used freshly compiled model classes, the local web JAR for
dependencies, embedded H2 and a private copy of the UK example. Each of two
processes ran 2021–22 with a target of 2,000 and seeds 606, 607 and 608.
Between processes the test marked the saved population's lineage version
obsolete. The second process saved one replacement, then reused it twice.
The final database contained only the new processed record and its 557
households, 630 benefit units and 985 people in the saved graph.

Compared with the fresh series, the rebuilt series had 14 identical CSVs
per seed. The other three differed only in household identifiers and
references, which advanced by 557, and the four known benefit-receipt flags.
Every household link resolved. Against the archived upstream rebuild hashes,
45 of 51 exports were identical. Person and BenefitUnit differed for each
seed. Hashes alone cannot identify the differing columns in that comparison.
Retain both sets of CSVs during final service qualification.

First-seed population creation took about 67 seconds fresh and 130 seconds
with an obsolete record. Later seeds reused the replacement in about 2–3
seconds. These are observations from overlapping laptop tests. Measure
capacity on the agreed service candidate before setting production limits.
