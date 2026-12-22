<!-- (C) Copyright 2026, by Ross Richardson
Browser user guide for preparing and running SimPaths UK with user-supplied data.
@author ross richardson
-->

# SimPaths UK — user-supplied data

## About this model

SimPaths follows individuals and households over time, modelling how education,
employment, family life, health, care, income and wealth interact. This session
runs the UK model as a single simulation. See the
[SimPaths documentation](https://simpaths.org/) for the scientific methods and
assumptions.

Use this configuration to prepare a starting population and tax/benefit donor data
from your own compatible files, select the policy schedule, and run the model.
You can also explicitly select the bundled public training examples to learn the
workflow. **Training-data results are not suitable for substantive research
analysis.** See the [input-data guide](https://simpaths.org/getting-started/data/).

## What you need before starting

| Input | Required format and purpose |
| --- | --- |
| Starting population | A CSV named `population_initial_UK_YEAR.csv`, with `YEAR` matching the selected start year; for example, `population_initial_UK_2019.csv`. It must contain the person, benefit-unit and household variables expected by SimPaths. Renaming an arbitrary CSV is not enough. |
| UKMOD output files | Compatible tab-separated `.txt` donor files containing the required tax/benefit variables. Filenames may contain letters, digits, underscores and hyphens, followed by `.txt`; use no spaces. Each active policy-schedule row must refer to a supplied file. |
| Policy schedule | A table entered in the startup window specifying when each policy applies and the UKMOD system year used for its donor output. |
| Optional preparation workbooks | Supply `system_bu_names.xlsx` or `economic_time_series.xlsx` if needed. Keep the original filenames, sheets and columns. |

The starting population and tax/benefit donors are different inputs: the former
contains the people whose lives will be simulated, while the latter provides
precomputed outcomes for assigning taxes and benefits. A benefit unit is the
family grouping used for tax and benefit calculations.

Prepare research inputs using the
[initial-population guide](https://simpaths.org/getting-started/data/initial-population-uk/)
and [tax-benefit donor guide](https://simpaths.org/getting-started/data/tax-benefit-donors-uk/).
This web session reads UKMOD results; it does not run UKMOD itself. Direct upload
of an `input.mv.db` database is not supported.

Preparing new inputs includes compacting the database and checking its contents.
Allow time and temporary free space for this step. Subsequent Builds use the
prepared database directly.

## Configure and prepare your inputs

The **Configure SimPaths UK with your data** window opens at startup.
Choose **Cancel** to read this guide or inspect the simulation page. Click
**Build** to return when preparation is still required. To end the session,
choose **Leave** at the top right and confirm. This deletes your uploads and
results and ends access in any open Visualiser tabs.

To practise with the public data, click **Use defaults** and follow
[Try the bundled examples](#try-the-bundled-examples). To use your own data,
follow these steps.

1. Under **Starting population**, choose **Supplied training population
    (2019)** or **Upload my own population**. The supplied population sets
    its own start year. For your own population, enter the year matching your
    CSV (2011–2024) and choose the file under **Starting-population CSV**.

2. Under **UKMOD output files**, choose **Supplied training files** or
    **Upload my own UKMOD files**. Either choice works with either starting
    population. For uploads, supply every file referenced by an active row
    of the schedule. For supplied files, the form fills in the example
    schedule if the table is blank. Check existing rows when changing sources.

3. Check the filenames under each visible upload control. Switching to a
    supplied source hides that upload control and keeps its pending files
    available if you switch back. Review shows which source you chose for
    each input. A missing file from the selected source stops preparation,
    even if a file with the same name exists in the other source.

4. Under **Optional preparation workbooks**, replace either or both files if
    needed. For changes to regression coefficients or alignment targets, use
    **Input Files** on the simulation page before Build.

5. Complete **Policy schedule**, using **Add policy** for additional rows:

    | Column | What to enter |
    | --- | --- |
    | **Filename** | The exact UKMOD filename from the selected source, including `.txt`. |
    | **Policy start year** | The simulation year from which this policy applies. Each active row needs a distinct start year. A blank start year excludes that row. |
    | **UKMOD system year** | The year used in UKMOD to generate the file. SimPaths uses this year when adjusting monetary amounts for inflation. |
    | **Description** | A label to help you recognise the policy. |

    Include a policy for the model’s base price year (currently **2015**) even
    if the simulation starts later. SimPaths applies the earliest policy in
    years before the first start year and continues the last policy until the
    simulation ends. To switch from an earlier policy to the 2026 UKMOD system
    in 2028, set **Policy start year** to **2028** and **UKMOD system year** to
    **2026**. Keep the system year consistent with the file you supplied.

6. Click **Review selected actions**. Read the summary and check the policy
    schedule. Scroll within the window if necessary. Review does not yet replace
    active inputs.

7. Click **Continue** to prepare the selected population and donor data. After
    successful validation, preparation installs the selected inputs, creates the
    active input database and donor CSV, and applies your policy schedule. Wait
    for the completion message; preparation can take several minutes.

8. On the simulation page, choose your run parameters and click **Build**. If you
    entered startup by clicking Build, that request continues after successful
    preparation. Wait for **Start** to become available, then run the simulation.

Uploads are staged until preparation succeeds. **Cancel** before Continue leaves
the active inputs unchanged; it does not discard staged uploads. Use **Discard
candidate uploads** to clear those uploads and choose files again. Cancelling the
file chooser itself leaves you in the configuration window.

## Try the bundled examples

Click **Use defaults** to select the public UK population, fill in its start
year and load the supplied UKMOD schedule. The current examples start in 2019.
You can edit the schedule or change the selections before clicking **Review
selected actions**. The session applies your choices only after you click
**Continue**.

If you keep the defaults, the service checks the supplied files and installs
a private copy of the prepared database. Build can also load the prepared
UKMOD donor lookup. The model still samples the population at Build using
your chosen settings.

If you change the schedule, supply other UKMOD files or replace
`system_bu_names.xlsx`, the service can keep the survey tables when the
population file and year still match. It prepares the donor data again
and Build creates a new lookup. This can still take several minutes.

If you change only `economic_time_series.xlsx`, the service can keep the
survey, donor CSV and imported UKMOD records. SimPaths recalculates the
tax-unit results and matching keys using the new workbook. Build creates
a fresh lookup. If the service cannot verify the imported records or the
schedule uses the same system year more than once, it prepares the donor
data again.

If you change only the population or its year, the service imports your
selected population. It can retain the donor tables and donor CSV when
the schedule, UKMOD files and both preparation workbooks match a verified
source. Build can also use the supplied donor lookup if it matches those
tables and settings. If neither part can be verified, the service prepares
both from your selections. All these changes take place before the first
Build. The simulation population is still sampled during Build.

After successful preparation, the simulation page uses the model defaults
for the selected start year, replacing any earlier sidebar edits.

If you have pending uploads, the page asks before discarding them. Declining
keeps your selections and files. Confirming removes the pending uploads
immediately, even if you later cancel startup.

**Use defaults** also selects **Start from the original parameter workbooks**.
This restores the workbooks supplied at the start of the session when
preparation succeeds. Clear that checkbox to keep your active workbook edits.
Replacement workbooks you upload after choosing defaults take precedence in
either case. To fill in only the policy table, click **Use bundled example
schedule** instead. This keeps your dataset selection and pending files.

The public data are for practice. This applies even when only one of the
two inputs uses training data. This configuration keeps training mode off
so subsequent Builds preserve your chosen schedule.

## Parameter workbooks and later input changes

Startup accepts two optional workbooks. `system_bu_names.xlsx` identifies
the benefit-unit variable in the donor data. Inflation in
`economic_time_series.xlsx` affects donor matching. Supply any changes to
these inputs at startup so the prepared data reflect your assumptions.
The service generates `DatabaseCountryYear.xlsx` and creates
`EUROMODpolicySchedule.xlsx` from the policy table.

To vary a model parameter with the public examples, choose **Use defaults**,
review the settings and click **Continue**. On the simulation page, use
**Input Files** to edit or replace a workbook such as `reg_wages.xlsx` or
`alignment_targets_employment.xlsx` before clicking **Build**. Build reads
those workbooks while reusing the prepared population and donor tables.
If you return to startup before Build, clear **Start from the original
parameter workbooks** to keep those edits.

**Input Files** follows the same folders as the desktop model. Open **About
these input files** for guidance. Search checks file names and descriptions in
the current folder and its subfolders as you type. The folder shown under
each matching filename distinguishes the active inputs from training
examples. Clear the search to return to the current folder. **Editable files only** limits the list to files you
can change now. Use **View** to inspect read-only workbooks, including the
active schedule in the main input folder. The schedule in the training
folder is the original example.

Before Build or after Reset, **Edit** opens a workbook and **Replace** accepts
a file from your computer. For model workbooks with a supplied original,
**Modified** indicates a byte difference from that copy. Even resaving a
workbook can change its bytes. **Restore original** asks for confirmation
and replaces only that workbook. This option excludes preparation inputs,
generated files and the policy schedule. Changes take effect at Build and
do not repeat startup imports.

Before the first Build, **Input Files → Configure startup inputs** lets you
revisit your dataset choices. Changes require another review and preparation.
**Once the first Build starts, the population, donor and policy configuration is
locked for that session, including after Reset.** Download any required results
and launch a new session to change those inputs.

## Run parameters and outputs

| Control | Meaning in this configuration |
| --- | --- |
| `popSize` | Requested starting population; default 50,000, allowed range 1–50,000. The actual population selected can differ from the requested number. |
| `startYear` | The year chosen during startup; it must match the prepared population. |
| `endYear` | Last simulation year; default 2026. It must be at least the start year. There is no fixed 2026 ceiling for this configuration. |
| `fixRandomSeed`, `randomSeedIfFixed` | Control random variation. Fixed seeding is on and the seed is 606 by default. |
| `exportToCSV`, `exportToDatabase` | Choose output formats before Build. CSV export is on and database export is off by default. |
| `persistPersons`, `persistBenefitUnits`, `persistHouseholds` | Select detailed individual, benefit-unit and household outputs. |
| Other `persist…` settings | Select the statistical summaries to save. |
| `dataDumpStartTime`, `dataDumpTimePeriod` | Output start offset from the start year, and the interval between recordings. Defaults: 0 and 1. |

The requested starting-population cap is intended to keep simulation steps and
chart updates reasonably responsive. The finishing year has no fixed upper
limit: longer projections may take longer overall. Responsiveness also depends
on population growth, enabled calculations and the available server resources.

For a longer horizon, supply suitable projections, targets and other parameter
inputs as well as a policy schedule. Allowing an end year does not establish that
every input supports that year: some model processes use fixed cutoffs or reuse
values outside their data range. Check the
[parameterisation documentation](https://simpaths.org/overview/parameterisation/)
and the relevant inputs before interpreting a longer projection.

Use **Start**, **Pause** and **Step** to run and inspect the simulation. **Grid**
and **Stack** change the chart arrangement. **Output** provides generated-file
downloads, and **DB** provides access to available input and output tables. Files
and tables may remain empty until the first recording point. Use **Reset** and
Build for another run with the same prepared dataset and revised available
parameters. Keep a record of your inputs, policy schedule and run settings.

## If preparation or Build cannot proceed

- **Missing or invalid input:** read the message in the startup window and
  Console. Check the population filename and year, required columns, donor files
  and policy rows. Correct the inputs and click Review selected actions again.
- **Upload rejected:** check the allowed filename, type and limits displayed by
  the upload controls. Discard unneeded staged files before retrying.
- **Preparation failed:** Build remains unavailable until preparation succeeds.
  A normal validation or preparation failure leaves the active inputs unchanged.
  If a message specifically reports that recovery could not complete, follow
  that message and do not attempt Build.
- **Insufficient storage:** discard unneeded candidate uploads or use
  **Output → Review storage cleanup** to review eligible generated files. Download
  anything needed before confirming deletion. If there is still insufficient
  space, download results and use a fresh session or contact the service operator.

Compatibility checks catch format and preparation problems; they do not establish
scientific suitability. This web workflow has been tested using the supplied
training files; compatibility with a separate research dataset still needs to be
validated for the intended application.

## Your data, the assistant and session lifetime

You can inspect and download your own detailed inputs and outputs. The **AI**
assistant starts with detailed-data access disabled. In that mode it can still
use parameter workbooks, aggregate chart values and permitted status information.

You can enable the assistant's detailed-data tools using its data-access button
and acknowledging the explanation. This can send detailed records to the selected
AI service. Turning access off restarts the assistant conversation, without
restarting the simulation; it cannot withdraw information already sent. Files,
text and screenshots you attach to a conversation are sent by your choice,
regardless of the detailed-data tool setting.

**Download everything you want to keep before clicking Leave or allowing the
session to expire.** The session is temporary working storage. Closing the browser
does not save files permanently. Ordinary Reset/rebuild can leave earlier runs
available; download important results before an action that warns it will replace
or end your session.

## Credits and further reading

SimPaths is developed by **CeMPA (Centre for Microsimulation and Policy Analysis)**
and collaborators, using the **JAS-mine** simulation framework. The JAS-mine web
interface and these web configurations were developed by Ross Richardson.
SimPaths is distributed under the **EUPL-1.2** licence; upstream developer and
third-party notices remain applicable.

Follow the [citation guidance for Bronka, van de Ven, Kopasker, Katikireddi and Richiardi (2025)](https://simpaths.org/overview/how-to-cite/)
when reporting work using SimPaths. Record the model version, input and parameter
versions, policy scenario and run settings used.

- [SimPaths documentation](https://simpaths.org/)
- [Model parameters and assumptions](https://simpaths.org/overview/parameterisation/)
- [Input data and compilation guidance](https://simpaths.org/getting-started/data/)
- [SimPaths UK source code and contributors](https://github.com/simpaths/SimPaths)

The linked documentation also covers desktop use. The browser steps and limits
above describe this user-supplied data configuration.


## Maintaining the Input Files guide

The user-data image can include the optional UTF-8 file
`input/FILE_DESCRIPTIONS.md` (up to 64 KiB). Write one bullet per line.
Plain bullets appear in **About these input files**. For a row description,
put the exact path relative to `input/` in backticks before the description.

- `reg_wages.xlsx` Coefficients for wage equations.
- `EUROMODoutput/training` Public example UKMOD files and schedule.

Use forward slashes for folders. Descriptions appear as plain text. Missing
entries leave the description blank. This public guide has no effect on
file permissions, model parameters or dataset preparation.
