<!-- (C) Copyright 2026, by Ross Richardson
Browser user guide for preparing and running SimPaths UK with user-supplied data.
@author ross richardson
-->

# SimPaths UK — user-supplied data

## About this model

SimPaths follows individuals and households over time, modelling how education,
employment, family life, health, care, income and wealth interact. This session
lets you run the UK model several times with the same prepared inputs.
You can compare completed runs in the Visualiser when it is enabled. See the
[SimPaths documentation](https://simpaths.org/) for the scientific methods and
assumptions.

## First run with the public examples

1. Choose **Use defaults**. This fills in the public 2021 population and UKMOD
    schedule. You can still change them. Check any confirmation before discarding
    pending uploads or replacing edited workbooks.
2. Click **Review selected actions**, check the inputs, then click **Continue**.
    When the simulation page is ready, set the run parameters. For a short
    example, set `popSize` to **5000** and `endYear` to **2022**.
3. Click **Build** and then **Start** when it becomes available. SimPaths
    saves the annual records needed by the Visualiser automatically.
4. Let the simulation finish. When results are ready, click **Visualiser ↗**
    to open them in a separate tab. Use **Reset** on the simulation page
    to set up a second run.

**Training data are for practice only.** This applies even if you supply
one of the two datasets yourself. For research, use compatible inputs
and follow the [input-data guide](https://simpaths.org/getting-started/data/).

## What you need before starting

| Input | Required format and purpose |
| --- | --- |
| Starting population | A CSV named `population_initial_UK_YEAR.csv`, with `YEAR` matching the selected start year. For example, `population_initial_UK_2021.csv` must contain the person, benefit-unit and household variables expected by SimPaths for 2021. |
| UKMOD output files | Compatible tab-separated `.txt` donor files containing the required tax/benefit variables. Filenames may contain letters, digits, underscores and hyphens, followed by `.txt`. Omit spaces. Each active policy-schedule row must refer to an available file. |
| Policy schedule | A table entered in the startup window specifying when each policy applies and the UKMOD system year used for its donor output. |
| Startup workbook (optional) | Supply `economic_time_series.xlsx` if needed. Keep the original filename, sheets and columns. |

The starting population contains the people whose lives will be simulated.
The donor files provide precomputed tax and benefit outcomes for similar
benefit units. A benefit unit is the family grouping used for these calculations.

Prepare research inputs using the
[initial-population guide](https://simpaths.org/getting-started/data/initial-population-uk/)
and [tax-benefit donor guide](https://simpaths.org/getting-started/data/tax-benefit-donors-uk/).
Run UKMOD separately and supply its output files here. Direct upload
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

You can choose the population and UKMOD sources independently. To use
your own files, follow these steps.

1. Under **Starting population**, choose **Supplied training population
    (2021)** or **Upload my own population**. The supplied population sets
    its own start year. For your own population, enter the year matching your
    CSV (2011–2024) and choose the file under **Starting-population CSV**.

2. Under **UKMOD output files**, choose **Supplied training files**,
    **Upload my own UKMOD files** or **Supplied training files and my uploads**.
    All three work with either starting population. To add a reform to the
    example schedule, select the combined option, upload your UKMOD output,
    then choose it on an existing row or use **Add policy**. Use compatible
    UKMOD outputs for the same donor population across policies.

3. Check the filenames under each upload control. Switching sources hides
    unused controls and keeps pending files available if you switch back.
    The combined menu and review label each file **Bundled** or **Uploaded**.
    If two files share a name, choose which one to use. To use both in the
    same schedule, rename the uploaded copy before uploading it. If a file
    becomes unavailable, choose a replacement or upload it again. The years
    and descriptions stay as entered.

4. Under **UKMOD files and policy schedule**, check the **Policy schedule**.
    Choose **Clear policy schedule** to start with one empty row and enter
    your first policy. Use **Add policy** for each additional row. Clearing the
    schedule leaves the uploads and population settings unchanged. To restore
    the example rows, choose **Use bundled example schedule**.

    | Column | What to enter |
    | --- | --- |
    | **Filename** | Choose a file from the dropdown. It lists files from the selected sources, including UKMOD files extracted from an uploaded ZIP. |
    | **Policy start year** | The simulation year from which this policy applies. Each active row needs a distinct start year. A blank start year excludes that row. |
    | **UKMOD system year** | The year used in UKMOD to generate the file. SimPaths uses this year when adjusting monetary amounts for inflation. |
    | **Description** | A label to help you recognise the policy. |

    Include a policy for the model’s base price year (currently **2015**) even
    if the simulation starts later. SimPaths applies the earliest policy in
    years before the first start year and continues the last policy until the
    simulation ends. To switch from an earlier policy to the 2026 UKMOD system
    in 2028, set **Policy start year** to **2028** and **UKMOD system year** to
    **2026**. Keep the system year consistent with the file you supplied.

5. Under **Startup workbooks**, you can replace
    `economic_time_series.xlsx`. For changes to
    regression coefficients or alignment targets, use **Input Files** on the
    simulation page before Build. If an upload fails, check the message beside
    that file chooser. A rejected replacement leaves the previous file intact.

6. Click **Review selected actions**. Read the summary and check the policy
    schedule. Scroll within the window if necessary. Review does not yet replace
    active inputs.

7. Click **Continue** to prepare the selected population and donor data. After
    successful validation, preparation installs the selected inputs, creates the
    active input database and donor CSV, and applies your policy schedule. Wait
    for the completion message. Preparation can take several minutes.

8. On the simulation page, choose your run parameters and click **Build**. If you
    entered startup by clicking Build, that request continues after successful
    preparation. Wait for **Start** to become available, then run the simulation.

Uploads are staged until preparation succeeds. **Cancel** before Continue leaves
the active inputs unchanged and keeps staged uploads. **Discard all
pending uploads** clears pending files from every section, including hidden
ones. It keeps the schedule rows, active inputs and completed results. Cancelling the
file chooser itself leaves you in the configuration window.

## What Use defaults restores

**Use defaults** resets the startup selections and schedule. If you confirm
that pending uploads can be discarded, they are removed immediately, even
if you later cancel startup. To replace only the schedule, choose **Use
bundled example schedule**. This keeps your other selections and uploads.

**Use defaults** selects the original parameter workbooks for this preparation.
If you have edited a workbook, confirm only if you want to lose those edits.
Active workbooks change only after successful preparation. Any replacements
you upload after choosing defaults take precedence. Successful preparation
with defaults also resets the sidebar to the model defaults for the selected
start year. Set your run parameters after preparation.

## What the service can reuse

Before the first Build, the service checks your selections against the supplied
data or a previous successful preparation in this session. It prepares any
parts it cannot verify. You do not need to choose a preparation method.

| What you change | What happens when reuse is possible |
| --- | --- |
| Keep the supplied defaults | The service installs a private copy of the prepared database. Build can use the prepared UKMOD donor lookup. |
| Starting population or its year only | The service imports the survey and keeps the verified donor tables and donor CSV. |
| Policy schedule or UKMOD files | The service keeps the verified survey tables and prepares the donor data again. This can still take several minutes. |
| Inflation used for donor matching | The service can keep the survey, donor CSV and imported records. It recalculates tax units and matching keys. Repeated UKMOD system years require fresh donor preparation for this change. |
| Only later inflation or other economic series | The service installs your workbook and can keep the survey, donor tables and matching lookup. |
| Model parameters such as wage coefficients | Edit them in **Input Files** before Build. These edits leave the prepared inputs in place. |

**Build still samples the simulation population.** Reusing the survey
tables saves import time. The sample used by a run depends on the model
and your settings.

## Parameter workbooks and later input changes

The only optional startup workbook is `economic_time_series.xlsx`.
Start with a copy of the supplied workbook and keep all ten economic
worksheets and their headings. The model reads the starting values by
heading and the annual series by column position.

- Keep whole years in column A and values in column B. You can add notes
  from column C onwards. Avoid repeating `Year` or `Value` in those headings.
- Enter both cells as numbers. Use **Paste Values** for calculated results
  and convert numbers stored as text to numbers. For example, an error at
  `carer_hourly_wage!B14` points to cell B14 on the carer wage sheet.
- To omit an observation, delete the entire row. Clearing its cells can
  leave an empty row that the model still reads on `inflation`, `gdp` and
  `wage_growth`. The model's rules for filling gaps still apply.
- On `inflation`, keep `Year` in A1 and `Value` in B1, with one positive
  index value per year. The donor checks still require coverage for the
  relevant years.

If a replacement fails the upload check, your previous upload and active
workbook are preserved.

With the supplied policies, changing inflation in 2026 requires new matching
keys. Changing only 2027 inflation leaves them valid. The cutoff follows the
latest **UKMOD system year** in your schedule. It always covers 2015 and
2017, the base and matching reference years. Changing wages, saving returns
or borrowing costs alone also leaves the keys valid.

Preparation records the country and population year in `DatabaseCountryYear.xlsx`
and writes your policy table to `UKMOD/UKMODpolicySchedule.xlsx`.

To vary a model parameter with the public examples, choose **Use defaults**,
review the settings and click **Continue**. On the simulation page, use
**Input Files** to edit or replace a workbook such as `reg_wages.xlsx` or
`alignment_targets_employment.xlsx` before clicking **Build**. Build reads
those workbooks while reusing the prepared population and donor tables.
If you return to **Configure startup inputs** before Build, preparation
keeps your edits unless you choose **Use defaults** or upload replacements.
An earlier use of **Use defaults** does not affect later preparations.

**Input Files** follows the same folders as the desktop model. Open **About
these input files** for guidance. Search checks file names and descriptions in
the current folder and its subfolders as you type. The folder shown under
each matching filename distinguishes the active inputs from training
examples. Clear the search to return to the current folder. **Editable files
only** limits the list to files you can change now. Use **View** to inspect read-only
workbooks, including the active schedule in the UKMOD folder. The schedule in the training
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
| `popSize` | Requested starting population. The default is 50,000 and the allowed range is 1–50,000. The actual population selected can differ from the requested number. |
| `startYear` | The year chosen during startup. It is fixed to match the prepared population. |
| `inflation` | The inflation index in the starting year. It is read-only when the year falls within the donor matching period. To change it, supply the workbook at startup. |
| Other macro parameters | Set starting values such as wage growth and saving returns. Use the startup workbook to supply a series of annual values. |
| `endYear` | Last simulation year. It defaults to 2026 and must be at least the start year. |
| `randomSeedIfFixed` | SingleRun uses the selected seed (default 606). Change it before Build to explore variation in simulated events. |

SimPaths writes annual CSV files from the starting year, including records for
people, benefit units and households. Database export is off. The model
determines these settings automatically.

There is no fixed upper limit on the end year. Longer projections and
larger populations can take more time and storage. Check that projections,
targets and other model inputs support the years you choose. Some model
processes use fixed cutoffs or reuse values outside their data range.
See the
[parameterisation documentation](https://simpaths.org/overview/parameterisation/)
and the relevant inputs before interpreting a longer projection.

Use **Start**, **Pause** and **Step** to run and inspect the simulation.
**Grid** and **Stack** change the live chart arrangement. **Output** lists
generated files and **DB** opens available tables. Files and tables may
remain empty until the first recording point.

## Compare completed runs in the Visualiser

When enabled, the Visualiser prepares charts from the simulation output
after a run finishes. Pausing a run does not start preparation. Live charts
remain available on the simulation page.

Choose an end year later than the start year. The Visualiser reads the annual
person and benefit-unit files automatically. It treats the first year as the
starting population and displays results from the following year.

**Visualiser ↗** appears beside **Output** once the first set of results
is ready. If a later run is still running or its results are unavailable,
you can continue viewing earlier results. Check the status message on
the simulation page if a completed run is missing.

Each ready run appears as a separate configuration. The first ready run
is the initial **Baseline**. Select another run in **Baseline** to change
the comparison. For example, compare the same measure in Run 2 with Run 1
after changing a wage coefficient. **↓ XLSX** downloads the chart data
and **↓ PNG** saves the chart image.

## Run another simulation

1. Record the current inputs, parameter values and seed against the run
    number. Wait for the simulation to finish if you want to compare it.
2. Click **Reset**. Earlier completed results remain available in the session.
    Change the run parameters or edit a model workbook in **Input Files**.
    The prepared population, donor inputs and policy schedule remain locked.
3. Click **Build** and then **Start**. The new results join the comparison
    when ready. A fixed seed alone does not guarantee identical results
    across repeated Builds.

If the Visualiser is still preparing results, Build waits automatically.
Choose **Continue prioritising Visualiser preparation** or dismiss the
notice to keep the request queued. The notice disappears when Build starts. If
available, **Build now** lets both tasks run together. **Cancel Build**
withdraws the waiting request and leaves results preparation running.
A request still waiting after 12 minutes expires. You can request Build again.

### Comparing runs with a fixed seed

Using the same seed helps control random variation. Two runs with identical
inputs can still differ after **Reset** in SingleRun or **Restart** on the
desktop. SimPaths uses generated person identifiers when choosing recipients
for some inheritances. These identifiers can change between Builds, which
can affect who inherits, wealth and subsequent disposable income. The
indicators for receipt of Universal Credit and other benefits can vary even
between fresh launches.

Before interpreting a small difference as a policy effect, repeat the
baseline with unchanged inputs. Record the model release, inputs, options,
seed and run order. For a closer comparison, run each scenario as the first
Build of a fresh session with the same seed. Download results before leaving
a session. Check whether your conclusions hold across several seeds.

## If preparation or Build cannot proceed

- **Missing or invalid input.** Read the message in the startup window and
  Console. Check the population filename and year, required columns, donor files
  and policy rows. Correct the inputs and click Review selected actions again.
- **Upload rejected.** Check the allowed filename, type and limits displayed by
  the upload controls. Discard unneeded staged files before retrying.
- **Preparation failed.** Build remains unavailable until preparation succeeds.
  A normal validation or preparation failure leaves the active inputs unchanged.
  If a message specifically reports that recovery could not complete, follow
  that message and do not attempt Build.
- **Insufficient storage.** Discard unneeded candidate uploads or use
  **Output → Review storage cleanup** to review eligible generated files. Download
  anything needed before confirming deletion. If there is still insufficient
  space, download results and use a fresh session or contact the service operator.

The supplied training files have passed the web preparation checks.
Validate your own research dataset and assumptions for the intended study.

## Your data and the assistant

Access to detailed files depends on your session permissions. The **AI**
assistant starts with detailed-data access disabled. In that mode it can still
use parameter workbooks, aggregate chart values and permitted status information.

You can enable the assistant's detailed-data tools using its data-access button
and acknowledging the explanation. This can send detailed records to the selected
AI service. Turning access off restarts the assistant conversation, without
restarting the simulation. It cannot withdraw information already sent. Files,
text and screenshots you attach to a conversation are sent by your choice,
regardless of the detailed-data tool setting.

## When you finish

**Download everything you want to keep before ending the session.**

- Keep either the simulation or Visualiser tab open. Use **Visualiser ↗**
  or **Reopen simulation page** to return to the other page. Reopening the
  Visualiser starts with its default view. The completed runs remain available.
- After the last tab closes, the service normally allows **10 seconds** for
  reopening before cleanup can begin. This interval is configurable. A session
  can also expire, so save your results while you have access.
- **Leave** ends access immediately in both tabs, even if one is still open.
  It bypasses the reopening interval.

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
