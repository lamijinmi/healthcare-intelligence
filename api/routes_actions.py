"""Action endpoints: trial searches, lab statistics, exports, assistant, background refresh."""

from __future__ import annotations

import logging
import re
import threading
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from api.deps import ApiState, envelope, provenance, records, state
from data import repository as repo
from services import analysis
from services.assistant import SCOPES, AnalysisToolkit, PrivacyGuardError, ResearchAssistant
from services.exports import SourceCitation, to_csv_bytes, to_excel_bytes
from services.geography import get_state, state_name
from services.http import ApiClient
from services.lab import FRAMES, build_lab_frame, shared_inputs_note, validate_variables
from services.pipeline import GROUPS, IngestionPipeline
from services.sources.clinicaltrials import PHASES, STATUSES, TrialSearch

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
Api = Annotated[ApiState, Depends(state)]
MAX_EXPORT_CELLS = 150_000  # the largest real one, every Lab measure for every county, is 141,480


# ----------------------------------------------------------------- trials


class TrialSearchBody(BaseModel):
    condition: str = Field("", max_length=120)
    intervention: str = Field("", max_length=120)
    state: str = Field("", max_length=2, description="USPS code; empty = anywhere in the U.S.")
    statuses: list[str] = Field(default_factory=list, max_length=len(STATUSES))
    phases: list[str] = Field(default_factory=list, max_length=len(PHASES))
    max_records: int = Field(500, ge=1, le=2000)
    force: bool = False


def _trial_pipeline(api: ApiState, client: ApiClient) -> IngestionPipeline:
    return IngestionPipeline(api.settings, api.engine, client)


@router.get("/trials/options")
def trial_options() -> dict[str, Any]:
    return envelope({"statuses": STATUSES, "phases": PHASES})


@router.get("/trials/searches")
def trial_searches(api: Api) -> dict[str, Any]:
    return envelope(records(repo.trial_searches(api.engine)))


@router.post("/trials/search")
def trial_search(api: Api, body: TrialSearchBody) -> dict[str, Any]:
    st = body.state.upper()
    if st and get_state(st) is None:
        raise repo.QueryError(f"Unknown state code: {body.state!r}")
    search = TrialSearch.build(
        condition=body.condition,
        intervention=body.intervention,
        state=state_name(st) if st else "",
        statuses=body.statuses,
        phases=body.phases,
        max_records=body.max_records,
        hard_cap=int(api.settings.clinicaltrials.get("max_records_per_search", 2000)),
    )
    with ApiClient(api.settings.http) as client:
        outcome = _trial_pipeline(api, client).search_trials(search, force=body.force)
    if outcome.error:
        raise HTTPException(status_code=502, detail=f"ClinicalTrials.gov search failed: {outcome.error}")
    if not outcome.from_cache:
        api.cache.clear()
    return envelope(
        {
            "search_key": outcome.search_key,
            "from_cache": outcome.from_cache,
            "total_count": outcome.total_count,
            "fetched": outcome.fetched,
        },
        description=search.describe(),
    )


_SEARCH_KEY_RE = re.compile(r"^[0-9a-f]{16}$")


@router.get("/trials/searches/{search_key}")
def trial_results(api: Api, search_key: str) -> dict[str, Any]:
    if not _SEARCH_KEY_RE.fullmatch(search_key):
        raise repo.QueryError("Invalid search key")
    searches = repo.trial_searches(api.engine)
    match = searches[searches["search_key"] == search_key]
    if match.empty:
        raise HTTPException(status_code=404, detail="No cached search with that key; run the search again.")
    studies = repo.trial_studies(api.engine, search_key)
    locations = repo.trial_locations(api.engine, search_key)
    conditions = repo.trial_conditions(api.engine, search_key)
    return envelope(
        {
            "search": records(match)[0],
            "studies": records(studies),
            "locations": records(locations),
            "conditions": records(conditions),
        },
        sources=provenance(api, "ctgov_studies"),
    )


# ----------------------------------------------------------------- lab


class LabBody(BaseModel):
    kind: Literal["places", "places_medicare", "hospitals"] = "places"
    value_type: Literal["AgeAdjPrv", "CrdPrv"] = "AgeAdjPrv"
    state: str = Field("", max_length=2)
    variables: list[str] = Field(default_factory=list, max_length=60)


