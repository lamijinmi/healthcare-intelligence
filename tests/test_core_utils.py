"""Unit tests: geography lookups, validation helpers, configuration loading."""

from __future__ import annotations

import pandas as pd
import pytest

from app.config import ConfigError, load_settings
from services import geography as geo
from services.validation import (
    SchemaError,
    ValidationReport,
    count_unparseable,
    drop_duplicate_keys,
    drop_invalid,
    flag_out_of_range,
    parse_partial_date,
    parse_us_date,
    require_columns,
    to_int,
    to_numeric,
)


class TestGeography:
    def test_state_lookups_round_trip(self):
        assert geo.state_fips("GA") == "13"
        assert geo.state_name("ga") == "Georgia"
        assert geo.abbr_from_fips("13") == "GA"
        assert geo.abbr_from_fips("13121") == "GA"
        assert geo.abbr_from_name("New York") == "NY"

    def test_unknown_codes(self):
        assert geo.get_state("ZZ") is None
        assert geo.abbr_from_name("Tbilisi") is None
        assert geo.abbr_from_fips(None) is None
        with pytest.raises(ValueError):
            geo.state_fips("XX")
        with pytest.raises(ValueError):
            geo.state_name("XX")

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("13121", "13121"),
            ("1001", "01001"),
            (1001, "01001"),
            ("1001.0", "01001"),
            ("59", None),
            ("13000", None),
            ("abc", None),
            ("123456", None),
            (None, None),
        ],
    )
    def test_normalize_county_fips(self, raw, expected):
        assert geo.normalize_county_fips(raw) == expected

    def test_county_matches_state(self):
        assert geo.county_matches_state("13121", "GA")
        assert not geo.county_matches_state("01003", "GA")
        assert not geo.county_matches_state(None, "GA")
        assert not geo.county_matches_state("13121", "ZZ")

    def test_fifty_states_plus_dc(self):
        assert len(geo.STATE_ABBRS_50_DC) == 51
        assert "PR" not in geo.STATE_ABBRS_50_DC
        assert geo.is_valid_state_fips("72") and not geo.is_valid_state_fips("03")


class TestValidation:
    def test_to_numeric_handles_publisher_tokens(self):
        s = pd.Series(["12.5", "Not Available", "", None, "1,234", "45%", "*", "abc", "0"])
        out = to_numeric(s)
        assert out.tolist()[:2] == [12.5, pytest.approx(float("nan"), nan_ok=True)]
        assert out.iloc[4] == 1234.0 and out.iloc[5] == 45.0 and out.iloc[8] == 0.0
        assert out.iloc[6] != out.iloc[6]  # NaN
        assert count_unparseable(s, out) == 1  # only "abc" was present but unparseable

    def test_to_int_rounds_to_nullable(self):
        assert to_int(pd.Series(["3", "", "4.6"])).tolist() == [3, pd.NA, 5]

    def test_dates(self):
        assert parse_us_date("04/01/2023") == "2023-04-01"
        assert parse_us_date("2023-04-01") == "2023-04-01"
        assert parse_us_date("13/45/2023") is None
        assert parse_us_date(None) is None
        assert parse_partial_date("2025-09") == ("2025-09", 2025)
        assert parse_partial_date("2025-09-18") == ("2025-09-18", 2025)
        assert parse_partial_date("2025") == ("2025", 2025)
        assert parse_partial_date("2025-13") == (None, None)
        assert parse_partial_date("1850-01") == (None, None)
        assert parse_partial_date("soon") == (None, None)

    def test_drop_duplicates_counts_and_flags_conflicts(self):
        report = ValidationReport("t")
        df = pd.DataFrame({"k": [1, 1, 2, 2], "v": [10, 10, 5, 6]})
        out = drop_duplicate_keys(df, ["k"], report)
        assert len(out) == 2 and report.duplicates_dropped == 2
        assert "1 had conflicting values" in report.issues[0]

    def test_drop_invalid_and_range(self):
        report = ValidationReport("t")
        df = pd.DataFrame({"v": [1.0, 150.0, None]})
        mask = flag_out_of_range(df["v"], 0, 100)
        assert mask.tolist() == [False, True, False]
        out = drop_invalid(df, mask, "too big", report)
        assert (
            len(out) == 2 and report.invalid_dropped == 1 and report.as_dict()["issues"] == ["1 rows dropped: too big"]
        )

    def test_require_columns(self):
        require_columns([{"a": 1, "b": 2}], {"a"}, "x")
        require_columns(pd.DataFrame({"a": [1]}), {"a"}, "x")
        require_columns([], {"a"}, "x")  # empty pages are handled by callers
        with pytest.raises(SchemaError, match="missing expected fields"):
            require_columns([{"a": 1}], {"a", "zz"}, "x")


class TestConfig:
    def test_env_overrides(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", "sqlite:///relative/test.sqlite")
        monkeypatch.setenv("HCI_STORAGE_ROOT", str(tmp_path))
        monkeypatch.setenv("HCI_ENABLE_MIMIC", "true")
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
        s = load_settings()
        assert s.storage.database_url.endswith("relative/test.sqlite") and s.storage.database_url.startswith(
            "sqlite:///"
        )
        assert s.storage.raw_dir == tmp_path / "raw"
        assert s.mimic_enabled is True
        assert s.anthropic_api_key == "test-key"
        assert "test-key" not in repr(s)  # secrets excluded from repr

    def test_invalid_settings(self, tmp_path):
        bad = tmp_path / "s.yaml"
        bad.write_text(
            "app: {default_state: GEORGIA}\nstorage: {database_url: x, raw_dir: r, clean_dir: c, reference_dir: f}\nhttp: {}\ncdc: {}\ncms: {}\nclinicaltrials: {}\ncensus: {}\n"
        )
        with pytest.raises(ConfigError, match="two-letter"):
            load_settings(bad)
        with pytest.raises(ConfigError, match="not found"):
            load_settings(tmp_path / "missing.yaml")
        missing = tmp_path / "m.yaml"
        missing.write_text("app: {default_state: GA}\n")
        with pytest.raises(ConfigError, match="storage"):
            load_settings(missing)
