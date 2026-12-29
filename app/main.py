"""App shell: page config, sidebar (geography + data status), navigation."""

from __future__ import annotations

import streamlit as st

from app import data_access as da
from app.logging_setup import configure_logging
from app.ui.components import inject_css
from app.ui.geo_state import prepare_selector, sync_query_param
from app.ui.refresh import last_refresh_label, refresh_popover
from services.geography import STATE_ABBRS_50_DC, state_name

PAGES_DIR = "pages"


def _state_selector() -> None:
    options = ["US", *sorted(STATE_ABBRS_50_DC, key=state_name)]
    prepare_selector(da.settings().default_state)
    st.selectbox(
        "Focus geography",
        options=options,
        key="geo_state",
        on_change=sync_query_param,
        format_func=lambda a: "United States (national)" if a == "US" else f"{state_name(a)} ({a})",
        help="Applies to every dashboard and is kept in the page URL (?state=GA) so views can be shared.",
    )


def _sidebar() -> None:
    with st.sidebar:
        st.markdown("### Healthcare Intelligence")
        st.caption("U.S. public-health analytics on official CDC, CMS and ClinicalTrials.gov data.")
        _state_selector()
        st.divider()
        st.caption(last_refresh_label())
        refresh_popover()
        st.divider()
        st.caption(
            "Aggregated public data only — no individual patient records. Exploratory statistics are "
            "associational and not clinically validated."
        )


def run() -> None:
    configure_logging()
    st.set_page_config(
        page_title="Healthcare Intelligence",
        page_icon=":material/monitor_heart:",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_css()
    pages = {
        "Overview": [
            st.Page(f"{PAGES_DIR}/home.py", title="Home", icon=":material/home:", default=True),
        ],
        "Dashboards": [
            st.Page(
                f"{PAGES_DIR}/public_health.py",
                title="National Public Health",
                icon=":material/public:",
                url_path="public-health",
            ),
            st.Page(
                f"{PAGES_DIR}/hospitals_medicare.py",
                title="Hospitals & Medicare",
                icon=":material/local_hospital:",
                url_path="hospitals",
            ),
            st.Page(
                f"{PAGES_DIR}/clinical_trials.py",
                title="Clinical Trials Explorer",
                icon=":material/science:",
                url_path="clinical-trials",
            ),
            st.Page(
                f"{PAGES_DIR}/data_science_lab.py",
                title="Data Science Lab",
                icon=":material/query_stats:",
                url_path="lab",
            ),
        ],
        "Platform": [
            st.Page(
                f"{PAGES_DIR}/data_quality.py",
                title="Data Quality & Sources",
                icon=":material/fact_check:",
                url_path="sources",
            ),
            st.Page(
                f"{PAGES_DIR}/assistant.py",
                title="AI Research Assistant",
                icon=":material/forum:",
                url_path="assistant",
            ),
        ],
    }
    navigation = st.navigation(pages, position="sidebar", expanded=True)
    _sidebar()
    navigation.run()
