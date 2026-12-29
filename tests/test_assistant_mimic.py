"""AI assistant safety + tool loop (fake Claude client, no network) and the MIMIC adapter guardrails."""

from __future__ import annotations

import gzip
from dataclasses import replace
from types import SimpleNamespace

import pandas as pd
import pytest

from services.assistant import (
    FALLBACK_BETA,
    SCOPES,
    AnalysisToolkit,
    PrivacyGuardError,
    ResearchAssistant,
    check_question,
)
from services.sources import mimic


def text_block(text):
    return SimpleNamespace(type="text", text=text)


def tool_block(name, inputs, block_id="toolu_1"):
    return SimpleNamespace(type="tool_use", name=name, input=inputs, id=block_id)


def response(stop_reason, content, iterations=None):
    usage = SimpleNamespace(input_tokens=100, output_tokens=20, iterations=iterations or [])
    return SimpleNamespace(stop_reason=stop_reason, content=content, usage=usage, model="claude-opus-5-5")


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


@pytest.fixture
def toolkit(loaded, engine):
    return AnalysisToolkit(engine, loaded.specs, trial_search=loaded.search_trials)


class TestPrivacyGuard:
    @pytest.mark.parametrize(
        "question",
        [
            "Patient SSN 123-45-6789 has diabetes",
            "MRN: 00123456 readmitted?",
            "My DOB is 1/1/1980",
            "email me at a@b.com",
            "call (404) 555-0100",
        ],
    )
    def test_blocks_identifiers(self, question):
        with pytest.raises(PrivacyGuardError):
            check_question(question)

    def test_length_and_empty(self):
        with pytest.raises(ValueError):
            check_question("   ")
        with pytest.raises(ValueError):
            check_question("x" * 2001)
        assert check_question(" diabetes in GA? ") == "diabetes in GA?"


class TestToolkit:
    def test_tool_definitions_strict_and_scoped(self, toolkit):
        tools = toolkit.tool_definitions()
        assert len(tools) == 9 and all(
            t["strict"] and t["input_schema"]["additionalProperties"] is False for t in tools
        )
        assert [t["name"] for t in tools] == [t["name"] for t in toolkit.tool_definitions()]  # deterministic order
        assert {t["name"] for t in toolkit.tool_definitions("trials")} == {"clinical_trials_summary"}
        with pytest.raises(ValueError):
            toolkit.tool_definitions("everything")
        assert set(SCOPES) >= {"all", "places", "cdi", "hospitals", "medicare", "trials"}

    def test_each_tool_returns_data_with_provenance(self, toolkit):
        calls = {
            "list_available_measures": {},
            "county_measure_summary": {"measure_id": "DIABETES", "state": "GA", "value_type": "AgeAdjPrv"},
            "state_indicator_trend": {"question_id": "DIA01", "state": "GA", "value_type": "AGEADJPREV"},
            "compare_states": {"question_id": "DIA01", "year": 0, "value_type": "AGEADJPREV"},
            "hospital_quality_summary": {"state": "GA"},
            "hospital_measure_summary": {"measure_id": "MORT_30_HF", "state": "GA"},
            "medicare_spending_summary": {"state": "GA", "year": 0},
            "county_measure_correlation": {
                "measure_a": "LPA",
                "measure_b": "DIABETES",
                "state": "US",
                "value_type": "CrdPrv",
            },
            "clinical_trials_summary": {"condition": "diabetes", "state": "GA", "statuses": []},
        }
        for name, params in calls.items():
            out = toolkit.execute(name, params)
            assert out.get("provenance"), name
        summary = toolkit.execute("county_measure_summary", calls["county_measure_summary"])
        assert (
            summary["counties_with_estimates"] == 70 and summary["brfss_year"] == 2023 and len(summary["highest"]) == 5
        )
        compare = toolkit.execute("compare_states", calls["compare_states"])
        assert compare["year"] == 2023 and compare["states_reporting"] == 2
        corr = toolkit.execute("county_measure_correlation", calls["county_measure_correlation"])
        assert corr["n_counties"] == 130 and -1 <= corr["rho"] <= 1
        trials = toolkit.execute("clinical_trials_summary", calls["clinical_trials_summary"])
        assert trials["total_matching_studies"] == 5 and trials["registry_data_timestamp"] == "2026-10-16T09:00:05"

    def test_tools_validate_inputs(self, toolkit):
        with pytest.raises(ValueError):
            toolkit.execute(
                "county_measure_summary", {"measure_id": "DIABETES", "state": "Georgia", "value_type": "AgeAdjPrv"}
            )
        with pytest.raises(ValueError):
            toolkit.execute(
                "county_measure_summary", {"measure_id": "x'; drop table", "state": "GA", "value_type": "AgeAdjPrv"}
            )
        with pytest.raises(ValueError):
            toolkit.execute("run_sql", {"sql": "select 1"})
        with pytest.raises(ValueError):
            toolkit.execute("compare_states", "not a dict")  # type: ignore[arg-type]
        missing = toolkit.execute(
            "county_measure_correlation",
            {"measure_a": "NOPE", "measure_b": "DIABETES", "state": "GA", "value_type": "CrdPrv"},
        )
        assert "not found" in missing["result"]


