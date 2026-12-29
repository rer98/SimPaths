<!-- (C) Copyright 2026, by Ross Richardson
Local SingleRun Visualiser worker setup, limits and checks.
@author ross richardson
-->

# Preparing SingleRun Visualiser results

The worker runs inside a Linux SingleRun session. Quick Start, configurable
training and user-data web sessions enable the worker only when
`SIMPATHS_VISUALISER_HOME` is set. The desktop and MultiRun entry points
do not start it. Existing service images do not include this runtime.

## Package the worker and dashboard

The optional image build supports UK `user-data` and configurable UK `training`.
Each candidate uses one explicit profile and a separate tag. Both profiles use
the same verified bundle. Only the worker goes into the model image. The
dashboard is installed separately. Ordinary builds omit both.

Use clean, reviewed checkouts of SimPaths, JAS-mine-core and JAS-mine-web. Build the
matching Java 25 jars as described in [WEB_IMAGES.md](../WEB_IMAGES.md).
Use Python 3.11 or later for packaging and the official Linux x64 Node
22.24.0 distribution on PATH, with its LICENSE beside the bin directory.

Set these absolute paths before running the commands from the SimPaths root.

| Variable | Contents |
| --- | --- |
| `JASMINE_WEB` | Matching JAS-mine-web checkout |
| `VISUALISER` | Visualiser Git checkout containing the revision below |
| `VISUALISER_BUILD` | Approved [calculator build](../multirun/visualiser/BUILDING.md) including build.json and notices |
| `DEPS` | Hosted compiler directory from the SimPaths build, including package.json, package-lock.json and node_modules |
| `BUNDLE` | New release directory outside all repositories, under an existing private directory |

Use the same hosted compiler installation for the dashboard and calculator.
The build verifies the source application's lock separately. The calculator
runs inside the session without a MultiRun service connection.

For UK 2026.12.24 the benefit unit file supplies annual private pensions in
`yPensionAnnual` and income quintiles in `yBuQuintilesMonthC5`. The reader
also accepts `yPensYear` and `yHhQuintilesMonthC5` from older exports.
Test both conventions before packaging.

```bash
node deploy/singlerun/test_columns.mjs "$VISUALISER_BUILD"
```

For each upgrade, compare the chart catalogue against a full desktop run.
Check usable values as well as chart counts. The 2021–26 UK desktop example
with a target of 50,000 and seed 606 produces 215 views per year after
the starting year, including six additional pension breakdowns. A chart
with only missing values cannot confirm a successful column mapping.

```bash
python3 -B deploy/singlerun/bundle.py build --web "$JASMINE_WEB" \
  --calculator "$VISUALISER_BUILD" --visualiser "$VISUALISER" \
  --dependencies "$DEPS" --output "$BUNDLE"
python3 -B deploy/singlerun/bundle.py verify "$BUNDLE"
```

Verification checks the reviewed calculator and Node executable hashes,
dashboard revision, file inventory and content hashes. Save the printed
SHA256SUMS digest in the trusted release record along with the source
commits and JAR hash. A checksum file shipped with a bundle cannot establish
its provenance. Keep the bundle immutable after approval.

For a context-only rehearsal use a new path with room for the public inputs
and worker. Choose `user-data` for the upload workflow or `training` for the
prebuilt training database. Keep the selected profile for the following steps.

```bash
profile=user-data
python3 -B "deploy/web-$profile/package_image.py" --output "$CONTEXT" --visualiser-bundle "$BUNDLE"
```

For a local Docker candidate, use the usual builder with a fresh suffix.
It makes and removes its own temporary context. The normal image tags
and active catalogue stay unchanged. The builder requires 8 GiB free by
default on the context and Docker filesystems.

```bash
suffix="visualiser-$(date -u +%Y%m%d-%H%M%S)"
python3 -B deploy/build_local_images.py --profile "$profile" --frontend "$JASMINE_WEB" \
  --visualiser-bundle "$BUNDLE" --tag-suffix "$suffix"
image="simpaths-interactive:uk-$profile-$suffix"
docker image inspect --format '{{.Id}} {{index .Config.Labels "org.simpaths.visualiser.bundle"}}' "$image"
```

