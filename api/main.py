"""FastAPI service over the existing Healthcare Intelligence data services.

    python scripts/run_api.py     # http://127.0.0.1:8000 (docs at /api/docs)

The Next.js frontend proxies /api/* to this service, so the browser never talks
to it cross-origin and credentials (ANTHROPIC_API_KEY, SOCRATA_APP_TOKEN) stay
on the server.
"""

from __future__ import annotations

import logging
import os

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.deps import ApiState, TtlCache
from api.routes_actions import router as actions_router
from api.routes_data import router as data_router
from app.config import Settings, get_settings
from app.logging_setup import configure_logging
from data.db import get_engine
from data.repository import QueryError
from services.analysis import InsufficientDataError
from services.http import ApiError
from services.lab import LabFrameError
from services.registry import dataset_specs
from services.validation import SchemaError

log = logging.getLogger(__name__)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"data": None, "error": {"code": code, "message": message}})


# What a public copy still accepts besides reads. These work out an answer and store nothing.
READ_ONLY_POSTS = ("/api/lab/", "/api/export/")
MAX_BODY_BYTES = 10_000_000


def _refusal(request: Request, settings: Settings) -> Response | None:
    if request.method != "POST":
        return None
    if settings.read_only and not request.url.path.startswith(READ_ONLY_POSTS):
        return _error(403, "read_only", "This public copy is read-only. Run your own copy to download or search.")
    length = request.headers.get("content-length", "")
    if not length.isdecimal():
        return _error(411, "length_required", "Send the request with a Content-Length header.")
    if int(length) > MAX_BODY_BYTES:
        return _error(413, "too_large", "That request is too large.")
    return None


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="Healthcare Intelligence API",
        version="1.0.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.hci = ApiState(
        settings=settings,
        engine=get_engine(settings.storage.database_url),
        specs=dataset_specs(settings),
        cache=TtlCache(float(settings.cache_ttl_seconds)),
    )
    app.include_router(data_router)
    app.include_router(actions_router)

    @app.middleware("http")
    async def guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = _refusal(request, settings) or await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(QueryError)
    @app.exception_handler(LabFrameError)
    @app.exception_handler(InsufficientDataError)
    @app.exception_handler(SchemaError)
    async def bad_request(_request: Request, exc: Exception) -> JSONResponse:
        return _error(400, "invalid_request", str(exc))

    @app.exception_handler(ValueError)
    async def value_error(_request: Request, exc: ValueError) -> JSONResponse:
        return _error(400, "invalid_request", str(exc))

    @app.exception_handler(ApiError)
    async def upstream_error(_request: Request, exc: ApiError) -> JSONResponse:
        log.warning("Upstream API error: %s", exc)
        return _error(502, "upstream_unavailable", f"An official data API could not be reached: {exc}")

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", []) if p not in {"body", "query"})
        return _error(422, "validation_error", f"{where}: {first.get('msg', 'invalid input')}".strip(": "))

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _error(exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(Exception)
    async def unexpected(_request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled API error")
        return _error(500, "internal_error", "Unexpected server error; details are in logs/app.log.")

    return app


# Next.js reuses idle proxy connections for up to 5 s. uvicorn's default closes them at 5 s too, so a request sent
# at that moment dies with ECONNRESET. The server has to hold on longer than the client does.
KEEP_ALIVE_SECONDS = 75


def main() -> None:
    import uvicorn

    configure_logging()
    host = os.getenv("HCI_API_HOST", "127.0.0.1")
    port = int(os.getenv("HCI_API_PORT", "8000"))
    uvicorn.run(create_app(), host=host, port=port, log_level="info", timeout_keep_alive=KEEP_ALIVE_SECONDS)


if __name__ == "__main__":
    main()
