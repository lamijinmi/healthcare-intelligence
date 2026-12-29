"""Resilient HTTP client shared by every public-data source.

Adds timeouts, bounded retries with exponential backoff (honouring
Retry-After), and a per-host politeness delay. Upstream failures surface as
``ApiError`` so callers can record them instead of crashing the app.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.config import HttpConfig

log = logging.getLogger(__name__)

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
MAX_REDIRECTS = 3
QueryParams = Mapping[str, Any] | Sequence[tuple[str, Any]] | None


class ApiError(RuntimeError):
    """An upstream API could not be reached or returned an unusable response."""

    def __init__(self, message: str, *, url: str, status: int | None = None) -> None:
        super().__init__(message)
        self.url = url
        self.status = status


@dataclass(frozen=True, slots=True)
class ApiResponse:
    data: Any
    url: str
    status: int
    elapsed_s: float


DEFAULT_HTTP = HttpConfig(
    timeout_seconds=60.0,
    max_retries=4,
    backoff_base_seconds=1.0,
    backoff_max_seconds=30.0,
    min_interval_seconds=0.25,
    user_agent="HealthcareIntelligence/1.0 (public-health analytics; non-commercial research)",
)


class ApiClient:
    """Thin wrapper over ``httpx.Client`` with retry and rate-limit policy."""

    def __init__(
        self,
        config: HttpConfig = DEFAULT_HTTP,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._sleep = sleep
        self._clock = clock
        self._last_request_at: dict[str, float] = {}
        self._lock = threading.Lock()
        self._transport = transport

    @cached_property
    def _client(self) -> httpx.Client:
        """Opened by the first request, because loading certificates takes about half a second."""
        return httpx.Client(
            timeout=httpx.Timeout(self._config.timeout_seconds),
            headers={"User-Agent": self._config.user_agent, "Accept": "application/json"},
            transport=self._transport,
            # Redirects are followed manually, same host only, so headers such as the
            # Socrata app token are never forwarded to a different host.
            follow_redirects=False,
        )

    def close(self) -> None:
        if "_client" in vars(self):
            self._client.close()

    def __enter__(self) -> ApiClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _throttle(self, host: str) -> None:
        with self._lock:
            last = self._last_request_at.get(host)
            now = self._clock()
            if last is not None:
                wait = self._config.min_interval_seconds - (now - last)
                if wait > 0:
                    self._sleep(wait)
            self._last_request_at[host] = self._clock()

    def _backoff(self, attempt: int, retry_after: str | None) -> float:
        if retry_after:
            try:
                seconds = float(retry_after)
            except ValueError:
                seconds = float("nan")  # HTTP-date form; fall back to exponential backoff
            if math.isfinite(seconds):
                return min(max(0.0, seconds), self._config.backoff_max_seconds)
        return min(self._config.backoff_base_seconds * (2**attempt), self._config.backoff_max_seconds)

    def _get_same_host(self, url: str, params: QueryParams, headers: Mapping[str, str] | None) -> httpx.Response:
        """GET following at most MAX_REDIRECTS redirects that stay on the original host."""
        origin = urlsplit(url)
        response = self._client.get(url, params=params, headers=headers)
        for _ in range(MAX_REDIRECTS):
            if not response.is_redirect:
                return response
            target = response.url.join(response.headers.get("Location", ""))
            downgrade = origin.scheme == "https" and target.scheme != "https"
            if target.host != origin.hostname or downgrade:
                raise ApiError(f"Refusing redirect from {origin.netloc} to another host or scheme: {target}", url=url)
            response = self._client.get(target, headers=headers)
        host = origin.netloc
        if response.is_redirect:
            raise ApiError(f"Too many redirects from {host}", url=url)
        return response

    def get_json(
        self,
        url: str,
        params: QueryParams = None,
        headers: Mapping[str, str] | None = None,
    ) -> ApiResponse:
        """GET ``url`` and decode JSON, retrying transient failures."""
        host = urlsplit(url).netloc
        attempts = self._config.max_retries + 1
        last_error = "no attempt made"
        for attempt in range(attempts):
            self._throttle(host)
            started = self._clock()
            try:
                response = self._get_same_host(url, params, headers)
            except httpx.TransportError as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                log.warning("HTTP transport error (attempt %d/%d) %s: %s", attempt + 1, attempts, url, last_error)
                if attempt + 1 < attempts:
                    self._sleep(self._backoff(attempt, None))
                continue

            if response.status_code in RETRYABLE_STATUS:
                last_error = f"HTTP {response.status_code}"
                log.warning(
                    "Retryable HTTP %s (attempt %d/%d) %s", response.status_code, attempt + 1, attempts, response.url
                )
                if attempt + 1 < attempts:
                    self._sleep(self._backoff(attempt, response.headers.get("Retry-After")))
                continue

            if response.status_code >= 400:
                snippet = response.text[:300].replace("\n", " ")
                raise ApiError(
                    f"HTTP {response.status_code} from {host}: {snippet}",
                    url=str(response.url),
                    status=response.status_code,
                )
            try:
                data = response.json()
            except ValueError as exc:
                raise ApiError(
                    f"Invalid JSON from {host}: {exc}", url=str(response.url), status=response.status_code
                ) from exc
            return ApiResponse(
                data=data, url=str(response.url), status=response.status_code, elapsed_s=self._clock() - started
            )

        raise ApiError(f"Gave up after {attempts} attempts: {last_error}", url=url)
