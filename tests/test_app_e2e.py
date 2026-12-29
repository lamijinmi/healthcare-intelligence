"""End-to-end UI tests: run the real Streamlit app (AppTest) against a mocked-data database.

No network: the database is filled by the mocked pipeline and county boundaries
are pre-seeded in the reference cache.
"""

from __future__ import annotations

import json

import pytest
from streamlit.testing.v1 import AppTest

from tests.conftest import ROOT
from tests.fixtures import county_geojson

PAGES = [
    "pages/home.py",
    "pages/public_health.py",
    "pages/hospitals_medicare.py",
    "pages/clinical_trials.py",
    "pages/data_science_lab.py",
    "pages/data_quality.py",
    "pages/assistant.py",
]


@pytest.fixture
def app(loaded, settings, clear_app_caches):
    ref = settings.storage.reference_dir
    ref.mkdir(parents=True, exist_ok=True)
    (ref / "counties_13.geojson").write_text(json.dumps(county_geojson("13")), encoding="utf-8")
    at = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    return at


def _texts(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption] + [m.label + str(m.value) for m in at.metric]
    return " ".join(str(p) for p in parts)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_without_errors(app, page):
    app.switch_page(page)
    app.run()
    assert not app.exception, app.exception
    assert not app.error, [e.value for e in app.error]


def test_home_shows_real_loaded_values_and_sources(app):
    text = _texts(app)
    assert "At a glance" in " ".join(h.value for h in app.subheader)
    assert "Source:" in text and "swc5-untb" in text
    labels = {m.label: m.value for m in app.metric}
    assert labels["Star-rated hospitals"] == "2 of 3"  # GA fixture: two rated, one 'Not Available'


def test_national_scope_and_measure_switch(app):
    app.query_params["state"] = "US"  # shareable URL state (?state=US)
    app.switch_page("pages/public_health.py")
    app.run()
    assert not app.exception
    app.selectbox(key="ph_measure").set_value("OBESITY").run()
    assert not app.exception
    assert any(m.label == "Counties with estimates" and m.value == "130" for m in app.metric)


def test_guided_assistant_runs_validated_tool_without_api_key(app):
    app.switch_page("pages/assistant.py")
    app.run()
    assert any("AI narrative mode is off" in i.value for i in app.info)
    app.selectbox(key="ai_tool").set_value("county_measure_summary").run()
    app.button(key="ai_run").click().run()
    assert not app.exception
    assert app.json, "expected a JSON result from the validated tool"
    assert "Source:" in " ".join(m.value for m in app.markdown)


def test_lab_fits_model_with_state_holdout(app):
    app.query_params["state"] = "US"
    app.switch_page("pages/data_science_lab.py")
    app.run()
    app.multiselect(key="lab_vars_places").set_value(["DIABETES", "OBESITY", "LPA"]).run()
    app.button(key="lab_fit").click().run()
    assert not app.exception
    labels = {m.label for m in app.metric}
    assert {"Typical test R²", "Typical test MAE", "Train / test units"} <= labels
    assert any("same survey" in w.value for w in app.warning)


def test_trials_page_reuses_cached_search(app):
    app.switch_page("pages/clinical_trials.py")
    app.run()
    labels = {m.label: m.value for m in app.metric}
    assert labels["Matching studies (registry)"] == "5"
    assert labels["Studies analyzed"] == "5"


def test_first_launch_loads_data_through_the_ui(settings, engine, mock_api, monkeypatch, clear_app_caches):
    """Empty database -> empty state -> 'Load public datasets now' runs the (mocked) pipeline."""
    import httpx

    import app.data_access as da_module
    from services.http import ApiClient
    from tests.conftest import FAST_HTTP

    monkeypatch.setattr(
        da_module,
        "ApiClient",
        lambda _cfg: ApiClient(FAST_HTTP, transport=httpx.MockTransport(mock_api), sleep=lambda s: None),
    )
    at = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=300)
    at.run()
    assert any("No data has been loaded yet" in i.value for i in at.info)
    at.button[0].click().run()
    assert not at.exception, at.exception
    labels = {m.label: m.value for m in at.metric}
    assert labels.get("Star-rated hospitals") == "2 of 3"


def test_assistant_chat_with_api_key_uses_tools_and_cites(loaded, settings, monkeypatch, clear_app_caches):
    import anthropic

    from tests.test_assistant_mimic import FakeClient, response, text_block, tool_block

    fake = FakeClient(
        [
            response(
                "tool_use",
                [
                    tool_block(
                        "state_indicator_trend", {"question_id": "DIA01", "state": "GA", "value_type": "AGEADJPREV"}
                    )
                ],
            ),
            response(
                "end_turn", [text_block("Georgia's age-adjusted diabetes prevalence rose from 11.0% to 11.8% (CDI).")]
            ),
        ]
    )
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    monkeypatch.setattr(anthropic, "Anthropic", lambda **_kw: fake)
    at = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=120)
    at.run()
    at.switch_page("pages/assistant.py")
    at.run()
    assert not at.exception
    at.chat_input[0].set_value("How has diabetes changed in Georgia?").run()
    assert not at.exception, at.exception
    assistant_turns = [m for m in at.chat_message if m.name == "assistant"]
    assert assistant_turns and "11.8%" in assistant_turns[-1].markdown[0].value
    assert fake.requests and fake.requests[0]["fallbacks"] == "default"
    # privacy guard: nothing is sent when the question contains an identifier
    calls = len(fake.requests)
    at.chat_input[0].set_value("Patient SSN 123-45-6789 diabetes risk?").run()
    assert any("personal information" in w.value for w in at.warning)
    assert len(fake.requests) == calls


def test_data_quality_reports_sources_and_linkage(app):
    app.switch_page("pages/data_quality.py")
    app.run()
    text = _texts(app)
    assert "swc5-untb" in text and "xubh-q36u" in text
    assert "MIMIC-IV" in text and "disabled" in text
