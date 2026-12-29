"""Unit tests for the resilient HTTP client (retries, backoff, rate limiting, errors)."""

from __future__ import annotations

from dataclasses import replace

import httpx
import pytest

from services.http import ApiClient, ApiError
from tests.conftest import FAST_HTTP


def make_client(handler, sleeps, config=FAST_HTTP, clock=None):
    kwargs = {"transport": httpx.MockTransport(handler), "sleep": sleeps.append}
    if clock is not None:
        kwargs["clock"] = clock
    return ApiClient(config, **kwargs)


def test_retries_transient_status_then_succeeds():
    calls, sleeps = [], []

    def handler(request):
        calls.append(request)
        return httpx.Response(503) if len(calls) < 3 else httpx.Response(200, json={"ok": True})

    with make_client(handler, sleeps) as client:
        resp = client.get_json("https://api.example.gov/x", params={"a": 1})
    assert resp.data == {"ok": True} and resp.status == 200
    assert len(calls) == 3 and len(sleeps) == 2
    assert "a=1" in resp.url


def test_honours_retry_after_header_capped():
    sleeps = []
    responses = iter([httpx.Response(429, headers={"Retry-After": "120"}), httpx.Response(200, json=[1])])
    with make_client(lambda r: next(responses), sleeps) as client:
        client.get_json("https://api.example.gov/x")
    assert sleeps == [FAST_HTTP.backoff_max_seconds]


def test_gives_up_after_max_retries():
    sleeps = []
    with (
        make_client(lambda r: httpx.Response(500), sleeps) as client,
        pytest.raises(ApiError, match="Gave up after 3 attempts"),
    ):
        client.get_json("https://api.example.gov/x")


def test_client_errors_are_not_retried():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(404, text="nope")

    with make_client(handler, []) as client, pytest.raises(ApiError) as info:
        client.get_json("https://api.example.gov/x")
    assert info.value.status == 404 and len(calls) == 1


def test_transport_errors_retry_and_surface():
    def handler(request):
        raise httpx.ConnectError("boom", request=request)

    sleeps = []
    with make_client(handler, sleeps) as client, pytest.raises(ApiError, match="ConnectError"):
        client.get_json("https://api.example.gov/x")
    assert len(sleeps) == 2


def test_invalid_json_raises():
    with (
        make_client(lambda r: httpx.Response(200, text="<html>"), []) as client,
        pytest.raises(ApiError, match="Invalid JSON"),
    ):
        client.get_json("https://api.example.gov/x")


def test_per_host_throttle_sleeps_between_requests():
    config = replace(FAST_HTTP, max_retries=0, min_interval_seconds=1.0)
    sleeps = []
    ticks = iter([0.0, 0.0, 0.0, 0.2, 0.2, 0.2, 5.0, 5.0, 5.0, 5.0])
    with make_client(
        lambda r: httpx.Response(200, json={}), sleeps, config=config, clock=lambda: next(ticks)
    ) as client:
        client.get_json("https://a.gov/1")
        client.get_json("https://a.gov/2")
    assert sleeps and sleeps[0] == pytest.approx(0.8)


def test_no_connection_is_set_up_until_a_request_needs_one(monkeypatch):
    """Loading certificates takes about half a second, which saved maps shouldn't have to wait for."""
    monkeypatch.setattr(httpx, "Client", lambda **_kwargs: pytest.fail("opened a connection"))
    with ApiClient():
        pass