class CorrelationBody(LabBody):
    method: Literal["spearman", "pearson"] = "spearman"
    correction: Literal["holm", "bh"] = "holm"


class ModelBody(LabBody):
    target: str
    features: list[str] = Field(min_length=1, max_length=30)
    model_type: Literal["ridge", "random_forest"] = "ridge"
    holdout_groups: bool = True
    test_size: float = Field(0.25, ge=0.1, le=0.5)
    seed: int = Field(42, ge=0, le=10_000)


def _frame(api: ApiState, body: LabBody):
    st = body.state.upper() or None
    if st == "US":
        st = None
    if st and get_state(st) is None:
        raise repo.QueryError(f"Unknown state code: {body.state!r}")
    return api.cache.get_or_set(
        ("lab", body.kind, body.value_type, st), lambda: build_lab_frame(api.engine, body.kind, body.value_type, st)
    )


@router.get("/lab/frames")
def lab_frames() -> dict[str, Any]:
    return envelope(FRAMES)


@router.post("/lab/frame")
def lab_frame(api: Api, body: LabBody) -> dict[str, Any]:
    frame = _frame(api, body)
    return envelope(
        {
            "variables": [{"key": v, "label": frame.labels[v]} for v in frame.variables],
            "defaults": frame.defaults,
            "units": int(len(frame.data)),
            "id_cols": frame.id_cols,
            "grouped": frame.group_col is not None,
            "notes": frame.notes,
            "link": frame.link,
        },
        sources=provenance(api, *frame.dataset_keys),
    )


@router.post("/lab/explore")
def lab_explore(api: Api, body: LabBody) -> dict[str, Any]:
    frame = _frame(api, body)
    variables = validate_variables(frame, body.variables or frame.defaults)
    data = frame.data
    out = {
        "describe": records(analysis.describe(data, variables)),
        "missing": records(analysis.missing_summary(data, variables)),
        "rows": records(data[[*frame.id_cols, *variables]]),
        "labels": {v: frame.labels[v] for v in variables},
    }
    if frame.group_col:
        out["missing_by_group"] = records(analysis.missing_by_group(data, variables, frame.group_col))
    return envelope(out, notes=frame.notes, sources=provenance(api, *frame.dataset_keys))


@router.post("/lab/correlations")
def lab_correlations(api: Api, body: CorrelationBody) -> dict[str, Any]:
    frame = _frame(api, body)
    variables = validate_variables(frame, body.variables or frame.defaults)
    result = analysis.correlations(frame.data, variables, method=body.method, correction=body.correction)
    matrix = result.matrix.loc[variables, variables]
    return envelope(
        {
            "variables": variables,
            "labels": {v: frame.labels[v] for v in variables},
            "matrix": [[None if v != v else round(float(v), 4) for v in row] for row in matrix.to_numpy()],
            "pairs": records(result.pairs),
            "n_tests": result.n_tests,
        },
        method=body.method,
        correction=body.correction,
        notes=[
            *result.notes,
            "Each 95% range is for one pair on its own. Neighboring places resemble each other, so the ranges and "
            "p-values look more certain than they are.",
            *frame.notes,
        ],
        sources=provenance(api, *frame.dataset_keys),
    )


@router.post("/lab/model")
def lab_model(api: Api, body: ModelBody) -> dict[str, Any]:
    frame = _frame(api, body)
    validate_variables(frame, [body.target, *body.features])
    groups = frame.data[frame.group_col] if (body.holdout_groups and frame.group_col) else None

    def fit() -> analysis.ModelResult:
        if not api.lab_slots.acquire(blocking=False):
            raise HTTPException(status_code=503, detail="The Lab is busy with other models. Try again in a minute.")
        try:
            return analysis.fit_exploratory_model(
                frame.data,
                body.target,
                body.features,
                model_type=body.model_type,
                groups=groups,
                test_size=body.test_size,
                seed=body.seed,
            )
        finally:
            api.lab_slots.release()

    result = api.cache.get_or_set(("lab_model", body.model_dump_json()), fit)
    return envelope(
        {
            "model_type": result.model_type,
            "target": result.target,
            "features": result.features,
            "labels": {v: frame.labels[v] for v in [body.target, *body.features]},
            "n_train": result.n_train,
            "n_test": result.n_test,
            "n_splits": result.n_splits,
            "lost_to_guessing": result.lost_to_guessing,
            "split": result.split,
            "metrics": records(result.metrics),
            "importance": records(result.importance),
            "predictions": records(result.predictions[["actual", "predicted"]]),
            "warnings": result.warnings,
            "shared_inputs": shared_inputs_note(body.kind, body.target, body.features),
        },
        disclaimer="This is a quick exploration, so don't base health or policy decisions on it.",
        sources=provenance(api, *frame.dataset_keys),
    )


