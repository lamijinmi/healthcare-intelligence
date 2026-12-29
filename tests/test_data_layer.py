"""Repository queries (input validation, SQL-injection resistance) and data-quality reports."""

from __future__ import annotations

import pandas as pd
import pytest
from sqlalchemy import text

from data import repository as repo
from data.db import TABLES, read_frame, replace_rows, table_count, upsert_rows
from services import quality


class TestRepository:
    def test_places_queries(self, loaded, engine):
        ga = repo.places_county(engine, "DIABETES", "AgeAdjPrv", "GA")
        assert len(ga) == 70 and (ga["state_abbr"] == "GA").all()
        assert len(repo.places_county(engine, "DIABETES", "AgeAdjPrv")) == 130
        wide = repo.places_wide(engine, "CrdPrv", "GA", ["DIABETES", "OBESITY"])
        assert {"DIABETES", "OBESITY"} <= set(wide.columns) and "LPA" not in wide.columns
        # exactly one row per county (regression: multi-index pivot built a Cartesian product)
        assert wide["county_fips"].is_unique and len(wide) == 70
        national = repo.places_wide(engine, "CrdPrv")
        assert national["county_fips"].is_unique and len(national) == 131  # 130 counties + 1 suppressed LPA-only county
        assert national.loc[national["county_fips"] == "13200", "DIABETES"].isna().all()  # missing stays NULL
        row = national.set_index("county_fips").loc["13001"]
        assert row["county_name"] == "Georgia County 1" and row["state_abbr"] == "GA"
        prof = repo.places_county_profile(engine, "13001", "CrdPrv")
        assert set(prof["measure_id"]) == {"DIABETES", "OBESITY", "LPA"}
        med = repo.places_medians(engine, "CrdPrv", "GA")
        assert set(med.columns) == {"measure_id", "median", "n_counties"}
        assert len(repo.places_national(engine, "AgeAdjPrv")) == 3
        assert not repo.places_measures(engine).empty

    @pytest.mark.parametrize(
        "call",
        [
            lambda e: repo.places_county(e, "DIABETES'; DROP TABLE cms_hospitals;--", "CrdPrv"),
            lambda e: repo.places_county(e, "DIABETES", "CrdPrv' OR '1'='1"),
            lambda e: repo.places_county(e, "DIABETES", "CrdPrv", "Georgia"),
            lambda e: repo.places_county_profile(e, "13001 OR 1=1", "CrdPrv"),
            lambda e: repo.hospital_measures_for(e, "110001' --"),
            lambda e: repo.geo_variation(e, "Planet"),
            lambda e: repo.geo_variation(e, "State", year=1800),
            lambda e: repo.cdi_values(e, "DIA01", "CRDPREV", year=3000),
            lambda e: repo.trial_studies(e, "not-a-key"),
            lambda e: repo.data_dictionary(e, "x; DROP"),
        ],
    )
    def test_rejects_malicious_or_invalid_input(self, loaded, engine, call):
        with pytest.raises(repo.QueryError):
            call(engine)
        assert table_count(engine, "cms_hospitals") == 4

    def test_cdi_and_cms_queries(self, loaded, engine):
        ga = repo.cdi_values(engine, "DIA01", "AGEADJPREV", location="GA")
        assert ga["year_start"].tolist() == [2019, 2020, 2021, 2022, 2023]
        assert len(repo.cdi_values(engine, "DIA01", "AGEADJPREV", location="US", year=2023)) == 1
        assert not repo.cdi_indicators(engine).empty
        hosp = repo.hospitals(engine, "GA")
        assert set(hosp["facility_id"]) == {"110001", "110002", "110003"}
        assert hosp.set_index("facility_id").loc["110001", "total_discharges"] == 4200  # CCN-linked utilization
        assert len(repo.hospital_measures_for(engine, "110001")) == 4
        assert len(repo.measure_distribution(engine, "MORT_30_HF", "GA")) == 3
        assert not repo.hospital_measure_catalog(engine).empty
        assert repo.geo_variation_years(engine) == [2022, 2023]
        assert len(repo.geo_variation(engine, "County", state="GA", year=2023)) == 40
        assert repo.ingestion_runs(engine, limit=10_000).shape[0] <= 5000

    def test_db_helpers_reject_unknown_columns(self, engine):
        with pytest.raises(ValueError):
            replace_rows(engine, TABLES["cms_hospitals"], pd.DataFrame({"nope": [1]}))
        with pytest.raises(ValueError):
            upsert_rows(engine, TABLES["cms_hospitals"], pd.DataFrame({"nope": [1]}), ["nope"])
        assert upsert_rows(engine, TABLES["cms_hospitals"], pd.DataFrame(), ["facility_id"]) == 0
        with pytest.raises(ValueError):
            table_count(engine, "sqlite_master")

    def test_loading_a_table_updates_the_query_planner(self, engine):
        # Without these statistics SQLite reads all of cdc_places_county to find one county.
        replace_rows(engine, TABLES["cdc_places_measures"], pd.DataFrame([{"measure_id": "DIABETES"}]))
        assert not read_frame(engine, "SELECT 1 FROM sqlite_stat1 WHERE tbl = 'cdc_places_measures'").empty


