"""Dashboard 1 — National Public Health.

State comparisons and trends come from CDC Chronic Disease Indicators (direct
BRFSS estimates with CIs). County detail comes from CDC PLACES (model-based).
The two are linked only through matching indicator definitions, never merged.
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
    fmt_pct,
    kpis,
    page_header,
    source_note,
)
from app.ui.geo_state import current_geo
from app.ui.theme import current_palette, sequential_scale
from services.exports import BarChart, PdfReport
from services.geography import get_state, state_fips, state_name
from services.sources.cdc import PLACES_TO_CDI

palette = current_palette()
geo = current_geo(da.settings().default_state)
is_us = geo == "US"
place = "United States" if is_us else state_name(geo)

page_header(
    "Dashboard 1 · CDC",
    "National Public Health",
    "Chronic disease and risk-factor prevalence among U.S. adults: state comparisons and trends from the "
    "Chronic Disease Indicators, county detail from PLACES model-based estimates.",
)

measures = da.places_measures()
if measures.empty:
    empty_state("PLACES county data is not loaded yet.", "Use **Refresh data** in the sidebar (CDC source).")
    st.stop()

# ----------------------------------------------------------------- filter row
labels = {r.measure_id: f"{r.short_name} — {r.category}" for r in measures.itertuples()}
order = list(measures.sort_values(["category", "short_name"])["measure_id"])
default_idx = order.index("DIABETES") if "DIABETES" in order else 0
f1, f2 = st.columns([3, 2])
measure_id = f1.selectbox("Measure", order, index=default_idx, format_func=labels.get, key="ph_measure")
value_type = f2.segmented_control(
    "Estimate type",
    options=["AgeAdjPrv", "CrdPrv"],
    default="AgeAdjPrv",
    format_func={"AgeAdjPrv": "Age-adjusted", "CrdPrv": "Crude"}.get,
    key="ph_vt",
    required=True,
    help="Age-adjusted removes differences in age structure (use to compare places). Crude is the estimated share of adults affected (use for burden).",
)
meta = measures.set_index("measure_id").loc[measure_id]
vt_label = "age-adjusted" if value_type == "AgeAdjPrv" else "crude"

# ------------------------------------------------------------ state context (CDI)
st.subheader("States compared", anchor=False)
cdi_id = PLACES_TO_CDI.get(measure_id)
cdi_vt = "AGEADJPREV" if value_type == "AgeAdjPrv" else "CRDPREV"
cdi = da.cdi_values(cdi_id, cdi_vt) if cdi_id else pd.DataFrame()

if cdi.empty:
    st.caption(
        f"No matching CDC Chronic Disease Indicator is configured for **{meta['short_name']}**, so state-level "
        "comparisons are not shown (PLACES county estimates are not aggregated into state figures here)."
    )
else:
    cdi = cdi.copy()
    latest_year = int(cdi.loc[cdi["value"].notna(), "year_start"].max())
    latest = cdi[(cdi["year_start"] == latest_year) & cdi["value"].notna()]
    states_only = latest[
        latest["location_abbr"].map(lambda a: get_state(a) is not None and not get_state(a).is_territory)
    ]
    us_row = latest[latest["location_abbr"] == "US"]
    focus_row = latest[latest["location_abbr"] == geo]
    rank_txt = "—"
    if not is_us and not focus_row.empty:
        ranks = states_only.set_index("location_abbr")["value"].rank(ascending=False, method="min")
        rank_txt = f"{int(ranks[geo])} of {len(ranks)}" if geo in ranks.index else "—"
    kpis(
        [
            (
                f"{place} · {latest_year}",
                fmt_pct(focus_row["value"].iloc[0])
                if not focus_row.empty
                else (fmt_pct(us_row["value"].iloc[0]) if is_us and not us_row.empty else "—"),
                "BRFSS direct estimate; 95% CI "
                + (
                    f"{fmt_pct(focus_row['low_ci'].iloc[0])}–{fmt_pct(focus_row['high_ci'].iloc[0])}"
                    if not focus_row.empty
                    else "n/a"
                ),
            ),
            (
                "United States",
                fmt_pct(us_row["value"].iloc[0]) if not us_row.empty else "—",
                "National value as published in CDI (location code US)",
            ),
            (
                "State rank",
                rank_txt,
                "1 = highest value; ties share a rank. Counted among jurisdictions (states + DC) with a published value "
                "this year. Neighbouring ranks often have overlapping confidence intervals.",
            ),
            (
                "State range",
                f"{fmt_pct(states_only['value'].min())}–{fmt_pct(states_only['value'].max())}"
                if not states_only.empty
                else "—",
                None,
            ),
        ]
    )
    left, right = st.columns([3, 2])
    with left:
        fig = px.choropleth(
            states_only,
            locations="location_abbr",
            locationmode="USA-states",
            scope="usa",
            color="value",
            color_continuous_scale=sequential_scale(palette),
            custom_data=["location_name", "low_ci", "high_ci"],
        )
        fig.update_traces(
            marker_line_color=palette.surface,
            marker_line_width=0.8,
            hovertemplate="<b>%{customdata[0]}</b><br>%{z:.1f}% (95% CI %{customdata[1]:.1f}–%{customdata[2]:.1f})<extra></extra>",
        )
        fig.update_layout(coloraxis_colorbar={"title": {"text": "%"}}, margin={"l": 0, "r": 0, "t": 48, "b": 0})
        chart(
            fig,
            key="ph_state_map",
            title=f"{cdi['question'].iloc[0]} · {vt_label}, {latest_year}",
            data=states_only[["location_name", "value", "low_ci", "high_ci", "footnote"]].rename(
                columns={"location_name": "State"}
            ),
            height=400,
        )
    with right:
        trend = cdi[cdi["location_abbr"].isin(["US"] if is_us else [geo, "US"])].sort_values("year_start")
        fig = go.Figure()
        for loc, color, name in ((geo, palette.series[0], place), ("US", palette.ink_secondary, "United States")):
            if is_us and loc == geo:
                continue
            series = trend[trend["location_abbr"] == loc]
            if series.empty:
                continue
            fig.add_trace(
                go.Scatter(
                    x=series["year_start"],
                    y=series["value"],
                    name=name,
                    mode="lines+markers",
                    line={"color": color},
                    marker={"color": color},
                    error_y={
                        "type": "data",
                        "array": series["high_ci"] - series["value"],
                        "arrayminus": series["value"] - series["low_ci"],
                        "color": color,
                        "thickness": 1.2,
                        "width": 4,
                    },
                    hovertemplate=f"<b>{name}</b> %{{x}}<br>%{{y:.1f}}%<extra></extra>",
                )
            )
        fig.update_layout(yaxis_title="% of adults", xaxis={"dtick": 1, "title": None}, hovermode="x unified")
        chart(
            fig,
            key="ph_trend",
            title="Trend with 95% confidence intervals",
            data=trend[["location_abbr", "year_start", "value", "low_ci", "high_ci", "footnote"]],
            height=400,
        )
    source_note(
        "cdc_cdi_state",
        note=f"Indicator {cdi_id}; overall adult population. Some indicators are collected only in alternate BRFSS years. "
        "Year-to-year changes whose intervals overlap may not be statistically meaningful.",
    )

# ----------------------------------------------------------------- county detail (PLACES)
st.subheader(f"Counties — {place}", anchor=False)
counties = da.places_county(measure_id, value_type, None if is_us else geo)
values = counties.dropna(subset=["value"])
if values.empty:
    empty_state(f"No PLACES county estimates for {meta['short_name']} in {place}.")
else:
    brfss_year = int(values["year"].max())
    kpis(
        [
            (
                "Counties with estimates",
                f"{len(values):,}",
                f"{int(counties['value'].isna().sum())} counties without a published estimate",
            ),
            ("Median county", fmt_pct(values["value"].median()), f"PLACES {vt_label} estimate, BRFSS {brfss_year}"),
            (
                "Lowest county",
                fmt_pct(values["value"].min()),
                values.loc[values["value"].idxmin(), "county_name"]
                + ", "
                + values.loc[values["value"].idxmin(), "state_abbr"],
            ),
            (
                "Highest county",
                fmt_pct(values["value"].max()),
                values.loc[values["value"].idxmax(), "county_name"]
                + ", "
                + values.loc[values["value"].idxmax(), "state_abbr"],
            ),
        ]
    )
    map_col, rank_col = st.columns([3, 2])
    with map_col:
        boundaries = None if is_us else da.county_boundaries(state_fips(geo))
        hover = "<b>%{customdata[0]} County</b><br>%{customdata[3]:.1f}% (95% CI %{customdata[1]:.1f}–%{customdata[2]:.1f})<extra></extra>"
        custom = ["county_name", "low_ci", "high_ci", "value"]
        if boundaries is not None:
            fig = px.choropleth(
                values,
                geojson=boundaries,
                locations="county_fips",
                featureidkey="properties.GEOID",
                color="value",
                color_continuous_scale=sequential_scale(palette),
                custom_data=custom,
            )
            fig.update_geos(fitbounds="locations", visible=False)
            fig.update_traces(marker_line_color=palette.surface, marker_line_width=0.5, hovertemplate=hover)
            map_note = "County boundaries: U.S. Census Bureau TIGERweb, joined by 5-digit county FIPS."
        else:
            fig = px.scatter_geo(
                values,
                lat="lat",
                lon="lon",
                color="value",
                scope="usa",
                color_continuous_scale=sequential_scale(palette),
                custom_data=custom,
            )
            fig.update_traces(
                marker={"size": 5 if is_us else 9, "line": {"width": 0.5, "color": palette.surface}},
                hovertemplate=hover,
            )
            if not is_us:
                fig.update_geos(fitbounds="locations")
            map_note = "Points are county centroids published with PLACES" + (
                "" if is_us else " (boundary service unavailable)."
            )
        fig.update_layout(coloraxis_colorbar={"title": {"text": "%"}}, margin={"l": 0, "r": 0, "t": 48, "b": 0})
        chart(fig, key="ph_county_map", title=f"{meta['short_name']} · {vt_label}, BRFSS {brfss_year}", height=440)
        st.caption(map_note)
    with rank_col:
        ranked = values.sort_values("value", ascending=False)
        shown = (
            pd.concat([ranked.head(10), ranked.tail(10)]).drop_duplicates("county_fips") if len(ranked) > 20 else ranked
        )
        shown = shown.sort_values("value")
        shown = shown.assign(label=shown["county_name"] + (", " + shown["state_abbr"] if is_us else ""))
        fig = go.Figure(
            go.Scatter(
                x=shown["value"],
                y=shown["label"],
                mode="markers",
                marker={"color": palette.series[0], "size": 8},
                error_x={
                    "type": "data",
                    "array": shown["high_ci"] - shown["value"],
                    "arrayminus": shown["value"] - shown["low_ci"],
                    "color": palette.series[0],
                    "thickness": 1.2,
                    "width": 0,
                },
                hovertemplate="<b>%{y}</b><br>%{x:.1f}%<extra></extra>",
                showlegend=False,
            )
        )
        fig.update_layout(
            xaxis_title="% of adults (95% CI)",
            yaxis={"title": None, "tickfont": {"size": 10}},
            margin={"l": 8, "r": 16, "t": 64, "b": 8},
        )
        chart(
            fig,
            key="ph_rank",
            title="Highest and lowest 10 counties" if len(ranked) > 20 else "All counties",
            height=440,
        )
    source_note(
        "cdc_places_county",
        note="Model-based small-area estimates: they describe modeled county prevalence, not counts of patients, and "
        "cannot be used as county trends. Compare counties only within this release.",
    )

    table = values[
        ["state_abbr", "county_name", "county_fips", "value", "low_ci", "high_ci", "total_population", "year"]
    ].rename(columns={"value": f"{meta['short_name']} ({vt_label}, %)"})
    with st.expander(f"All {len(values):,} county estimates", expanded=False):
        st.dataframe(table, hide_index=True, width="stretch")
    top = ranked.head(15)
    export_buttons(
        table,
        base_name=f"places_{measure_id}_{geo}",
        dataset_keys=["cdc_places_county", "cdc_cdi_state"],
        notes=[f"PLACES {vt_label} prevalence, BRFSS {brfss_year}; model-based estimates."],
        pdf=PdfReport(
            title=f"{meta['short_name']} — {place}",
            subtitle=f"CDC PLACES {vt_label} prevalence among adults, BRFSS {brfss_year}",
            filters={"Measure": str(meta["measure"]), "Estimate": vt_label, "Geography": place},
            kpis=[
                ("Counties", f"{len(values):,}"),
                ("Median", fmt_pct(values["value"].median())),
                ("Lowest", fmt_pct(values["value"].min())),
                ("Highest", fmt_pct(values["value"].max())),
            ],
            chart=BarChart(
                "Highest 15 counties",
                (top["county_name"] + ", " + top["state_abbr"]).tolist(),
                top["value"].tolist(),
                "%",
            ),
            table=table,
            table_title="County estimates",
        ),
        key="ph_export",
    )

# ----------------------------------------------------------------- county profile
if not is_us and not values.empty:
    st.subheader("County indicator profile", anchor=False)
    county_options = values.sort_values("county_name")
    fips = st.selectbox(
        "County",
        county_options["county_fips"].tolist(),
        format_func=dict(
            zip(county_options["county_fips"], county_options["county_name"] + " County", strict=True)
        ).get,
        key="ph_county",
    )
    profile = da.places_profile(fips, value_type)
    state_med = da.places_medians(value_type, geo).rename(columns={"median": "state_median"})
    nat = da.places_national(value_type).rename(columns={"value": "us_value"})[["measure_id", "us_value"]]
    prof = profile.merge(state_med[["measure_id", "state_median"]], on="measure_id", how="left").merge(
        nat, on="measure_id", how="left"
    )
    prof = prof.dropna(subset=["value"]).sort_values(["category", "short_name"], ascending=[False, False])
    fig = go.Figure()
    for col, name, color in (
        ("us_value", "United States (PLACES national)", palette.neutral_mark),
        ("state_median", f"{place} county median", palette.series[1]),
        ("value", prof["county_name"].iloc[0] + " County", palette.series[0]),
    ):
        fig.add_trace(
            go.Scatter(
                x=prof[col],
                y=prof["short_name"],
                mode="markers",
                name=name,
                marker={"color": color, "size": 9 if col == "value" else 7},
                hovertemplate=f"<b>%{{y}}</b><br>{name}: %{{x:.1f}}%<extra></extra>",
            )
        )
    fig.update_layout(xaxis_title="% of adults", yaxis={"title": None, "tickfont": {"size": 10}}, hovermode="y unified")
    chart(
        fig,
        key="ph_profile",
        title=f"All PLACES measures · {vt_label}",
        height=max(420, 22 * len(prof)),
        data=prof[["category", "short_name", "year", "value", "low_ci", "high_ci", "state_median", "us_value"]],
    )
    source_note(
        "cdc_places_county", note="State median = median of the state's county estimates (not a state survey estimate)."
    )

with st.expander("About this measure and methodology"):
    st.markdown(
        f"**{meta['measure']}** (`{measure_id}`) · category: {meta['category']} · BRFSS year in this release: "
        f"{int(meta['year'])} · collected {meta['brfss_frequency'] or 'see dictionary'}."
    )
    st.markdown(da.specs()["cdc_places_county"].methodology)
    st.markdown(da.specs()["cdc_cdi_state"].methodology)
    st.markdown(
        "Data dictionaries: [PLACES](https://data.cdc.gov/d/m35w-spkz) · [CDI](https://www.cdc.gov/cdi/) · [PLACES FAQ on trends](https://www.cdc.gov/places/faqs/using-data/index.html)"
    )