# ----------------------------------------------------------------- exports


class ExportColumn(BaseModel):
    key: str = Field(max_length=120)
    label: str = Field(max_length=160)


class ExportBody(BaseModel):
    filename: str = Field("export", max_length=80, pattern=r"^[A-Za-z0-9_\-]+$")
    columns: list[ExportColumn] = Field(min_length=1, max_length=200)
    rows: list[dict[str, Any]] = Field(max_length=MAX_EXPORT_CELLS)
    dataset_keys: list[str] = Field(default_factory=list, max_length=12)
    notes: list[str] = Field(default_factory=list, max_length=20)


def _export_frame(body: ExportBody):
    import pandas as pd

    keys = [c.key for c in body.columns]
    frame = pd.DataFrame(body.rows, columns=keys) if body.rows else pd.DataFrame(columns=keys)
    return frame.rename(columns={c.key: c.label for c in body.columns})


@router.post("/export/{fmt}")
def export(api: Api, fmt: Literal["csv", "xlsx"], body: ExportBody) -> Response:
    unknown = [k for k in body.dataset_keys if k not in api.specs]
    if unknown:
        raise repo.QueryError(f"Unknown dataset keys: {unknown}")
    if len(body.rows) * len(body.columns) > MAX_EXPORT_CELLS:
        raise repo.QueryError(f"That table is over {MAX_EXPORT_CELLS:,} cells. Pick fewer measures or one state.")
    if not api.export_slots.acquire(timeout=10):
        raise HTTPException(status_code=503, detail="Too many downloads at once. Try again in a minute.")
    try:
        content, media = _export_file(api, fmt, body)
    finally:
        api.export_slots.release()
    return Response(
        content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{body.filename}.{fmt}"'}
    )


