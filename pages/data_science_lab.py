"""Dashboard 4 — Healthcare Data Science Lab (exploratory, associational)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import data_access as da
from app.ui.components import chart, empty_state, export_buttons, kpis, page_header, source_note
from app.ui.geo_state import current_geo
from app.ui.theme import current_palette, diverging_scale, sequential_scale
from services.analysis import (
    MEDICARE_LAB_COLUMNS,
    InsufficientDataError,
    correlations,
    describe,
    fit_exploratory_model,
    join_medicare,
    missing_by_group,
    missing_summary,
    outlier_flags,
)
from services.geography import state_name
from services.lab import shared_inputs_note

palette = current_palette()
geo = current_geo(da.settings().default_state)
is_us = geo == "US"
place = "United States" if is_us else state_name(geo)

page_header(
    "Dashboard 4 · Analysis",
    "Healthcare Data Science Lab",
    "Exploratory statistics on compatible, identifier-linked measures. Results describe associations between "
    "geographic units or facilities — they are not causal and not clinically validated.",
)

FRAMES = {
    "places": "CDC PLACES — county measures (one release, one estimate type)",
    "places_medicare": "CDC PLACES + Medicare spending — counties linked by FIPS, same calendar year",
    "hospitals": "CMS hospitals — star rating, quality counts and inpatient utilization (linked by CCN)",
}
f1, f2 = st.columns([3, 2])
frame_kind = f1.selectbox("Analysis dataset", list(FRAMES), format_func=FRAMES.get, key="lab_frame")
value_type = f2.segmented_control(
    "PLACES estimate",
    ["AgeAdjPrv", "CrdPrv"],
    default="AgeAdjPrv",
    required=True,
    format_func={"AgeAdjPrv": "Age-adj.", "CrdPrv": "Crude"}.get,
    key="lab_vt",
    disabled=frame_kind == "hospitals",
)
st.caption(f"Scope: **{place}** (change the focus geography in the sidebar).")

measures = da.places_measures()
names = dict(zip(measures["measure_id"], measures["short_name"], strict=True)) if not measures.empty else {}
dataset_keys: list[str]
group_col: str | None = "state_abbr" if is_us else None
notes: list[str] = []

if frame_kind in {"places", "places_medicare"}:
    data = da.places_wide(value_type, None if is_us else geo)
    if data.empty:
        empty_state("PLACES data is not loaded.")
        st.stop()
    numeric = [c for c in data.columns if c in names]
    label_of = {c: names[c] for c in numeric}
    dataset_keys = ["cdc_places_county"]
    id_cols = ["county_fips", "county_name", "state_abbr"]
    if frame_kind == "places_medicare":
        brfss_year = int(measures["year"].mode().iloc[0])
        geo_years = da.geo_variation_years()
        if brfss_year not in geo_years:
            st.warning(f"Medicare Geographic Variation has no {brfss_year} county data loaded; cannot align years.")
            st.stop()
        county_gv = da.geo_variation("County", state=None if is_us else geo, year=brfss_year)
        data, link = join_medicare(data, county_gv, brfss_year)
        # Keep only PLACES measures from the same BRFSS year as the Medicare data (biennial measures differ).
        year_of = dict(zip(measures["measure_id"], measures["year"], strict=True))
        misaligned = [c for c in numeric if year_of.get(c) != brfss_year]
        numeric = [c for c in numeric if c not in misaligned]
        if misaligned:
            notes.append(
                f"Excluded {len(misaligned)} PLACES measures whose BRFSS year differs from {brfss_year} "
                f"({', '.join(sorted(misaligned))})."
            )
        med_cols = [f"medicare_{c}" for c in MEDICARE_LAB_COLUMNS]
        numeric += med_cols
        label_of.update({f"medicare_{k}": v for k, v in MEDICARE_LAB_COLUMNS.items()})
        dataset_keys.append("cms_geo_variation")
        st.info(
            f"Linked {link['matched']:,} of {link['places_counties']:,} PLACES counties to Medicare county rows by 5-digit FIPS "
            f"for calendar year {brfss_year}. PLACES describes all adults (BRFSS survey, modeled); Medicare measures describe "
            "Original Medicare beneficiaries only — the populations differ.",
            icon=":material/link:",
        )
    default_vars = [
        v
        for v in [
            "DIABETES",
            "OBESITY",
            "LPA",
            "BPHIGH",
            "CSMOKING",
            "ACCESS2",
            "FOODINSECU",
            "medicare_std_payment_per_capita",
        ]
        if v in numeric
    ]
    notes.append(
        "PLACES county estimates are model-based and share inputs (BRFSS, ACS demographics); correlations among them are inflated relative to direct measurements."
    )
else:
    hosp = da.hospitals(None if is_us else geo).copy()
    if hosp.empty:
        empty_state("CMS hospital data is not loaded.")
        st.stop()
    hosp["medicare_payment_per_discharge"] = hosp["total_medicare_payment"] / hosp["total_discharges"]
    hosp["mort_worse_share"] = hosp["mort_worse"] / hosp["mort_measures"].replace(0, np.nan)
    hosp["readm_worse_share"] = hosp["readm_worse"] / hosp["readm_measures"].replace(0, np.nan)
    data = hosp
    label_of = {
        "overall_rating": "Overall star rating",
        "total_discharges": "Medicare inpatient discharges",
        "medicare_payment_per_discharge": "Medicare payment per discharge ($, derived)",
        "bene_avg_risk_score": "Average beneficiary risk score",
        "mort_worse_share": "Share of mortality measures worse than national",
        "readm_worse_share": "Share of readmission measures worse than national",
        "safety_better": "Safety measures better than national (count)",
    }
    numeric = list(label_of)
    id_cols = ["facility_id", "facility_name", "state"]
    group_col = "state" if is_us else None
    dataset_keys = ["cms_hospital_general", "cms_inpatient_provider"]
    default_vars = numeric
    notes.append(
        "Hospital-level associations reflect case mix, size and geography; they do not measure quality effects. "
        "Periods differ: star ratings and measure counts use multi-year Care Compare windows, while inpatient "
        "utilization is a single calendar year."
    )

selected = st.multiselect(
    "Variables", numeric, default=default_vars, format_func=lambda c: label_of.get(c, c), key=f"lab_vars_{frame_kind}"
)
if len(selected) < 1:
    st.stop()

tab_eda, tab_missing, tab_corr, tab_model = st.tabs(["Explore", "Missing values", "Correlation", "Exploratory model"])

with tab_eda:
    stats = describe(data, selected)
    stats.insert(1, "label", stats["variable"].map(label_of))
    st.dataframe(stats.round(3), hide_index=True, width="stretch")
    st.caption(
        "IQR outliers use Tukey fences (1.5 × IQR). They are flagged for review, never removed. MAD is scaled to be comparable with SD under normality."
    )
    v1, v2 = st.columns(2)
    var = v1.selectbox("Distribution of", selected, format_func=lambda c: label_of.get(c, c), key="lab_dist")
    series = pd.to_numeric(data[var], errors="coerce")
    flags = outlier_flags(series, "iqr")
    with v1:
        fig = go.Figure()
        fig.add_trace(
            go.Histogram(x=series.dropna(), marker_color=palette.series[0], nbinsx=40, name=label_of.get(var, var))
        )
        fig.update_layout(xaxis_title=label_of.get(var, var), yaxis_title="Units", showlegend=False)
        chart(
            fig,
            key="lab_hist",
            title=f"Distribution (n = {series.notna().sum():,}; {int(flags.sum())} IQR outliers flagged)",
            height=340,
        )
    with v2:
        x_var = st.selectbox("Scatter: x", selected, index=0, format_func=lambda c: label_of.get(c, c), key="lab_x")
        y_var = st.selectbox(
            "Scatter: y",
            selected,
            index=min(1, len(selected) - 1),
            format_func=lambda c: label_of.get(c, c),
            key="lab_y",
        )
        pair = data[[*id_cols, x_var, y_var]].dropna() if x_var != y_var else pd.DataFrame()
        if len(pair) >= 10:
            res = correlations(pair, [x_var, y_var], method="spearman")
            row = res.pairs.iloc[0]
            slope, intercept = np.polyfit(pair[x_var].astype(float), pair[y_var].astype(float), 1)
            xs = np.linspace(pair[x_var].min(), pair[x_var].max(), 50)
            fig = go.Figure()
            fig.add_trace(
                go.Scatter(
                    x=pair[x_var],
                    y=pair[y_var],
                    mode="markers",
                    marker={"color": palette.series[0], "size": 7, "opacity": 0.7},
                    text=pair[id_cols[1]],
                    name="Units",
                    hovertemplate="<b>%{text}</b><br>x %{x:.2f}<br>y %{y:.2f}<extra></extra>",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=xs,
                    y=slope * xs + intercept,
                    mode="lines",
                    line={"color": palette.ink_secondary, "width": 2},
                    name="Least-squares line",
                    hoverinfo="skip",
                )
            )
            fig.update_layout(
                xaxis_title=label_of.get(x_var, x_var), yaxis_title=label_of.get(y_var, y_var), showlegend=False
            )
            chart(
                fig,
                key="lab_scatter",
                title=f"Spearman ρ = {row['r']:.2f} (95% CI {row['ci_low']:.2f} to {row['ci_high']:.2f}), n = {int(row['n'])}",
                height=340,
            )
        else:
            st.caption("Choose two different variables with at least 10 complete pairs.")
    if flags.any():
        with st.expander(f"{int(flags.sum())} flagged outliers for {label_of.get(var, var)} (kept in all analyses)"):
            st.dataframe(data.loc[flags, [*id_cols, var]], hide_index=True, width="stretch")

with tab_missing:
    miss = missing_summary(data, selected)
    miss.insert(1, "label", miss["variable"].map(label_of))
    fig = go.Figure(
        go.Bar(
            x=miss["missing_pct"],
            y=miss["label"],
            orientation="h",
            marker_color=palette.series[0],
            text=[f"{v:.1f}%" for v in miss["missing_pct"]],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.update_layout(
        xaxis={"title": "% missing", "range": [0, max(5, float(miss["missing_pct"].max()) * 1.2)]},
        yaxis={"title": None, "autorange": "reversed"},
    )
    chart(
        fig,
        key="lab_missing",
        title=f"Missing values ({len(data):,} units)",
        data=miss,
        height=max(260, 30 * len(miss)),
    )
    complete = int(data[selected].dropna().shape[0])
    st.caption(
        f"{complete:,} of {len(data):,} units are complete on all selected variables. Missing values are never imputed; analyses use pairwise or complete cases and report n."
    )
    if group_col and group_col in data.columns:
        by_group = missing_by_group(data, selected, group_col)
        matrix = by_group.set_index(group_col)[selected]
        if matrix.to_numpy().sum() > 0:
            fig = go.Figure(
                go.Heatmap(
                    z=matrix.to_numpy(),
                    x=[label_of.get(c, c) for c in selected],
                    y=matrix.index,
                    colorscale=sequential_scale(palette),
                    zmin=0,
                    zmax=100,
                    colorbar={"title": {"text": "% missing"}},
                    hovertemplate="%{y} · %{x}<br>%{z:.0f}% missing<extra></extra>",
                )
            )
            fig.update_layout(yaxis={"tickfont": {"size": 9}, "autorange": "reversed"}, xaxis={"tickangle": -30})
            chart(
                fig,
                key="lab_missing_state",
                title="Missingness by state — a diagnostic, not proof of bias",
                data=by_group,
                height=760,
            )
        else:
            st.caption("No missing values in any state for the selected variables.")

with tab_corr:
    c1, c2 = st.columns(2)
    method = c1.segmented_control(
        "Method", ["spearman", "pearson"], default="spearman", required=True, format_func=str.title, key="lab_method"
    )
    correction = c2.segmented_control(
        "Multiple-comparison correction",
        ["holm", "bh"],
        default="holm",
        required=True,
        format_func={"holm": "Holm (FWER)", "bh": "Benjamini-Hochberg (FDR)"}.get,
        key="lab_corr",
    )
    if len(selected) < 2:
        st.caption("Select at least two variables.")
    else:
        res = correlations(data, selected, method=method, correction=correction)
        mat = res.matrix.loc[selected, selected]
        labels = [label_of.get(c, c) for c in selected]
        annotate = len(selected) <= 12
        fig = go.Figure(
            go.Heatmap(
                z=mat.to_numpy(),
                x=labels,
                y=labels,
                zmin=-1,
                zmax=1,
                colorscale=diverging_scale(palette),
                colorbar={"title": {"text": "r"}},
                text=np.round(mat.to_numpy(), 2) if annotate else None,
                texttemplate="%{text}" if annotate else None,
                hovertemplate="%{y} × %{x}<br>r = %{z:.2f}<extra></extra>",
            )
        )
        fig.update_layout(
            xaxis={"tickangle": -35, "tickfont": {"size": 10}},
            yaxis={"autorange": "reversed", "tickfont": {"size": 10}},
        )
        chart(
            fig,
            key="lab_corr_heat",
            title=f"{method.title()} correlation matrix (pairwise complete)",
            height=max(420, 40 * len(selected) + 160),
        )
        pairs = res.pairs.copy()
        if not pairs.empty:
            pairs.insert(0, "a", pairs["var_a"].map(label_of))
            pairs.insert(1, "b", pairs["var_b"].map(label_of))
            pairs["significant_after_correction"] = pairs["p_adjusted"] < 0.05
            pairs = pairs.rename(columns={"ci_low": "ci_low_unadjusted", "ci_high": "ci_high_unadjusted"})
            st.dataframe(pairs.drop(columns=["var_a", "var_b"]).round(4), hide_index=True, width="stretch")
            st.caption(
                f"{res.n_tests} tests; p-values adjusted with {'Holm' if correction == 'holm' else 'Benjamini-Hochberg'}; "
                "95% CIs are per-pair (not multiplicity-adjusted). Counties and hospitals are spatially correlated, "
                "so p-values and CIs that assume independent units are anti-conservative (too small/narrow). "
                + " ".join(res.notes + notes)
            )
            export_buttons(
                pairs,
                base_name=f"correlations_{frame_kind}_{geo}",
                dataset_keys=dataset_keys,
                notes=[*res.notes, *notes],
                key="lab_corr_export",
            )

with tab_model:
    st.markdown(
        "Fit a simple regression to explore how well the other selected variables jointly predict one target. "
        "Performance is measured on many held-out splits and compared with a constant (mean) baseline."
    )
    if len(selected) < 2:
        st.caption("Select at least two variables (a target and one predictor).")
    else:
        m1, m2, m3 = st.columns(3)
        target = m1.selectbox("Target", selected, format_func=lambda c: label_of.get(c, c), key="lab_target")
        preds = m2.multiselect(
            "Predictors",
            [c for c in selected if c != target],
            default=[c for c in selected if c != target][:6],
            format_func=lambda c: label_of.get(c, c),
            key="lab_preds",
        )
        model_type = m3.segmented_control(
            "Model",
            ["ridge", "random_forest"],
            default="ridge",
            required=True,
            format_func={"ridge": "Ridge regression", "random_forest": "Random forest"}.get,
            key="lab_model",
        )
        m4, m5, m6 = st.columns(3)
        test_size = m4.slider("Test share", 0.1, 0.5, 0.25, 0.05, key="lab_test")
        seed = int(m5.number_input("Random seed", 0, 10_000, 42, key="lab_seed"))
        by_group = m6.toggle(
            "Hold out whole states",
            value=bool(group_col),
            disabled=not group_col,
            help="Prevents neighbouring counties/hospitals in the same state from appearing in both train and test sets.",
            key="lab_group",
        )
        if st.button("Fit exploratory model", type="primary", icon=":material/model_training:", key="lab_fit"):
            try:
                groups = data[group_col] if (by_group and group_col) else None
                result = fit_exploratory_model(
                    data, target, preds, model_type=model_type, groups=groups, test_size=test_size, seed=seed
                )
            except (InsufficientDataError, ValueError) as exc:
                st.warning(str(exc))
            else:
                st.session_state["lab_result"] = result
        result = st.session_state.get("lab_result")
        if result is not None and result.target == target:
            test = result.metrics.set_index("split")
            kpis(
                [
                    (
                        "Typical test R²",
                        f"{test.loc['test', 'r2']:.3f}",
                        f"Middle 95% of {result.n_splits} splits: "
                        f"{test.loc['test', 'r2_low']:.3f} to {test.loc['test', 'r2_high']:.3f}",
                    ),
                    (
                        "Typical test MAE",
                        f"{test.loc['test', 'mae']:.3f}",
                        f"Baseline MAE {test.loc['test baseline (train mean)', 'mae']:.3f}",
                    ),
                    ("Train / test units", f"{result.n_train:,} / {result.n_test:,}", f"Split: {result.split}"),
                    (
                        "Typical train R²",
                        f"{test.loc['train', 'r2']:.3f}",
                        "Large train–test gaps indicate overfitting",
                    ),
                ]
            )
            shared = shared_inputs_note(frame_kind, result.target, result.features)
            for w in [shared, *result.warnings] if shared else result.warnings:
                st.warning(w)
            r1, r2 = st.columns(2)
            with r1:
                imp = result.importance.sort_values("importance_mean")
                fig = go.Figure(
                    go.Bar(
                        x=imp["importance_mean"],
                        y=imp["feature"].map(lambda c: label_of.get(c, c)),
                        orientation="h",
                        marker_color=palette.series[0],
                        error_x={
                            "type": "data",
                            "array": imp["importance_sd"],
                            "color": palette.ink_secondary,
                            "thickness": 1.2,
                            "width": 3,
                        },
                    )
                )
                fig.update_layout(
                    xaxis_title="Permutation importance (drop in test R²)",
                    yaxis={"title": None, "tickfont": {"size": 10}},
                )
                chart(
                    fig,
                    key="lab_importance",
                    title="Which predictors the model relies on (one typical split)",
                    data=result.importance,
                    height=360,
                )
            with r2:
                pred = result.predictions
                lo, hi = (
                    float(min(pred["actual"].min(), pred["predicted"].min())),
                    float(max(pred["actual"].max(), pred["predicted"].max())),
                )
                fig = go.Figure()
                fig.add_trace(
                    go.Scatter(
                        x=[lo, hi],
                        y=[lo, hi],
                        mode="lines",
                        line={"color": palette.axis, "width": 1.5},
                        name="Perfect prediction",
                        hoverinfo="skip",
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=pred["actual"],
                        y=pred["predicted"],
                        mode="markers",
                        marker={"color": palette.series[0], "size": 7, "opacity": 0.75},
                        name="Test units",
                    )
                )
                fig.update_layout(
                    xaxis_title=f"Actual {label_of.get(target, target)}", yaxis_title="Predicted", showlegend=False
                )
                chart(
                    fig,
                    key="lab_pred",
                    title="Held-out predictions vs. actual (one typical split)",
                    data=pred,
                    height=360,
                )
            st.dataframe(result.metrics.round(4), hide_index=True, width="stretch")
        with st.expander("Assumptions and limitations", expanded=True):
            st.markdown(
                "- **Exploratory only.** Not a validated clinical or policy model; do not use for individual decisions.\n"
                "- **Ecological units.** Relationships hold (if at all) for counties/hospitals, not people (ecological fallacy).\n"
                "- **No causal interpretation.** Importance shows what the model uses, not what drives outcomes.\n"
                "- **Shared modeling inputs.** PLACES estimates come from one small-area model with common covariates, which "
                "inflates predictive accuracy between PLACES measures.\n"
                "- **Spatial dependence.** Neighbouring units are correlated; holding out whole states gives a more honest test.\n"
                "- Scalers and models are fit on the training split only; missing rows are dropped (never imputed) and counted."
            )

source_note(*dataset_keys, note=" ".join(notes))
