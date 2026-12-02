<!-- (C) Copyright 2026, by Ross Richardson
Private VM aggregation, pinned chart builds and the development connection.
@author ross richardson -->

# VM to Policy Impact Visualiser connection

## Shared presentation refresh, 25 October 2026

The refreshed existing Visualiser PR branches share the Getting Started folder
help with the hosted build. `FolderStructureHelp.js` handles mouse, keyboard and
touch access and keeps its tooltip below the link within the viewport. The
connected branch also owns the highlighted source summary, accurate processing
guidance and preservation of scenario choices when configurations arrive.

For these sources the builder copies and fingerprints the shared component and
uses the native selection behavior. It keeps the compatibility adaptations for
older pinned source revisions. Online/saved-source controls, authenticated
requests, experiment polling, cache recovery and download permissions remain in
the SimPaths integration. Scientific calculation source is unchanged by this
presentation refresh. The already deployed preview is not changed by preparing
or pushing these PR branches; a new deployment still requires its normal build
and acceptance steps.

Standalone App acceptance uses the maintained application before the separate
site-specific gate. The repository's normal `index.js` imports the maintainer's
ignored `PasscodeGate.js`; that file is needed for a fresh standalone production
build and is not supplied or changed by this refresh.

The opt-in development connection opens the maintained Visualiser application
from an experiment's Results page. Its original header, topic sidebar, variable
descriptions, explanatory panels, logos and credits come from Reese's source.
The VM reads its verified native Person and BenefitUnit
CSVs and publishes aggregate rows through an authenticated API. The browser does
not fetch VM CSVs, databases, raw records, private per-run summaries or logs.

The MultiRun header shows **SimPaths** with **LIFE COURSE MICROSIMULATION** beneath
it. Visualiser and guidance-page navigation uses **Return to SimPaths
Online**. **SimPathsWeb** remains the development project name, and **JAS-mine-web**
is the underlying web software; those technical names are not the service title.
The Visualiser labels service-generated output **Online results**, alongside
**Visualise Locally Saved Data** for output selected from the user's computer.

The updated development connection uses Reese's 7 October multi-scenario charts
and seed-paired calculations, plus her 9 October README update at
`fdd05894c535b4d442d458a546c4b6e6e97f7247`. Ross's two proposed PR branches merge
that revision; the tested connected source revision is
`b981df532220144f8e1a7936c557eef5c05deb5a`. The baseline and all selected
alternatives are shown together, with individual scenario toggles and named exports.

This remains a development preview for owner-supplied inputs and explicitly
verified public Quick Start datasets. Other provider data remains unavailable.
The implementation's level suppression is `total_sample < 20`, pooled across
runs; the newest upstream README instead describes `min_sample < 20`. Paired
impact fields are calculated independently of suppressed levels. The integration
preserves those upstream calculations: this threshold is not approval to publish
restricted data. Scientific definitions and release rules remain with the
Visualiser/SimPaths teams, including any rules for paired impacts and exports.

## Build the maintained application

The builder reads a trusted Visualiser checkout, preserves upstream notices and
records its commit, source hashes, dependency versions, build toolchain and asset
hashes. It copies neither the default aggregate dataset nor raw example data.
Use a clean checkout of the reviewed connected branch. The persistent isolated
checkout for this update is `/tmp-codex/visualiser-update-20261009/repository`.
It preserves the original PR histories and includes the newest upstream main;
the user's original checkout is unchanged. `adapt_app.cjs` checks the reusable
`dataSource` interface and maps the locally served interpretation page. It no
longer replaces the upstream loader or maintains a second page implementation.
The connected interface, browser security corrections and export fixes remain
reviewable changes in Ross's PR branches; no scientific formula is rewritten.

Charts, dependencies, PMH/SimPaths/UKRI logos and the upstream interpretation/citation pages
are served locally. Guidance styles are extracted into local CSS, Google Fonts
requests and inline image handlers are removed, and resource links use the VM
asset route. Installed fonts provide the normal fallback. There is no CDN,
default-data request or source map, and the default CSV is not deployed.

For this laptop, the reviewed checkout has its locked dependencies installed.
The application builder reads that directory without package downloads:

```bash
cd ~/git/SimPathsWeb/SimPaths
node deploy/multirun/visualiser/build.cjs \
  --source /tmp-codex/visualiser-update-20261009/repository \
  --dependencies /tmp-codex/visualiser-update-20261009/repository/node_modules \
  --output /tmp-codex/visualiser-build-YYYYMMDD-paired
```

Choose a new output directory for each build. React and React DOM are `19.2.7`,
D3 is `7.9.0`. The build receipt records the actual Node, webpack and Babel
versions; reproduce that receipt when preparing a deployment build.
On another VM supply a reviewed dependency directory containing those packages
and Babel/webpack. Review licensing/contribution arrangements before distributing
an upstream-derived public build; this checkout declares no standalone licence.
Generated builds include integration attribution and dependency licence files.
They are deployment artifacts, not source files to commit.

