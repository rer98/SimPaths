<!-- (C) Copyright 2026, by Ross Richardson
Preparation-only input compaction and immutable dataset revision maintenance.
@author ross richardson
-->

# Prepared input compaction

`SimPathsUserDataPreparation` compacts its closed candidate after the preparation
child has exited and query permissions have been provisioned. It compares complete
logical SQL exports, including values, schema, sequences, users and grants, before
atomically replacing the candidate. Installation and approved-file fingerprints
follow compaction. The existing MultiRun `PrepareDataset` adapter uses this same
preparation route. No compaction runs during simulation Build, Reset or events.

### Working space and failure handling

For a closed candidate of size D, keep **D + 512 MiB free** in addition to
the existing files. The old check required 2D + 512 MiB free. H2 now reads the
source directly and writes one new database in a private directory on the same
filesystem. The two compressed verification exports are created in sequence.
The 512 MiB margin is a preflight estimate. Keep the filesystem quota and
failure handling in place even after the check passes.

The H2 copy runs in a short-lived Java worker with a maximum heap of 512 MiB
and a ten-minute timeout. It starts after the import worker has exited.
H2 2.4.240 can leave an executor waiting after a failed write. The child exits
explicitly on failure, so the server can remove the temporary output and
report the failure. The caller verifies the logical contents and the original
file digest before replacing the candidate, and keeps the original when the
new file is no smaller.

The [MultiRun preparation allowance](WORKSPACE_QUOTAS.md) applies to the whole
attempt. Measure the peak across staging, population import, UKMOD processing,
compaction and installation. The offline revision tool also budgets for a
separate retained model and input snapshot before it starts compaction.

### Release and maintenance

Existing release JARs and dataset receipts remain immutable. New preparation must
use a newly registered release containing the updated preparation classes. The
`deploy.input_compaction` builder can produce that JAR from a retained release;
all scientific and dependency entries outside the three preparation classes are
preserved byte-for-byte. Keep older releases available for their existing datasets
and submitted experiments. A patch is not applied to a running JVM.

For an existing trusted prepared dataset, `deploy.multirun.compact_prepared` creates
a separate directory with a new receipt. It uses the retained model's own H2
library and checks every other input, the model JAR and the retained execution
script. The source remains unchanged even when verification or compaction fails.
Run this operator tool within the normal maintenance, backup and storage fences,
with a private destination on the prepared-data filesystem and enough space for
both revisions and temporary compaction files. Never run it against live workspaces
or browser-supplied database files.

After verifying the candidate, `register_revision` publishes it through the private
`Preparations` maintainer API. Registration is atomic and replayable. It preserves
owner, origins, public-training status, grant expiry and retention age. The original
is retained as an ancestor so revoking its access also revokes the new revision.
Neither publication nor compaction changes any submitted experiment or job's input
binding. The new revision appears with a “(compact)” suffix for future selections.
No browser or RPC operation exposes this maintenance API.

Compaction reduces unused H2 pages, shared prepared storage and input copies made
by future jobs using the compact revision. It does not shrink scientific CSV output
or change the number of copied input snapshots. Existing revisions are not deleted
by this operation; review dependencies and normal retention before retiring them.

## Local preparation checks on 22 December 2026

The SingleRun startup provider and MultiRun preparation adapter each accepted
the full public UK 2019 population and the 2015 and 2019 UKMOD files as
uploads. Both completed preparation, installation and pre-Build validation.
The donor CSVs were byte-identical. For this local test the donor importer
used embedded H2 with AUTO_SERVER disabled because local sockets were
unavailable. The MultiRun adapter used temporary paths for the request and
source mounts. The compactor and its verification ran unchanged.

| Sampled working files (MiB) | SingleRun | MultiRun |
|---|---:|---:|
| Population import peak | 1,530.9 | 1,334.7 |
| Donor preparation peak | 1,336.1 | 1,334.1 |
| Compaction phase peak | 448.1 | 450.2 |
| Temporary compaction files within that peak phase | 48.4 | 48.4 |
| After installation | 383.3 | 383.3 |

The measurements sampled apparent file sizes in each working directory
about every 100 ms. They include uploaded copies, staging and the candidate.
They exclude the external sources, release JAR, container layers and other
host storage. These are individual runs with file accounting. Check the
actual filesystem quotas separately. Larger populations, more UKMOD years
and retained results can increase peak usage.

On two additional closed reference databases of 573.5 and 149.7 MiB,
the peak temporary file sizes fell from 760.1 to 230.4 MiB and from 299.3
to 184.9 MiB respectively. Full logical export digests matched for each
pair. A forced file-size limit interrupted an H2 write. The worker exited,
the source hash was unchanged and the temporary directory was removed.

### Docker upload trials on 22 December 2026

Two sequential laptop containers repeated the same public uploads using
H2 AUTO_SERVER over loopback. Each used two CPUs and 5 GiB of memory.
The candidate compactor classes were mounted ahead of the existing application
JAR in local image `6ab29d7601f0`. Both passed installation and pre-Build
validation. The donor CSV digest matched across all four runs.

| Docker measurement | SingleRun | MultiRun |
|---|---:|---:|
| Hard workspace limit (tmpfs) | 10 GiB | 12 GiB |
| Peak workspace use | 2,044.4 MiB | 2,156.1 MiB |
| Peak temporary compaction files | 48.4 MiB | 48.4 MiB |
| Peak container memory including tmpfs | 4,194.6 MiB | 4,086.6 MiB |

Workspace usage reached its recorded peak by the start of donor preparation
in both runs. MultiRun peaked 111.7 MiB higher in Docker. SingleRun peaked
196.2 MiB higher in the embedded trials. These observations do not establish
a consistent storage difference between the services. Docker measured space
used on the RAM-backed filesystem, while the earlier trials summed file sizes.
External request sources were outside the measured workspace.

A separate 128 MiB filesystem was deliberately filled to force a real H2
write failure after preflight. The worker exited, the original database
digest was unchanged and temporary files were removed. These checks cover
two policy years and local limits. They leave VPS quota enforcement, larger
uploads and concurrent admission to separate capacity tests.
