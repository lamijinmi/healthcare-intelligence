"""Dashboard 3 — Clinical Trials Explorer (ClinicalTrials.gov API v2)."""

from __future__ import annotations

import json

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from app import data_access as da
from app.ui.components import chart, empty_state, export_buttons, fmt_num, kpis, page_header, source_note
from app.ui.geo_state import current_geo
from app.ui.theme import current_palette, sequential_scale
from services.exports import BarChart, PdfReport
from services.geography import STATE_ABBRS_50_DC, state_name
from services.http import ApiError
from services.sources.clinicaltrials import PHASES, STATUSES, TrialSearch

palette = current_palette()
geo = current_geo(da.settings().default_state)
is_us = geo == "US"
cfg = da.settings().clinicaltrials
hard_cap = int(cfg.get("max_records_per_search", 2000))

page_header(
    "Dashboard 3 · ClinicalTrials.gov",
    "Clinical Trials Explorer",
    "Search registered studies by condition, intervention, location, phase and recruitment status. Results come "
    "live from the ClinicalTrials.gov API v2 and are cached locally for 24 hours.",
)

# ------------------------------------------------------------------ search form
with st.form("ct_search"):
    c1, c2, c3 = st.columns([2, 2, 2])
    condition = c1.text_input("Condition or disease", value="diabetes", max_chars=120)
    intervention = c2.text_input("Intervention (optional)", max_chars=120, placeholder="e.g. metformin, GLP-1")
    location_options = ["", *sorted(STATE_ABBRS_50_DC, key=state_name)]
    location = c3.selectbox(
        "Site location",
        location_options,
        index=location_options.index(geo) if geo in location_options else 0,
        format_func=lambda a: "Anywhere in the United States" if a == "" else state_name(a),
    )
    c4, c5, c6 = st.columns([3, 2, 2])
    statuses = c4.multiselect(
        "Recruitment status", list(STATUSES), format_func=STATUSES.get, placeholder="All statuses"
    )
    phases = c5.multiselect("Phase", list(PHASES), format_func=PHASES.get, placeholder="All phases")
    max_records = c6.number_input("Max studies to analyze", min_value=50, max_value=hard_cap, value=500, step=50)
    force = st.checkbox("Ignore the 24-hour cache and re-query ClinicalTrials.gov", value=False)
    submitted = st.form_submit_button("Search", type="primary", icon=":material/search:")

if submitted:
    try:
        search = TrialSearch.build(
            condition=condition,
            intervention=intervention,
            state=state_name(location) if location else "",
            statuses=statuses,
            phases=phases,
            max_records=int(max_records),
            hard_cap=hard_cap,
        )
    except ValueError as exc:
        st.error(str(exc))
        st.stop()
    with st.spinner(f"Querying ClinicalTrials.gov: {search.describe()}…"):
        try:
            outcome = da.search_trials(search, force=force)
        except ApiError as exc:
            outcome = None
            st.error(
                f"ClinicalTrials.gov could not be reached: {exc}. Previously cached searches are still available below."
            )
    if outcome is not None:
        if outcome.error:
            st.error(f"Search failed: {outcome.error}. No results were fabricated; try again later.")
        else:
            st.session_state["ct_search_key"] = outcome.search_key
            st.toast(
                ("Loaded from cache" if outcome.from_cache else "Fetched live") + f": {outcome.fetched} studies",
                icon=":material/check:",
            )

searches = da.trial_searches()
if searches.empty:
    empty_state("No searches yet. Run a search above (results are stored locally with their retrieval time).")
    st.stop()

keys = searches["search_key"].tolist()
current = st.session_state.get("ct_search_key")
if current not in keys:
    # Prefer the search matching the form defaults (diabetes in the focus state), then any search for that place.
    default_key = TrialSearch.build(condition="diabetes", state="" if is_us else state_name(geo)).cache_key()
    preferred = searches[
        searches["description"].str.contains(state_name(geo) if not is_us else "United States", na=False)
    ]
    if default_key in keys:
        current = default_key
    else:
        current = preferred["search_key"].iloc[0] if not preferred.empty else keys[0]
