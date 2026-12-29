"""Exploratory statistics for the Data Science Lab.

Design rules (adapted from the K-Dense statistical-analysis / EDA skills):
* report n, effect sizes and 95% CIs alongside p-values;
* correct for multiple comparisons (Holm by default, Benjamini-Hochberg optional);
* flag outliers, never delete them; never impute;
* fit scalers/models on the training split only and compare against a baseline;
* score models over many splits, because one split can land far from the typical score;
* everything is labelled exploratory and associational — no causal claims.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# SciPy and scikit-learn are imported where they are used: they take seconds to load, and only the Lab needs them.

MIN_ROWS_FOR_MODEL = 100
MIN_ROWS_PER_FEATURE = 10
MIN_PAIRS_FOR_CORRELATION = 10
# A forest takes about 20 times longer to fit than a ridge regression.
MODEL_SPLITS = {"ridge": 200, "random_forest": 20}


# ----------------------------------------------------------------- descriptives


def describe(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Robust + classical summaries, with IQR-rule outlier counts (flag only)."""
    from scipy import stats

    rows = []
    for col in columns:
        series = pd.to_numeric(frame[col], errors="coerce")
        values = series.dropna()
        n = int(values.size)
        if n == 0:
            rows.append({"variable": col, "n": 0, "missing": int(series.isna().sum())})
            continue
        q1, median, q3 = np.percentile(values, [25, 50, 75])
        iqr = q3 - q1
        mad = float(stats.median_abs_deviation(values, scale="normal")) if n > 1 else float("nan")
        outliers = int(((values < q1 - 1.5 * iqr) | (values > q3 + 1.5 * iqr)).sum())
        rows.append(
            {
                "variable": col,
                "n": n,
                "missing": int(series.isna().sum()),
                "missing_pct": round(100 * float(series.isna().mean()), 2),
                "mean": float(values.mean()),
                "sd": float(values.std(ddof=1)) if n > 1 else float("nan"),
                "median": float(median),
                "q1": float(q1),
                "q3": float(q3),
                "iqr": float(iqr),
                "mad_scaled": mad,
                "min": float(values.min()),
                "max": float(values.max()),
                "skew": float(stats.skew(values)) if n > 2 else float("nan"),
                "iqr_outliers": outliers,
            }
        )
    return pd.DataFrame(rows)


def outlier_flags(series: pd.Series, method: str = "iqr") -> pd.Series:
    """Boolean flags. 'iqr' = Tukey fences; 'robust_z' = |modified z| > 3.5 (Iglewicz-Hoaglin)."""
    values = pd.to_numeric(series, errors="coerce")
    if method == "iqr":
        q1, q3 = values.quantile([0.25, 0.75])
        iqr = q3 - q1
        return (values < q1 - 1.5 * iqr) | (values > q3 + 1.5 * iqr)
    if method == "robust_z":
        median = values.median()
        mad = (values - median).abs().median()
        if not mad:
            return pd.Series(False, index=series.index)
        return (0.6745 * (values - median) / mad).abs() > 3.5
    raise ValueError(f"Unknown outlier method: {method}")


