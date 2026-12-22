<!-- (C) Copyright 2026, by Ross Richardson
UK SingleRun guidance and descriptions for the Input Files browser.
@author ross richardson
-->

# About these input files

- The main input folder contains your active UKMOD schedule. The training folder keeps the original example, even when you choose different policies at startup.
- Before the first Build, use Configure startup inputs to change the population, UKMOD files or schedule. Clear “Start from the original parameter workbooks” to keep your edits when returning to startup.
- Regression workbooks contain coefficients for model equations. Alignment workbooks contain targets or adjustments. Scenario workbooks describe particular assumptions. The model settings determine which inputs apply.
- Modified means the workbook differs from the copy supplied at session startup. Restore original discards changes to that workbook alone. Neither editing nor restoring a model workbook reruns dataset preparation.

## Files and folders

- `InitialPopulations` Starting population files for the simulation.
- `InitialPopulations/training` Public example populations supplied with SimPaths.
- `EUROMODoutput` UKMOD output files used to prepare the tax and benefit donors.
- `EUROMODoutput/training` Public example UKMOD files and their original policy schedule.
- `EUROMODoutput/training/EUROMODpolicySchedule.xlsx` Training example. Choose “Use defaults” to load these policies at startup.
- `EUROMODoutput/training/DatabaseCountryYear.xlsx` Training example. Country and starting year of the supplied population.
- `EUROMODpolicySchedule.xlsx` Active UKMOD schedule for this session. Shows the policies you confirmed at startup.
- `DatabaseCountryYear.xlsx` Country and starting year for this session.
- `FILE_DESCRIPTIONS.md` Guidance and file descriptions supplied with this model.
- `input.mv.db` Prepared database containing the starting population and tax donor tables.
- `tax_donor_population_UK.csv` Combined UK tax and benefit donor data generated during preparation.
- `system_bu_names.xlsx` Identifies the benefit unit in the donor data. Supply changes at startup.
- `economic_time_series.xlsx` Inflation, wage growth, saving returns and debt costs. Change inflation at startup so donor matching uses the revised values.
- `align_educLevel.xlsx` Targets for educational attainment.
- `align_popProjections.xlsx` Population projections for demographic alignment.
- `alignment_adjustment_series.xlsx` Annual adjustments for education, partnerships and care.
- `alignment_targets_employment.xlsx` Employment targets by household type.
- `alignment_targets_inSchool.xlsx` Targets for participation in education.
- `alignment_targets_partnered_share.xlsx` Targets for the share of people living with a partner.
- `marriageTypes2.xlsx` UK partnership matching categories.
- `projections_fertility.xlsx` Projected fertility rates by year.
- `projections_mortality.xlsx` Projected mortality by sex, age and year.
- `reg_RMSE.xlsx` Root mean squared errors for regression equations.
- `reg_childcarecost.xlsx` Estimates for childcare costs.
- `reg_education.xlsx` Equations for education decisions and attainment.
- `reg_employment_selection.xlsx` Employment selection equations for wage estimation.
- `reg_eq5d.xlsx` Equations for estimating EQ-5D health utility.
- `reg_fertility.xlsx` Equations for the probability of having a child.
- `reg_financial_distress.xlsx` Estimates for financial distress.
- `reg_health.xlsx` Equations for changes in health.
- `reg_health_mental.xlsx` Estimates for mental health outcomes.
- `reg_health_wellbeing.xlsx` Equations for physical and mental health scores and wellbeing.
- `reg_home_ownership.xlsx` Estimates for home ownership.
- `reg_income.xlsx` Coefficients for income equations.
- `reg_labourCovid19.xlsx` Labour market transitions during the COVID-19 pandemic.
- `reg_labourSupplyUtility.xlsx` Preferences used to model hours of work by household type.
- `reg_leave_parental_home.xlsx` Estimates for leaving the parental home.
- `reg_lifetime_incomes.xlsx` Equations and economic series for lifetime income estimates.
- `reg_partnership.xlsx` Equations for partnership formation and separation.
- `reg_retirement.xlsx` Estimates for retirement decisions.
- `reg_socialcare.xlsx` Equations for social care needs and provision.
- `reg_unemployment.xlsx` Coefficients for unemployment equations.
- `reg_wages.xlsx` Hourly wage equations by sex and employment history.
- `scenario_CPI.xlsx` Consumer price index series. Use in this release is unconfirmed.
- `scenario_employments_furloughed.xlsx` Assumptions for full and flexible furlough.
- `scenario_parametricMatching.xlsx` Parameters for partner matching.
- `scenario_retirementAgeFixed.xlsx` Retirement ages for the fixed retirement age scenario.
- `social_care_parameters.xlsx` Assumptions for social care calculations.
- `time_series_factor.xlsx` Adjustment series. Use in this release is unconfirmed.
- `validation_statistics.xlsx` Reference statistics for comparison with simulated outcomes.
