<!-- (C) Copyright 2026, by Ross Richardson

Maintainer guide to MultiRun configuration, model adapters and their tests.

@author ross richardson
-->

# MultiRun configuration validation

This directory contains configuration tools and model-owned adapters for web MultiRun.
It accepts plain form data or bounded YAML, expands parameter sweeps, produces a
detached review snapshot and generates configurations for the existing native
MultiRun runner. The local proof tools prepare bundled examples and compare native
execution in fresh working directories. Those standalone proof commands do not
start a web service or production execution sandbox. The separate browser launcher
uses JAS-mine-web's durable PostgreSQL queue, permissions and results services:
see [LOCAL_WEB.md](LOCAL_WEB.md) for the laptop and [VM.md](VM.md) for the supervised
native VM setup, external privacy checks and capacity measurements. Java production
code and existing SingleRun configurations are unchanged.

For the current evidence and remaining installation order, use the
[SimPaths Online deployment readiness checklist](../DEPLOYMENT_CHECKLIST.md).
It distinguishes completed local workflows/rehearsals from physical storage,
boot, external-service and privacy acceptance on the chosen host.

[RELEASES.md](RELEASES.md) describes immutable model/default/adapter bundles,
operator default selection, preservation of accepted jobs and the versioned
resource policies, repetition-scaled working storage and full-length measurement.