class TestAssistantLoop:
    def test_tool_round_trip_cites_sources(self, toolkit):
        client = FakeClient(
            [
                response(
                    "tool_use",
                    [
                        text_block("Checking."),
                        tool_block(
                            "county_measure_summary",
                            {"measure_id": "DIABETES", "state": "GA", "value_type": "AgeAdjPrv"},
                        ),
                    ],
                ),
                response("end_turn", [text_block("Median county prevalence is 9.0%. Sources: PLACES.")]),
            ]
        )
        answer = ResearchAssistant(toolkit, client, model="claude-opus-5-5").ask("Diabetes in Georgia counties?")
        assert answer.text.startswith("Median county") and answer.stop_reason == "end_turn"
        assert [c.name for c in answer.tool_calls] == ["county_measure_summary"] and answer.tool_calls[0].ok
        assert answer.sources and answer.sources[0]["dataset_id"] == "swc5-untb"
        first, second = client.requests
        assert first["fallbacks"] == "default" and first["betas"] == [FALLBACK_BETA]
        assert first["output_config"] == {"effort": "medium"} and first["model"] == "claude-opus-5-5"
        assert "tool_choice" not in first  # forced tool choice is rejected on this model
        assert second["messages"][-1]["content"][0]["type"] == "tool_result"
        assert answer.input_tokens == 200 and answer.output_tokens == 40

    def test_out_of_scope_tool_is_refused(self, toolkit):
        client = FakeClient(
            [
                response("tool_use", [tool_block("hospital_quality_summary", {"state": "GA"})]),
                response("end_turn", [text_block("Cannot answer with trials data.")]),
            ]
        )
        answer = ResearchAssistant(toolkit, client, model="m").ask("Hospitals in GA?", scope="trials")
        assert not answer.tool_calls[0].ok and "outside the selected dataset scope" in answer.tool_calls[0].error
        result = client.requests[1]["messages"][-1]["content"][0]
        assert result["is_error"] is True
        assert client.requests[0]["messages"][0]["content"].startswith("[Dataset scope: ClinicalTrials.gov")

    def test_tool_errors_are_returned_not_raised(self, toolkit):
        client = FakeClient(
            [
                response(
                    "tool_use",
                    [
                        tool_block(
                            "county_measure_summary",
                            {"measure_id": "DIABETES", "state": "ZZ", "value_type": "AgeAdjPrv"},
                        )
                    ],
                ),
                response("end_turn", [text_block("I could not find that state.")]),
            ]
        )
        answer = ResearchAssistant(toolkit, client, model="m").ask("Diabetes in ZZ?")
        assert answer.tool_calls[0].ok is False and answer.text

    def test_refusal_and_fallback_flag(self, toolkit):
        client = FakeClient([response("refusal", [], iterations=[SimpleNamespace(type="fallback_message")])])
        answer = ResearchAssistant(toolkit, client, model="m").ask("Something odd")
        assert "declined" in answer.text and answer.fallback_used

    def test_round_limit(self, toolkit):
        client = FakeClient([response("tool_use", [tool_block("list_available_measures", {})])])
        answer = ResearchAssistant(toolkit, client, model="m", max_rounds=2).ask("Loop forever")
        assert "maximum number of analysis steps" in answer.text and len(client.requests) == 2

    def test_privacy_guard_runs_before_any_api_call(self, toolkit):
        client = FakeClient([response("end_turn", [text_block("x")])])
        with pytest.raises(PrivacyGuardError):
            ResearchAssistant(toolkit, client, model="m").ask("Patient 123-45-6789 risk?")
        assert client.requests == []


class TestMimic:
    def test_disabled_by_default(self, settings):
        status = mimic.mimic_status(settings)
        assert not status.enabled and not status.ready and "credentialed" in status.message
        with pytest.raises(mimic.MimicDisabledError):
            mimic.admissions_summary(settings)

    def test_enabled_without_files(self, settings, tmp_path):
        status = mimic.mimic_status(replace(settings, mimic_enabled=True, mimic_data_dir=None))
        assert status.enabled and not status.ready
        status = mimic.mimic_status(replace(settings, mimic_enabled=True, mimic_data_dir=tmp_path))
        assert "missing" in status.message

    def test_aggregate_only_with_small_cell_suppression(self, settings, tmp_path):
        hosp = tmp_path / "hosp"
        hosp.mkdir()
        adm = pd.DataFrame({"subject_id": list(range(30)), "admission_type": ["EW EMER."] * 25 + ["ELECTIVE"] * 5})
        pts = pd.DataFrame({"subject_id": list(range(30)), "anchor_year_group": ["2017 - 2019"] * 30})
        for name, frame in (("admissions", adm), ("patients", pts)):
            with gzip.open(hosp / f"{name}.csv.gz", "wt") as fh:
                frame.to_csv(fh, index=False)
        out = mimic.admissions_summary(replace(settings, mimic_enabled=True, mimic_data_dir=tmp_path)).set_index(
            "admission_type"
        )
        assert out.loc["EW EMER.", "count"] == 25
        assert pd.isna(out.loc["ELECTIVE", "count"])  # 5 < 11 suppressed
        assert set(out.columns) == {"anchor_year_group", "count"}  # no row-level fields
