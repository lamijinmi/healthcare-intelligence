"""Optional MIMIC-IV import adapter — disabled by default.

MIMIC-IV is a credentialed PhysioNet dataset. This adapter never downloads
anything and never bypasses credentialing: it only reads a copy the user has
already obtained under the PhysioNet data use agreement, and only when both
``HCI_ENABLE_MIMIC=true`` and ``MIMIC_DATA_DIR`` are set.

Data handling rules enforced here:
* outputs are aggregate counts only, with small cells (< 11) suppressed;
* MIMIC data is never written to the shared database and is never exposed to
  the AI assistant (the PhysioNet DUA prohibits sharing with third parties).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from app.config import Settings

SMALL_CELL_THRESHOLD = 11
EXPECTED_FILES = ("hosp/admissions.csv.gz", "hosp/patients.csv.gz")


class MimicDisabledError(RuntimeError):
    """Raised when the adapter is used without explicit, authorized configuration."""


@dataclass(frozen=True, slots=True)
class MimicStatus:
    enabled: bool
    ready: bool
    message: str
    data_dir: Path | None = None
    files_found: tuple[str, ...] = field(default_factory=tuple)


def mimic_status(settings: Settings) -> MimicStatus:
    if not settings.mimic_enabled:
        return MimicStatus(
            enabled=False,
            ready=False,
            message=(
                "Disabled. MIMIC-IV requires PhysioNet credentialed access and a signed data use agreement. "
                "After obtaining access and downloading the files yourself, set HCI_ENABLE_MIMIC=true and "
                "MIMIC_DATA_DIR in .env."
            ),
        )
    data_dir = settings.mimic_data_dir
    if data_dir is None or not data_dir.is_dir():
        return MimicStatus(True, False, "Enabled, but MIMIC_DATA_DIR is not set to an existing folder.", data_dir)
    found = tuple(f for f in EXPECTED_FILES if (data_dir / f).exists())
    missing = [f for f in EXPECTED_FILES if f not in found]
    if missing:
        return MimicStatus(True, False, f"Enabled, but expected files are missing: {missing}", data_dir, found)
    return MimicStatus(True, True, "Ready (local, aggregate-only).", data_dir, found)


def suppress_small_cells(frame: pd.DataFrame, count_col: str = "count") -> pd.DataFrame:
    """Replace counts below the threshold with NULL so rare groups cannot be re-identified."""
    out = frame.copy()
    out[count_col] = out[count_col].astype("Int64").where(out[count_col] >= SMALL_CELL_THRESHOLD)
    return out


def admissions_summary(settings: Settings) -> pd.DataFrame:
    """Aggregate admissions by admission type and anchor-year group (counts only)."""
    status = mimic_status(settings)
    if not status.ready or status.data_dir is None:
        raise MimicDisabledError(status.message)
    admissions = pd.read_csv(status.data_dir / "hosp/admissions.csv.gz", usecols=["subject_id", "admission_type"])
    patients = pd.read_csv(status.data_dir / "hosp/patients.csv.gz", usecols=["subject_id", "anchor_year_group"])
    merged = admissions.merge(patients, on="subject_id", how="left")
    counts = merged.groupby(["anchor_year_group", "admission_type"], dropna=False).size().rename("count").reset_index()
    return suppress_small_cells(counts)
