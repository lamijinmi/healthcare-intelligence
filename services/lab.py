"""Analysis frames for the Data Science Lab (shared by the Streamlit app and the HTTP API).

Each frame holds only compatible, identifier-linked measures for one unit of
analysis (counties or hospitals) and carries the notes a reader needs to
interpret it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sqlalchemy import Engine

from data import repository as repo
from services.analysis import MEDICARE_LAB_COLUMNS, join_medicare

FRAMES: dict[str, str] = {
    "places": "County health rates (CDC)",
    "places_medicare": "County health rates with Medicare spending (CDC and CMS)",
    "hospitals": "Hospital ratings, quality and Medicare stays (CMS)",
}

HOSPITAL_LABELS: dict[str, str] = {
    "overall_rating": "Overall star rating",
    "total_discharges": "Medicare inpatient discharges",
    "medicare_payment_per_discharge": "Medicare payment per discharge ($, derived)",
    "bene_avg_risk_score": "Average beneficiary risk score",
    "mort_worse_share": "Share of mortality measures worse than national",
    "readm_worse_share": "Share of readmission measures worse than national",
    "safety_better": "Safety measures better than national (count)",
}
DEFAULT_PLACES_VARIABLES = ["DIABETES", "OBESITY", "LPA", "BPHIGH", "CSMOKING", "ACCESS2", "FOODINSECU"]


@dataclass(slots=True)
class LabFrame:
    kind: str
    data: pd.DataFrame
    variables: list[str]
    labels: dict[str, str]
    id_cols: list[str]
    group_col: str | None
    dataset_keys: list[str]
    defaults: list[str]
    notes: list[str] = field(default_factory=list)
    link: dict[str, int] | None = None


class LabFrameError(ValueError):
    """The requested frame cannot be built from the loaded data."""


def build_lab_frame(engine: Engine, kind: str, value_type: str, state: str | None) -> LabFrame:
    if kind not in FRAMES:
        raise LabFrameError(f"Unknown analysis dataset: {kind!r}")
    if kind == "hospitals":
        return _hospital_frame(engine, state)
    return _places_frame(engine, kind, value_type, state)


def _places_frame(engine: Engine, kind: str, value_type: str, state: str | None) -> LabFrame:
    measures = repo.places_measures(engine)
    data = repo.places_wide(engine, value_type, state)
    if data.empty or measures.empty:
        raise LabFrameError("PLACES data is not loaded.")
    names = dict(zip(measures["measure_id"], measures["short_name"], strict=True))
    variables = [c for c in data.columns if c in names]
    labels = {c: str(names[c]) for c in variables}
    notes = [
        "CDC models all of its county rates from the same survey and Census data, so they track each other more "
        "closely than separate measurements would."
    ]
    dataset_keys = ["cdc_places_county"]
    link = None
    if kind == "places_medicare":
        brfss_year = int(measures["year"].mode().iloc[0])
        if brfss_year not in repo.geo_variation_years(engine):
            raise LabFrameError(f"Medicare Geographic Variation has no {brfss_year} county data loaded.")
        county_gv = repo.geo_variation(engine, "County", state=state, year=brfss_year)
        data, link = join_medicare(data, county_gv, brfss_year)
        year_of = dict(zip(measures["measure_id"], measures["year"], strict=True))
        misaligned = [c for c in variables if year_of.get(c) != brfss_year]
        variables = [c for c in variables if c not in misaligned]
        if misaligned:
            notes.append(
                f"Left out {len(misaligned)} CDC measures that are not from {brfss_year} "
                f"({', '.join(sorted(misaligned))})."
            )
        medicare = [f"medicare_{c}" for c in MEDICARE_LAB_COLUMNS]
        variables += medicare
        labels.update({f"medicare_{k}": v for k, v in MEDICARE_LAB_COLUMNS.items()})
        dataset_keys.append("cms_geo_variation")
        notes.append(
            f"{link['matched']:,} of {link['places_counties']:,} counties have both CDC and Medicare data for "
            f"{brfss_year}. The CDC rates cover all adults. The Medicare figures cover only people in Original "
            "Medicare, and their rates run from 0 to 1."
        )
    defaults = [v for v in [*DEFAULT_PLACES_VARIABLES, "medicare_std_payment_per_capita"] if v in variables]
    return LabFrame(
        kind=kind,
        data=data,
        variables=variables,
        labels=labels,
        id_cols=["county_fips", "county_name", "state_abbr"],
        group_col="state_abbr" if state is None else None,
        dataset_keys=dataset_keys,
        defaults=defaults,
        notes=notes,
        link=link,
    )


def _hospital_frame(engine: Engine, state: str | None) -> LabFrame:
    hosp = repo.hospitals(engine, state)
    if hosp.empty:
        raise LabFrameError("CMS hospital data is not loaded.")
    hosp = hosp.assign(
        medicare_payment_per_discharge=hosp["total_medicare_payment"] / hosp["total_discharges"],
        mort_worse_share=hosp["mort_worse"] / hosp["mort_measures"].replace(0, np.nan),
        readm_worse_share=hosp["readm_worse"] / hosp["readm_measures"].replace(0, np.nan),
    )
    return LabFrame(
        kind="hospitals",
        data=hosp,
        variables=list(HOSPITAL_LABELS),
        labels=dict(HOSPITAL_LABELS),
        id_cols=["facility_id", "facility_name", "state"],
        group_col="state" if state is None else None,
        dataset_keys=["cms_hospital_general", "cms_inpatient_provider"],
        defaults=list(HOSPITAL_LABELS),
        notes=[
            "Differences between hospitals can come from how sick their patients are, their size and where they are. "
            "Star ratings combine several years of data, while hospital stays cover a single year."
        ],
    )


def shared_inputs_note(kind: str, target: str, features: list[str]) -> str | None:
    """Why a high score is partly built in, when the target and a predictor come from the same calculation."""
    if kind == "hospitals":
        quality_scores = {"mort_worse_share", "readm_worse_share", "safety_better"}
        others = set(features)
        if (target == "overall_rating" and others & quality_scores) or (
            target in quality_scores and "overall_rating" in others
        ):
            return (
                "CMS works out each star rating partly from mortality, readmission and safety scores, so predicting "
                "one from the other is partly circular."
            )
        return None
    payments = {"medicare_payment_per_capita", "medicare_std_payment_per_capita"}
    if target in payments and payments & set(features):
        return (
            "Both Medicare payment measures count the same spending. The standardized one just takes out regional "
            "price differences, so predicting one from the other is mostly circular."
        )
    if target.startswith("medicare_") or all(f.startswith("medicare_") for f in features):
        return None
    return (
        "CDC estimates all of its county rates from the same survey and Census data, so they move together by design. "
        "Part of any high score here comes from CDC’s method."
    )


def validate_variables(frame: LabFrame, variables: list[str]) -> list[str]:
    """Allowlist requested variables against the frame (no arbitrary column access)."""
    unknown = [v for v in variables if v not in frame.variables]
    if unknown:
        raise LabFrameError(f"Unknown variables for this dataset: {unknown}")
    return list(dict.fromkeys(variables))
