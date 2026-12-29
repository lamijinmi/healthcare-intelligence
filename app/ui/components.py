"""Reusable page building blocks: headers, citations, KPI tiles, charts with table views, exports."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, datetime
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import data_access as da
from app.ui.theme import style
from services.exports import PdfReport, SourceCitation, build_pdf, to_csv_bytes, to_excel_bytes

_SAFE_NAME = re.compile(r"[^A-Za-z0-9_\-]+")


def inject_css() -> None:
    """Small layout refinements the theme config cannot express."""
    st.markdown(
        """
        <style>
        .hci-kicker {font-size: 0.72rem; letter-spacing: 0.14em; text-transform: uppercase;
                     font-weight: 600; color: var(--primary-color, #0f6e66); margin-bottom: -0.35rem;}
        .hci-lede {font-size: 1.02rem; line-height: 1.55; max-width: 62rem; opacity: 0.86; margin-top: -0.2rem;}
        .hci-source {font-size: 0.78rem; line-height: 1.45; opacity: 0.78; margin-top: -0.4rem;}
        .hci-source a {text-decoration: underline; text-underline-offset: 2px;}
        .hci-badge {display: inline-block; font-size: 0.7rem; font-weight: 600; letter-spacing: 0.04em;
                    padding: 0.08rem 0.45rem; border-radius: 999px; border: 1px solid currentColor;
                    opacity: 0.85; margin-right: 0.35rem; text-transform: uppercase;}
        div[data-testid="stMetricValue"] {font-variant-numeric: proportional-nums;}
        div[data-testid="stMetricLabel"] p {font-size: 0.8rem; letter-spacing: 0.02em;}
        </style>
        """,
        unsafe_allow_html=True,
    )


def page_header(kicker: str, title: str, lede: str) -> None:
    st.markdown(f'<div class="hci-kicker">{escape(kicker)}</div>', unsafe_allow_html=True)
    st.title(title, anchor=False)
    st.markdown(f'<p class="hci-lede">{escape(lede)}</p>', unsafe_allow_html=True)


def _short_date(value: object) -> str:
    if not isinstance(value, str) or not value:
        return "n/a"
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except ValueError:
        return value[:10]


def citations(*dataset_keys: str) -> list[SourceCitation]:
    specs = da.specs()
    meta = da.dataset_metadata().set_index("dataset_key") if not da.dataset_metadata().empty else pd.DataFrame()
    out = []
    for key in dataset_keys:
        spec = specs[key]
        retrieved = _short_date(meta.at[key, "retrieved_at"]) if key in meta.index else "not yet retrieved"
        out.append(SourceCitation(spec.title, spec.dataset_id, spec.landing_page, spec.period, retrieved))
    return out


def source_note(*dataset_keys: str, note: str = "") -> None:
    """Citation line under a visualization: dataset, ID, period, retrieval date, link."""
    specs = da.specs()
    meta = da.dataset_metadata()
    meta = meta.set_index("dataset_key") if not meta.empty else meta
    parts = []
    for key in dataset_keys:
        spec = specs[key]
        retrieved = _short_date(meta.at[key, "retrieved_at"]) if key in meta.index else "not yet retrieved"
        updated = _short_date(meta.at[key, "source_updated_at"]) if key in meta.index else "n/a"
        parts.append(
            f'Source: <a href="{escape(spec.landing_page, quote=True)}" target="_blank" rel="noopener">'
            f"{escape(spec.source)} — {escape(spec.title)}</a> (ID <code>{escape(spec.dataset_id)}</code>; "
            f"publisher update {escape(updated)}; retrieved {escape(retrieved)})."
        )
    if note:
        parts.append(escape(note))
    st.markdown(f'<p class="hci-source">{" ".join(parts)}</p>', unsafe_allow_html=True)


def kpis(items: Sequence[tuple[str, str, str | None] | tuple[str, str, str | None, str | None]]) -> None:
    """Row of stat tiles: (label, value, help[, comparison]).

    Comparisons render in neutral ink: "higher" is not inherently good or bad
    for prevalence, spending or utilization.
    """
    cols = st.columns(len(items))
    for col, item in zip(cols, items, strict=True):
        label, value, help_text = item[0], item[1], item[2]
        comparison = item[3] if len(item) > 3 else None
        col.metric(label, value, delta=comparison, delta_color="off", help=help_text, border=True)


def chart(
    fig: go.Figure,
    *,
    key: str,
    data: pd.DataFrame | None = None,
    height: int = 380,
    title: str | None = None,
    alt: str | None = None,
) -> None:
    """Render a themed Plotly chart with its table-view twin (accessibility relief)."""
    style(fig, height=height, title=title)
    st.plotly_chart(
        fig,
        theme=None,
        key=key,
        config={"displaylogo": False, "modeBarButtonsToRemove": ["lasso2d", "select2d"], "responsive": True},
        alt=alt or title,
    )
    if data is not None and not data.empty:
        with st.expander("View data", expanded=False):
            st.dataframe(data, hide_index=True, width="stretch")


def empty_state(message: str, hint: str = "") -> None:
    st.info(message + (f"\n\n{hint}" if hint else ""), icon=":material/info:")


def fmt_pct(value: object, digits: int = 1) -> str:
    return "—" if value is None or pd.isna(value) else f"{float(value):.{digits}f}%"


def fmt_num(value: object, digits: int = 0) -> str:
    return "—" if value is None or pd.isna(value) else f"{float(value):,.{digits}f}"


def fmt_money(value: object) -> str:
    return "—" if value is None or pd.isna(value) else f"${float(value):,.0f}"


def export_buttons(
    frame: pd.DataFrame,
    *,
    base_name: str,
    dataset_keys: Sequence[str],
    notes: Sequence[str] = (),
    pdf: PdfReport | None = None,
    key: str,
) -> None:
    """CSV / Excel / PDF downloads, each carrying source provenance."""
    if frame is None or frame.empty:
        return
    stamp = datetime.now(tz=UTC).strftime("%Y%m%d")
    name = _SAFE_NAME.sub("_", base_name).strip("_") or "export"
    sources = citations(*dataset_keys)
    cols = st.columns([1, 1, 1, 3])
    cols[0].download_button(
        "CSV",
        to_csv_bytes(frame),
        file_name=f"{name}_{stamp}.csv",
        mime="text/csv",
        key=f"{key}_csv",
        icon=":material/download:",
        on_click="ignore",
    )
    cols[1].download_button(
        "Excel",
        to_excel_bytes({"data": frame}, sources, notes),
        file_name=f"{name}_{stamp}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key=f"{key}_xlsx",
        icon=":material/table_view:",
        on_click="ignore",
    )
    if pdf is not None:
        pdf.sources = pdf.sources or sources
        pdf.notes = [*pdf.notes, *notes]
        cols[2].download_button(
            "PDF report",
            build_pdf(pdf),
            file_name=f"{name}_{stamp}.pdf",
            mime="application/pdf",
            key=f"{key}_pdf",
            icon=":material/picture_as_pdf:",
            on_click="ignore",
        )
