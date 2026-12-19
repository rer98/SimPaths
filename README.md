# SimPaths

by CeMPA (Centre for Microsimulation and Policy Analysis).

## What is SimPaths and how to use it?

SimPaths is an open-source framework for modelling individual and household life course events across multiple domains. The framework projects life histories over time, developing detailed representations of career paths, family and intergenerational relationships, health, and financial circumstances. As a family of models, SimPaths offers a dynamic simulation of how life events evolve and interact within populations.

SimPaths models currently exist for the UK, Greece, Hungary, Italy, and Poland. This page refers to the UK model; the other European models are available at the corresponding [SimPathsEU](https://github.com/simpaths/SimPathsEU) page. 

The entire SimPaths documentation is available on its [website](https://simpaths.github.io/SimPaths/), which includes: a detailed description of its building blocks; instructions on how to set up and run the model; information about contributing to the model's development.

## Using SimPaths Online

The [SimPaths Online user guide](deploy/SIMPATHS_ONLINE_USER_GUIDE.md)
([PDF](deploy/SimPaths-Online-User-Guide.pdf)) explains the SingleRun and MultiRun
preview services, experiment submission, results, the AI assistant and retention.

## Maintaining the web deployments

The [administrator guide](deploy/SIMPATHS_ONLINE_ADMIN_GUIDE.md)
([PDF](deploy/SimPaths-Online-Admin-Guide.pdf)) covers account and dataset permissions,
the separate administrator logins, service checks, backups and recovery.

The [web release maintainer guide](deploy/MAINTAINER_GUIDE.md) describes how to
build, validate and deploy updated Quick Start, configurable training and
user-supplied data images. These workflows run from SimPaths with matching
JAS-mine-core and JAS-mine-web checkouts. The separate development/coordinating
repository is not required.

### Checking SingleRun exports for the Visualiser

The web process keeps completed runs in `SimulationServer.completedRuns()`
across Reset and subsequent Builds. Use each record's ID to distinguish runs
even when their seeds match. For SimPaths, `SimPathsVisualiserInputs.seed(run)`
accounts for the model's fixed-seed setting.

Open `SimPathsVisualiserInputs.open(run)` in a try-with-resources block on a
processing thread. Check `status()` before using `csvDirectory()` and keep
the handle open until processing finishes. The session cleanup tool then
protects just `Person.csv` and `BenefitUnit.csv` for that reader. Closing the
handle releases the claim and leaves the files in place.

The initial implementation requires both exports every year from the start
through the end of the simulation, with at least one year after the start.
The calculator uses the first year as the initial population. The check reads
both files to verify run numbers, headers, row widths and annual coverage.
`AVAILABLE` means the inputs passed these checks. Chart calculation and
publication are separate steps. Keep raw paths and settings on the server.

For the optional local background worker, see
[Preparing SingleRun Visualiser results](deploy/singlerun/README.md).