**Reviewing the parameters researchers can vary?** Start with `MODEL_FIELDS`
in [schema.py](schema.py) and `MODEL_FIELD_ORDER` in [browser_model.py](browser_model.py).
The [maintainer guide](../MAINTAINER_GUIDE.md#which-parameters-does-multirun-expose)
shows how to list the fields, identify locked values and check changes.

## Review the example

From the SimPaths repository, use Python 3.11+ with
[requirements.txt](requirements.txt) installed in your development environment:

```bash
python -m deploy.multirun.configuration deploy/multirun/example.yml
python -m deploy.multirun.configuration deploy/multirun/example.yml --native savings-0001
```

The first command prints resolved settings and workload counts. The example
generates three saving-rate configurations, each with ten repetitions: 30
simulations and the same seeds 606–615 in every configuration. The second prints
one native YAML configuration. Neither command writes inputs or starts a model.
The example is a syntax/workload illustration, not a recommended research design.

Generated native YAML assumes separately validated, prepared UK inputs in the
runner's private workspace. It is **not** a substitute for preparing data, checking
dataset permissions or choosing the population persistence policy. `trainingFlag`
is false so explicit prepared schedules are not replaced by training copies.

## API and formats

- `normalise(mapping, limits=Limits(...))`: form/API data to a review snapshot.
- `normalise_yaml(text, limits=...)`: same validation after bounded YAML decoding.
- `import_native_yaml(text, model_release=..., dataset_revision=..., name=...)`:
  import the supported native subset. The repository's current default YAML is
  accepted. Ambiguous omitted seed/year/population/count settings are errors.
- `snapshot.as_dict()`: detached resolved review data, including expected seeds,
  profile version, expanded configurations and totals.
- `snapshot.editable_configuration()` / `editable_yaml()`: export for subsequent
  editing/import; preserves resolved fields and sweep values. `as_dict()` is an
  evidence format, not the editable input format.
- `snapshot.run_configuration(id)`: one self-contained configuration with its
  effective input dataset and population/year settings, for trusted resolution.
- `snapshot.native_configuration(id)` / `native_yaml(id)`: native runner settings.
- `snapshot.configuration_sha256`: content identity of the resolved snapshot,
  including its labels and reference IDs; not proof of dataset permission,
  file integrity or scientific equivalence.

Use the normalisation functions for untrusted inputs. Never construct a
`NormalisedExperiment` directly from client-provided canonical JSON and treat it
as validated. The platform must resolve catalogue/dataset IDs, verify access and
contents, enforce resource policy and pin the actual image/input digests before
submission. This tool validates the syntax of those IDs only.

For a different starting seed, replace the example seed section with:

```yaml
seed_plan:
  mode: starting_seed
  first_seed: "1001"
  repetitions: 10
```

Decimal strings preserve all signed Java 64-bit seed values in a browser. The
existing native +1 progression is always used. Arbitrary seed lists/increments
and nested `randomSeedIfFixed` overrides are rejected. The standard profile is
`simpaths-standard-v1` (606 + repetition index).

Sweep parameters use explicit value lists, or numeric ranges:

```yaml
parameters:
  model_args.savingRate:
    start: 0.04
    end: 0.06
    step: 0.01
```

Ranges include both endpoints and require the end to be reached by whole steps.
Descending ranges require a negative step. Normalised duplicate values are errors.
Multiple dimensions use all combinations. Dimension names are sorted and each
value list retains its order, giving deterministic generated IDs. Explicit and
generated Run Sets share workload limits. Duplicate IDs or effective configurations
are rejected for review in this initial tool. Sweep values override that field in
the base configuration, and all resolved differences are visible in the snapshot.

### Alternative inputs within one experiment

A manual Run Set can optionally specify `dataset_revision` and `common`
(country, population, start year and end year). Omitted values inherit the experiment
defaults. `common`, when provided, must contain all four fields. The draft schema
remains backward compatible: older configurations retain their normalised content.
Duplicate detection considers effective inputs, common settings and model settings.
Sweep-generated runs continue to inherit experiment defaults.

The submission service resolves and authorises every selected dataset, verifies its
receipt/files, requires matching model JARs, and creates a separate frozen execution
specification and resource allocation for each Run Set. It validates each against
its own saved population and policy horizon. The low-level single-dataset queue
helper rejects unresolved mixed inputs. Browser cards and review expose these
choices. Browser YAML import/export now uses the same normaliser through
`browser_yaml.py`; it also retains baseline and retry preferences in a versioned
web wrapper. See [LOCAL_WEB.md](LOCAL_WEB.md#importing-and-exporting-experiment-settings).
The browser sweep helper in `browser_sweep.py` uses the same expansion checks,
then appends fixed cards with bounded generation history. It explicitly lists
existing matches before creation and retains per-card input/output settings. See
[the helper guide](LOCAL_WEB.md#generating-configurations-from-a-parameter-sweep). The
`browser_copy.py` adapter restores new submitted form snapshots or reconstructs
older per-run settings, including approved input replacements. See
[copying experiments](LOCAL_WEB.md#copying-a-submitted-experiment).


## Scope and remaining integration

The explicit profile in [schema.py](schema.py) supports basic scalar model settings
and collector settings. The scientific configuration is still a draft:

- IO, saved-grid reuse, lifetime-income features, arbitrary paths, seed overrides,
  union-matching enum changes and diagnostic settings outside this profile are
  rejected. They need separate native/preparation/effect tests before exposure.
- Source types/defaults are checked against Java declarations. Finite values,
  integer bounds, year order and seed overflow are validated; this does not
  establish scientifically meaningful ranges for every parameter.
- This model version's starting-year bounds are 2011–2024. There is no Quick Start
  2026 end-year cap. Dataset-specific year coverage and model extrapolation still
  need validation before running a job.
- The provisional output contract requires annual Person and BenefitUnit CSV
  output from the start. Reese's final schema is pending. Generation does not
  grant permission to download provider-origin microdata.
- The tool currently references one prepared dataset revision per experiment.
  Population/UKMOD/workbook uploads, Run Set input/schedule overrides, immutable
  production preparation receipts, resource admission and actual job provenance
  are later integration work; unknown fields are never silently ignored.
- No browser form or platform queue implementation is included here. The local
  queue proof below uses the generic JAS-mine-web worker; retry controls belong
  to platform state, not scientific YAML.

`Limits` are trusted mechanical parser/expansion ceilings: 1 MiB input, depth 16,
160,000 nodes, 4,096 characters per scalar, 100 Run Sets, 1,000 repetitions and
10,000 total simulations. They can be tightened by the caller and are **not** a
promise that a deployment admits or can execute that workload. Separate trusted
resource limits must be checked before queue admission.

The parser rejects explicit YAML tags, anchors/aliases, merge/duplicate keys,
multiple documents and non-plain objects. Form input gets equivalent structure
and value checks. Parser failures omit uploaded line contents from diagnostics.
Both paths reject arbitrary command, image-path, ownership and platform fields.
Bound request bodies before parsing at any future HTTP endpoint as well.

## Tests

```bash
python -m unittest discover -s deploy/multirun -p 'test_*.py' -v
mvn -Djava.awt.headless=true -Dtest=SimPathsMultiRunConfigurationTest test
```

Python tests cover unsafe inputs, form/YAML/export equivalence, native import,
sweep counts/limits, 64-bit seeds and source-default drift. The committed Java
fixture must match the example generator. The Java test applies it using the
runner's existing assignment and increment methods, checks model/collector fields
and labels, and verifies both ordinary and large starting seeds across independent
Run Sets. It restores launcher static state and performs no population build or
scientific simulation.

Passing these tests demonstrates configuration/assignment compatibility. The
local execution comparison below is a separate check; neither enables web submissions.

## Local preparation and native execution proof

The hosted container runner and supervised local queue launcher explicitly enable
the shared JAS-mine-core memory monitor with
`-Djasmine.memory.monitor.enabled=true`. Ordinary desktop MultiRun and native
comparison/preparation proofs leave it disabled by default. The dedicated
SingleRun web server starts the same monitor from its own entry point. This only
observes memory and reports warnings; it does not grow limits or alter retries.
New model artifacts must include the updated core. Existing registered releases
retain their verified JAR and launch-script bytes; register a new compatible
release to include the monitor and its launcher opt-in together.

For a focused check of a rebuilt or imported model JAR, run:

```bash
python3 deploy/acceptance/run_memory_monitor_acceptance.py \
  --jar /path/to/prepared/model.jar \
  --output /path/to/new/memory-monitor-evidence
```

This uses the packaged core `MultiRun` thread with a fictional model. Separate
local JVMs check desktop/default-off, explicit false, and actual heap warnings
with the web launcher's opt-in. A disposable Docker container then raises live
heap and direct-buffer allocations above the warning thresholds, checks real
cgroup/cache readings and warning delivery/throttling, and increases only that
test container's memory limit from 256 to 320 MiB. The monitor must see the new
limit while the JVM and maximum heap remain unchanged. The container is removed
and the model JAR hash is rechecked. A Java compiler and the already-installed
`simpaths-interactive:uk-user-data` runtime image are required; no image pull,
database, input preparation or full simulation is needed. Allow about a minute.

The fixture uses a 64 MiB Java heap and the serial collector for predictable
test allocations. Its size is not a proposed scientific-model resource policy.
It tests warning-level pressure, not intentional out-of-memory termination or
automatic service allocation/retry behaviour. `--local-only` records that native
container validation has not run. Reports contain numeric observations and
fictional probe logs; the source scientific model and service state are unused.

Native checkpoint (5 October 2026): `memory-monitor-20261005-222523/report.json`
passed all three local JVM cases and the disposable-container check against the
imported monitoring JAR. Real warnings, cache-adjusted container pressure, the
256-to-320 MiB limit change with a fixed JVM/maximum heap, and normal exit/cleanup
were verified. This establishes monitoring behaviour; scientific-model resource
calibration and automatic service growth/retry remain separate work.

Run from this repository with the Python dependencies above and Java available.
Build `multirun.jar` using the normal SimPaths build first. Choose new, private
directories outside the checkout (the tools refuse existing destinations).
The combined command automatically removes large preparation/run copies on both
success and failure, retaining the evidence:

```bash
python -m deploy.multirun.run_local_proof --output /path/to/new/proof-directory --repeat-native
```

For repeated comparisons against one retained prepared snapshot, use these
separate commands instead:

```bash
python -m deploy.multirun.prepare_training --output /path/to/new/prepared-directory
python -m deploy.multirun.compare_native \
  --prepared /path/to/new/prepared-directory \
  --output /path/to/new/comparison-directory
```

The current UK profile copies the 2021 training population, all 16 UKMOD
outputs for 2011–2026, the training schedule and the release workbooks. It
ignores the checkout's active database and generated year selections.
The preparation worker writes the selected year into the top-level
`DatabaseCountryYear.xlsx`. The preparation receipt records SHA-256
hashes of the sources, prepared files and model JAR. A failed attempt
retains diagnostics and removes partial preparation files.

The comparison launches a fresh JVM and private copy of the prepared
data for each of three configurations. In each JVM the model runs 2021–2022
with target population 2,000 and seeds 606, 607 and 608. Native `-P root`
allows reuse of the processed population across repetitions within that
configuration. No working database is shared across configurations.

| Configuration | Source | Donor pool averaging |
|---|---|---|
| Native reference | [Independent YAML](native_reference_2021.yml) | On |
| Generated baseline | Normalised settings from the adapter | On |
| Generated scenario | Same settings with one option changed | Off |

Compare saved Build options by seed. The two baselines must agree and
only `donorPoolAveraging` may change for the scenario. Require all nine
annual exports for both years and all eight wealth and inheritance event
exports. Events such as orphan reassignments may have a header only.
Every benefit unit and year must have exactly one corresponding row in
`inheritance_balances.csv`. Compare the baselines
as exact multisets of CSV rows with all IDs, monetary fields, receipt
flags and duplicate rows retained. Exclude only the operational `run`
column. A change to a receipt flag still fails exact agreement.

Report the effect of the scenario independently. At least one matched
benefit unit per seed must change its finite monthly disposable income
(`yDispMonth`) in 2022. The comparison retains options, configurations,
CSVs, logs and a JSON report. Review differences by seed and year
before attributing them to the adapter. The optional `--repeat-native`
flag shown above adds three simulations with the same native YAML in a
fresh JVM. Both commands that run the comparison support the flag. The
report lists repeat discrepancies separately under
`native_repeat_differences`. Either comparison can fail the check.

The separate 2019 receipt format still uses the 2019–2020 saving-rate
comparison and 2020 non-labour income (`yMiscPersGrossMonth`). Keep
that test for those prepared datasets.

The tools need several GiB of free disk space and run one JVM at a time (3 GiB
preparation heap, 2 GiB simulation heap, two active Java processors). They check
space before large copies, impose execution deadlines and cap diagnostic logs.
The defaults are **local proof settings**, not production quotas or recommended
research population sizes. No Docker image rebuild is needed for this proof.
H2's existing `AUTO_SERVER` mode needs permission to open a local socket. A
preflight rejects environments that deny that permission before copying inputs.
Use a laptop terminal or permitted test environment; the proof does not alter
native database settings to make a restricted sandbox pass.

All paths and the receipt are trusted maintainer inputs. Read-only file permissions
and hashes detect accidental changes; they do not constitute an upload sandbox,
signed provenance or an authorisation decision. This public-example workflow does
not establish arbitrary uploaded-dataset compatibility, provider-output privacy,
production retry/completion semantics, representative 50,000-person performance,
or agreement with the forthcoming visualiser schema. Those remain separate work.

## Isolated PostgreSQL queue execution proof

The model-owned `queue_adapter.py` connects this configuration and preparation
contract to JAS-mine-web's generic local worker. The scientific Java code is
unchanged. This is a maintainer proof with trusted bundled public data, not a
production upload service or a replacement for the comparison above.

With `multirun.jar` built, Java available, Python requirements installed and a
JAS-mine-web checkout containing the batch worker:

```bash
python -m deploy.multirun.run_queue_proof \
  --frontend /path/to/JAS-mine-web \
  --output /path/to/new/queue-proof-evidence
```

The command uses the frontend's generic disposable PostgreSQL test runner. It
installs dependencies in a temporary environment, runs its database/worker tests,
then prepares public training inputs and submits two fixed saving-rate Run Sets.
Each has 2,000 people, 2019–2020 and seeds 606–608. It runs one JVM at a time on the
laptop; no model Docker image rebuild or running `app.py` is needed. Expect a
similar preparation time to the earlier local proof, followed by six simulations.

Large prepared/workspace copies use the system temporary directory independently
of the evidence directory. Each attempt copies and verifies its model JAR and
prepared input inventory; writable H2 files are never shared between Run Sets.
Completed large workspaces are removed before admitting the next configuration.
The launch space check allows for one full private input copy, the native first
run's snapshot of top-level workbooks/database files, the model JAR and a 1 GiB
reserve. It does not count the UKMOD text files as a second native snapshot.
The reserve is specific to this small proof, not a production storage quota.
On normal success or failure, all temporary model copies and the disposable
database are removed. If process termination is uncertain, the report identifies
the retained workspace rather than deleting files beneath a possibly live process.

The generic queue's digest field identifies the copied JAR in this local proof.
Production execution must bind approved container-image and JAR identities through
release metadata. The adapter resolves the dataset from a trusted prepared-data
path and checks the queued receipt fingerprint and seed plan before launching.
This proof is limited to 2019–2020, at most 2,000 people and three repetitions.
Research-scale execution and uploaded datasets need separate validation.

Completion requires normal process exit, exactly the expected seeds, matching
exported model settings and complete annual Person/BenefitUnit CSVs. The adapter
hashes all CSV files and returns per-seed receipts. For a shared input
database, the first run’s settings file holds every repetition’s record.
The adapter pairs each record with the seed and ordinal in its folder name.
Each receipt includes the combined file’s fingerprint, and the download
includes the original file once. Older per-run settings remain readable.
Native `options.txt` does not
export `ignoreTargetsAtPopulationLoad`, `lifetimeIncomeGenerate`,
`lifetimeIncomeImpute` or `sIndexTimeWindow`; their runtime values are not independently
confirmed by these receipts. Their launcher assignment is covered by the existing
Java configuration fixture. Collector settings are submitted in generated YAML;
required CSV outputs and annual completeness are checked directly.

Evidence contains options, private logs, fingerprints and final queue states,
rather than retaining large scientific CSV/database copies. A passing queued proof
establishes completion of those configured runs. It does not establish fixed-seed
scientific reproducibility or change the outstanding shared-RNG issue. Use the
separate native comparison for that question.

The generic dispatcher, supervisor and database store live in JAS-mine-web. The
model translation, input verification and scientific-output checks live here.
Neither repository imports anything from private development/planning projects.

### Run the same proof in Docker

Use an installed, approved Temurin 25 runtime image with the usual native libraries:

```bash
python -m deploy.multirun.run_queue_proof \
  --frontend /path/to/JAS-mine-web \
  --container-image simpaths-interactive:uk-user-data \
  --output /path/to/new/container-proof-evidence
```

The proof resolves that tag to an immutable image ID before submission. It uses
the existing image as a runtime: the JAR and prepared public inputs are verified
separately using their preparation receipt. No model-image rebuild is required.
The queue pins the runtime image; the prepared receipt pins the JAR and input
bytes. Only trusted public-data runtime images are suitable for this maintainer
proof; production images must not embed another user's or provider's data.

The frontend runner first runs its PostgreSQL and Docker worker tests. Preparation
still uses the trusted local public-data preparation JVM. Each of the two Run Sets
then runs in its own Docker container, one at a time, with two CPUs, 4 GiB memory,
a 2 GiB Java heap, a process limit and an independent execution deadline. The
container sees read-only prepared inputs and launch files and a private writable
workspace. It receives no queue credentials, Docker socket or external network.
The native Java model, configuration and output validation are unchanged.

The platform executor verifies termination and removes each container before
deleting its large workspace. Evidence includes immutable container IDs and the
launch policy. Uncertain Docker state retains the workspace for reconciliation.
CPU/RAM/process limits are enforced, but bind-workspace storage monitoring is not
a hard filesystem quota. Quota-backed storage and shared SingleRun/batch admission
remain production prerequisites; this command does not enable web submissions.

### Reuse the prepared Quick Start training datasets

The 20,000- and 50,000-person Quick Start images can supply reusable example
datasets. This imports their prepared database and matching workbooks; it does
not regenerate their population or donors. Use only installed, maintainer-approved
public training images. This command is not an uploaded-database import service.
Training results are for learning/testing, not substantive research analysis.

Preview an import, then add `--apply`:

```bash
python -m deploy.multirun.import_quickstart \
  --population 20000 \
  --frontend /path/to/JAS-mine-web \
  --output /path/to/new/prepared-20000
```

For the other profile, use `--population 50000` and a separate new output directory.
The default source is that profile's frontend catalogue image; `--image` selects
an explicitly approved installed image instead. `--jar` defaults to this checkout's
`multirun.jar`. Java 25's `javac` is needed to compile the small verification helper.
No source checkout, model image, existing dataset or catalogue entry is modified.

The importer resolves an immutable image ID, streams only ordinary database and
workbook files from a stopped container, and records their hashes. It explicitly
selects the bundled training policy schedule, as Quick Start does at Build, then
checks population metadata/counts and required donor tables using the selected
JAR in an isolated, read-only container. A receipt is published only after success.
The receipt binds the original profile, source image, model JAR, selected schedule
and prepared file contents. Failed imports remove their large partial copies;
uncertain verification-container state retains them for reconciliation.

Run the queued proof using the imported dataset:

```bash
python -m deploy.multirun.run_queue_proof \
  --frontend /path/to/JAS-mine-web \
  --prepared /path/to/prepared-20000 \
  --output /path/to/new/reuse-proof-evidence
```

This uses the recorded runtime image and JAR, skips preparation, and gives each
Run Set a separate writable input copy. It verifies that all three repetitions
actually loaded the saved population, checks native settings/annual outputs, and
verifies the unchanged source afterwards. The example remains available for later
experiments; the proof removes only its own attempt workspaces and containers.
Its default comparison uses saving rates 0.04 and 0.06, seeds 606–608 and 2019–2020.

The prepared examples retain the 2019 start year and exact requested population
size. Their supplied policy coverage ends in 2026; weights and population-target
settings must match the preparation. The submission service defaults to at most
three repetitions, configurable through the operator's `max_repetitions` setting.
Other inputs/settings that need a new preparation must produce a new
dataset revision. A different runtime image or JAR also needs revalidation.
The saved population retains its person/benefit-unit seeds; changing the native
MultiRun seed does not resample the starting population. Reuse is not evidence of
scientific equivalence to rebuilding a population or a fix for the reported RNG issue.

For initial validation, the 20,000-person profile uses a 2 GiB heap/4 GiB container;
50,000 uses a 3 GiB heap/5 GiB container. Both have two CPUs. Historical standalone
proofs retain their fixed 10 GiB scratch allowance; newly registered service releases
default to 4 GiB plus 256 MiB per repetition, with a larger fixed term for larger
input copies. See [RELEASES.md](RELEASES.md#resource-policy-interface) for frozen
policies, submission review and the full-length storage proof. These initial
allocations need measurement for representative research workloads.
Allow disk space for the retained dataset, a private copy, the native input snapshot
and outputs. Import/proof commands neither prune existing images nor delete retained
datasets. Store production datasets in managed persistent storage with quotas;
a temporary laptop directory is only a test location.

### Prepare uploaded or provider inputs

Choose CSVs named `population_initial_UK_YEAR.csv` with a four-digit year.
MultiRun checks every filename before uploading the selection. You can store
several years together. For each dataset select only the CSV matching the
population first year, for example `population_initial_UK_2019.csv` for 2019.
The browser checks this when you click **Review preparation** and the model
checks it again on the server.

`prepare_inputs.py` reuses the existing `SimPathsUserDataStartup` and
`SimPathsUserDataPreparation` validation inside an isolated container. It accepts
the selected population CSV, UKMOD text files, declared parameter workbooks and
a policy schedule. It does not accept input databases. Country/year and schedule
workbooks are generated from the validated selection. The existing file,
decompression, tabular-record and policy-work limits apply.
The active policy schedule must also include a UKMOD output whose **policy system
year** matches the model's base price year (currently 2015), even if the simulation
starts later. The container helper reads that requirement from the selected model
JAR and rejects a missing base-year policy before starting database preparation.
The policy start year may differ. For example, a 2015 system can start in 2020.
Remove unused rows from the form. In a submitted schedule a blank start
year omits that row. Use each filename, start year and
system year once per schedule. Compare reforms for a single system year in
separate schedules. Keep the actual system year used to generate each file.
The 24 December reader can misread names such as `baseline_txt_reform.txt`.
Rename the file to `baseline_reform.txt` before uploading. Existing prepared
receipts remain readable, and new submissions recheck the schedule.

For the UK 24 December upgrade, the Java preparation helper uses the same
[economic workbook layout](../web-user-data/README.md#parameter-workbooks-and-later-input-changes)
as SingleRun. Test it with the selected model JAR. The current batch worker
reports a general preparation error. Before rollout, check that the service
can show a validated worksheet name and cell address without forwarding
workbook contents or raw worker exceptions.

The internal platform bridge is `dataset_service.prepare_owned()`. Its caller
supplies an authenticated owner and opaque upload IDs; JAS-mine-web resolves the
private files and checks approval, ownership and hashes. A dataset is registered
only after successful Java preparation and post-preparation checks. Failed
preparation removes large temporary copies; uncertain container shutdown retains
its workspace for recovery and never publishes a ready receipt. No HTTP endpoint
or experiment page is enabled by this increment.

`dataset_service.publish_provider()` is a separate administrator-only operation.
It registers a verified prepared revision without granting execution or raw-data
download permission. Origins and grants are platform records, not claims in a
browser request or the model receipt. Reuse the registered dataset revision for
later compatible experiments. Every Run Set/retry still receives a writable copy;
the original remains unchanged. Changed inputs, schedule, model JAR or runtime
require a new verified receipt. These receipts describe imported source tables,
not a fixed saved population like the Quick Start profiles.

The selected-input execution adapter is container-only. The current proof uses
three repetitions. The submission service defaults to the same limit, and the
browser launcher exposes `--max-repetitions` to configure it. The development
bounds remain at most 50,000 people and an end year no later than 2026. Larger
research workloads require measurement and review.
Preparation uses 2 CPUs, a 512 MiB parent heap and the existing 3 GiB child heap,
within a 5 GiB container, with a one-hour deadline. Its 12 GiB workspace monitor
is not a hard filesystem quota.

Run the full public-example proof from SimPaths:

```bash
python -m deploy.multirun.run_input_proof \
  --frontend /path/to/JAS-mine-web \
  --image simpaths-interactive:uk-user-data \
  --output /path/to/new/upload-proof
```

This uses disposable PostgreSQL and private temporary storage. It rejects an
invalid population, prepares valid public examples as uploads, checks own/provider
artifact access, and runs two configurations with seeds 606–608. Large source,
prepared and run copies are removed after confirmed shutdown; evidence remains.
The currently installed model JAR/runtime are reused; no image rebuild is needed.
The proof supplies the 2015, 2019 and 2020 UKMOD examples for its 2019–2020 runs.
Its lightweight schedule regression also checks the original incomplete schedule
and corrected schedule against the native model's policy validation in the JAR.

Before production, integrate these trusted service APIs with authenticated
submission, durable preparation-job admission/recovery, managed prepared-file
locations, retention and hard storage quotas. Reviewed aggregation rules are also
required before publishing provider-derived aggregate downloads. The existing
SingleRun application and Cloud Run mode were unchanged by this increment.
SingleRun's later PostgreSQL-only migration and shared resource admission are
documented in JAS-mine-web's `docs/vm-postgresql.md` and [the VM guide](VM.md).

### Durable preparation and authenticated submission adapter

`submission_adapter.SubmissionModel` connects model validation to JAS-mine-web's
authenticated review/submit service. Maintainers configure release IDs with a
pinned image, model JAR and default workbooks. Review freezes their hashes, the
preparation helper and selected uploads. Changed files are rejected at dispatch.
No model scientific code or image rebuild is required for this adapter.

The hosting service can configure JAS-mine-web's trusted
`RuntimeAllowance(setup_seconds, repetition_seconds, budget_multiplier=3)` when
constructing `Submissions`. The attempt limit is setup plus planned repetitions
times the per-repetition allowance, with a cumulative budget per configuration
and at most three attempts. These are hosting allocations; the scientific form
and YAML cannot supply or override them. The signed review freezes the formula,
seed count and derived policy; workers and retries use the accepted policy after
restart. Input preparation keeps the pool's fixed limits. Queue and user-review
waiting do not consume execution time, and there are no individual repetition
timers. See [LOCAL_WEB.md](LOCAL_WEB.md#configure-configuration-runtime-allowances)
for the launcher defaults, validated operator options and calibration guidance.

`PreparationAdapter` runs preparation through the generic queue's existing Docker
executor. `DispatchAdapter` routes preparation and simulations through one worker
and resource pool. Preparation therefore shares admission, deadlines, cancellation
and restart recovery with Run Sets. The upload roots, executor roots and prepared
artifact roots must be private service-owned directories; configure the executor's
approved input roots to cover its request staging and retained prepared artifacts.
Keep execution and prepared-artifact roots on the same filesystem so publication
can atomically move the large input tree without an additional copy.

Simulation and preparation disk preflights both report the platform's
`storage_limit` outcome, with required/available byte counts in the private attempt
receipt. Rejection occurs before container creation; it does not enter unknown
recovery or automatically retry. Free space must be checked on the execution
filesystem, which may differ from Docker's storage filesystem.

The local worker removes successful preparation's redundant
`work/startup/uploads` copies after publication and confirmed container removal.
It also revisits older cleanup markers that omitted those copies. Original
uploads, the published dataset, logs and job history remain; unsuccessful
preparation's startup files remain available for diagnosis.

After confirmed container termination, the adapter checks the Java success marker,
selected input integrity, required generated files and prepared receipt. It moves
the large input tree to a private retained location instead of copying it again.
If interrupted, recovery validates that same location and resumes publication.
The queue atomically registers one ready dataset and completes the job. Keep the
retained artifact directory when removing the stopped attempt workspace. A failed
publication leaves private state for recovery, never a browser-ready dataset.

Run the real proof with dispatcher replacement during preparation:

```bash
python -m deploy.multirun.run_input_proof \
  --frontend /path/to/JAS-mine-web \
  --queued-preparation \
  --output /path/to/new/queued-preparation-proof
```

This extends the input proof above: its disposable queue expires the stopped
dispatcher's lease, adopts the same preparation container with a new dispatcher,
requires success on attempt 1 and then runs the two native configurations from
the prepared result. Before those runs, it removes the confirmed-stopped
preparation attempt's staged sources and working files. The ready dataset and
small diagnostic/removal receipts remain. Uncertain container removal retains
all mounted files; the proof does not weaken the execution disk-space reserve.
The generic suite separately tests authenticated review,
revocation, publication rollback and shared preparation/simulation admission.
The proof uses captured/synthetic identities; it sends no email.

The first submission adapter accepts fixed configurations, an optional baseline
and automatic retry preference.
`SubmissionModel(releases, max_repetitions=3, max_configurations=100)` sets the
new-submission repetition and configuration limits; `BrowserModel` uses the same
settings for its form and description. Accepted jobs keep their frozen configurations
and repetitions if the operator later lowers either limit. Dataset compatibility and the parser's technical
ceiling are still checked during execution. Other bounded profile limits remain.
Sweep normalisation remains available independently; the local browser helper
uses it to generate fixed configurations before review/submission. Generated
configurations appear together in a compact sweep summary, with a table for
inspection and individual editors. Stable IDs, order, baseline and generation
metadata survive refresh, copying and YAML. The local launcher separately controls
unfinished-work admission, preserving its one-job execution concurrency. See
[Local browser preview](LOCAL_WEB.md) for approval, startup and acceptance commands.
SMTP configuration and production team-approval administration remain later work.
Retained files still need storage accounting, expiry and hard quotas before public
deployment. Private planning files are not dependencies of these services.

The opt-in [VM Visualiser development connection](VISUALISER.md) processes verified
native outputs privately, publishes authenticated aggregate rows and serves a
pinned build of the existing charts. Its initial scope is levels for owner-supplied
inputs and verified public Quick Start datasets. Updated paired impacts, reviewed
restricted-data release rules and production resource isolation remain separate
integration checkpoints. The local-folder option stays entirely in the browser.