### Refresh Ross's two PR branches

The isolated branches are descendants of the original PR branches and latest
upstream main. The verified bundle is retained at
`/tmp-codex/visualiser-update-20261009/visualiser-pr-updates-v3.bundle`.
The focused browser proof now passes. Import the verified commits and push Ross's fork:

```bash
cd ~/git/SimPathsWeb/SimPaths-Policy-Impacts-Visualiser &&
git fetch /tmp-codex/visualiser-update-20261009/visualiser-pr-updates-v3.bundle \
  refs/heads/fix/local-processing-security:refs/remotes/local-update/fix/local-processing-security \
  refs/heads/feat/aggregate-data-source:refs/remotes/local-update/feat/aggregate-data-source &&
git switch fix/local-processing-security &&
git merge --ff-only refs/remotes/local-update/fix/local-processing-security &&
git switch feat/aggregate-data-source &&
git merge --ff-only refs/remotes/local-update/feat/aggregate-data-source &&
git push origin fix/local-processing-security feat/aggregate-data-source
```

The fast-forward guards stop if the original branches have acquired other changes.
No force push or write to Reese's repository is needed. Existing PRs update when
their source branches are pushed; Reese retains control of merging them.

## Enable the local preview

Add both flags to the existing launcher:

```bash
  --visualiser-build /tmp-codex/visualiser-build-20261009-paired-c \
  --visualiser-preview
```

Keep that build directory while the service uses it; copy or rebuild it in the
chosen deployment location for longer use. No model image rebuild or repeat
simulation is required. Restart the service and prepare the selected results again
to generate aggregates with the new build's identity. Older verified aggregate
links retain their original data; legacy level-only results keep their delta view
disabled. The normal command without the preview flags keeps the feature disabled.

In Results, choose **Baseline for visualisation** and **Scenario for visualisation**,
then **Prepare Visualiser**. With no baseline, select one configuration in the
Scenario field. When processing finishes, **Open Visualiser** opens the charts.
Pair selections assign roles without moving or renaming native output, and retain
the user's configuration names, dataset references, model revision and seed map.
Two selected configurations must belong to the same experiment, have complete
verified output, match seed plans and remain accessible to their owner. A different
prepared dataset in each configuration is supported.
Older verified builds without the v2 reader retain single/pair controls; upgrading
the hosting code does not offer sets until the application build can display them.

For several alternatives, tick **Compare several alternatives**, choose the
baseline and tick the required configurations. **Select all available alternatives**
excludes the baseline and unavailable configurations. Up to 99 alternatives can
be selected, within the experiment's configured limit. **Prepare Visualiser**
processes each baseline/alternative repetition once. Private per-run summaries
feed one joint accumulator, with each alternative retaining its own identity;
actual seed values determine matching, rather than processing order. Progress counts all
selected repetitions. Selection and progress survive refresh after submission.

The generated link opens the maintained application with the full aggregate set
loaded. All selected alternatives appear alongside the baseline. Scenario buttons
show or hide individual alternatives without merging their values. Display names
are plain text, separate from stable configuration IDs. Refresh reloads the full
set; returning from local files does the same. Chart CSVs include the displayed
alternatives and configuration names, retaining individual identities in delta
exports. PNG legends include every displayed alternative and wrap long names.

The aggregate API keeps single/pair results in `simpaths.visualiser.v1`. A set
uses `simpaths.visualiser.v2`: `comparison` names the baseline and ordered alternative
configuration IDs; `data.series` contains one `{configuration, rows}` entry for each
configuration. Rows use the fixed aggregate schema, with four optional paired fields:
`paired_mean_delta`, `paired_lower_ci`, `paired_upper_ci`, `paired_n_runs`.
Legacy rows without those fields remain supported. Mean/share, wage-bin,
income-bin and population-pyramid metrics are admitted explicitly; unknown
fields and nonfinite JSON values remain rejected. Baseline rows retain
`scenario: "baseline"`; each separate alternative retains `scenario: "scenario"`.
Consumers must use the enclosing configuration ID to distinguish alternatives.
No private run summaries or raw records are added. Each API read rechecks every
selected source's permissions, including deletion/revocation of the last alternative.
Requests specify job UUIDs; published series identify frozen configuration IDs.

