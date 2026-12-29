"""Shared fixtures: isolated settings/DB per test and a mocked HTTP transport (no network)."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import HttpConfig, Settings, get_settings, load_settings  # noqa: E402
from data.db import dispose_engines, init_db, make_engine  # noqa: E402
from services.http import ApiClient  # noqa: E402
from services.pipeline import IngestionPipeline  # noqa: E402
from tests.fixtures import MockApi  # noqa: E402

FAST_HTTP = HttpConfig(
    timeout_seconds=5,
    max_retries=2,
    backoff_base_seconds=0.01,
    backoff_max_seconds=0.01,
    min_interval_seconds=0,
    user_agent="hci-tests",
)


@pytest.fixture
def mock_api() -> MockApi:
    return MockApi()


@pytest.fixture
def sleeps() -> list[float]:
    return []


@pytest.fixture
def client(mock_api: MockApi, sleeps: list[float]):
    api = ApiClient(FAST_HTTP, transport=httpx.MockTransport(mock_api), sleep=sleeps.append)
    yield api
    api.close()


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'test.sqlite').as_posix()}")
    monkeypatch.setenv("HCI_STORAGE_ROOT", str(tmp_path / "store"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("HCI_ENABLE_MIMIC", raising=False)
    monkeypatch.delenv("MIMIC_DATA_DIR", raising=False)
    base = load_settings()
    return replace(
        base,
        http=FAST_HTTP,
        cdc={**base.cdc, "page_size": 250},
        cms={
            **base.cms,
            "provider_data": {**base.cms["provider_data"], "page_size": 2},
            "data_api": {**base.cms["data_api"], "page_size": 25},
        },
        clinicaltrials={
            **base.clinicaltrials,
            "page_size": 3,
            "seed_searches": [{"condition": "diabetes", "state": "Georgia"}],
        },
    )


@pytest.fixture
def engine(settings: Settings):
    eng = make_engine(settings.storage.database_url)
    init_db(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def pipeline(settings: Settings, engine, client: ApiClient) -> IngestionPipeline:
    return IngestionPipeline(settings, engine, client)


@pytest.fixture
def loaded(pipeline: IngestionPipeline) -> IngestionPipeline:
    results = pipeline.run_groups(["cdc", "cms", "ctgov"])
    failed = [r for r in results if r.status != "success"]
    assert not failed, failed
    return pipeline


@pytest.fixture
def clear_app_caches():
    """Reset process-wide caches so Streamlit AppTest picks up the per-test database."""
    import streamlit as st

    get_settings.cache_clear()
    dispose_engines()
    st.cache_data.clear()
    st.cache_resource.clear()
    yield
    get_settings.cache_clear()
    dispose_engines()
    st.cache_data.clear()
    st.cache_resource.clear()
