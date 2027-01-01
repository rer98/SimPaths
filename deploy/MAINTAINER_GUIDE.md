<!-- (C) Copyright 2026, by Ross Richardson
Maintainer workflow for building, validating and publishing updated SimPaths web images.
@author ross richardson
-->

# Releasing an updated SimPaths web model

For a review with the SimPaths maintainers, see
`upstream-contributions/UPSTREAM_INTEGRATION_GUIDE.md` in
[solveit_SimPathsWeb](https://github.com/rer98/solveit_SimPathsWeb).
It maps the adaptations to the desktop or web behaviour they affect.
The release procedures below run independently of that guide.

Run these workflows from the SimPaths repository. They require the matching
web-enabled JAS-mine-core and JAS-mine-web revisions; **solveit_SimPathsWeb is not
required**. That repository retains historical research and evidence, with
compatibility commands for existing users.

UK SingleRun has one supported profile, `simpaths-uk-user-data`. Follow
[UK SingleRun with prepared defaults and the Visualiser](#uk-singlerun-with-prepared-defaults-and-the-visualiser).
This one image supports uploads, mixed inputs and **Use defaults**.
The fixed Quick Starts and configurable training session are retired.
The UK upgrade JARs no longer include those launchers. Historical sections
3 and 4 require their original matching source, tools, JAR and 2019 inputs.
For a new build use the [dedicated user-data context](WEB_IMAGES.md#full-image-builds).

For MultiRun, use the separate
[configuration and hosting adapters](multirun/README.md),
[retained model release workflow](multirun/RELEASES.md) and
[native installation runbook](multirun/VM.md).
For a model upgrade, first [review which parameters MultiRun exposes](#which-parameters-does-multirun-expose).

The [deployment readiness checklist](DEPLOYMENT_CHECKLIST.md) records the passing
evidence and remaining acceptance work for both services. The invited VPS preview
is now installed; use the [administrator guide](SIMPATHS_ONLINE_ADMIN_GUIDE.md)
for routine operations and the checklist for further installation or validation.

Before promoting a UK model, Visualiser or integration update, run the
[offline Visualiser coverage and browser checks](acceptance/VISUALISER_COVERAGE.md)
on public fixtures for each affected service. Resolve missing views and
record the review of new views with the release evidence.

When adopting a new upstream model, start with the
[country and release upgrade checklist](UPSTREAM_MODEL_UPGRADE.md).
It includes the next UK upgrade plan and a record to complete during each port.

## Which parameters does MultiRun expose?

**Developers maintain `MODEL_FIELDS` by hand in [multirun/schema.py](multirun/schema.py).**
Neither the Java annotations nor the upgrade tools generate this list.
It defines the model parameters researchers can supply in a configuration.

1. For an approved numeric setting, edit the `MODEL_FIELDS = {...}` block
   with the Java field name, type and default. For a boolean, edit the
   name and default in the following `MODEL_FIELDS.update(...)` block.
   Python combines these declarations when it imports the module.
2. When adding or removing a field, also edit `MODEL_FIELD_ORDER` in
   [multirun/browser_model.py](multirun/browser_model.py) in Java declaration
   order. The form uses this order and derives its types and defaults from
   the schema. A change to a display label alone belongs in `LABELS`.
3. Run the checks below. They report discrepancies between the lists and
   the Java declarations. They never rewrite either file or decide whether
   a newly introduced Java field should be offered online.

SingleRun reads the model's `@GUIparameter` annotations. MultiRun has its own
selection. For example, the December UK port offers `savingRate` in MultiRun
even though it has no GUI annotation. The annotated `savingReturns` is a
different economic input and is absent from this MultiRun selection.

| Question | Where to look |
| --- | --- |
| Which fields appear on the form? | [`BrowserModel.browser_form()`](multirun/browser_model.py) builds the form. `LABELS` supplies display text. Population and years are common settings. The first seed and repetitions belong to the experiment's seed plan. |
| Which settings are fixed? | [`schema.py`](multirun/schema.py) lists model values imposed by the service in `FIXED_MODEL`. `COLLECTOR_FIELDS` lists output controls and `REQUIRED_OUTPUT` locks a subset. |
| Why is a particular value locked for this dataset? | [`browser_model.py`](multirun/browser_model.py) reports locked fields, including the start year. [`prepared_dataset.py`](multirun/prepared_dataset.py) checks model values required by the prepared inputs. |
| Can an upload or a sweep set the value? | [`configuration.py`](multirun/configuration.py) validates form and YAML settings and generates the native arguments. [`browser_sweep.py`](multirun/browser_sweep.py) uses `MODEL_FIELDS` for sweep choices. Hiding a control alone leaves the server rules unchanged. |

### Review a proposed change

For the UK upgrade, agree the research questions with Matteo and the supported
model behaviour with David. For each field, decide whether it is fixed by the
dataset, shared across the experiment or variable by configuration. Record
whether it can be swept. A new model field currently becomes a sweep candidate
automatically. A configuration-only choice needs an explicit restriction in
both the form and validation.

To print the model list in display order, run this from the SimPaths repository
at the revision under review, using the [development environment](#1-checkouts-and-tools).
The defaults shown precede any dataset restrictions.

```bash
python3 -B - <<'PY'
from deploy.multirun.browser_model import LABELS, MODEL_FIELD_ORDER
from deploy.multirun.schema import MODEL_FIELDS

print("Java field\tDisplayed label\tType\tDefault")
for name in MODEL_FIELD_ORDER:
    field = MODEL_FIELDS[name]
    print(name, LABELS[name], field.kind, field.default, sep="\t")
PY
```

When adding or removing a parameter, review both lists, the native loader
and any dataset restrictions. Use the matching JAS-mine-web checkout in
`JASMINE_WEB_REPO`. Run these local checks for duplicate or missing fields,
Java declaration order, types, defaults, YAML, sweeps and prepared inputs.

```bash
python3 -B -m unittest deploy.multirun.test_configuration \
  deploy.multirun.test_browser_model deploy.multirun.test_browser_yaml \
  deploy.multirun.test_browser_sweep deploy.multirun.test_prepared_dataset
```

For each new choice, compare the review screen, generated native arguments
and value actually used in a run with the same inputs and seeds. Check that an
unsupported value is rejected. Record the results in the
[upgrade record](UPSTREAM_MODEL_UPGRADE.md#record-to-complete-during-each-upgrade).

## Updates after the first VM deployment

The first deployment is a recorded, tested starting release. Use the selected
qualified artifacts and keep unresolved advisories and unpublished fixes as
maintenance follow-ups. Waiting for a vendor to publish a future update does
not postpone the initial VM deployment. Review updates that are already
available according to their applicability and the affected workflows.

The existing tools support subsequent releases:

The [planned application-update coordinator](multirun/APPLICATION_UPDATES.md)
adds a durable pause for new MultiRun starts, automatic draining and detached
server execution. Its live mode is restricted to explicitly qualified,
same-schema interface/administration/notification changes. Running simulations
retain their containers; other application components use a drain. This needs
the initial schema-038 installation and installed-host acceptance before use.
For subsequent production drain packages, [prepare the release launcher](multirun/APPLICATION_UPDATES.md#prepare-an-automated-drain-release)
before qualification. Request the drain even when models or Visualiser workers
are busy so the coordinator can pause new starts.

| Change | Update route | Effect on accepted work |
| --- | --- | --- |
| Website code or Python dependencies | Stage the selected source and pinned environment; use the [application update/rollback runbook](multirun/VM.md#local-application-update-and-rollback-rehearsal) and relevant HTTP/browser checks | Public gateways can restart independently of private executors. Private-service/environment changes require the corresponding tested restart/recovery procedure |
| SimPaths, JAS-mine-core or embedded Java dependencies | Build new JARs and affected SingleRun images; qualify preparation, execution and outputs; [register a separate MultiRun release](multirun/RELEASES.md) | Existing prepared datasets, reviews, queued work and retries retain their original JAR, runtime image, runner and resource policy |
| Java runtime or model-image OS libraries | Pin and qualify a new immutable image; retain model/input identities where unchanged; register a new runtime-backed release | Existing containers and retained datasets keep their original image. A selected new default applies to new input preparations; SingleRun image changes apply to new sessions |
| Database or retained-file formats | Apply reviewed migrations with a verified backup and compatible application pair | Compatibility determines whether code rollback is sufficient or an inactive restore and maintenance period are needed |
| Host OS, Docker or PostgreSQL packages | Use the host's supported update procedure and installed-host checks | Some updates need process restarts or a reboot; schedule the required drain or maintenance period |

For each release:

1. Select exact source/dependency versions and classify the affected components.
   Build candidates in an isolated workspace. Reuse prepared populations only
   when construction/serialization compatibility is established; input or
   population-construction changes may require fresh preparation.
2. Run checks appropriate to the change, including affected model/browser
   workflows, permissions, limits and cleanup. Scan the resulting exact artifacts
   and review relevant vendor advisories. Record scientific compatibility checks
   when model or calculation dependencies change.
3. Stage the candidate without changing the active catalogue/default. Retain
   the previous code, pinned environment, images and release manifests. Take and
   verify the backup required by the selected update procedure.
4. Activate the qualified candidate using the application and model-release
   runbooks. A running service loads a selected MultiRun default on restart;
   changing the registry alone does not hot-swap it. Accepted work stays pinned.
5. Verify sign-in, existing results, new submissions, reservations and service
   responsiveness. Keep the previous release for rollback and keep every image
   referenced by the retained registry available for startup/preflight.
6. Roll back through the reviewed compatible route if acceptance fails. A schema
   or retained-format change can require an inactive backup restore; an older
   application must not be forced to open an unsupported database.
7. Update the deployment inventory, acceptance evidence and maintenance list.
   Recheck unpublished fixes during later release preparation and qualify them
   when available. Do not rewrite old evidence or patch frozen job artifacts.

The 20 October rehearsal already verified public-only restarts, compatible
update/rollback and preservation of running containers, queued work, ownership,
reservations and results for its exact selected pair. The
[deployment checklist](DEPLOYMENT_CHECKLIST.md#earlier-model-and-application-update-evidence)
retains the evidence and limitations. That proof does not qualify arbitrary new
dependencies, scientific models or the eventual installed host. The existing
procedures provide the workflow; each later candidate supplies its own evidence.

### MultiRun version availability and retirement

Deploy the matching frontend and model adapter together. The
[release runbook](multirun/RELEASES.md#live-availability-controls) separates live
new-work approval from immutable execution identities. `available` permits new
experiments; `existing` permits only additions/preparation within original owned
experiments; `recovery` closes both while preserving already accepted work and
eligible retries. Select another available default before restricting the current
one. Default selection alone does not withdraw the old version.

The private runtime checks unused `recovery` bundles hourly. It protects the
current/rollback/loaded release, unfinished work and retained inputs, waits at
least 30 continuously unreferenced days, and verifies a recovery archive before
removing the active bundle. Availability and retirement controls can change
without interrupting jobs. New registration/default selection/restoration still
needs the reviewed application restart to load the new inventory. Archives are
included in online/offline backups; restoring one explicitly starts it in
`recovery`, without approving new work or selecting it as default.

The mutable catalogue format is now `simpaths.multirun.releases.v2`. V1 catalogues
remain readable; lifecycle writes upgrade control metadata only. Older v1-only
hosting code rejects v2, so include this file-format compatibility when choosing
an update/rollback pair. Use a compatible reader or the verified inactive restore
route. Shared Docker runtimes are not automatically pruned; preserve exact IDs
from active releases and archived recovery receipts and archive image bytes
separately. See the runbook for commands, references, limits and native evidence.

## 1. Checkouts and tools

Use Linux, Java 25/JDK, Maven, local Docker, Python 3.11+ and Chromium via
Playwright. Docker Compose is additionally needed for the optional Compose test.
Keep the model, core and frontend revisions together in release records.

Set these paths for your own checkouts and virtual environment:

```bash
export JASMINE_WEB_REPO=/path/to/JAS-mine-web
export JASMINE_CORE_REPO=/path/to/JAS-mine-core
export SIMPATHS_TEST_ENV="$HOME/.venvs/simpaths-web"

python3 -m venv "$SIMPATHS_TEST_ENV"
"$SIMPATHS_TEST_ENV/bin/python" -m pip install \
  -r "$JASMINE_WEB_REPO/requirements-vm.txt" \
  -r deploy/acceptance/requirements.txt
"$SIMPATHS_TEST_ENV/bin/python" -m playwright install chromium
```

Install Playwright's Linux system prerequisites if its browser launch reports
missing libraries. The browser environment also runs an isolated frontend during
Quick Start acceptance. Shared image-build and README-update helpers themselves
use only the standard library and Docker CLI; they do not start the frontend.

`--frontend PATH` overrides `JASMINE_WEB_REPO`. The compatibility default is
`~/git/JAS-mine/JAS-mine-web`. The release builder accepts `--core PATH`; otherwise
it uses a sibling `JAS-mine-core` checkout. No checkout needs to live under a
particular user's home directory.

Use `--work-root PATH` on the release builder to choose accessible temporary
storage (compatibility default `/tmp/codex-rer`). Keep the evidence directory on
persistent storage and leave headroom for Docker image layers and simulation output.

## 2. Choose the appropriate update

| Change | Route |
| --- | --- |
| User guide or public inputs | Package the [user-data image](WEB_IMAGES.md#full-image-builds) and check the guide and **Use defaults** in a fresh session |
| Java or runtime code | Build and test core and SimPaths, then rebuild and qualify the user-data image |
| Frontend-only behaviour | Update and test JAS-mine-web against the existing user-data image |

### Historical Quick Start prerequisites

Commit release source and deployment-tool changes before building Quick Start
releases. The builder checks both Java repositories for changes and untracked
source/deployment files. It permits local changes to `input/DatabaseCountryYear.xlsx`
and `input/EUROMODpolicySchedule.xlsx` because that release route takes inputs from
the prepared image, not those workbooks. **If those input changes are intended for
the release, create a fresh prepared base; they are not incorporated by reuse.**

The existing prepared-profile and query-account checks detect structural/profile
and packaging problems. They cannot establish scientific compatibility with every
model change. Review population-construction changes before reusing saved people.

### UK SingleRun security rehearsal

Use a fresh output directory directly inside `TMPDIR`. Keep the same
temporary root as other local simulation trials so the heavy-work lock is
shared. Run from a complete checkout with the approved public survey,
the 16 UKMOD outputs and the supplied workbooks. Have Docker, Chromium,
the paired frontend, Java 25 and a populated offline Maven repository available.
The UK user-data image is the only candidate. No previous image is required.

For committed code, prefer isolated clones. This command checks the selected
revisions without creating clones or starting Docker.

```bash
export TMPDIR=/tmp-codex
trial="$TMPDIR/security-refresh-$(date -u +%Y%m%d-%H%M%S)"
"$SIMPATHS_TEST_ENV/bin/python" deploy/acceptance/run_isolated_security_refresh.py \
  --frontend "$JASMINE_WEB_REPO" --core "$JASMINE_CORE_REPO" \
  --maven-repository "$MAVEN_REPO" --output "$trial" --dry-run
```

Set `MAVEN_REPO` to the absolute path of a dedicated cached Maven repository.
Remove `--dry-run` to run the rehearsal. Allow at least 14 GiB initially.
Python installation and Dockerfile package updates need network access.
The driver protects the original JARs, workbooks and catalogue, verifies the
isolated Python environment against the selected checkout, then runs the
native acceptance driver in the private clone. Keep both `$trial/report.json`
and `$trial-acceptance/report.json`.

To check an uncommitted candidate in a disposable checkout, use the native
driver directly. It builds in those working directories and can replace the
local JARs. Use a different output path for every attempt.

```bash
"$SIMPATHS_TEST_ENV/bin/python" deploy/acceptance/run_security_refresh.py \
  --frontend "$JASMINE_WEB_REPO" --core "$JASMINE_CORE_REPO" \
  --maven-repository "$MAVEN_REPO" --output "$trial" --dry-run
```

The dry run prints the planned commands and browser cases. A real run performs
the following checks.

1. Record the selected sources and inputs. Install JAS-mine-core and package
   SimPaths with Maven offline, including tests.
2. Build one uniquely tagged user-data image. Verify the packaged JAR,
   immutable image identity and input hashes. Cache pruning is opt-in through
   `--prune-build-cache`. Keep the build and browser space checks in place.
3. Use a disposable PostgreSQL database and separate frontend and executor
   processes. In three fresh browser sessions verify **Use defaults**, a
   mixed UKMOD schedule using an uploaded file and 15 bundled files, then
   a population CSV and all 16 UKMOD files supplied through the upload controls.
   The first two cases confirm preparation and Build availability. The upload
   case also checks cancellation, repeated Builds, Reset, query restrictions,
   output downloads and AI permissions.
4. Require Leave in each case, successful private shutdown, cleanup and
   unchanged source, JAR and image identities. The rehearsal never promotes
   an image. Review vulnerability scans and the separate host checks before
   any production release.

If the native driver stopped after recording the image, verify that no
disposable resources remain. From the **same checkout and Python environment**,
repeat the native command with a new output and
`--resume-from /absolute/path/to/failed-native-output`. For an isolated build
use its existing private clones, virtual environment and the failed
`$trial-acceptance` directory. The retry verifies the recorded sources,
runtime, image and inputs and repeats all three browser cases. Retain both
reports. A retry is a native check and does not change the failed outer
receipt. If the build was incomplete, inputs changed or the receipt came
from the old four-profile rehearsal, start a new qualification.

These local processes use the same test account. They test native framing, real
models and browser behaviour; they do not prove the installed distinct-user
permissions, firewall or filesystem quotas. Follow the selected-host readiness
checks before exposing the service publicly. The SingleRun rehearsal does
not register a MultiRun release.

To test restart and outage handling independently, using fictional model data with
real local TLS, Nginx, PostgreSQL and Unix sockets:

```bash
TMPDIR=/tmp-codex "$SIMPATHS_TEST_ENV/bin/python" deploy/acceptance/run_https_rehearsal.py \
  --frontend "$JASMINE_WEB_REPO" --private-rpc \
  --output "/tmp-codex/singlerun-https-rpc-$(date +%Y%m%d-%H%M%S)"
```

This checks ownership, controls, downloads, public/private restarts and retained
capacity. It does not install system services or perform a backup/restore.

For ordinary compilation or the interactive-image route, run:

```bash
mvn -f "$JASMINE_CORE_REPO/pom.xml" -Djava.awt.headless=true install
mvn -Djava.awt.headless=true package
```

## 3. Historical Quick Start builds

The default bases are the current 20,000/50,000 images in
`JAS-mine-web/deploy/simpaths/models.json`. They must already be present in local
Docker. Use `--catalogue PATH` for another catalogue, or supply `--base-20000 IMAGE`
and/or `--base-50000 IMAGE` for different prepared bases. Explicit bases let a new
maintainer release without any historical laptop images.

Use a new evidence directory, inspect the plan, then run it:

```bash
release_results="$HOME/simpaths-releases/quickstart-$(date +%Y%m%d-%H%M%S)"

"$SIMPATHS_TEST_ENV/bin/python" deploy/web-quickstart/build_release.py \
  --core "$JASMINE_CORE_REPO" --output "$release_results" --dry-run

"$SIMPATHS_TEST_ENV/bin/python" deploy/web-quickstart/build_release.py \
  --core "$JASMINE_CORE_REPO" --output "$release_results"
```

Add `--population 20000` or `--population 50000` to both commands to release one
profile. Omitting it releases both sequentially. Maven can download dependencies;
add `--offline` to use only the local cache. The builder runs Maven tests/install
for core and tests/package for SimPaths even if you compiled them earlier.

For each image it verifies the prepared profile and input contents, refreshes
runtime code and OS packages, verifies the query-account migration receipt, and
runs isolated browser acceptance at the recommended allocation. It records image
IDs, source commits, frontend worktree status and hashes in `status.json`. It writes
`models.quickstart.json` only when all selected profiles pass. The browser suite
checks Build/Step/Start/Pause/Reset, charts, SQL restrictions, outputs, storage
cleanup, private networks and backend authentication.

The temporary contexts are removed. Evidence and candidate images remain after
failure so they can be inspected or acceptance retried; failure does not promote
an image. Read the failed stage's `.log` and browser `report.json`. To retry an
already-packaged candidate without rebuilding, use its exact tag:

```bash
"$SIMPATHS_TEST_ENV/bin/python" deploy/acceptance/run_browser_acceptance.py \
  --image YOUR_CANDIDATE_TAG --population 20000 \
  --detailed-access --deployment-profile --storage-check \
  --output "$HOME/simpaths-releases/acceptance-retry-$(date +%Y%m%d-%H%M%S)"
```

Use the matching population. A successful retry supplements the packaging record;
it does not rewrite the failed release record. Keep both directories beneath the
evidence root supplied during promotion.

### Creating the first or a replacement prepared base

Follow [Quick Start preparation and packaging](web-quickstart/OPERATIONS.md) after
building the JAR. For each required population, prepare a new external package,
package it, and build a locally tagged image. Then pass that tag to
`build_release.py --base-20000 IMAGE` or `--base-50000 IMAGE`. This subjects the
new prepared population to the same release and browser checks as an existing
base. Keep reusable prepared packages and their receipts; remove temporary Docker
contexts when finished. Preparation retains substantial diagnostic data.

## 4. Historical Quick Start promotion

Use exact candidate tags from the release output, after successful acceptance:

```bash
"$SIMPATHS_TEST_ENV/bin/python" deploy/web-quickstart/promote_release.py \
  --evidence "$HOME/simpaths-releases" --image YOUR_CANDIDATE_TAG
```

Repeat `--image` for both profiles. Inspect the preview, then repeat with `--apply`.
The default evidence root, when omitted, is `~/simpaths-benchmarks` for compatibility.
The release builder's `--promote` option performs this step automatically only
after all selected profiles pass, using the parent of its output directory.

Promotion requires packaging evidence and a passing browser report for the same
local image ID. It updates selected entries rather than replacing the catalogue.
Cleanup preserves all discovered `models*.json` references under the frontend,
explicit `--protect-catalogue`/`--keep-image` references, images used by running or
stopped containers, and one locally available validated rollback per population.
Only evidenced release tags are retired; it never globally prunes Docker. Use
`--keep-image` for any additional prepared bases or rollback versions you need.
Do not edit catalogues or run other image builders concurrently with promotion.

Commit the updated deployment catalogue in JAS-mine-web. Restart the frontend
to load it and launch fresh sessions to check the expected configuration and guide.

## 5. Current UK SingleRun release

### UK SingleRun with prepared defaults and the Visualiser

The public UK landing page offers one launch, `simpaths-uk-user-data`.
Keep the public population, UKMOD outputs, policy schedule and supplied
workbooks in the image. Verify **Use defaults** in a fresh session and
exercise uploads separately. Neither case needs a second model image.
**The ordinary interactive image builder omits
the Visualiser unless you supply a verified bundle.**

1. Agree the intended changes, omissions and shared tests before qualification.
   Start with clean, matching SimPaths, JAS-mine-core and JAS-mine-web
   revisions. For a full Java build, [build and check the paired UK JARs](WEB_IMAGES.md#check-the-paired-uk-build).
   Review the comparison with the previous deployment and keep the receipt
   path in `PAIR` for the image builder. Record the model and web revisions,
   receipt digest, JAR digest, approved
   public input inventory, Visualiser revision and bundle manifest digest.
   Check the year, policy files, preparation workbooks and output columns
   against the release being packaged. Exclude local uploads, generated
   working databases and modified session workbooks.
2. Follow [Package the worker and dashboard](singlerun/README.md#package-the-worker-and-dashboard)
   with `JASMINE_WEB="$JASMINE_WEB_REPO"`.
   Use a unique tag and record the immutable
   image ID. Match its bundle label to the release record. Keep
   `USE_PREPARED_SIMULATION_POPULATION=false`. Build must still sample
   the population. Keep concurrent Build disabled unless qualified for
   this session allocation.
3. Select the candidate in an isolated catalogue. Install the matching
   dashboard for the private executor using the
   [installation and rollback instructions](singlerun/README.md#installation-and-rollback).
   Check the model allowlist, file ownership and service preflight.
   The worker runs inside each SingleRun container. For the VPS, preserve
   `session_storage.accounting=docker-quota` in the isolated catalogue and
   verify the image declares `org.jasmine.storage-accounting=quota-v1`.
   Follow the [packaged quota checks](web-user-data/DEFAULTS.md#storage-check-during-image-builds).
   The development catalogue defaults to file accounting.
4. Follow the [preparation comparisons](web-user-data/DEFAULTS.md#paired-preparation-checks)
   and the [browser and host checks](#browser-and-host-checks). Record
   the candidate ID, settings, observed results, remaining limitations
   and any failed attempts with their resolution. Keep the previous
   catalogue, image, web release, viewer and settings together for rollback.

### Interactive images without the Visualiser

After the paired UK build, use a fresh tag for local acceptance.
Run this example from the SimPaths checkout.

```bash
suffix="candidate-$(date -u +%Y%m%d-%H%M%S)"
python3 -B deploy/build_local_images.py --profile user-data --tag-suffix "$suffix" \
  --paired-build "${PAIR:?Select the verified UK build receipt}"
```

Omitting `--profile` also selects user-data. An untagged build
updates the local user-data alias. Cache pruning is optional and
shared across projects. See the [image operator notes](WEB_IMAGES.md)
for storage checks and context packaging.

### Interactive browser scripts

Start a dedicated local frontend using JAS-mine-web's VM development
configuration and a private PostgreSQL DSN. Check that the catalogue
selects the candidate and restart the frontend after any catalogue changes.
Leave any manual test session first if capacity is one. These scripts
create and delete their own sessions. The default URL is
`http://127.0.0.1:5001`. Use `--url` for another test frontend.

The [security rehearsal](#uk-singlerun-security-rehearsal) runs the three cases
automatically. For a standalone run, select `--case defaults`, `--case mixed`
or `--case user-data` and choose a new output for each. The last case tests
uploads using the public population and UKMOD fixtures in the SimPaths checkout. Use `--repo PATH` for another fixture
checkout. Check the report for `passed` before continuing.

```bash
interactive_results="$HOME/simpaths-releases/interactive-$(date +%Y%m%d-%H%M%S)"
"$SIMPATHS_TEST_ENV/bin/python" deploy/acceptance/run_user_data_browser_acceptance.py \
  --output "$interactive_results/user-data"
```

Acceptance with a compatible research dataset remains a separate required
validation when one is available. Public examples alone cannot establish
compatibility with other datasets.

For interactive releases, record IDs with `docker image inspect IMAGE --format
'{{.Id}}'` and retain them with the reports. The browser scripts do not themselves
create a full Docker-image vulnerability report.

### Browser and host checks

Record the ordinary upload script result separately from the following
checks for the user-data candidate with the Visualiser. Use fresh sessions
and public inputs. Exercise the actual browser, gateway, private executor
and packaged Java server together.

- **Start and Build.** Test the supplied defaults and uploaded inputs.
  Check **Leave** on the startup page and confirm the old session is
  inaccessible. In a new session, wait for the startup window to close
  before editing the sidebar. Set a distinctive population, end year and
  seed. Verify the submitted values at Build. When the browser sends
  `?schedule=1`, the queue flag must stay out of the model parameters.
- **Input Files.** Check search across folders, the active and example
  schedules, read-only viewing and rejected writes. Edit and restore a
  model workbook before Build. Confirm the run snapshot contains the
  intended edit, the prepared inputs remain intact and Build locks writes.
- **Results.** Follow the [Visualiser coverage checks](acceptance/VISUALISER_COVERAGE.md).
  Confirm the link first appears when a publication is ready. Check a
  run without CSV export separately. Reset and rebuild, read an earlier
  chart during the next simulation, then compare both runs, change the
  baseline and check the XLSX and PNG downloads. Confirm another session
  cannot read those results.
- **Waiting Build.** Request Build during results preparation. Check
  automatic start and dismissal of the notice, cancellation and retry.
  Test **Build now** only where overlap has been enabled and qualified.
- **Tab lifetime.** Close the Visualiser, reopen it and then close the
  simulation page. Read a different chart after the grace interval and
  reopen the simulation without creating another session. Verify explicit
  Leave revokes both pages immediately. In a separate trial close the last
  tab and record delivery of both close reports and the cleanup time.
  Check the configured `VM_SESSION_CLOSE_GRACE_SECONDS` (default 10).
  Reopen during that interval and confirm that pending cleanup is cancelled.
  Chromium may bypass Playwright interception for a pagehide keepalive
  request. Use a reachable same-origin endpoint and check server receipts.
- **Installed host.** On an isolated installation verify actual enforced
  session storage, low-space refusal and recovery with the intended quota.
  Record the effective CPU, memory, swap, application heap and preparation
  worker heap limits. Check the running service against its catalogue.
  For example, a trial with a 3 GiB application heap does not qualify a
  4 GiB heap simply because both containers have 5 GiB. Check memory
  pressure, working set, file cache and OOM events. Confirm
  Leave, last-tab expiry and idle expiry each remove the test container,
  private workspace and session reservation. Check that another user can
  launch when the slot is released. A simulated cleanup claim alone cannot
  establish host cleanup. Keep the current admission limits for these tests.

Stop promotion on a mismatch. Review all coverage warnings and record any
accepted limitations. Qualify mixed SingleRun and MultiRun demand separately
before increasing shared capacity. Check any updated guide in a fresh session
against the exact candidate image.

## 6. Additional deployment checks and transfer

### Historical Quick Start checks

The two commands below use the retired Quick Start profile. For UK user-data
releases, follow the [browser and host checks](#browser-and-host-checks).

```bash
"$SIMPATHS_TEST_ENV/bin/python" deploy/acceptance/run_two_session_acceptance.py \
  --output "$HOME/simpaths-releases/two-session-$(date +%Y%m%d-%H%M%S)"

"$SIMPATHS_TEST_ENV/bin/python" deploy/acceptance/run_vm_acceptance.py \
  --output "$HOME/simpaths-releases/compose-$(date +%Y%m%d-%H%M%S)"
```

Both default to the catalogue's Quick Start 20,000 image; `--image` selects a
candidate. Two-session acceptance uses two 4 GiB / two-CPU containers; its measured
short-test admission limits are 8 GiB available RAM and 6 GiB root-disk free space.
These are not production sizing guarantees. Compose testing is HTTP/development
mode and is not proof of production host firewall, quota or HTTPS isolation.

### Transfer

Transfer validated images using JAS-mine-web's `deploy_prebuilt_vm.py`, which can
be invoked by its absolute path from SimPaths. Follow JAS-mine-web's maintained
`deploy/SESSION_SECURITY.md`, staging acceptance instructions and
`docs/vm-deployment.md` for host validation, transfer and activation. Use recorded
image IDs and run image vulnerability scans before production publication. Avoid
the legacy source-build transfer route for prepared Quick Start images.

## Fast checks when editing these workflows

```bash
"$SIMPATHS_TEST_ENV/bin/python" -m unittest discover -s deploy -p 'test_*.py'
"$SIMPATHS_TEST_ENV/bin/python" -m unittest discover -s deploy/web-user-data -p 'test_*.py'
"$SIMPATHS_TEST_ENV/bin/python" -m unittest discover -s deploy/acceptance -p 'test_*.py'
```

The user-data tests run H2 checks using a local `singlerun.jar`. Set
`SIMPATHS_COMPACTION_TEST_JAR` to its absolute path if it is outside the
repository root. These checks use temporary databases and public fixtures.
Docker builds and simulation acceptance are separate steps.
Generic image-tool tests live in JAS-mine-web's `tests/test_deployment_*.py`.

## Local user-data memory trials

The user-data preparation worker exits before Build. The application JVM stays
alive, so preparation must fit the worker plus that waiting application inside
one container. The user-data catalogue now uses the tested 4 GiB application heap
and 5 GiB container allowance. This local comparison still explicitly selects
both limits and tests two preparation-heap settings without editing the catalogue:

| Setting | First case | Second case |
|---|---:|---:|
| Preparation maximum Java heap | 3 GiB | 4 GiB |
| Application/model maximum Java heap | 4 GiB | 4 GiB |
| Container memory / admission reservation | 5 GiB | 5 GiB |
| Docker CPU allowance | 2 | 2 |
| Container swap | Disabled | Disabled |

Each case uploads the public examples, prepares twice before the first Build,
then runs 50,000 people from 2021 through 2026 with seed 606, resets, rebuilds and
runs through 2026 again. It verifies the preparation worker's actual heap command
and exit before Build, all six annual summary rows, permissions and cleanup.
The second preparation tests a surviving application and warmed caches; compare
the same numbered pass between cases. Stage timings and sampled combined RAM
are retained. Garbage-collection counters are not measured by this procedure.

Both preparations occur before the first Build. The startup controller locks
dataset uploads, review and preparation after Build begins; Reset retains that
lock and the confirmed inputs. Preparing another dataset after a simulation
therefore requires a fresh session in the current workflow. These trials do not
measure preparation alongside an application that retains a previously built
model. Any future same-session re-preparation feature needs verified model/
database cleanup or an application restart and its own combined-memory test.

Keep the laptop otherwise idle and connected to power. Enable networking for
the image build; the simulation cases use local inputs and make no AI-provider
calls. Docker, Chromium and `postgres:17-alpine` must already be available. Allow
at least 8 GiB free on the root and evidence filesystems **after** the image build;
the runner checks again before each case. It takes the existing research sequence
lock in the output parent directory to exclude overlapping benchmark work there.

Keep internet access enabled throughout the comparison if your Docker
configuration uses an online credential helper, such as `docker-credential-gcloud`.
The Docker SDK can request registry credentials for each tiny local heap-variant
build, even with `pull=False` and build networking disabled. That helper may need
to refresh its login online. A DNS/credential-refresh failure before the first
case starts is a setup failure; reconnect and rerun with a new output directory.
The scientific calculations themselves use local inputs and services.

After Java changes, build the core into the isolated Maven cache and package the
model. The cache must contain current dependencies; omit `-o` if it needs refilling:

```bash
cd ~/git/SimPathsWeb/JAS-mine-core &&
mvn -o -Dmaven.repo.local=/tmp-codex/java-security-rebuild-20261014/maven-repository \
  -Djava.awt.headless=true -DskipTests install &&
cd ../SimPaths &&
TMPDIR=/tmp-codex mvn -o \
  -Dmaven.repo.local=/tmp-codex/java-security-rebuild-20261014/maven-repository \
  -Djava.awt.headless=true \
  -Dtest=SimPathsPreparationHeapTest,SimPathsUserDataStartupTest,SimPathsPreparationStorageTest package
```

Build one user-data candidate under a separate tag. This includes current package
security floors but does not replace or requalify any deployed image:

```bash
cd ~/git/SimPathsWeb/SimPaths &&
TMPDIR=/tmp-codex ~/simpaths-browser-tests/venv/bin/python deploy/build_local_images.py \
  --frontend "$HOME/git/JAS-mine/JAS-mine-web" \
  --profile user-data \
  --work-root /tmp-codex/user-data-memory-image-contexts \
  --docker-storage-path / \
  --tag-suffix memory-20261015
```

Then run both cases without further intervention:

```bash
cd ~/git/SimPathsWeb/SimPaths &&
TMPDIR=/tmp-codex ~/simpaths-browser-tests/venv/bin/python \
  deploy/acceptance/run_user_data_memory_trials.py \
  --frontend "$HOME/git/JAS-mine/JAS-mine-web" \
  --image simpaths-interactive:uk-user-data-memory-20261015 \
  --output "/tmp-codex/user-data-memory-$(date +%Y%m%d-%H%M%S)"
```

The runner verifies the packaged JAR against the local rebuilt JAR and creates
two tiny image variants differing only in `SIMPATHS_PREPARATION_HEAP_MIB`. Both use
the same immutable base image. Bundled workbook versions are identified by that
image; local upload files and test/service sources have separate recorded hashes.
Do not edit those sources or rebuild the JAR while the comparison runs. Reversing
the order is supported with `--preparation-heap-mib 4096 3072` in a new output
directory; one completed pass in each order would help separate cache/order effects.

`comparison.md` summarises preparation times and whole-session RAM peaks.
`report.json` links each case's private logs, effective settings and annual output
checks. Microdata remains inside each disposable session and is removed during
cleanup; small annual summaries and their hashes remain. Sampling gaps, changed
limits, unexpected workers/restarts, failed preparation and unconfirmed cleanup
fail the trial. A successful trial is workload-specific evidence, not proof that
every uploaded dataset or simulation horizon fits 5 GiB. Representative research
inputs and hosted concurrency still require validation before changing defaults.

### First native memory comparison — 16 October 2026

Both cases passed in
[`/tmp-codex/user-data-memory-20261016-120123/report.json`](/tmp-codex/user-data-memory-20261016-120123/report.json).
The complete sequence took approximately 64 minutes, with four successful
preparations and four full 50,000-person simulations through 2026. Each case
used a 4 GiB application heap, a fixed 5 GiB container, two CPUs and no swap.

| Preparation maximum heap | First preparation | Second preparation | Sampled peak working RAM, whole session |
|---|---:|---:|---:|
| 3 GiB | 386.1 seconds | 380.0 seconds | 3.559 GiB |
| 4 GiB | 377.8 seconds | 368.0 seconds | 3.505 GiB |

The actual worker heaps were checked and both preparation workers in each case
were confirmed gone before Build; only the original application JVM remained.
Reset/rebuild, all six annual summary rows, restricted SQL, downloads,
permissions, private RPC shutdown and disposable-service cleanup passed. The
downloaded HealthStatistics CSV hashes match between heap cases for the same
numbered simulation; this does not establish equality of every output file.

The larger preparation heap was about 2–3% faster in these observations, but
there is only one case order and no GC-counter measurement. That difference
does not establish a repeatable speed benefit or justify increasing the heap
solely for performance. Both settings fit this tested workload in 5 GiB; larger
uploads, other horizons and hosted mixed load remain to validate. Total charged
container RAM reached the 5 GiB limit in both cases, including reclaimable file
cache. Use the full container allowance for scheduler admission, not the lower
sampled working-memory peak. The trials did not edit production settings. After
their successful completion, the user-data catalogue was updated to request a
4 GiB application heap and 5 GiB container/reservation. The preparation-worker
default is now also 4 GiB, retaining the operator override for smaller heaps.
Rebuild the model JAR and user-data image to apply the Java default; the existing
memory candidate was already verified at 4 GiB through its explicit override.
Reload the SingleRun services and use new sessions to apply catalogue changes.

Outstanding [SingleRun population/horizon qualification](DEPLOYMENT_CHECKLIST.md#user-data-singlerun-population-horizon-and-responsiveness-todo)
will check 20,000/50,000-person longer projections under the current 4-GiB
application heap, 5-GiB container and 2-vCPU allowance, including visible chart
updates, controls, observer/history memory and reset/rebuild. The agreed
user-data policy retains a maximum requested initial population of 50,000 for
interactive speed, with no fixed upper finishing year; test horizons do not become year caps.

### Deferred SimPaths maintenance suggestions: preparation performance

Deferred by agreement on 16 October 2026 for later work or consideration by the
SimPaths maintainers. These are potential improvements to the shared model's
input preparation, benefiting both desktop and web users. Shared parser changes
belong in SimPaths maintenance; any concurrent orchestration should be designed
for reuse by the relevant entry points. They are separate from the current web
deployment/resource changes. No upstream issue or message has been sent for
these suggestions.

The retained CPU counters already show more than one CPU being used during
preparation. Between the first and last samples wholly within each preparation
stage, container CPU time divided by elapsed wall time averaged 1.431/1.413
vCPUs for the 3 GiB heap and 1.409/1.383 for the 4 GiB heap (first/second pass).
That is approximately 69–72% of the two-vCPU allowance. These counters cover the
whole container, including both JVMs and background threads, and omit the stage
edges between samples. They do not identify each importer's CPU or I/O cost.

- [ ] Measure elapsed/CPU time, working memory and I/O for population import,
  donor-file conversion, donor database creation and tax-unit calculation.
- [ ] Evaluate bounded streaming of donor files: the current converter calls
  `Files.readAllLines`, splits rows and retains selected data from all files.
  Preserve column selection, row ordering, escaping and validation.
- [ ] Evaluate two threads within the existing preparation JVM, overlapping
  population import with donor-file conversion after shared settings are
  initialised. Check shared state and retain sequential database writes, joined
  failure/cancellation handling and the same final validation/install boundary.
  Measure combined memory and disk contention within the existing limits.
- [ ] Consider bounded tax-unit calculation and batched persistence separately.
  The current loop uses one Hibernate persistence context, which must not be
  shared across concurrent threads. Parallel work needs detached input/results
  or independently owned contexts and deterministic table-value checks.

These are unimplemented performance candidates, not measured speedups. Use the
serial implementation as a reference and verify prepared table contents before
promoting any optimisation.
