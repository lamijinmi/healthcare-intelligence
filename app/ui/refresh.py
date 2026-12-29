"""Manual data refresh UI with live progress and an honest outcome summary."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import data_access as da

GROUP_LABELS = {
    "cdc": "CDC (PLACES county + Chronic Disease Indicators)",
    "cms": "CMS (hospitals, quality measures, Medicare spending)",
    "ctgov": "ClinicalTrials.gov (default searches)",
}


def last_refresh_label() -> str:
    fresh = da.freshness()
    if fresh.empty or fresh["last_success_at"].dropna().empty:
        return "No successful refresh yet"
    latest = pd.to_datetime(fresh["last_success_at"].dropna(), utc=True, format="ISO8601").max()
    return f"Last successful refresh: {latest:%Y-%m-%d %H:%M} UTC"


def run_with_status(groups: list[str]) -> None:
    """Run the pipeline for ``groups``, streaming progress into an st.status box."""
    if not groups:
        st.warning("Choose at least one source to refresh.")
        return
    with st.status("Refreshing data from official APIs…", expanded=True) as status:
        lines: list[str] = []

        def progress(message: str) -> None:
            lines.append(message)
            if not message.startswith("  page"):
                st.write(message)

        results = da.run_refresh(groups, progress)
        failed = [r for r in results if r.status != "success"]
        if failed:
            status.update(label=f"Refresh finished with {len(failed)} failure(s) — existing data kept", state="error")
            for r in failed:
                st.error(f"{r.dataset_key}: {r.message}")
        else:
            status.update(label=f"Refresh complete — {len(results)} dataset(s) updated", state="complete")
    st.session_state["last_refresh_results"] = [
        {
            "dataset": r.dataset_key,
            "status": r.status,
            "fetched": r.records_fetched,
            "loaded": r.records_loaded,
            "message": r.message,
        }
        for r in results
    ]


def refresh_popover() -> None:
    with st.popover("Refresh data", icon=":material/sync:", width="stretch"):
        st.caption(
            "Re-downloads the selected sources from the official APIs, validates them and replaces the local "
            "snapshot. If a source is unavailable, the existing data is kept and the error is logged."
        )
        groups = st.multiselect(
            "Sources",
            options=list(GROUP_LABELS),
            default=["cdc", "cms"],
            format_func=GROUP_LABELS.get,
            key="refresh_groups",
        )
        st.caption("A full CDC + CMS refresh downloads about 450,000 rows and takes 5 to 8 minutes.")
        if st.button("Start refresh", type="primary", key="refresh_go", icon=":material/cloud_download:"):
            run_with_status(groups)