The `user-data` image retains `SimPathsUserDataStartup`. On confirmation,
unchanged public defaults can be installed directly. With changed inputs
the isolated worker can retain verified survey tables or donor data and
prepare the affected parts. Build still samples the simulation population
in the standard image. See [defaults and release checks](../web-user-data/DEFAULTS.md).
Use a clean checkout with only approved public examples and workbooks.

Match the image label to the recorded manifest digest. The Docker build
installs the distro Python runtime, places the worker in a root-owned
directory and checks imports and Node as UID 10001. The private results
directory belongs to that UID on the session's writable layer. There is no
extra volume. The image leaves concurrent Build disabled by default.

## Installation and rollback

Before promoting a UK model, Visualiser or integration update, run the
[offline Visualiser coverage and browser checks](../acceptance/VISUALISER_COVERAGE.md)
on public fixtures for each affected service. Resolve missing views and
record the review of new views with the release evidence.

1. Follow the [release guide](../MAINTAINER_GUIDE.md) to qualify the exact
   image ID and matching web revision in isolation. Keep the previous image,
   catalogue, web release and settings available for rollback.
2. Verify the bundle against the release record. Install only the contents
   of `viewer/` in a new versioned directory outside public static files and
   session storage. Use root-owned directories (0755) and files (0644) under
   trusted parents, with no symlinks. For example, as the installer, set
   `VIEWER` to the new absolute directory and run
   `install -d -m 0755 "$VIEWER"` then `install -m 0644 "$BUNDLE"/viewer/* "$VIEWER/"`.
   Compare the installed files with `diff -qr "$BUNDLE/viewer" "$VIEWER"`.
3. In the isolated catalogue select the exact candidate for
   `simpaths-uk-user-data` or `simpaths-uk-training`. In the **private executor**
   environment set `JASMINE_SINGLE_VISUALISER_DIR` to the installed absolute
   path and `JASMINE_SINGLE_VISUALISER_MODELS` to the selected model ID.
   Only list both IDs (comma-separated without spaces) when both have been
   qualified with the same bundle. Review aggregate and download permissions
   for each profile before enabling it.
   The installed service reads `/etc/simpaths-online/singlerun.env`.
   Run its normal preflight. It checks ownership, revision and assets.
4. Check the installed browser workflow with public training data. For
   `user-data`, exercise both explicit example selection and uploading public
   files in fresh sessions. Check that the Visualiser link stays hidden until
   the first publication is ready. Rebuild, read earlier charts during Build,
   then compare successive simulations and export the displayed data. Check
   access after closing either tab, cookie expiry, Leave and idle removal of the container
   and results. Use the actual session quota. Record the results before
   promotion. Keep existing resource and admission limits.
5. During an approved release window drain active sessions and activate
   the qualified versions together. For rollback drain sessions, restore
   the previous image reference, web release and private settings, then
   repeat preflight and the selected profile’s smoke test. Disabling only the viewer
   leaves the worker active in an enabled image.

## Local setup

Use the matching JAS-mine-core and SimPaths web sources, including the
completed-run hook. The worker was tested with Python 3.12, Node 22.24.0
and Visualiser revision `3de0493b363b0977310c348c9be312ed309e688a`.
Use a trusted JAS-mine-web checkout and its matching approved Visualiser
build directory. The staging command needs a new destination. Keep it
outside the session directory and read-only to the service user.

From the SimPaths checkout, with the three absolute paths set for your machine, run

```sh
python3 -B deploy/singlerun/stage.py "$JASMINE_WEB" "$VISUALISER_BUILD" "$RUNTIME"
export SIMPATHS_VISUALISER_HOME="$RUNTIME"
```

Start the chosen web profile as usual, with `python3` and `node` on the
process PATH. The working directory must be private to this session and
writable for `.simpaths-visualiser`. Use a fresh directory for each session.
The worker checks both calculator hashes before each run. Changing the
approved revision requires reviewing and updating the pins in `prepare.py`.

