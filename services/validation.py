"""Record-level validation and normalization helpers shared by every source.

Rules, adapted from K-Dense's guides to statistics and data exploration:
* never impute: missing, suppressed, and "Not Available" values become NULL
  and are counted, not filled;
* outliers are flagged, never dropped;
* duplicates are dropped only on the dataset's natural key, and counted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd

# Tokens publishers use for "no numeric value". Kept distinct from true zeros.
MISSING_TOKENS = frozenset(
    {"", "not available", "not applicable", "n/a", "na", "none", "null", "*", "--", "-", "too few to report"}
)

_PARTIAL_DATE_RE = re.compile(r"^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?$")


@dataclass(slots=True)
class ValidationReport:
    """Summary of what a cleaning step kept, dropped, and why."""

    dataset_key: str
    rows_in: int = 0
    rows_out: int = 0
    duplicates_dropped: int = 0
    invalid_dropped: int = 0
    issues: list[str] = field(default_factory=list)

    def note(self, message: str) -> None:
        self.issues.append(message)

    def as_dict(self) -> dict[str, object]:
        return {
            "dataset_key": self.dataset_key,
            "rows_in": self.rows_in,
            "rows_out": self.rows_out,
            "duplicates_dropped": self.duplicates_dropped,
            "invalid_dropped": self.invalid_dropped,
            "issues": list(self.issues),
        }


def to_numeric(series: pd.Series) -> pd.Series:
    """Coerce to float; publisher missing-value tokens and junk become NaN."""
    as_text = series.astype("string").str.strip()
    cleaned = as_text.where(~as_text.str.lower().isin(MISSING_TOKENS))
    cleaned = cleaned.str.replace(",", "", regex=False).str.rstrip("%")
    return pd.to_numeric(cleaned, errors="coerce").astype("float64")


def count_unparseable(original: pd.Series, parsed: pd.Series) -> int:
    """Values that were present and not a missing token, yet failed to parse."""
    text = original.astype("string").str.strip().str.lower()
    present = text.notna() & ~text.isin(MISSING_TOKENS)
    return int((present & parsed.isna()).sum())


def to_int(series: pd.Series) -> pd.Series:
    return to_numeric(series).round().astype("Int64")


def clean_text(series: pd.Series) -> pd.Series:
    text = series.astype("string").str.strip()
    return text.where(text != "")


def parse_us_date(value: object) -> str | None:
    """'04/01/2023' -> '2023-04-01'. Returns None for blanks or bad dates."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def parse_partial_date(value: object) -> tuple[str | None, int | None]:
    """ClinicalTrials.gov dates may be 'YYYY', 'YYYY-MM' or 'YYYY-MM-DD'.

    Returns the original (validated) text and the year, or (None, None).
    """
    if value is None:
        return None, None
    text = str(value).strip()
    match = _PARTIAL_DATE_RE.match(text)
    if not match:
        return None, None
    year = int(match.group(1))
    month = int(match.group(2)) if match.group(2) else 1
    day = int(match.group(3)) if match.group(3) else 1
    try:
        datetime(year, month, day)
    except ValueError:
        return None, None
    if not 1900 <= year <= 2100:
        return None, None
    return text, year


def drop_duplicate_keys(df: pd.DataFrame, keys: list[str], report: ValidationReport) -> pd.DataFrame:
    """Keep the first row per natural key; record how many were dropped."""
    dupes = df.duplicated(subset=keys, keep="first")
    count = int(dupes.sum())
    if count:
        conflicting = df[df.duplicated(subset=keys, keep=False)].drop_duplicates().duplicated(subset=keys).sum()
        report.duplicates_dropped += count
        report.note(f"{count} duplicate rows on key {keys} dropped ({int(conflicting)} had conflicting values)")
    return df.loc[~dupes].reset_index(drop=True)


def drop_invalid(df: pd.DataFrame, mask: pd.Series, reason: str, report: ValidationReport) -> pd.DataFrame:
    """Drop rows where ``mask`` is True, recording the reason."""
    count = int(mask.sum())
    if count:
        report.invalid_dropped += count
        report.note(f"{count} rows dropped: {reason}")
    return df.loc[~mask].reset_index(drop=True)


def flag_out_of_range(series: pd.Series, low: float, high: float) -> pd.Series:
    """Boolean mask of values outside [low, high] (NaN is not flagged)."""
    return series.notna() & ((series < low) | (series > high))


def as_frame(records: list[dict] | pd.DataFrame) -> pd.DataFrame:
    """Accept raw API records or an already-concatenated page frame."""
    return records if isinstance(records, pd.DataFrame) else pd.DataFrame.from_records(records)


def require_columns(records: list[dict] | pd.DataFrame, required: set[str], dataset_key: str) -> None:
    """Schema check on raw API records before any transformation."""
    if isinstance(records, pd.DataFrame):
        seen = set(records.columns)
    else:
        if not records:
            return
        seen = set()
        for record in records[:200]:
            seen.update(record.keys())
    missing = required - seen
    if missing:
        raise SchemaError(f"{dataset_key}: API response is missing expected fields {sorted(missing)}")


class SchemaError(ValueError):
    """The upstream schema no longer matches what this pipeline expects."""