class TestQuality:
    def test_missingness_and_counts(self, loaded, engine):
        miss = quality.missingness(engine, "cms_hospital_measures")
        score = miss.set_index("column").loc["score"]
        assert score["missing"] == 3 and score["missing_pct"] == 18.75
        assert not quality.all_missingness(engine).empty
        assert quality.table_counts(engine)["rows"].sum() > 0
        with pytest.raises(ValueError):
            quality.missingness(engine, "users")

    def test_places_coverage(self, loaded, engine):
        gaps = quality.places_state_gaps(engine).set_index("state_abbr")
        assert gaps.loc["GA", "status"] == "complete"
        assert gaps.loc["TX", "status"] == "absent from release"
        assert quality.ci_violations(engine) == 0

    def test_freshness_and_linkage(self, loaded, engine):
        fresh = quality.freshness(engine).set_index("dataset_key")
        assert fresh.loc["cdc_places_county", "days_since_refresh"] >= 0
        links = {link.left: link for link in quality.identifier_linkage(engine)}
        inpatient = links["cms_inpatient_provider.ccn"]
        assert inpatient.left_keys == 4 and inpatient.matched == 4 and inpatient.match_rate == 1.0
        places = links["cdc_places_county.county_fips"]
        assert places.matched == 40 and places.left_keys == 130  # only 40 fixture counties have Medicare rows
        assert len(quality.unmatched_places_counties(engine, 500)) == 90


class TestEmergencyDepartments:
    def test_measures_are_not_searched_again_for_every_hospital(self, engine, loaded, monkeypatch):
        # A correlated lookup took 41 seconds for the whole country, past the web app's 30-second limit.
        monkeypatch.setattr(
            repo, "read_frame", lambda e, sql, params=None: read_frame(e, f"EXPLAIN QUERY PLAN {sql}", params)
        )
        plan = " ".join(repo.hospitals(engine)["detail"])
        assert "CORRELATED" not in plan

    """CMS lists some hospitals without emergency services that also report emergency wait times to CMS."""

    def test_reported_wait_times_count_as_evidence(self, loaded, engine):
        hosp = repo.hospitals(engine, "GA").set_index("facility_id")
        assert hosp.loc["110003", "emergency_services"] == "No"
        assert hosp["has_emergency_dept"].to_dict() == {"110001": 1, "110002": 1, "110003": 1}

    def test_without_listing_or_wait_times_there_is_no_department(self, loaded, engine):
        with engine.begin() as conn:
            conn.execute(text("UPDATE cms_hospital_measures SET score = NULL WHERE measure_id = 'OP_18b'"))
        hosp = repo.hospitals(engine, "GA").set_index("facility_id")
        assert hosp["has_emergency_dept"].to_dict() == {"110001": 1, "110002": 1, "110003": 0}
