<!-- (C) Copyright 2026, by Ross Richardson

MultiRun model release registration, compatible upgrades and immutable resource policies.
@author ross richardson
-->

# Retained MultiRun model releases

For the UK 2026.12.24 upgrade, first coordinate with the MultiRun maintainer
and complete the [output and download checks](../UK_2026_12_24_SOURCE_REVIEW.md#uk-multirun-output-and-download-checks)
before selecting the new default. The nine-file download list predates this
release.

Before promoting a UK model, Visualiser or integration update, run the
[offline Visualiser coverage and browser checks](../acceptance/VISUALISER_COVERAGE.md)
on public fixtures for each affected service. Resolve missing views and
record the review of new views with the release evidence.

An operator can register a newer, reviewed SimPaths release and select it for new
input preparation. Existing datasets, accepted reviews, queued configurations and
retries continue using their original JAR, runtime image and resource allowances.
Selecting a new default does not upgrade previously prepared datasets. Prepare a
new dataset to use the new model. This is separate from choosing a SingleRun image
in the interactive catalogue; SingleRun sessions already retain their chosen image.

## What is retained

`STATE/releases/catalogue.json` records a default ID, the previous selected
default as rollback, live availability rules and fingerprints of all registered
manifests. Each `release-<sha256>` directory contains:

| File | Purpose |
| --- | --- |
| `release.json` | Immutable name, image ID, JAR/default/adapter hashes, supported web contract and resource policy |
| `model.jar` | Exact MultiRun model binary |
| `defaults/` | Parameter workbooks; generated country/year and policy-schedule workbooks are excluded |
| `PrepareDataset.java` | Preparation helper compiled against this release's JAR |
| `run.sh` | Container script retained for datasets prepared under this release |
| `COPYRIGHT.md` | Generated metadata attribution; copied code/data retain existing notices and licences |

The release ID covers the complete identity, including default workbooks and
resource policy, rather than only the JAR. Registration copies and hashes ordinary
files; it rejects linked paths, publishes a complete bundle before the catalogue,
and serialises competing updates. Startup verifies every retained bundle and
rejects missing, altered or unsupported releases. Interrupted catalogue publication
can adopt an identical complete bundle on repeat registration. Incomplete staging
directories are not selected or used.

Legacy `STATE/release/` installations are registered under their original
`local-<jar-hash-prefix>` ID, retaining their original directory and manifest bytes.
Old reviews/preparations are not rewritten to the new format. They retain the
existing helper-hash check. Keep the compatible hosting code needed by these
legacy preparations; registration cannot reconstruct a lost historical helper.

New prepared-input receipts include the release ID, supported contract, resource
policy and run-script hash. The script is copied into the retained dataset beside
its JAR. Dispatch checks the receipt and uses this script, not a newly edited
checkout copy. Legacy datasets and standalone proof/import tools retain their
existing allocation and runner behavior. Native simulation settings and seeds are
still frozen separately in each queue specification and `options.txt`.

## Register and select a version

Run as the service account from the reviewed SimPaths checkout, using its Python
environment. Commands manage release files only: they do not launch simulations,
send mail, pull images, alter database jobs, or retire older versions.

First build and test the MultiRun JAR/defaults and install the approved Java runtime
image. The runtime image is not the source of `model.jar`: MultiRun mounts its
retained JAR and inputs into that image. Record source commits, build/acceptance
evidence and immutable image IDs alongside the deployment records.

```bash
cd ~/git/SimPathsWeb/SimPaths
release_image_id="$(docker image inspect simpaths-interactive:uk-user-data --format '{{.Id}}')"
~/simpaths-browser-tests/venv/bin/python -m deploy.multirun.releases register \
  --state "$HOME/simpaths-multirun-local" \
  --image "$release_image_id" \
  --name 'SimPaths UK — reviewed October release' \
  --jar "$HOME/git/SimPathsWeb/SimPaths/multirun.jar" \
  --defaults "$HOME/git/SimPathsWeb/SimPaths/input" \
  --make-default
~/simpaths-browser-tests/venv/bin/python -m deploy.multirun.releases list \
  --state "$HOME/simpaths-multirun-local"
```

Omit `--make-default` to stage a version without selecting it. The command prints
its content-based ID. Registering the identical bundle again is safe and keeps its
recorded name. A changed JAR, image, workbook, helper, runner or resource policy
produces a separate ID. A name change alone cannot replace an existing record.

To select a staged version or return to a retained one:

```bash
~/simpaths-browser-tests/venv/bin/python -m deploy.multirun.releases select \
  --state "$HOME/simpaths-multirun-local" --release RELEASE_ID_FROM_LIST
```

Restart the application to load the selected default and retained list. A running
application keeps its already loaded selection until restart; registration does
not change it halfway through a request. Local startup uses the registry's pinned
image rather than following a moved image tag. First startup with no registry
snapshots the reviewed checkout automatically, preserving the existing setup flow.

For the native VM use `/srv/simpaths-online/private/multirun` as `--state` and the
installed VM environment/source paths. Set `[model].image` in `multirun.toml` to the
selected release's immutable image ID before restarting. Startup rejects a
registry/configuration mismatch; `preflight` verifies all retained runtime images.
The first VM start can bootstrap from its reviewed installed checkout as before.

**Compatibility:** coexisting versions must implement the supported web profile,
preparation API and output contract. Registration freezes bytes and declared
contracts; it is not scientific or executable compatibility certification. Test a
new model with the existing preparation/run/result acceptance before selecting it.
An incompatible scientific API/schema/output update needs a reviewed hosting
adapter change, preserving support for retained jobs, before rollout. Existing
JAR-version checks still prevent mixing different model JARs within an experiment.
Training images with different populations may share the same model JAR.

### Qualify a staged release with real public inputs

Use a separate private registry for a candidate, then qualify its retained JAR,
helper, runner and resource policy through the native upload/preparation/queue
proof. The runtime can be an already accepted Java image; MultiRun mounts the
candidate's JAR separately. This command does not select a new default in the
running service:

```bash
TMPDIR=/tmp-codex "$SIMPATHS_TEST_ENV/bin/python" -m deploy.multirun.run_input_proof \
  --frontend "$JASMINE_WEB_REPO" \
  --release-state /path/to/private/candidate/state \
  --release RELEASE_ID_FROM_LIST \
  --queued-preparation --proof-only \
  --output "/tmp-codex/multirun-release-proof-$(date +%Y%m%d-%H%M%S)"
```

`--proof-only` skips the separately tested generic queue suite. Omit it when that
suite also needs checking. Docker and network access for isolated Python
dependencies are required. The proof prepares the bundled public examples, checks
invalid-upload rejection and provider raw-download denial, replaces the
preparation dispatcher without relaunching its attempt, and runs two configurations
sequentially. Both use seeds 606–608, 2,000 people and 2019–2020. It verifies native
completion, output metadata and hashes, original inputs, and removal of owned
temporary payloads/containers. The simulation reservation uses all three seeds
when the retained policy allocates storage per repetition.
It checks for at least 6 GiB free temporary storage and 7 GiB available RAM before
starting its disposable services; these are local proof bounds, not production
capacity settings.

The malformed population uses the required logical filename. It is uploaded and
rejected by native content validation before the valid population is uploaded;
the unused malformed upload is explicitly cleared first. Filename conflicts,
missing inputs, storage failures and runtime failures do not count as successful
content-rejection evidence. Use a new output directory for each proof attempt so
failed reports and cleanup evidence are preserved.

The prepared receipt must retain the candidate release ID, model, runner and
resource policy. The runtime image must match the registered immutable ID.
This verifies technical execution and retention; it is not a comparison of
scientific outputs with an older model or a hosted capacity calibration.

**Local checkpoint, 14 October 2026:** the security candidate in
`/tmp-codex/multirun-security-release-20261014-212942/state` passed this native
proof in `native-proof-retry`, including all six simulation runs, preparation
dispatcher replacement on the original attempt, and cleanup. Its adjacent
`qualification.json` records the exact release and checksum-linked evidence.
The existing service default is unchanged; installed-host acceptance remains due.

### Refreshed security candidate — 20 October 2026

The refreshed private candidate is staged and locally qualified at
`/tmp-codex/multirun-security-release-20261020-213051/state`:

- Release: `release-e3362367233de7fbab0639889ea144ac80728c20f5a0cd23ed4133e74dc5801d`.
- Runtime: `sha256:069b14bebe324c3f15a5fc106b7e7bab2f6930ccc0b0263d544ee533a7110a97`.
- MultiRun JAR SHA-256: `e652f608c1862f78e9b7aef949a635595feab42713a84a138a28e1a0aa0f73bd`.

Its JAR and 39 default workbooks come from the isolated qualified source clone,
with hashes checked against the accepted source/build and final audit records.
All 39,446 non-manifest JAR file entries match the qualified SingleRun JAR; the
manifest selects `SimPathsMultiRun`. The retained preparation helper and runner
match those qualified sources. The new runtime has the guarded Pebble exclusion
and a fresh exact-ID scan. The original research JARs, prepared inputs, catalogue
and existing service release selection are preserved.

`qualification-plan.json` beside the private state freezes the release manifest,
native proof sources/inputs, source commits, accepted artifacts and checksum-linked
security evidence. The 71 local release/input/container guard checks pass.
The native public-input/queued-preparation proof **passed** in `native-proof`
at 21:39 UTC on 20 October, taking about eight minutes including disposable
dependency/database setup. Both configurations completed seeds 606–608 on attempt
1. Malformed-input rejection, provider raw-download denial, preparation dispatcher
replacement on its original attempt, retained model/runner/policy and cleanup
all passed. `qualification.json` links the frozen plan and native evidence by
checksum. Proof source/input files and protected original artifacts still match.
This local execution qualification does not approve production deployment.

This candidate retains the version-1 technical-compatibility resource policy.
It does not select new production workload profiles or establish throughput on
the VPS. Run it outside quiet benchmarks. The proof checks 6 GiB free temporary
storage and 7 GiB available RAM before starting, then checks Docker's installed
image identity. No image/JAR rebuild is needed.

## Resource policy interface

### Tested starting-allocation profiles

The optional `simpaths.multirun.resources.v2` format adds an operator-owned
`profiles` list to the existing version-1 `preparation` and `simulation` fields.
Register it using the existing `releases register --resource-policy POLICY.json`
option. A changed policy produces a distinct retained release identity; the
default version-1 policy is still **4 GiB + 256 MiB per repetition**. No profile
is enabled simply by updating the source code.

Each profile has these exact fields:

| Field | Meaning |
| --- | --- |
| `id` | Unique bounded profile identifier. |
| `max_population`, `max_years`, `max_repetitions` | Tested envelope, including both the first and last simulation years. |
| `collectors` | Complete normalised collector settings, including CSV/database exports, persisted tables and dump timing. Exact matching is required. |
| `cpu_millis`, `memory_mib` | Full starting reservation for this configuration. |
| `heap_mib`, `native_headroom_mib` | JVM maximum heap and required native/off-heap headroom. Their sum must fit the starting container RAM. |
| `storage` | `setup_mib` and `per_repetition_mib`. Verified input-copy requirements can increase the fixed term. |

There can be 1–64 profiles. Envelopes with identical collectors must nest; duplicate
or overlapping incomparable envelopes are rejected. The smallest covering envelope
is selected. A workload outside all envelopes requires operator review; version-2
policies never silently fall back to the old generic allocation. Different output
collector settings require a matching tested profile. Profile coverage does not
expand the service's separate population/year/repetition admission limits.

The selection, policy checksum, starting heap, native headroom and CPU/RAM/storage
reservation are frozen into the review and accepted configuration. Pending input
publication verifies the same retained policy. The prepared receipt takes priority
over changed in-memory/default settings. The launcher rechecks the profile against
the complete normalised workload and frozen receipt. It uses the selected heap
even with automatic recovery disabled. Version-1 releases retain their existing
heaps and allocations.

Live growth and resource-specific retries remain separate optional safeguards.
Enable them with ceilings above the tested starting allocations where appropriate;
growth still requires shared capacity and physical storage, and does not reserve
that additional headroom at launch. A starting profile is not a guarantee for
every input distribution or scientific parameter choice. Calibrate representative
inputs/settings and preserve safety margins when approving an envelope.

**Calibration checkpoint, 11 October 2026:** Cases A/B/C are intended to measure
fixed allocations with expansion and resource retries disabled. Their final
recommended numbers have not been adopted. The private 100,000-person/2070
research trials do not widen the public service's current workload limits.
The focused [monitoring/profile proof](OPERATOR.md#focused-proof) checks selection,
frozen preparations, retries, launcher heaps and legacy compatibility using
fictional inputs; it does not establish scientific workload resource requirements.

The immutable release manifest owns this policy; new prepared receipts carry it
forward. Accepted configurations record calculated CPU, RAM and storage allocations
in PostgreSQL. Waiting configurations resolve from the policy in their preparation
definition/receipt, and retries use the accepted job allocation. Selecting a new
default or restarting never recalculates these from the newest policy. Pending
datasets have a provisional input-size estimate, described below.

Newly registered releases start with the agreed **4 GiB fixed working allowance
plus 256 MiB per repetition**:

```json
{
  "format": "simpaths.multirun.resources.v1",
  "preparation": {"cpu_millis": 2000, "memory_mib": 5120, "storage_mib": 12288},
  "simulation": {
    "cpu_millis": 2000,
    "memory_mib": 4096,
    "large_memory_mib": 5120,
    "storage": {"setup_mib": 4096, "per_repetition_mib": 256}
  }
}
```

Memory above 20,000 simulated people uses `large_memory_mib`. For a ready dataset:

```text
fixed MiB = max(configured setup MiB, ceil(input-copy minimum bytes / MiB))
working MiB = fixed MiB + planned repetitions × per-repetition MiB
```

The input-copy minimum counts one private input copy, one native first-run copy
of top-level workbooks/databases, the model JAR and a 1 GiB reserve. Larger inputs
raise only the fixed term, rounded up to a whole MiB. They are not multiplied by
the repetition count. The allowance covers a complete configuration attempt:
its sequential repetitions share the working directory.

For inputs fitting the 4 GiB fixed term:

| Repetitions | Working allowance per attempt |
| ---: | ---: |
| 1 | 4.25 GiB |
| 3 | 4.75 GiB |
| 12 | 7 GiB |
| 1,000 | 254 GiB |

Submission review shows the calculated allowance, with a compact per-configuration
list when datasets require different amounts. A configuration exceeding the pool's
configured capacity after interactive holdback is rejected before submission.
A busy pool does not reject work that fits its capacity: it waits in the queue.
Increasing the repetition cap alone does not increase the pool's available storage.
The 1,000-repetition parser ceiling is not an allocation for a laptop or staging VM.

**Pending datasets:** the review initially uses the configured fixed term because
the prepared database size is not yet known. The review labels this provisional.
Once preparation completes, the service computes the input-copy minimum using the
same frozen release policy. If that raises the allocation beyond the pool's capacity,
the configuration is blocked without spending an attempt or execution time; review
replacement inputs or the operator's capacity plan. The final allocation and input
identity are stored before admission and retained by retries.

**Existing releases and jobs:** already registered policies, legacy bundles and
prepared receipts are not rewritten. Their original fixed 10 GiB policy remains
10 GiB where recorded, and earlier 512 MiB-per-repetition policies keep that term.
Restarting an existing service does not opt it into the new default. To adopt the
256 MiB term, register/select a new release using the command above;
the changed policy gives it a distinct ID even if the scientific JAR is identical.
No image rebuild is required for this policy-only change. Prepare new user-input
datasets with that release. Legacy training/input receipts without a policy use
the explicitly selected configuration's retained release policy for new reviews;
already accepted configurations retain their previous release selection. Standalone
proof commands without an explicit policy keep their historical allocations.

The `list` command and startup log show the default policy's fixed/per-repetition
terms. The default is an initial operator estimate to measure on representative
workloads, not a guarantee for every population, horizon or collector selection.
Runtime continues using the separately frozen launcher formula.

**Population-size follow-up before deployment:** confirm with the SimPaths team
which initial population size should be the browser default and which sizes
researchers typically use. Measure working storage for those populations with
representative horizons and collector settings, then review the allowance and
pool capacity. The adopted 4 GiB + 256 MiB-per-repetition standard is supported by
the twelve-run 50,000-person, 2019–2026 test; it does not establish capacity for
larger or longer runs. Track this in the [deployment checklist](../DEPLOYMENT_CHECKLIST.md#host-storage-and-capacity).

An operator policy can be supplied as a private, service-owned JSON file using
`register --resource-policy /path/to/policy.json`. It must be mode 0600 (or stricter),
bounded and without links. Policies cannot lower supported execution minima or
exceed integer/allocation bounds. A policy change creates a new release identity;
existing datasets must not have their policy edited. The shared pool must have
sufficient CPU, RAM and storage for the admitted profiles. Browser requests and
scientific YAML cannot provide these allocations.

### Working copies, cleanup and physical space

Large native `output/<timestamp>/input` snapshots are made for the first repetition
only. Every repetition has its own `input/options.txt`. After a finished attempt's
container is confirmed removed, the service reclaims its private input copy, temporary
files and the large native snapshot, keeping each `options.txt`, verified CSVs and
logs. This cleanup does not delete the reusable prepared dataset or job history.
Retained datasets/results, uploads, diagnostics, aggregate caches and prepared ZIPs
need separate disk budgets; they are not covered by a running attempt reservation.

For scaled policies, admission and the last check before copying require the full
calculated working allowance to be free on the execution filesystem. An input-size
minimum remains an additional floor. Old fixed policies retain their previous
physical launch checks. Low space waits without consuming an execution attempt.
The executor monitors actual workspace growth and stops an oversized attempt.
These are shared reservations and size checks, **not hard filesystem quotas**.
Native dedicated-storage execution additionally requires the administrator's
[XFS project quota broker and guarded launcher](WORKSPACE_QUOTAS.md).
Provision the dedicated private filesystem and reserve room for all retained data,
images, PostgreSQL, logs and caches as described in [VM.md](VM.md).

### Full-length storage measurement

```bash
cd ~/git/SimPathsWeb/SimPaths
~/simpaths-browser-tests/venv/bin/python deploy/multirun/storage_proof.py \
  --frontend "$HOME/git/JAS-mine/JAS-mine-web" \
  --prepared /tmp/codex-rer/multirun-prepared-50000-20260925 \
  --output "$HOME/simpaths-benchmarks/multirun-storage-$(date +%Y%m%d-%H%M%S)"
```

This uses disposable PostgreSQL and the verified public 50,000-person training
dataset. It runs 2019–2026 with one and three repetitions, one model at a time,
using the new policy. Stop local models first; allow approximately 40 minutes,
6 GiB available RAM and 7.5 GiB free on the temporary-work filesystem. No scientific
JAR/image rebuild or real email delivery is needed. Source inputs are verified
unchanged, and only this proof's stopped containers/workspaces are removed.

The report records once-per-second allocated-byte peaks for the workspace, input
copy, native snapshot and CSVs, plus per-seed output sizes and remaining headroom.
For the same real-model cases with physical enforcement, use the
[native XFS storage proof](WORKSPACE_QUOTAS.md#full-length-real-model-storage-proof).
It adds kernel usage/limit readback and checks the retained limit after cleanup;
the ordinary command above measures sizes with application monitoring.
The [256 MiB/twelve-repetition trial](WORKSPACE_QUOTAS.md#trial-256-mib-per-repetition-twelve-repetitions)
passed with a 5.16 GiB sampled kernel peak under its 7 GiB hard limit. All twelve
seeds and annual output verified in one attempt, with input cleanup and released
capacity. Following this trial, 256 MiB per repetition was adopted for newly
registered releases and the proof commands; existing recorded policies remain
unchanged.
Required annual CSVs, seed mappings and settings are checked by the normal adapter.
It verifies that only the first repetition made a large snapshot and that production
cleanup preserves verified CSVs and every `options.txt`. Evidence contains counts,
hashes and private diagnostics, not copied input datasets or raw CSVs. Sampling can
miss brief peaks; the normal running-workspace monitor stays enabled throughout.
Measure other supported populations, longer horizons/collectors and the intended
production VM before treating these initial settings as calibrated production limits.

The 3 October 2026 measurement passed for both 50,000-person, 2019–2026 cases:

| Repetitions | Working allowance | Sampled workspace peak | Headroom at sampled peak | Retained CSV size |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 4.5 GiB | 2.90 GiB | 1.60 GiB | 230.63 MiB |
| 3 | 5.5 GiB | 3.09 GiB | 2.41 GiB | 691.84 MiB |

Each case completed in one attempt. The three-repetition case used seeds 606,
607 and 608; only the first made a large native input snapshot. Production cleanup
reclaimed both input copies and temporary files while preserving every run's
`options.txt` and verified CSV output. The prepared source was unchanged, and the
proof's containers/workspaces and disposable database were cleaned up.

Evidence: `multirun-storage-20261003-124138/model-proof/report.json` and the matching
outer `report.json` under `$HOME/simpaths-benchmarks`. The per-repetition CSV size
was 230.27–230.93 MiB. This supports the initial 512 MiB term for this tested
profile; the fixed allowance also had substantial sampled headroom. Component
peaks in the report occur independently and must not be added to calculate a
workspace peak. These sampled measurements do not cover other workloads or
replace production filesystem quota acceptance.

## User version selection and experiment additions

The input-preparation form already lists registered releases by their recorded
names, with the selected default first. Preparing new inputs under that release
does not change existing inputs. A newly submitted configuration uses its chosen
prepared dataset's model/runtime, rather than whichever release became the
default most recently. Queued work and retries retain their accepted identities.
SingleRun catalogue changes similarly affect new sessions, not existing ones.

An experiment-addition draft copies the original model release and seed plan.
**Implemented 21 October 2026:** review and final submission both invoke the
model-owned addition validator. It checks every original and incoming
configuration's complete release ID, including when different JARs share a Java
runtime or only defaults/resource policy change. It also checks actual input
provenance from pending preparations or ready receipts; naming the original
release cannot disguise inputs prepared under a different release. New model
reviews/bindings likewise reject a declared release that differs from versioned
input provenance. Earlier signed addition tickets receive the same final check
before any new work is enqueued. Existing submissions and their frozen artifacts
are not rewritten.

Older ready receipts without a full release ID remain usable for additions when
they are the experiment's original inputs. New inputs without an identifiable
release must be prepared under the original release first. Models without an
addition validator cannot offer or accept experiment additions; copying/importing
a separate experiment remains available.

Local validation: 77 model/registry/browser-copy checks, three frontend boundary
checks and six remote-facade checks pass. The disposable PostgreSQL/HTTP proof in `release_proof.py`
also covers pending and ready inputs, changed JARs sharing a runtime,
defaults/policy changes with an unchanged JAR/runtime, rejection of old signed
tickets without creating jobs, and successful original-release additions after
default selection and input publication. The initial native run at
`/tmp-codex/experiment-release-enforcement-20261021-133757` passed all 21 generic
queue/HTTP checks and 151 of 153 release-proof checks. Two new fixtures omitted
the coordinator's `lifecycle.reconcile()` after preparation, so they stopped
before their release assertions; that fixture step is corrected. Both original
reports and cleanup evidence are retained. The corrected native proof at
`/tmp-codex/experiment-release-enforcement-retry-20261021-144117` passed all 153
checks with no failures, errors or skips. Its outer report confirms successful
cleanup. Release enforcement is locally verified; installed-host acceptance
remains part of deployment validation.

Additions use the original full release. Testing a new scientific version creates
a separate experiment. The browser offers operator-approved versions in the new
input-preparation form, with the loaded default selected initially. Availability
is enforced privately at review and final submission, including earlier signed
reviews; changing a browser selection cannot bypass it.

### Live availability controls

Implemented 21 October 2026, independently of immutable bundle identities:

| Operator state | New experiments and input preparation | Additions to an existing experiment | Accepted work and eligible retries |
| --- | --- | --- | --- |
| `available` | Allowed | Original release only | Original frozen release |
| `existing` | Not offered or accepted | Allowed on the original release, including new input preparation in that owned experiment's context | Original frozen release |
| `recovery` | Not offered or accepted | Not accepted | Original frozen release |
| Archived | Not in active registry | Not accepted | Retirement requires no unfinished/recoverable work; explicit restore is required before reuse |

Selecting a different default alone leaves the previous version's availability
unchanged. Restrict it explicitly when appropriate. The current registry default
must remain `available`; select another approved default before restricting it.
Availability changes apply to new requests immediately, without restarting
services or changing accepted jobs. A page already open may show stale choices;
the private service still enforces the current state.

```bash
~/simpaths-browser-tests/venv/bin/python -m deploy.multirun.releases availability \
  --state "$HOME/simpaths-multirun-local" \
  --release RELEASE_ID_FROM_LIST --availability existing
```

Use `--availability recovery` to close future additions and permit reference-aware
retirement, or `available` to approve new work again. Input preparation for an
`existing` release must identify an experiment owned by that user and using that
release. Another user's experiment ID provides no authority. Existing inputs
remain recorded, but cannot be used to start a new experiment under a restricted
release. The experiment-addition form retains its original version even when
that version is absent from the new-work choices.

Registration, restoration and default selection still require an application
restart to load the changed bundle inventory/default. Live availability changes
do not hot-load new model code. A restored release starts as `recovery` and needs
explicit operator approval before new work.

The mutable catalogue is now `simpaths.multirun.releases.v2`. The new reader accepts
v1 without rewriting it on inventory reads; a registry update upgrades the control
metadata. Immutable release manifests, prepared receipts, scientific settings and
database rows are not migrated. Older v1-only hosting code rejects a v2 catalogue.
Rollback therefore requires a v2-compatible application pair or the separately
verified inactive restoration of an older matching state; do not force an older
reader to open the new catalogue.
The read-only `deploy/release_record.py` inventory accepts both formats and records
v2 availability, lifecycle dates and rollback ID. All 26 inventory checks pass,
including invalid v2 metadata and preservation of v1 read-only behavior.

## Retention, image protection and backups

The private runtime checks retirement once an hour, retiring at most one unused
bundle per pass. A release must be `recovery` and continuously unreferenced for
at least 30 days. Being old or non-default is insufficient. The check protects:

- The registry default, its previous default/rollback, the default loaded by the
  running runtime, and the configured operator release.
- Every unfinished or recoverable job, including preparations, queued work and
  retries, across the queue schema.
- Retained prepared datasets. Missing or unverifiable old provenance conservatively
  protects releases sharing that runtime image.
- All versions still `available` or `existing`, so results expiry cannot silently
  end the ability to add configurations to an experiment.

Any reference resets the full grace period. Closing future additions requires the
operator to change the version to `recovery`; there is no automatic expiry of an
otherwise extensible experiment. A separate security response is needed to cancel
accepted work; the `recovery` flag itself preserves accepted execution.

Before removal, the service writes and verifies a compressed recovery ZIP and
receipt under `STATE/releases/retired/`. It validates member names, ordinary-file
types, counts, sizes and hashes, and checks the current source against any reused
archive. Compression is outside the queue lock. A second reference check runs
immediately before catalogue removal; a newly discovered reference cancels the
retirement. Only then is the original bundle removed. Interrupted removal is
completed on a later pass. Hourly cleanup reads small receipts for settled
archives; it does not repeatedly decompress them. Backup and registry fences
prevent conflicting capture or operator mutation.

Inspect or disable this policy live, using the private service identity and its
matching Python environment:

```bash
~/simpaths-browser-tests/venv/bin/python -m deploy.multirun.release_retirement status \
  --state "$HOME/simpaths-multirun-local"
~/simpaths-browser-tests/venv/bin/python -m deploy.multirun.release_retirement policy \
  --state "$HOME/simpaths-multirun-local" --enabled false --grace-days 30
```

Use `--enabled true` to resume. The grace can be increased, but cannot be set below
30 days. Private `release-retirement.json` records the last pass and protection
reasons; `release-retirement-policy.json` stores the live controls. The `sweep`
subcommand runs a checked pass with `JASMINE_BATCH_DSN` and the recorded operator
pool/schema; it still respects the grace, references and backup fence.

List and recover an archived bundle:

```bash
~/simpaths-browser-tests/venv/bin/python -m deploy.multirun.releases archives \
  --state "$HOME/simpaths-multirun-local"
~/simpaths-browser-tests/venv/bin/python -m deploy.multirun.releases restore \
  --state "$HOME/simpaths-multirun-local" --release ARCHIVED_RELEASE_ID
```

Recovery verifies the ZIP and exact restored bundle before atomically registering
it as `recovery`. It does not select it as default, approve new work, launch Java
or install its Docker runtime. Recovery archives have no automatic expiry; retain
them under the project's reproducibility/backup policy.

**Docker image bytes are not automatically deleted.** A runtime can be shared by
multiple MultiRun releases, SingleRun or another project. Bundle retirement does
not establish that those image layers are disposable. Preserve the exact image
IDs recorded in active releases and recovery receipts, including prepared-training
source images. Existing catalogue promotion/retirement commands need explicit
`--keep-image` protection for these IDs; their SingleRun catalogue/rollback checks
cannot discover every MultiRun or archived dependency. Do not run broad image
pruning or delete bundle files to force an upgrade. Any later image reclamation
needs a separately verified image archive and a complete reference check.

Backups must include `releases/`, any legacy `release/`, private prepared datasets
and their scripts, plus the matching PostgreSQL state and existing credentials.
The [backup and restore commands](BACKUP.md) save this complete retained inventory
including retired ZIPs/receipts and live retirement policy, and registered external
prepared inputs, with native PostgreSQL row verification. Archive members are
validated before publishing a backup and when verifying it for restoration.
Restore explicitly relocates prepared locations to a new private state; frozen
model/settings identities stay unchanged. Required Docker image IDs are recorded
and checked at activation, but image bytes need separate protected storage.
Archived runtime IDs remain in their recovery receipts; reusing an archived bundle
also requires its exact runtime to be installed. An unavailable archived runtime
does not prevent restoring unrelated active versions.
`ReleaseRegistry.inventory()` returns the verified default-first inventory without
creating files or upgrading legacy catalogues; operator status and backup reuse
this inventory rather than parse human-readable `list` output.

### Measured storage

The locally qualified 20 October MultiRun bundle occupies 72,147,590 logical
bytes (68.81 MiB), including a 65,452,076-byte JAR and 6,683,146 bytes of defaults.
That bundle is separate from Docker, prepared databases and simulation outputs.
Multiple model JAR releases can reuse one compatible runtime image; release
registration nevertheless copies each bundle's ordinary files.

The 21 October Docker inventory recorded 2.63 GB for the qualified user-data
runtime image and approximately 2.00–3.58 GB per qualified SingleRun image. Those
displayed sizes include shared layers and must not be added as incremental disk
costs. The four exact qualified images together have a verified 2,276,907,132-byte
compressed recovery archive (2.12 GiB); loaded Docker storage has different
accounting and can be substantially larger. Measure unique/reclaimable layers
before retirement. Runtime/base-library changes and prepared-data layers can
cost much more than a new model JAR. Idle retained releases consume storage,
not a running simulation's CPU/RAM allowance.

## Disposable transition proof

The lifecycle/backup proof is:

```bash
cd ~/git/JAS-mine/JAS-mine-web
TMPDIR=/tmp-codex ~/simpaths-browser-tests/venv/bin/python scripts/test_batch_queue.py \
  --proof-only \
  --proof-script "$HOME/git/SimPathsWeb/SimPaths/deploy/multirun/release_lifecycle_proof.py" \
  --proof-requirements "$HOME/git/SimPathsWeb/SimPaths/deploy/multirun/requirements-backup-proof.txt" \
  --output "/tmp-codex/release-lifecycle-$(date +%Y%m%d-%H%M%S)"
```

The first native run at `/tmp-codex/release-lifecycle-native-20261021-152754`
passed all 200 checks with no skips, and its outer report confirms cleanup. It
covers live restrictions, older signed reviews, accepted-job preservation,
same-release additions, 30-day/reference protection, archive recovery and
online/offline backups containing archives. The final archive-safety review adds
regressions for changed source bundles, safe cleanup paths and settled-archive
I/O, live disable/re-enable, and semantic archive verification within backups.
All 109 local checks pass. The final native proof at
`/tmp-codex/release-lifecycle-final-20261021-171303` passed all **205 tests** in
151.883 seconds with zero failures, errors or skips. The outer campaign completed
in about 2 minutes 48 seconds and confirms disposable PostgreSQL cleanup.
Root receipt SHA-256:
`bdefa2629642ec394b2e50f7ebad7ed7db25e0db06e968ca818eca30eb6737b7`.
Its `model-proof/report.json` SHA-256 is
`0715f14f9126064f55c8175afb71d44bf2e5d47c35f819087c429140c05d286b`.
No scientific simulations or real emails were used. These local implementation
checks are complete; installed-host policy and recovery acceptance remain due.

The earlier transition-only proof is also available:

```bash
cd ~/git/JAS-mine/JAS-mine-web
~/simpaths-browser-tests/venv/bin/python scripts/test_batch_queue.py \
  --proof-only \
  --proof-script "$HOME/git/SimPathsWeb/SimPaths/deploy/multirun/release_proof.py" \
  --proof-requirements "$HOME/git/SimPathsWeb/SimPaths/deploy/multirun/requirements.txt"
```

The proof checks registry integrity/recovery, legacy identity, frozen helper/run
script, resource policies and real HTTP/PostgreSQL transitions using fictional
inputs. An old signed review submits after default selection; queued preparation
publishes under the old release; waiting simulations and retries retain that model,
seeds and allocations after reconstruction. New inputs use the new version, mixed
JAR comparisons and another owner's inputs are denied. It launches no scientific
models and sends no real emails. Separate model acceptance is required for each
actual newly built scientific release.

Storage-scaling checks on 3 October: 175 runnable MultiRun cases and the two
JavaScript selection/storage-review checks pass locally. The 23 local skips
require disposable PostgreSQL/container environments. All 99 expanded transition
checks passed without skips in `postgres-queue-20261003-124101/model-proof/report.json`,
including calculated storage, old signed allocations, pending-size increases,
retries and rejection of excessive repetition counts. All 12 generic storage
checks passed in `multirun-storage-20261003-124138/tests.log`, including per-configuration
capacity rejection and signed allocation preservation. Both full-length model
measurements in that latter directory passed, including input-copy reclamation,
preserved options/output and unchanged prepared source. The measured sizes above
support these initial allowances for the tested profile; broader production
calibration remains required.

Initial release-support validation on 3 October 2026: all 85 transition-proof cases passed without skips
in `postgres-queue-20261003-112048/report.json`. The local MultiRun suite also
passed 167 runnable cases; 17 PostgreSQL/container cases require the disposable
database or container environment. The JavaScript dataset/model-selection check
passed separately. These bookkeeping checks do not replace scientific acceptance
of a newly built model.
