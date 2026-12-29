"""API parsing and pagination tests for each source adapter (mocked responses)."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from services.http import ApiError
from services.sources import cdc, census, clinicaltrials, cms
from services.sources.clinicaltrials import TrialSearch
from services.validation import SchemaError
from tests import fixtures as fx

# ------------------------------------------------------------------------- CDC


class TestCdc:
    def test_parse_places_splits_national_and_validates(self):
        df, national, report = cdc.parse_places(fx.places_records(), release="2025")
        assert set(national["measure_id"]) == {"DIABETES", "OBESITY", "LPA"} and len(national) == 6
        assert not (df["state_abbr"] == "US").any()
        assert df["county_fips"].str.len().eq(5).all()
        assert (df["county_fips"].str[:2].map({"13": "GA", "01": "AL"}) == df["state_abbr"]).all()
        assert report.invalid_dropped == 2  # FIPS/state mismatch + >100 %
        assert report.duplicates_dropped == 1
        assert df["value"].isna().sum() == 1  # suppressed value kept as NULL, not dropped
        assert any("national (United States)" in n for n in report.issues)
        row = df[
            (df["county_fips"] == "13001") & (df["measure_id"] == "DIABETES") & (df["value_type_id"] == "AgeAdjPrv")
        ].iloc[0]
        assert row["low_ci"] < row["value"] < row["high_ci"] and row["lat"] is not None

    def test_parse_places_empty_and_schema_drift(self):
        df, nat, report = cdc.parse_places([], "2025")
        assert df.empty and nat.empty and report.rows_in == 0
        with pytest.raises(SchemaError):
            cdc.parse_places([{"year": "2023"}], "2025")

    def test_parse_cdi_keeps_suppressed_drops_unknown(self):
        df, report = cdc.parse_cdi(fx.cdi_records())
        assert set(df["location_abbr"]) == {"GA", "AL", "US", "GU"}
        guam = df[df["location_abbr"] == "GU"].iloc[0]
        assert pd.isna(guam["value"]) and guam["footnote"] == "Data not available"
        assert any("suppressed" in n for n in report.issues)
        bad = fx.cdi_records()[:1]
        bad[0] = {**bad[0], "locationabbr": "ZZ"}
        df2, report2 = cdc.parse_cdi(bad)
        assert df2.empty and report2.invalid_dropped == 1

    def test_cdi_where_rejects_injection(self):
        where = cdc.cdi_where(["DIA01", "NPW14"])
        assert "questionid in('DIA01','NPW14')" in where
        with pytest.raises(ValueError):
            cdc.cdi_where(["DIA01') OR 1=1 --"])

    def test_dataset_id_validation(self):
        assert cdc.resource_url("data.cdc.gov", "swc5-untb") == "https://data.cdc.gov/resource/swc5-untb.json"
        with pytest.raises(ValueError):
            cdc.resource_url("data.cdc.gov", "../etc")

    def test_iter_pages_paginates_until_short_page(self, client, mock_api):
        pages = list(cdc.iter_pages(client, "data.cdc.gov", fx.PLACES_ID, select="year", page_size=400))
        total = sum(len(p) for _, p in pages)
        assert total == len(fx.places_records())
        assert len(pages) == -(-total // 400)
        assert all("%24order=%3Aid" in url for url, _ in pages)  # stable ordering for paging

    def test_fetch_metadata(self, client):
        meta = cdc.fetch_metadata(client, "data.cdc.gov", fx.PLACES_ID)
        assert meta.title.startswith("PLACES") and meta.license == "Public Domain"
        assert meta.source_updated_at.startswith("2025-12-04")
        assert [c.field for c in meta.columns] == ["year", "data_value"]  # computed regions filtered

    def test_dictionary(self):
        df, _ = cdc.parse_places_dictionary(fx.dictionary_records())
        assert set(df["measure_id"]) == set(fx.MEASURES)


# ------------------------------------------------------------------------- CMS


class TestCms:
    def test_parse_hospitals(self):
        df, report = cms.parse_hospitals(fx.hospital_records())
        assert len(df) == 4 and report.invalid_dropped == 1  # 5-char CCN rejected
        unrated = df[df["facility_id"] == "110003"].iloc[0]
        assert pd.isna(unrated["overall_rating"]) and unrated["rating_footnote"] == "16"
        assert df.loc[df["facility_id"] == "110001", "overall_rating"].iloc[0] == 4

    def test_parse_measures_keeps_not_available_as_null(self):
        df, report = cms.parse_hospital_measures(fx.measure_records(fx.COMP_ID), fx.COMP_ID)
        na = df[df["facility_id"] == "110003"].iloc[0]
        assert pd.isna(na["score"]) and na["score_text"] == "Not Available"
        assert df["start_date"].iloc[0] == "2021-07-01" and df["end_date"].iloc[0] == "2024-06-30"
        assert any("no reportable score" in n for n in report.issues)

    def test_parse_geo_variation(self):
        df, report = cms.parse_geo_variation(fx.gv_records())
        assert set(df["geo_level"]) == {"National", "State", "County"}
        assert "Territory" not in set(df["geo_desc"])
        county = df[df["geo_level"] == "County"].iloc[0]
        assert (
            county["state_abbr"] == "GA"
            and len(county["county_fips"]) == 5
            and county["county_name"].startswith("Georgia County")
        )
        assert df.loc[df["geo_level"] == "National", "geo_key"].eq("US").all()
        assert report.invalid_dropped == 4  # 2 years x (Territory + unknown county)
        assert df["readmission_rate"].between(0, 1).all()

    def test_parse_inpatient_and_year(self):
        df, _ = cms.parse_inpatient(fx.inpatient_records(), data_year=2024)
        assert df["ccn"].tolist()[0] == "110001" and (df["data_year"] == 2024).all()
        assert cms.data_year_from_file_name("mup_inp_ry26_p04_v10_dy24_prv.csv") == 2024
        assert cms.data_year_from_file_name("no year here.csv") is None
        assert cms.data_year_from_file_name(None) is None

    def test_pdc_pagination_and_limits(self, client):
        pages = list(cms.iter_pdc_pages(client, "https://data.cms.gov/provider-data/api/1", fx.HOSP_ID, page_size=2))
        assert [len(rows) for _, rows, _ in pages] == [2, 2, 1]
        assert pages[0][2] == 5  # count from first page
        with pytest.raises(ValueError):
            list(cms.iter_pdc_pages(client, "https://data.cms.gov/provider-data/api/1", fx.HOSP_ID, state="ZZ"))
        with pytest.raises(ValueError):
            list(cms.iter_pdc_pages(client, "https://x", "not-an-id!"))

    def test_data_api_pagination_and_meta(self, client):
        base = "https://data.cms.gov/data-api/v1"
        pages = list(
            cms.iter_data_api_pages(
                client, base, fx.GV_UUID, columns=["YEAR"], filters={"BENE_AGE_LVL": "All"}, page_size=25
            )
        )
        assert sum(len(p) for _, p in pages) == len(fx.gv_records())
        assert "filter%5BBENE_AGE_LVL%5D=All" in pages[0][0] and "column=YEAR" in pages[0][0]
        meta = cms.fetch_data_api_metadata(client, base, fx.INP_UUID, "Inpatient")
        assert meta.description.endswith("dy24_prv.csv") and meta.source_updated_at.startswith("2026-04")
        with pytest.raises(ValueError):
            list(cms.iter_data_api_pages(client, base, "bad-uuid"))


# ------------------------------------------------------------ ClinicalTrials.gov


class TestClinicalTrials:
    def test_search_validation(self):
        with pytest.raises(ValueError, match="condition or an intervention"):
            TrialSearch.build(condition="  ")
        with pytest.raises(ValueError, match="Unknown U.S. state"):
            TrialSearch.build(condition="diabetes", state="Atlantis")
        with pytest.raises(ValueError, match="Unsupported"):
            TrialSearch.build(condition="diabetes", statuses=["BOGUS"])
        with pytest.raises(ValueError, match="between"):
            TrialSearch.build(condition="diabetes", max_records=5000)

    def test_search_params_and_sanitizing(self):
        s = TrialSearch.build(
            condition="type 2 diabetes <script>", state="GA", statuses=["RECRUITING"], phases=["PHASE3", "PHASE2"]
        )
        p = s.to_params()
        assert p["query.cond"] == "type 2 diabetes script"
        assert (
            p["query.locn"] == 'SEARCH[Location](AREA[LocationState]"Georgia" AND AREA[LocationCountry]"United States")'
        )
        assert p["filter.overallStatus"] == "RECRUITING"
        assert p["filter.advanced"] == "AREA[Phase](PHASE2 OR PHASE3)"
        national = TrialSearch.build(condition="asthma").to_params()
        assert national["query.locn"] == 'AREA[LocationCountry]"United States"'
        assert (
            s.cache_key()
            == TrialSearch.build(
                condition="type 2 diabetes <script>",
                state="Georgia",
                statuses=["RECRUITING"],
                phases=["PHASE2", "PHASE3"],
            ).cache_key()
        )
        assert "Phase 2/Phase 3" in s.describe()

    def test_token_pagination_and_parse(self, client):
        search = TrialSearch.build(condition="diabetes", state="Georgia", max_records=100)
        pages = list(clinicaltrials.iter_study_pages(client, "https://clinicaltrials.gov/api/v2", search, 3))
        urls, batches, totals = zip(*pages, strict=True)
        assert len(pages) == 2 and totals[0] == 5 and "pageToken=tok2" in urls[1]
        raw = [s for batch in batches for s in batch]
        assert len(raw) == 6
        studies, locations, conditions, report = clinicaltrials.parse_studies(raw)
        assert len(studies) == 5 and report.invalid_dropped == 1  # BADID rejected
        s2 = studies.set_index("nct_id").loc["NCT00000002"]
        assert s2["phase_label"] == "Phase 2/Phase 3" and s2["start_year"] == 2024 and s2["url"].endswith("NCT00000002")
        assert studies.set_index("nct_id").loc["NCT00000005", "phase_label"] == "Not Applicable"
        assert studies.set_index("nct_id").loc["NCT00000003", "phase_label"] == "Not specified"
        assert set(locations["state_abbr"].dropna()) == {"GA"}  # Tbilisi (country Georgia) is not mapped to GA
        assert set(conditions["condition"]) == {"Type 2 Diabetes", "Obesity"}

    def test_max_records_caps_paging(self, client):
        search = TrialSearch.build(condition="diabetes", max_records=2)
        [(url, _, _)] = clinicaltrials.iter_study_pages(client, "https://clinicaltrials.gov/api/v2", search, 500)
        assert "pageSize=2" in url

    def test_version(self, client):
        v = clinicaltrials.fetch_version(client, "https://clinicaltrials.gov/api/v2")
        assert v == {"api_version": "2.0.5", "data_timestamp": "2026-10-16T09:00:05"}


# ---------------------------------------------------------------------- Census


class TestCensus:
    def test_feature_collection_filtered_to_state(self):
        fc = census.validate_feature_collection(fx.county_geojson("13"), "13")
        assert all(f["properties"]["GEOID"].startswith("13") for f in fc["features"])
        with pytest.raises(ApiError):
            census.validate_feature_collection({"type": "FeatureCollection", "features": []}, "13")
        with pytest.raises(ApiError):
            census.validate_feature_collection({"error": "x"}, "13")

    def test_fetch_and_cache(self, client, tmp_path, mock_api):
        url = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1/query"
        first = census.load_or_fetch_county_geojson(client, url, tmp_path, "13")
        calls = len(mock_api.calls)
        second = census.load_or_fetch_county_geojson(client, url, tmp_path, "13")
        assert first == second and len(mock_api.calls) == calls  # served from disk cache
        (tmp_path / "counties_13.geojson").write_text(json.dumps({"bad": True}))
        assert census.load_or_fetch_county_geojson(client, url, tmp_path, "13")["type"] == "FeatureCollection"
        with pytest.raises(ValueError):
            census.fetch_county_geojson(client, url, "99")
