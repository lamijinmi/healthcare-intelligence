"""Dashboard 5 — Data Quality & Sources: provenance, refresh status, completeness, linkage."""

from __future__ import annotations

import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import data_access as da
from app.ui.components import chart, export_buttons, fmt_num, kpis, page_header
from app.ui.theme import current_palette
from services import quality
from services.registry import CENSUS_SOURCE
from services.sources.mimic import mimic_status

palette = current_palette()
engine = da.engine()

page_header(
    "Platform",
    "Data Quality & Sources",
    "Where every number comes from: dataset identifiers, publisher update dates, refresh history, API errors, "
    "completeness and how identifiers link across sources.",
)

specs = da.specs()
meta = da.dataset_metadata()
meta = meta.set_index("dataset_key") if not meta.empty else pd.DataFrame()
fresh = da.freshness()
fresh = fresh.set_index("dataset_key") if not fresh.empty else pd.DataFrame()
runs = da.ingestion_runs(500)
counts = da.table_counts().set_index("table")["rows"]

failed_runs = runs[runs["status"] == "failed"] if not runs.empty else runs
ok_sets = sum(1 for k in specs if k in fresh.index and pd.notna(fresh.at[k, "last_success_at"]))
kpis(
    [
        ("Datasets with a successful load", f"{ok_sets} / {len(specs)}", None),
        ("Ingestion runs logged", fmt_num(len(runs)), "Most recent 500"),
        ("Failed runs", fmt_num(len(failed_runs)), "Failures never overwrite the last good snapshot"),
        ("Rows stored", fmt_num(int(counts.sum())), "All tables"),
    ]
)

tab_src, tab_runs, tab_complete, tab_link, tab_dict = st.tabs(
    [
        "Sources",
        "Refresh history & API errors",
        "Completeness & coverage",
        "Identifier linkage",
        "Methodology & dictionaries",
    ]
)

with tab_src:
    for source in ("CDC", "CMS", "ClinicalTrials.gov"):
        st.markdown(f"#### {source}")
        for key, spec in specs.items():
            if spec.source != source:
                continue
            m = meta.loc[key] if key in meta.index else None
            f = fresh.loc[key] if key in fresh.index else None
            last_ok = f["last_success_at"] if f is not None else None
            last_fail = f["last_failure_at"] if f is not None else None
            healthy = isinstance(last_ok, str) and (not isinstance(last_fail, str) or last_fail < last_ok)
            badge = "Loaded" if healthy else ("Last refresh failed" if isinstance(last_fail, str) else "Not loaded")
            icon = (
                ":material/check_circle:"
                if healthy
                else (":material/error:" if isinstance(last_fail, str) else ":material/radio_button_unchecked:")
            )
            with st.container(border=True):
                head, action = st.columns([5, 1])
                head.markdown(
                    f"{icon} **{spec.title}**  \n<span class='hci-badge'>{badge}</span> ID `{spec.dataset_id}` · table `{spec.table}` · {fmt_num(counts.get(spec.table, 0))} rows in table",
                    unsafe_allow_html=True,
                )
                if key != "ctgov_studies" and action.button("Refresh", key=f"dq_refresh_{key}", icon=":material/sync:"):
                    with st.status(f"Refreshing {spec.title}…", expanded=True) as status:
                        result = da.run_dataset_refresh(
                            key, progress=lambda msg: st.write(msg) if not msg.startswith("  page") else None
                        )
                        status.update(
                            label=f"{result.status}: {result.records_loaded:,} rows loaded"
                            if result.status == "success"
                            else f"Failed — existing data kept: {result.message}",
                            state="complete" if result.status == "success" else "error",
                        )
                c1, c2, c3 = st.columns(3)
                c1.markdown(
                    f"**Publisher update:** {str(m['source_updated_at'])[:10] if m is not None and pd.notna(m['source_updated_at']) else 'n/a'}  \n**Last successful refresh:** {str(last_ok)[:16].replace('T', ' ') if isinstance(last_ok, str) else 'never'}"
                )
                c2.markdown(f"**Geography:** {spec.geography}  \n**Period:** {spec.period}")
                c3.markdown(
                    f"[Landing page]({spec.landing_page}) · [Data dictionary]({spec.dictionary_url})  \nAPI: `{spec.api_endpoint}`"
                )
                st.caption(f"Terms: {m['license'] if m is not None and pd.notna(m['license']) else spec.terms}")
    st.markdown("#### Reference & optional sources")
    with st.container(border=True):
        st.markdown(
            f"**{CENSUS_SOURCE['title']}** — {CENSUS_SOURCE['source']}  \n{CENSUS_SOURCE['use']}  \n[TIGERweb]({CENSUS_SOURCE['landing_page']})"
        )
        cached = (
            sorted(p.name for p in da.settings().storage.reference_dir.glob("counties_*.geojson"))
            if da.settings().storage.reference_dir.exists()
            else []
        )
        st.caption(
            f"Cached boundary files: {', '.join(cached) if cached else 'none yet (fetched on first county map view)'}"
        )
    with st.container(border=True):
        status = mimic_status(da.settings())
        st.markdown(
            f"**MIMIC-IV (PhysioNet) — optional import adapter** · {'enabled' if status.enabled else 'disabled'}"
        )
        st.caption(status.message + " MIMIC data never enters the shared database or the AI assistant.")

