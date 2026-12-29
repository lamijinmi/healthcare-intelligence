"""Shared API plumbing: app state access, response envelope, caching, error mapping."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pandas as pd
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import Engine

from app.config import Settings
from services.registry import DatasetSpec


@dataclass(slots=True)
class ApiState:
    settings: Settings
    engine: Engine
    specs: dict[str, DatasetSpec]
    cache: TtlCache
    jobs: dict[str, dict[str, Any]] = field(default_factory=dict)
    refresh_lock: threading.Lock = field(default_factory=threading.Lock)
    # A model keeps every core busy for seconds, so more than two at once would time out together.
    lab_slots: threading.Semaphore = field(default_factory=lambda: threading.BoundedSemaphore(2))
    # A full-size spreadsheet takes about 85 MB while it is built.
    export_slots: threading.Semaphore = field(default_factory=lambda: threading.BoundedSemaphore(3))


class TtlCache:
    """Tiny in-process cache for read endpoints; cleared after every data refresh."""

    def __init__(self, ttl_seconds: float = 900.0, max_entries: int = 256) -> None:
        self.ttl = ttl_seconds
        self.max_entries = max_entries
        self._store: dict[tuple, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get_or_set(self, key: tuple, factory: Callable[[], Any]) -> Any:
        now = time.monotonic()
        with self._lock:
            hit = self._store.get(key)
            if hit and now - hit[0] < self.ttl:
                return hit[1]
        value = factory()
        with self._lock:
            self._store.pop(key, None)
            while len(self._store) >= self.max_entries:
                self._store.pop(next(iter(self._store)))  # the oldest
            self._store[key] = (now, value)
        return value

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


def state(request: Request) -> ApiState:
    return request.app.state.hci


def records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """DataFrame -> JSON-safe records (NaN -> null, numpy scalars -> Python)."""
    if frame is None or frame.empty:
        return []
    return json.loads(frame.to_json(orient="records", date_format="iso"))


def envelope(data: Any, **meta: Any) -> dict[str, Any]:
    return {"data": data, "meta": meta}


def cached_json(api: ApiState, key: tuple, build: Callable[[], dict[str, Any]]) -> Response:
    """Keeps the finished bytes, because turning thousands of rows into JSON costs more than reading them."""
    body = api.cache.get_or_set(key, lambda: JSONResponse(build()).body)
    return Response(body, media_type="application/json")


def provenance(api: ApiState, *keys: str) -> list[dict[str, Any]]:
    """Dataset citation records for a response (title, ID, period, URLs, update/retrieval dates)."""
    from data.repository import dataset_metadata

    meta = api.cache.get_or_set(("dataset_metadata",), lambda: dataset_metadata(api.engine))
    meta = meta.set_index("dataset_key") if not meta.empty else meta
    out = []
    for key in keys:
        spec = api.specs[key]
        row = meta.loc[key] if key in meta.index else None
        out.append(
            {
                "key": key,
                "source": spec.source,
                "title": spec.title,
                "dataset_id": spec.dataset_id,
                "period": spec.period,
                "landing_page": spec.landing_page,
                "dictionary_url": spec.dictionary_url,
                "source_updated_at": None if row is None else row["source_updated_at"],
                "retrieved_at": None if row is None else row["retrieved_at"],
            }
        )
    return out
