"""HTTP API tests against the fixture database loaded through the mocked pipeline (no network)."""

from __future__ import annotations

import subprocess
import sys
from contextlib import nullcontext
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from api.deps import TtlCache
from api.main import create_app, main
from data.db import dispose_engines
from services.lab import shared_inputs_note

MEDICARE_PAID = "medicare_payment_per_capita"
MEDICARE_PAID_STD = "medicare_std_payment_per_capita"


@pytest.fixture
def api(loaded, settings):
    with TestClient(create_app(settings)) as client:
        yield client
    dispose_engines()


def ok(response) -> dict:
    assert response.status_code == 200, response.text
    body = response.json()
    assert "data" in body and "meta" in body
    return body


def error(response, status: int) -> dict:
    assert response.status_code == status, response.text
    body = response.json()
    assert body["data"] is None and body["error"]["message"]
    return body["error"]


class TestEnvelopeAndHeaders:
    def test_health_reports_table_counts(self, api):
        body = ok(api.get("/api/health"))
        assert body["data"]["status"] == "ok"
        assert body["data"]["tables"]["cms_hospitals"] > 0

    def test_security_headers_on_every_response(self, api):
        response = api.get("/api/health")
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cache-control"] == "no-store"

    def test_unknown_route_uses_error_envelope(self, api):
        assert error(api.get("/api/nope"), 404)["code"] == "http_error"

    def test_idle_connections_outlive_the_next_proxy(self, monkeypatch):
        """Next.js reuses idle connections for 5 s; if the API closes them first, page loads fail at random."""
        seen = {}
        monkeypatch.setattr("uvicorn.run", lambda _app, **kwargs: seen.update(kwargs))
        main()
        assert seen["timeout_keep_alive"] > 5

    def test_startup_does_not_load_the_lab_libraries(self):
        """scikit-learn and SciPy add seconds to startup, and only the Lab uses them."""
        code = "import sys, api.main; sys.exit(', '.join({'sklearn', 'scipy'} & set(sys.modules)) or None)"
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr


class TestProvenance:
    def test_sources_list_every_dataset_with_status_and_citation_fields(self, api):
        rows = ok(api.get("/api/sources"))["data"]
        by_key = {r["key"]: r for r in rows}
        assert by_key["cdc_places_county"]["status"] == "loaded"
        assert all(r["dataset_id"] and r["landing_page"].startswith("https://") for r in rows)

    def test_runs_never_expose_absolute_local_paths(self, api, settings):
        rows = ok(api.get("/api/runs", params={"limit": 50}))["data"]
        assert rows
        store = str(settings.storage.root) if hasattr(settings.storage, "root") else ""
        for row in rows:
            for col in ("raw_path", "clean_path"):
                value = row.get(col) or ""
                assert ":\\" not in value and not value.startswith("/"), value
                assert not store or store not in value

    def test_quality_report_sections(self, api):
        data = ok(api.get("/api/quality"))["data"]
        assert set(data) >= {"missingness", "places_coverage", "ci_violations", "linkage", "unmatched_counties"}
        assert isinstance(data["ci_violations"], int)


class TestPublicHealth:
    def test_county_values_are_filtered_by_state_and_cited(self, api):
        body = ok(
            api.get("/api/places/counties", params={"measure_id": "DIABETES", "value_type": "AgeAdjPrv", "geo": "GA"})
        )
        assert body["data"] and {r["state_abbr"] for r in body["data"]} == {"GA"}
        assert body["meta"]["sources"][0]["key"] == "cdc_places_county"

    @pytest.mark.parametrize(
        ("params", "status"),
        [
            ({"measure_id": "DIABETES';DROP TABLE x;--", "value_type": "AgeAdjPrv"}, 400),
            ({"measure_id": "DIABETES", "value_type": "Bogus"}, 422),
            ({"measure_id": "DIABETES", "value_type": "AgeAdjPrv", "geo": "ZZ"}, 400),
        ],
    )
    def test_invalid_inputs_are_rejected_before_the_database(self, api, params, status):
        error(api.get("/api/places/counties", params=params), status)


class TestHospitals:
    def test_hospital_list_excludes_invalid_ccns(self, api):
        ids = {h["facility_id"] for h in ok(api.get("/api/cms/hospitals", params={"geo": "GA"}))["data"]}
        assert "110001" in ids and "12345" not in ids

    def test_measures_carry_units_and_direction(self, api):
        rows = ok(api.get("/api/cms/hospitals/110001/measures"))["data"]
        assert rows and all("unit" in r and "direction" in r for r in rows)

    def test_malformed_ccn_is_rejected(self, api):
        error(api.get("/api/cms/hospitals/11%3B001/measures"), 400)

    def test_distribution_includes_semantics_and_national_reference(self, api):
        meta = ok(api.get("/api/cms/measures/MORT_30_HF/distribution", params={"geo": "GA"}))["meta"]
        assert "lower" in meta["semantics"]["direction"].lower()
        assert meta["national_scores"]


