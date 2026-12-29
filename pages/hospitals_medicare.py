"""Dashboard 2 — Hospitals & Medicare.

Hospital characteristics and quality (CMS Provider Data Catalog), inpatient
utilization (Medicare Inpatient by Provider, joined only on CCN) and spending
(Medicare Geographic Variation). Each panel names its own reporting period.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from app import data_access as da
from app.ui.components import (
    chart,
    empty_state,
    export_buttons,
    fmt_money,
    fmt_num,
    fmt_pct,
    kpis,
    page_header,
    source_note,
)
from app.ui.geo_state import current_geo
from app.ui.theme import comparison_colors, current_palette, sequential_scale
from services.exports import BarChart, PdfReport
from services.geography import state_fips, state_name
from services.registry import PDC_MEASURE_KEYS, hospital_measure_semantics

palette = current_palette()
geo = current_geo(da.settings().default_state)
is_us = geo == "US"
place = "United States" if is_us else state_name(geo)
state_filter = None if is_us else geo

page_header(
    "Dashboard 2 · CMS",
    "Hospitals & Medicare",
    "Medicare-registered hospitals, their Care Compare quality results, inpatient utilization and Original "
    "Medicare spending — each with its own reporting period.",
)

hosp_all = da.hospitals(state_filter)
if hosp_all.empty:
    empty_state("CMS hospital data is not loaded yet.", "Use **Refresh data** in the sidebar (CMS source).")
    st.stop()

tab_h, tab_q, tab_s, tab_u = st.tabs(["Hospitals", "Quality measures", "Medicare spending", "Inpatient utilization"])

# =============================================================== Hospitals
with tab_h:
    f1, f2, f3 = st.columns([2, 2, 2])
    types = sorted(hosp_all["hospital_type"].dropna().unique())
    owners = sorted(hosp_all["ownership"].dropna().unique())
    sel_types = f1.multiselect(
        "Hospital type", types, default=[t for t in types if t == "Acute Care Hospitals"], key="hm_types"
    )
    sel_owners = f2.multiselect("Ownership", owners, key="hm_owners", placeholder="All ownership types")
    query = f3.text_input("Search name or city", key="hm_search", max_chars=80, placeholder="e.g. Grady, Macon")
    hosp = hosp_all
    if sel_types:
        hosp = hosp[hosp["hospital_type"].isin(sel_types)]
    if sel_owners:
        hosp = hosp[hosp["ownership"].isin(sel_owners)]
    if query.strip():
        q = query.strip().lower()
        hosp = hosp[
            hosp["facility_name"].str.lower().str.contains(q, regex=False, na=False)
            | hosp["city"].str.lower().str.contains(q, regex=False, na=False)
        ]

    rated = hosp["overall_rating"].dropna()
    kpis(
        [
            ("Hospitals", f"{len(hosp):,}", f"of {len(hosp_all):,} Medicare-registered in {place}"),
            (
                "With a star rating",
                f"{len(rated):,}",
                "Hospitals without enough reported measures are unrated (see CMS footnotes)",
            ),
            (
                "Mean overall rating",
                f"{rated.mean():.2f} / 5" if len(rated) else "—",
                "Unweighted mean across rated hospitals",
            ),
            (
                "With an emergency department",
                f"{hosp['has_emergency_dept'].sum():,}",
                "Listed by CMS, or the hospital reports emergency wait times to CMS",
            ),
        ]
    )
    c1, c2 = st.columns(2)
    with c1:
        dist = hosp["overall_rating"].map(
            lambda v: f"{int(v)} star{'s' if int(v) > 1 else ''}" if pd.notna(v) else "Not rated"
        )
        order = ["1 star", "2 stars", "3 stars", "4 stars", "5 stars", "Not rated"]
        counts = dist.value_counts().reindex(order, fill_value=0).reset_index()
        counts.columns = ["rating", "hospitals"]
        colors = [palette.series[0]] * 5 + [palette.neutral_mark]
        fig = go.Figure(
            go.Bar(
                x=counts["rating"],
                y=counts["hospitals"],
                marker_color=colors,
                text=counts["hospitals"],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{x}: %{y} hospitals<extra></extra>",
            )
        )
        fig.update_layout(yaxis_title="Hospitals", xaxis_title=None, showlegend=False)
        chart(fig, key="hm_stars", title="Overall star rating distribution", data=counts, height=340)
    with c2:
        if is_us:
            by_state = (
                hosp_all.groupby("state")
                .agg(
                    hospitals=("facility_id", "count"),
                    mean_rating=("overall_rating", "mean"),
                    rated=("overall_rating", "count"),
                )
                .reset_index()
            )
            fig = px.choropleth(
                by_state,
                locations="state",
                locationmode="USA-states",
                scope="usa",
                color="mean_rating",
                color_continuous_scale=sequential_scale(palette),
                custom_data=["hospitals", "rated"],
            )
            fig.update_traces(
                marker_line_color=palette.surface,
                marker_line_width=0.8,
                hovertemplate="<b>%{location}</b><br>Mean rating %{z:.2f}<br>%{customdata[1]} rated of %{customdata[0]}<extra></extra>",
            )
            fig.update_layout(coloraxis_colorbar={"title": {"text": "Stars"}}, margin={"l": 0, "r": 0, "t": 48, "b": 0})
            chart(fig, key="hm_state_map", title="Mean overall star rating by state", data=by_state, height=340)
        else:
            own = (
                hosp.groupby("ownership")
                .agg(
                    mean_rating=("overall_rating", "mean"),
                    rated=("overall_rating", "count"),
                    hospitals=("facility_id", "count"),
                )
                .reset_index()
            )
            own = own[own["rated"] > 0].sort_values("mean_rating")
            fig = go.Figure(
                go.Bar(
                    x=own["mean_rating"],
                    y=own["ownership"],
                    orientation="h",
                    marker_color=palette.series[0],
                    text=[f"{m:.2f} (n={n})" for m, n in zip(own["mean_rating"], own["rated"], strict=True)],
                    textposition="outside",
                    cliponaxis=False,
                    hovertemplate="%{y}<br>Mean %{x:.2f}<extra></extra>",
                )
            )
            fig.update_layout(
                xaxis={"title": "Mean stars", "range": [0, 5.6]}, yaxis={"title": None, "tickfont": {"size": 10}}
            )
            chart(fig, key="hm_owner", title="Mean rating by ownership (rated hospitals only)", data=own, height=340)
    source_note(
        "cms_hospital_general",
        note="Star ratings summarize multi-year measure periods; small groups (low n) are unstable.",
    )

    table = hosp.assign(emergency=hosp["has_emergency_dept"].map({1: "Yes", 0: "None listed"}))[
        [
            "facility_id",
            "facility_name",
            "city",
            "county_name",
            "state",
            "hospital_type",
            "ownership",
            "emergency",
            "overall_rating",
            "total_discharges",
            "inpatient_year",
        ]
    ].rename(
        columns={
            "facility_id": "CCN",
            "facility_name": "Hospital",
            "city": "City",
            "county_name": "County (as reported)",
            "state": "State",
            "hospital_type": "Type",
            "ownership": "Ownership",
            "emergency": "Emergency department",
            "overall_rating": "Star rating",
            "total_discharges": "Medicare inpatient discharges",
            "inpatient_year": "Inpatient data year",
        }
    )
    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
        height=320,
        column_config={
            "Star rating": st.column_config.NumberColumn(format="%d ★"),
            "Medicare inpatient discharges": st.column_config.NumberColumn(format="localized"),
            "Inpatient data year": st.column_config.NumberColumn(format="%d"),
        },
    )
    export_buttons(
        table,
        base_name=f"hospitals_{geo}",
        dataset_keys=["cms_hospital_general", "cms_inpatient_provider"],
        notes=["Inpatient discharges are Original Medicare Part A only, linked by CMS Certification Number."],
        pdf=PdfReport(
            title=f"Hospitals — {place}",
            subtitle="CMS Hospital General Information (Care Compare)",
            filters={
                "Types": ", ".join(sel_types) or "All",
                "Ownership": ", ".join(sel_owners) or "All",
                "Search": query or "—",
            },
            kpis=[
                ("Hospitals", f"{len(hosp):,}"),
                ("Rated", f"{len(rated):,}"),
                ("Mean stars", f"{rated.mean():.2f}" if len(rated) else "—"),
            ],
            chart=BarChart(
                "Star rating distribution", counts["rating"].tolist(), counts["hospitals"].astype(float).tolist()
            ),
            table=table,
            table_title="Hospitals",
        ),
        key="hm_export",
    )

    st.markdown("##### Hospital profile")
    if hosp.empty:
        st.caption("No hospitals match the filters.")
    else:
        pick = st.selectbox(
            "Hospital",
            hosp["facility_id"].tolist(),
            format_func=dict(
                zip(hosp["facility_id"], hosp["facility_name"] + " — " + hosp["city"].fillna(""), strict=True)
            ).get,
            key="hm_pick",
        )
        h = hosp.set_index("facility_id").loc[pick]
        p1, p2 = st.columns([2, 3])
        with p1, st.container(border=True):
            st.markdown(f"**{h['facility_name']}**  \n{h['address']}, {h['city']}, {h['state']} {h['zip_code']}")
            st.markdown(
                f"CCN `{pick}` · {h['hospital_type']}  \n{h['ownership']}  \nEmergency department: {'Yes' if h['has_emergency_dept'] else 'None listed'}"
            )
            st.metric(
                "Overall star rating",
                f"{int(h['overall_rating'])} / 5" if pd.notna(h["overall_rating"]) else "Not rated",
                help=h["rating_footnote"] if isinstance(h["rating_footnote"], str) else None,
            )
            if pd.notna(h.get("total_discharges")):
                per = h["total_medicare_payment"] / h["total_discharges"] if h["total_discharges"] else None
                st.caption(
                    f"Original Medicare inpatient, {int(h['inpatient_year']) if pd.notna(h['inpatient_year']) else 'latest year'}: "
                    f"{fmt_num(h['total_discharges'])} discharges · {fmt_money(per)} Medicare payment per discharge (derived)."
                )
        with p2:
            measures = da.hospital_measures_for(pick)
            if measures.empty:
                st.caption("No quality measures reported for this hospital in the loaded datasets.")
            else:
                shown = pd.DataFrame(
                    {
                        "Measure": measures["measure_name"],
                        # CMS's own text ("Not Available", "Number of Cases Too Small") when there is no score
                        "Score": [
                            f"{s:g}" if pd.notna(s) else (t or "Not reported")
                            for s, t in zip(measures["score"], measures["score_text"], strict=True)
                        ],
                        "Unit": measures["measure_id"].map(lambda m: hospital_measure_semantics(m)["unit"]),
                        "Compared to national": measures["compared_to_national"],
                        "Cases (denominator)": measures["denominator"],
                        "Period": measures["start_date"].fillna("") + " → " + measures["end_date"].fillna(""),
                    }
                )
                st.dataframe(shown, hide_index=True, width="stretch", height=320)
                st.caption(
                    "For every measure shown, lower values mean fewer adverse events, shorter waits or lower spending."
                )
        source_note("cms_hospital_general", *PDC_MEASURE_KEYS)

# =============================================================== Quality measures
with tab_q:
    catalog = da.hospital_measure_catalog()
    if catalog.empty:
        empty_state("Hospital quality measures are not loaded.")
    else:
        specs = da.specs()
        ds_names = {specs[k].dataset_id: specs[k].title for k in PDC_MEASURE_KEYS}
        ds_keys = {specs[k].dataset_id: k for k in PDC_MEASURE_KEYS}
        catalog = catalog[catalog["hospitals_reporting"] > 0]
        q1, q2 = st.columns([2, 3])
        dataset = q1.selectbox("Dataset", list(ds_names), format_func=ds_names.get, key="hm_q_ds")
        options = catalog[catalog["dataset_id"] == dataset]
        default_m = options.index[options["measure_id"].isin(["MORT_30_HF", "READM_30_HF", "MSPB-1"])]
        measure = q2.selectbox(
            "Measure",
            options["measure_id"].tolist(),
            index=int(options.index.get_loc(default_m[0])) if len(default_m) else 0,
            format_func=dict(zip(options["measure_id"], options["measure_name"], strict=True)).get,
            key="hm_q_measure",
        )
        dist = da.measure_distribution(measure, state_filter)
        national = da.measure_distribution(measure, None)
        scored = dist.dropna(subset=["score"])
        info = options.set_index("measure_id").loc[measure]
        kpis(
            [
                ("Hospitals with a score", f"{len(scored):,}", f"of {len(dist):,} listed in {place}"),
                (
                    f"Median score — {place}",
                    fmt_num(scored["score"].median(), 2),
                    "Median of hospital scores (not a population rate)",
                ),
                ("Median score — all U.S. hospitals", fmt_num(national["score"].median(), 2), None),
                ("Reporting period", f"{info['start_date']} → {info['end_date']}", None),
            ]
        )
        c1, c2 = st.columns([3, 2])
        with c1:
            fig = go.Figure()
            fig.add_trace(
                go.Histogram(
                    x=national["score"].dropna(),
                    name="All U.S. hospitals",
                    marker_color=palette.neutral_mark,
                    opacity=0.55,
                    histnorm="percent",
                    nbinsx=40,
                )
            )
            if not is_us:
                fig.add_trace(
                    go.Histogram(
                        x=scored["score"],
                        name=place,
                        marker_color=palette.series[0],
                        opacity=0.85,
                        histnorm="percent",
                        nbinsx=40,
                    )
                )
            semantics = hospital_measure_semantics(measure)
            fig.update_layout(
                barmode="overlay",
                xaxis_title=f"Score — {semantics['unit']} (lower is better)",
                yaxis_title="% of hospitals",
            )
            chart(
                fig,
                key="hm_q_hist",
                title=str(info["measure_name"])[:90],
                data=scored[["facility_name", "score", "compared_to_national", "denominator"]],
                height=360,
            )
        with c2:
            comp = dist["compared_to_national"].fillna("Not reported").value_counts().reset_index()
            comp.columns = ["category", "hospitals"]
            cmap = comparison_colors(palette)
            fig = go.Figure(
                go.Bar(
                    x=comp["hospitals"],
                    y=comp["category"],
                    orientation="h",
                    marker_color=[cmap.get(c, palette.neutral_mark) for c in comp["category"]],
                    text=comp["hospitals"],
                    textposition="outside",
                    cliponaxis=False,
                )
            )
            fig.update_layout(
                xaxis_title="Hospitals", yaxis={"title": None, "tickfont": {"size": 10}, "autorange": "reversed"}
            )
            chart(fig, key="hm_q_comp", title="CMS comparison to national", data=comp, height=360)
        source_note(
            ds_keys[dataset],
            note="Lower is better for mortality, complication, readmission and spending ratios; 'compared to national' is CMS's statistical categorization.",
        )
        export_buttons(
            dist,
            base_name=f"measure_{measure}_{geo}",
            dataset_keys=[ds_keys[dataset]],
            notes=[f"Measure {measure}: {info['measure_name']}. Period {info['start_date']} to {info['end_date']}."],
            key="hm_q_export",
        )

# =============================================================== Medicare spending
with tab_s:
    years = da.geo_variation_years()
    if not years:
        empty_state("Medicare Geographic Variation data is not loaded.")
    else:
        s1, s2 = st.columns([1, 2])
        year = s1.selectbox("Year", sorted(years, reverse=True), key="hm_s_year")
        basis = s2.segmented_control(
            "Payment basis",
            ["std_payment_per_capita", "payment_per_capita"],
            default="std_payment_per_capita",
            required=True,
            format_func={
                "std_payment_per_capita": "Standardized (geographic prices removed)",
                "payment_per_capita": "Actual",
            }.get,
            key="hm_s_basis",
        )
        nat_all = da.geo_variation("National")
        nat = nat_all[nat_all["year"] == year]
        if is_us:
            states = da.geo_variation("State", year=year)
            states = states.dropna(subset=["state_abbr"])
            kpis(
                [
                    (
                        "Per-capita payment (U.S.)",
                        fmt_money(nat[basis].iloc[0]) if not nat.empty else "—",
                        "Per Original Medicare beneficiary",
                    ),
                    ("FFS beneficiaries", fmt_num(nat["benes_ffs"].iloc[0]) if not nat.empty else "—", None),
                    (
                        "Medicare Advantage share",
                        fmt_pct(100 * nat["ma_participation_rate"].iloc[0]) if not nat.empty else "—",
                        None,
                    ),
                    (
                        "Readmission rate",
                        fmt_pct(100 * nat["readmission_rate"].iloc[0]) if not nat.empty else "—",
                        "Acute hospital readmissions",
                    ),
                ]
            )
            fig = px.choropleth(
                states,
                locations="state_abbr",
                locationmode="USA-states",
                scope="usa",
                color=basis,
                color_continuous_scale=sequential_scale(palette),
            )
            fig.update_traces(
                marker_line_color=palette.surface,
                marker_line_width=0.8,
                hovertemplate="<b>%{location}</b><br>$%{z:,.0f} per beneficiary<extra></extra>",
            )
            fig.update_layout(coloraxis_colorbar={"title": {"text": "$"}}, margin={"l": 0, "r": 0, "t": 48, "b": 0})
            chart(
                fig,
                key="hm_s_map",
                title=f"Per-capita Original Medicare payment by state, {year}",
                data=states[["state_abbr", basis, "benes_ffs"]],
                height=420,
            )
            series = nat_all
            region = da.geo_variation("State", year=year)
        else:
            st_all = da.geo_variation("State", state=geo)
            row = st_all[st_all["year"] == year]

            def delta(col: str, rate: bool = False) -> str | None:
                """Relative difference vs U.S.; rates (fractions) are compared in percentage points."""
                if (
                    row.empty
                    or nat.empty
                    or pd.isna(row[col].iloc[0])
                    or pd.isna(nat[col].iloc[0])
                    or not nat[col].iloc[0]
                ):
                    return None
                if rate:
                    return f"{100 * (row[col].iloc[0] - nat[col].iloc[0]):+.1f} pp vs U.S."
                return f"{100 * (row[col].iloc[0] / nat[col].iloc[0] - 1):+.1f}% vs U.S."

            kpis(
                [
                    (
                        "Per-capita payment",
                        fmt_money(row[basis].iloc[0]) if not row.empty else "—",
                        "Per Original Medicare beneficiary",
                        delta(basis),
                    ),
                    (
                        "Inpatient stays / 1,000",
                        fmt_num(row["ip_stays_per_1000"].iloc[0], 0) if not row.empty else "—",
                        "Covered inpatient stays per 1,000 FFS beneficiaries",
                        delta("ip_stays_per_1000"),
                    ),
                    (
                        "ER visits / 1,000",
                        fmt_num(row["er_visits_per_1000"].iloc[0], 0) if not row.empty else "—",
                        "Emergency department visits per 1,000 FFS beneficiaries",
                        delta("er_visits_per_1000"),
                    ),
                    (
                        "Readmission rate",
                        fmt_pct(100 * row["readmission_rate"].iloc[0]) if not row.empty else "—",
                        "Acute hospital readmissions as a share of stays",
                        delta("readmission_rate", rate=True),
                    ),
                ]
            )
            c1, c2 = st.columns(2)
            with c1:
                fig = go.Figure()
                for frame, name, color in (
                    (st_all, place, palette.series[0]),
                    (nat_all, "United States", palette.ink_secondary),
                ):
                    fig.add_trace(
                        go.Scatter(
                            x=frame["year"],
                            y=frame[basis],
                            name=name,
                            mode="lines+markers",
                            line={"color": color},
                            marker={"color": color},
                            hovertemplate=f"<b>{name}</b> %{{x}}<br>$%{{y:,.0f}}<extra></extra>",
                        )
                    )
                fig.update_layout(
                    yaxis_title="$ per FFS beneficiary", xaxis={"dtick": 1, "title": None}, hovermode="x unified"
                )
                chart(
                    fig,
                    key="hm_s_trend",
                    title="Per-capita payment over time (nominal $)",
                    data=st_all[["year", "payment_per_capita", "std_payment_per_capita", "benes_ffs"]],
                    height=380,
                )
            with c2:
                comp_cols = {
                    "ip_payment_pc": "Inpatient",
                    "op_payment_pc": "Outpatient",
                    "em_payment_pc": "E&M visits",
                    "snf_payment_pc": "Skilled nursing",
                    "procedures_payment_pc": "Procedures",
                    "hh_payment_pc": "Home health",
                    "hospice_payment_pc": "Hospice",
                    "imaging_payment_pc": "Imaging",
                    "tests_payment_pc": "Tests",
                    "dme_payment_pc": "DME",
                }
                comp = pd.DataFrame(
                    {
                        "service": list(comp_cols.values()),
                        place: [row[c].iloc[0] if not row.empty else None for c in comp_cols],
                        "United States": [nat[c].iloc[0] if not nat.empty else None for c in comp_cols],
                    }
                )
                fig = go.Figure()
                fig.add_trace(
                    go.Bar(
                        y=comp["service"], x=comp[place], name=place, orientation="h", marker_color=palette.series[0]
                    )
                )
                fig.add_trace(
                    go.Bar(
                        y=comp["service"],
                        x=comp["United States"],
                        name="United States",
                        orientation="h",
                        marker_color=palette.neutral_mark,
                    )
                )
                fig.update_layout(
                    barmode="group",
                    xaxis_title="Actual $ per FFS beneficiary",
                    yaxis={"title": None, "autorange": "reversed"},
                )
                chart(fig, key="hm_s_comp", title=f"Spending by service, {year} (actual $)", data=comp, height=380)
            counties = da.geo_variation("County", state=geo, year=year)
            if not counties.empty:
                boundaries = da.county_boundaries(state_fips(geo))
                if boundaries is not None:
                    fig = px.choropleth(
                        counties,
                        geojson=boundaries,
                        locations="county_fips",
                        featureidkey="properties.GEOID",
                        color=basis,
                        color_continuous_scale=sequential_scale(palette),
                        custom_data=["county_name", "benes_ffs"],
                    )
                    fig.update_geos(fitbounds="locations", visible=False)
                    fig.update_traces(
                        marker_line_color=palette.surface,
                        marker_line_width=0.5,
                        hovertemplate="<b>%{customdata[0]}</b><br>$%{z:,.0f} per beneficiary<br>%{customdata[1]:,.0f} FFS beneficiaries<extra></extra>",
                    )
                    fig.update_layout(
                        coloraxis_colorbar={"title": {"text": "$"}}, margin={"l": 0, "r": 0, "t": 48, "b": 0}
                    )
                    chart(
                        fig,
                        key="hm_s_county",
                        title=f"County per-capita payment, {year}",
                        data=counties[["county_name", "county_fips", basis, "benes_ffs", "readmission_rate"]],
                        height=440,
                    )
                else:
                    st.caption("County boundary service unavailable — county values are in the export below.")
            series = st_all
            region = counties
        source_note(
            "cms_geo_variation",
            note="Original (fee-for-service) Medicare Parts A & B beneficiaries only; Medicare Advantage enrollees are excluded. Standardized payments remove geographic price differences but are nominal dollars (not inflation-adjusted). The FFS population shrinks as Medicare Advantage enrollment grows, so year-to-year changes mix spending and population shifts.",
        )
        export_buttons(
            region if not region.empty else series,
            base_name=f"medicare_spending_{geo}_{year}",
            dataset_keys=["cms_geo_variation"],
            key="hm_s_export",
        )

# =============================================================== Inpatient utilization
with tab_u:
    inp = hosp_all.dropna(subset=["total_discharges"]).copy()
    if inp.empty:
        empty_state("No Medicare inpatient utilization rows link to hospitals in this geography.")
    else:
        inp["medicare_payment_per_discharge"] = inp["total_medicare_payment"] / inp["total_discharges"]
        data_year = int(inp["inpatient_year"].dropna().max()) if inp["inpatient_year"].notna().any() else None
        kpis(
            [
                ("Hospitals with inpatient data", f"{len(inp):,}", "Linked to Hospital General Information by CCN"),
                (
                    "Medicare discharges",
                    fmt_num(inp["total_discharges"].sum()),
                    f"Data year {data_year}" if data_year else None,
                ),
                (
                    "Median payment / discharge",
                    fmt_money(inp["medicare_payment_per_discharge"].median()),
                    "Derived: total Medicare payment ÷ discharges",
                ),
                (
                    "Median beneficiary risk score",
                    fmt_num(inp["bene_avg_risk_score"].median(), 2),
                    "HCC risk score; 1.0 ≈ average beneficiary",
                ),
            ]
        )
        top = inp.nlargest(15, "total_discharges").sort_values("total_discharges")
        c1, c2 = st.columns([2, 3])
        with c1:
            fig = go.Figure(
                go.Bar(
                    x=top["total_discharges"],
                    y=top["facility_name"].str.slice(0, 34),
                    orientation="h",
                    marker_color=palette.series[0],
                    hovertemplate="%{y}<br>%{x:,} discharges<extra></extra>",
                )
            )
            fig.update_layout(xaxis_title="Medicare discharges", yaxis={"title": None, "tickfont": {"size": 10}})
            chart(
                fig,
                key="hm_u_top",
                title="Highest-volume hospitals",
                data=top[["facility_name", "city", "total_discharges"]],
                height=440,
            )
        with c2:
            fig = go.Figure(
                go.Scatter(
                    x=inp["total_discharges"],
                    y=inp["medicare_payment_per_discharge"],
                    mode="markers",
                    marker={"color": palette.series[0], "size": 8, "opacity": 0.8},
                    text=inp["facility_name"],
                    customdata=inp[["overall_rating"]],
                    hovertemplate="<b>%{text}</b><br>%{x:,} discharges<br>$%{y:,.0f} per discharge<br>Stars: %{customdata[0]}<extra></extra>",
                )
            )
            fig.update_layout(
                xaxis={"title": "Medicare discharges (log scale)", "type": "log"},
                yaxis_title="Medicare payment per discharge ($)",
            )
            chart(
                fig,
                key="hm_u_scatter",
                title="Volume vs. payment per discharge",
                data=inp[
                    [
                        "facility_name",
                        "total_discharges",
                        "medicare_payment_per_discharge",
                        "bene_avg_risk_score",
                        "overall_rating",
                    ]
                ],
                height=440,
            )
        source_note(
            "cms_inpatient_provider",
            note="Payment per discharge reflects case mix and price adjustments (teaching, wage index); it is not a measure of efficiency or quality on its own.",
        )
        export_buttons(
            inp[
                [
                    "facility_id",
                    "facility_name",
                    "city",
                    "state",
                    "total_discharges",
                    "total_medicare_payment",
                    "medicare_payment_per_discharge",
                    "bene_avg_risk_score",
                    "overall_rating",
                ]
            ],
            base_name=f"inpatient_{geo}",
            dataset_keys=["cms_inpatient_provider", "cms_hospital_general"],
            key="hm_u_export",
        )
