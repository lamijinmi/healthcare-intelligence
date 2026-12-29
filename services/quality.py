"""Data quality reporting: completeness, coverage, freshness and identifier linkage.

Everything here is computed from what is actually loaded; nothing is estimated
or filled in.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import pandas as pd
from sqlalchemy import Engine, inspect

from data.db import TABLES, read_frame, table_count
from services.geography import STATE_ABBRS_50_DC

# Columns worth profiling per table (identifiers + analytic values).
PROFILE_COLUMNS: dict[str, list[str]] = {
    "cdc_places_county": [
        "county_fips",
        "state_abbr",
        "measure_id",
        "value",
        "low_ci",
        "high_ci",
        "total_population",
        "lat",
    ],
    "cdc_cdi_state": ["location_abbr", "question_id", "year_start", "value", "low_ci", "high_ci", "footnote"],
    "cms_hospitals": ["facility_id", "state", "hospital_type", "ownership", "overall_rating", "zip_code"],
    "cms_hospital_measures": [
        "facility_id",
        "measure_id",
        "score",
        "denominator",
        "compared_to_national",
        "start_date",
    ],
    "cms_geo_variation": [
        "geo_key",
        "year",
        "benes_ffs",
        "payment_per_capita",
        "std_payment_per_capita",
        "readmission_rate",
    ],
    "cms_inpatient_provider": ["ccn", "state", "total_discharges", "total_medicare_payment", "bene_avg_risk_score"],
    "ct_studies": ["nct_id", "overall_status", "phases", "lead_sponsor", "enrollment", "start_date"],
    "ct_locations": ["nct_id", "facility", "city", "state", "country", "lat"],
}


@dataclass(frozen=True, slots=True)
class LinkageResult:
    name: str
    left: str
    right: str
    left_keys: int
    matched: int
    note: str

    @property
    def match_rate(self) -> float:
        return self.matched / self.left_keys if self.left_keys else 0.0


def table_counts(engine: Engine) -> pd.DataFrame:
    return pd.DataFrame([{"table": name, "rows": table_count(engine, name)} for name in sorted(TABLES)])


def missingness(engine: Engine, table: str, columns: list[str] | None = None) -> pd.DataFrame:
    """Percent NULL per column. Column names come from the schema allowlist, never from users."""
    if table not in TABLES:
        raise ValueError(f"Unknown table: {table}")
    valid = set(TABLES[table].columns.keys())
    cols = [c for c in (columns or PROFILE_COLUMNS.get(table, list(valid))) if c in valid]
    if not cols:
        return pd.DataFrame(columns=["table", "column", "rows", "missing", "missing_pct"])
    select_list = ", ".join(f"SUM(CASE WHEN {c} IS NULL THEN 1 ELSE 0 END) AS {c}" for c in cols)
    frame = read_frame(engine, f"SELECT COUNT(*) AS n_rows, {select_list} FROM {table}")  # noqa: S608 - schema allowlist
    n_rows = int(frame.at[0, "n_rows"] or 0)
    rows = []
    for col in cols:
        missing = int(frame.at[0, col] or 0)
        rows.append(
            {
                "table": table,
                "column": col,
                "rows": n_rows,
                "missing": missing,
                "missing_pct": round(100 * missing / n_rows, 2) if n_rows else None,
            }
        )
    return pd.DataFrame(rows)


def all_missingness(engine: Engine) -> pd.DataFrame:
    return pd.concat([missingness(engine, t) for t in PROFILE_COLUMNS], ignore_index=True)


def places_coverage(engine: Engine) -> pd.DataFrame:
    """Counties with an estimate, per state and measure — exposes states/measures absent from a release."""
    frame = read_frame(
        engine,
        """
        SELECT state_abbr, measure_id, COUNT(DISTINCT county_fips) AS counties,
               SUM(CASE WHEN value IS NULL THEN 1 ELSE 0 END) AS null_values
        FROM cdc_places_county WHERE value_type_id = 'CrdPrv'
        GROUP BY state_abbr, measure_id
        """,
    )
    return frame


def places_state_gaps(engine: Engine) -> pd.DataFrame:
    """Which of the 50 states + DC are missing entirely or lack some measures."""
    coverage = places_coverage(engine)
    if coverage.empty:
        return pd.DataFrame(columns=["state_abbr", "measures_present", "measures_total", "status"])
    total_measures = coverage["measure_id"].nunique()
    per_state = coverage.groupby("state_abbr")["measure_id"].nunique().rename("measures_present")
    out = pd.DataFrame({"state_abbr": list(STATE_ABBRS_50_DC)}).merge(
        per_state.reset_index(), on="state_abbr", how="left"
    )
    out["measures_present"] = out["measures_present"].fillna(0).astype(int)
    out["measures_total"] = total_measures
    out["status"] = out["measures_present"].map(
        lambda n: "absent from release" if n == 0 else ("complete" if n == total_measures else "partial")
    )
    return out


def ci_violations(engine: Engine) -> int:
    frame = read_frame(
        engine,
        """
        SELECT COUNT(*) AS n FROM cdc_places_county
        WHERE value IS NOT NULL AND low_ci IS NOT NULL AND high_ci IS NOT NULL
          AND (low_ci > value OR high_ci < value)
        """,
    )
    return int(frame.at[0, "n"])


def freshness(engine: Engine) -> pd.DataFrame:
    """Last successful refresh and publisher update date per dataset."""
    meta = read_frame(
        engine, "SELECT dataset_key, source, title, source_updated_at, retrieved_at FROM dataset_metadata"
    )
    runs = read_frame(
        engine,
        """
        SELECT dataset_key,
               MAX(CASE WHEN status = 'success' THEN finished_at END) AS last_success_at,
               MAX(CASE WHEN status = 'failed' THEN finished_at END) AS last_failure_at,
               SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failures
        FROM ingestion_runs GROUP BY dataset_key
        """,
    )
    out = meta.merge(runs, on="dataset_key", how="outer")
    now = datetime.now(tz=UTC)

    def age_days(value: object) -> float | None:
        if not isinstance(value, str) or not value:
            return None
        try:
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        return round((now - stamp).total_seconds() / 86400, 1)

    out["days_since_refresh"] = out["last_success_at"].map(age_days)
    return out


def identifier_linkage(engine: Engine) -> list[LinkageResult]:
    """How well validated identifiers link across sources (no name matching)."""
    results: list[LinkageResult] = []
    names = set(inspect(engine).get_table_names())
    if {"cms_inpatient_provider", "cms_hospitals"} <= names:
        frame = read_frame(
            engine,
            """
            SELECT COUNT(*) AS n, SUM(CASE WHEN h.facility_id IS NOT NULL THEN 1 ELSE 0 END) AS matched
            FROM cms_inpatient_provider i LEFT JOIN cms_hospitals h ON h.facility_id = i.ccn
            """,
        )
        results.append(
            LinkageResult(
                name="Hospitals with Medicare stays, found in the hospital list",
                left="cms_inpatient_provider.ccn",
                right="cms_hospitals.facility_id",
                left_keys=int(frame.at[0, "n"] or 0),
                matched=int(frame.at[0, "matched"] or 0),
                note=("Hospitals are matched by CMS number. The ones that don't match have usually closed or merged."),
            )
        )
    if {"cdc_places_county", "cms_geo_variation"} <= names:
        frame = read_frame(
            engine,
            """
            WITH p AS (SELECT DISTINCT county_fips, year FROM cdc_places_county WHERE measure_id = 'DIABETES'),
                 g AS (SELECT DISTINCT county_fips, year FROM cms_geo_variation WHERE geo_level = 'County')
            SELECT COUNT(*) AS n, SUM(CASE WHEN g.county_fips IS NOT NULL THEN 1 ELSE 0 END) AS matched
            FROM p LEFT JOIN g ON g.county_fips = p.county_fips AND g.year = p.year
            """,
        )
        results.append(
            LinkageResult(
                name="CDC counties, found in the Medicare spending data",
                left="cdc_places_county.county_fips",
                right="cms_geo_variation.county_fips",
                left_keys=int(frame.at[0, "n"] or 0),
                matched=int(frame.at[0, "matched"] or 0),
                note=(
                    "Counties are matched by code and year. A miss usually means a boundary changed, or CMS hid a "
                    "county with very few people."
                ),
            )
        )
    return results


def unmatched_places_counties(engine: Engine, limit: int = 50) -> pd.DataFrame:
    return read_frame(
        engine,
        """
        WITH p AS (SELECT DISTINCT county_fips, county_name, state_abbr, year FROM cdc_places_county
                   WHERE measure_id = 'DIABETES'),
             g AS (SELECT DISTINCT county_fips, year FROM cms_geo_variation WHERE geo_level = 'County')
        SELECT p.state_abbr, p.county_name, p.county_fips, p.year
        FROM p LEFT JOIN g ON g.county_fips = p.county_fips AND g.year = p.year
        WHERE g.county_fips IS NULL
        ORDER BY p.state_abbr, p.county_name
        LIMIT :n
        """,
        {"n": max(1, min(int(limit), 1000))},
    )