with tab_runs:
    if runs.empty:
        st.caption("No ingestion runs yet.")
    else:
        view = runs[
            [
                "run_id",
                "dataset_key",
                "status",
                "started_at",
                "finished_at",
                "records_fetched",
                "records_loaded",
                "duplicates_dropped",
                "invalid_dropped",
                "source_updated_at",
                "error_message",
            ]
        ]
        st.dataframe(
            view,
            hide_index=True,
            width="stretch",
            height=360,
            column_config={"error_message": st.column_config.TextColumn("Error", width="large")},
        )
        st.markdown("##### API errors")
        if failed_runs.empty:
            st.success("No failed API calls recorded.", icon=":material/check:")
        else:
            st.dataframe(
                failed_runs[["run_id", "dataset_key", "finished_at", "request_url", "error_message"]],
                hide_index=True,
                width="stretch",
            )
        st.markdown("##### Validation notes from the latest successful run of each dataset")
        latest = runs[runs["status"] == "success"].sort_values("run_id").groupby("dataset_key").tail(1)
        rows = []
        for r in latest.itertuples():
            for issue in json.loads(r.issues or "[]"):
                rows.append({"dataset": r.dataset_key, "run_id": r.run_id, "note": issue})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        export_buttons(view, base_name="ingestion_runs", dataset_keys=list(specs), key="dq_runs_export")

with tab_complete:
    miss = quality.all_missingness(engine)
    miss = miss[miss["rows"] > 0]
    if miss.empty:
        st.caption("No data loaded yet.")
    else:
        miss["field"] = miss["table"] + "." + miss["column"]
        shown = miss.sort_values("missing_pct", ascending=True)
        fig = go.Figure(
            go.Bar(
                x=shown["missing_pct"],
                y=shown["field"],
                orientation="h",
                marker_color=palette.series[0],
                text=[f"{v:.1f}%" for v in shown["missing_pct"]],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{y}<br>%{x:.2f}% missing<extra></extra>",
            )
        )
        fig.update_layout(
            xaxis={"title": "% of rows missing", "range": [0, max(5.0, float(shown["missing_pct"].max()) * 1.25)]},
            yaxis={"title": None, "tickfont": {"size": 9}},
        )
        chart(
            fig,
            key="dq_missing",
            title="Missing values in key fields",
            data=miss[["table", "column", "rows", "missing", "missing_pct"]],
            height=max(420, 18 * len(shown)),
        )
        st.caption(
            "High missingness in quality-measure scores is expected: CMS publishes 'Not Available' when a hospital has too few "
            "cases or did not submit data. Suppressed values stay NULL — they are never filled in."
        )
    st.markdown("##### PLACES state coverage")
    gaps = quality.places_state_gaps(engine)
    if not gaps.empty:
        absent = gaps[gaps["status"] != "complete"]
        c1, c2 = st.columns([1, 2])
        c1.metric(
            "States + DC with every measure", f"{(gaps['status'] == 'complete').sum()} / {len(gaps)}", border=True
        )
        c1.metric("Rows with value outside own 95% CI", fmt_num(quality.ci_violations(engine)), border=True)
        c2.dataframe(absent, hide_index=True, width="stretch", height=260)
        st.caption(
            "Partial states lack optional BRFSS modules (e.g. social needs measures) in this release; the measures are not imputed."
        )

with tab_link:
    for res in quality.identifier_linkage(engine):
        with st.container(border=True):
            st.markdown(f"**{res.name}**  \n`{res.left}` → `{res.right}`")
            st.progress(
                min(1.0, res.match_rate),
                text=f"{res.matched:,} of {res.left_keys:,} keys matched ({100 * res.match_rate:.1f}%)",
            )
            st.caption(res.note)
    unmatched = quality.unmatched_places_counties(engine, 100)
    with st.expander(f"PLACES counties without a same-year Medicare county row ({len(unmatched)} shown, max 100)"):
        st.dataframe(unmatched, hide_index=True, width="stretch")
    st.caption("Joins use validated identifiers (FIPS, CCN) only — never place-name matching.")

with tab_dict:
    for key, spec in specs.items():
        with st.expander(f"{spec.source} · {spec.title}"):
            st.markdown(spec.methodology)
            st.markdown(f"[Official data dictionary / documentation]({spec.dictionary_url})")
            fields = da.data_dictionary(key)
            if fields.empty:
                st.caption(
                    "Field list not published through the API for this dataset — see the official dictionary link."
                )
            else:
                st.dataframe(fields, hide_index=True, width="stretch", height=260)