class TestTrials:
    def test_cached_search_results(self, api):
        searches = ok(api.get("/api/trials/searches"))["data"]
        assert searches
        data = ok(api.get(f"/api/trials/searches/{searches[0]['search_key']}"))["data"]
        assert data["studies"] and all(
            s["url"].startswith("https://clinicaltrials.gov/study/NCT") for s in data["studies"]
        )

    def test_unknown_and_malformed_search_keys(self, api):
        error(api.get("/api/trials/searches/0000000000000000"), 404)
        error(api.get("/api/trials/searches/not-a-key"), 400)

    @pytest.mark.parametrize(
        ("body", "status"),
        [
            ({"condition": "", "intervention": ""}, 400),
            ({"condition": "asthma", "state": "ZZ"}, 400),
            ({"condition": "asthma", "max_records": 50_000}, 422),
            ({"condition": "x" * 500}, 422),
        ],
    )
    def test_search_validation_happens_before_any_network_call(self, api, body, status):
        error(api.post("/api/trials/search", json=body), status)


class TestLab:
    def test_frame_and_explore(self, api):
        frame = ok(api.post("/api/lab/frame", json={"kind": "places", "state": "GA"}))["data"]
        keys = [v["key"] for v in frame["variables"]]
        assert "DIABETES" in keys
        explore = ok(
            api.post("/api/lab/explore", json={"kind": "places", "state": "GA", "variables": ["DIABETES", "OBESITY"]})
        )["data"]
        assert {d["variable"] for d in explore["describe"]} == {"DIABETES", "OBESITY"}

    def test_correlation_matrix_has_unit_diagonal(self, api):
        data = ok(
            api.post(
                "/api/lab/correlations", json={"kind": "places", "state": "GA", "variables": ["DIABETES", "OBESITY"]}
            )
        )["data"]
        assert data["matrix"][0][0] == pytest.approx(1.0) and data["matrix"][1][1] == pytest.approx(1.0)

    def test_model_reports_a_range_and_says_cdc_rates_share_inputs(self, api):
        body = {"kind": "places", "target": "DIABETES", "features": ["OBESITY"]}
        res = ok(api.post("/api/lab/model", json=body))
        test = next(m for m in res["data"]["metrics"] if m["split"] == "test")
        assert test["r2_low"] <= test["r2"] <= test["r2_high"]
        assert res["data"]["n_splits"] == 200 and 0 <= res["data"]["lost_to_guessing"] <= 200
        assert "same survey" in res["data"]["shared_inputs"]

    @pytest.mark.parametrize(
        ("kind", "target", "features", "expected"),
        [
            ("places", "DIABETES", ["OBESITY"], "same survey"),
            ("places_medicare", "DIABETES", ["OBESITY", "medicare_er_visits_per_1000"], "same survey"),
            ("places_medicare", "medicare_er_visits_per_1000", ["DIABETES"], None),
            ("places_medicare", "DIABETES", ["medicare_er_visits_per_1000"], None),
            ("places_medicare", MEDICARE_PAID, ["OBESITY", MEDICARE_PAID_STD], "same spending"),
            ("places_medicare", MEDICARE_PAID_STD, [MEDICARE_PAID], "same spending"),
            ("places_medicare", MEDICARE_PAID, ["medicare_er_visits_per_1000"], None),
            ("places_medicare", "DIABETES", [MEDICARE_PAID, MEDICARE_PAID_STD], None),
            ("hospitals", "overall_rating", ["total_discharges", "readm_worse_share"], "star rating"),
            ("hospitals", "readm_worse_share", ["overall_rating"], "star rating"),
            ("hospitals", "overall_rating", ["total_discharges"], None),
        ],
    )
    def test_shared_inputs_are_only_flagged_when_they_apply(self, kind, target, features, expected):
        note = shared_inputs_note(kind, target, features)
        assert (expected in note) if expected else note is None

    def test_variables_are_allowlisted(self, api):
        error(api.post("/api/lab/explore", json={"kind": "places", "state": "GA", "variables": ["__class__"]}), 400)
        error(api.post("/api/lab/frame", json={"kind": "sql", "state": "GA"}), 422)


class TestExportsAndAssistant:
    def test_csv_export_neutralizes_formulas_and_downloads(self, api):
        response = api.post(
            "/api/export/csv",
            json={
                "filename": "test_export",
                "columns": [{"key": "name", "label": "Name"}],
                "rows": [{"name": '=HYPERLINK("x")'}],
                "dataset_keys": ["cms_hospital_general"],
            },
        )
        assert response.status_code == 200
        assert "attachment" in response.headers["content-disposition"]
        assert "'=HYPERLINK" in response.text

    def test_export_filename_and_dataset_keys_are_validated(self, api):
        base = {"columns": [{"key": "a", "label": "A"}], "rows": [{"a": 1}]}
        error(api.post("/api/export/csv", json={**base, "filename": "../../etc/passwd"}), 422)
        error(api.post("/api/export/csv", json={**base, "filename": "ok", "dataset_keys": ["not_a_dataset"]}), 400)

    def test_a_tiny_request_cannot_ask_for_a_huge_file(self, api):
        """Empty rows cost the sender 3 bytes each but the server a cell per column."""
        body = {"columns": [{"key": f"c{i}", "label": f"c{i}"} for i in range(200)], "rows": [{}] * 751}
        assert "150,000 cells" in error(api.post("/api/export/xlsx", json=body), 400)["message"]

    def test_assistant_without_key_reports_unavailable(self, api):
        assert ok(api.get("/api/assistant/status"))["data"]["narrative_enabled"] is False
        error(api.post("/api/assistant/ask", json={"question": "How many hospitals are in Georgia?"}), 503)

    def test_refresh_rejects_unknown_groups(self, api):
        error(api.post("/api/refresh", json={"groups": ["everything"]}), 422)
        error(api.get("/api/refresh/unknown"), 404)


