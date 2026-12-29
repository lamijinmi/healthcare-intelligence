"""CSV, Excel and PDF exports. Every export carries its source provenance."""

from __future__ import annotations

import io
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pandas as pd
from fpdf import FPDF, XPos, YPos

DISCLAIMER = (
    "Aggregated public data from U.S. government sources. Statistics describe populations or facilities, "
    "not individual patients. Exploratory analyses are associational and not clinically validated."
)
MAX_PDF_ROWS = 60
_PUNCT = {
    "–": "-",
    "—": "-",
    "‘": "'",
    "’": "'",
    "“": '"',
    "”": '"',
    "≥": ">=",
    "≤": "<=",
    " ": " ",
    "…": "...",
    "•": "-",
}


@dataclass(frozen=True, slots=True)
class SourceCitation:
    title: str
    dataset_id: str
    url: str
    period: str = ""
    retrieved_at: str = ""

    def as_row(self) -> dict[str, str]:
        return {
            "title": self.title,
            "dataset_id": self.dataset_id,
            "url": self.url,
            "period": self.period,
            "retrieved_at": self.retrieved_at,
        }


@dataclass(slots=True)
class BarChart:
    title: str
    labels: list[str]
    values: list[float]
    unit: str = ""


@dataclass(slots=True)
class PdfReport:
    title: str
    subtitle: str = ""
    filters: dict[str, str] = field(default_factory=dict)
    kpis: list[tuple[str, str]] = field(default_factory=list)
    chart: BarChart | None = None
    table: pd.DataFrame | None = None
    table_title: str = "Data"
    sources: list[SourceCitation] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _as_text(value: object) -> object:
    return f"'{value}" if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES) else value


def neutralize_formulas(frame: pd.DataFrame) -> pd.DataFrame:
    """Prefix column names and text cells that a spreadsheet would execute as a formula (CSV/formula injection).

    Upstream text (sponsor names, titles, facility names) is untrusted; a value such as
    '=HYPERLINK(...)' must open as text. Numeric columns are untouched.
    """
    out = frame.rename(columns=_as_text)
    for col in out.columns:
        if out[col].dtype == object or pd.api.types.is_string_dtype(out[col]):
            out[col] = out[col].map(_as_text)
    return out


def to_csv_bytes(frame: pd.DataFrame) -> bytes:
    """UTF-8 with BOM so Excel on Windows opens accented names correctly."""
    return neutralize_formulas(frame).to_csv(index=False).encode("utf-8-sig")


def to_excel_bytes(
    sheets: dict[str, pd.DataFrame], sources: Sequence[SourceCitation], notes: Sequence[str] = ()
) -> bytes:
    """Workbook with one sheet per frame plus 'sources' and 'notes' sheets."""
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for name, raw in sheets.items():
            frame = neutralize_formulas(raw)
            safe = "".join(ch for ch in name if ch not in "[]:*?/\\")[:31] or "data"
            frame.to_excel(writer, sheet_name=safe, index=False)
            _autosize(writer.sheets[safe], frame)
        src = neutralize_formulas(pd.DataFrame([s.as_row() for s in sources]))
        src.to_excel(writer, sheet_name="sources", index=False)
        _autosize(writer.sheets["sources"], src)
        notes_frame = pd.DataFrame(
            {"note": [*notes, DISCLAIMER, f"Generated {datetime.now(tz=UTC):%Y-%m-%d %H:%M UTC}"]}
        )
        notes_frame.to_excel(writer, sheet_name="notes", index=False)
        _autosize(writer.sheets["notes"], notes_frame)
    return buffer.getvalue()


def _autosize(sheet: object, frame: pd.DataFrame) -> None:
    for idx, col in enumerate(frame.columns, start=1):
        # pandas 3 keeps NaN as missing under astype(str), so stringify explicitly.
        sample = ["" if pd.isna(v) else str(v) for v in frame[col].head(200)]
        width = min(60, max([len(str(col)), *(len(v) for v in sample)]) + 2)
        letter = sheet.cell(row=1, column=idx).column_letter  # type: ignore[attr-defined]
        sheet.column_dimensions[letter].width = width  # type: ignore[attr-defined]


def latin1(text: object) -> str:
    """Core PDF fonts are Latin-1 only: map typographic punctuation, transliterate the rest."""
    value = "" if text is None or (isinstance(text, float) and pd.isna(text)) else str(text)
    for src, dst in _PUNCT.items():
        value = value.replace(src, dst)
    try:
        value.encode("latin-1")
        return value
    except UnicodeEncodeError:
        normalized = unicodedata.normalize("NFKD", value)
        return normalized.encode("latin-1", "ignore").decode("latin-1")


