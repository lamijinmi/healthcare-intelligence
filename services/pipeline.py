"""Ingestion orchestration: fetch -> save raw -> validate -> save clean -> load -> record provenance.

A failed run is recorded with its error and leaves the previously loaded
snapshot untouched, so the dashboards never show partial or fabricated data.
"""

from __future__ import annotations

import gzip
import json
import logging
import shutil
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import Engine, delete, insert, select, update

from app.config import Settings
from data import db
from services.http import ApiClient, ApiError
from services.registry import PDC_MEASURE_FILTER, PDC_MEASURE_KEYS, DatasetSpec, dataset_specs
from services.sources import cdc, clinicaltrials, cms
from services.sources.base import SourceMetadata, utc_now_iso
from services.sources.clinicaltrials import TrialSearch
from services.validation import SchemaError, ValidationReport

log = logging.getLogger(__name__)

KEEP_SNAPSHOTS = 3
KEEP_SEARCH_SNAPSHOTS = 25  # trial searches share one folder per dataset
GROUPS = ("cdc", "cms", "ctgov")


@dataclass(slots=True)
class RunResult:
    dataset_key: str
    status: str
    run_id: int | None
    records_fetched: int = 0
    records_loaded: int = 0
    message: str = ""
    issues: list[str] = field(default_factory=list)


@dataclass(slots=True)
class TrialSearchOutcome:
    search: TrialSearch
    search_key: str
    from_cache: bool
    total_count: int | None
    fetched: int
    data_timestamp: str | None
    error: str | None = None


@dataclass(slots=True)
class _RunContext:
    spec: DatasetSpec
    run_id: int
    stamp: str
    raw_dir: Path
    pages: int = 0
    records: int = 0
    first_url: str | None = None


ProgressFn = Callable[[str], None]


def _stamp() -> str:
    return datetime.now(tz=UTC).strftime("%Y%m%dT%H%M%SZ")


def _prune(directory: Path, keep: int) -> None:
    """Keep only the newest ``keep`` snapshot entries inside ``directory``."""
    if not directory.exists():
        return
    entries = sorted(directory.iterdir(), key=lambda p: p.name, reverse=True)
    for stale in entries[keep:]:
        if stale.is_dir():
            shutil.rmtree(stale, ignore_errors=True)
        else:
            stale.unlink(missing_ok=True)


