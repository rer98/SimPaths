<!-- (C) Copyright 2026, by Ross Richardson
Offline compatibility checks for UK model and Visualiser release candidates.
@author ross richardson -->

# Visualiser release checks

Run these checks before promoting a new UK model, Visualiser or web integration.
Qualify SingleRun and MultiRun separately, using each service's actual candidate
calculator and dashboard. Run the checks offline on public examples. Ordinary
simulations, queues and publishers do not call this tool.

## Prepare a reference run

Use the public UK training population, target 5,000, seed 606, annual exports
including the initial year and one subsequent year. Use the matching population
year for the release. The original training fixture covers 2019–2020. The
2021–2022 migration sample uses the public 2021 population. Keep the full
Person and BenefitUnit exports. Keep the resulting publication and section
index together. For MultiRun use at least a baseline and an alternative with
the same years, matched seeds and the same export settings. Keep the files from
the isolated rehearsal before any raw data cleanup.

Record the model, calculator and web revisions, verified bundle digests, input
settings and test output with the release evidence. Use only trusted, verified
builds. The checker uses Node to load the supplied calculator's COLUMN_MAP
and minimum sample size. Never point it at an untrusted upload.

## Run the checks

From the SimPaths root, set `CALCULATOR` to the candidate `calculation.cjs`,
`RESULT` to a SingleRun publication directory and `CSV` to its source CSV
directory. Use the build's Node executable on PATH or pass `--node`.

```sh
python3 -B -m unittest deploy.acceptance.test_visualiser_coverage
python3 -B deploy/acceptance/visualiser_coverage.py \
  --calculator "$CALCULATOR" --start 2019 --end 2020 \
  --publication "$RESULT/published.json" --index "$RESULT/sections/index.json" \
  "$CSV"
python3 -B deploy/singlerun/test_prepare.py --views "$RUNTIME" "$RESULT"
```

For UK 2026.12.24 add `--uk-december-2026` and set the years to 2021
and 2022 for the short check, or 2021 and 2026 for the full desktop
comparison. The December example with target 50,000 and seed 606 has 25
variables and 215 views per reporting year. Its six additional distributions
show gross private pension income by age, disability, ethnicity, gender,
income quintile and region. Check that pension values are usable. Keep
the original profile for earlier public fixtures.

The last command uses the staged SingleRun worker as `RUNTIME`. It also checks
that the reader can open every advertised view.

For MultiRun set `PUBLICATION` to the published v1 or v2 JSON file and
`INDEX` to the matching section index. Supply one CSV directory for each
run in the order of `configurations`, then each configuration's `runs`.
For example, with one seed in each of two configurations, run the following.

```sh
python3 -B deploy/acceptance/visualiser_coverage.py \
  --calculator "$CALCULATOR" --start 2021 --end 2022 \
  --publication "$PUBLICATION" --index "$INDEX" \
  "$BASELINE_CSV" "$SCENARIO_CSV"
```

The fixture requires annual comma-separated UK exports with positive person
weights. The checker matches the index to the publication digest. For each
configuration and post-initial year it compares the exact variable, chart kind
and breakdown against the independent UK reference. It checks sample suppression,
usable values, quintile categories, complete categorical shares, and population
totals against the average sum of weights over repetitions. It reconciles the
published rows with the chart catalogue. Optional variables such as Received
care and Household Type are outside the initial reference.

## Review the result

- Exit 1 blocks promotion for missing inputs, missing views or inconsistent
  results. Exit 2 means the check could not finish. Resolve either before release.
- Exit 0 passes the automated checks. Inspect every REVIEW line before promotion.
  Extra views may be improvements. Other unused CSV columns are informational.
- The earlier 2019 training example has a `yPensYear` column containing only nulls. Its
  Gross private pension income views contain missing-value indicators. This
  known limitation triggers review. A missing required heading still fails.
- The reference in `visualiser_coverage.py` describes 25 variables and 209
  views from training with Visualiser `ab1c337`. Review intentional changes
  with the maintainers. Update the sets, regression tests and this record in
  the same change. Never replace expectations automatically from a candidate.
  Header suggestions are diagnostic only. Verify units, definitions and
  missing-data conventions before accepting an alias.

## Check the dashboards

Follow the JAS-mine-web `deploy/simpaths/visualiser/README.md` local checks.
Use a fixture with all five quintiles above the suppression threshold. The DOM
replay checks both the Income Quintile chart and hourly earnings split by
quintile. Run the native two-tab Playwright check too, including configuration
and baseline changes, downloads, JavaScript errors, expiry and Leave.

For MultiRun follow [hosted Visualiser acceptance](../multirun/visualiser/BUILDING.md#required-acceptance).
Check both configurations in the browser, the breakdown selector, chart data
and downloads. Run the existing comparison against the standalone calculator
when the Visualiser changes. Record browser results separately.
