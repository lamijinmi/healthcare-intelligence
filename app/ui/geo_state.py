"""Focus-geography state shared by every page, kept in the URL (?state=GA) so views are shareable.

Precedence: URL query parameter (a shared or edited link) -> session selection -> configured default.
The sidebar selector writes every change back to the URL, so the two never diverge.
"""

from __future__ import annotations

import streamlit as st

from services.geography import STATE_ABBRS_50_DC

VALID = {"US", *STATE_ABBRS_50_DC}


def query_geo() -> str | None:
    code = str(st.query_params.get("state", "")).strip().upper()
    return code if code in VALID else None


def current_geo(default: str = "GA") -> str:
    from_url = query_geo()
    if from_url:
        return from_url
    value = st.session_state.get("geo_state")
    if value in VALID:
        return value
    return default if default in VALID else "US"


def prepare_selector(default: str) -> None:
    """Align the selector's session value with the URL before the widget is created."""
    from_url = query_geo()
    if from_url:
        st.session_state["geo_state"] = from_url
    elif st.session_state.get("geo_state") not in VALID:
        st.session_state["geo_state"] = default if default in VALID else "US"
    st.query_params["state"] = st.session_state["geo_state"]


def sync_query_param() -> None:
    """Widget callback: mirror the selection into the URL."""
    value = st.session_state.get("geo_state")
    if value in VALID:
        st.query_params["state"] = value