class IngestionPipeline:
    def __init__(
        self, settings: Settings, engine: Engine, client: ApiClient, progress: ProgressFn | None = None
    ) -> None:
        self.settings = settings
        self.engine = engine
        self.client = client
        self.specs = dataset_specs(settings)
        self._progress = progress or (lambda msg: log.info(msg))
        self._loaders: dict[str, Callable[[_RunContext], tuple[int, ValidationReport, SourceMetadata | None]]] = {
            "cdc_places_dictionary": self._load_places_dictionary,
            "cdc_places_county": self._load_places,
            "cdc_cdi_state": self._load_cdi,
            "cms_hospital_general": self._load_hospitals,
            "cms_geo_variation": self._load_geo_variation,
            "cms_inpatient_provider": self._load_inpatient,
            **{key: self._load_pdc_measures for key in PDC_MEASURE_KEYS},
        }

    # ------------------------------------------------------------------ public

    def run_groups(self, groups: Sequence[str]) -> list[RunResult]:
        results: list[RunResult] = []
        for group in groups:
            if group not in GROUPS:
                raise ValueError(f"Unknown source group: {group!r}")
            if group == "ctgov":
                results.extend(self.run_seed_searches())
                continue
            for key, spec in self.specs.items():
                if spec.group == group and key in self._loaders:
                    results.append(self.run_dataset(key))
        return results

    def run_dataset(self, key: str) -> RunResult:
        if key not in self._loaders:
            raise ValueError(f"No loader for dataset {key!r}")
        spec = self.specs[key]
        ctx = self._start(spec, params={"dataset_id": spec.dataset_id})
        self._progress(f"{spec.source}: fetching {spec.title} ({spec.dataset_id})")
        try:
            loaded, report, meta = self._loaders[key](ctx)
        except (ApiError, SchemaError, ValueError, OSError) as exc:
            return self._fail(ctx, exc)
        except Exception as exc:  # noqa: BLE001 — record any unexpected failure instead of crashing the UI
            log.exception("Unexpected ingestion failure for %s", key)
            return self._fail(ctx, exc)
        self._record_metadata(spec, meta)
        result = self._succeed(ctx, loaded, report, meta)
        self._progress(f"{spec.source}: loaded {loaded:,} rows into {spec.table}")
        return result

    def newer_versions(self) -> dict[str, list[str]]:
        """Loaded datasets the publisher has updated since, and those whose publisher could not be asked."""
        with self.engine.connect() as conn:
            rows = conn.execute(select(db.dataset_metadata.c.dataset_key, db.dataset_metadata.c.source_updated_at))
            loaded = {key: updated for key, updated in rows if updated}
        out: dict[str, list[str]] = {"newer": [], "unchecked": []}
        for key, spec in self.specs.items():
            # The trial registry changes daily, and every saved search already shows its own date.
            if key not in loaded or spec.group == "ctgov":
                continue
            if spec.group == "cdc":
                meta = self._socrata_meta(spec.dataset_id)
            elif key in ("cms_geo_variation", "cms_inpatient_provider"):
                meta = self._data_api_meta(spec.dataset_id, spec.title)
            else:
                meta = self._pdc_meta(spec.dataset_id)
            if meta is None or not meta.source_updated_at:
                out["unchecked"].append(key)
            elif meta.source_updated_at > loaded[key]:
                out["newer"].append(key)
        return out

    def run_seed_searches(self) -> list[RunResult]:
        results: list[RunResult] = []
        for seed in self.settings.clinicaltrials.get("seed_searches", []):
            search = TrialSearch.build(
                condition=seed.get("condition", ""),
                intervention=seed.get("intervention", ""),
                state=seed.get("state", ""),
                max_records=int(seed.get("max_records", 500)),
                hard_cap=int(self.settings.clinicaltrials.get("max_records_per_search", 2000)),
            )
            outcome = self.search_trials(search, force=True)
            results.append(
                RunResult(
                    dataset_key="ctgov_studies",
                    status="failed" if outcome.error else "success",
                    run_id=None,
                    records_fetched=outcome.fetched,
                    records_loaded=outcome.fetched,
                    message=outcome.error or f"{search.describe()}: {outcome.fetched} of {outcome.total_count} studies",
                )
            )
        return results

    def search_trials(self, search: TrialSearch, *, force: bool = False) -> TrialSearchOutcome:
        """Run (or reuse a fresh cached copy of) a ClinicalTrials.gov search."""
        key = search.cache_key()
        cached = self._cached_search(key)
        if cached is not None and not force:
            return TrialSearchOutcome(
                search=search,
                search_key=key,
                from_cache=True,
                total_count=cached["total_count"],
                fetched=cached["fetched_count"],
                data_timestamp=cached["data_timestamp"],
            )
        spec = self.specs["ctgov_studies"]
        ctx = self._start(spec, params=asdict(search))
        base_url = self.settings.clinicaltrials["base_url"]
        self._progress(f"ClinicalTrials.gov: searching {search.describe()}")
        try:
            try:
                version = clinicaltrials.fetch_version(self.client, base_url)
            except ApiError as exc:
                log.warning("ClinicalTrials.gov /version unavailable: %s", exc)
                version = {"api_version": "", "data_timestamp": ""}
            total: int | None = None
            raw_studies: list[dict] = []
            page_size = int(self.settings.clinicaltrials.get("page_size", 500))
            for url, studies, page_total in clinicaltrials.iter_study_pages(self.client, base_url, search, page_size):
                if page_total is not None:
                    total = int(page_total)
                self._save_raw_page(ctx, url, studies)
                raw_studies.extend(studies)
            studies_df, locations_df, conditions_df, report = clinicaltrials.parse_studies(raw_studies)
            if not studies_df.empty:
                self._save_clean(ctx, studies_df)
            self._store_trials(key, search, ctx, studies_df, locations_df, conditions_df, total, version)
        except (ApiError, SchemaError, ValueError, OSError) as exc:
            result = self._fail(ctx, exc)
            return TrialSearchOutcome(search, key, False, None, 0, None, error=result.message)
        meta = SourceMetadata(
            dataset_id=spec.dataset_id,
            title=spec.title,
            source_updated_at=version.get("data_timestamp") or None,
            landing_page=spec.landing_page,
            dictionary_url=spec.dictionary_url,
            license=spec.terms,
            description=f"API version {version.get('api_version', '?')}",
        )
        self._record_metadata(spec, meta)
        self._succeed(ctx, len(studies_df), report, meta)
        return TrialSearchOutcome(
            search=search,
            search_key=key,
            from_cache=False,
            total_count=total,
            fetched=len(studies_df),
            data_timestamp=version.get("data_timestamp") or None,
        )

    # ---------------------------------------------------------------- loaders

    def _collect(self, ctx: _RunContext, pages: Iterable[tuple[str, list[dict]]]) -> pd.DataFrame:
        frames: list[pd.DataFrame] = []
        for url, records in pages:
            self._save_raw_page(ctx, url, records)
            frames.append(pd.DataFrame.from_records(records))
            self._progress(f"  page {ctx.pages}: {len(records):,} records ({ctx.records:,} total)")
        if not frames:
            raise ApiError(f"{ctx.spec.title}: the API returned no records", url=ctx.first_url or ctx.spec.api_endpoint)
        return pd.concat(frames, ignore_index=True)

    def _socrata_meta(self, dataset_id: str) -> SourceMetadata | None:
        try:
            return cdc.fetch_metadata(
                self.client, self.settings.cdc["domain"], dataset_id, self.settings.socrata_app_token
            )
        except ApiError as exc:
            log.warning("Socrata metadata unavailable for %s: %s", dataset_id, exc)
            return None

    def _socrata_pages(
        self, dataset_id: str, select: str, where: str | None = None
    ) -> Iterator[tuple[str, list[dict]]]:
        return cdc.iter_pages(
            self.client,
            self.settings.cdc["domain"],
            dataset_id,
            select=select,
            where=where,
            page_size=int(self.settings.cdc.get("page_size", 50_000)),
            app_token=self.settings.socrata_app_token,
        )

    def _load_places(self, ctx: _RunContext) -> tuple[int, ValidationReport, SourceMetadata | None]:
        cfg = self.settings.cdc["places_county"]
        meta = self._socrata_meta(cfg["dataset_id"])
        frame = self._collect(ctx, self._socrata_pages(cfg["dataset_id"], cdc.PLACES_SELECT))
        release = str(cfg["release"])
        df, national, report = cdc.parse_places(frame, release=release)
        self._save_clean(ctx, df)
        loaded = db.replace_rows(self.engine, db.cdc_places_county, df.assign(run_id=ctx.run_id), {"release": release})
        db.replace_rows(self.engine, db.cdc_places_national, national.assign(run_id=ctx.run_id), {"release": release})
        return loaded, report, meta

    def _load_places_dictionary(self, ctx: _RunContext) -> tuple[int, ValidationReport, SourceMetadata | None]:
        dataset_id = self.settings.cdc["places_dictionary"]["dataset_id"]
        meta = self._socrata_meta(dataset_id)
        select = "measureid,measure_full_name,measure_short_name,categoryid,category_name,frequency_brfss_year"
        frame = self._collect(ctx, self._socrata_pages(dataset_id, select))
        df, report = cdc.parse_places_dictionary(frame)
        self._save_clean(ctx, df)
        return db.replace_rows(self.engine, db.cdc_places_measures, df.assign(run_id=ctx.run_id)), report, meta

    def _load_cdi(self, ctx: _RunContext) -> tuple[int, ValidationReport, SourceMetadata | None]:
        cfg = self.settings.cdc["cdi"]
        meta = self._socrata_meta(cfg["dataset_id"])
        where = cdc.cdi_where(list(cfg["question_ids"]))
        frame = self._collect(ctx, self._socrata_pages(cfg["dataset_id"], cdc.CDI_SELECT, where))
        df, report = cdc.parse_cdi(frame)
        self._save_clean(ctx, df)
        return db.replace_rows(self.engine, db.cdc_cdi_state, df.assign(run_id=ctx.run_id)), report, meta

    def _pdc_pages(self, dataset_id: str, measure_id: str | None = None) -> Iterator[tuple[str, list[dict]]]:
        pdc = self.settings.cms["provider_data"]
        for url, rows, _total in cms.iter_pdc_pages(
            self.client,
            pdc["base_url"],
            dataset_id,
            page_size=int(pdc.get("page_size", 1500)),
            measure_id=measure_id,
        ):
            yield url, rows

    def _pdc_meta(self, dataset_id: str) -> SourceMetadata | None:
        try:
            return cms.fetch_pdc_metadata(self.client, self.settings.cms["provider_data"]["base_url"], dataset_id)
        except ApiError as exc:
            log.warning("PDC metadata unavailable for %s: %s", dataset_id, exc)
            return None

    def _load_hospitals(self, ctx: _RunContext) -> tuple[int, ValidationReport, SourceMetadata | None]:
        dataset_id = ctx.spec.dataset_id
        meta = self._pdc_meta(dataset_id)
        frame = self._collect(ctx, self._pdc_pages(dataset_id))
        df, report = cms.parse_hospitals(frame)
        self._save_clean(ctx, df)
        return db.replace_rows(self.engine, db.cms_hospitals, df.assign(run_id=ctx.run_id)), report, meta

    def _load_pdc_measures(self, ctx: _RunContext) -> tuple[int, ValidationReport, SourceMetadata | None]:
        dataset_id = ctx.spec.dataset_id
        meta = self._pdc_meta(dataset_id)
        frame = self._collect(ctx, self._pdc_pages(dataset_id, PDC_MEASURE_FILTER.get(ctx.spec.key)))
        df, report = cms.parse_hospital_measures(frame, dataset_id)
        self._save_clean(ctx, df)
        loaded = db.replace_rows(
            self.engine, db.cms_hospital_measures, df.assign(run_id=ctx.run_id), {"dataset_id": dataset_id}
        )
        return loaded, report, meta

    def _data_api_meta(self, uuid: str, title: str) -> SourceMetadata | None:
        try:
            return cms.fetch_data_api_metadata(self.client, self.settings.cms["data_api"]["base_url"], uuid, title)
        except ApiError as exc:
            log.warning("data.cms.gov metadata unavailable for %s: %s", uuid, exc)
            return None

    def _load_geo_variation(self, ctx: _RunContext) -> tuple[int, ValidationReport, SourceMetadata | None]:
        api = self.settings.cms["data_api"]
        meta = self._data_api_meta(ctx.spec.dataset_id, ctx.spec.title)
        pages = cms.iter_data_api_pages(
            self.client,
            api["base_url"],
            ctx.spec.dataset_id,
            columns=list(cms.GEO_VARIATION_COLUMNS),
            filters={"BENE_AGE_LVL": "All"},
            page_size=int(api.get("page_size", 5000)),
        )
        frame = self._collect(ctx, pages)
        df, report = cms.parse_geo_variation(frame)
        self._save_clean(ctx, df)
        return db.replace_rows(self.engine, db.cms_geo_variation, df.assign(run_id=ctx.run_id)), report, meta

    def _load_inpatient(self, ctx: _RunContext) -> tuple[int, ValidationReport, SourceMetadata | None]:
        api = self.settings.cms["data_api"]
        meta = self._data_api_meta(ctx.spec.dataset_id, ctx.spec.title)
        year = cms.data_year_from_file_name(meta.description if meta else None)
        pages = cms.iter_data_api_pages(
            self.client,
            api["base_url"],
            ctx.spec.dataset_id,
            columns=list(cms.INPATIENT_COLUMNS),
            page_size=int(api.get("page_size", 5000)),
        )
        frame = self._collect(ctx, pages)
        df, report = cms.parse_inpatient(frame, data_year=year)
        if year is None:
            report.note("Data year could not be read from the CMS file name; data_year left NULL")
        self._save_clean(ctx, df)
        return db.replace_rows(self.engine, db.cms_inpatient_provider, df.assign(run_id=ctx.run_id)), report, meta

    # ------------------------------------------------------------ persistence

    def _store_trials(
        self,
        key: str,
        search: TrialSearch,
        ctx: _RunContext,
        studies: pd.DataFrame,
        locations: pd.DataFrame,
        conditions: pd.DataFrame,
        total: int | None,
        version: dict[str, str],
    ) -> None:
        now = utc_now_iso()
        if not studies.empty:
            db.upsert_rows(self.engine, db.ct_studies, studies.assign(retrieved_at=now, run_id=ctx.run_id), ["nct_id"])
            ids = studies["nct_id"].tolist()
            with self.engine.begin() as conn:
                for start in range(0, len(ids), 500):
                    chunk = ids[start : start + 500]
                    conn.execute(delete(db.ct_locations).where(db.ct_locations.c.nct_id.in_(chunk)))
                    conn.execute(delete(db.ct_conditions).where(db.ct_conditions.c.nct_id.in_(chunk)))
                if not locations.empty:
                    locations.to_sql("ct_locations", conn, if_exists="append", index=False, chunksize=5000)
                if not conditions.empty:
                    conditions.to_sql("ct_conditions", conn, if_exists="append", index=False, chunksize=5000)
        hits = pd.DataFrame({"search_key": key, "nct_id": studies.get("nct_id", pd.Series(dtype=str))})
        hits["rank"] = range(1, len(hits) + 1)
        db.replace_rows(self.engine, db.ct_search_hits, hits, {"search_key": key})
        row = pd.DataFrame(
            [
                {
                    "search_key": key,
                    "description": search.describe(),
                    "params": json.dumps(asdict(search)),
                    "total_count": total,
                    "fetched_count": len(studies),
                    "api_version": version.get("api_version"),
                    "data_timestamp": version.get("data_timestamp"),
                    "retrieved_at": now,
                    "run_id": ctx.run_id,
                }
            ]
        )
        db.upsert_rows(self.engine, db.ct_searches, row, ["search_key"])

    def _cached_search(self, key: str) -> dict | None:
        hours = float(self.settings.clinicaltrials.get("search_cache_hours", 24))
        with self.engine.connect() as conn:
            row = conn.execute(select(db.ct_searches).where(db.ct_searches.c.search_key == key)).mappings().first()
        if row is None or not row["retrieved_at"]:
            return None
        retrieved = datetime.fromisoformat(row["retrieved_at"])
        if datetime.now(tz=UTC) - retrieved > timedelta(hours=hours):
            return None
        return dict(row)

    def _start(self, spec: DatasetSpec, params: dict) -> _RunContext:
        stamp = _stamp()
        with self.engine.begin() as conn:
            run_id = conn.execute(
                insert(db.ingestion_runs).values(
                    dataset_key=spec.key,
                    source=spec.source,
                    dataset_id=spec.dataset_id,
                    title=spec.title,
                    started_at=utc_now_iso(),
                    status="running",
                    params=json.dumps(params, default=str),
                )
            ).inserted_primary_key[0]
        raw_dir = self.settings.storage.raw_dir / spec.group / spec.key / f"{stamp}_run{run_id}"
        return _RunContext(spec=spec, run_id=int(run_id), stamp=stamp, raw_dir=raw_dir)

    def _save_raw_page(self, ctx: _RunContext, url: str, records: list[dict]) -> None:
        ctx.pages += 1
        ctx.records += len(records)
        ctx.first_url = ctx.first_url or url
        ctx.raw_dir.mkdir(parents=True, exist_ok=True)
        payload = {"request_url": url, "retrieved_at": utc_now_iso(), "record_count": len(records), "records": records}
        with gzip.open(ctx.raw_dir / f"page_{ctx.pages:05d}.json.gz", "wt", encoding="utf-8") as fh:
            json.dump(payload, fh)

    def _save_clean(self, ctx: _RunContext, frame: pd.DataFrame) -> None:
        target = self.settings.storage.clean_dir / ctx.spec.key
        target.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(target / f"{ctx.stamp}_run{ctx.run_id}.parquet", index=False)
        _prune(target, self._keep(ctx.spec))

    @staticmethod
    def _keep(spec: DatasetSpec) -> int:
        return KEEP_SEARCH_SNAPSHOTS if spec.group == "ctgov" else KEEP_SNAPSHOTS

    def _record_metadata(self, spec: DatasetSpec, meta: SourceMetadata | None) -> None:
        row = {
            "dataset_key": spec.key,
            "source": spec.source,
            "dataset_id": spec.dataset_id,
            "title": meta.title if meta else spec.title,
            "landing_page": (meta.landing_page if meta and meta.landing_page else spec.landing_page),
            "dictionary_url": (meta.dictionary_url if meta and meta.dictionary_url else spec.dictionary_url),
            "api_endpoint": spec.api_endpoint,
            "license": (meta.license if meta and meta.license else spec.terms),
            "description": meta.description if meta else None,
            "source_updated_at": meta.source_updated_at if meta else None,
            "retrieved_at": utc_now_iso(),
        }
        db.upsert_rows(self.engine, db.dataset_metadata, pd.DataFrame([row]), ["dataset_key"])
        if meta and meta.columns:
            cols = pd.DataFrame(
                [
                    {
                        "dataset_key": spec.key,
                        "field": c.field,
                        "label": c.label,
                        "dtype": c.dtype,
                        "description": c.description,
                    }
                    for c in meta.columns
                ]
            ).drop_duplicates(subset=["field"])
            db.replace_rows(self.engine, db.data_dictionary, cols, {"dataset_key": spec.key})

    def _succeed(
        self, ctx: _RunContext, loaded: int, report: ValidationReport, meta: SourceMetadata | None
    ) -> RunResult:
        _prune(ctx.raw_dir.parent, self._keep(ctx.spec))
        with self.engine.begin() as conn:
            conn.execute(
                update(db.ingestion_runs)
                .where(db.ingestion_runs.c.run_id == ctx.run_id)
                .values(
                    status="success",
                    finished_at=utc_now_iso(),
                    request_url=ctx.first_url,
                    records_fetched=ctx.records,
                    records_loaded=loaded,
                    duplicates_dropped=report.duplicates_dropped,
                    invalid_dropped=report.invalid_dropped,
                    source_updated_at=meta.source_updated_at if meta else None,
                    raw_path=str(ctx.raw_dir),
                    clean_path=str(self.settings.storage.clean_dir / ctx.spec.key),
                    issues=json.dumps(report.issues),
                )
            )
        return RunResult(ctx.spec.key, "success", ctx.run_id, ctx.records, loaded, "ok", list(report.issues))

    def _fail(self, ctx: _RunContext, exc: BaseException) -> RunResult:
        message = f"{type(exc).__name__}: {exc}"
        log.error("Ingestion failed for %s: %s", ctx.spec.key, message)
        with self.engine.begin() as conn:
            conn.execute(
                update(db.ingestion_runs)
                .where(db.ingestion_runs.c.run_id == ctx.run_id)
                .values(
                    status="failed",
                    finished_at=utc_now_iso(),
                    request_url=ctx.first_url or ctx.spec.api_endpoint,
                    records_fetched=ctx.records,
                    error_message=message[:2000],
                    raw_path=str(ctx.raw_dir) if ctx.pages else None,
                )
            )
        self._progress(f"{ctx.spec.source}: FAILED {ctx.spec.title} — {message[:200]}")
        return RunResult(ctx.spec.key, "failed", ctx.run_id, ctx.records, 0, message)
