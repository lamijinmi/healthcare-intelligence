"""Read-side queries used by the dashboards and the AI assistant.

Every query is a static, parameterized SQL string; user-controlled values are
validated against allowlists/patterns before binding. Nothing here accepts
free-form SQL.
"""

from __future__ import annotations

import re

import pandas as pd
from sqlalchemy import Engine

from data.db import read_frame
from services.geography import is_valid_state_abbr, normalize_county_fips

PLACES_VALUE_TYPES = {"CrdPrv": "Crude prevalence", "AgeAdjPrv": "Age-adjusted prevalence"}
CDI_VALUE_TYPES = {"CRDPREV": "Crude prevalence", "AGEADJPREV": "Age-adjusted prevalence"}
PLACES_TO_CDI_VALUE_TYPE = {"CrdPrv": "CRDPREV", "AgeAdjPrv": "AGEADJPREV"}

_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
_CCN_RE = re.compile(r"^[0-9A-Z]{6}$")
_SEARCH_KEY_RE = re.compile(r"^[0-9a-f]{16}$")


class QueryError(ValueError):
    """Invalid query parameter (never reaches the database)."""


def _state(value: str | None, *, allow_none: bool = True) -> str | None:
    if value is None or value == "":
        if allow_none:
            return None
        raise QueryError("A state is required")
    if not is_valid_state_abbr(value):
        raise QueryError(f"Unknown state code: {value!r}")
    return value.upper()