class _Pdf(FPDF):
    report_title = ""

    def header(self) -> None:
        self.set_font("Helvetica", "B", 8)
        self.set_text_color(90, 100, 110)
        self.cell(0, 6, latin1(f"Healthcare Intelligence | {self.report_title}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_draw_color(15, 118, 110)
        self.set_line_width(0.4)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(3)

    def footer(self) -> None:
        self.set_y(-14)
        self.set_font("Helvetica", "", 7)
        self.set_text_color(110, 110, 110)
        self.multi_cell(0, 3.5, latin1(f"{DISCLAIMER}  Page {self.page_no()}/{{nb}}"), align="C")


def _format_cell(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if isinstance(value, float):
        return f"{value:,.2f}" if abs(value) < 1e6 else f"{value:,.0f}"
    text = latin1(value)
    return text if len(text) <= 48 else text[:45] + "..."


def build_pdf(report: PdfReport) -> bytes:
    pdf = _Pdf(orientation="P", unit="mm", format="Letter")
    pdf.report_title = report.title
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    width = pdf.w - pdf.l_margin - pdf.r_margin

    pdf.set_text_color(16, 32, 48)
    pdf.set_font("Helvetica", "B", 18)
    pdf.multi_cell(0, 9, latin1(report.title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(80, 90, 100)
    subtitle = report.subtitle or f"Generated {datetime.now(tz=UTC):%Y-%m-%d %H:%M UTC}"
    pdf.multi_cell(0, 5, latin1(subtitle), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)

    if report.filters:
        _heading(pdf, "Selection")
        pdf.set_font("Helvetica", "", 9)
        for key, value in report.filters.items():
            pdf.multi_cell(0, 5, latin1(f"{key}: {value}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1)

    if report.kpis:
        _heading(pdf, "Key figures")
        col_w = width / min(4, len(report.kpis))
        for start in range(0, len(report.kpis), 4):
            row = report.kpis[start : start + 4]
            y = pdf.get_y()
            for i, (label, value) in enumerate(row):
                x = pdf.l_margin + i * col_w
                pdf.set_fill_color(236, 245, 243)
                pdf.rect(x + 1, y, col_w - 2, 16, style="F")
                pdf.set_xy(x + 3, y + 2)
                pdf.set_font("Helvetica", "B", 12)
                pdf.set_text_color(15, 90, 84)
                pdf.cell(col_w - 6, 6, latin1(value))
                pdf.set_xy(x + 3, y + 9)
                pdf.set_font("Helvetica", "", 7.5)
                pdf.set_text_color(70, 80, 90)
                pdf.cell(col_w - 6, 5, latin1(label)[:60])
            pdf.set_y(y + 19)

    if report.chart and report.chart.values:
        _bar_chart(pdf, report.chart, width)

    if report.table is not None and not report.table.empty:
        _heading(pdf, report.table_title)
        _table(pdf, report.table.head(MAX_PDF_ROWS), width)
        if len(report.table) > MAX_PDF_ROWS:
            pdf.set_font("Helvetica", "I", 8)
            pdf.cell(
                0,
                5,
                latin1(f"Showing first {MAX_PDF_ROWS} of {len(report.table):,} rows; full data in CSV/Excel export."),
                new_x=XPos.LMARGIN,
                new_y=YPos.NEXT,
            )

    if report.notes:
        _heading(pdf, "Notes and limitations")
        pdf.set_font("Helvetica", "", 8.5)
        for note in report.notes:
            pdf.multi_cell(0, 4.5, latin1(f"- {note}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    if report.sources:
        _heading(pdf, "Sources")
        pdf.set_font("Helvetica", "", 8.5)
        for src in report.sources:
            text = f"{src.title} (ID {src.dataset_id})"
            if src.period:
                text += f" | Period: {src.period}"
            if src.retrieved_at:
                text += f" | Retrieved: {src.retrieved_at}"
            pdf.multi_cell(0, 4.5, latin1(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.set_text_color(15, 118, 110)
            pdf.multi_cell(0, 4.5, latin1(src.url), new_x=XPos.LMARGIN, new_y=YPos.NEXT, link=src.url)
            pdf.set_text_color(40, 40, 40)
            pdf.ln(1)
    return bytes(pdf.output())


def _heading(pdf: FPDF, text: str) -> None:
    pdf.ln(1)
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(15, 90, 84)
    pdf.cell(0, 7, latin1(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(40, 40, 40)


def _bar_chart(pdf: FPDF, chart: BarChart, width: float) -> None:
    """Horizontal bar chart drawn with PDF primitives (no image dependencies)."""
    _heading(pdf, chart.title)
    labels = [latin1(lbl)[:38] for lbl in chart.labels[:15]]
    values = [float(v) for v in chart.values[:15]]
    peak = max((abs(v) for v in values), default=0) or 1
    label_w, bar_area, row_h = 62.0, width - 62.0 - 22.0, 5.2
    pdf.set_font("Helvetica", "", 7.5)
    for label, value in zip(labels, values, strict=True):
        y = pdf.get_y()
        pdf.set_text_color(50, 60, 70)
        pdf.set_xy(pdf.l_margin, y)
        pdf.cell(label_w - 2, row_h, label, align="R")
        bar_w = max(0.5, bar_area * abs(value) / peak)
        pdf.set_fill_color(15, 118, 110)
        pdf.rect(pdf.l_margin + label_w, y + 0.9, bar_w, row_h - 1.8, style="F")
        pdf.set_xy(pdf.l_margin + label_w + bar_w + 1.5, y)
        pdf.cell(20, row_h, f"{value:,.1f}{chart.unit}")
        pdf.set_y(y + row_h)
    pdf.ln(2)


def _table(pdf: FPDF, frame: pd.DataFrame, width: float) -> None:
    cols = list(frame.columns)[:7]
    pdf.set_font("Helvetica", "", 7)
    with pdf.table(
        width=width,
        line_height=4,
        text_align="LEFT",
        borders_layout="HORIZONTAL_LINES",
        first_row_as_headings=True,
    ) as table:
        header = table.row()
        for col in cols:
            header.cell(latin1(col))
        for record in frame[cols].itertuples(index=False):
            row = table.row()
            for value in record:
                row.cell(_format_cell(value))
