<!-- (C) Copyright 2026, by Ross Richardson

Native SimPaths Online VM installation, private storage, recovery and capacity acceptance.

@author ross richardson
-->

# SimPaths Online: UK MultiRun on a VM

Start with the [deployment readiness checklist](../DEPLOYMENT_CHECKLIST.md) for
verified local evidence, outstanding host checks and installation order. This
runbook supplies the detailed commands and configuration referenced there.

## What is prepared

`vm_executor.py` owns the queue, worker, downloads and Visualiser workflow, using
persistent PostgreSQL and emailed sign-in codes. `vm_frontend.py` serves the public
HTTP interface as a different Linux UID with no Docker, database or private-file
access. The services communicate through a bounded authenticated Unix RPC API;
see [privilege separation](PRIVILEGE_SEPARATION.md) for installation and acceptance.
systemd restarts each service after failure or reboot. Closing a user's browser has no effect
on execution. The application adopts surviving model attempts after their leases
expire; it does not create replacement attempts merely because the web process
restarted. An actual VM reboot interrupts model containers: normal recovery decides
whether the job can retry or needs review. Laptop deadline credit is disabled.

The files in [vm/](vm/) are installation templates. No VM/provider has been chosen,
provisioned or modified by adding these files. Real TLS, SMTP delivery, boot/restart,
disk limits, backup restoration and external privacy checks must pass on the chosen
staging VM before public launch. The SingleRun frontend is a separate application
using PostgreSQL as well; it can join the same resource pool as described below.
Do not substitute its Compose template for this MultiRun service.
Use [operator status](OPERATOR.md) to inspect recorded work, shared reservations,
storage, cleanup, notifications and retained releases from the service account.

