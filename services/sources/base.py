"""Shared types for source adapters."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime

from services.http import ApiError


@dataclass(frozen=True, slots=True)
class ColumnInfo:
    field: str
    label: str
    dtype: str = ""
    description: str = ""


@dataclass(frozen=True, slots=True)
class SourceMetadata:
    """Publisher-side facts about a dataset, captured at retrieval time."""

    dataset_id: str
    title: str
    source_updated_at: str | None = None
    landing_page: str | None = None
    dictionary_url: str | None = None
    license: str | None = None
    description: str | None = None
    columns: tuple[ColumnInfo, ...] = field(default_factory=tuple)


MAX_PAGES = 5_000


class PageGuard:
    """Stops runaway pagination: a page ceiling plus detection of an API repeating the same page."""

    def __init__(self, url: str, max_pages: int = MAX_PAGES) -> None:
        self.url = url
        self.max_pages = max_pages
        self.pages = 0
        self._last: tuple[int, str, str] | None = None

    def check(self, rows: list[dict]) -> None:
        self.pages += 1
        if self.pages > self.max_pages:
            raise ApiError(f"Pagination exceeded {self.max_pages} pages; aborting", url=self.url)
        fingerprint = (
            len(rows),
            json.dumps(rows[0], sort_keys=True, default=str)[:500] if rows else "",
            json.dumps(rows[-1], sort_keys=True, default=str)[:500] if rows else "",
        )
        if fingerprint == self._last:
            raise ApiError("API returned the same page twice (offset ignored?); aborting", url=self.url)
        self._last = fingerprint


def epoch_to_iso(value: object) -> str | None:
    """Unix epoch seconds -> ISO-8601 UTC string."""
    try:
        seconds = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    return datetime.fromtimestamp(seconds, tz=UTC).isoformat(timespec="seconds")


def utc_now_iso() -> str:
    return datetime.now(tz=UTC).isoformat(timespec="seconds")