def _export_file(api: ApiState, fmt: str, body: ExportBody) -> tuple[bytes, str]:
    frame = _export_frame(body)
    if fmt == "csv":
        return to_csv_bytes(frame), "text/csv; charset=utf-8"
    cites = [
        SourceCitation(c["title"], c["dataset_id"], c["landing_page"], c["period"], str(c["retrieved_at"] or "")[:10])
        for c in provenance(api, *body.dataset_keys)
    ]
    return (
        to_excel_bytes({"data": frame}, cites, body.notes),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


# ----------------------------------------------------------------- assistant


class ToolBody(BaseModel):
    name: str = Field(max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    scope: str = Field("all", max_length=16)
    history: list[dict[str, str]] = Field(default_factory=list, max_length=16)


def _toolkit(api: ApiState) -> AnalysisToolkit:
    def search(s: TrialSearch):
        with ApiClient(api.settings.http) as client:
            return _trial_pipeline(api, client).search_trials(s)

    return AnalysisToolkit(api.engine, api.specs, trial_search=search)


@router.get("/assistant/status")
def assistant_status(api: Api) -> dict[str, Any]:
    tools = _toolkit(api).tool_definitions()
    return envelope(
        {
            "narrative_enabled": bool(api.settings.anthropic_api_key),
            "model": api.settings.assistant.get("model"),
            "scopes": {k: v[0] for k, v in SCOPES.items()},
            "tools": [
                {"name": t["name"], "description": t["description"], "input_schema": t["input_schema"]} for t in tools
            ],
        }
    )


@router.post("/assistant/tool")
def assistant_tool(api: Api, body: ToolBody) -> dict[str, Any]:
    out = _toolkit(api).execute(body.name, body.params)
    sources = out.pop("provenance", [])
    return envelope(out, sources=sources)


@router.post("/assistant/ask")
def assistant_ask(api: Api, body: AskBody) -> dict[str, Any]:
    if not api.settings.anthropic_api_key:
        raise HTTPException(
            status_code=503, detail="Narrative answers need ANTHROPIC_API_KEY in .env; guided analyses still work."
        )
    if body.scope not in SCOPES:
        raise repo.QueryError(f"Unknown scope: {body.scope!r}")
    import anthropic

    client = anthropic.Anthropic(api_key=api.settings.anthropic_api_key, max_retries=2)
    history = [
        {"role": h.get("role", "user"), "content": h.get("content", "")}
        for h in body.history
        if h.get("role") in {"user", "assistant"}
    ]
    try:
        answer = ResearchAssistant(
            _toolkit(api),
            client,
            model=str(api.settings.assistant.get("model", "claude-opus-5-5")),
            effort=str(api.settings.assistant.get("effort", "medium")),
            max_rounds=int(api.settings.assistant.get("max_tool_rounds", 6)),
        ).ask(body.question, history=history, scope=body.scope)
    except PrivacyGuardError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except anthropic.AuthenticationError as exc:
        raise HTTPException(status_code=502, detail="The model provider rejected the API key.") from exc
    except anthropic.RateLimitError as exc:
        raise HTTPException(status_code=429, detail="Rate limited by the model provider; try again shortly.") from exc
    except anthropic.APIConnectionError as exc:
        raise HTTPException(status_code=502, detail="Could not reach the model provider.") from exc
    except anthropic.APIStatusError as exc:
        raise HTTPException(status_code=502, detail=f"Model provider error ({exc.status_code}).") from exc
    return envelope(
        {
            "text": answer.text,
            "tool_calls": [
                {"name": c.name, "params": c.params, "ok": c.ok, "error": c.error} for c in answer.tool_calls
            ],
            "sources": answer.sources,
            "model": answer.model,
            "fallback_used": answer.fallback_used,
        }
    )


# ----------------------------------------------------------------- refresh


class RefreshBody(BaseModel):
    groups: list[Literal["cdc", "cms", "ctgov"]] = Field(min_length=1, max_length=3)


def _run_refresh(api: ApiState, job_id: str, groups: list[str]) -> None:
    job = api.jobs[job_id]

    def progress(message: str) -> None:
        if not message.startswith("  page"):
            job["messages"] = [*job["messages"][-49:], message]

    try:
        with ApiClient(api.settings.http) as client:
            results = IngestionPipeline(api.settings, api.engine, client, progress=progress).run_groups(groups)
        job["results"] = [
            {
                "dataset": r.dataset_key,
                "status": r.status,
                "fetched": r.records_fetched,
                "loaded": r.records_loaded,
                "message": r.message,
            }
            for r in results
        ]
        job["status"] = "failed" if any(r.status != "success" for r in results) else "succeeded"
    except Exception as exc:  # noqa: BLE001 — surfaced to the UI; previous snapshots are untouched
        log.exception("Refresh job %s crashed", job_id)
        job["status"] = "failed"
        job["messages"] = [*job["messages"], f"Refresh stopped: {exc}"]
    finally:
        api.cache.clear()
        api.refresh_lock.release()


@router.post("/refresh", status_code=202)
def start_refresh(api: Api, body: RefreshBody) -> dict[str, Any]:
    if not set(body.groups) <= set(GROUPS):
        raise repo.QueryError("Unknown source group")
    if not api.refresh_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="A refresh is already running.")
    job_id = uuid.uuid4().hex[:12]
    api.jobs[job_id] = {"id": job_id, "groups": body.groups, "status": "running", "messages": [], "results": []}
    threading.Thread(target=_run_refresh, args=(api, job_id, list(body.groups)), daemon=True).start()
    return envelope(api.jobs[job_id])


@router.get("/refresh/{job_id}")
def refresh_status(api: Api, job_id: str) -> dict[str, Any]:
    job = api.jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Unknown refresh job.")
    return envelope(job)