## Lifecycle

At End, SingleRun reads the current collector's CSV, person and benefit-unit
export flags, recording offset and interval. These settings are independent
of the GUI annotations. The selected seed and simulation years come from
the run's Build snapshot. The worker never needs the live collector after
Reset. When upgrading SimPaths, compare the exposed fields and annotations
against the upstream release and verify that the collector still produces
the annual records required by the Visualiser.

The server reserves the two source CSVs at End. One background thread
checks the files and runs the calculator and aggregator in sequence.
At most eight additional runs can wait. Duplicate completion events do
not create additional jobs. A full queue reports BUSY and releases the
claim. Reset leaves existing work and results alone.

`SimPathsVisualiser.current().result(run.id())` gives the internal state
when enabled. A completed simulation can have unavailable inputs or a
failed preparation. The session retains each successful publication
under `.simpaths-visualiser/<run UUID>/`. A receipt binds the run ID to
the publication and chart index checksums. The receipt preserves the
signed Java seed. A negative seed has no seed label in the shared chart
index, which only accepts unsigned labels. The server moves the entire
result into place atomically after verification. It removes private
intermediate files and releases the raw file claims on success or failure.
The session's normal raw output cleanup remains available. Discard the
private results with the session.

The worker uses local copies of the JAS-mine-web aggregate validation
and chart indexing libraries. It needs no MultiRun queue, database or
shared output directory. No browser route serves the private directory.
For the optional separate tab, enable the matching JAS-mine-web viewer
as described in its `deploy/simpaths/visualiser/README.md`. The staging
script includes `read.py`. The server admits one chart read per session
at a time, independently of the engine lock. Each bounded helper reads
only the catalogue or selected view, verifies the receipt against the
digest held in memory and checks the index and requested section.
The browser receives no private filenames. Either tab can keep the session
active under the ordinary VM idle policy. Explicit Leave ends both.

## Build during preparation

Use the matching JAS-mine-web frontend. Enabling the worker also enables
scheduling. A Build requested during results preparation waits automatically.
Closing the notification or choosing **Continue prioritising Visualiser
preparation** leaves the request in place. **Cancel Build** withdraws only
the waiting request. The controls disappear once Java confirms Build has
started, or when the request ends without starting. A worker failure is
reported separately and releases the waiting Build for normal checks.
After 12 minutes of waiting, the request expires and the user can retry.

**Build now** runs both tasks concurrently within this session. Leave it
disabled unless the session allocation has been verified. To opt in, set
`SIMPATHS_VISUALISER_CONCURRENT_BUILD=true` before starting Java. The JVM
must report at least two processors and 5 GiB of memory. These checks are
not a measurement of spare capacity. The option also requires a single
pending preparation covering at most eight simulation years and a session
outside Quick Start. This initial limit reflects the 2019–2026 trial.
Keep the option disabled for untested allocations and larger workloads.

## Resource limits and checks

The worker requires at least 704 MiB free in both the session allowance
and the filesystem before calculation. This allows up to 96 MiB each for
the publication and chart sections and leaves 512 MiB at that check.
Other writes can still exhaust space.

The Build reserve applies separately. For example, with a 2 GiB Build
reserve and 1 GiB free, the Visualiser can prepare a completed run.
Another Build stays blocked until the user frees enough space.

The Node heap limit is 384 MiB per sequential invocation. Python
uses an 896 MiB address-space limit when reading and indexing aggregates.
The helper has a 660 second timeout. These budgets still need testing
inside each packaged session with its actual CPU, memory and storage quota.

Run the Python checks from the SimPaths checkout. The second command
reads all advertised chart views from a completed session, using the
same checksummed section reader as the Visualiser.

```sh
python3 -B deploy/singlerun/test_prepare.py
python3 -B deploy/singlerun/test_prepare.py --views "$RUNTIME" "$SESSION"/.simpaths-visualiser/*/
```

The Maven tests cover the completion handoff, Reset, export eligibility,
file protection, worker failure, publication verification and shutdown.