def missing_summary(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    total = len(frame)
    out = pd.DataFrame(
        {
            "variable": columns,
            "missing": [int(frame[c].isna().sum()) for c in columns],
        }
    )
    out["missing_pct"] = (100 * out["missing"] / total).round(2) if total else np.nan
    out["complete_rows_if_used"] = [int(frame[[c]].dropna().shape[0]) for c in columns]
    return out.sort_values("missing_pct", ascending=False).reset_index(drop=True)


def missing_by_group(frame: pd.DataFrame, columns: list[str], group: str) -> pd.DataFrame:
    """Share of missing values per group (e.g. state) — missingness is a diagnostic, not proof of bias."""
    flags = frame[columns].isna()
    flags[group] = frame[group]
    return (flags.groupby(group).mean() * 100).round(1).reset_index()


# ----------------------------------------------------------------- correlation


def holm_adjust(pvalues: list[float]) -> list[float]:
    """Holm-Bonferroni step-down adjusted p-values (monotone, capped at 1)."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, idx in enumerate(order):
        value = min(1.0, (m - rank) * pvalues[idx])
        running = max(running, value)
        adjusted[idx] = running
    return adjusted


def bh_adjust(pvalues: list[float]) -> list[float]:
    """Benjamini-Hochberg false discovery rate adjusted p-values."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i], reverse=True)
    adjusted = [0.0] * m
    running = 1.0
    for position, idx in enumerate(order):
        rank = m - position
        running = min(running, pvalues[idx] * m / rank)
        adjusted[idx] = min(1.0, running)
    return adjusted


def fisher_ci(r: float, n: int, level: float = 0.95) -> tuple[float, float]:
    """Confidence interval for a correlation via Fisher's z transform."""
    from scipy import stats

    if n <= 3 or not np.isfinite(r) or abs(r) >= 1:
        return float("nan"), float("nan")
    z = math.atanh(r)
    se = 1 / math.sqrt(n - 3)
    crit = stats.norm.ppf(0.5 + level / 2)
    return math.tanh(z - crit * se), math.tanh(z + crit * se)


@dataclass(slots=True)
class CorrelationResult:
    matrix: pd.DataFrame
    pairs: pd.DataFrame
    method: str
    correction: str
    n_tests: int
    notes: list[str] = field(default_factory=list)


def correlations(
    frame: pd.DataFrame, columns: list[str], method: str = "spearman", correction: str = "holm"
) -> CorrelationResult:
    """Pairwise-complete correlations with CIs and multiplicity-adjusted p-values."""
    from scipy import stats

    if method not in {"pearson", "spearman"}:
        raise ValueError("method must be 'pearson' or 'spearman'")
    if correction not in {"holm", "bh"}:
        raise ValueError("correction must be 'holm' or 'bh'")
    cols = [c for c in columns if c in frame.columns]
    if len(cols) < 2:
        raise ValueError("Select at least two numeric variables")
    data = frame[cols].apply(pd.to_numeric, errors="coerce")
    matrix = data.corr(method=method, min_periods=MIN_PAIRS_FOR_CORRELATION)
    rows = []
    for i, a in enumerate(cols):
        for b in cols[i + 1 :]:
            pair = data[[a, b]].dropna()
            n = len(pair)
            if n < MIN_PAIRS_FOR_CORRELATION or pair[a].nunique() < 2 or pair[b].nunique() < 2:
                continue
            if method == "pearson":
                r, p = stats.pearsonr(pair[a], pair[b])
            else:
                r, p = stats.spearmanr(pair[a], pair[b])
            low, high = fisher_ci(float(r), n)
            rows.append(
                {"var_a": a, "var_b": b, "n": n, "r": float(r), "ci_low": low, "ci_high": high, "p_value": float(p)}
            )
    pairs = pd.DataFrame(rows)
    notes = [
        "A correlation across places does not show causation, and it may not hold for the people who live there.",
    ]
    if method == "spearman":
        notes.append("The Spearman ranges use the Fisher z approximation.")
    if not pairs.empty:
        adjust = holm_adjust if correction == "holm" else bh_adjust
        pairs["p_adjusted"] = adjust(pairs["p_value"].tolist())
        pairs["abs_r"] = pairs["r"].abs()
        pairs = pairs.sort_values("abs_r", ascending=False).drop(columns="abs_r").reset_index(drop=True)
    return CorrelationResult(
        matrix=matrix, pairs=pairs, method=method, correction=correction, n_tests=len(pairs), notes=notes
    )


# ---------------------------------------------------------------------- models


@dataclass(slots=True)
class ModelResult:
    model_type: str
    target: str
    features: list[str]
    n_train: int
    n_test: int
    n_splits: int
    lost_to_guessing: int  # splits where the training average did as well or better
    split: str
    metrics: pd.DataFrame  # medians over the splits; r2_low to r2_high holds the middle 95% of them
    importance: pd.DataFrame
    predictions: pd.DataFrame
    warnings: list[str] = field(default_factory=list)


class InsufficientDataError(ValueError):
    """Sample size too small to justify fitting a model."""


def check_model_data(frame: pd.DataFrame, target: str, features: list[str]) -> pd.DataFrame:
    if not features:
        raise ValueError("Select at least one predictor")
    if target in features:
        raise ValueError("The target cannot also be a predictor")
    data = frame[[target, *features]].apply(pd.to_numeric, errors="coerce").dropna()
    needed = max(MIN_ROWS_FOR_MODEL, MIN_ROWS_PER_FEATURE * len(features))
    if len(data) < needed:
        raise InsufficientDataError(
            f"Only {len(data)} complete rows; at least {needed} are required for {len(features)} predictor(s). "
            "Broaden the geography or use fewer predictors."
        )
    return data


def _metrics_row(label: str, y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float | str]:
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

    return {
        "split": label,
        "r2": float(r2_score(y_true, y_pred)),
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(math.sqrt(mean_squared_error(y_true, y_pred))),
    }


def _new_model(model_type: str, seed: int):
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.linear_model import RidgeCV
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    if model_type == "ridge":
        return make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-3, 3, 13)))
    # 50 trees score about the same as 300 on this data and keep the largest fit well inside the web proxy's 30 s limit.
    return RandomForestRegressor(n_estimators=50, max_features=1 / 3, min_samples_leaf=5, random_state=seed, n_jobs=-1)