The Results page also offers **Include several alternatives** for comparison ZIPs.
See [completed-result downloads](LOCAL_WEB.md#viewing-and-downloading-completed-results)
for the numbered folders, input deduplication and versioned manifest. Existing
two-configuration downloads remain compatible with the local folder picker.

Queued progress and ready links survive a browser refresh. A failed preparation
can be requested again; this repeats aggregation, not the simulations. Provider
aggregate permission does not confer permission to download provider raw output.
Completion emails continue linking to Results; they do not claim charts are ready.
Real email delivery and optional automatic retention deletion stay disabled with
the ordinary laptop command.
Retry replaces the previous progress/error entry for the same Baseline/Scenario
selection. Separate comparisons retain their own status and are labelled with
configuration names. Refresh removes obsolete or unavailable saved cache entries.

## Processing and retention

One processor runs per execution root. Its admission reserves 1 CPU, 1,024 MiB
memory and 512 MiB storage from the same PostgreSQL capacity pool as simulations.
Model admission counts this reservation too. Busy capacity or disk space leaves
the request queued. Default processing time is 600 seconds; operators can set
`--visualiser-memory-mib` (512–4096) and `--visualiser-timeout-seconds` (60–10800).
Node's heap limit is 256 MiB below the reservation. This limits heap allocation;
it is not an OS-level memory or CPU sandbox. Production process isolation and
large-output resource measurements remain deployment work.

The throughput example allows up to three hours for one preparation, including
source verification, missing per-seed summaries, comparisons and publication.
This finite operational allowance provides more time for the current
100,000-person, 2019–2070, ten-repetition workload and its two-configuration
comparisons. It is an upper time limit, not a predicted completion time.
CPU/RAM admission and the
scientific calculations are unchanged. The ordinary local default remains ten
minutes, and the chart retention period must exceed the preparation allowance.
Changing only this allowance preserves compatible cached summaries and charts;
a retry reuses completed seed summaries rather than rerunning simulations.

Private intermediate metrics are processed one run at a time, never sent to HTTP,
and removed on success/failure. The development cache allows 256 MiB and 64 selections
across all users, with a default publication allowance of 128 MiB per account. Single/pair publications are bounded to 16 MiB and 50,000 aggregate
rows. Comparison sets are bounded to 64 MiB including metadata, 50,000 rows per
configuration and 200,000 rows in total; the same fixed aggregate fields and
finite-value checks apply. A set may exceed these bounds before the selection
limit; processing fails without changing simulations, and smaller selections can
be prepared separately.
These are development bounds, not a claim that the current parser streams a large
individual CSV: it still reads that run's two files into memory. Benchmark typical
long simulations and the updated parser before selecting production limits.

The private `execution/visualiser-cache` holds durable queue/status receipts and
verified aggregate artifacts for up to 24 hours. Source deletion, revoked approval
or lost dataset access immediately denies further API reads. Retirement removes
the inaccessible/expired cache; it never extends the source results' retention.
No login token is stored there. The Node calculation bundle and runner are not
public assets. Diagnostics are private, bounded and discarded; HTTP reports
controlled errors rather than exception contents.
The complete aggregate artifact, including its public provenance metadata, has
its own serialization/checksum bound (16 MiB for a single/pair, 64 MiB for a set).
The separate 2 MiB experiment-settings limit remains unchanged. Existing verified ready reports retain their links across the
encoding correction. Operator diagnostics identify the failed processing stage
without printing raw values or exception contents.

Processor and output-reader locks are inherited by child processes. A restarted
processor releases a stale capacity reservation only after obtaining the lock,
which proves any surviving old child has stopped. Interrupted work restarts from
verified native output; existing simulations are not rerun. A graceful service
shutdown terminates processing children, leaves the request queued and waits for
their termination before releasing resources. Output deletion waits for active
readers, and a deletion request prevents a newly finished aggregate being published.

The Storage option to delete raw output while keeping charts also preserves every
compatible private per-seed summary needed for a later comparison or baseline
change. It requires a complete verified summary for each repetition and capacity
to retain them. The model adapter hashes the summaries against their immutable
receipts and admits a persistent source hold under the same cache lock it keeps
through physical deletion. Review, submission and deletion use the authorised
source catalogue; none of these steps reparses the raw CSVs. A missing, corrupt,
incompatible or expired seed summary prevents this deletion option.

The source hold retains the original completion-based summary deadline, including
across restart, backup restoration and later retention-setting increases. Normal
permission checks and the charts' existing expiry continue to apply. While that
deadline remains live, later comparisons can read the retained summaries using
the stored source descriptors after the raw files have gone. Revocation and full
source deletion still invalidate those private summaries.

## Local files and browser security

**Visualise Locally Saved Data** uses the existing folder scanner and serial
streaming parser in the browser. Raw local files stay local and are not uploaded. Returning
to **View Online Results** clears that source and reloads only authenticated aggregates.
Combining local and VM sources in one comparison is deliberately deferred because
statistical compatibility needs a separate design.

The generated integration makes only practical compatibility changes: safe
tooltip text, a CSP-compatible CSV object converter using D3's row parser,
the connected aggregate interface, complete multi-scenario exports, robust
variable-name matching, and fixed display mappings
for native employment enum spellings and the pinned parser's UK region aliases.
For example, `North East (England)` is displayed as `North East`, matching the
chart vocabulary. These mappings change labels after aggregation; they do not
regroup records or change numerical scientific calculations.
The VM application and guidance pages allow their existing inline styles but do
not enable `unsafe-eval` or inline scripts. Locally generated data/Blob images are
allowed for the upstream PNG export; remote resource loading stays prohibited.
Unknown categories fail publication rather than leaking arbitrary raw strings.

## Acceptance

The current focused proof is:

```bash
cd ~/git/JAS-mine/JAS-mine-web
~/simpaths-browser-tests/venv/bin/python tests/browser/batch_visualiser.py \
  --backend-pattern test_comparisons.py test_visualiser.py test_aggregate_io.py test_results.py test_input_results.py test_downloads.py \
  --build /tmp-codex/visualiser-build-20261009-paired-c \
  --output "$HOME/simpaths-benchmarks/vm-visualiser-paired-$(date +%Y%m%d-%H%M%S)"
```

It uses disposable PostgreSQL, fictional native CSVs and the real chart bundle;
it sends no email and reruns no scientific model. Checks include simultaneous
alternative charts/toggles, seed-paired deltas, complete named CSV/PNG exports,
refresh, comparison ZIPs, aggregate-only network delivery, local streaming,
owner isolation and source-deletion denial. Without `--backend-pattern` it runs
the complete backend suite; use `--browser-only` only after passing database checks.

Local checks on 9 October pass: 69 Visualiser/Jest cases, eight Node application, compiled-bundle
and comparison-mapping cases, 11 native-CSV calculation/backend cases, and 15
publication/private-helper cases. The build records its pinned source and asset
hashes. All 91 focused database checks passed in the
[backend test log](/home/rer/simpaths-benchmarks/vm-visualiser-paired-20261009-183331/tests.log).
The subsequent browser-only run, `vm-visualiser-paired-20261009-184750`, passed all
nine stages using the pinned `paired-c` build. Its
[browser report](/home/rer/simpaths-benchmarks/vm-visualiser-paired-20261009-184750/model-proof/report.json)
records no uncaught browser errors; the
[wrapper report](/home/rer/simpaths-benchmarks/vm-visualiser-paired-20261009-184750/report.json)
confirms success and temporary-database cleanup. The controlled ValueError is the
deliberate failed-preparation/retry fixture.

The initial browser attempt stopped at an ambiguous access-denied assertion;
both affected assertions now select the Online connection message. The
compiled-bundle check also verifies that a denied reload clears charts, displays
the denial and makes no default-data request. No application rebuild was needed
for that assertion correction. These tests use fictional native CSVs; they do not
measure the larger 100,000-person/2070 research workload or approve restricted
provider releases. Earlier browser reports below cover previous bundles.

Multiple-alternative acceptance passed on 3 October 2026 in
`vm-visualiser-20261003-220301` using build `multi-c`: all 77 focused backend cases
and nine browser stages passed. This includes alternative switching/names/refresh,
numbered comparison ZIP folders with frozen settings and per-run options, strict
aggregate-only browser responses, local worker reuse without uploads, owner
isolation and denial after source deletion. The report records no uncaught browser
errors and confirms temporary-database cleanup. The controlled ValueError is the
deliberate failed-preparation/retry test. Eight native-CSV/backend checks also pass
locally, including independent three-series statistics and older-build compatibility.

Acceptance passed on 29 September 2026. All 292 backend cases passed across the
full run and focused retry/Visualiser reruns. Evidence is in
`vm-visualiser-20260929-223919` (full run),
`postgres-queue-20260929-225134` (16 retry cases), and
`vm-visualiser-20260929-225207` (15 Visualiser backend cases).
The final browser proof, `vm-visualiser-20260929-230813`, passed all five stages
with build `h`: actual charts after refresh, aggregate-only network delivery,
local parsing without uploads, owner isolation and source-deletion protection.
It reported no uncaught browser errors and confirmed disposable-resource cleanup.

The model-side numerical/schema tests run separately:

```bash
cd ~/git/SimPathsWeb/SimPaths
SIMPATHS_VISUALISER_TEST_BUILD=/tmp-codex/visualiser-build-20261009-paired-c \
  ~/simpaths-browser-tests/venv/bin/python \
  -m unittest deploy.multirun.test_visualiser_backend -v
```

### UK region compatibility correction

A real-output check exposed an inconsistency in the pinned upstream source:
`parseCore.REGION_MAP` uses labels such as `North East (England)` and `Yorkshire
and The Humber`, while the chart definitions use `North East` and `Yorkshire and
the Humber`. The original publication guard correctly rejected these mismatches
after all runs had been summarised. The first synthetic fixture contained only
London, whose label already matched.

Build `i` adds an explicit mapping of those seven known aliases. All five
model-side tests pass, including every UK region, unchanged expected statistics
and rejection of unknown region text. A private read-only reproduction using the
four retained real runs verified their successful-attempt fingerprints, completed
publication and confirmed that every field except the two display-label fields
matches the untouched upstream calculation. Private intermediate files were
removed afterwards. The browser acceptance above was run with build `h`;
the browser source and statistical calculation source are unchanged by this fix.

To apply the correction, stop the launcher, change its `--visualiser-build` path
to build `i`, restart and click **Prepare Visualiser** again in Results. Existing
simulations and their outputs are reused. A new build identity creates a separate
aggregate cache entry; do not overwrite a build directory in use by the service.

### Aggregate publication and stale error correction

The follow-up service check found that final report hashing had incorrectly used
the 256 KiB experiment-specification serializer, even though aggregate reports
are allowed up to 16 MiB. The platform now applies the aggregate bound when writing
and reading the full published report. A private read-only reproduction of the
four retained runs checked source fingerprints and unchanged statistics, then
exercised the actual service publication, ready-state recording and cached read.
This report exceeds the request bound and fits within the aggregate bound.

The browser now retains only the latest request per comparison, discards legacy
duplicate errors and removes unavailable cache references after refresh. Three
publication checks, seven browser-state checks and the existing upload/polling
JavaScript checks pass locally. The focused 18-case database suite and all six
real-browser proof stages passed in `vm-visualiser-20260929-234929` using build `i`.
There were no browser errors and disposable-resource cleanup completed. The proof
covers duplicate-error removal and retry, real charts, aggregate-only delivery,
local files, owner isolation and source-deletion protection. Restart the launcher
with the existing build `i`; no additional chart build or model simulation is needed.

### Maintained application interface — 30 September 2026

Build `a` replaces the initial simplified page with the actual upstream `App.js`
application. Only data sourcing and its explanatory text are adapted; the original
layout, topic/domain navigation, descriptions, guidance and credit/feedback panels
are retained. There is no Outcome dropdown added by the hosting service. The
Connect Data panel offers **View Online Results** and **Visualise Locally Saved Data**,
and identifies the chosen configuration names. Loading/error states render no
charts until aggregate or local data is available.

The six native-CSV/backend checks, two application-rendering checks and existing
browser-state JavaScript checks pass locally. PostgreSQL/Chromium acceptance for
build `a` passed all 18 backend cases and seven browser stages in
`vm-visualiser-20260930-002053`. The proof checks the upstream interface,
logos/guidance and PNG export alongside the existing aggregate-only, local-file,
permission and source-deletion protections. No uncaught browser errors occurred
and disposable-resource cleanup completed. The generated screenshots were also
checked. The deliberate failure/retry stage prints a controlled ValueError;
it is an expected test condition. Earlier build `i` evidence remains separate.

Apply this interface by restarting the launcher with
`--visualiser-build /tmp/codex-rer/visualiser-build-20260930-a` and its existing
`--visualiser-preview` flag. Click **Prepare Visualiser** in Results to create the
new build's aggregate cache entry. Existing model output is reused; no simulation
rerun or image rebuild is required.

The application adapter checks can also run without PostgreSQL or Chromium:

```bash
cd ~/git/SimPathsWeb/SimPaths
SIMPATHS_VISUALISER_SOURCE=/tmp-codex/visualiser-update-20261009/repository \
SIMPATHS_VISUALISER_DEPENDENCIES=/tmp-codex/visualiser-update-20261009/repository/node_modules \
  /usr/bin/node deploy/multirun/visualiser/test_app.cjs
```

## Production web-server boundary

The native deployment templates and external canary/permission probe are described
in [VM.md](VM.md). Passing local browser tests does not replace checking the actual
deployed HTTPS proxy and storage mappings.

The [local HTTPS rehearsal](VM.md#local-https-rehearsal-before-choosing-a-host)
checks the deployment proxy template with fictional pair/multiple-alternative
aggregates and a compressed, interrupted/resumed ZIP after an application restart.
It uses the real access/publication routes with a synthetic calculation backend;
it complements the maintained-Visualiser browser proof and the external-host
acceptance below. It does not require choosing a VM or public domain.

**Required deployment check, recorded 30 September 2026:** the production web
server/reverse proxy must not expose private storage through static directory
mappings. Keep uploads, prepared inputs, execution workspaces/raw output,
download/Visualiser caches, logs, diagnostics and backups outside public static
roots. Disable directory listing. Publish only approved application assets and
route protected reads through the application's authorization checks; proxy
caching must not create a public copy of protected responses or archives.

Before opening the service, test the external production URL with fictional data.
Verify direct/guessed file paths and traversal attempts do not expose private
files, provider-derived raw downloads remain denied including partial/resumed
requests, and VM Visualiser network responses contain aggregates only. Record the
production configuration and test evidence. The passing laptop application tests
do not establish the safety of a future production web-server configuration.

Authorized downloads of a user's own-data results remain intentional. Selecting
locally saved files in the Visualiser is also permitted. Neither feature grants
raw access to provider-derived output or makes private VM storage a public asset.
This check is also recorded in the planning repository's TODO.txt and
PLAN_OF_ACTION.md so it is included when organising deployment.

## Next integration checkpoint

Complete the updated browser proof and submit the refreshed PR branches for
Reese's review. Before enabling restricted provider results, agree release rules
for both level estimates and paired impacts/exports, including the pooled-versus-
per-run suppression discrepancy above.

Measure server aggregation and browser rendering for the research target agreed
with Matteo: 100,000 initial people, 2019–2070, up to ten repetitions per
configuration and four concurrent users. This is a heavier workload than the
50,000-person, eight-year calibration; it requires separate resource measurements.
Server aggregation keeps raw output outside the browser but does not make large
CSV processing or large aggregate sets free of memory/time limits.
Local-folder manifest names and sweep metadata remain a separate upstream enhancement.

## Selected-chart transport — 10 October 2026

The latest integration builds a small catalogue and indexed chart sections after
the maintained server aggregation finishes. Each online chart request selects a
variable, population breakdown, metric kind and displayed alternatives. The
baseline remains available for paired comparisons. No scientific value is changed:
indexing partitions already validated rows, and chart requests read verified sections
without recalculating the comparison or decoding the full publication.

The catalogue limit is 512 KiB. Each view is limited to 8 MiB and 20,000 rows;
oversized selections receive a controlled message asking for fewer scenarios or
a smaller breakdown. There is no two-alternative chart restriction: twelve are
covered in the maintained chart tests. Existing service configuration-count and
server publication limits remain in force. Standard limits are 16 MiB/50,000 rows
for single/pair publications and 64 MiB/200,000 rows for comparison sets (50,000
per configuration). The separate research proof uses explicit, larger limits;
it does not change production defaults or establish ten-repetition capacity.

The browser uses a per-page in-memory LRU cache with 64 entries and a conservative
32 MiB accounting allowance, not an exact browser-heap measurement. A current view
is independently bounded, including combinations of cached sections. Every
selection rechecks access through the small catalogue, even when its rows are
cached. New requests fetch only missing configuration sections. Abandoned requests
are cancelled, late replies ignored, and failed/denied loads hide charts and exports.
The 11 October update below adds bounded browser storage and optional background
hints. Refresh always reloads metadata, then reuses authorised stored sections
where available. Protected responses remain `no-store`; shared HTTP/CDN caching
is not enabled.

Indexed sections are additional private aggregate files; the complete publication
remains available to legacy clients. Both copies count toward existing cache and
processing-storage limits and expire together. Include this extra aggregate
storage when sizing a host. Raw output is neither copied nor sent to the browser.
Upgrading transport changes cache identity: prepare retained results again with
the new build. This reprocesses output without rerunning the simulations.

### Saved 100,000-person, 2019–2070 comparison

The local `section_proof.py` check reads the checksum-verified aggregate publication
from the two successful native runs. All 270,112 rows across 404 sections match
their original serialisation exactly, including null/suppressed values and paired
fields. The catalogue is 22.2 KiB; representative two-configuration views are:

| View | Response | Rows |
| --- | ---: | ---: |
| Education, overall | 200.0 KiB | 416 |
| MCS, overall | 50.6 KiB | 104 |
| MCS, gender | 99.7 KiB | 208 |
| Hourly earnings distribution, overall | 487.4 KiB | 1,040 |
| Population pyramid, gender | 668.0 KiB | 1,456 |

These replace the initial 124.1 MiB complete HTTP package for those views.
Indexing took about 15 seconds once. Selected helper reads took 0.16–0.27 seconds
locally; these timings exclude HTTP/network transfer and browser rendering.
Sections add about 124.1 MiB of aggregate storage to this research publication.

The compiled application check uses Node/JSDOM, not Chromium, and supplies only
these indexed sections. Its level and paired CSV exports match the previously
checked full-data bundle byte-for-byte over all 52 years. It also checks cached
navigation, refresh, scenario identity and denied reloads. All 53 native
PostgreSQL/helper checks passed in `postgres-queue-20261010-183603`. Standard
Chromium acceptance passed all ten stages in
`vm-visualiser-selective-20261010-185859`, using fictional native CSVs and the
`/tmp-codex/visualiser-build-20261010-selective-e` bundle. Navigation and refresh
requested only catalogues and selected sections. Simultaneous alternatives,
paired/named CSV exports, PNG exports, local-file processing and owner/source
denials passed; there were no uncaught browser errors. Both enclosing reports
confirm database cleanup. A receiver-sensitive compiled regression covers the
corrected native `fetch` binding; chart readiness checks select the primary
time-series CSV control alongside the normal cross-section export.

The full-size retained-output Chromium check passed in
[`research-comparison-selective-20261010-194701`](/tmp-codex/research-comparison-selective-20261010-194701/model-proof/report.json).
It drew all 52 years and checked named level/paired exports, scenario toggles,
refresh and anonymous/other-owner/raw-download denials. The native level,
paired-impact and baseline-only CSV exports also match the previous native
full-package exports byte-for-byte. All delivered rows match the approved
publication; no full comparison response was requested. Exact response sizes:

- Catalogue: 22,765 bytes (22.2 KiB).
- Education/Overall view: 204,780 bytes (200.0 KiB), the largest view tested in Chromium.
- MCS/Overall view: 51,817 bytes (50.6 KiB).
- Initial two catalogue requests plus Education view: 250,310 bytes (244.4 KiB),
  replacing the earlier 124.1 MiB complete response for that initial chart.
- All captured aggregate responses across the tested navigation and refresh:
  620,732 bytes (606.2 KiB).

Both reports confirm success and cleanup; browser/capture errors are empty,
original outputs are preserved and no simulations or raw-data copies were made.
The complete proof took 861.635 seconds including fresh server aggregation and
verification. This is not chart-loading latency, and hosted connection speeds
still need measurement. Server preparation still computes the full publication
once; selected delivery avoids downloading and decoding it in the browser.
The repeatable `research_comparison.py` command is documented in [VM.md](VM.md).
The local section and compiled application evidence is retained under
`/tmp-codex/visualiser-selective-20261010/real-sections`.

## Browser section reuse and background hints — 11 October 2026

The Online adapter now stores recently downloaded aggregate sections in a
dedicated IndexedDB database on the user's device. This avoids another chart
transfer after a page refresh or when returning to a viewed chart. It does not
provide offline access: every foreground or hinted view first obtains a fresh,
authenticated catalogue from the server. Expired, deleted or unauthorised source
results cannot be reopened from this cache. Stored rows pass the same fixed-field,
finite-number and selection checks as newly downloaded rows.

The server supplies an opaque session-specific cache partition only after the
catalogue's normal permission checks succeed. The partition is not a login
credential and contains no email or owner identifier. Cache keys also include
the comparison and immutable publication identity. A different session clears
old sections; a changed publication cannot reuse them. No cookie or scientific
calculation changes are required. An older host without the partition response
header continues with memory/network loading.

Browser storage has one global budget per origin: at most 64 sections and a
conservative 32 MiB accounting allowance, shared across chart tabs and
comparisons. Metadata updates and eviction are atomic across concurrent writers.
The allowance includes encoded text/key overhead; it is not an exact physical
disk measurement. An entry is reusable for up to 12 hours from creation, without
renewal on reads. Expired entries are deleted on subsequent cache access/update,
not by a timer while the browser is closed. Unsupported, blocked, unavailable or
full storage falls back to the existing bounded memory/network loader. Cache
operations have bounded waits. The separate per-page memory and current-view
limits still apply.

Sign-out deletes only the dedicated chart database and invalidates online charts
in other open tabs. Other site storage is left intact. The Visualiser also offers
**Clear saved data for these charts**: this clears the current comparison and
reloads its authorised current view. Neither action can erase copies or exports
that a user has already saved elsewhere.

The maintained sidebar supplies optional pointer/keyboard hints. A 300 ms dwell
can prepare one likely next variable using the selected alternatives and a
compatible breakdown. A foreground selection cancels background work and takes
priority. Pointer/focus departure, closing the source, a hidden tab or a reported
data-saving/very slow connection cancels the hint. There is no speculative
whole-comparison download.

Background chart responses are limited to 2 MiB and 5,000 rows each, with one
request in flight, a four-second deadline, at most 20 attempts and an 8 MiB total
chart-response allowance per source lifetime. Small fresh authorisation
catalogues are separate from that chart-byte allowance. Oversized catalogue
estimates are skipped; response limits are enforced again while receiving data.
Failed prefetch does not interrupt ordinary chart selection. Prefetched sections
use the same cache budgets, validation and access checks as selected sections.

The real Chromium/IndexedDB proof passes all 11 stages, with no browser errors
and confirmed cleanup:
[`visualiser-cache-browser-20261011-212432`](/tmp-codex/visualiser-cache-browser-20261011-212432/report.json).
It verifies concurrent byte/count limits and eviction, fixed-age expiry,
comparison/session isolation, corrupt/oversized rejection, storage fallback,
connection deletion, refresh without another chart transfer, a useful dwelled
hint, denied access and sign-out across tabs. It uses small fictional responses;
it is not a hosted latency measurement or a new scientific calculation check.
Local checks also cover 19 loader cases, 15 maintained React/chart cases, 11
Results/logout cases, two in-process route/scope cases and the compiled bundle.
Evidence is under `/tmp-codex/visualiser-cache-20261011`.

The 25 native database cases pass, including stable catalogue partition headers,
permission rechecks and absence of partition headers on denied responses:
[`cache backend checks`](/home/rer/simpaths-benchmarks/vm-visualiser-cache-20261011-213657/tests.log).
The complete service/browser rehearsal passes all 12 stages against `cache-b`,
with no browser errors and confirmed cleanup:
[`cache service/browser report`](/home/rer/simpaths-benchmarks/vm-visualiser-cache-20261011-215418/report.json)
and [browser proof](/home/rer/simpaths-benchmarks/vm-visualiser-cache-20261011-215418/model-proof/report.json).
Refresh makes fresh catalogue access checks and adds zero chart transfers.
The real website sign-out handler clears charts in both open tabs; a newly
authorised session can load results again. Source deletion and other-owner
denials also remain effective.

The complete service/browser rehearsal also checks refresh reuse and the actual
website sign-out handler alongside the existing charts, exports, local-file and
owner/source-denial checks. To repeat this check:

```bash
cd ~/git/JAS-mine/JAS-mine-web
TMPDIR=/tmp-codex PIP_DEFAULT_TIMEOUT=60 ~/simpaths-browser-tests/venv/bin/python tests/browser/batch_visualiser.py \
  --backend-pattern test_visualiser.py \
  --build /tmp-codex/visualiser-build-20261011-cache-b \
  --output "$HOME/simpaths-benchmarks/vm-visualiser-cache-$(date +%Y%m%d-%H%M%S)"
```

This uses disposable PostgreSQL and fictional output, not simulations or emails.
The cache-only native check can be repeated without Docker or a database:

```bash
cd ~/git/JAS-mine/JAS-mine-web
TMPDIR=/tmp-codex ~/simpaths-browser-tests/venv/bin/python tests/browser/batch_visualiser_cache.py
```

Build from Ross's updated connected checkout, using its reviewed dependencies:

```bash
cd ~/git/SimPathsWeb/SimPaths
node deploy/multirun/visualiser/build.cjs \
  --source "$HOME/git/SimPathsWeb/SimPaths-Policy-Impacts-Visualiser" \
  --dependencies /tmp-codex/visualiser-cache-20261011/dependencies/node_modules \
  --output /tmp-codex/visualiser-build-YYYYMMDD-cache
```

Use a new output directory and retain the build receipt. The working branch is
`feat/aggregate-data-source`; the optional selected-chart interface belongs in
that upstream PR. The calculation source `parseCore.js` is unchanged.

## One live view per experiment

Results shows one **Open Visualiser** link at
`/visualiser/experiment/<experiment UUID>`. It becomes available when the first
configuration has charts. An alternative can be viewed before its baseline has
finished. A status list distinguishes available levels from ready paired
comparisons. Failed or expired preparation has an explicit **Retry preparation**
action; opening or refreshing the page never starts preparation.

An open experiment checks status every 15 seconds, or every 60 seconds in a
hidden tab. Newly available configurations and paired comparisons extend its
catalogue without remounting the dashboard. Existing scenario choices and the
selected variable remain in place. Alternatives in the open comparison appear
automatically as their levels become ready. A scenario the user hides stays
hidden when its paired differences arrive. Baseline rows
and unpaired alternatives carry no other alternative's paired differences.

The server assembles the selected chart sections from existing, verified
individual and baseline–alternative publications. It does not reread microdata
or recalculate statistics for an experiment view. A publication revision binds
each chart request; completion during a read triggers a bounded refresh. Current
owner approval, dataset grants, source identity, expiry and file checksums still
apply to every read and download. Removing one source removes its dependent
comparisons while other authorised standalone charts can remain available.

Manual and automatic requests for the same baseline–alternative pair share one
preparation identity. Alternative order does not create extra work. Equivalent
retained legacy publications are reused under their existing keys; old chart
URLs continue to work. UI-only build changes preserve publications when both
`runner.cjs` and `calculation.cjs`, the Node runtime, processing memory and
publication limits match. Dataset eligibility uses the current allowlist
independently. Changed calculations or runtimes cannot reuse incompatible data.

**Download comparison data** freezes all configurations ready at the start of
the request, including currently hidden scenarios. Later completions do not
interrupt that download. The aggregate-only ZIP uses
`simpaths.visualiser.experiment-package.v1`, with an explicit mapping from each
configuration to its checksum-verified part. The local reader supports this and
the original package format. A downloaded snapshot does not receive future
completions; reopen the online experiment for the latest results.

### Focused qualification

Build with the pinned compiler dependencies, then run the native browser proof
against that new build. It covers early alternative availability, failed-pair
retry, one stable link, additions to the same tab, preserved scenario choices,
current grants, exports and production private RPC framing. Its data and emails
are fictional; no scientific simulations are run.

```bash
cd ~/git/JAS-mine/JAS-mine-web
TMPDIR=/tmp-codex PIP_DEFAULT_TIMEOUT=60 \
~/simpaths-browser-tests/venv/bin/python tests/browser/batch_visualiser.py \
  --private-rpc \
  --backend-pattern test_visualiser.py test_visualiser_automatic.py \
                    test_visualiser_independent_retention.py test_visualiser_experiments.py \
  --build /tmp-codex/visualiser-experiment-BUILD \
  --output "/tmp-codex/experiment-visualiser-native-$(date +%Y%m%d-%H%M%S)"
```

The JavaScript checks `test_experiment_source.mjs` and
`test_experiment_bundle.cjs` also exercise status-only polling, revision races,
expiry, cache invalidation and preserved choices in the compiled app.
The compiled interface check also verifies that an access denial clears chart
paths, configuration progress and completion notices from the open page.
