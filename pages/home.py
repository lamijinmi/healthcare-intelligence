"""Home: what the platform holds, a real-data snapshot for the focus geography, navigation."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import data_access as da
from app.ui.components import empty_state, fmt_money, fmt_num, fmt_pct, kpis, page_header, source_note
from app.ui.geo_state import current_geo
from app.ui.refresh import run_with_status
from services.geography import state_name

state = current_geo(da.settings().default_state)
place = "the United States" if state == "US" else state_name(state)

page_header(
    "Public-health intelligence briefing",
    "Healthcare Intelligence",
    "Chronic disease burden, hospital quality, Medicare spending and clinical research — built only on "
    "official U.S. government open data, with every figure traceable to its source dataset.",
)

if not da.has_data():
    empty_state(
        "No data has been loaded yet. The dashboards show only real records, so the first step is to pull "
        "the public datasets from CDC, CMS and ClinicalTrials.gov.",
        "Click below (about 5–8 minutes), or run `python -m scripts.ingest` in a terminal.",
    )
    if st.button("Load public datasets now", type="primary", icon=":material/cloud_download:"):
        run_with_status(["cdc", "cms", "ctgov"])
        st.rerun()
    st.stop()

counts = da.table_counts().set_index("table")["rows"]

st.subheader(f"At a glance — {place}", anchor=False)

# Diabetes (CDI, direct BRFSS estimate) for the focus geography vs. the nation.
cdi = da.cdi_values("DIA01", "AGEADJPREV")
cdi = cdi[cdi["value"].notna()]
diabetes_value, diabetes_help = "—", "No CDI diabetes estimate published for this geography in the latest year"
if not cdi.empty:
    year = int(cdi["year_start"].max())
    latest = cdi[cdi["year_start"] == year].set_index("location_abbr")
    if state in latest.index:
        row = latest.loc[state]
        diabetes_value = fmt_pct(row["value"])
        us = latest.loc["US", "value"] if "US" in latest.index else None
        diabetes_help = (
            f"Age-adjusted prevalence of diagnosed diabetes among adults, BRFSS {year} "
            f"(95% CI {fmt_pct(row['low_ci'])}–{fmt_pct(row['high_ci'])}). U.S.: {fmt_pct(us)}."
        )

hosp = da.hospitals(None if state == "US" else state)
rated = hosp["overall_rating"].dropna()

spend_value, spend_help = "—", "Medicare Geographic Variation not loaded"
years = da.geo_variation_years()
if years:
    level = "National" if state == "US" else "State"
    gv = da.geo_variation(level, state=None if state == "US" else state, year=max(years))
    if not gv.empty:
        spend_value = fmt_money(gv["std_payment_per_capita"].iloc[0])
        spend_help = (
            f"Standardized Original Medicare payment per fee-for-service beneficiary, {max(years)} "
            "(geographic price differences removed)."
        )

counties = da.places_county("OBESITY", "AgeAdjPrv", None if state == "US" else state)
obesity = counties["value"].dropna()
obesity_value = f"{fmt_pct(obesity.min(), 0)}–{fmt_pct(obesity.max(), 0)}" if not obesity.empty else "—"

kpis(
    [
        ("Adult diabetes", diabetes_value, diabetes_help),
        (
            "County obesity range",
            obesity_value,
            "Lowest to highest county estimate, CDC PLACES age-adjusted (model-based).",
        ),
        (
            "Star-rated hospitals",
            f"{len(rated):,} of {len(hosp):,}",
            f"Mean overall rating {rated.mean():.1f} / 5" if len(rated) else None,
        ),
        ("Medicare spend (FFS)", spend_value, spend_help),
    ]
)
source_note("cdc_cdi_state", "cdc_places_county", "cms_hospital_general", "cms_geo_variation")

st.subheader("Explore", anchor=False)
cards = [
    (
        "pages/public_health.py",
        ":material/public:",
        "National Public Health",
        "Chronic disease prevalence by state and county, maps, state trends with confidence intervals.",
    ),
    (
        "pages/hospitals_medicare.py",
        ":material/local_hospital:",
        "Hospitals & Medicare",
        "Hospital search, star ratings, quality measures vs. national, Medicare spending and utilization.",
    ),
    (
        "pages/clinical_trials.py",
        ":material/science:",
        "Clinical Trials Explorer",
        "Live ClinicalTrials.gov search by condition, state, phase and status, with sponsor and timeline views.",
    ),
    (
        "pages/data_science_lab.py",
        ":material/query_stats:",
        "Data Science Lab",
        "Descriptives, missingness, corrected correlation matrices and held-out exploratory models.",
    ),
    (
        "pages/data_quality.py",
        ":material/fact_check:",
        "Data Quality & Sources",
        "Dataset IDs, versions, refresh history, API errors, completeness and identifier linkage.",
    ),
    (
        "pages/assistant.py",
        ":material/forum:",
        "AI Research Assistant",
        "Ask questions in plain language; answers are computed by validated queries and cited.",
    ),
]
for row_start in range(0, len(cards), 3):
    cols = st.columns(3)
    for col, (path, icon, label, desc) in zip(cols, cards[row_start : row_start + 3], strict=False):
        with col.container(border=True):
            st.page_link(path, label=label, icon=icon)
            st.caption(desc)

st.subheader("What's loaded", anchor=False)
fresh = da.freshness()
specs = da.specs()
runs = da.ingestion_runs(500)
latest_ok = (
    runs[runs["status"] == "success"].sort_values("run_id").groupby("dataset_key").tail(1).set_index("dataset_key")
)
rows = []
for key, spec in specs.items():
    match = fresh[fresh["dataset_key"] == key]
    last = match["last_success_at"].iloc[0] if not match.empty else None
    # Trial searches accumulate in one table; other datasets are replaced as a snapshot per refresh.
    loaded = (
        counts.get(spec.table, 0)
        if key == "ctgov_studies"
        else (latest_ok.at[key, "records_loaded"] if key in latest_ok.index else 0)
    )
    rows.append(
        {
            "Source": spec.source,
            "Dataset": spec.title,
            "ID": spec.dataset_id,
            "Rows loaded": int(loaded),
            "Last refresh (UTC)": pd.to_datetime(last, utc=True).strftime("%Y-%m-%d %H:%M")
            if isinstance(last, str)
            else "never",
        }
    )
st.dataframe(
    pd.DataFrame(rows),
    hide_index=True,
    width="stretch",
    column_config={"Rows loaded": st.column_config.NumberColumn(format="localized")},
)
st.caption(
    f"{fmt_num(counts.get('cdc_places_county', 0))} PLACES county estimates · {fmt_num(counts.get('cms_hospital_measures', 0))} "
    f"hospital quality measure results · {fmt_num(counts.get('ct_studies', 0))} distinct clinical studies cached from searches."
)