labels = dict(
    zip(
        searches["search_key"],
        searches["description"] + " · retrieved " + searches["retrieved_at"].str.slice(0, 16),
        strict=True,
    )
)
search_key = st.selectbox("Showing results for", keys, index=keys.index(current), format_func=labels.get, key="ct_show")
meta = searches.set_index("search_key").loc[search_key]
studies, locations, conditions = da.trial_bundle(search_key)
if studies.empty:
    empty_state("This search returned no studies.")
    st.stop()

# ------------------------------------------------------------------ KPIs
recruiting = studies["overall_status"].isin(["RECRUITING", "NOT_YET_RECRUITING", "ENROLLING_BY_INVITATION"]).sum()
interventional = (studies["study_type"] == "INTERVENTIONAL").sum()
kpis(
    [
        ("Matching studies (registry)", fmt_num(meta["total_count"]), "Total reported by the API for this query"),
        (
            "Studies analyzed",
            fmt_num(len(studies)),
            f"First {len(studies):,} by API relevance order"
            if meta["total_count"] and len(studies) < meta["total_count"]
            else "All matching studies",
        ),
        ("Open or upcoming", fmt_num(recruiting), "Recruiting, not yet recruiting, or enrolling by invitation"),
        ("Interventional", fmt_num(interventional), "Remaining studies are observational or expanded access"),
    ]
)
st.caption(
    f"Search: {meta['description']} · registry data timestamp {meta['data_timestamp'] or 'n/a'} · API {meta['api_version'] or 'v2'} · "
    f"retrieved {str(meta['retrieved_at'])[:16]} UTC"
)

