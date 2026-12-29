"""Integration tests: full ingestion into SQLite with mocked API responses."""

from __future__ import annotations

import gzip
import json
from urllib.parse import unquote

import pandas as pd

from data import repository as repo
from data.db import read_frame, table_count
from services.sources.clinicaltrials import TrialSearch


def test_full_ingest_loads_every_table_with_provenance(loaded, engine, settings):
    counts = {
        t: table_count(engine, t)
        for t in (
            "cdc_places_county",
            "cdc_places_national",
            "cdc_places_measures",
            "cdc_cdi_state",
            "cms_hospitals",
            "cms_hospital_measures",
            "cms_geo_variation",
            "cms_inpatient_provider",
            "ct_studies",
            "ct_locations",
            "ct_conditions",
            "ct_searches",
        )
    }
    assert all(n > 0 for n in counts.values()), counts
    assert counts["cdc_places_national"] == 6
    assert counts["cms_hospital_measures"] == 16  # 4 datasets x 4 hospitals

    runs = repo.ingestion_runs(engine)
    assert (runs["status"] == "success").all()
    places_run = runs[runs["dataset_key"] == "cdc_places_county"].iloc[0]
    assert places_run["records_fetched"] > places_run["records_loaded"]  # national + invalid rows not in county table
    assert places_run["invalid_dropped"] == 2 and places_run["duplicates_dropped"] == 1
    assert "swc5-untb" in places_run["request_url"]
    assert json.loads(places_run["issues"])

    meta = repo.dataset_metadata(engine).set_index("dataset_key")
    assert meta.loc["cdc_places_county", "source_updated_at"].startswith("2025-12-04")
    assert meta.loc["cms_hospital_general", "dictionary_url"].endswith("HOSPITAL_Data_Dictionary.pdf")
    assert meta.loc["ctgov_studies", "source_updated_at"] == "2026-10-16T09:00:05"
    assert not repo.data_dictionary(engine, "cdc_places_county").empty


def test_raw_and_clean_snapshots_saved_separately(loaded, settings):
    raw_pages = list((settings.storage.raw_dir / "cdc" / "cdc_places_county").rglob("page_*.json.gz"))
    assert raw_pages
    with gzip.open(raw_pages[0], "rt", encoding="utf-8") as fh:
        payload = json.load(fh)
    assert payload["request_url"].startswith("https://data.cdc.gov/resource/swc5-untb.json")
    assert payload["record_count"] == len(payload["records"])
    clean = list((settings.storage.clean_dir / "cdc_places_county").glob("*.parquet"))
    assert len(clean) == 1
    assert "county_fips" in pd.read_parquet(clean[0]).columns


def test_failed_refresh_keeps_previous_snapshot(loaded, mock_api, engine):
    before = table_count(engine, "cdc_places_county")
    mock_api.failures["/resource/swc5-untb.json"] = 503
    result = loaded.run_dataset("cdc_places_county")
    assert result.status == "failed" and "503" in result.message
    assert table_count(engine, "cdc_places_county") == before  # nothing wiped, nothing fabricated
    failed = repo.ingestion_runs(engine).iloc[0]
    assert failed["status"] == "failed" and "Gave up" in failed["error_message"]


def test_metadata_outage_is_non_fatal(pipeline, mock_api, engine):
    mock_api.failures["/api/views/"] = 500
    result = pipeline.run_dataset("cdc_cdi_state")
    assert result.status == "success"
    assert table_count(engine, "cdc_cdi_state") > 0


def test_newer_versions_names_only_what_the_publisher_updated(loaded, mock_api):
    assert loaded.newer_versions() == {"newer": [], "unchecked": []}
    mock_api.modified["ynj2-r877"] = "2026-11-20"
    assert loaded.newer_versions() == {"newer": ["cms_complications_deaths"], "unchecked": []}
    assert loaded.run_dataset("cms_complications_deaths").status == "success"
    assert loaded.newer_versions()["newer"] == []


def test_newer_versions_says_what_it_could_not_check(loaded, mock_api):
    mock_api.failures["/api/views/hksd-2xuw"] = 404
    assert loaded.newer_versions() == {"newer": [], "unchecked": ["cdc_cdi_state"]}


def test_only_the_emergency_measure_is_downloaded_from_timely_care(loaded, mock_api):
    calls = [unquote(c) for c in mock_api.calls if "yv7e-xc69" in c and "/query/" in c]
    assert calls and all(
        "conditions[0][property]=measure_id" in c and "conditions[0][value]=OP_18b" in c for c in calls
    )


def test_schema_drift_fails_cleanly(pipeline, mock_api, engine):
    mock_api.datasets["hksd-2xuw"] = lambda: [{"unexpected": "shape"}]
    result = pipeline.run_dataset("cdc_cdi_state")
    assert result.status == "failed" and "SchemaError" in result.message


def test_refresh_is_idempotent(loaded, engine):
    before = table_count(engine, "cms_hospitals")
    assert loaded.run_dataset("cms_hospital_general").status == "success"
    assert table_count(engine, "cms_hospitals") == before


def test_trial_search_cache_and_force(loaded, mock_api, engine):
    search = TrialSearch.build(condition="diabetes", state="Georgia")
    cached = loaded.search_trials(search)
    assert cached.from_cache and cached.total_count == 5 and cached.fetched == 5
    calls = len(mock_api.calls)
    forced = loaded.search_trials(search, force=True)
    assert not forced.from_cache and len(mock_api.calls) > calls
    studies = repo.trial_studies(engine, forced.search_key)
    assert len(studies) == 5 and studies["nct_id"].is_unique
    hits = read_frame(
        engine, "SELECT COUNT(*) AS n FROM ct_search_hits WHERE search_key = :k", {"k": forced.search_key}
    )
    assert int(hits.at[0, "n"]) == 5


def test_trial_search_failure_is_reported(pipeline, mock_api):
    mock_api.failures["/api/v2/studies"] = 500
    outcome = pipeline.search_trials(TrialSearch.build(condition="asthma"))
    assert outcome.error and outcome.fetched == 0


def test_unknown_group_rejected(pipeline):
    import pytest

    with pytest.raises(ValueError):
        pipeline.run_groups(["nope"])
    with pytest.raises(ValueError):
        pipeline.run_dataset("nope")
