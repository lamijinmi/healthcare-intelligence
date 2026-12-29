"""Chart theme: Plotly templates built from the validated dataviz reference palette.

Light and dark are each *selected* (stepped for their own surface), not an
automatic inversion. Palette validation (both modes pass all hard checks; the
light-mode contrast WARN is relieved by the table view under every chart):
    node dataviz/scripts/validate_palette.js "<light hexes>" --mode light --surface "#fbfaf7"
    node dataviz/scripts/validate_palette.js "<dark hexes>"  --mode dark  --surface "#171a1d"
"""

from __future__ import annotations

from dataclasses import dataclass

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

FONT_FAMILY = "Public Sans, system-ui, -apple-system, Segoe UI, sans-serif"


@dataclass(frozen=True, slots=True)
class ChartPalette:
    mode: str
    series: tuple[str, ...]
    sequential: tuple[str, ...]  # light -> dark on light surfaces ("near zero recedes")
    diverging: tuple[str, str, str]  # negative pole, neutral midpoint, positive pole
    ink: str
    ink_secondary: str
    muted: str
    grid: str
    axis: str
    surface: str
    status_good: str = "#0ca30c"
    status_warning: str = "#fab219"
    status_serious: str = "#ec835a"
    status_critical: str = "#d03b3b"
    neutral_mark: str = "#a9a69c"


LIGHT = ChartPalette(
    mode="light",
    series=("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"),
    sequential=(
        "#cde2fb",
        "#b7d3f6",
        "#9ec5f4",
        "#86b6ef",
        "#6da7ec",
        "#5598e7",
        "#3987e5",
        "#2a78d6",
        "#256abf",
        "#1c5cab",
        "#184f95",
        "#104281",
        "#0d366b",
    ),
    diverging=("#2a78d6", "#f0efec", "#e34948"),
    ink="#14212b",
    ink_secondary="#52514e",
    muted="#7d7a73",
    grid="#e6e3da",
    axis="#c3c2b7",
    surface="#fbfaf7",
)

DARK = ChartPalette(
    mode="dark",
    series=("#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9", "#e66767"),
    sequential=(
        "#0d366b",
        "#104281",
        "#184f95",
        "#1c5cab",
        "#256abf",
        "#2a78d6",
        "#3987e5",
        "#5598e7",
        "#6da7ec",
        "#86b6ef",
        "#9ec5f4",
        "#b7d3f6",
        "#cde2fb",
    ),
    diverging=("#3987e5", "#383835", "#e66767"),
    ink="#ecebe6",
    ink_secondary="#c3c2b7",
    muted="#8f8c84",
    grid="#262a2f",
    axis="#3a3f45",
    surface="#171a1d",
    neutral_mark="#5d5a54",
)


def current_palette() -> ChartPalette:
    """Pick the palette for the viewer's active Streamlit theme (light by default)."""
    try:
        mode = st.context.theme.type
    except Exception:  # noqa: BLE001 — outside a script run (tests) there is no context
        mode = None
    return DARK if mode == "dark" else LIGHT


def _template(p: ChartPalette) -> go.layout.Template:
    axis = {
        "showgrid": True,
        "gridcolor": p.grid,
        "gridwidth": 1,
        "zeroline": False,
        "showline": True,
        "linecolor": p.axis,
        "linewidth": 1,
        "ticks": "outside",
        "tickcolor": p.axis,
        "ticklen": 4,
        "tickfont": {"color": p.muted, "size": 11},
        "title": {"font": {"color": p.ink_secondary, "size": 12}, "standoff": 8},
        "automargin": True,
    }
    return go.layout.Template(
        layout={
            "font": {"family": FONT_FAMILY, "color": p.ink, "size": 12},
            "colorway": list(p.series),
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
            "title": {
                "font": {"size": 14, "color": p.ink},
                "x": 0,
                "xanchor": "left",
                "xref": "paper",
                "y": 0.985,
                "yref": "container",
                "yanchor": "top",
            },
            "xaxis": axis,
            "yaxis": {**axis, "showline": False, "ticks": ""},
            "legend": {
                "orientation": "h",
                "yanchor": "bottom",
                "y": 1.02,
                "xanchor": "left",
                "x": 0,
                "font": {"color": p.ink_secondary, "size": 11},
                "bgcolor": "rgba(0,0,0,0)",
                "title": {"text": ""},
            },
            "hoverlabel": {
                "bgcolor": p.surface,
                "bordercolor": p.axis,
                "font": {"family": FONT_FAMILY, "color": p.ink, "size": 12},
                "align": "left",
            },
            "hovermode": "closest",
            "margin": {"l": 8, "r": 16, "t": 64, "b": 8},
            "bargap": 0.28,
            "bargroupgap": 0.08,
            "coloraxis": {
                "colorscale": [[i / (len(p.sequential) - 1), c] for i, c in enumerate(p.sequential)],
                "colorbar": {
                    "outlinewidth": 0,
                    "thickness": 10,
                    "len": 0.7,
                    "tickfont": {"color": p.muted, "size": 10},
                    "title": {"font": {"color": p.ink_secondary, "size": 11}},
                },
            },
            "geo": {
                "bgcolor": "rgba(0,0,0,0)",
                "lakecolor": "rgba(0,0,0,0)",
                "landcolor": p.grid,
                "subunitcolor": p.surface,
                "showlakes": False,
                "showframe": False,
            },
        },
        data={
            "bar": [go.Bar(marker={"line": {"width": 0}, "cornerradius": 3})],
            "scatter": [go.Scatter(line={"width": 2}, marker={"size": 8, "line": {"width": 1.5, "color": p.surface}})],
            "box": [go.Box(line={"width": 1.5}, marker={"size": 4})],
            "histogram": [go.Histogram(marker={"line": {"width": 1, "color": p.surface}})],
        },
    )


def template_name(p: ChartPalette | None = None) -> str:
    p = p or current_palette()
    name = f"hci_{p.mode}"
    if name not in pio.templates:
        pio.templates[name] = _template(p)
    return name


def style(fig: go.Figure, *, height: int = 380, title: str | None = None) -> go.Figure:
    """Apply the active template and a consistent height (axis band included)."""
    fig.update_layout(template=template_name(), height=height)
    if title is not None:
        fig.update_layout(title={"text": title})
    return fig


def sequential_scale(p: ChartPalette | None = None) -> list[list[float | str]]:
    p = p or current_palette()
    return [[i / (len(p.sequential) - 1), c] for i, c in enumerate(p.sequential)]


def diverging_scale(p: ChartPalette | None = None) -> list[list[float | str]]:
    p = p or current_palette()
    neg, mid, pos = p.diverging
    return [[0.0, neg], [0.5, mid], [1.0, pos]]


def comparison_colors(p: ChartPalette | None = None) -> dict[str, str]:
    """CMS 'compared to national' categories mapped to reserved status colors (always shown with labels)."""
    p = p or current_palette()
    return {
        "Better Than the National Rate": p.status_good,
        "Better than the National Value": p.status_good,
        "No Different Than the National Rate": p.neutral_mark,
        "No Different than the National Value": p.neutral_mark,
        "Worse Than the National Rate": p.status_critical,
        "Worse than the National Value": p.status_critical,
        "Worse Than the National Value": p.status_critical,
        "Better Than the National Value": p.status_good,
        "No Different Than the National Value": p.neutral_mark,
        "Better than expected": p.status_good,
        "Worse than expected": p.status_critical,
        "No Different than expected": p.neutral_mark,
        "Number of cases too small": p.grid,
        "Number of Cases Too Small": p.grid,
        "Not Available": p.grid,
        "Not reported": p.grid,
    }