class TestAccuracy:
    def test_overview_diabetes_is_the_actual_share_not_the_age_adjusted_rate(self, api):
        """The screen says "x% of adults", which only the crude rate supports."""
        diabetes = ok(api.get("/api/overview", params={"geo": "GA"}))["data"]["diabetes"]
        assert (diabetes["value"], diabetes["us"]) == (12.1, 11.1)  # the age-adjusted fixtures are 11.8 and 10.8

    def test_updates_reports_newer_versions_and_what_was_not_checked(self, api, loaded, mock_api, monkeypatch):
        monkeypatch.setattr("api.routes_data.ApiClient", lambda _config: nullcontext(loaded.client))
        mock_api.modified["xubh-q36u"] = "2026-10-26"
        mock_api.failures["/api/views/hksd-2xuw"] = 404
        assert ok(api.get("/api/sources/updates"))["data"] == {
            "newer": ["cms_hospital_general"],
            "unchecked": ["cdc_cdi_state"],
        }

    def test_emergency_wait_times_have_a_unit(self, api):
        rows = ok(api.get("/api/cms/hospitals/110003/measures"))["data"]
        wait = next(r for r in rows if r["measure_id"] == "OP_18b")
        assert wait["unit"] == "minutes" and wait["score"] == 96


FOREST = {
    "kind": "places",
    "state": "",
    "target": "DIABETES",
    "features": ["OBESITY"],
    "model_type": "random_forest",
}


class TestManyVisitors:
    @pytest.mark.parametrize("path", ["/api/sources", "/api/places/counties?measure_id=DIABETES&value_type=CrdPrv"])
    def test_landing_page_answers_are_built_once(self, api, monkeypatch, path):
        first = ok(api.get(path))
        monkeypatch.setattr("api.routes_data.envelope", lambda *_, **__: pytest.fail("rebuilt"))
        assert ok(api.get(path)) == first

    def test_cache_drops_the_oldest_answer_when_full(self):
        cache = TtlCache(max_entries=2)
        for key in "abc":
            cache.get_or_set((key,), lambda key=key: key)
        assert cache.get_or_set(("c",), lambda: "rebuilt") == "c"
        assert cache.get_or_set(("a",), lambda: "rebuilt") == "rebuilt"

    def test_lab_says_it_is_busy_instead_of_piling_up_models(self, api, monkeypatch):
        slots = api.app.state.hci.lab_slots
        while slots.acquire(blocking=False):
            pass
        assert "busy" in error(api.post("/api/lab/model", json=FOREST), 503)["message"]
        slots.release()
        assert error(api.post("/api/lab/model", json={**FOREST, "features": ["NOPE"]}), 400)
        monkeypatch.setattr("services.analysis.fit_exploratory_model", lambda *_, **__: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            api.post("/api/lab/model", json=FOREST)
        assert slots.acquire(blocking=False), "a failed model must give its slot back"

    def test_oversized_uploads_are_refused(self, api):
        error(api.post("/api/export/csv", content=b" " * 10_000_001), 413)


class TestPublicCopy:
    @pytest.fixture
    def public(self, loaded, settings):
        with TestClient(create_app(replace(settings, read_only=True))) as client:
            yield client
        dispose_engines()

    @pytest.mark.parametrize(
        ("path", "body"),
        [
            ("/api/refresh", {"groups": ["cdc"]}),
            ("/api/trials/search", {"condition": "asthma"}),
            ("/api/assistant/tool", {"name": "search_clinical_trials", "params": {"condition": "asthma"}}),
            ("/api/assistant/ask", {"question": "How many hospitals are in Georgia?"}),
        ],
    )
    def test_strangers_cannot_download_write_or_spend(self, public, path, body):
        assert "read-only" in error(public.post(path, json=body), 403)["message"]

    def test_reading_the_lab_and_exports_still_work(self, public):
        assert ok(public.get("/api/sources"))["meta"]["read_only"] is True
        ok(public.post("/api/lab/explore", json={"kind": "places", "state": ""}))
        columns = [{"key": "a", "label": "A"}]
        assert public.post("/api/export/csv", json={"columns": columns, "rows": [{"a": 1}]}).status_code == 200

    def test_your_own_copy_is_not_read_only(self, api):
        assert ok(api.get("/api/sources"))["meta"]["read_only"] is False
