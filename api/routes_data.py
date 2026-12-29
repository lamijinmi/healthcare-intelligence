"""Read endpoints: provenance/quality, CDC PLACES + CDI, CMS hospitals and spending, boundaries."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Annotated, Any

import pandas as pd
from fastapi import APIRouter, Depends, Query, Response

from api.deps import ApiState, cached_json, envelope, provenance, records, state
from data import repository as repo
from services import quality
from services.geography import STATE_ABBRS_50_DC, get_state, state_fips, state_name
from services.http import ApiClient
from services.pipeline import IngestionPipeline
from services.registry import PDC_MEASURE_KEYS, hospital_measure_semantics
from services.sources import census
from services.sources.cdc import PLACES_TO_CDI

router = APIRouter(prefix="/api")
Api = Annotated[ApiState, Depends(state)]
StateParam = Annotated[str | None, Query(max_length=2, description="USPS code; omit or US for national")]
ValueType = Annotated[str, Query(pattern="^(AgeAdjPrv|CrdPrv)$")]


def _state_or_none(value: str | None) -> str | None:
    if value is None or value.upper() in {"", "US"}:
        return None
    return value.upper()


# ----------------------------------------------------------------- provenance


@router.get("/health")
def health(api: Api) -> dict[str, Any]:
    counts = quality.table_counts(api.engine).set_index("table")["rows"].to_dict()
    return envelope({"status": "ok", "tables": {k: int(v) for k, v in counts.items()}})


@router.get("/sources")
def sources(api: Api) -> Response:
    return cached_json(api, ("sources",), lambda: _sources(api))


def _sources(api: ApiState) -> dict[str, Any]:
    fresh = quality.freshness(api.engine)
    fresh = fresh.set_index("dataset_key") if not fresh.empty else fresh
    counts = quality.table_counts(api.engine).set_index("table")["rows"]
    runs = repo.ingestion_runs(api.engine, 500)
    ok = runs[runs["status"] == "success"].sort_values("run_id").groupby("dataset_key").tail(1).set_index("dataset_key")
    cites = {c["key"]: c for c in provenance(api, *api.specs)}
    out = []
    for key, spec in api.specs.items():
        f = fresh.loc[key] if key in fresh.index else None
        last_ok = None if f is None else f["last_success_at"]
        last_fail = None if f is None else f["last_failure_at"]
        loaded = (
            int(counts.get(spec.table, 0))
            if key == "ctgov_studies"
            else (int(ok.at[key, "records_loaded"]) if key in ok.index else 0)
        )
        status = (
            "loaded"
            if isinstance(last_ok, str) and (not isinstance(last_fail, str) or last_fail < last_ok)
            else ("failed" if isinstance(last_fail, str) else "empty")
        )
        out.append(
            {
                **cites[key],
                "group": spec.group,
                "table": spec.table,
                "geography": spec.geography,
                "methodology": spec.methodology,
                "terms": spec.terms,
                "api_endpoint": spec.api_endpoint,
                "rows_loaded": loaded,
                "last_success_at": last_ok if isinstance(last_ok, str) else None,
                "last_failure_at": last_fail if isinstance(last_fail, str) else None,
                "status": status,
            }
        )
    return envelope(out, read_only=api.settings.read_only)


@router.get("/sources/updates")
def source_updates(api: Api) -> dict[str, Any]:
    """Asks CDC and CMS whether they have published newer versions of the loaded datasets."""
    # One quick try each: being offline must not hold the page up for minutes of retries.
    quick = replace(api.settings.http, timeout_seconds=10, max_retries=0)

    def build() -> dict[str, list[str]]:
        with ApiClient(quick) as client:
            return IngestionPipeline(api.settings, api.engine, client).newer_versions()

    return envelope(api.cache.get_or_set(("source_updates",), build))


_PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _display_path(value: object) -> object:
    """Project-relative storage path; never expose the absolute local filesystem layout."""
    if not isinstance(value, str) or not value:
        return value
    path = Path(value)
    try:
        return path.resolve().relative_to(_PROJECT_ROOT).as_posix()
    except ValueError:
        return path.name


@router.get("/runs")
def runs(api: Api, limit: Annotated[int, Query(ge=1, le=1000)] = 100) -> dict[str, Any]:
    frame = repo.ingestion_runs(api.engine, limit)
    for col in ("raw_path", "clean_path"):
        if col in frame.columns:
            frame = frame.assign(**{col: frame[col].map(_display_path)})
    return envelope(records(frame))


@router.get("/quality")
def quality_report(api: Api) -> dict[str, Any]:
    def build() -> dict[str, Any]:
        links = quality.identifier_linkage(api.engine)
        return {
            "missingness": records(quality.all_missingness(api.engine)),
            "places_coverage": records(quality.places_state_gaps(api.engine)),
            "ci_violations": quality.ci_violations(api.engine),
            "linkage": [
                {
                    "name": r.name,
                    "left": r.left,
                    "right": r.right,
                    "left_keys": r.left_keys,
                    "matched": r.matched,
                    "match_rate": r.match_rate,
                    "note": r.note,
                }
                for r in links
            ],
            "unmatched_counties": records(quality.unmatched_places_counties(api.engine, 200)),
        }

    return envelope(api.cache.get_or_set(("quality",), build))


@router.get("/dictionary/{dataset_key}")
def dictionary(api: Api, dataset_key: str) -> dict[str, Any]:
    if dataset_key not in api.specs:
        raise repo.QueryError(f"Unknown dataset: {dataset_key}")
    return envelope(records(repo.data_dictionary(api.engine, dataset_key)))


@router.get("/states")
def states() -> dict[str, Any]:
    return envelope(
        [{"abbr": a, "name": state_name(a), "fips": state_fips(a)} for a in sorted(STATE_ABBRS_50_DC, key=state_name)]
    )


# ----------------------------------------------------------------- overview


@router.get("/overview")
def overview(api: Api, geo: StateParam = None) -> dict[str, Any]:
    st = _state_or_none(geo)
    if st and get_state(st) is None:
        raise repo.QueryError(f"Unknown state code: {geo!r}")

    def build() -> dict[str, Any]:
        counts = quality.table_counts(api.engine).set_index("table")["rows"]
        out: dict[str, Any] = {"geography": st or "US", "geography_name": state_name(st) if st else "United States"}
        # The screens call this a share of adults, so it has to be the crude rate, not the age-adjusted one.
        cdi = repo.cdi_values(api.engine, "DIA01", "CRDPREV")
        cdi = cdi[cdi["value"].notna()]
        if not cdi.empty:
            year = int(cdi["year_start"].max())
            latest = cdi[cdi["year_start"] == year].set_index("location_abbr")
            loc = st or "US"
            series = cdi[cdi["location_abbr"].isin([loc, "US"])][
                ["location_abbr", "year_start", "value", "low_ci", "high_ci"]
            ]
            out["diabetes"] = {
                "year": year,
                "value": float(latest.at[loc, "value"]) if loc in latest.index else None,
                "low_ci": float(latest.at[loc, "low_ci"]) if loc in latest.index else None,
                "high_ci": float(latest.at[loc, "high_ci"]) if loc in latest.index else None,
                "us": float(latest.at["US", "value"]) if "US" in latest.index else None,
                "series": records(series),
            }
        hosp = repo.hospitals(api.engine, st)
        rated = hosp["overall_rating"].dropna()
        out["hospitals"] = {
            "total": int(len(hosp)),
            "rated": int(len(rated)),
            "mean_rating": float(rated.mean()) if len(rated) else None,
        }
        years = repo.geo_variation_years(api.engine)
        if years:
            gv = repo.geo_variation(api.engine, "State" if st else "National", state=st, year=max(years))
            nat = repo.geo_variation(api.engine, "National", year=max(years))
            if not gv.empty:
                out["spending"] = {
                    "year": max(years),
                    "std_per_capita": float(gv["std_payment_per_capita"].iloc[0]),
                    "us_std_per_capita": float(nat["std_payment_per_capita"].iloc[0]) if not nat.empty else None,
                }
        out["counts"] = {
            "counties": int(repo.places_county(api.engine, "DIABETES", "AgeAdjPrv", st)["county_fips"].nunique()),
            "places_rows": int(counts.get("cdc_places_county", 0)),
            "hospital_measure_rows": int(counts.get("cms_hospital_measures", 0)),
            "studies": int(counts.get("ct_studies", 0)),
        }
        return out

    data = api.cache.get_or_set(("overview", st), build)
    return envelope(
        data, sources=provenance(api, "cdc_cdi_state", "cdc_places_county", "cms_hospital_general", "cms_geo_variation")
    )


# ----------------------------------------------------------------- CDC


@router.get("/places/measures")
def places_measures(api: Api) -> dict[str, Any]:
    frame = api.cache.get_or_set(("places_measures",), lambda: repo.places_measures(api.engine))
    rows = records(frame)
    for row in rows:
        row["cdi_question_id"] = PLACES_TO_CDI.get(row["measure_id"])
    return envelope(rows, sources=provenance(api, "cdc_places_county", "cdc_places_dictionary"))


@router.get("/places/counties")
def places_counties(api: Api, measure_id: str, value_type: ValueType, geo: StateParam = None) -> Response:
    st = _state_or_none(geo)
    return cached_json(
        api, ("places_county", measure_id, value_type, st), lambda: _places_counties(api, measure_id, value_type, st)
    )


def _places_counties(api: ApiState, measure_id: str, value_type: str, st: str | None) -> dict[str, Any]:
    frame = repo.places_county(api.engine, measure_id, value_type, st)
    cols = [
        "county_fips",
        "county_name",
        "state_abbr",
        "year",
        "value",
        "low_ci",
        "high_ci",
        "total_population",
        "lat",
        "lon",
    ]
    meta: dict[str, Any] = {}
    if not frame.empty:
        values = frame["value"].dropna()
        meta = {
            "measure": str(frame["measure"].iloc[0]),
            "short_name": str(frame["short_name"].iloc[0]),
            "value_type": str(frame["value_type"].iloc[0]),
            "year": int(frame["year"].max()),
            "n": int(values.size),
            "missing": int(frame["value"].isna().sum()),
            "median": float(values.median()) if values.size else None,
        }
    national = repo.places_national(api.engine, value_type)
    nat_row = national[national["measure_id"] == measure_id]
    meta["us_modeled"] = float(nat_row["value"].iloc[0]) if not nat_row.empty else None
    return envelope(
        records(frame[cols]) if not frame.empty else [], summary=meta, sources=provenance(api, "cdc_places_county")
    )


@router.get("/places/profile")
def places_profile(api: Api, county_fips: str, value_type: ValueType) -> dict[str, Any]:
    profile = repo.places_county_profile(api.engine, county_fips, value_type)
    if profile.empty:
        return envelope([], sources=provenance(api, "cdc_places_county"))
    st = str(profile["state_abbr"].iloc[0])

    def reference() -> pd.DataFrame:
        medians = repo.places_medians(api.engine, value_type, st).rename(columns={"median": "state_median"})
        nat = repo.places_national(api.engine, value_type).rename(columns={"value": "us_value"})
        return medians[["measure_id", "state_median"]].merge(
            nat[["measure_id", "us_value"]], on="measure_id", how="outer"
        )

    merged = profile.merge(
        api.cache.get_or_set(("places_reference", value_type, st), reference), on="measure_id", how="left"
    )
    return envelope(
        records(merged),
        county_name=str(profile["county_name"].iloc[0]),
        state=st,
        sources=provenance(api, "cdc_places_county"),
    )


@router.get("/cdi/indicators")
def cdi_indicators(api: Api) -> dict[str, Any]:
    return envelope(records(repo.cdi_indicators(api.engine)), sources=provenance(api, "cdc_cdi_state"))


@router.get("/cdi/values")
def cdi_values(
    api: Api,
    question_id: str,
    value_type: Annotated[str, Query(pattern="^(AGEADJPREV|CRDPREV)$")],
    location: Annotated[str | None, Query(max_length=2)] = None,
    year: Annotated[int | None, Query(ge=1990, le=2100)] = None,
) -> dict[str, Any]:
    loc = location.upper() if location else None
    frame = repo.cdi_values(api.engine, question_id, value_type, location=loc, year=year)
    return envelope(records(frame), sources=provenance(api, "cdc_cdi_state"))


# ----------------------------------------------------------------- CMS


@router.get("/cms/hospitals")
def cms_hospitals(api: Api, geo: StateParam = None) -> dict[str, Any]:
    st = _state_or_none(geo)
    frame = api.cache.get_or_set(("hospitals", st), lambda: repo.hospitals(api.engine, st))
    return envelope(
        records(frame),
        sources=provenance(api, "cms_hospital_general", "cms_inpatient_provider", "cms_emergency_wait"),
    )


@router.get("/cms/hospitals/{ccn}/measures")
def cms_hospital_measures(api: Api, ccn: str) -> dict[str, Any]:
    frame = repo.hospital_measures_for(api.engine, ccn.upper())
    rows = records(frame)
    for row in rows:
        row.update(hospital_measure_semantics(row["measure_id"]))
    return envelope(
        rows,
        sources=provenance(api, *PDC_MEASURE_KEYS),
    )


@router.get("/cms/measures")
def cms_measure_catalog(api: Api) -> dict[str, Any]:
    frame = api.cache.get_or_set(("measure_catalog",), lambda: repo.hospital_measure_catalog(api.engine))
    rows = records(frame[frame["hospitals_reporting"] > 0]) if not frame.empty else []
    for row in rows:
        row.update(hospital_measure_semantics(row["measure_id"]))
    titles = {api.specs[k].dataset_id: api.specs[k].title for k in PDC_MEASURE_KEYS}
    return envelope(rows, datasets=titles)


@router.get("/cms/measures/{measure_id}/distribution")
def cms_measure_distribution(api: Api, measure_id: str, geo: StateParam = None) -> dict[str, Any]:
    st = _state_or_none(geo)
    local = repo.measure_distribution(api.engine, measure_id, st)
    national = repo.measure_distribution(api.engine, measure_id, None)
    keys = {api.specs[k].dataset_id: k for k in PDC_MEASURE_KEYS}
    catalog = repo.hospital_measure_catalog(api.engine)
    ds = catalog.loc[catalog["measure_id"] == measure_id, "dataset_id"]
    sources = provenance(api, keys[ds.iloc[0]]) if not ds.empty and ds.iloc[0] in keys else []
    return envelope(
        records(local),
        national_scores=[float(v) for v in national["score"].dropna()],
        national_median=float(national["score"].median()) if national["score"].notna().any() else None,
        semantics=hospital_measure_semantics(measure_id),
        sources=sources,
    )


@router.get("/cms/spending/years")
def spending_years(api: Api) -> dict[str, Any]:
    return envelope(repo.geo_variation_years(api.engine))


@router.get("/cms/spending")
def spending(
    api: Api,
    level: Annotated[str, Query(pattern="^(National|State|County)$")],
    geo: StateParam = None,
    year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
) -> dict[str, Any]:
    st = _state_or_none(geo)
    frame = api.cache.get_or_set(
        ("gv", level, st, year), lambda: repo.geo_variation(api.engine, level, state=st, year=year)
    )
    return envelope(records(frame), sources=provenance(api, "cms_geo_variation"))


# ----------------------------------------------------------------- boundaries


def _client(api: ApiState) -> ApiClient:
    return ApiClient(api.settings.http)


@router.get("/geo/national/{kind}")
def national_boundaries(api: Api, kind: str) -> dict[str, Any]:
    def build() -> dict:
        with _client(api) as client:
            return census.load_or_fetch_national_geojson(
                client, api.settings.census["tigerweb_county_url"], api.settings.storage.reference_dir, kind
            )

    return envelope(api.cache.get_or_set(("geo_national", kind), build), source="U.S. Census Bureau TIGERweb")


@router.get("/geo/counties/{state_code}")
def state_county_boundaries(api: Api, state_code: str) -> dict[str, Any]:
    if get_state(state_code) is None:
        raise repo.QueryError(f"Unknown state code: {state_code!r}")
    fips = state_fips(state_code)

    def build() -> dict:
        with _client(api) as client:
            return census.load_or_fetch_county_geojson(
                client,
                api.settings.census["tigerweb_county_url"],
                api.settings.storage.reference_dir,
                fips,
                float(api.settings.census.get("simplify_tolerance_degrees", 0.01)),
            )

    return envelope(api.cache.get_or_set(("geo_counties", fips), build), source="U.S. Census Bureau TIGERweb")
