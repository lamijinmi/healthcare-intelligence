"""Streamlit-cached access to settings, the database and read queries.

Query results are cached per argument tuple; ``clear_caches()`` runs after a
refresh so dashboards never show stale numbers next to a new refresh time.
"""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd
import streamlit as st
from sqlalchemy import Engine

from app.config import Settings, get_settings
from data import repository as repo
from data.db import get_engine
from services import quality
from services.http import ApiClient
from services.pipeline import IngestionPipeline, RunResult, TrialSearchOutcome
from services.registry import DatasetSpec, dataset_specs
from services.sources.clinicaltrials import TrialSearch

TTL = 3600


@st.cache_resource(show_spinner=False)
def settings() -> Settings:
    return get_settings()


@st.cache_resource(show_spinner=False)
def engine() -> Engine:
    return get_engine(settings().storage.database_url)


@st.cache_resource(show_spinner=False)
def specs() -> dict[str, DatasetSpec]:
    return dataset_specs(settings())


def clear_caches() -> None:
    st.cache_data.clear()


def run_refresh(groups: list[str], progress: Callable[[str], None]) -> list[RunResult]:
    with ApiClient(settings().http) as client:
        pipeline = IngestionPipeline(settings(), engine(), client, progress=progress)
        results = pipeline.run_groups(groups)
    clear_caches()
    return results


def run_dataset_refresh(key: str, progress: Callable[[str], None]) -> RunResult:
    with ApiClient(settings().http) as client:
        result = IngestionPipeline(settings(), engine(), client, progress=progress).run_dataset(key)
    clear_caches()
    return result


def search_trials(search: TrialSearch, force: bool = False) -> TrialSearchOutcome:
    with ApiClient(settings().http) as client:
        outcome = IngestionPipeline(settings(), engine(), client).search_trials(search, force=force)
    if not outcome.from_cache:
        clear_caches()
    return outcome


# --------------------------------------------------------------------- queries


@st.cache_data(ttl=TTL, show_spinner=False)
def table_counts() -> pd.DataFrame:
    return quality.table_counts(engine())


@st.cache_data(ttl=TTL, show_spinner=False)
def dataset_metadata() -> pd.DataFrame:
    return repo.dataset_metadata(engine())


@st.cache_data(ttl=TTL, show_spinner=False)
def ingestion_runs(limit: int = 200) -> pd.DataFrame:
    return repo.ingestion_runs(engine(), limit)


@st.cache_data(ttl=TTL, show_spinner=False)
def freshness() -> pd.DataFrame:
    return quality.freshness(engine())


@st.cache_data(ttl=TTL, show_spinner=False)
def data_dictionary(dataset_key: str) -> pd.DataFrame:
    return repo.data_dictionary(engine(), dataset_key)


@st.cache_data(ttl=TTL, show_spinner=False)
def places_measures() -> pd.DataFrame:
    return repo.places_measures(engine())


@st.cache_data(ttl=TTL, show_spinner=False)
def places_county(measure_id: str, value_type: str, state: str | None) -> pd.DataFrame:
    return repo.places_county(engine(), measure_id, value_type, state)


@st.cache_data(ttl=TTL, show_spinner=False)
def places_wide(value_type: str, state: str | None) -> pd.DataFrame:
    return repo.places_wide(engine(), value_type, state)


@st.cache_data(ttl=TTL, show_spinner=False)
def places_profile(county_fips: str, value_type: str) -> pd.DataFrame:
    return repo.places_county_profile(engine(), county_fips, value_type)


@st.cache_data(ttl=TTL, show_spinner=False)
def places_medians(value_type: str, state: str | None) -> pd.DataFrame:
    return repo.places_medians(engine(), value_type, state)


@st.cache_data(ttl=TTL, show_spinner=False)
def places_national(value_type: str) -> pd.DataFrame:
    return repo.places_national(engine(), value_type)


@st.cache_data(ttl=TTL, show_spinner=False)
def cdi_indicators() -> pd.DataFrame:
    return repo.cdi_indicators(engine())


@st.cache_data(ttl=TTL, show_spinner=False)
def cdi_values(question_id: str, value_type: str, location: str | None = None, year: int | None = None) -> pd.DataFrame:
    return repo.cdi_values(engine(), question_id, value_type, location=location, year=year)


@st.cache_data(ttl=TTL, show_spinner=False)
def hospitals(state: str | None) -> pd.DataFrame:
    return repo.hospitals(engine(), state)


@st.cache_data(ttl=TTL, show_spinner=False)
def hospital_measure_catalog() -> pd.DataFrame:
    return repo.hospital_measure_catalog(engine())


@st.cache_data(ttl=TTL, show_spinner=False)
def hospital_measures_for(facility_id: str) -> pd.DataFrame:
    return repo.hospital_measures_for(engine(), facility_id)


@st.cache_data(ttl=TTL, show_spinner=False)
def measure_distribution(measure_id: str, state: str | None) -> pd.DataFrame:
    return repo.measure_distribution(engine(), measure_id, state)


@st.cache_data(ttl=TTL, show_spinner=False)
def geo_variation(level: str, state: str | None = None, year: int | None = None) -> pd.DataFrame:
    return repo.geo_variation(engine(), level, state=state, year=year)


@st.cache_data(ttl=TTL, show_spinner=False)
def geo_variation_years() -> list[int]:
    return repo.geo_variation_years(engine())


@st.cache_data(ttl=TTL, show_spinner=False)
def trial_searches() -> pd.DataFrame:
    return repo.trial_searches(engine())


@st.cache_data(ttl=TTL, show_spinner=False)
def trial_bundle(search_key: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    return (
        repo.trial_studies(engine(), search_key),
        repo.trial_locations(engine(), search_key),
        repo.trial_conditions(engine(), search_key),
    )


@st.cache_data(ttl=TTL, show_spinner=False)
def _county_boundaries(state_fips: str) -> dict:
    from services.sources.census import load_or_fetch_county_geojson

    cfg = settings().census
    with ApiClient(settings().http) as client:
        return load_or_fetch_county_geojson(
            client,
            cfg["tigerweb_county_url"],
            settings().storage.reference_dir,
            state_fips,
            float(cfg.get("simplify_tolerance_degrees", 0.01)),
        )


def county_boundaries(state_fips: str) -> dict | None:
    """Census TIGERweb county polygons (disk + memory cached). None when unavailable.

    Failures are not cached, so a transient outage is retried on the next rerun.
    """
    try:
        return _county_boundaries(state_fips)
    except Exception:  # noqa: BLE001 — maps fall back to centroid points; the page says so
        return None


def has_data() -> bool:
    counts = table_counts().set_index("table")["rows"]
    return bool(counts.get("cdc_places_county", 0) or counts.get("cms_hospitals", 0) or counts.get("ct_studies", 0))