def _score_splits(
    x: np.ndarray, y: np.ndarray, splits: list[tuple[np.ndarray, np.ndarray]], model_type: str, seed: int
) -> pd.DataFrame:
    """Train, test and baseline scores for a fresh model on every split."""
    rows = []
    for train_idx, test_idx in splits:
        model = _new_model(model_type, seed).fit(x[train_idx], y[train_idx])
        rows += [
            _metrics_row("train", y[train_idx], model.predict(x[train_idx])),
            _metrics_row("test", y[test_idx], model.predict(x[test_idx])),
            _metrics_row("test baseline (train mean)", y[test_idx], np.full(len(test_idx), y[train_idx].mean())),
        ]
    return pd.DataFrame(rows)


def fit_exploratory_model(
    frame: pd.DataFrame,
    target: str,
    features: list[str],
    *,
    model_type: str = "ridge",
    groups: pd.Series | None = None,
    test_size: float = 0.25,
    seed: int = 42,
) -> ModelResult:
    """Fit an exploratory regression over many held-out splits, compared with guessing the mean.

    When ``groups`` (e.g. state) is supplied, whole groups are held out so that
    spatially correlated neighbours do not leak between train and test. The
    importances and predictions come from the split that scored closest to the median.
    """
    from sklearn.inspection import permutation_importance
    from sklearn.model_selection import GroupShuffleSplit, ShuffleSplit

    if model_type not in MODEL_SPLITS:
        raise ValueError("model_type must be 'ridge' or 'random_forest'")
    if not 0.1 <= test_size <= 0.5:
        raise ValueError("test_size must be between 0.1 and 0.5")
    data = check_model_data(frame, target, features)
    x = data[features].to_numpy(dtype=float)
    y = data[target].to_numpy(dtype=float)
    warnings: list[str] = []
    n_splits = MODEL_SPLITS[model_type]

    if groups is not None and groups.loc[data.index].nunique() >= 5:
        used = groups.loc[data.index]
        splitter = GroupShuffleSplit(n_splits=n_splits, test_size=test_size, random_state=seed)
        splits = list(splitter.split(x, y, used))
        split = f"whole states held back ({used.iloc[splits[0][1]].nunique()} of {used.nunique()})"
    else:
        if groups is not None:
            warnings.append(
                "There were too few states to hold any back, so the split is random, which can overstate accuracy."
            )
        splits = list(ShuffleSplit(n_splits=n_splits, test_size=test_size, random_state=seed).split(x))
        split = "random rows"
        if groups is None:
            warnings.append(
                "Neighboring places can land on both sides of a random split, which can overstate accuracy."
            )

    scores = _score_splits(x, y, splits, model_type, seed)
    by_row = scores.groupby("split", sort=False)
    metrics = (
        by_row.median().assign(r2_low=by_row["r2"].quantile(0.025), r2_high=by_row["r2"].quantile(0.975)).reset_index()
    )
    test_scores = scores.loc[scores["split"] == "test", "r2"].to_numpy()
    train_idx, test_idx = splits[int(np.abs(test_scores - np.median(test_scores)).argmin())]
    model = _new_model(model_type, seed).fit(x[train_idx], y[train_idx])
    if model_type == "random_forest":
        model.set_params(n_jobs=1)  # many small predictions run faster without a thread pool
    perm = permutation_importance(model, x[test_idx], y[test_idx], n_repeats=10, random_state=seed, n_jobs=1)
    importance = pd.DataFrame(
        {"feature": features, "importance_mean": perm.importances_mean, "importance_sd": perm.importances_std}
    )
    if model_type == "ridge":
        importance["std_coefficient"] = model[-1].coef_
    importance = importance.sort_values("importance_mean", ascending=False).reset_index(drop=True)

    test_r2 = float(metrics.loc[1, "r2"])
    train_r2 = float(metrics.loc[0, "r2"])
    if train_r2 - test_r2 > 0.15:
        warnings.append(
            f"Typical R² falls from {train_r2:.3f} to {test_r2:.3f} on new data, so the model is probably overfitting."
        )
    # RMSE ranks the two the same way R² does, and still works when every held-out value is identical.
    rmse = {name: rows.to_numpy() for name, rows in by_row["rmse"]}
    lost = int((rmse["test"] >= rmse["test baseline (train mean)"]).sum())
    if lost >= n_splits / 2:
        warnings.append(
            "This model is no better than guessing the average, which did as well or better in "
            f"{lost} of {n_splits} splits."
        )
    elif lost:
        warnings.append(f"Guessing the average did as well as this model, or better, in {lost} of {n_splits} splits.")
    predictions = pd.DataFrame(
        {"actual": y[test_idx], "predicted": model.predict(x[test_idx]), "row": data.index[test_idx]}
    )
    return ModelResult(
        model_type=model_type,
        target=target,
        features=list(features),
        n_train=len(train_idx),
        n_test=len(test_idx),
        n_splits=n_splits,
        lost_to_guessing=lost,
        split=split,
        metrics=metrics,
        importance=importance,
        predictions=predictions,
        warnings=warnings,
    )


