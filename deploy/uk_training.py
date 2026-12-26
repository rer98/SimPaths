"""(C) Copyright 2026, by Ross Richardson
Select public UK examples for SingleRun packaging and local MultiRun preparation.
@author ross richardson
"""
from pathlib import Path
import re

TRAINING_YEAR = 2021
POLICY_YEARS = range(2011, 2027)
WORKBOOK_FOLDERS = ("model_parameters", "projections", "alignment_files", "regression_files", "scenario")
SCHEDULE = "UKMOD/UKMODpolicySchedule.xlsx"
ECONOMIC = "model_parameters/economic_time_series.xlsx"


def training_files(directory):
    """Return the confirmed survey year and the files keyed by active model path."""
    root = Path(directory)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Use the original input directory")

    def checked(relative):
        path = root / relative
        if not path.is_file() or any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(root)):
            raise ValueError(f"Missing or linked training file: {relative}")
        return path

    surveys = sorted((root / "InitialPopulations/training").glob("training_population_initial_UK_*.csv"))
    survey = re.fullmatch(r"training_(population_initial_UK_([0-9]{4})\.csv)", surveys[0].name) if len(surveys)==1 else None
    if not survey or int(survey[2]) != TRAINING_YEAR:
        raise ValueError(f"Expected one UK training survey for {TRAINING_YEAR}. Review the release and its model limits.")
    year = int(survey[2])
    source = {f"InitialPopulations/{survey[1]}": checked(surveys[0].relative_to(root)),
              SCHEDULE: checked("UKMOD/UKMODoutput/training/UKMODpolicySchedule.xlsx"),
              ECONOMIC: checked(ECONOMIC)}
    for folder in WORKBOOK_FOLDERS:
        for path in sorted((root / folder).glob("*.xlsx")):
            if folder == "scenario" and path.name.lower() == "scenario_cpi.xlsx":
                continue  # Obsolete in the UK 2026.12.24 release.
            if re.fullmatch(r"[A-Za-z0-9_.-]+\.xlsx", path.name):
                key = f"{folder}/{path.name}"
                source[key] = checked(key)
    for system_year in POLICY_YEARS:
        name = f"uk_{system_year}_std.txt"
        source["UKMOD/UKMODoutput/" + name] = checked("UKMOD/UKMODoutput/training/" + name)
    return year, source