The optional `[monitoring]` section records bounded background host/MultiRun
CPU, RAM and storage summaries, 80%/90% pressure durations, web-request timings,
supported-bound rejections and queue/recovery history. See
[operational history](OPERATOR.md#operational-history) for scope, enablement,
unknown readings and the focused disposable proof. It requires reviewed batch
migration 022. Existing configurations without the section remain disabled.
Starting resource profiles are independently selected through an immutable
[versioned release policy](RELEASES.md#tested-starting-allocation-profiles);
calibration and selected-host tests must establish their actual allocations.

The optional Visualiser is still the pinned **development levels preview**. It
accepts user-supplied inputs and explicitly imported public training datasets.
Confidential provider derivatives remain ineligible. This preparation does not
choose a disclosure threshold or replace Reese's scientific calculations. Integrate
and test the updated maintained Visualiser release before expanding this scope.

## 1. Install trusted application files

Use distinct native Linux accounts `simpaths-online` (trusted executor) and
`simpaths-web` (public HTTP), following [the account layout](PRIVILEGE_SEPARATION.md).
Install root-managed, reviewed checkouts and configuration at:

```text
/opt/simpaths-online/SimPaths
/opt/simpaths-online/JAS-mine-web
/opt/simpaths-online/venv
/opt/simpaths-online/visualiser/<tested-build>
/etc/simpaths-online/multirun.toml
/etc/simpaths-online/public.toml
/etc/simpaths-online/smtp.env
/etc/simpaths-online/postgres.dsn
```

Only the trusted `simpaths-online` executor account needs `/var/run/docker.sock`.
The public `simpaths-web` account must not have Docker group membership, quota
socket access, database/SMTP credentials or private-state permissions. Docker
access remains a privileged host capability inside the trusted service. Never give
research users host logins or write access to installed code/configuration.

Install Python 3.12+, Docker Engine/Compose, a supported Node 22 release matching
the tested Visualiser toolchain if using the Visualiser, Nginx,
certificate tooling and PostgreSQL client tools. Record the actual package/image
versions in deployment evidence. In a fresh virtual environment install:

```bash
/opt/simpaths-online/venv/bin/python -m pip install --upgrade \
  -r /opt/simpaths-online/JAS-mine-web/requirements-installer.txt
/opt/simpaths-online/venv/bin/python -m pip install \
  -r /opt/simpaths-online/JAS-mine-web/requirements-batch-web.txt \
  -r /opt/simpaths-online/SimPaths/deploy/multirun/requirements.txt
```

The installer file is shared with the frontend Dockerfile and disposable proof
bootstrap. The 20 October pip 26.2.2 / OAuthLib 4.0.0 pair passed isolated native
qualification without upgrading the existing benchmark interpreter. The exact
receipt and scope are in the frontend's `docs/python-runtime-qualification.md`.
Record the resolved
packages from the installed environment and scan them before public launch;
the shared constraints include optional deployment profiles and are not an
installed-package receipt. The 15 October dependency audit identifies an
image-package fixes still requiring qualification; the October 20 Python
qualification does not approve model images or installed-host packages.

Use a reviewed MultiRun JAR and parameter workbooks in the SimPaths checkout,
matching the tested model build. Install the already tested user-input execution
image and all training-snapshot source images; there are no implicit image pulls.
Resolve `model.image` to an immutable installed `sha256:...` image ID. The first
serve creates a private frozen release bundle. Subsequent starts verify all retained
versions and the selected default image. Record source commits, JAR hash,
image IDs, training receipts and the Visualiser build manifest for every release.

Use [retained model releases](RELEASES.md) to register/select a compatible newer
version for new inputs while preserving existing jobs/dataset bindings. Keep
`model.image` consistent with the selected release and retain all older images and
bundles. Do not delete `release/` or repoint an image tag as an upgrade shortcut.

## 2. Provision persistent private storage

Mount a dedicated, finite filesystem/volume at `/srv/simpaths-online/private`,
outside the OS filesystem and all public/static directories. Provisioning or
formatting this volume is an operator task, never an application startup action.
Create the private root and `multirun/` subdirectory with mode **0700**, owned by
`simpaths-online`. Give the account read access to copied public training snapshots
under this root, outside `multirun/`. Keep these paths stable across reboot/updates.
No symlink ancestors or temporary `/tmp` prepared inputs are accepted on this route.

The root contains uploads, prepared inputs, execution/raw output, download and
Visualiser caches, frozen model files and private diagnostics. It is never mapped
by Nginx. The default preflight rejects placing it on the OS filesystem. Setting
`dedicated_storage=false` is only for private staging diagnostics; it does not
provide an enforced storage boundary or establish public readiness.

Distinguish these controls:

| Control | What it bounds |
| --- | --- |
| Dedicated private volume | Physical space the service can consume without filling the OS volume |
| `upload_allowance_gib` | Retained uploads per owner; excludes prepared datasets and outputs |
| Queue `storage_mib` | Admission reservations for active work; not retained-data accounting |
| XFS workspace project quota | Frozen per-attempt hard limit across staged request, work and published preparation files |
| Workspace monitoring | Detects oversized working files and stops the model; not a hard per-attempt quota |
| Download/Visualiser cache caps | Temporary processed-copy budgets with expiration |
| Retention | Release of eligible old files after their warnings and dependency holds |

Before public launch, verify the chosen host's actual filesystem limits and reserve
enough space for all retained data and temporary peaks. Native MultiRun now requires
the administrator quota broker and static model launcher on an XFS `prjquota`
volume. Follow [workspace quota installation and rehearsal](WORKSPACE_QUOTAS.md)
before the normal application preflight; selected-host physical enforcement still
requires acceptance. Polling alone is not a substitute.
PostgreSQL's named volume and Docker image/log storage are on Docker's
data filesystem, so monitor and budget that filesystem separately. Keep backups on
separate protected storage. A storage outage must leave queue/history intact and
send prompt shared-service alerts to the configured administrator. Optional
storage-delay emails can also keep affected users informed as described below.

Install the independent [host capacity monitor](HOST_CAPACITY.md) after the real
mount layout is verified. Its low-priority five-minute metadata checks warn the
administrator at 85% on each configured filesystem, including root, PostgreSQL,
Docker and backup storage. Existing application disk history measures the private
state filesystem; it does not replace these host-wide checks.

After provisioning and reviewing non-job headroom, enable the
[live scheduler storage budget](STORAGE_BUDGET.md) before later filesystem growth.
Its optional follow mode refreshes capacity every 30 seconds without restarting
running jobs; a fixed increase and freeze are also available. The persisted
control overrides only pool storage on future starts. Physical storage changes,
actual free-space checks and per-workspace quota enforcement remain separate.

## 3. Persistent PostgreSQL

Install a root-managed copy of `vm/postgres.compose.yaml` and `postgres-init.sql`
in an operator directory outside the source checkout. Supply a reviewed PostgreSQL
17 image digest in `POSTGRES_IMAGE` and a private password-file path in
`POSTGRES_PASSWORD_FILE` through that directory's protected `.env`. The database
binds only `127.0.0.1:5433`, uses a persistent named volume and restarts independently.
Its first-start SQL creates `simpaths_online` as a separate application role that
owns its database and has no superuser/cluster-management powers. Initialize with
`POSTGRES_USER=postgres`: PostgreSQL 16+ forbids removing superuser status from
the bootstrap role. The generated SCRAM password is assigned to the application
role inside PostgreSQL; the bootstrap role's password is then cleared. Local
socket administration remains available through `postgres`, which cannot
authenticate over password-protected TCP. Initialization SQL applies only to a
fresh volume; replacing this file does not repair an already initialized cluster.

Before installing a new cluster, qualify the production initialization SQL with
an already installed, reviewed PostgreSQL 17 image:

```bash
python3 deploy/acceptance/postgres_roles.py \
  --image sha256:<installed-image-id> \
  --output /private/operator-evidence/postgres-roles-<unique-name>
```

The proof creates a uniquely named, network-isolated container with memory-backed
data, then removes it. It checks application ownership and restricted attributes,
schema read/write, rejection of an incorrect password, and rejection of TCP
administrator login using the application credential. It pulls no images and
does not contact an existing database. Native installation acceptance must also
check the real volume, loopback binding, container replacement and backup/restore.

```bash
docker compose -f postgres.compose.yaml config --quiet
docker compose -f postgres.compose.yaml up -d
```

Never use `down -v`, image pruning or an empty replacement database during routine
updates. Inspect readiness and role privileges before starting the web service.
Existing nonempty database volumes require an explicit operator migration; startup
does not overwrite their credentials or privileges.

Create `/etc/simpaths-online/postgres.dsn` as one line, mode **0600**, owned by the
service user. Its content is a PostgreSQL URI or libpq connection string with
database/user/password and the loopback port. Do not put it in Git, command arguments
or screenshots. Remote PostgreSQL requires `sslmode=verify-full` and trusted CA/host
configuration; absent/multi-host or insecure remote connections are rejected.

The stable session secret is generated privately under `multirun/session-secret`.
Keep it across restarts and include it in protected backups. Deleting it invalidates
browser sessions and changes signed review identities; it is not a cleanup target.

## 4. Configure origin, budgets and email

Copy `vm/multirun.toml.example` to `/etc/simpaths-online/multirun.toml` and replace
the domain/image/path values. Run `check` first; it validates configuration without
contacting Docker, PostgreSQL or SMTP, and creates no files:

```bash
cd /opt/simpaths-online/SimPaths
/opt/simpaths-online/venv/bin/python -m deploy.multirun.vm_web check \
  --config /etc/simpaths-online/multirun.toml
```

Unknown settings, HTTP origins, mutable image tags, unsafe paths, invalid quotas
and incompatible retention/email settings are rejected. The example pool admits
one 50k model job plus the default Visualiser processor. It is a conservative staging
allocation, **not** measured production sizing. Leave host/Python/PostgreSQL/cache
overhead outside the pool. For MultiRun-only hosting, these settings cover model
jobs and Visualiser processing. When SingleRun shares the host, give the pool the
total workload budget and configure the interactive frontend with the same
database plus `VM_SHARED_POOL_ID=simpaths-online` and
`VM_SHARED_BATCH_SCHEMA=jasmine_batch`, using its separate `jasmine_vm` schema.
The application role must have the schema/table permissions documented in
`JAS-mine-web/docs/vm-postgresql.md`.

Optional `[pool]` settings `hold_cpu_millis`, `hold_memory_mib` and
`hold_storage_mib` preserve interactive headroom even when no SingleRun session
is open. Raise the total budget accordingly: enough capacity must remain after
holdback for a model and any required processor. Actual interactive allocations
occupying that headroom are counted once. SingleRun admission, batch claims and
Visualiser processors take the same PostgreSQL pool-row lock; allocation and
session insertion/removal commit together. Stopping or failed cleanup keeps the
reservation until workload removal is confirmed. Idle polling does not lock the
common pool.

Optional [idle SingleRun CPU loans](IDLE_INTERACTIVE_CPU.md) let the private
dispatcher boost running adaptive simulations without admitting extra jobs.
SingleRun RAM/storage stay protected. Launch admission waits for verified live
CPU reductions; uncertain quota replies retain their larger reservations. Batch
migration 033 and matching host application code are required. The throughput
candidate enables this setting; general defaults keep it disabled.

Drain SingleRun, including owned orphans, before first joining the pool. Its
binding is stored durably so a missing environment setting cannot bypass common
admission later. The standalone local SingleRun bootstrap creates a different
database and therefore does not join automatically. If the services deliberately
use separate pools/databases on one host, partition CPU/RAM/disk explicitly.
Common bookkeeping is not a hard disk quota or a production capacity measurement.

Limits default to 100 configurations, 12 repetitions, 110 unfinished jobs per user,
220 per pool, 4 GiB retained uploads and a 10 GiB prepared-download cache. Runtime
is 15 minutes setup plus 60 minutes per repetition, with three times that cumulative
budget across at most three attempts. Existing jobs keep their frozen runtime.
Queue allowance changes use the existing operator update path. Resource capacities
and execution concurrency of an existing pool cannot silently change: mismatched
settings fail startup. Choose them during isolated staging; later changes need a
reviewed pool transition that preserves accepted jobs/history.

### Automatic resource recovery

The testing policy retains 25% storage steps and a 2-times-original ceiling.
The multiplier also accepts finite decimals in 1–4, for example 1.3. Existing
integer submissions keep their original frozen limits. See
[performance review](PERFORMANCE_REVIEW.md) for measurement, administrator alerts
and live controls before revising those defaults.

This is an operator opt-in for **newly reviewed simulation configurations**:
set `[recovery] enabled = true` in the TOML configuration, or append
`--resource-recovery` to the local launcher. Existing submissions and preparations
keep their original behavior. Install the updated quota broker before enabling
recovery on dedicated storage; startup checks that it supports growth and records
its maximum byte allowance in each review. This adds queue migration 021; retain
a matching backup before upgrading an existing installation. Older application
code will reject the newer schema rather than silently perform a code-only rollback.

Initial model allocations stay unchanged: 2 GiB heap/4 GiB container for up to
20,000 people, 3 GiB heap/5 GiB container above that, and the retained release's
working-storage policy. Recovery defaults are provisional operator settings:

- Check pressure every 10 seconds at an 85% threshold. Linux container memory
  readings subtract inactive file cache, so cached output alone does not grant RAM.
- Grow working storage by 25%, up to twice its initial allowance, also bounded by
  the pool and broker ceilings recorded at review. Production changes increase the
  **same XFS project quota**; local preview without a broker changes its monitored
  allowance and makes no claim of kernel enforcement.
- Grow container RAM by 1 GiB, up to 8 GiB. Keep swap disabled. A running JVM's
  heap maximum stays fixed; only a new attempt can receive a larger heap.
- Confirmed byte-quota exhaustion, container OOM and JVM heap exhaustion can
  schedule a larger attempt for the affected resource. Heap retries add 1 GiB,
  up to 4 GiB, and preserve the original native/off-heap headroom in the container.
  Ordinary model/input errors, uncertain exits and time limits do not receive
  resource increases. Unavailable capacity may delay admission; it does not spend
  another attempt or execution time. Cancellation, permissions, the automatic
  retry switch, the original three-attempt cap and cumulative time budget still apply.
  A running model waiting for a live increase continues under its current limit
  and original deadline; that execution time still counts.

CSV write failures can be logged without making Java exit unsuccessfully. Output
validation still rejects missing or incomplete results. A storage retry in that
case requires the private write-error diagnostic, kernel byte-quota exhaustion,
available inodes and filesystem headroom; the log alone cannot grant more storage.
A zero exit with fully verified results remains successful.

The database reserves each increase before Docker/the broker applies it. A lost
reply retains that reservation; a replacement worker reconciles the original
container and exact increase. It does not launch another model. Job status records
growth/waits/retries and limits reached; owner and operator notices use the existing
opt-in sender, contain no raw output/diagnostics and are deduplicated. Disabled
mail delivery records incidents only. Backup/restore preserves confirmed enlarged
quotas; a live restore omits running output and aborts external changes in its
inactive copy, while retaining confirmed allocations for permitted retries.

The ceilings do not provision physical capacity. In particular, the existing
5 GiB local pool cannot expand a 5 GiB model container. The staging template's
6 GiB pool permits only the available increase, shared with other work. Size the
pool and broker ceilings explicitly during staging and leave host/database/web
headroom outside them. Representative 50,000-person and larger-population
calibration is still needed before changing initial heap/RAM defaults.

Native recovery checks use fictional models:

```bash
cd ~/git/JAS-mine/JAS-mine-web
~/simpaths-browser-tests/venv/bin/python scripts/test_batch_queue.py \
  --test-pattern test_resource_recovery.py test_resource_recovery_docker.py \
  --docker-tests --docker-java-test-image simpaths-interactive:uk-user-data
```

The Java fixture triggers real heap exhaustion; the Docker fixture separately
triggers container OOM, live growth and lost-response reconciliation. The small
administrator-run [XFS rehearsal](WORKSPACE_QUOTAS.md) additionally verifies
live quota growth across lost replies and broker/worker restarts, then restores
the enlarged quota on a separate disposable filesystem. It also checks a logged
write failure with a zero exit, invalid output and a larger-storage retry. These
check recovery mechanics; they do not establish suitable scientific workload sizes
for a VM.

#### Research workload calibration

Matteo's October 2026 planning target is **100,000 initial people, 2019–2070,
provisionally ten seed repetitions per configuration and up to four concurrent
users**. User count and simultaneous configuration count are different: each
configuration runs its repetitions sequentially, while several configurations can
run at once when the pool permits. The older 50,000-person/eight-year measurements
do not establish resources for this target.

Start with one repetition using the private calibration driver:

```bash
cd ~/git/SimPathsWeb/SimPaths &&
research_stamp="$(date +%Y%m%d-%H%M%S)" &&
TMPDIR=/tmp-codex PIP_DEFAULT_TIMEOUT=60 \
  ~/simpaths-browser-tests/venv/bin/python deploy/multirun/research_calibration.py \
    --frontend "$HOME/git/JAS-mine/JAS-mine-web" \
    --prepare "/tmp-codex/research-prepared-100000-$research_stamp" \
    --output "/tmp-codex/research-100000-2070-$research_stamp"
```

Stop other simulations first. This requires **9 GiB available RAM and 15 GiB free
on the chosen execution/evidence filesystem**. Space is checked again after
preparation, once its large loading-check copy has been removed. Keep `/tmp-codex`
private to the operator; these persistent files survive a laptop restart. Normal
user Docker access, Java/Javac, the browser test environment and loopback sockets
are required. No administrator command or model image rebuild is needed.

The preparation freezes the current `multirun.jar` and supplied public training
inputs, builds the requested population without running annual events, and verifies
that a fresh JVM reuses the same processed population and actual counts. Source
workbooks are copied, never edited. The new calibration receipt is deliberately
rejected by normal service adapters; it is not registered in a running service.
Use `--prepared PATH/package` for later trials of those exact frozen inputs.

The first trial uses explicit **test settings**: a 4 GiB Java heap, 5 GiB initial
container, up to 7 GiB container RAM, up to 6 GiB heap on resource-specific retries,
a 12 GiB monitored workspace ceiling, and 15 minutes setup plus four hours per
repetition. At most three attempts share the original cumulative budget.
Live growth uses the usual 85% pressure threshold. Storage is monitored by the
application in this driver, not enforced by an XFS project quota; the separate
native quota proofs remain the evidence for kernel enforcement. These values are
calibration ceilings, not new service defaults or measurements of actual demand.

The report records the image, frozen JAR/input/helper identities, original seeds
and full configuration, per-attempt heap/GC/cgroup/working-memory measurements,
sampled workspace peak, output bytes, model initialisation timers and container
lifetime. It verifies all **52 annual years**, PostgreSQL repetition hashes,
browser status and other-owner denial, confirmed container removal and released
reservations. Numeric telemetry and build timers are collected incrementally so
Docker log rotation cannot silently remove measurements. Peaks remain sampled;
the sampling interval is recorded and differs from the two-second recovery proof.

The disposable database and scratch/input copies are removed after confirmed
termination. Verified scientific output and its checksum manifest remain under
the evidence directory's `model-proof/retained-output`, ready for aggregation
calibration. Failed reports retain diagnostics; uncertain termination retains its
execution workspace and never declares cleanup successful. Sign-in codes stay in
memory and no emails are sent. Existing releases, jobs, cookies and secrets are
unaffected.

If a completed trial retained scratch because its final cleanup check failed,
use `--finish-cleanup EVIDENCE_DIRECTORY --prepared PREPARATION_DIRECTORY/package`.
This requires the original successful output/reservation checks and confirmed
native test-database removal. Under the dispatcher lock it checks the original
container identities against fresh Docker absence, revalidates the frozen inputs,
all annual CSVs, options and hashes, preserves the removal journals, and removes
only that trial's matched private scratch directory. It runs no simulation or new
database and leaves the original reports unchanged; its new result is
`model-proof/cleanup-verification.json`. Uncertain removal or changed files block
cleanup. This also handles the first calibration's final check, which attempted
executor inspection after the worker had released its dispatcher lock.

The first native trial (9–10 October 2026, seed 606) completed 100,000 people
through 2070 in one attempt with a **4 GiB heap and 5 GiB container**, without
resource growth. Container lifetime including staging, initialisation and
simulation was 5,545 seconds (92.4 minutes); the model's initialisation timer was
116.8 seconds. Sampled working RAM peaked at **3.79 GiB**, sampled heap at
3.20 GiB, and workspace at **5.84 GiB**. Retained output is **3.46 GiB**.
The 539 measured owner status requests all returned 200; no browser errors were
recorded. Scientific completion and original hashes passed. Native follow-up
cleanup also passed on 10 October: fresh container removal and retained annual
output/seed/hash checks were confirmed, private scratch was reclaimed, and no
simulation was repeated. Evidence is
`/tmp-codex/research-100000-2070-20261009-232734/model-proof/cleanup-verification.json`;
the original failed reports remain unchanged. An independent retained-file check also verified the
frozen inputs, all 52 annual CSV years, options and original repetition hashes;
all 54 focused cleanup/calibration regressions pass without skips. This workload
needs new storage measurements/settings:
the old 256 MiB per-repetition increment is not established for 52 annual years
and 100,000 people. The later two-seed measurement is recorded below; ten-seed
demand and four-user concurrency still need testing.

The matching alternative completed on 10 October using the same prepared inputs
and seed 606, changing only `savingRate` from 0.056 to 0.04. It finished all 52 years
on its first attempt, with no resource growth, a **3.91 GiB sampled working-RAM
peak**, **3.32 GiB sampled heap**, **5.84 GiB sampled workspace**, and **3.46 GiB
retained output**. Container lifetime was 5,934.9 seconds (98.9 minutes); model
initialisation was 106.9 seconds. Hashes, original settings, reclaimed input copies,
container removal and released reservations passed. Native evidence is
`/tmp-codex/research-alternative-100000-2070-20261010-092207/model-proof/report.json`.

The baseline's **two-repetition test passed on 11 October**, using seeds 606 and
607 sequentially in one attempt. Retained output is **6.93 GiB** and the sampled
workspace peak is **9.30 GiB** under the 12 GiB trial allowance. The second seed
made no extra large input snapshot. The container grew automatically from
**5 to 6 GiB** during the second repetition, with the same JVM and **4 GiB maximum
heap**. Sampled working RAM peaked at **4.39 GiB** and sampled heap at **3.66 GiB**.
Container lifetime was 3 hours 9 minutes; proof time including verification was
3 hours 21 minutes. All 1,097 measured status requests returned 200, no browser
errors were recorded, and output/options/hash checks and container/database/
reservation cleanup passed. All 38 worker/resource-recovery database regressions
also passed. This supports the separate long-workload storage candidate; it
does not establish ten-repetition capacity, kernel workspace enforcement or
four-user hosted concurrency. See
[the native report](/tmp-codex/research-storage-audit-20261010-two-seed-trial/model-proof/report.json)
and [storage measurements](RESEARCH_STORAGE.md#completed-two-repetition-test--11-october-2026).

The original one-seed baseline and alternative outputs were archived losslessly
to make room for this test. Their reports and manifests remain unchanged; follow
[the restoration instructions](/tmp-codex/storage-cleanup-20261010/README.md)
before using the original comparison commands again. The new two-seed output
is retained uncompressed for its storage audit.

Use `research_comparison.py` to compare these retained runs without rerunning
either model. Its `--baseline` and `--alternative` arguments take the enclosing
native evidence directories, not raw CSV paths. It verifies completion, frozen
inputs/settings/seeds and every retained file hash. The baseline's separately
confirmed cleanup receipt is accepted only when it matches its original report.
The browser proof imports these completion receipts into disposable Results. A
trusted, read-only fixture catalogue maps the verified completion to its original
files; the normal backend reads them directly without links or a second microdata
copy. Identity, repetition and file hashes still pass the production checks.
Cleanup removes only fixture identities/cache and the temporary database.
Original output and reports remain intact; no emails are sent.

The full native browser proof **passed on 10 October**:
`/tmp-codex/research-comparison-20261010-144946/model-proof/report.json` and its
enclosing report both confirm cleanup. Real Chromium drew all 52 annual years,
exported named levels and seed-paired impacts, switched the scenario and reloaded
the same checksum-verified publication. Both complete authenticated HTTP responses
contained 130,174,693 bytes (**124.1 MiB**) of aggregates and seed metadata;
anonymous and second-owner reads were denied, as were provider raw downloads.
No browser or response-capture errors occurred. Original output hashes remained
unchanged and neither model was rerun. The complete proof took 962.3 seconds
(16.0 minutes), including processing, browser checks and cleanup; this is not
simulation runtime or a measurement of individual chart-response latency.

The first native comparison stopped because its hard-link fixture conflicted
with the production reader's deliberate rejection of multiply linked files.
That guard remains unchanged. The fixture now reads the originals, and failure
cleanup closes Chromium before stopping Playwright and saves the failed status
without replacing the original error. The failed evidence remains at
`/tmp-codex/research-comparison-20261010-121420/report.json`.
A second native run of the corrected fixture is recorded at
`/tmp-codex/research-comparison-20261010-132011/model-proof/report.json`.
That run reached ready and passed the real Chromium charts, all 52 annual years,
named level/paired CSV exports and scenario toggles. Source hashes and cleanup
also passed. It then failed because Chromium had evicted the large response body
from its developer-tools cache; the test could not save its network evidence.
Laptop sleep was reported, so this run is not timing evidence.

The proof now records one bounded successful HTTP response as the application
sends it, forwards all response messages unchanged and checksums the refreshed
response. Browser event callbacks record only URLs/statuses and never retrieve
bodies from the inspector cache. Denied and unrelated bodies/cookies are not
saved, and interrupted or oversized captures cannot become completed evidence.
This is test instrumentation only; application, authentication, cookies and
scientific calculations are unchanged. The subsequent full native proof above
verifies this capture together with browser transport and permissions.
The capture also passes a local streaming/repeat check with the complete
141,658,767-byte aggregate payload and matching hashes, without inspector storage:
`/tmp-codex/research-response-capture-20261010/report.json`. This checks the capture,
not native browser transport or permissions.

Large Person/BenefitUnit CSVs are read one complete annual block at a time and
passed to the **unchanged pinned Visualiser calculations**. Small outputs retain
their existing parser path. Annual blocks have explicit 128 MiB/500,000-record
limits; missing/mismatched or repeated year blocks fail before publication. Local
parity checks cover original row order, benefit-unit joins, paired calculations,
suppression and confidence intervals. The 2.8 GB Person.csv from this calibration
cannot be loaded as one JavaScript string.

This private comparison uses a 2 GiB Node processing budget, 3 GiB processing
reservation/helper ceiling, 96 MiB per published series, 256 MiB per comparison,
200,000 rows per series, 400,000 combined rows, and a 768 MiB cache. All budgets
are recorded in the processing identity and checksum-verified on later reads.
HTTP clients cannot select budgets or widen the fixed aggregate-only schema.
**Normal service publication limits remain 16 MiB/64 MiB and
50,000/200,000 rows.** These larger private budgets require measurement before
adoption in a deployment. One matched seed supports policy comparison; it cannot
estimate uncertainty across repetitions. Upstream one-seed zero-width intervals
are retained, pending scientific guidance.

Run the full retained-output browser proof with the reviewed selected-chart build
containing the annual reader:

```bash
cd ~/git/SimPathsWeb/SimPaths &&
TMPDIR=/tmp-codex PIP_DEFAULT_TIMEOUT=60 \
  ~/simpaths-browser-tests/venv/bin/python deploy/multirun/research_comparison.py \
    --frontend "$HOME/git/JAS-mine/JAS-mine-web" \
    --prepared /tmp-codex/research-prepared-100000-20261009-232734/package \
    --baseline /tmp-codex/research-100000-2070-20261009-232734 \
    --alternative /tmp-codex/research-alternative-100000-2070-20261010-092207 \
    --build /tmp-codex/visualiser-build-20261010-selective-e \
    --output "/tmp-codex/research-comparison-selective-$(date +%Y%m%d-%H%M%S)"
```

It needs 2 GiB free for bounded aggregate evidence and disposable dependencies,
not another simulation workspace. It checks real charts, all 52 years, names,
scenario toggles, level/paired CSV exports, refresh, anonymous/other-owner denials
and continued denial of provider raw downloads. `--dry-run` shows the plan without
running services. `--aggregate-only` checks the native server calculations and
delivered schema without PostgreSQL or a browser; it does not replace the browser
proof. The full comparison/browser proof has passed for these two retained runs.
The selected-chart version also passed in
[`research-comparison-selective-20261010-194701`](/tmp-codex/research-comparison-selective-20261010-194701/model-proof/report.json):
the initial catalogue/chart requests totalled 244.4 KiB, replacing the previous
124.1 MiB full response. All captured aggregate responses across navigation and
refresh totalled 606.2 KiB; native level, paired-impact and baseline-only CSV
exports match the earlier full-data exports byte-for-byte. Browser/capture errors
are empty; original outputs, permissions and cleanup are verified without model
reruns. The proof's 861.635-second total includes fresh aggregation and verification,
not just chart loading. See [VISUALISER.md](VISUALISER.md) for delivery/cache bounds.

The read-only server calculation passed on 10 October in **548.5 seconds
(9.1 minutes)**. It produced 135,095 baseline and 135,017 alternative aggregate
rows, covering every year from 2019 through 2070. There are 134,906 matched-seed
aggregate cells, including 123,839 nonzero differences. The encoded publication is
**135.1 MiB**; the compact HTTP representation in the passing native browser proof
is **124.1 MiB**. This is still a substantial payload, so selected-host tests must
measure preparation and browser performance over representative connections.
All output and original evidence hashes remained unchanged. Evidence:
`/tmp-codex/research-comparison-aggregation-20261010/report.json`. Local validation
passes 57 Python research/backend cases and 25 publication/helper/file-guard
cases without skips. The five Node annual-buffering parity/boundary cases and
compiled-application boot check also pass. A further in-process DOM check loads
all 270,112 real aggregate rows into the unmodified compiled application and
verifies charts, level/paired CSV exports and a scenario toggle. It is not a
native Chromium or transport check. Evidence:
`/tmp-codex/research-comparison-checks-20261010/full-bundle-clean-check.json`.
These checks do not yet establish hosted performance, ten-repetition capacity
or four-user concurrency.

`--population`, `--end-year`, `--repetitions`, memory/storage settings and runtime
settings are explicit operator calibration options. `--dry-run` shows the plan
without launching anything. The driver rejects plans exceeding its 48-hour proof
deadline; a later ten-repetition measurement may use `--max-attempts 1` after the
one-run results establish adequate starting resources. Baseline/alternative
aggregation and browser charts have passed, as has two-seed output growth. The
[retained-output audit and research storage trial](RESEARCH_STORAGE.md) prepare
a separate 4 GiB fixed + 4 GiB-per-repetition candidate for the measured long
workload; the existing 256 MiB increment stays unchanged for the earlier workload.
The completed two-seed trial required 15 GiB free and 9 GiB available RAM. Choose
the final repetition policy and measure four-user concurrency on the intended VM
before widening service population/year limits or confirming hosting capacity.

#### Real-model resource calibration and recovery rehearsal

Use the prepared public 50,000-person dataset containing shared memory monitoring.
This runs one model at a time in a disposable database and private execution root;
existing launchers, releases, datasets, secrets and cookies are not changed:

```bash
cd ~/git/SimPathsWeb/SimPaths
~/simpaths-browser-tests/venv/bin/python deploy/multirun/resource_recovery_proof.py \
  --frontend "$HOME/git/JAS-mine/JAS-mine-web" \
  --prepared /tmp/codex-rer/multirun-prepared-50000-monitoring-20261005-190619
```

Stop other simulations first. The preflight requires 8 GiB available RAM and
11 GiB free on the temporary-work filesystem; evidence is small and normally goes
to `~/simpaths-benchmarks/resource-model-*`. No new model image or prepared data is
built. Four cases use 2019–2026, one repetition and seed 606:

- `control`: current 3 GiB heap / 5 GiB container.
- `heap-trial`: proposed 4 GiB heap / 5 GiB container, with container growth
  disabled for an interpretable measurement of this starting size.
- `heap-retry`: a deliberately small 512 MiB heap, increased only through automatic
  resource recovery and the original three-attempt/time budget.
- `live-growth`: current 3 GiB heap / 5 GiB container, with a **test-only 50%**
  pressure threshold and 7 GiB RAM ceiling so normal scientific work exercises
  live memory/storage increases. This does not change the 85% service default.

Select a subset with `--cases control heap-trial`, or `--cases heap-retry
live-growth`. Each completed case verifies the original settings and seed, both
required annual outputs for all eight years, durable output hashes, released
reservations and preserved input-copy cleanup. Real browser authentication and
My Jobs notices are checked against the production routes; another owner cannot
read those statuses. Earlier completed output is revalidated after subsequent
recovery. No email is sent.

A private test entry wrapper calls the unchanged MultiRun main method. It samples
the packaged shared monitor and JVM counters every two seconds, without forced
garbage collection, scientific controls or additional memory load. Reports separate
heap used/committed/maximum, non-heap use, garbage-collection time, raw cgroup use,
inactive file cache and working memory. Cgroup peak is recorded where available;
the JVM and working-memory peaks remain sampled observations. Each attempt must
retain its container/PID, and observed heap/container limits must match its
recorded allocations. The compiled probe and runner overlay are test artifacts,
not modifications to the model JAR or a registered release.

The first calibration on 6 October 2026 completed and verified both starting
allocations, each with one full 50,000-person run, seed 606 and all eight annual
years. Each used a 5 GiB container and the standard 4.25 GiB working-storage
allowance. This first run sampled every second; later runs use two seconds:

| Maximum heap | Sampled heap-used peak | Sampled working-RAM peak | Sampled workspace peak | Recorded GC time |
| ---: | ---: | ---: | ---: | ---: |
| 3 GiB | 2.66 GiB | 3.33 GiB | 2.90 GiB | 32.2 seconds |
| 4 GiB | 2.97 GiB | 3.61 GiB | 2.90 GiB | 28.3 seconds |

The raw cgroup peak reached 5 GiB in both cases, including reclaimable file cache.
It does not mean the model required 5 GiB of working RAM. These are single trials,
not evidence of a general speed improvement or a guarantee for other workloads.
Initial service heaps remain unchanged. The private
[calibration report](/tmp/codex-rer/resource-model-20261006-a/model-proof/report.json)
records both verified cases and confirmed cleanup. Its enclosing run is marked
failed because the harness attempted to recreate its progress file after the
second case; progress updates now replace that file atomically. Two transient
HTTP database-connection timeouts were logged during the first case's final
verification, so this run does not establish error-free polling under validation
load. Browser authentication, owned status, output verification and cleanup passed.

The deliberately small-heap case confirmed a real `Java heap space` exhaustion
at 512 MiB. Automatic recovery completed the next attempt with a 1.5 GiB heap
and 6 GiB container, retaining seed 606, the frozen settings and original budgets.
Its [private report](/tmp/codex-rer/resource-model-20261006-c/model-proof/report.json)
records both outcomes and verified annual output. The enclosing run failed after
verification because the harness omitted the failed-attempt diagnostic retirement
step. It now runs both production retirement steps. A separate
[native cleanup regression](/tmp/codex-rer/resource-retirement-20261006-a/model-proof/report.json)
passed: failed/successful containers are removed, bounded diagnostics and completed
output survive, repeated retirement is safe and progress updates replace the file.
One transient HTTP database-connection timeout also occurred during this small-heap
case's final verification. This fixture demonstrates recovery; it does not recommend
1.5 GiB as the normal scientific heap or certify validation-time responsiveness.

The corrected [live-growth run](/tmp/codex-rer/resource-model-20261006-d/report.json)
and [model report](/tmp/codex-rer/resource-model-20261006-d/model-proof/report.json)
both passed with confirmed cleanup and unchanged prepared inputs/model. The same
container and JVM PID completed in one attempt as container RAM increased from
5 to 6 to 7 GiB; the heap maximum stayed at 3 GiB. Application-monitored storage
increased from 4.25 to 5.3125 to 6.640625 GiB. Sampled working-RAM/workspace peaks
were 3.28/2.90 GiB. Original seed/settings, all eight annual years, durable hashes,
browser notices, other-owner denial, input-copy reclamation and settled capacity
were verified. The test-only 50% threshold exercises growth before the normal
85% threshold is reached; it does not establish that this workload needs 7 GiB RAM.
Physical XFS growth under this real workload passed in the subsequent native
stage described below.

The ordinary command checks application-monitored storage growth. For physical
XFS growth with the same real workload, use the existing administrator fixture:

```bash
cd ~/git/SimPathsWeb/SimPaths
sudo -- /usr/bin/python3 deploy/multirun/quota_rehearsal.py \
  --frontend "$HOME/git/JAS-mine/JAS-mine-web" \
  --python "$HOME/simpaths-browser-tests/venv/bin/python" \
  --prepared /tmp/codex-rer/multirun-prepared-50000-monitoring-20261005-190619 \
  --repetitions 1 --resource-recovery \
  --output "$HOME/simpaths-benchmarks/resource-model-xfs-$(date +%Y%m%d-%H%M%S)"
```

This uses one newly created 12 GiB regular loop-image file, requiring 14 GiB
temporary free space. It mounts/formats only that disposable image and runs the
model unprivileged. The initial limit is 4.25 GiB, with an 8.5 GiB frozen storage
ceiling; kernel readback must confirm growth of the same project. It installs no
service and cleans up its own broker, mount and models. Existing small native
fixtures separately test actual storage/container exhaustion, lost replies and
restart reconciliation; this real-model stage tests growth under scientific load.

The native run `resource-model-xfs-20261006-104316` passed all 32 storage/worker
checks and the real-model workflow. Its
[filesystem wrapper](/home/rer/simpaths-benchmarks/resource-model-xfs-20261006-104316/report.json),
[database driver](/home/rer/simpaths-benchmarks/resource-model-xfs-20261006-104316/postgres-proof/report.json)
and [model report](/home/rer/simpaths-benchmarks/resource-model-xfs-20261006-104316/postgres-proof/model-proof/report.json)
all confirm success and cleanup. Kernel readback verified the same XFS project
as its limit increased from 4.25 to 5.3125 to 6.640625 GiB. Container RAM grew
from 5 to 6 GiB, while the 3 GiB maximum heap, container and JVM PID stayed
unchanged. One attempt completed all eight annual years with original seed 606,
settings and verified hashes. Browser notices/owner denial, source preservation,
input-copy reclamation, container removal and released capacity passed.
Sampled working-RAM peak was 2.70 GiB; sampled workspace/kernel-accounted storage
peaks were 2.91 GiB. The deliberately lower 50% threshold exercised proactive
growth; these measurements do not mean this workload needs the enlarged limits.

Require success and confirmed cleanup in the wrapper and model reports. These
local public-data measurements do not cover other populations, collector settings,
concurrent users or an eventual VM. Calibrate those before changing service
allocations or enabling recovery for users.

### Output verification and database responsiveness

The earlier final-verification errors were investigated on 6 October 2026. The
first calibration's PostgreSQL log records one authentication handshake timeout;
the inspected logs do not show a database crash or exhausted connection limit.
A focused reproduction found that parsing large CSV files in the application
process delayed HTTP polling and the worker's renewal thread. With the shortest
permitted five-second lease, verification failed because that lease expired.

`queue_adapter.validate_outputs` now runs the same CSV header, row, annual-year
and shared-run checks in a separate private Python helper process. It reads only
the trusted output files and returns a small success/error response; no CSV rows
or private paths are returned to the browser. Settings/seed checks, output hashes,
scientific calculations, permissions, database timeouts and normal lease settings
are unchanged. This is hosting-side Python code; no model JAR rebuild is required.

The [failed reproduction](/tmp/codex-rer/connection-investigation-20261006/run-b/model-proof/report.json)
and [first passing check](/tmp/codex-rer/connection-investigation-20261006/run-c/model-proof/report.json)
used 280 MiB of fictional CSV files, three concurrent owner polling threads,
one denied owner and the production renewal code:

| During CSV verification | Before isolation | After isolation |
| --- | ---: | ---: |
| Slowest HTTP response | 8,499 ms | 278 ms |
| Slowest database connection | 2,398 ms | 101 ms |
| Slowest heartbeat | 4,485 ms | 152 ms |
| Five-second lease | Expired | Preserved |

These are local observations, not deployment latency guarantees. The before
case stopped when renewal failed; the fixed case completed all three validation
passes. The maintained [proof](/tmp/codex-rer/connection-investigation-20261006/run-e/model-proof/report.json)
and [driver report](/tmp/codex-rer/connection-investigation-20261006/run-e/report.json)
also passed with cleanup. During verification it recorded 763 expected HTTP
responses, no connection/HTTP/renewal errors, a 204 ms maximum HTTP response
and a 50 ms maximum heartbeat. The original attempt/generation, seed, frozen
settings/policy, repeatable hashes, owner denial and released capacity passed.
All 22 local parser/adapter checks and 32 database worker/storage checks passed.

Repeat this focused check using disposable PostgreSQL and fictional files:

```bash
cd ~/git/JAS-mine/JAS-mine-web
~/simpaths-browser-tests/venv/bin/python scripts/test_batch_queue.py \
  --proof-only \
  --proof-script "$HOME/git/SimPathsWeb/SimPaths/deploy/multirun/database_response_proof.py" \
  --proof-requirements "$HOME/git/SimPathsWeb/SimPaths/deploy/multirun/requirements.txt"
```

The exact earlier handshake timeout was not reproduced. Thread delays are a
plausible contributor, rather than a proven explanation of that rare error.
Check final verification with representative scientific output and concurrent
users on the selected host, retaining private timestamped HTTP/PostgreSQL logs
if a connection error recurs. Passing fictional checks do not replace that test.

### Background work and heartbeats

The follow-up audit measured 120,000 fictional aggregate rows (39 MB) with a
20 ms scheduling probe. Parsing, validation and JSON encoding in the application
process produced 392–538 ms scheduling gaps; SHA-256 hashing did not. This
[audit](/tmp/codex-rer/background-audit-20261006-a/report.json) measured thread
scheduling, not HTTP/database failures or an expired lease.

Large Visualiser parsing, the existing publication/privacy checks and JSON
response encoding now run in private Python helpers. The SimPaths backend leaves
Node's calculated aggregate rows in private files rather than parsing them in
the server. Publication keeps its existing processing reservation, source locks,
deadline and cancellation checks. Authenticated reads validate the recorded hash
and data in a helper, then recheck permissions before returning encoded bytes.
The scientific Node calculations, suppression rules, aggregate formats, legacy
ready links and model execution budgets are unchanged.

One cached-read helper is allowed per execution root. An inherited lock and an
independent timeout preserve that bound across a frontend crash; a competing
request gets a controlled busy response after at most 0.5 seconds of waiting.
Read helpers have the configured Visualiser address-space limit and at most
60 seconds, or its shorter processing limit. They inherit no database credentials.
Allow frontend headroom for that helper and encoded response buffers separately
from the shared model/processing reservations. Publication uses the existing
Visualiser reservation and does not overlap its Node calculation child.

The dispatcher renews owned leases during both periodic and pre-admission
maintenance, including admission storage scans. Renewal errors prevent further
admission; the renewal thread is joined before the worker advances. The original
generations, hard deadlines and retry/time budgets remain effective. Finished
file cleanup retains its existing identity, confirmed-stop and reader guards.
Chunked hashing and the serial ZIP builder remain in threads; scheduled backups
keep their separate service and resource limits. No model JAR or Visualiser
bundle rebuild is needed for these hosting changes.

The [background proof](/tmp/codex-rer/background-response-20261006-proof-c/model-proof/report.json)
and [driver](/tmp/codex-rer/background-response-20261006-proof-c/report.json)
passed with cleanup. It uses a real local HTTP server/event loop, disposable
PostgreSQL, four polling clients and a five-second lease. Its workload covers a
120,000-row/40 MiB comparison publication, three complete aggregate reads,
128 MiB of fictional CSV bytes, a verified compressed ZIP and HTTP download,
160 disposable output shards, 1,500 scratch files and storage inventory/scans.
The deletion fixture adds 40 ms per target to imitate a slow filesystem; the
7.79-second maintenance phase therefore exceeds the original lease duration.

| Concurrent workload | Polling replies | Slowest status reply | Slowest heartbeat |
| --- | ---: | ---: | ---: |
| Aggregate publication | 203 | 272 ms | 166 ms |
| Aggregate HTTP reads | 373 | 198 ms | 75 ms |
| ZIP building, hashing and download | 171 | 234 ms | 64 ms |
| Slow cleanup and storage scan | 192 | 233 ms | 61 ms |

All 1,092 polling replies (including the idle phase) had the expected owner/denied
status. There were no connection, HTTP or renewal errors. The original attempt,
generation, deadline, frozen settings/policy and seed plan survived; ZIP/source
hashes, actual file removal, retained diagnostics, owner denials and final capacity
release passed. These are local fictional-load observations, not deployment
latency or capacity guarantees. The earlier rare authentication handshake timeout
still has no confirmed cause; representative selected-host testing remains open.

Focused validation passed 10 helper checks, 20 Visualiser cases, 23 worker,
20 download, 12 storage, 16 attempt-cleanup, 10 output-deletion and 35 retention
cases, plus 11 hosting-runtime and nine pinned calculation/asset cases (166
distinct checks). The maintained-page [browser proof](/home/rer/simpaths-benchmarks/vm-visualiser-20261006-153932/model-proof/report.json)
and [driver](/home/rer/simpaths-benchmarks/vm-visualiser-20261006-153932/report.json)
also passed with cleanup and no uncaught browser errors. The nine workflow checks
cover retry status, pair and multiple-alternative charts, comparison ZIPs, PNG
export, aggregate-only Online responses, local-folder processing, owner denials
and source-deletion invalidation. Selected-host checks remain separate.

Repeat with disposable data and no model simulations or emails:

```bash
cd ~/git/JAS-mine/JAS-mine-web
~/simpaths-browser-tests/venv/bin/python scripts/test_batch_queue.py \
  --test-pattern test_aggregate_io.py test_visualiser.py test_worker.py \
    test_downloads.py test_storage.py test_attempt_cleanup.py \
    test_output_management.py test_retention.py \
  --proof-script "$HOME/git/SimPathsWeb/SimPaths/deploy/multirun/background_response_proof.py" \
  --proof-requirements "$HOME/git/SimPathsWeb/SimPaths/deploy/multirun/requirements.txt"
```

Newly registered release policies scale working storage independently of runtime:
**4 GiB fixed + 256 MiB per repetition**, raising the fixed term for larger input
copies. Twelve repetitions normally need 7 GiB per active configuration, plus
separate retained-data/cache budgets. Submission review checks the capacity after
interactive holdback. Pending datasets have provisional allowances until their
prepared size is known. Already registered fixed policies and accepted jobs are
preserved. See [RELEASES.md](RELEASES.md#resource-policy-interface) for configuration
and the full-length storage measurement command. Measure the largest intended
repetition/horizon/collector workload before raising repetition/concurrency limits;
these estimates and workspace monitoring do not replace physical disk quotas.
Confirm the default and typical initial population sizes with the SimPaths team,
then measure representative populations/horizons/collectors before opening the
service. The twelve-run 256 MiB calibration covers 50,000 people over 2019–2026.
The [full-length XFS storage proof](WORKSPACE_QUOTAS.md#full-length-real-model-storage-proof)
reuses the same public model under enforced limits and verifies settled containers,
capacity, original seeds and output after input-copy reclamation.

Install the SMTP environment from `vm/smtp.env.example` as a root-readable **0600**
file. Use STARTTLS and the real sending address/credentials; implicit TLS on port
465 is not implemented by the shared sender. The initial Brevo account/key,
administrator recipient and installation status are recorded in
[the email setup guide](../EMAIL_SETUP.md). Email verification is always real on
this VM route: there is no console-code option. Job completion/problem/expiry emails
remain separately configurable and default disabled. Automatic expiry deletion also
defaults disabled and requires notification delivery to be enabled. Configure an
administrator recipient when enabling job notices. See [LOCAL_WEB.md](LOCAL_WEB.md)
for notification routing/deduplication and retention behaviour.

For optional owner storage updates, set the following in `[notifications]`:

```toml
enabled = true
admin_email = "REPLACE_WITH_PROJECT_OPERATOR_ADDRESS"
storage_wait_emails = true
storage_wait_hours = 6
```

Apply the reviewed batch migration **026** with the service stopped before
restarting this application version. The new option is off in installation
examples until real mail is configured. The administrator still receives the
existing shared-storage alert after five minutes. Owners receive one warning
after six continuous hours blocked by disk space, and a confirmed-start update
only if that warning was delivered. The delay is configurable in whole hours
(1–720); it is independent of retention deadlines and ordinary queue age. A
seven-day retention policy can explain a long wait, but does not establish when
this particular job can start. Retention cleanup and SMTP must be checked on the
host; neither is enabled by setting the user warning threshold.

Delivery rechecks access and current job state. Unsent obsolete warnings are
suppressed, and starts during SMTP delivery still produce a follow-up once the
warning is acknowledged. Start updates include the recorded start and latest
status, so short jobs may already show completed. The feature uses captured
senders in tests; real SMTP acceptance and inbox delivery remain host checks.
See `JAS-mine-web/docs/batch-queue.md`, **Optional storage-delay and start emails**,
for retry, restart and delivery-race limitations.

The 17 October local configuration/browser-model checks passed all 31 cases,
including legacy defaults, opt-in and threshold validation. The accompanying
native PostgreSQL proof passed all 78 focused storage, notification, completion
and queue/migration checks, with cleanup confirmed:
[/tmp-codex/storage-delay-notifications-20261017-101657/report.json](/tmp-codex/storage-delay-notifications-20261017-101657/report.json).
These tests use captured senders and fictional work; they do not certify real
mail delivery or current hosted capacity.

The retention-warning interval starts when the service records the current warning, not
when SMTP accepts it or the recipient reads it. Failed delivery is retried with
bounded backoff and does not extend deletion deadlines. Monitor the outboxes and
SMTP failures; an outage does not indefinitely retain users' files. Interrupted
delivery after SMTP acceptance can cause a duplicate message with the same
Message-ID. Sign-in codes instead return a controlled error on failed delivery;
the user requests a new code.

`preflight` checks storage, SMTP settings, database connectivity and the installed
image without sending messages or creating jobs. It does not prove SMTP delivery,
TLS/firewall rules, quotas or scientific compatibility. systemd runs it before serve.
When invoking it manually, load the SMTP settings securely into that process's
environment; a TOML check does not read the SMTP environment file itself.

## 5. HTTPS proxy and supervised startup

Install both `vm/simpaths-executor.service` and `vm/simpaths-multirun.service`,
with the separate private/public configurations, then replace domain/certificate values
in `vm/nginx.conf.example`. Obtain the certificate before enabling its HTTPS
server, verify DNS and test renewal. The ACME directory contains only challenge
files. Validate `nginx -t` and the actual installed unit with `systemd-analyze verify`.
Keep staging restricted to the operator/test users while completing acceptance.

The application listens only on loopback. Nginx proxies all application/static/data
requests; it has no raw-data `alias`, `root`, `try_files`, `X-Accel-Redirect` or cache
mapping. It overwrites forwarded addresses and forwards a canonical Host. Uvicorn
trusts only this loopback proxy. Protected responses keep `Cache-Control: no-store`.
Buffering is disabled for uploads/downloads; normal Range/If-Range/HEAD headers are
passed through. The five-minute proxy timeout is an **idle** timeout, not a maximum
total ZIP transfer time. Large ZIP preparation remains an asynchronous Results-page
operation and resumable downloads retain authentication on every request.

Only SSH from permitted operator addresses and HTTPS/HTTP certificate traffic
should be externally reachable. Do not publish port 5002, PostgreSQL, Docker or
model ports. If serving SingleRun on the same VM, use its separate hostname/service
and complete its own host-firewall/quota acceptance; this proxy does not cover it.

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now simpaths-executor.service
sudo systemctl enable --now simpaths-multirun.service
sudo systemctl status simpaths-executor.service simpaths-multirun.service
```

`/healthz` returns `{"ready":true}` or `{"ready":false}` with status 200 or 503.
Startup requires a successful dispatcher pass. After startup, each probe checks
the public frontend's connection to the private executor and a database read.
A PostgreSQL lock wait (55P03) appears in the dispatcher journal and dashboard.
Other dispatcher failures still make the probe return 503 until recovery.
Monitor its external URL, systemd status,
free space on both filesystems, SMTP failures, storage waits and pending cleanup.
A fatal dispatcher failure queues an operator notice and terminates the private
executor so systemd can restart it. With notification delivery and `admin_email`
configured, a separate notice reports ten minutes of observations of the same
eligible waiting job with sufficient reserved-pool capacity and no dispatch progress.
Temporary database/dispatch outages retain jobs/reservations and retry recovery.
Bound journald retention and Docker logs; alert operators rather than pruning data.

The executor unit caps native Python/Node memory at 3 GiB and the public unit at
1 GiB; model containers have their own Docker limits outside those cgroups. Recalibrate that cap if processor memory is changed.
Graceful stop waits for active downloads, so updates can take time. `KillMode` also
contains aggregation children. Forced stop/reboot still requires recovery acceptance.

Approve/revoke a researcher from a service-user shell; no admin webpage is exposed:

```bash
cd /opt/simpaths-online/SimPaths
/opt/simpaths-online/venv/bin/python -m deploy.multirun.vm_web approve \
  --config /etc/simpaths-online/multirun.toml --email researcher@example.org
```

Approval lasts 30 days and grants only explicitly imported, verified public training
datasets, never all ownerless provider datasets. Use `revoke` with the same arguments
to invalidate access and existing sessions. User-specific datasets retain their
provenance/ownership checks. Configure/import training snapshots on the first serve
before approval; approval does not import arbitrary new provider data.

## 6. Measure capacity using real 50k MultiRun work

Start with one otherwise-idle staging VM, the actual configured model release,
50,000 people, 2019–2026, two configurations and one repetition, seed 606. Then
repeat with three repetitions. Export the reviewed YAML for each experiment and
retain it beside the evidence. Existing SingleRun timings are context, not proof of
MultiRun/preparation/aggregation/storage capacity.

The recorder's default is a side-effect-free plan:

```bash
/opt/simpaths-online/venv/bin/python -m deploy.multirun.vm_capacity \
  --config /etc/simpaths-online/multirun.toml
```

Submit through the normal reviewed page. While its configurations are queued/running,
run the recorder as the trusted service account with the returned experiment ID:

```bash
/opt/simpaths-online/venv/bin/python -m deploy.multirun.vm_capacity \
  --config /etc/simpaths-online/multirun.toml \
  --experiment EXPERIMENT_UUID --duration 3600 --interval 30 \
  --output /PROTECTED_EVIDENCE/new-capacity-run --execute
```

It reads only selected experiment metadata and the corresponding Docker stats and
workspace sizes, plus host memory/load and free space on the private and Docker
filesystems. It records the public frontend and private executor systemd cgroup
memory separately, including Node processing within the executor. The application
total is their sum only when both readings are available; a missing or unreadable
service is reported as unknown, with an unavailable-sample count in the summary.
Component peaks are also retained, but the peak total comes from complete samples
rather than adding peaks taken at different times. Model containers, PostgreSQL
and backup services remain separate from this application total.
It never submits, cancels, migrates or deletes anything. Ctrl+C
saves collected evidence without stopping jobs. Raw microdata are not copied;
settings/IDs and measurements are private operational evidence. Samples can miss
brief peaks; unknown linked/missing measurements must not be treated as confirmed
zero usage. Service-wide free space/cache/processor totals include other activity.

Within the recording window:

1. Download output-only ZIPs; record size, preparation time and transfer time.
2. Request comparison and individual ZIPs with inputs, including different-input
   comparisons; interrupt/resume a large ZIP and compare its final checksum.
3. Prepare/open the Visualiser and record processing time and cache size.
4. Repeat with increasing active configuration counts and separately with two
   reserved interactive Quick Start sessions. Observe interference and waits.
5. Test input preparation as a separate workload; monitor its storage/RAM as well.

Start with one active model, then two; use measured headroom before trying the
five-research-user/three-active-configurations-per-user scenario. CPU/memory limits
are ceilings, not guaranteed dedicated hardware. Keep host, database, image layers,
logs, backup, caches and retained-data growth in the storage/cost calculation.
Record exact source commits, images, training receipts, Node/Visualiser revision,
configured limits and host specifications. Do not infer per-repetition storage
growth or large-VM capacity from the earlier two-year laptop runs.

## 7. External privacy acceptance

### Local HTTPS rehearsal before choosing a host

Run the automated rehearsal from the SimPaths checkout:

```bash
cd ~/git/SimPathsWeb/SimPaths &&
~/simpaths-browser-tests/venv/bin/python deploy/multirun/proxy_rehearsal.py \
  --frontend "$HOME/git/JAS-mine/JAS-mine-web"
```

It creates a disposable loopback PostgreSQL database through the existing test
runner and starts the actual MultiRun HTTP routes behind a real Nginx process.
The proxy uses `vm/nginx.conf.example`, substituting only a temporary `localhost`
hostname, unprivileged IPv4 loopback ports, certificate and ACME paths. Changed
cache/private-file protections stop the adaptation for review. No system proxy
configuration or machine/browser trust settings are installed. The client trusts
only the temporary certificate; normal trust and wrong-name TLS connections must
fail. Service secrets and cookie rules use the existing implementation.

The rehearsal checks:

- Secure sign-in, foreign-origin mutation rejection and two separate owners.
- Private canaries, traversal/dotfiles and server-only Visualiser asset denials,
  both anonymously and while signed in.
- Aggregate-only pair and multiple-alternative responses, including provider
  results whose raw/input/full/range downloads remain denied.
- A real compressed comparison ZIP with retained owner inputs, matching seeds,
  checksums and every run's `options.txt`. Fictional source data exceed the normal
  512 MiB large-download threshold; the threshold is not reduced for the test.
- A deliberately slow transfer lasting beyond 30 seconds, interrupted partway.
  A fresh application process must retain both owner sessions, queued/completed
  jobs and aggregate links, then resume the same ZIP through HTTPS using Range
  and If-Range. HEAD, suffix/invalid ranges and changed validators are checked.
- Source deletion and account revocation invalidating saved/resumed links without
  altering other retained output.

Requirements: Linux, working local Docker access, OpenSSL and at least 2 GiB free
on the temporary-files filesystem. No scientific models run and no emails are
sent. The fixture uses bounded-memory fictional data: by default a 520 MiB source
with a 64 MiB varied tail, giving a sizeable compressed download. All source,
received archive, credentials and certificate files are temporary. Only the
rehearsal's labelled proxy container, random test schema and temporary directories
are removed. Persistent local services and volumes are untouched.

Nginx normally runs in a read-only, unprivileged container, with 128 MiB RAM and
half a CPU; the PostgreSQL runner uses 768 MiB. The `nginx:stable-alpine` test image
is pulled if absent, resolved to its image ID before use and recorded in evidence.
It is a rehearsal dependency, not the production image/version choice. To use an
already installed compatible Nginx instead, supply `--nginx /usr/sbin/nginx`;
its PID/temp files remain inside the rehearsal directory. `--slow-seconds 310`
also tests continuous transfer beyond five minutes; the default is 34 seconds.

Reports and private logs go to a new `~/simpaths-benchmarks/https-rehearsal-*`
directory, or a new `--output` directory. The outer report records disposable
database cleanup; `model-proof/report.json` records proxy checks, archive identity,
restart/resume and cleanup. A pass requires both reports to pass and cleanup to
complete. Cookies, codes, session secrets and the private key are not recorded in
evidence. The report identifies its data as synthetic and its scope as local.

The fixture completes configurations explicitly with fictional files and uses a
synthetic aggregation backend; it does not run the scientific model, the actual
Visualiser charts or the native model dispatcher. Those have their separate
model/browser/VM proofs. This rehearsal does not test a future host's IPv6,
firewall, filesystem quota, systemd/reboot, public certificate, SMTP or backup
destination. Repeat the external checks below on the chosen deployment host.

### Local SMTP and automatic retention rehearsal

Run the guarded rehearsal from the SimPaths checkout:

```bash
cd ~/git/SimPathsWeb/SimPaths
~/simpaths-browser-tests/venv/bin/python deploy/multirun/mail_rehearsal.py \
  --frontend "$HOME/git/JAS-mine/JAS-mine-web"
```

The wrapper creates disposable PostgreSQL, an isolated Python environment, a
temporary Uvicorn application and a loopback-only SMTP capture. The SMTP capture
requires STARTTLS and authentication, trusts a temporary certificate only within
the fixture processes, and accepts just three fictional recipients. It has no
relay or outbound connection. The existing production SMTP sender delivers the
messages over actual sockets; sign-in does not use console codes or a callback.
No host certificate store, clock, existing service or notification setting changes.
No model image rebuild, Nginx installation, scientific run or real email recipient
is needed. OpenSSL, Docker/PostgreSQL and loopback listeners must be available.

Coverage includes actual sign-in codes and replay rejection; SMTP errors without
credential leakage; experiment completion after all configurations settle; durable
retry/backoff with the same Message-ID in fresh processes; preserved owner cookies
after frontend restart; and authenticated access to the links in messages. Real
SMTP tests reject plaintext authentication, bad credentials, an untrusted
certificate and recipients outside the capture. Operator disk incidents and owner
allowance notices are delivered to their separate fictional recipients.

The fixture advances a PostgreSQL transaction clock to check seven-day retention,
96-hour warnings, final 24-hour reminders, warning retries, renewed/superseded
notices, failed-job expiry and dependency release. Normal cleanup methods remove
real fictional files under their executor/reader locks; output history, diagnostics
and provider datasets remain. Further cases check preview mode, fresh grace when
cleanup is enabled late, and quota release after physical upload removal. The
normal periods and production algorithms are unchanged.

Reports/private logs go to `~/simpaths-benchmarks/mail-retention-*`; check both
`report.json` and `model-proof/report.json`. Captured messages, codes, credentials
and the temporary key live only in the private temporary directory and are removed
on exit. Failed tests preserve private tracebacks, never public SMTP endpoints.
This proves local SMTP acceptance and the application mechanisms; inbox arrival,
spam filtering, SPF/DKIM/DMARC, provider rate limits and the chosen host's mail,
systemd and clock configuration still require deployment acceptance. It does not
claim exactly-once delivery or a recipient having read a warning.

Implementation: `mail_rehearsal.py`, `mail_fixture.py`, `smtp_capture.py` and
`mail_delivery_tests.py`. Offline fixture/isolation tests:
`python -m unittest deploy.multirun.test_mail_rehearsal`.
On 4 October 2026, `mail-retention-20261004-080335` passed all 84 regression
checks, eight native SMTP/retention cases and five end-to-end stages, without
failures, errors or skipped cases. Eight fresh notification/cleanup processes
exercised durable PostgreSQL state. The capture accepted 36 messages, all with TLS
and authentication and no attachments, and deliberately rejected four DATA
submissions before acceptance. Both reports confirm success and cleanup. Sign-in,
completion retry after restart, protected links, warning/final delivery and
physical deletion passed, alongside the renewal/hold/expiry/routing edge cases.
The enclosing runner's `queue_tests_skipped` flag means its broad default suite
was omitted; the child proof itself ran all 84 requested regression cases.
This completes the local rehearsal. Actual provider/inbox and chosen-host
acceptance remain separate deployment checks.

### Local automatic restart and crash-recovery rehearsal

Run from a normal Linux login with Docker and a running user systemd manager:

```bash
cd ~/git/SimPathsWeb/SimPaths &&
PIP_DEFAULT_TIMEOUT=60 ~/simpaths-browser-tests/venv/bin/python \
  deploy/acceptance/run_recovery_rehearsal.py \
  --frontend "$HOME/git/JAS-mine/JAS-mine-web"
```

This creates three randomly named **transient user units**, disposable PostgreSQL
and small real Docker containers using the locally installed `python:3.12-slim`
image. It installs no service, enables no boot/lingering setting, reboots no machine
and sends no mail. It runs fictional models through the actual SingleRun routes
and MultiRun application/worker; model calculations are covered by separate proofs.
The PostgreSQL container has a 768 MiB limit; model containers use 256/128 MiB.
No large scientific output or model image rebuild is required. Allow a few minutes,
including the real ten-second restart delays and five-start rate-limit test.
This direct-HTTP rehearsal checks application/worker recovery. SingleRun's
proxy-added cache headers, TLS and Secure cookies are tested by the separate
HTTPS rehearsal; MultiRun's application-level no-store assertion remains enabled.

Restart/termination settings are read from the private MultiRun executor template and the
optional JAS-mine-web `deploy/simpaths/simpaths-singlerun-executor.service` template:
`Restart=always`, ten-second delay, five starts within 300 seconds, process-group
termination and an unrestricted graceful-stop period. Effective systemd properties
are checked rather than simulated by a Python restart loop. Explicitly stopping a
service does not request another automatic start.

The recovery and PostgreSQL-outage rehearsals retain their combined
SingleRun HTTP/backend and MultiRun HTTP/worker fixtures. They use the respective
private executor templates for lifecycle policy and record this adaptation in
their reports. They do not establish restart behaviour across separate
public/private processes or Linux UID isolation. Complete those checks through
the installed-host privilege and browser acceptance described in
[PRIVILEGE_SEPARATION.md](PRIVILEGE_SEPARATION.md) and the companion JAS-mine-web
SingleRun deployment guide.

The update rehearsal's historical rollback pairs predate the added
resource-recovery and operational-history migrations. Its compatibility gate
correctly refuses that pair against current code. The offline checks verify this
refusal. Its 14 October refresh now defaults to a reviewed pair with matching
migrations and result/recovery/RPC formats, and uses four independent processes
over native Unix RPC. Public-only restarts preserve the private processes; complete
update and rollback drain the public processes before their executors. The local
offline checks and seven native stages passed; installed-host acceptance remains
separate as described below.

That success applies to the pinned 14 October pair. The 20 October refresh
selects a pair with all 32 batch migrations, freezes its source/fixture hashes
in a plan and extends compatibility checks to retained Visualiser, handover,
monitoring and backup formats. Its native check is tracked below. Old 20- and
22-migration pairs still fail the current compatibility gate. See the
[deployment checklist](../DEPLOYMENT_CHECKLIST.md); never bypass this gate by
deleting migration records.

The proof kills only its own frontend main processes and checks automatic restart,
unchanged ownership cookies/credentials/settings, adoption of the same running
Docker attempt, unchanged deadline/seeds/inputs/policy and retained shared
reservations. A one-shot fatal dispatcher failure exercises the application's real
termination request. A controlled inspection outage checks that missing Docker
confirmation cannot release capacity or admit a replacement. A confirmed model
failure then needs an authorised retry, preserving the spent execution budget and
remaining attempt limit. Leave and successful completion release only their own
capacity. Repeated failing starts must stop after five executions, with the unit
failed, no live main process and the manager's journal confirming rejection of a
sixth start. That state and execution count must remain unchanged beyond another
restart interval. `Result` can retain `exit-code` on systemd 255; its literal value
alone does not establish whether the rate limit was reached. The report records
the actual result, start/restart counts and the scoped manager-denial event.

The fixture shortens queue leases/backoff to five/one seconds and uses tiny model
allocations and loopback HTTP. It does not change production secrets, cookies,
budgets, scientific code or security settings. User-unit path/credential/log
adaptations deliberately omit installed-host hardening. The pass therefore proves
local supervisor/recovery mechanisms; actual boot/reboot, the root-installed units,
private storage mounts, service-account permissions, hardening and host security
still require acceptance on the chosen VM. The existing SingleRun Compose route
continues to use its own Docker restart policy and is not exercised by this proof.
SingleRun starts from the frontend checkout so its relative static mount resolves
correctly. The framework's temporary key file is kept inside the private fixture;
existing checkout keys are neither read nor changed. Startup failures identify the
affected frontend and its private service log rather than waiting after the unit
has reached its failure limit.

Evidence goes to `~/simpaths-benchmarks/service-recovery-*`. Require both
`report.json` and `model-proof/report.json` to pass with cleanup confirmed. Cleanup
stops/resets only the randomly named units and verifies container identity before
removal; it removes its schemas, private settings, sign-in codes and fixture files.
If termination cannot be confirmed, the report records a retained private fixture
for operator recovery. Existing user services, models and PostgreSQL volumes remain
outside its scope. Offline checks:
`python -m unittest deploy.acceptance.test_recovery_rehearsal`.
The native run `service-recovery-20261004-101159` passed all 33 focused checks
without errors, failures or skips, plus all eight end-to-end recovery stages.
Both enclosing and model-proof reports confirm success and cleanup. SingleRun
restarted once; MultiRun restarted once after SIGKILL and twice around the fatal
dispatcher fault. The original running model/attempt survived those restarts.
The authorised model retry retained approximately 39.46 seconds already spent,
the three-attempt limit and its 24,300-second cumulative allowance.
The rate-limit fixture executed exactly five times; the manager denied the sixth
start, and the stopped state/counts remained stable beyond another ten-second
restart interval. Its actual `Result=exit-code` and scoped journal evidence are
recorded. The enclosing runner explicitly skipped the unrelated broad queue suite;
the 33 focused checks ran inside this proof. This is local fictional-model
recovery evidence, not chosen-host boot/hardening or scientific-run acceptance.

### Local PostgreSQL outage and restricted-account rehearsal

Run from the normal Linux terminal with Docker and a running user systemd manager:

```bash
cd ~/git/SimPathsWeb/SimPaths &&
PIP_DEFAULT_TIMEOUT=60 ~/simpaths-browser-tests/venv/bin/python \
  deploy/acceptance/run_postgres_rehearsal.py \
  --frontend "$HOME/git/JAS-mine/JAS-mine-web"
```

The runner creates an isolated Python environment and an enclosing temporary
PostgreSQL database. The outage fixture creates a **second** randomly named
PostgreSQL container with a labelled data volume and fixed loopback port. That
volume preserves the test rows across both an orderly stop and `SIGKILL`. Neither
an existing database nor an existing container/volume is used. Both PostgreSQL
containers have 768 MiB memory limits; the fictional model containers use 256/128
MiB. Allow 2 GiB free temporary storage and a few minutes. The installed
`postgres:17-alpine` and `python:3.12-slim` images are resolved to immutable IDs.

A new application role owns only this test database and can migrate its two
application schemas. It has no superuser, database-creation, role-creation,
replication or row-security-bypass privileges and no inherited role membership.
Native SQL checks reject `SET ROLE postgres` and reads from an administrator-owned
canary schema. Both frontends, the registry and the worker use this restricted
account, including after restart. Separate administrator credentials are confined
to creating and inspecting the disposable fixture. The account models the intended
application database owner; actual installed-host grants remain a deployment check.

The proof uses the real SingleRun/MultiRun HTTP routes, PostgreSQL resource ledger,
queue worker and Docker lifecycle. It checks:

- Retained result archives alongside a running SingleRun model, a running batch
  attempt and another owner's queued work in the full shared pool.
- Real database stop/crash: valid reads, download requests, controls, reviews and
  a previously signed submission return controlled denials. No request replaces
  ownership cookies, reaches model controls, leaks private data or creates another
  model/workspace. Invalid forms or missing routes cannot count as passing denials.
- Database restart: the original rows, owner cookies, container/attempt identity,
  inputs, configuration, deadline, runtime policy and reservations survive without
  extra model execution or attempts. Dead pooled connections are replaced.
- A batch process that finishes while PostgreSQL is unavailable: recovery verifies
  its original output and commits completion on its original attempt before
  admitting the queued work. Both original seeds run once.
- Unchanged saved ZIP contents and SingleRun parameters/credentials, continued
  cross-owner/anonymous denials, working Start/Pause/Reset/Leave, and final release
  of settled capacity.

Fictional Java responses and tiny model processes replace scientific simulations;
loopback HTTP replaces the separately tested HTTPS transport. Queue leases/backoff
are shortened for the fixture; frozen runtime/attempt limits remain intact.
Transient user units reuse the service templates' supervisor policy and install
no service. Production secrets, cookies, configuration and security policy are
unchanged. No real input data or email is used. Source hashes and adaptations are
recorded in the private report.

Evidence goes to `~/simpaths-benchmarks/postgres-recovery-*`. Require both
`report.json` and `model-proof/report.json` to pass with cleanup confirmed. Cleanup
stops only the owned transient units, verifies model/database identity, and removes
the fixture's volume, private files and temporary database. Unconfirmed termination
or changed identity retains the fixture and records a cleanup failure; it never
prunes Docker or operates other local services. The enclosing runner separately
removes its own PostgreSQL container. Local regression command:

```bash
python -m unittest deploy.acceptance.test_postgres_rehearsal \
  deploy.acceptance.test_recovery_rehearsal
```

The 68 offline guard/probe/recovery checks pass without errors, failures or skips.
The native run `postgres-recovery-20261004-213531` passed all 68 checks and five
rehearsal stages; both reports confirm success and cleanup, and the recorded source
hashes match the tested files. The orderly stop and crash lasted 20.472/20.636
seconds, with recovery in 12.361/9.455 seconds respectively. Each outage's 18
protected requests returned controlled 503 responses without cookie replacement,
private-data exposure or additional execution. The restricted account retained
its grants; administrator role/data access remained denied. The batch process that
finished during the crash was completed on its original attempt; queued work then
ran seeds 606/607 once on one attempt. Archives/settings/permissions survived and
all capacity was released. The broken-connection discard messages are expected
when replacing pooled connections after a deliberate database outage. No
production code, secrets, cookies or policy changes were needed.

Earlier debugging run, superseded by the successful result above:
The first native run, `postgres-recovery-20261004-212028`, passed the restricted
account checks and orderly stop/restart: a 16.386-second outage gave controlled
503 responses and recovered the same ownership/attempt/reservations in 15.163
seconds. It stopped before the crash stage because the harness used an unregistered
Pause path. Corrected it to the existing `/pause/{sim_id}` route and added an offline
check of every SingleRun request against registered paths/methods. Both reports
confirm cleanup. Production code was unchanged; native completion was pending at
that stage. Chosen-host database volumes, grants,
network/firewall rules, installed service hardening and boot recovery remain
separate acceptance.

### Companion SingleRun HTTPS rehearsal

For interactive SingleRun, the separate companion rehearsal is:

```bash
python deploy/acceptance/run_https_rehearsal.py \
  --frontend /absolute/path/to/JAS-mine-web
```

It uses the frontend's complete `deploy/nginx.vm.https.conf`, actual SingleRun
routes and disposable PostgreSQL. Two fictional interactive models and a fictional
batch attempt share the real resource ledger. It checks owner cookies (SingleRun
uses SameSite=Lax), Build/Start/Pause/Reset/Leave, private paths, frontend restart
and shared busy/release behaviour. A slow 64 MiB ZIP must remain live past 30
seconds, close its upstream exactly once on disconnect and pass complete checksum
checks on fresh chunked/fixed-length retries. SingleRun retries begin at the start;
MultiRun's cached Range resume is tested by the MultiRun rehearsal above.
Docker provisioning and Java replies are replaced by private stand-ins, so no
scientific models run. Reports are written under `singlerun-https-*`; require both
reports and cleanup to pass. See JAS-mine-web
`docs/vm-deployment.md#local-singlerun-https-rehearsal` for scope and requirements.

On 4 October, `singlerun-https-20261004-071322` passed all 47 local checks and
eight rehearsal stages with both reports confirming cleanup. All 39 private-path
probes were denied. The 67,109,181-byte ZIP was interrupted after 4,456,448 bytes/
34.35 seconds; upstream closure and complete retry checksums passed. A fresh
frontend retained both owners, settings, download links and shared reservations;
Leave released only its session's resources. This is local transport evidence
with fictional models; deployment-host acceptance remains separate.

### Checks against the chosen deployment hostname

Run the existing fictional browser/Visualiser proofs before deployment, then test
the **external HTTPS hostname** after configuring the proxy. `vm_boundary.py`
creates harmless, unique canaries in existing private directories and removes only
those canaries afterward. It probes guessed/private paths, traversal, dotfiles and
server-only Visualiser assets. It never requests or writes real microdata.

```bash
/opt/simpaths-online/venv/bin/python -m deploy.multirun.vm_boundary \
  --config /etc/simpaths-online/multirun.toml \
  --output /PROTECTED_EVIDENCE/new-boundary-run --execute
```

This initial run proves only the unauthenticated path checks. For complete probe
coverage, create fictional provider-derived completed results and prepare a public
training comparison. Sign in as its owner and as a second approved account. Store
each session's complete Cookie header value in a separate service-user-owned 0600
file, outside Git/evidence; the probe never records these values. Add:

```text
--cookie-file /PRIVATE_TEMP/owner-cookie
--other-cookie-file /PRIVATE_TEMP/other-cookie
--experiment FICTIONAL_EXPERIMENT_UUID
--restricted-job FICTIONAL_PROVIDER_CONFIGURATION_UUID
--visualiser-key PREPARED_COMPARISON_KEY
```

The probe requires successful sign-in, retained completed restricted output,
denied full/input/range downloads, strictly validated aggregate rows in either
the pair or multiple-alternative format, and denied
anonymous/other-owner aggregate access. `full_acceptance` is false when these
optional cases are absent, even if the basic path checks pass. Remove cookie files
afterward. Its GET-only checks send no emails and restart no simulations.

Also use the browser through that external hostname to verify every Visualiser
network response, approved static assets, absence of raw/default-data requests and
local-folder viewing without uploads. Probe checks supplement this browser work;
they are not a mathematical guarantee against all future configuration changes.
Repeat privacy acceptance after proxy/storage/application updates.

## 8. Backups, updates and recovery

Before enabling automatic expiry, test both warning stages and real delivery with
dedicated test addresses, then verify deletion guards/recovery using fictional files.
Local testing remains delivery-disabled. Configure administrator-only alerts for
shared disk shortages and owner notices for actionable personal problems.

Back up PostgreSQL **and** the corresponding private filesystem, frozen release,
training snapshots, stable secret, configurations and exact installed build/source
identities. A database dump alone cannot recreate datasets/results. Protect backups
with encryption and access control; never store them in a public/static directory.
Choose a backup retention period that respects the data's own retention rules and
record how expired/deleted private data ages out of backups.

Use the automated [backup and restore runbook](BACKUP.md). The offline command
locks the state and complete queue schema, rejects active/unreleased work, takes
a native PostgreSQL snapshot and copies verified private files and all registered
prepared inputs. It never copies live PGDATA. New backups also retain committed
Visualiser summaries and ready publications/indexed charts, including their
independent expiry and source provenance. Download ZIPs and unfinished Visualiser
work are omitted. See [retained aggregate recovery](VISUALISER_RETENTION.md).
Deployment configuration, Visualiser builds and required Docker images must be
retained separately.

For routine capture while models continue, `create --online` adds matching
immutable files and a repeatable-read SQL snapshot, including shared SingleRun
registries and saved exports in the same database. Active output workspaces and
in-memory models are excluded. Recovery settles interrupted attempts under their
original retry budgets and gates saved SingleRun ownership before activation.
The separate scheduled runner/templates supply public-key encryption, pinned
off-machine copying, retries, local retention and opt-in operator alerts. They
are not enabled automatically. Provision a separate backup volume, keep the
decryption key off the VM, and configure independent monitoring and remote expiry.

The [local scheduled-backup rehearsal](BACKUP.md#local-native-scheduled-backup-rehearsal)
adds real loopback OpenSSH, transient timer execution, interrupted-transfer retries,
encrypted readback/publication, independent retrieval and native restore with
owner/provider HTTP checks. Its 50 focused local regressions pass. Real SSH
authentication/pinning/chroot, applied timer limits, live capture, interrupted
upload/retry, independent retrieval, decryption/restore and HTTP permissions all
passed in `backup-rehearsal-20261004-183630`: all seven stages and both reports
confirm success and cleanup. The same 8,424,741-byte ciphertext survived SIGKILL,
a read-only partial and an SFTP outage; later ticks did not recapture it. Restore
verified 20 files and 35 tables, preserved the original cookie/settings/attempt
count and denied anonymous/other-owner/provider raw access. The copier replaces
only incomplete remote staging bytes before retransmitting the verified snapshot;
completed backups remain protected. Cleanup accepts verified absent transient
units and still rejects surviving processes or unrelated units. It uses disposable
databases/keys and fictional files, and does not install units or contact a backup
provider.
Actual off-machine protection and chosen-host hardening/throughput remain
deployment acceptance.

Restore uses a new private directory and separate empty database. It verifies
every table row and file, relocates registered input paths explicitly and stays
inactive until verified activation with all required images installed. A matching
interrupted restore can resume. Stop/isolate the original service and containers
before activation; an old backup cannot undo later external work or sent emails.
Do not dispatch copied queued jobs or send copied outbox messages during an
isolated restore exercise. Configure delivery and automatic expiry off initially.
Online capture covers the shared SingleRun registry and closed saved exports;
independent SingleRun databases and model in-memory checkpoints remain separate.

Routine application updates preserve state/database/secrets and drain or adopt
existing work. Keep the previous tested code and build for rollback. Database
migrations are checksummed and append-only: older code may reject a newer schema,
so a schema-changing rollback needs its corresponding verified backup/restore plan.
Do not silently replace database files, reinitialise a schema or run concurrent
application processes for one pool. Keep migration/rollout evidence with the release.

## Local application update and rollback rehearsal

### UK rehearsal selection — 29 December 2026

The default comparison starts from SimPaths hosting commit `956fe5e62`
and JAS-mine-web `2f47ff8`. It selects the committed HEAD of each checkout
as the candidate. Use the paired UK checkouts with both histories available.
This is a local compatibility test. For a deployment, specify the actual
previous commits with `--previous-host` and `--previous-frontend`.

At web revision `84b83d0`, the deployment change compared with `2f47ff8`
updates the UK image ID used for storage estimates. Both sides have
63 MultiRun and 4 SingleRun migrations. The plan checks the full histories,
including SQL hashes, and requires identical contents for the 28 reviewed
compatibility files. When either history changes, review a new pair and
retain a backup and restore plan for schema changes. Synthetic migrations
use the next version in each history.

SingleRun now supplies its session secret directly to FastHTML. Each
private startup checks the effective key and rejects an unexpected
`.sesskey` file. The rehearsal also checks the original cookies and
the MultiRun secret file through restarts and rollback.

Use the [planning instructions](#prepare-a-new-update-plan) below. Passing the
offline checks leaves the native update, rollback and restore trial outstanding.

### Historical frozen selection — 20 October 2026

The archived plan is
`/tmp-codex/application-update-plan-20261020-final/plan.json`. It selects:

- Previous JAS-mine-web `e19212bd659e410894530d54ad53cfb5158a34be` and
  SimPaths `86b91cb1f87429c15fc579e121020b3ee34ead60`.
- Candidate JAS-mine-web `5eea4664c0bdee419f60096ef4711a419971cc71` and
  SimPaths `53b27e04f` (the plan records its full commit).
- Identical 32 batch and 2 SingleRun migrations, including every SQL checksum.
- Exact equality for 28 reviewed result, ownership/RPC, retained Visualiser,
  handover, monitoring/archive and model/backup contract files.

This actual pair changes dependency/installation declarations, with unchanged
public JavaScript/CSS and application bodies. A documentation- or fixture-only
change cannot qualify as an application update. The rehearsal checks selected
committed code, real HTTP asset hashes, process replacement and preserved state;
it does not claim that unchanged assets changed. Both generations use the same
qualified candidate Python environment. Package compatibility was qualified
separately; this rehearsal does **not** downgrade dependencies or approve the
older dependency pins for deployment.

The plan freezes complete code inventories, separately recorded fixture
overlays and 585 live module, test, dependency and unit-template source files.
Changing a selected bundle, compatibility decision or rehearsal source
invalidates it before native services start. `--plan` keeps the selected commits
fixed if HEAD later moves. Review and regenerate a new plan when the relevant
source, fixture or contract changes.

The following command records the October trial and requires its original sources.

```bash
cd ~/git/SimPathsWeb/SimPaths &&
TMPDIR=/tmp-codex PIP_DEFAULT_TIMEOUT=60 \
~/simpaths-browser-tests/venv/bin/python deploy/acceptance/run_update_rehearsal.py \
  --frontend "$HOME/git/JAS-mine/JAS-mine-web" \
  --plan /tmp-codex/application-update-plan-20261020-final/plan.json \
  --output "/tmp-codex/application-update-current-$(date +%Y%m%d-%H%M%S)"
```

Use a new evidence directory for a retry. The 55 local archive, compatibility,
plan, route/import and handover guards pass. The final native run at
`/tmp-codex/application-update-current-20261020-final` also **passed** all seven
stages and the final source/file-inventory check. Both its
[`report.json`](/tmp-codex/application-update-current-20261020-final/report.json)
and [inner report](/tmp-codex/application-update-current-20261020-final/model-proof/report.json)
confirm success and cleanup; the adjacent
[`verification.json`](/tmp-codex/application-update-current-20261020-final/verification.json)
binds the reports, selected commits, startup evidence and original protected
artifacts by checksum.

The native proof preserved original running containers, queued work, cookies,
reservations and result hashes through public restarts, update and rollback.
It verified refusal of synthetic schema versions 33/3 by code expecting 32/2,
then recovered the verified pre-migration backup. Retained summaries, indexed
charts, approved Visualiser limits, queued monitoring exports and their journal
survived restoration; owner checks still denied unauthorised access. No actual
scientific model or installed service was changed. Distinct installed service
identities, filesystem/boot policies and hosted capacity remain VM acceptance
work; dependency downgrades were not rehearsed.

The first native attempt at `/tmp-codex/application-update-current-20261020`
passed update, rollback, public-only restart and original-work completion.
Its recovery fixture then opened the inactive restored summary cache too early,
creating cache metadata that the activation inventory correctly rejected.
Cleanup completed. The corrected fixture verifies activation before opening
retained caches; a local regression rejects any earlier cache access without
creating files. The first plan and failed reports are preserved separately.

The retry at `/tmp-codex/application-update-current-20261020-retry` passed
all seven native stages, including restored summaries, indexed charts, approved
storage limits and monitoring records. Its final file-inventory check rejected
17 new Python bytecode cache files created by the bounded Visualiser reader,
whose minimal environment intentionally omits inherited Python settings. All
selected source bytes were unchanged and cleanup completed. Code directories
are now read-only during native execution, so helpers cannot add those files;
the complete inventory check retains every file and excludes nothing. Separate
synthetic migration copies stay writable, and the original directory modes are
restored after service cleanup. A real minimal-environment helper regression
checks this behaviour. Both earlier attempts remain failed evidence.

### Prepare a new update plan

Run the following from the selected SimPaths checkout with
`JASMINE_WEB_REPO` pointing to the paired web checkout. Planning uses local
commits and needs no running services.

```bash
plan="/tmp-codex/application-update-plan-$(date +%Y%m%d-%H%M%S)"
TMPDIR=/tmp-codex ~/simpaths-browser-tests/venv/bin/python \
  deploy/acceptance/run_update_rehearsal.py \
  --frontend "${JASMINE_WEB_REPO:?Select the web checkout}" \
  --plan-only --output "$plan"
```

`--previous-host` and `--previous-frontend` select explicit local refs when
creating a plan. The compatibility gate must pass for that exact selection;
matching schema numbers alone cannot certify arbitrary refs.
After reviewing the new plan, run the same driver with the same frontend,
`--plan "$plan/plan.json"` and a fresh `--output` directory. Omit
`--plan-only` for this native trial.

The wrapper installs isolated test dependencies and uses disposable PostgreSQL,
tiny fictional Docker models and transient user systemd units. It installs no
service, sends no emails and changes no checkout, Git ref, live database, secret
or cookie configuration. Two GiB free in temporary storage is sufficient for its
small fixture; the installed PostgreSQL/Python images are reused. Docker and user
systemd access require the ordinary terminal. Evidence appears in
the selected output directory's `report.json` and
`model-proof/report.json`; both success and cleanup must be true.

Source bundles exclude checkout environment/session-key files and SimPaths model
inputs. Each committed tree receives the same recorded fictional-model adapters;
the report identifies those overlays separately. Loaded module hashes, process
identities and actual HTTP JavaScript/stylesheet bytes identify the
selected version. The rehearsal rejects changed/unlisted code and unsafe archive
paths, links and excessive files. It refuses a direct rollback pair with different
migration histories or changed result/cache/recovery/RPC code. Matching SQL by itself
does not establish compatibility for arbitrary releases; review API, artifact and
dependency changes when choosing another pair.

The native stages start the previous applications with retained downloads, active
SingleRun/batch containers and another owner's queued configuration. SingleRun
and MultiRun each have a public frontend and a private executor. Public settings
contain code/transport metadata only; their environment files contain no database,
SMTP or application secrets, and fresh-process guards reject private application
imports. Production request framing, authentication, admission and streaming run
over native Unix sockets. Only installed listener/peer setup is adapted to the
same non-root test UID; installed UID/filesystem isolation remains untested here.

Restarting both public frontends must leave both private PIDs, cookies, original
containers, attempts and shared reservations unchanged. Full version transitions
stop both public processes, then both private processes, and require successful
private drain receipts before a replacement starts. The candidate then
hands over to the previous version again. The model containers continue running;
ownership cookies, persisted credential bytes, Build state, Start/Pause controls,
charts/logs, download hashes and owner denials must survive both transitions.
Frozen specifications, policies, seeds, deadline, attempt and reservations must
remain unchanged. Running and queued work then complete the original seeds once,
and Reset/Leave release only settled capacity.

A separate native recovery fixture captures a verified database/filesystem backup,
including an empty shared SingleRun registry, retained intermediate summaries,
published/indexed fictional charts, approved Visualiser storage limits and
nonempty monitoring records, queued attachments and unpacked export changes.
Restoration must preserve their bytes, identities and permissions; the previous
code must serve the retained Visualiser publication without recalculation.
A private test-only future code bundle appends real checksummed migrations:
batch 32 → 33 and SingleRun 2 → 3
for the current reviewed pair; future fixture filenames follow the actual next
version rather than replacing an existing migration file.
Older startup migration routines must refuse both schemas without changing the
newer database. Restoration uses a separate empty database and private directory;
normal application entry remains gated until verified activation. The previous
code must then accept the restored schemas and serve the original owner's results,
while denying anonymous, other-owner and provider raw downloads. Original queued
settings/policy/seeds remain frozen and only one claim is permitted. The newer
source database is never downgraded or overwritten. Required-image availability is
stubbed only for this fictional backup fixture, as in the existing restore proof.

**Historical separated-process acceptance, 14 October 2026:** the previous
`82aad9a0c33440aed2f7f7a0c27dcd65bcc64afa` frontend and
`47dc95a9b8788a308ef3514693b8efe0c62c85ee` hosting pair had 22 batch migrations.
Its local archive/import/route/handover guards passed, including loading
all four actual service templates and fresh-process public import/credential
checks against both snapshots. Native acceptance of this refreshed rehearsal
passed in `application-update-rpc-retry-20261014-230649`. Both reports confirm
success and cleanup; all six private shutdown receipts have no errors. The
public-only restarts retained private PIDs. Update and rollback took 4.032 and
4.225 seconds respectively, preserving original containers, attempts, cookies
and download hashes. Original queued/running work completed seeds 606/607 once,
and all capacity was released. The isolated restore returned 200 for the original
owner and 403 for anonymous, second-owner and provider raw downloads. Synthetic
newer schemas were refused without modifying them. The accompanying
`verification.json` links reports, loaded-code/PID evidence and shutdown receipts
by checksum. These timings describe the small local fixture.

Tiny result downloads do not test a pending large ZIP builder
during private shutdown; include that case in further lifecycle acceptance.

**Historical combined-process evidence, 4 October 2026:** 31 local guards passed.
The local import checks serve each selected page directly through ASGI and read
its stylesheet source; native HTTP file transport is exercised by the supervised
stages. On 4 October, `application-update-20261004-231729` passed all six native
stages, including both application handovers and verified schema recovery. Both
reports confirm success and cleanup, including the separate backup fixture.
The first native attempt (`application-update-20261004-230040`) stopped before
either application started because the harness passed template paths instead of
their contents. Both reports confirm cleanup; that harness call is corrected.
This fixture covers application updates separately from SimPaths model-release
transitions. Package changes, real-model scientific compatibility, selected-host
deployment/boot hardening and real external side effects require their own
acceptance. A recovery point restores its capture-time state; it cannot undo later
user work or sent emails, and online capture omits live model output/memory.

For deployment updates, retain the previous tested code, build and dependency
versions, take a verified recovery point, and review schema and stored-format
compatibility before the handover. Stop the public frontends, drain their private
executors, then start the selected tested version against the retained state. For an incompatible schema
rollback, isolate the newer services/models and restore to a separate inactive
target; verify and activate that target before routing users or dispatching work.
Do not delete migration records to make older code start.

That historical run updated to JAS-mine-web `5262f02294c2cc6e55a457213f79c9d900dbdc30`
and SimPaths `032d2b4a9da6b494ca7255cb156e2385cec3ef20`, then returned to the previous
pair JAS-mine-web `e6db2a8f84b80f76f355c9b9ff15d1c69fb1507e` and SimPaths
`bc7e7c4651844192649160f2768ab9306862d00e`. The handovers took 2.980 and 3.484
seconds in this small fictional-model
fixture. Running and queued configurations each retained one attempt and completed
seeds 606/607 once; all capacity released after completion and Leave. The separate
native restore served the original CSV bytes with the original owner cookie and
returned 403 for anonymous, other-owner and provider raw downloads. Both older
migration routines refused the synthetic newer schemas without changing their data.
These timings describe the rehearsal, not a production deployment.

## Validation record

The local configuration/credential/probe/measurement tests, model tests and template
syntax checks are separate from the disposable PostgreSQL VM application proof.
Use `vm_proof.py` through JAS-mine-web's `scripts/test_batch_queue.py` to run the
actual shared application with a fictional executor, captured verification codes,
HTTPS cookies, worker completion, restart, health and fatal-dispatcher recovery.
No real SMTP or scientific simulation is used. Record the returned evidence path.

On 1 October 2026, the focused laptop check
`postgres-queue-20261001-130927` passed all 10 storage cases and all seven VM
application cases. The outer report confirms success and temporary-resource
cleanup; its `model-proof/report.json` records seven tests with no failures/errors.
Local checks also passed 76 model/deployment-helper tests and 17 existing generic
policy/HTTP tests. The sandbox HTTP check bounded selector waits in its test process
because cross-thread wakeups stalled; no application/test source was changed for
that workaround. Compose configuration and systemd syntax checks passed, with the
local Python path substituted only in the temporary unit used for syntax checking.
The local HTTPS rehearsal above now exercises real Nginx syntax and transport;
the actual host configuration still requires the installed VM.

On 4 October 2026, `https-rehearsal-20261004-003741` passed all 27 local helper
checks and all ten HTTPS rehearsal stages. Its 63 privacy/access requests checked
private files, traversal, aggregate delivery and owner/provider permissions through
real Nginx. The 520 MiB fictional source produced a 41,997,396-byte compressed ZIP.
A deliberately slow transfer was interrupted after 4,390,912 bytes and 34.25
seconds, then resumed after a fresh application restart. The complete archive
matched its original SHA-256/ETag, including manifest hashes, nine run settings
files and two distinct input bundles. Owner sessions, queued/completed jobs and
aggregate links survived restart. Physical source deletion and account revocation
blocked saved and resumed links while other retained output remained available.
Both `report.json` and `model-proof/report.json` confirm success and cleanup of
the temporary database, proxy and fixture files.

Earlier partial runs exposed rehearsal setup issues: the local parser's required
test flag, Nginx module temporary paths in a read-only container, Uvicorn's normal
SIGTERM exit, case-insensitive HTTP header lookup and the worker-only deletion
lock. These are corrected and covered locally. The test uses the existing cache,
authentication, session-secret and cookie rules; it does not change their design.
This evidence is a synthetic local transport proof, separate from the real model
and Visualiser browser proofs and from acceptance on the chosen deployment host.

Production acceptance still requires the chosen VM, its actual filesystem/proxy,
email delivery, boot/restart, interrupted transfer, backup restore and resource
measurements. Do not label template/unit tests as completed VM deployment.

The offline backup/restore proof passed all 55 focused database/deployment checks
on 3 October, across `postgres-queue-20261003-155508` and the corrected
`postgres-queue-20261003-160608` rerun. Native dump/restore, inactive gating,
interrupted recovery, exact row/file verification, existing sign-in and
owner/provider output permissions passed with fictional data and no real mail.
Temporary resources were cleaned up. See [BACKUP.md](BACKUP.md) for scope and
the additional staging-host recovery checks.

The expanded online proof passed all 122 cases in
`postgres-queue-20261003-191224`, with no failures, errors or skips and confirmed
disposable-database cleanup. It includes concurrent PostgreSQL writes, interrupted
attempt recovery, shared SingleRun saved exports/permissions, native GnuPG
round trips and scheduler/transfer fault recovery. These fictional-data checks do
not replace a recovery exercise or real SFTP/SMTP checks on the chosen host.
