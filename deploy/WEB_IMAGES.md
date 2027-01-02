<!-- (C) Copyright 2026, by Ross Richardson
Operator notes for packaging all SimPaths web images and their guides.
@author ross richardson
-->

# SimPaths web images: operator notes

For the complete update, acceptance and publication process, start with the
[web release maintainer guide](MAINTAINER_GUIDE.md). All SimPaths release and
acceptance commands are owned here; no coordinating checkout is needed.

Build only the [UK user-data image](web-user-data/README.md). SingleRun
uses this image for uploads and **Use defaults**. The fixed Quick Starts
and configurable training session are retired. The supplied training files
remain essential for the bundled example. The packager installs the user
guide as `/app/README.md` for the browser and assistant.

Build from the [dedicated context](#full-image-builds). The repository root
has no Dockerfile and excludes the working tree from Docker contexts. This
keeps local inputs out of builds. The UK JARs omit the three retired web
launchers. The paired build checks both JARs for accidental reintroduction.

The two entry points `build_local_images.py` and `update_model_readmes.py` keep
SimPaths profile, tag and guide selection here. Reusable Docker build, cleanup,
README verification and catalogue publication operations live in JAS-mine-web's
`jasmine_web/deployment/`. Select that checkout with `--frontend PATH` or
`JASMINE_WEB_REPO`; by default they use `~/git/JAS-mine/JAS-mine-web`. A missing or
older checkout gives an error explaining how to select/update it. `--help` works
without the frontend checkout or its dependencies. These tools need only Python's
standard library and Docker, not a running frontend or PostgreSQL.

The user-data packager runs independently of JAS-mine-web. Shared
operations are documented in JAS-mine-web's `docs/model-image-tools.md`.

For a user-data candidate with the SingleRun Visualiser, see
[Package the worker and dashboard](singlerun/README.md#package-the-worker-and-dashboard).
Ordinary builds omit the Visualiser. The candidate uses a separate tag.

## Check the paired UK build

For a full SingleRun release, agree what to include and defer, then select
the reviewed SimPaths commit. Start in a clean SimPaths checkout with the
[upstream source review](UPSTREAM_MODEL_UPGRADE.md#check-the-ported-model-against-the-release)
completed. Use Python 3.11 or later, JDK 25, Git and Maven with the required
dependencies and plugins already cached. The core repository must contain
the commit selected in [paired_build.py](singlerun/paired_build.py). Its
working branch can be different. The current selection includes the desktop
controller correction from `bc4338b7`.

Set `CORE_REPO` to the local JAS-mine-core repository, `MODEL_COMMIT` to the
approved full SimPaths commit and `BUILD_DIR` to a new private directory
outside both repositories. The build uses the committed source files and
never installs a snapshot into Maven. Use `--maven-repo PATH` for a separate
offline cache. The command prints the receipt path only after a successful
build. Stop if any step fails.

```bash
PAIR=$(python3 -IB deploy/singlerun/paired_build.py build \
  --core "${CORE_REPO:?Select the core repository}" \
  --model-commit "${MODEL_COMMIT:?Select the reviewed model commit}" \
  --output "${BUILD_DIR:?Choose a new build directory}") &&
python3 -IB deploy/singlerun/paired_build.py verify "$PAIR"
```

Keep both JARs and `build.log` beside the receipt. Record its SHA-256 filename
independently with the release evidence. Only use receipts from a trusted build.
Set `PREVIOUS_JAR` and `PREVIOUS_SHA256` from the last deployment record to
list the added, changed and removed files before simulation testing.

```bash
python3 -IB deploy/singlerun/paired_build.py compare "$PAIR" \
  --previous "${PREVIOUS_JAR:?Locate the deployed JAR archive}" \
  --previous-sha256 "${PREVIOUS_SHA256:?Use the recorded deployment hash}"
```

Review the actual changes, including compiler metadata and inner classes.
The check covers both launcher entry points, all non-module classes, the
two SimPaths desktop window overrides and the reviewed runtime libraries.
It tests core parameter history, the editor and startup error handling,
then runs desktop and web probes against the packaged SingleRun JAR.
Check that validation advice survives an upload, failed review and preparation.
Unexpected failures should show a support reference and keep exception
text out of the response, status and console. The desktop check logs the
immediate start-year edit separately because that listener runs before Save.
The web check verifies rejection of a change to the prepared year and a
single history entry after repeated end-year edits. Scientific comparisons,
browser checks, image qualification and approval remain separate.

On an upgrade, review the pinned core revision, [runtime paths and hashes](singlerun/paired/runtime.tsv),
Objenesis test dependency, Java probes, workbook expectations and any
new overlapping classes. Check changes against the approved dependency
inventory before updating the pins. Never generate new expectations from
an unreviewed candidate just to clear a failing check.

## Full image builds

Use the paired receipt when creating a release context. For a build with
the Visualiser, use [the worker and dashboard instructions](singlerun/README.md#package-the-worker-and-dashboard).
For a standalone context without the Visualiser, run the following.

```bash
user_data_context=$(mktemp -d)/user-data
python3 deploy/web-user-data/package_image.py --output "$user_data_context" \
  --paired-build "${PAIR:?Select the verified UK build receipt}"
docker build -t simpaths-interactive:uk-user-data "$user_data_context"
```

Each destination must be new. Remove these temporary build contexts after use;
they contain large copies of the supplied data. Prefer the SimPaths entry point for
repeated local builds, which handles context cleanup and free-space checks:

```bash
python3 deploy/build_local_images.py --tag-suffix local-test \
  --paired-build "${PAIR:?Select the verified UK build receipt}"
```

With `--paired-build`, both tools verify the receipt against the current
model and reviewed core, then use the tested SingleRun JAR from the build
directory. The packager checks the copied JAR again. Local development
commands without that option still use the checkout's `singlerun.jar`
and provide no paired build evidence.

The builder accepts only `--profile user-data` and defaults to it.
The [UK SingleRun rehearsal](MAINTAINER_GUIDE.md#uk-singlerun-security-rehearsal)
checks bundled, mixed and uploaded inputs with one candidate image.
If Docker's storage directory cannot be inspected, add `--docker-storage-path`
with an accessible path on that same filesystem (for example `/` when Docker is
on the root filesystem). The default free-space threshold is 8 GiB per image;
it is a headroom check, not a quota. Cache pruning is opt-in and affects unused
build cache shared by local projects; it does not prune images, volumes or outputs.

The packager selects only the supplied parameter workbooks and public training
examples. Docker prepares the example database and keeps it separate from the
active session until the user confirms the defaults. The source checkout
remains unchanged.
See [UK SingleRun defaults and release checks](web-user-data/DEFAULTS.md)
before building or enabling reuse of a sampled population.

## Runtime and validation notes

User-data sessions have a 4 GiB simulation heap,
5 GiB container memory and two CPUs; startup preparation uses a separate process
with a 4 GiB maximum heap and a one-hour timeout. Size the production host for overlapping
work and validate the chosen allocations for the supported workloads.

The preparation worker exits successfully before Build becomes available. Its
process memory is then reusable, while the application JVM remains alive. The
previous 8 GiB user-data reservation was a conservative allowance for the two
processes during preparation. The 16 October public-upload trials verified both
3/4 GiB preparation heaps with a 4 GiB application heap in a fixed 5 GiB container,
including worker exit, reset/rebuild and full 50,000-person runs through 2026.
The catalogue now uses that 5 GiB container/admission allowance. Changing the
worker heap does not enlarge the application heap or reduce that reservation.

For local calibration, `SIMPATHS_PREPARATION_HEAP_MIB` is an operator-only image
environment setting. It defaults to 4096 MiB and accepts whole numbers from 512
through 4096; it is not supplied by a browser request. The isolated procedure in
[the maintainer guide](MAINTAINER_GUIDE.md#local-user-data-memory-trials) compares
3072 and 4096 with a 4096 MiB application heap and 5120 MiB container. Other input
sizes, horizons and hosted mixed load still need validation. Use an image with
the verified preparation-worker exit behaviour; editing the catalogue does not
rebuild images or change existing sessions. Restart both SingleRun services to
load the catalogue for new sessions.

The 4 GiB preparation default is a Java worker setting and requires a rebuilt
model JAR and user-data image. An existing image retains its packaged default;
an explicit operator heap override still takes precedence. The container remains
5 GiB in the catalogue, shared by the application and preparation worker while
preparation runs.

User-data startup enforces upload and preparation-work budgets and reports
confirmed disk-full/quota errors. Its free-space checks are admission checks,
not a guarantee that arbitrary data can be processed within the available space.

Use the [SingleRun browser checks](MAINTAINER_GUIDE.md#interactive-browser-scripts)
with public fixtures. A compatible research dataset needs separate acceptance.

## Historical four-profile documentation updates

The following tool targets the original four images. For current UK releases,
package the user-data guide with the image as described above.

From SimPaths:

```bash
python3 deploy/update_model_readmes.py --apply
```

Without `--apply`, the tool previews the four current catalogue images. Its
default catalogue is `~/git/JAS-mine/JAS-mine-web/deploy/simpaths/models.json`;
use `--catalogue PATH` to select another catalogue. `--frontend` selects only
the shared tooling checkout; it does not change this catalogue default. `--repo PATH` selects the
SimPaths checkout supplying all four guides; the default is this checkout.

Changing a source README does not update an existing image or running session.
For a documentation-only release, an image derived from the exact validated
image can replace `/app/README.md` in one small final layer. Preserve the runtime
user and read-only file permissions. Do not rerun database preparation or change
the application, inputs or configuration for this operation.

Before promoting such an image, verify that only README content changed, check
the README returned by the running model and rendered by the frontend, and check
that each configuration reaches its expected startup screen. Existing simulation
acceptance evidence remains applicable to unchanged runtime/data layers; this
does not count as a new full simulation acceptance run. Record the derived image
identity and documentation checks, then launch new sessions to see the new guide.

The updater performs the layer/configuration and README-byte checks before
publishing any changes. It updates Quick Start catalogue references and keeps the
training/user-data aliases used by `build_local_images.py`, saving backup tags
for their previous images. Restart the frontend to load the catalogue and check
each configuration in a fresh session. Temporary build contexts, inspection
containers and base tags are removed; previous images and unrelated resources
are retained. Rerunning with unchanged guides does not add another image layer.

The printed evidence directory contains the exact guides, before/after catalogues,
build logs and a report linking source and derived image IDs. To roll back, restore
the original interactive image IDs to their recorded `source_tag` aliases as well
as restoring the saved catalogue. Restoring the catalogue alone does not undo
changes to mutable image aliases. Do not run another image builder or catalogue
editor concurrently with publication.

A normal full rebuild of the training Dockerfile currently places README before
database preparation, so changing it invalidates that preparation layer. Use the
documentation-only approach for this update to avoid that unnecessary work.
