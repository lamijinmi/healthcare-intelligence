"""Statistical calculations and export formats.

Model/correlation tests use small synthetic frames with known structure; they
verify the math, not any real-world finding.
"""

from __future__ import annotations

import io
import re

import numpy as np
import pandas as pd
import pytest
from openpyxl import load_workbook
from sklearn.metrics import r2_score

from services import analysis
from services.exports import BarChart, PdfReport, SourceCitation, build_pdf, latin1, to_csv_bytes, to_excel_bytes


def synthetic(n: int = 300, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    x1 = rng.normal(20, 4, n)
    x2 = rng.normal(30, 5, n)
    noise = rng.normal(0, 1, n)
    return pd.DataFrame(
        {
            "x1": x1,
            "x2": x2,
            "y": 2.0 * x1 + 0.5 * x2 + noise,
            "unrelated": rng.normal(0, 1, n),
            "group": np.repeat([f"S{i}" for i in range(10)], n // 10),
        }
    )


def record_scores(monkeypatch) -> list[pd.DataFrame]:
    """Keep each split's scores, which the result only reports as medians."""
    kept = []
    score_splits = analysis._score_splits
    monkeypatch.setattr(analysis, "_score_splits", lambda *a: kept.append(score_splits(*a)) or kept[-1])
    return kept


def guessing_warnings(result: analysis.ModelResult) -> list[str]:
    return [w for w in result.warnings if "uessing the average" in w]


class TestMultiplicity:
    def test_holm_matches_hand_calculation(self):
        assert analysis.holm_adjust([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])

    def test_bh_matches_hand_calculation(self):
        assert analysis.bh_adjust([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.04, 0.04])

    def test_adjusted_never_below_raw_and_capped(self):
        raw = [0.2, 0.5, 0.9, 0.001]
        for adjust in (analysis.holm_adjust, analysis.bh_adjust):
            adj = adjust(raw)
            assert all(a >= r - 1e-12 and a <= 1 for a, r in zip(adj, raw, strict=True))

    def test_fisher_ci(self):
        low, high = analysis.fisher_ci(0.5, 103)
        assert low == pytest.approx(0.3393, abs=1e-3) and high == pytest.approx(0.6322, abs=1e-3)
        assert np.isnan(analysis.fisher_ci(0.5, 3)[0])


class TestDescriptives:
    def test_describe_and_outliers(self):
        df = pd.DataFrame({"v": [1, 2, 3, 4, 5, 6, 7, 8, 9, 100, None]})
        out = analysis.describe(df, ["v"]).iloc[0]
        assert out["n"] == 10 and out["missing"] == 1 and out["iqr_outliers"] == 1 and out["median"] == 5.5
        assert analysis.outlier_flags(df["v"], "iqr").sum() == 1
        assert analysis.outlier_flags(df["v"], "robust_z").sum() == 1
        with pytest.raises(ValueError):
            analysis.outlier_flags(df["v"], "zscore")
        empty = analysis.describe(pd.DataFrame({"v": [None, None]}), ["v"]).iloc[0]
        assert empty["n"] == 0

    def test_missing_summaries(self):
        df = pd.DataFrame({"a": [1, None, 3, None], "b": [1, 2, 3, 4], "g": ["x", "x", "y", "y"]})
        ms = analysis.missing_summary(df, ["a", "b"]).set_index("variable")
        assert ms.loc["a", "missing_pct"] == 50.0 and ms.loc["b", "missing"] == 0
        by = analysis.missing_by_group(df, ["a"], "g").set_index("g")
        assert by.loc["x", "a"] == 50.0


class TestCorrelation:
    def test_detects_structure_and_reports_n(self):
        res = analysis.correlations(synthetic(), ["x1", "y", "unrelated"], method="pearson", correction="holm")
        top = res.pairs.iloc[0]
        assert {top["var_a"], top["var_b"]} == {"x1", "y"} and top["r"] > 0.9 and top["n"] == 300
        assert top["ci_low"] < top["r"] < top["ci_high"]
        unrelated = res.pairs[(res.pairs["var_a"] == "x1") & (res.pairs["var_b"] == "unrelated")].iloc[0]
        assert unrelated["p_adjusted"] >= unrelated["p_value"]
        assert res.n_tests == 3 and "causation" in res.notes[0]

    def test_pairwise_complete_and_guards(self):
        df = synthetic()
        df.loc[:49, "x2"] = np.nan
        res = analysis.correlations(df, ["x1", "x2"], method="spearman", correction="bh")
        assert res.pairs.iloc[0]["n"] == 250
        with pytest.raises(ValueError):
            analysis.correlations(df, ["x1"])
        with pytest.raises(ValueError):
            analysis.correlations(df, ["x1", "x2"], method="kendall")
        with pytest.raises(ValueError):
            analysis.correlations(df, ["x1", "x2"], correction="bonferroni")
        tiny = analysis.correlations(df.head(5), ["x1", "y"])
        assert tiny.pairs.empty  # fewer than 10 pairs -> not computed


class TestModels:
    def test_ridge_beats_baseline_on_holdout(self):
        df = synthetic()
        res = analysis.fit_exploratory_model(df, "y", ["x1", "x2", "unrelated"], model_type="ridge")
        test = res.metrics.set_index("split")
        assert test.loc["test", "r2"] > 0.9 > test.loc["test baseline (train mean)", "r2"]
        assert res.importance.iloc[0]["feature"] == "x1" and "std_coefficient" in res.importance
        assert res.n_train + res.n_test == 300 and res.split == "random rows"
        assert res.n_splits == 200

    def test_group_holdout_and_forest(self):
        df = synthetic()
        res = analysis.fit_exploratory_model(df, "y", ["x1", "x2"], model_type="random_forest", groups=df["group"])
        assert res.split.startswith("whole states held back")
        assert len(res.predictions) == res.n_test
        assert res.n_splits == 20

    def test_guards(self):
        df = synthetic(60)
        with pytest.raises(analysis.InsufficientDataError):
            analysis.fit_exploratory_model(df, "y", ["x1"])
        big = synthetic()
        with pytest.raises(ValueError):
            analysis.fit_exploratory_model(big, "y", ["y"])
        with pytest.raises(ValueError):
            analysis.fit_exploratory_model(big, "y", [])
        with pytest.raises(ValueError):
            analysis.fit_exploratory_model(big, "y", ["x1"], model_type="xgboost")
        with pytest.raises(ValueError):
            analysis.fit_exploratory_model(big, "y", ["x1"], test_size=0.9)

    def test_reports_the_typical_score_and_how_far_it_moves_between_splits(self):
        # Few rows and heavy noise: any single split can land well above or below the typical score.
        df = synthetic(110)
        df["noisy"] = df["x1"] + np.random.default_rng(3).normal(0, 5, len(df))
        res = analysis.fit_exploratory_model(df, "noisy", ["x1", "x2"])
        test = res.metrics.set_index("split").loc["test"]
        assert test["r2_low"] < test["r2"] < test["r2_high"]
        assert test["r2_high"] - test["r2_low"] > 0.2

        # The headline can't depend on which split the seed happens to pick first.
        other = analysis.fit_exploratory_model(df, "noisy", ["x1", "x2"], seed=7).metrics.set_index("split")
        assert test["r2"] == pytest.approx(other.loc["test", "r2"], abs=0.04)

        # The points that get plotted come from a split that scored about the typical amount.
        shown = r2_score(res.predictions["actual"], res.predictions["predicted"])
        assert shown == pytest.approx(test["r2"], abs=0.02)

    def test_counts_the_splits_where_guessing_does_as_well(self, monkeypatch):
        df = synthetic(110)
        df["faint"] = df["x1"] + np.random.default_rng(3).normal(0, 9, len(df))
        scores = record_scores(monkeypatch)
        res = analysis.fit_exploratory_model(df, "faint", ["x1"])
        r2 = scores[0].groupby("split")["r2"].apply(list)
        lost = sum(m <= b for m, b in zip(r2["test"], r2["test baseline (train mean)"], strict=True))
        assert 0 < lost < 100 and res.lost_to_guessing == lost
        assert guessing_warnings(res) == [
            f"Guessing the average did as well as this model, or better, in {lost} of 200 splits."
        ]

    def test_low_r2_is_not_a_loss_when_guessing_does_worse(self, monkeypatch):
        # Whole groups are held out, so guessing can miss by even more than a model with a negative R².
        rng = np.random.default_rng(1)
        group = np.repeat(np.arange(12), 20)
        level = rng.normal(0, 1, 12)[group]
        df = pd.DataFrame({"group": group, "x": level + rng.normal(0, 0.1, 240)})
        df["y"] = level + rng.normal(0, 0.3, 12)[group] + rng.normal(0, 0.1, 240)
        scores = record_scores(monkeypatch)
        res = analysis.fit_exploratory_model(df, "y", ["x"], groups=df["group"])
        r2 = scores[0].groupby("split")["r2"].apply(list)
        assert min(r2["test"]) < 0
        assert all(m > b for m, b in zip(r2["test"], r2["test baseline (train mean)"], strict=True))
        assert res.lost_to_guessing == 0 and guessing_warnings(res) == []

    def test_warns_when_model_is_useless(self):
        res = analysis.fit_exploratory_model(synthetic(seed=1), "unrelated", ["x1"])
        [warning] = guessing_warnings(res)
        assert warning.startswith("This model is no better than guessing the average")
        assert int(re.search(r"in (\d+) of 200 splits", warning)[1]) >= 100

    def test_overfitting_warning_quotes_the_scores_in_the_table(self):
        res = analysis.fit_exploratory_model(synthetic(), "unrelated", ["x1", "x2"], model_type="random_forest")
        train, test = res.metrics["r2"][:2]
        assert any(f"Typical R² falls from {train:.3f} to {test:.3f}" in w for w in res.warnings)

    def test_says_so_when_there_are_too_few_states_to_hold_back(self):
        df = synthetic()
        res = analysis.fit_exploratory_model(df, "y", ["x1"], groups=df["group"].where(df.index < 20, "A"))
        assert res.split == "random rows" and any("too few states" in w for w in res.warnings)

    def test_join_medicare_same_year_by_fips(self):
        wide = pd.DataFrame({"county_fips": ["13001", "13003", "13005"], "DIABETES": [10.0, 11.0, 12.0]})
        gv = pd.DataFrame(
            {
                "county_fips": ["13001", "13003", "13001"],
                "year": [2023, 2023, 2022],
                **{c: [1.0, 2.0, 3.0] for c in analysis.MEDICARE_LAB_COLUMNS},
            }
        )
        joined, link = analysis.join_medicare(wide, gv, 2023)
        assert link == {"places_counties": 3, "matched": 2, "year": 2023}
        assert joined.loc[joined["county_fips"] == "13005", "medicare_payment_per_capita"].isna().all()


class TestExports:
    SOURCES = [
        SourceCitation(
            "PLACES County Data", "swc5-untb", "https://data.cdc.gov/d/swc5-untb", "BRFSS 2023", "2026-10-16"
        )
    ]

    def test_csv_has_bom_and_values(self):
        data = to_csv_bytes(pd.DataFrame({"county": ["Fulton"], "value": [10.5]}))
        assert data.startswith(b"\xef\xbb\xbf") and b"Fulton,10.5" in data

    def test_excel_includes_sources_and_handles_missing(self):
        frame = pd.DataFrame({"county": ["Fulton", None], "value": [10.5, np.nan], "note": ["≥ 45–75 years", pd.NA]})
        wb = load_workbook(io.BytesIO(to_excel_bytes({"data/one": frame}, self.SOURCES, ["custom note"])))
        assert wb.sheetnames == ["dataone", "sources", "notes"]
        assert wb["sources"]["B2"].value == "swc5-untb"
        notes = [c.value for c in wb["notes"]["A"]]
        assert "custom note" in notes and any("not individual patients" in str(n) for n in notes)

    def test_pdf_renders_with_unicode_and_large_tables(self):
        table = pd.DataFrame(
            {"county": [f"County {i} — “quoted” ≥ 45–75" for i in range(80)], "value": np.arange(80) / 3}
        )
        pdf = build_pdf(
            PdfReport(
                title="Diabetes — Georgia",
                filters={"Measure": "Diagnosed diabetes ≥18 years"},
                kpis=[("Counties", "159"), ("Median", "13.4%")],
                chart=BarChart("Top counties", ["A", "B"], [18.9, 17.0], "%"),
                table=table,
                sources=self.SOURCES,
                notes=["Model-based estimates"],
            )
        )
        assert pdf.startswith(b"%PDF") and len(pdf) > 2000

    def test_latin1_mapping(self):
        assert latin1("45–75 ≥ “x” — café") == '45-75 >= "x" - café'
        assert latin1(None) == "" and latin1(float("nan")) == ""
        assert latin1("漢字") == ""