# ------------------------------------------------------------------ distributions
c1, c2 = st.columns(2)
with c1:
    status_counts = studies["status_label"].value_counts().reset_index()
    status_counts.columns = ["status", "studies"]
    fig = go.Figure(
        go.Bar(
            y=status_counts["status"],
            x=status_counts["studies"],
            orientation="h",
            marker_color=palette.series[0],
            text=status_counts["studies"],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.update_layout(xaxis_title="Studies", yaxis={"title": None, "autorange": "reversed"})
    chart(fig, key="ct_status", title="Recruitment status", data=status_counts, height=320)
with c2:
    phase_order = [
        "Early Phase 1",
        "Phase 1",
        "Phase 1/Phase 2",
        "Phase 2",
        "Phase 2/Phase 3",
        "Phase 3",
        "Phase 4",
        "Not Applicable",
        "Not specified",
    ]
    phase_counts = studies["phase_label"].value_counts()
    phase_counts = phase_counts.reindex(
        [p for p in phase_order if p in phase_counts.index] + [p for p in phase_counts.index if p not in phase_order]
    ).reset_index()
    phase_counts.columns = ["phase", "studies"]
    fig = go.Figure(
        go.Bar(
            x=phase_counts["phase"],
            y=phase_counts["studies"],
            marker_color=palette.series[0],
            text=phase_counts["studies"],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.update_layout(yaxis_title="Studies", xaxis={"title": None, "tickangle": -30})
    chart(fig, key="ct_phase", title="Phase (observational studies are 'Not specified')", data=phase_counts, height=320)

c3, c4 = st.columns(2)
with c3:
    years = studies.dropna(subset=["start_year"]).groupby("start_year").size().reset_index(name="studies")
    years = years[years["start_year"] >= 2000]
    fig = go.Figure(
        go.Bar(
            x=years["start_year"],
            y=years["studies"],
            marker_color=palette.series[0],
            hovertemplate="%{x}: %{y} studies<extra></extra>",
        )
    )
    fig.update_layout(xaxis={"title": "Study start year", "dtick": 2}, yaxis_title="Studies")
    chart(fig, key="ct_years", title="Studies by start year (2000+)", data=years, height=320)
    st.caption(
        "Start years after today are anticipated dates and the current year is partial. Registration became widespread after 2005–2007 (ICMJE policy, FDAAA), so earlier years are under-represented. When a search is capped, only the top studies by API relevance are analyzed."
    )
with c4:
    sponsors = studies["lead_sponsor"].value_counts().head(12).sort_values().reset_index()
    sponsors.columns = ["sponsor", "studies"]
    fig = go.Figure(
        go.Bar(
            x=sponsors["studies"],
            y=sponsors["sponsor"].str.slice(0, 40),
            orientation="h",
            marker_color=palette.series[0],
        )
    )
    fig.update_layout(xaxis_title="Studies (lead sponsor)", yaxis={"title": None, "tickfont": {"size": 10}})
    chart(fig, key="ct_sponsors", title="Top lead sponsors", data=sponsors, height=320)

c5, c6 = st.columns(2)
with c5:
    cls = studies["sponsor_class"].fillna("UNKNOWN").value_counts().reset_index()
    cls.columns = ["sponsor_class", "studies"]
    fig = go.Figure(
        go.Bar(
            x=cls["sponsor_class"],
            y=cls["studies"],
            marker_color=palette.series[0],
            text=cls["studies"],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.update_layout(yaxis_title="Studies", xaxis_title=None)
    chart(fig, key="ct_class", title="Lead sponsor class", data=cls, height=300)
with c6:
    if conditions.empty:
        st.caption("No condition terms recorded.")
    else:
        cond = conditions["condition"].str.strip().value_counts().head(15).sort_values().reset_index()
        cond.columns = ["condition", "studies"]
        fig = go.Figure(
            go.Bar(
                x=cond["studies"], y=cond["condition"].str.slice(0, 40), orientation="h", marker_color=palette.series[0]
            )
        )
        fig.update_layout(xaxis_title="Studies listing the condition", yaxis={"title": None, "tickfont": {"size": 10}})
        chart(fig, key="ct_conditions", title="Most frequent condition terms", data=cond, height=300)

# ------------------------------------------------------------------ geography
st.subheader("Where studies have sites", anchor=False)
us_sites = locations[locations["country"] == "United States"].copy()
if us_sites.empty:
    st.caption("No U.S. site locations recorded for these studies.")
else:
    status_of = studies.set_index("nct_id")["overall_status"]
    group = {
        "RECRUITING": "Open or upcoming",
        "NOT_YET_RECRUITING": "Open or upcoming",
        "ENROLLING_BY_INVITATION": "Open or upcoming",
        "ACTIVE_NOT_RECRUITING": "Active, not recruiting",
        "COMPLETED": "Completed",
    }
    us_sites["status_group"] = us_sites["nct_id"].map(status_of).map(group).fillna("Other")
    focus_state = None if not meta["params"] else json.loads(meta["params"]).get("state") or None
    m1, m2 = st.columns([3, 2])
    with m1:
        pts = us_sites.dropna(subset=["lat", "lon"])
        if focus_state:
            pts = pts[pts["state"] == focus_state]
        colors = {
            "Open or upcoming": palette.series[0],
            "Active, not recruiting": palette.series[1],
            "Completed": palette.series[2],
            "Other": palette.neutral_mark,
        }
        fig = px.scatter_geo(
            pts,
            lat="lat",
            lon="lon",
            color="status_group",
            color_discrete_map=colors,
            scope="usa",
            hover_name="facility",
            custom_data=["nct_id", "city"],
            category_orders={"status_group": list(colors)},
        )
        fig.update_traces(
            marker={"size": 8, "line": {"width": 1, "color": palette.surface}, "opacity": 0.85},
            hovertemplate="<b>%{hovertext}</b><br>%{customdata[1]} · %{customdata[0]}<extra></extra>",
        )
        if focus_state and not pts.empty:
            fig.update_geos(fitbounds="locations")
        fig.update_layout(margin={"l": 0, "r": 0, "t": 48, "b": 0}, legend_title_text="")
        chart(
            fig,
            key="ct_map",
            title=f"Study sites{' in ' + focus_state if focus_state else ''} (one point per site)",
            data=pts[["nct_id", "facility", "city", "state", "status_group"]],
            height=420,
        )
    with m2:
        per_state = (
            us_sites.dropna(subset=["state_abbr"]).groupby("state_abbr")["nct_id"].nunique().reset_index(name="studies")
        )
        fig = px.choropleth(
            per_state,
            locations="state_abbr",
            locationmode="USA-states",
            scope="usa",
            color="studies",
            color_continuous_scale=sequential_scale(palette),
        )
        fig.update_traces(
            marker_line_color=palette.surface,
            marker_line_width=0.8,
            hovertemplate="<b>%{location}</b><br>%{z} studies with a site<extra></extra>",
        )
        fig.update_layout(coloraxis_colorbar={"title": {"text": "Studies"}}, margin={"l": 0, "r": 0, "t": 48, "b": 0})
        state_title = (
            ("States where these studies have sites (search limited to studies with a site in " + focus_state + ")")
            if focus_state
            else "Studies with ≥1 site, by state"
        )
        chart(fig, key="ct_state_map", title=state_title, data=per_state, height=420)
    st.caption(
        "Multi-site studies count once per state. Site lists are sponsor-reported and can be incomplete or outdated."
    )

source_note(
    "ctgov_studies",
    note="Registered studies are self-reported by sponsors; counts describe research activity, not evidence quality or effectiveness.",
)

# ------------------------------------------------------------------ table + details
st.subheader("Studies", anchor=False)
needle = st.text_input("Filter table by keyword (title, sponsor, intervention)", max_chars=80, key="ct_filter")
view = studies
if needle.strip():
    q = needle.strip().lower()
    hay = (
        studies["brief_title"].fillna("")
        + " "
        + studies["lead_sponsor"].fillna("")
        + " "
        + studies["interventions"].fillna("")
    ).str.lower()
    view = studies[hay.str.contains(q, regex=False)]
cols = [
    "nct_id",
    "url",
    "brief_title",
    "status_label",
    "phase_label",
    "study_type",
    "lead_sponsor",
    "sponsor_class",
    "enrollment",
    "enrollment_type",
    "start_date",
    "primary_completion_date",
    "conditions",
    "n_us_locations",
]
st.dataframe(
    view[cols],
    hide_index=True,
    width="stretch",
    height=380,
    column_config={
        "url": st.column_config.LinkColumn("Record", display_text="Open ↗"),
        "brief_title": st.column_config.TextColumn("Title", width="large"),
        "enrollment": st.column_config.NumberColumn("Enrollment", format="%d"),
        "n_us_locations": st.column_config.NumberColumn("U.S. sites", format="%d"),
    },
)
export = view[cols].copy()
export_buttons(
    export,
    base_name=f"clinical_trials_{search_key}",
    dataset_keys=["ctgov_studies"],
    notes=[f"Search: {meta['description']}; registry timestamp {meta['data_timestamp']}; {len(view)} studies."],
    pdf=PdfReport(
        title="Clinical trials search",
        subtitle=meta["description"],
        filters={
            "Search": str(meta["description"]),
            "Registry timestamp": str(meta["data_timestamp"]),
            "Retrieved (UTC)": str(meta["retrieved_at"])[:16],
        },
        kpis=[
            ("Matching", fmt_num(meta["total_count"])),
            ("Analyzed", fmt_num(len(studies))),
            ("Open/upcoming", fmt_num(recruiting)),
        ],
        chart=BarChart(
            "Top lead sponsors",
            sponsors.sort_values("studies", ascending=False)["sponsor"].tolist(),
            sponsors.sort_values("studies", ascending=False)["studies"].astype(float).tolist(),
        ),
        table=export[
            ["nct_id", "brief_title", "status_label", "phase_label", "lead_sponsor", "enrollment", "start_date"]
        ],
        table_title="Studies",
    ),
    key="ct_export",
)

with st.expander("Study details"):
    nct = st.selectbox(
        "Study",
        view["nct_id"].tolist(),
        format_func=dict(
            zip(
                studies["nct_id"],
                studies["nct_id"] + " — " + studies["brief_title"].fillna("").str.slice(0, 90),
                strict=True,
            )
        ).get,
        key="ct_detail",
    )
    if nct:
        s = studies.set_index("nct_id").loc[nct]
        st.markdown(f"**[{s['brief_title']}]({s['url']})**")
        st.markdown(
            f"{s['status_label']} · {s['phase_label']} · {s['study_type']}  \n"
            f"Lead sponsor: {s['lead_sponsor']} ({s['sponsor_class']})  \n"
            f"Enrollment: {fmt_num(s['enrollment'])} ({str(s['enrollment_type']).lower()})  \n"
            f"Start {s['start_date'] or 'n/a'} · primary completion {s['primary_completion_date'] or 'n/a'} · last update {s['last_updated'] or 'n/a'}"
        )
        st.markdown(f"Conditions: {s['conditions'].replace('|', ', ') if isinstance(s['conditions'], str) else 'n/a'}")
        st.markdown(
            f"Interventions: {s['interventions'].replace('|', ', ') if isinstance(s['interventions'], str) and s['interventions'] else 'n/a'}"
        )
        sites = locations[locations["nct_id"] == nct][["facility", "city", "state", "country"]]
        st.dataframe(sites, hide_index=True, width="stretch", height=200)
