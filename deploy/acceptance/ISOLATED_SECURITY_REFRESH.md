<!-- (C) Copyright 2026, by Ross Richardson
Preserving scientific benchmark references while qualifying replacement images.
@author ross richardson -->

# Isolated model image security refresh

Use `run_isolated_security_refresh.py` to qualify security candidates without
overwriting the laptop's benchmark JARs, inputs, model catalogue or Python
environment. The existing coordinated refresh compiles in its supplied model
and core checkouts; this wrapper supplies private committed-source clones and
a new Python environment instead.

## Current UK workflow

Follow the [UK SingleRun security rehearsal](../MAINTAINER_GUIDE.md#uk-singlerun-security-rehearsal)
for commands, prerequisites and retry instructions. Both drivers now build one
`simpaths-uk-user-data` candidate. The isolated driver supplies the native
driver with private clones of the selected SimPaths, core and frontend
commits. The image contains the public examples for **Use defaults**.
It needs no previous model images. Neither driver publishes a catalogue.

Commit the intended sources first. The wrapper records and excludes any
local edits to `input/DatabaseCountryYear.xlsx` and
`input/UKMOD/UKMODpolicySchedule.xlsx`. It checks that the original files,
JARs and catalogue remain unchanged. A missing local build output must stay
absent. Working copies share Git objects with the originals, so retain the
source repositories while using these candidates.

Choose a fresh directory directly inside `TMPDIR`. Keep 14 GiB free initially.
Image packaging and browser acceptance have additional free-space checks.
The wrapper samples free space every second and interrupts owned child
processes below 3 GiB. Atomic JSON checkpoints reserve 4 MiB for recovery.
Shared cache pruning requires an explicit `--prune-build-cache` option.

## Evidence

Keep the outer `simpaths.isolated-security-refresh.v2` report and its sibling
`simpaths.user-data-refresh.v1` report. The first records the original file
checks, selected revisions, installed Python packages and child report digest.
The second records the Java build, input hashes, candidate identity and
the three browser cases. Confirm the browser used the same image, all cases
passed, each session ended and the private services and database were removed.
A browser retry creates a separate native report. The original failed report
remains unchanged. Previous four-profile receipts cannot authorise a retry.

Run a separate dependency audit against this exact candidate, the paired
Visualiser assets, the installed Python inventory and the actual compiler lock.
Review the results and perform host acceptance before publishing. A passing
rehearsal alone does not establish a clean scan or permission to deploy.

## Historical evidence

The October results below describe the former four-profile release. Retrieve
the matching revision from Git to reproduce its checks.

### Completed qualification — 20 October 2026

The recovered run completed at 20:17 UTC:

- `/tmp-codex/isolated-security-refresh-20261020-191021/report.json` records
  `passed: true`, `promoted: false` and `originals_unchanged: true`.
- Both compact Quick Start images passed their real private-RPC browser checks.
  Both interactive images built, and all four training modes plus the
  user-data upload/preparation/build/reset workflow passed.
- The child acceptance receipt matches the checksum saved by the wrapper.
  Private-service shutdown and owned-resource cleanup completed without recorded
  RPC errors. Installed-host identity isolation remains a separate check.
- Original benchmark JARs, protected workbooks and the original catalogue still
  match their saved hashes. Preservation evidence starts at recovery, as
  described below; it does not reconstruct the first attempt's lost report.

The fresh exact-artifact audit plan is
`/tmp-codex/dependency-audit-20261020-qualified/plan.json`. Its scan completed at
20:29 UTC on 20 October, with the current advisory databases. All four image IDs
match acceptance and meet the nine requested distribution-package floors.
This parent scan identified residual Pebble and native findings; the review and compact
evidence are in `solveit_SimPathsWeb/SECURITY_DEPENDENCY_TRIAGE_2026-10-15.md` and
`solveit_SimPathsWeb/security-review/2026-10-20/dependency-evidence.json`.
Qualification and scan completion did not promote any image.

The subsequent [guarded runtime exclusion](RUNTIME_HARDENING.md) derives four
new candidates with preserved layers, launch configuration and JARs. All four
pass native entrypoint/Java startup; the final exact-ID scan has no high/critical
findings and retains 55 no-fix Ubuntu entries per image. The smaller
[Visualiser integration compiler](../multirun/visualiser/BUILDING.md) also passes
its clean-rebuild, parser/chart/portable-download and native browser checks, and
its 139 inventoried package identities have no matching advisories. Final
compact evidence is `solveit_SimPathsWeb/security-review/2026-10-20/hardening-evidence.json`.
These follow-up candidates remain unpromoted.

## Local checks

```bash
PYTHONPATH="$JASMINE_WEB_REPO" "$SIMPATHS_TEST_ENV/bin/python" -B -m unittest \
  deploy.acceptance.test_isolated_security_refresh \
  deploy.acceptance.test_single_rpc_rehearsal \
  deploy.acceptance.test_user_data_browser_acceptance \
  deploy.acceptance.test_user_data_memory_trials \
  deploy.acceptance.test_runtime_hardening \
  deploy.test_build_local_images
```

These use small fictional artifacts, local Git clones and mocked Docker
operations. They do not establish real image-build or model/browser acceptance.
