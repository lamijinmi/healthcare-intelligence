"""Database schema and engine (SQLAlchemy Core).

SQLite by default; any SQLAlchemy URL (e.g. PostgreSQL) works through the
DATABASE_URL environment variable because the schema uses portable types only.
Each source has its own tables — unrelated indicators are never merged into
one table.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import (
    Column,
    Engine,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    event,
    text,
)

log = logging.getLogger(__name__)

metadata = MetaData()

ingestion_runs = Table(
    "ingestion_runs",
    metadata,
    Column("run_id", Integer, primary_key=True, autoincrement=True),
    Column("dataset_key", String(64), nullable=False, index=True),
    Column("source", String(32), nullable=False),
    Column("dataset_id", String(64), nullable=False),
    Column("title", Text),
    Column("request_url", Text),
    Column("started_at", String(32), nullable=False),
    Column("finished_at", String(32)),
    Column("status", String(16), nullable=False),  # running | success | failed
    Column("records_fetched", Integer, default=0),
    Column("records_loaded", Integer, default=0),
    Column("duplicates_dropped", Integer, default=0),
    Column("invalid_dropped", Integer, default=0),
    Column("source_updated_at", String(32)),
    Column("raw_path", Text),
    Column("clean_path", Text),
    Column("issues", Text),  # JSON list
    Column("error_message", Text),
    Column("params", Text),  # JSON
)

dataset_metadata = Table(
    "dataset_metadata",
    metadata,
    Column("dataset_key", String(64), primary_key=True),
    Column("source", String(32), nullable=False),
    Column("dataset_id", String(64), nullable=False),
    Column("title", Text),
    Column("landing_page", Text),
    Column("dictionary_url", Text),
    Column("api_endpoint", Text),
    Column("license", Text),
    Column("description", Text),
    Column("source_updated_at", String(32)),
    Column("retrieved_at", String(32)),
)

data_dictionary = Table(
    "data_dictionary",
    metadata,
    Column("dataset_key", String(64), primary_key=True),
    Column("field", String(128), primary_key=True),
    Column("label", Text),
    Column("dtype", String(64)),
    Column("description", Text),
)

cdc_places_county = Table(
    "cdc_places_county",
    metadata,
    Column("release", String(8), primary_key=True),
    Column("county_fips", String(5), primary_key=True),
    Column("measure_id", String(32), primary_key=True),
    Column("value_type_id", String(16), primary_key=True),
    Column("year", Integer),
    Column("state_abbr", String(2), index=True),
    Column("state_name", String(64)),
    Column("county_name", String(128)),
    Column("category_id", String(16)),
    Column("category", String(64)),
    Column("measure", Text),
    Column("short_name", String(128)),
    Column("value_type", String(64)),
    Column("unit", String(8)),
    Column("value", Float),
    Column("low_ci", Float),
    Column("high_ci", Float),
    Column("footnote_symbol", String(16)),
    Column("footnote", Text),
    Column("total_population", Integer),
    Column("total_pop_18plus", Integer),
    Column("lat", Float),
    Column("lon", Float),
    Column("data_source", String(16)),
    Column("run_id", Integer),
)

cdc_places_national = Table(
    "cdc_places_national",
    metadata,
    Column("release", String(8), primary_key=True),
    Column("measure_id", String(32), primary_key=True),
    Column("value_type_id", String(16), primary_key=True),
    Column("year", Integer),
    Column("measure", Text),
    Column("short_name", String(128)),
    Column("category", String(64)),
    Column("value_type", String(64)),
    Column("unit", String(8)),
    Column("value", Float),
    Column("low_ci", Float),
    Column("high_ci", Float),
    Column("total_population", Integer),
    Column("run_id", Integer),
)

cdc_places_measures = Table(
    "cdc_places_measures",
    metadata,
    Column("measure_id", String(32), primary_key=True),
    Column("measure_full_name", Text),
    Column("short_name", String(128)),
    Column("category_id", String(16)),
    Column("category", String(64)),
    Column("brfss_frequency", String(32)),
    Column("run_id", Integer),
)

cdc_cdi_state = Table(
    "cdc_cdi_state",
    metadata,
    Column("question_id", String(16), primary_key=True),
    Column("location_abbr", String(4), primary_key=True),
    Column("year_start", Integer, primary_key=True),
    Column("year_end", Integer, primary_key=True),
    Column("value_type_id", String(16), primary_key=True),
    Column("stratification_id", String(16), primary_key=True),
    Column("location_name", String(64)),
    Column("location_fips", String(2)),
    Column("topic_id", String(16)),
    Column("topic", String(128)),
    Column("question", Text),
    Column("value_type", String(64)),
    Column("unit", String(8)),
    Column("value", Float),
    Column("low_ci", Float),
    Column("high_ci", Float),
    Column("footnote_symbol", String(16)),
    Column("footnote", Text),
    Column("data_source", String(16)),
    Column("run_id", Integer),
)

cms_hospitals = Table(
    "cms_hospitals",
    metadata,
    Column("facility_id", String(6), primary_key=True),
    Column("facility_name", Text),
    Column("address", Text),
    Column("city", String(128)),
    Column("state", String(2), index=True),
    Column("zip_code", String(5)),
    Column("county_name", String(128)),
    Column("phone", String(32)),
    Column("hospital_type", String(128)),
    Column("ownership", String(128)),
    Column("emergency_services", String(8)),
    Column("birthing_friendly", String(8)),
    Column("overall_rating", Integer),
    Column("rating_footnote", Text),
    Column("mort_measures", Integer),
    Column("mort_better", Integer),
    Column("mort_worse", Integer),
    Column("safety_measures", Integer),
    Column("safety_better", Integer),
    Column("safety_worse", Integer),
    Column("readm_measures", Integer),
    Column("readm_better", Integer),
    Column("readm_worse", Integer),
    Column("pt_exp_measures", Integer),
    Column("te_measures", Integer),
    Column("run_id", Integer),
)

cms_hospital_measures = Table(
    "cms_hospital_measures",
    metadata,
    Column("dataset_id", String(16), primary_key=True),
    Column("facility_id", String(6), primary_key=True),
    Column("measure_id", String(64), primary_key=True),
    Column("state", String(2), index=True),
    Column("measure_name", Text),
    Column("compared_to_national", Text),
    Column("denominator", Float),
    Column("score", Float),
    Column("score_text", String(64)),
    Column("lower_estimate", Float),
    Column("higher_estimate", Float),
    Column("footnote", Text),
    Column("start_date", String(10)),
    Column("end_date", String(10)),
    Column("run_id", Integer),
)

cms_inpatient_provider = Table(
    "cms_inpatient_provider",
    metadata,
    Column("ccn", String(6), primary_key=True),
    Column("data_year", Integer),
    Column("provider_name", Text),
    Column("city", String(128)),
    Column("state", String(2), index=True),
    Column("state_fips", String(2)),
    Column("zip5", String(5)),
    Column("ruca", String(8)),
    Column("ruca_desc", Text),
    Column("total_benes", Float),
    Column("total_discharges", Float),
    Column("total_covered_days", Float),
    Column("total_days", Float),
    Column("total_submitted_charges", Float),
    Column("total_payment", Float),
    Column("total_medicare_payment", Float),
    Column("bene_avg_age", Float),
    Column("bene_avg_risk_score", Float),
    Column("bene_dual_count", Float),
    Column("run_id", Integer),
)

_geo_numeric = [
    "benes_total",
    "benes_ffs",
    "benes_ma",
    "ma_participation_rate",
    "avg_age",
    "female_pct",
    "dual_pct",
    "total_payment",
    "payment_per_capita",
    "std_payment_per_capita",
    "ip_payment_pc",
    "op_payment_pc",
    "snf_payment_pc",
    "hh_payment_pc",
    "hospice_payment_pc",
    "em_payment_pc",
    "procedures_payment_pc",
    "imaging_payment_pc",
    "tests_payment_pc",
    "dme_payment_pc",
    "ip_stays_per_1000",
    "er_visits_per_1000",
    "readmission_rate",
    "pqi03_diabetes_65_74",
    "pqi08_chf_65_74",
]
cms_geo_variation = Table(
    "cms_geo_variation",
    metadata,
    Column("year", Integer, primary_key=True),
    Column("geo_level", String(16), primary_key=True),
    Column("geo_key", String(5), primary_key=True),
    Column("geo_desc", String(128)),
    Column("geo_code", String(8)),
    Column("state_abbr", String(2), index=True),
    Column("county_fips", String(5)),
    Column("county_name", String(128)),
    *(Column(name, Float) for name in _geo_numeric),
    Column("run_id", Integer),
)

ct_searches = Table(
    "ct_searches",
    metadata,
    Column("search_key", String(32), primary_key=True),
    Column("description", Text),
    Column("params", Text),
    Column("total_count", Integer),
    Column("fetched_count", Integer),
    Column("api_version", String(16)),
    Column("data_timestamp", String(32)),
    Column("retrieved_at", String(32)),
    Column("run_id", Integer),
)

ct_search_hits = Table(
    "ct_search_hits",
    metadata,
    Column("search_key", String(32), primary_key=True),
    Column("nct_id", String(11), primary_key=True),
    Column("rank", Integer),
)

ct_studies = Table(
    "ct_studies",
    metadata,
    Column("nct_id", String(11), primary_key=True),
    Column("brief_title", Text),
    Column("overall_status", String(32), index=True),
    Column("status_label", String(64)),
    Column("phases", String(64)),
    Column("phase_label", String(64)),
    Column("study_type", String(32)),
    Column("conditions", Text),
    Column("interventions", Text),
    Column("intervention_types", Text),
    Column("lead_sponsor", Text),
    Column("sponsor_class", String(32)),
    Column("enrollment", Integer),
    Column("enrollment_type", String(16)),
    Column("start_date", String(10)),
    Column("start_year", Integer),
    Column("primary_completion_date", String(10)),
    Column("completion_date", String(10)),
    Column("first_posted", String(10)),
    Column("first_posted_year", Integer),
    Column("last_updated", String(10)),
    Column("n_locations", Integer),
    Column("n_us_locations", Integer),
    Column("url", Text),
    Column("retrieved_at", String(32)),
    Column("run_id", Integer),
)

ct_locations = Table(
    "ct_locations",
    metadata,
    Column("nct_id", String(11), nullable=False, index=True),
    Column("facility", Text),
    Column("city", String(128)),
    Column("state", String(128)),
    Column("state_abbr", String(2)),
    Column("country", String(128)),
    Column("lat", Float),
    Column("lon", Float),
)

ct_conditions = Table(
    "ct_conditions",
    metadata,
    Column("nct_id", String(11), primary_key=True),
    Column("condition", String(512), primary_key=True),
)

TABLES: Mapping[str, Table] = metadata.tables


def _sqlite_pragmas(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()


def make_engine(url: str) -> Engine:
    """Create an engine; ensures the SQLite parent directory exists."""
    if url.startswith("sqlite:///") and ":memory:" not in url:
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, future=True, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _sqlite_pragmas)
    return engine


_ENGINES: dict[str, Engine] = {}


def get_engine(url: str) -> Engine:
    """Process-wide engine per database URL (schema created on first use)."""
    engine = _ENGINES.get(url)
    if engine is None:
        engine = make_engine(url)
        init_db(engine)
        _ENGINES[url] = engine
    return engine


def dispose_engines() -> None:
    """Close pooled connections of every cached engine (tests, shutdown)."""
    for engine in _ENGINES.values():
        engine.dispose()
    _ENGINES.clear()


def init_db(engine: Engine) -> None:
    metadata.create_all(engine)


def replace_rows(engine: Engine, table: Table, frame: pd.DataFrame, where: Mapping[str, Any] | None = None) -> int:
    """Atomically delete the matching snapshot and insert ``frame``.

    ``where`` restricts the delete (e.g. one PLACES release); None replaces the
    whole table. Unknown frame columns are rejected to catch schema drift.
    """
    unknown = set(frame.columns) - set(table.columns.keys())
    if unknown:
        raise ValueError(f"Columns not in {table.name}: {sorted(unknown)}")
    stmt = delete(table)
    for key, value in (where or {}).items():
        stmt = stmt.where(table.c[key] == value)
    with engine.begin() as conn:
        conn.execute(stmt)
        if not frame.empty:
            frame.to_sql(table.name, conn, if_exists="append", index=False, chunksize=5000)
            if engine.dialect.name == "sqlite":
                # Lets SQLite use an index whose first column (the release) isn't in the query.
                conn.exec_driver_sql(f"ANALYZE {table.name}")
    return len(frame)


def upsert_rows(engine: Engine, table: Table, frame: pd.DataFrame, key_cols: list[str]) -> int:
    """Delete rows sharing ``key_cols`` values with ``frame`` then insert (portable upsert)."""
    if frame.empty:
        return 0
    unknown = set(frame.columns) - set(table.columns.keys())
    if unknown:
        raise ValueError(f"Columns not in {table.name}: {sorted(unknown)}")
    keys = frame[key_cols].drop_duplicates()
    with engine.begin() as conn:
        if len(key_cols) == 1:
            values = keys[key_cols[0]].tolist()
            for start in range(0, len(values), 500):
                conn.execute(delete(table).where(table.c[key_cols[0]].in_(values[start : start + 500])))
        else:
            for row in keys.itertuples(index=False):
                stmt = delete(table)
                for col, value in zip(key_cols, row, strict=True):
                    stmt = stmt.where(table.c[col] == value)
                conn.execute(stmt)
        frame.to_sql(table.name, conn, if_exists="append", index=False, chunksize=5000)
    return len(frame)


def read_frame(engine: Engine, sql: str, params: Mapping[str, Any] | None = None) -> pd.DataFrame:
    """Run a parameterized read query. Callers must never interpolate user input into ``sql``."""
    with engine.connect() as conn:
        return pd.read_sql_query(text(sql), conn, params=dict(params or {}))


def table_count(engine: Engine, table_name: str) -> int:
    if table_name not in TABLES:
        raise ValueError(f"Unknown table: {table_name}")
    with engine.connect() as conn:
        return int(conn.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar_one())  # noqa: S608 - allowlisted name