def _ident(value: str, what: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise QueryError(f"Invalid {what}: {value!r}")
    return value


def _opt(fragment: str, value: object) -> str:
    """Include a constant SQL fragment only when its bound value is provided.

    `fragment` is always a literal from this module, never user input; the value
    itself is bound as a parameter. Keeps optional filters portable to PostgreSQL.
    """
    return fragment if value is not None else ""


def _choice(value: str, allowed: dict[str, str] | set[str], what: str) -> str:
    if value not in allowed:
        raise QueryError(f"Invalid {what}: {value!r}")
    return value


# ------------------------------------------------------------------ CDC PLACES

# CDC short names that read as the opposite of what the measure counts. ACCESS2 is the share of
# adults 18-64 *without* health insurance, but its published short name is "Health Insurance".
SHORT_NAME_CLARIFICATIONS: dict[str, str] = {"ACCESS2": "No health insurance (ages 18-64)"}


def _clarify_short_names(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty or "short_name" not in frame.columns:
        return frame
    clarified = frame["measure_id"].map(SHORT_NAME_CLARIFICATIONS)
    return frame.assign(short_name=clarified.fillna(frame["short_name"]))


def places_measures(engine: Engine) -> pd.DataFrame:
    """Measures present in the loaded PLACES release, with dictionary definitions."""
    return _clarify_short_names(_places_measures(engine))


def _places_measures(engine: Engine) -> pd.DataFrame:
    return read_frame(
        engine,
        """
        SELECT p.*, m.measure_full_name AS full_name, m.brfss_frequency
        FROM (
            SELECT measure_id, MAX(measure) AS measure, MAX(short_name) AS short_name,
                   MAX(category) AS category, MAX(year) AS year, MAX(release) AS release,
                   COUNT(DISTINCT county_fips) AS counties
            FROM cdc_places_county GROUP BY measure_id
        ) p
        LEFT JOIN cdc_places_measures m ON m.measure_id = p.measure_id
        ORDER BY category, short_name
        """,
    )


def places_county(engine: Engine, measure_id: str, value_type_id: str, state: str | None = None) -> pd.DataFrame:
    measure_id = _ident(measure_id, "measure id")
    value_type_id = _choice(value_type_id, PLACES_VALUE_TYPES, "value type")
    state = _state(state)
    frame = read_frame(
        engine,
        f"""
        SELECT release, year, state_abbr, state_name, county_name, county_fips, measure_id, measure,
               short_name, value_type, unit, value, low_ci, high_ci, total_population,
               total_pop_18plus, lat, lon, footnote
        FROM cdc_places_county
        WHERE measure_id = :measure_id AND value_type_id = :vt{_opt(" AND state_abbr = :state", state)}
        ORDER BY state_abbr, county_name
        """,
        {"measure_id": measure_id, "vt": value_type_id, "state": state},
    )
    return _clarify_short_names(frame)


def places_wide(
    engine: Engine, value_type_id: str, state: str | None = None, measure_ids: list[str] | None = None
) -> pd.DataFrame:
    """County x measure matrix (one release, one value type) for multivariate analysis."""
    value_type_id = _choice(value_type_id, PLACES_VALUE_TYPES, "value type")
    state = _state(state)
    long = read_frame(
        engine,
        f"""
        SELECT county_fips, county_name, state_abbr, total_population, measure_id, value
        FROM cdc_places_county
        WHERE value_type_id = :vt{_opt(" AND state_abbr = :state", state)}
        """,
        {"vt": value_type_id, "state": state},
    )
    if long.empty:
        return long
    if measure_ids:
        wanted = [_ident(m, "measure id") for m in measure_ids]
        long = long[long["measure_id"].isin(wanted)]
    # Pivot on the county key alone (one row per county); a multi-column index with
    # dropna=False would build the Cartesian product of every index value.
    values = long.pivot(index="county_fips", columns="measure_id", values="value")
    values.columns.name = None
    attrs = long.drop_duplicates("county_fips").set_index("county_fips")[
        ["county_name", "state_abbr", "total_population"]
    ]
    return attrs.join(values, how="left").reset_index()


def places_national(engine: Engine, value_type_id: str) -> pd.DataFrame:
    """PLACES national (United States) model-based estimates for the loaded release."""
    value_type_id = _choice(value_type_id, PLACES_VALUE_TYPES, "value type")
    frame = read_frame(
        engine,
        """
        SELECT measure_id, short_name, year, value, low_ci, high_ci
        FROM cdc_places_national WHERE value_type_id = :vt
        """,
        {"vt": value_type_id},
    )
    return _clarify_short_names(frame)


def places_county_profile(engine: Engine, county_fips: str, value_type_id: str) -> pd.DataFrame:
    """All measures for one county alongside state and national county medians."""
    fips = normalize_county_fips(county_fips)
    if fips is None:
        raise QueryError(f"Invalid county FIPS: {county_fips!r}")
    value_type_id = _choice(value_type_id, PLACES_VALUE_TYPES, "value type")
    frame = read_frame(
        engine,
        """
        SELECT c.measure_id, c.short_name, c.category, c.year, c.value, c.low_ci, c.high_ci,
               c.county_name, c.state_abbr
        FROM cdc_places_county c
        WHERE c.county_fips = :fips AND c.value_type_id = :vt
        ORDER BY c.category, c.short_name
        """,
        {"fips": fips, "vt": value_type_id},
    )
    return _clarify_short_names(frame)


def places_medians(engine: Engine, value_type_id: str, state: str | None = None) -> pd.DataFrame:
    """Median county estimate per measure (nationally, or within one state)."""
    value_type_id = _choice(value_type_id, PLACES_VALUE_TYPES, "value type")
    state = _state(state)
    frame = read_frame(
        engine,
        f"""
        SELECT measure_id, value FROM cdc_places_county
        WHERE value_type_id = :vt AND value IS NOT NULL{_opt(" AND state_abbr = :state", state)}
        """,
        {"vt": value_type_id, "state": state},
    )
    if frame.empty:
        return pd.DataFrame(columns=["measure_id", "median", "n_counties"])
    out = frame.groupby("measure_id")["value"].agg(median="median", n_counties="count").reset_index()
    return out


# ------------------------------------------------------------------- CDC CDI


def cdi_indicators(engine: Engine) -> pd.DataFrame:
    return read_frame(
        engine,
        """
        SELECT question_id, MAX(question) AS question, MAX(topic) AS topic,
               MIN(year_start) AS first_year, MAX(year_end) AS last_year,
               COUNT(DISTINCT year_start) AS n_years
        FROM cdc_cdi_state
        GROUP BY question_id
        ORDER BY topic, question
        """,
    )


def cdi_values(
    engine: Engine,
    question_id: str,
    value_type_id: str,
    *,
    location: str | None = None,
    year: int | None = None,
) -> pd.DataFrame:
    question_id = _ident(question_id, "indicator id")
    value_type_id = _choice(value_type_id, CDI_VALUE_TYPES, "value type")
    if location is not None and location != "US":
        location = _state(location)
    if year is not None and not 1990 <= int(year) <= 2100:
        raise QueryError(f"Invalid year: {year}")
    return read_frame(
        engine,
        f"""
        SELECT question_id, question, topic, location_abbr, location_name, location_fips,
               year_start, year_end, value_type, unit, value, low_ci, high_ci, footnote
        FROM cdc_cdi_state
        WHERE question_id = :q AND value_type_id = :vt AND stratification_id = 'OVR'
          {_opt("AND location_abbr = :loc", location)} {_opt("AND year_start = :year", year)}
        ORDER BY location_abbr, year_start
        """,
        {"q": question_id, "vt": value_type_id, "loc": location, "year": year},
    )


# ------------------------------------------------------------------------- CMS


def hospitals(engine: Engine, state: str | None = None) -> pd.DataFrame:
    """Hospitals with their Medicare stays. CMS lists some hospitals without emergency services that also report
    emergency wait times (OP-18b), so either one counts towards ``has_emergency_dept``."""
    state = _state(state)
    return read_frame(
        engine,
        f"""
        SELECT h.*,
               CASE WHEN h.emergency_services = 'Yes' OR h.facility_id IN (
                   SELECT facility_id FROM cms_hospital_measures WHERE measure_id = 'OP_18b' AND score IS NOT NULL
               ) THEN 1 ELSE 0 END AS has_emergency_dept,
               i.total_discharges, i.total_benes AS inpatient_benes, i.total_medicare_payment,
               i.total_payment AS inpatient_total_payment, i.bene_avg_risk_score, i.data_year AS inpatient_year
        FROM cms_hospitals h
        LEFT JOIN cms_inpatient_provider i ON i.ccn = h.facility_id
        {_opt("WHERE h.state = :state", state)}
        ORDER BY h.facility_name
        """,
        {"state": state},
    )


def hospital_measure_catalog(engine: Engine) -> pd.DataFrame:
    return read_frame(
        engine,
        """
        SELECT dataset_id, measure_id, MAX(measure_name) AS measure_name,
               MIN(start_date) AS start_date, MAX(end_date) AS end_date,
               SUM(CASE WHEN score IS NOT NULL THEN 1 ELSE 0 END) AS hospitals_reporting
        FROM cms_hospital_measures
        GROUP BY dataset_id, measure_id
        ORDER BY dataset_id, measure_name
        """,
    )


def hospital_measures_for(engine: Engine, facility_id: str) -> pd.DataFrame:
    if not _CCN_RE.fullmatch(facility_id or ""):
        raise QueryError(f"Invalid CMS Certification Number: {facility_id!r}")
    return read_frame(
        engine,
        """
        SELECT dataset_id, measure_id, measure_name, score, score_text, compared_to_national,
               denominator, lower_estimate, higher_estimate, footnote, start_date, end_date
        FROM cms_hospital_measures
        WHERE facility_id = :fid
        ORDER BY dataset_id, measure_name
        """,
        {"fid": facility_id},
    )


def measure_distribution(engine: Engine, measure_id: str, state: str | None = None) -> pd.DataFrame:
    measure_id = _ident(measure_id, "measure id")
    state = _state(state)
    return read_frame(
        engine,
        f"""
        SELECT m.facility_id, h.facility_name, m.state, m.score, m.compared_to_national,
               m.denominator, m.start_date, m.end_date, m.measure_name
        FROM cms_hospital_measures m
        LEFT JOIN cms_hospitals h ON h.facility_id = m.facility_id
        WHERE m.measure_id = :mid{_opt(" AND m.state = :state", state)}
        """,
        {"mid": measure_id, "state": state},
    )


GEO_LEVELS = {"National", "State", "County"}


def geo_variation(engine: Engine, level: str, *, state: str | None = None, year: int | None = None) -> pd.DataFrame:
    level = _choice(level, GEO_LEVELS, "geographic level")
    state = _state(state)
    if year is not None and not 2000 <= int(year) <= 2100:
        raise QueryError(f"Invalid year: {year}")
    return read_frame(
        engine,
        f"""
        SELECT * FROM cms_geo_variation
        WHERE geo_level = :level{_opt(" AND state_abbr = :state", state)}{_opt(" AND year = :year", year)}
        ORDER BY year, geo_key
        """,
        {"level": level, "state": state, "year": year},
    )


def geo_variation_years(engine: Engine) -> list[int]:
    frame = read_frame(engine, "SELECT DISTINCT year FROM cms_geo_variation WHERE year IS NOT NULL ORDER BY year")
    return [int(y) for y in frame["year"]]


# ----------------------------------------------------------- ClinicalTrials.gov


def _search_key(key: str) -> str:
    if not _SEARCH_KEY_RE.fullmatch(key or ""):
        raise QueryError("Invalid search key")
    return key


def trial_searches(engine: Engine) -> pd.DataFrame:
    return read_frame(engine, "SELECT * FROM ct_searches ORDER BY retrieved_at DESC")


def trial_studies(engine: Engine, search_key: str) -> pd.DataFrame:
    return read_frame(
        engine,
        """
        SELECT s.* FROM ct_studies s
        JOIN ct_search_hits h ON h.nct_id = s.nct_id
        WHERE h.search_key = :k
        ORDER BY h.rank
        """,
        {"k": _search_key(search_key)},
    )


def trial_locations(engine: Engine, search_key: str) -> pd.DataFrame:
    return read_frame(
        engine,
        """
        SELECT l.* FROM ct_locations l
        JOIN ct_search_hits h ON h.nct_id = l.nct_id
        WHERE h.search_key = :k
        """,
        {"k": _search_key(search_key)},
    )


def trial_conditions(engine: Engine, search_key: str) -> pd.DataFrame:
    return read_frame(
        engine,
        """
        SELECT c.* FROM ct_conditions c
        JOIN ct_search_hits h ON h.nct_id = c.nct_id
        WHERE h.search_key = :k
        """,
        {"k": _search_key(search_key)},
    )


# ------------------------------------------------------------------ provenance


def dataset_metadata(engine: Engine) -> pd.DataFrame:
    return read_frame(engine, "SELECT * FROM dataset_metadata ORDER BY source, dataset_key")


def ingestion_runs(engine: Engine, limit: int = 200) -> pd.DataFrame:
    limit = max(1, min(int(limit), 5000))
    return read_frame(engine, "SELECT * FROM ingestion_runs ORDER BY run_id DESC LIMIT :n", {"n": limit})


def data_dictionary(engine: Engine, dataset_key: str) -> pd.DataFrame:
    return read_frame(
        engine,
        "SELECT field, label, dtype, description FROM data_dictionary WHERE dataset_key = :k ORDER BY field",
        {"k": _ident(dataset_key, "dataset key")},
    )