# --------------------------------------------------------------- data assembly

MEDICARE_LAB_COLUMNS = {
    "payment_per_capita": "Medicare FFS payment per capita ($)",
    "std_payment_per_capita": "Standardized Medicare payment per capita ($)",
    "ip_stays_per_1000": "Inpatient stays per 1,000 FFS beneficiaries",
    "er_visits_per_1000": "ER visits per 1,000 FFS beneficiaries",
    "readmission_rate": "Acute hospital readmission rate",
    "dual_pct": "Share of beneficiaries dual-eligible",
    "ma_participation_rate": "Medicare Advantage participation rate",
}


def join_medicare(
    places_wide: pd.DataFrame, geo_county: pd.DataFrame, year: int
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Attach county Medicare measures for the SAME calendar year by 5-digit FIPS.

    Returns the joined frame and linkage counts. Rows without a FIPS match keep
    NULL Medicare values (they are not dropped or imputed).
    """
    medicare = geo_county.loc[geo_county["year"] == year, ["county_fips", *MEDICARE_LAB_COLUMNS]].copy()
    medicare = medicare.rename(columns={c: f"medicare_{c}" for c in MEDICARE_LAB_COLUMNS})
    joined = places_wide.merge(medicare, on="county_fips", how="left", validate="one_to_one", indicator=True)
    matched = int((joined["_merge"] == "both").sum())
    joined = joined.drop(columns="_merge")
    return joined, {"places_counties": len(places_wide), "matched": matched, "year": year}
