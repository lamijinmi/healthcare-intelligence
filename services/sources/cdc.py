"""CDC Socrata adapters: PLACES county estimates and U.S. Chronic Disease Indicators.

Endpoint pattern: https://data.cdc.gov/resource/{dataset_id}.json (SODA API).
Pagination uses $limit/$offset with a stable $order so pages never overlap.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator, Sequence

import pandas as pd

from services.geography import (
    abbr_from_fips,
    county_matches_state,
    is_valid_state_abbr,
    normalize_county_fips,
)
from services.http import ApiClient, ApiError
from services.sources.base import ColumnInfo, PageGuard, SourceMetadata, epoch_to_iso
from services.validation import (
    ValidationReport,
    as_frame,
    clean_text,
    count_unparseable,
    drop_duplicate_keys,
    drop_invalid,
    flag_out_of_range,
    require_columns,
    to_int,
    to_numeric,
)

log = logging.getLogger(__name__)

_DATASET_ID_RE = re.compile(r"^[a-z0-9]{4}-[a-z0-9]{4}$")
_SOQL_TOKEN_RE = re.compile(r"^[A-Za-z0-9_]+$")

PLACES_SELECT = (
    "year,stateabbr,statedesc,locationname,locationid,datasource,category,categoryid,"
    "measure,measureid,short_question_text,data_value_unit,data_value_type,datavaluetypeid,"
    "data_value,data_value_footnote_symbol,data_value_footnote,low_confidence_limit,"
    "high_confidence_limit,totalpopulation,totalpop18plus,geolocation"
)
PLACES_REQUIRED = {"year", "stateabbr", "locationname", "locationid", "measureid", "datavaluetypeid"}

CDI_SELECT = (
    "yearstart,yearend,locationabbr,locationdesc,locationid,datasource,topic,topicid,question,"
    "questionid,datavaluetype,datavaluetypeid,datavalueunit,datavalue,lowconfidencelimit,"
    "highconfidencelimit,datavaluefootnotesymbol,datavaluefootnote,stratificationcategoryid1,"
    "stratificationid1,stratification1"
)
CDI_REQUIRED = {"yearstart", "yearend", "locationabbr", "questionid", "datavaluetypeid"}
CDI_NATIONAL_ABBR = "US"
PLACES_NATIONAL_ABBR = "US"
PLACES_NATIONAL_COLUMNS = [
    "release",
    "year",
    "measure_id",
    "measure",
    "short_name",
    "category",
    "value_type_id",
    "value_type",
    "unit",
    "value",
    "low_ci",
    "high_ci",
    "total_population",
]

# Map PLACES county measures to the matching CDI state indicator (same BRFSS
# question wording), so state context and county detail stay definitionally aligned.
PLACES_TO_CDI: dict[str, str] = {
    "DIABETES": "DIA01",
    "OBESITY": "NPW14",
    "BPHIGH": "CVD01",
    "HIGHCHOL": "CVD03",
    "LPA": "NPW06",
    "CSMOKING": "TOB04",
    "CASTHMA": "AST02",
    "COPD": "COPD01",
    "DEPRESSION": "MEN02",
    "MHLTH": "MEN05",
    "GHLTH": "HEA01",
    "ACCESS2": "NMED09",
    "CHECKUP": "NMED12",
    "ARTHRITIS": "ART01",
    "DISABILITY": "DIS01",
}


def validate_dataset_id(dataset_id: str) -> str:
    if not _DATASET_ID_RE.fullmatch(dataset_id or ""):
        raise ValueError(f"Not a Socrata dataset id: {dataset_id!r}")
    return dataset_id


def resource_url(domain: str, dataset_id: str) -> str:
    return f"https://{domain}/resource/{validate_dataset_id(dataset_id)}.json"


def _token_headers(app_token: str | None) -> dict[str, str] | None:
    return {"X-App-Token": app_token} if app_token else None


def fetch_metadata(client: ApiClient, domain: str, dataset_id: str, app_token: str | None = None) -> SourceMetadata:
    """Dataset title, last-updated time, license and column dictionary."""
    url = f"https://{domain}/api/views/{validate_dataset_id(dataset_id)}.json"
    view = client.get_json(url, headers=_token_headers(app_token)).data
    if not isinstance(view, dict) or "name" not in view:
        raise ApiError("Unexpected Socrata metadata payload", url=url)
    columns = tuple(
        ColumnInfo(
            field=str(col.get("fieldName", "")),
            label=str(col.get("name", "")),
            dtype=str(col.get("dataTypeName", "")),
            description=str(col.get("description", "") or ""),
        )
        for col in view.get("columns", [])
        if not str(col.get("fieldName", "")).startswith(":@")
    )
    license_info = view.get("license") or {}
    return SourceMetadata(
        dataset_id=dataset_id,
        title=str(view["name"]),
        source_updated_at=epoch_to_iso(view.get("rowsUpdatedAt")),
        landing_page=f"https://{domain}/d/{dataset_id}",
        dictionary_url=f"https://{domain}/d/{dataset_id}#column-menu",
        license=license_info.get("name"),
        description=(view.get("description") or "")[:2000],
        columns=columns,
    )


def iter_pages(
    client: ApiClient,
    domain: str,
    dataset_id: str,
    *,
    select: str,
    where: str | None = None,
    order: str = ":id",
    page_size: int = 50_000,
    app_token: str | None = None,
    max_rows: int | None = None,
) -> Iterator[tuple[str, list[dict]]]:
    """Yield (request_url, records) per page until the dataset is exhausted."""
    url = resource_url(domain, dataset_id)
    guard = PageGuard(url)
    offset = 0
    while True:
        limit = page_size if max_rows is None else min(page_size, max_rows - offset)
        if limit <= 0:
            return
        params: dict[str, str | int] = {"$select": select, "$order": order, "$limit": limit, "$offset": offset}
        if where:
            params["$where"] = where
        response = client.get_json(url, params=params, headers=_token_headers(app_token))
        page = response.data
        if not isinstance(page, list):
            raise ApiError("Socrata returned a non-list page", url=response.url)
        if not page:
            return
        guard.check(page)
        yield response.url, page
        if len(page) < limit:
            return
        offset += len(page)


def cdi_where(question_ids: Sequence[str]) -> str:
    """SoQL filter for overall, BRFSS, crude + age-adjusted prevalence rows."""
    safe = [q for q in question_ids if _SOQL_TOKEN_RE.fullmatch(q)]
    if len(safe) != len(question_ids):
        raise ValueError("CDI question ids must be alphanumeric")
    quoted = ",".join(f"'{q}'" for q in safe)
    return (
        "datasource='BRFSS' AND stratificationcategoryid1='OVERALL' "
        "AND datavaluetypeid in('CRDPREV','AGEADJPREV') "
        f"AND questionid in({quoted})"
    )


def _point(geo: object) -> tuple[float | None, float | None]:
    if isinstance(geo, dict):
        coords = geo.get("coordinates")
        if isinstance(coords, list) and len(coords) == 2:
            try:
                return float(coords[1]), float(coords[0])
            except (TypeError, ValueError):
                return None, None
    return None, None


def parse_places(
    records: list[dict] | pd.DataFrame, release: str
) -> tuple[pd.DataFrame, pd.DataFrame, ValidationReport]:
    """Normalize PLACES records into (county rows, national rows, report).

    The county dataset also carries national estimates (stateabbr 'US',
    locationid '59'); those are split into their own frame instead of being
    mistaken for malformed counties.
    """
    report = ValidationReport("cdc_places_county", rows_in=len(records))
    if len(records) == 0:
        return pd.DataFrame(), pd.DataFrame(), report
    require_columns(records, PLACES_REQUIRED, report.dataset_key)
    raw = as_frame(records).copy(deep=False)
    for col in PLACES_SELECT.split(","):
        if col not in raw.columns:
            raw[col] = None

    lat_lon = [_point(g) for g in raw["geolocation"]]
    value = to_numeric(raw["data_value"])
    df = pd.DataFrame(
        {
            "release": release,
            "year": to_int(raw["year"]),
            "state_abbr": clean_text(raw["stateabbr"]).str.upper(),
            "state_name": clean_text(raw["statedesc"]),
            "county_name": clean_text(raw["locationname"]),
            "county_fips": [normalize_county_fips(v) for v in raw["locationid"]],
            "category_id": clean_text(raw["categoryid"]),
            "category": clean_text(raw["category"]),
            "measure_id": clean_text(raw["measureid"]).str.upper(),
            "measure": clean_text(raw["measure"]),
            "short_name": clean_text(raw["short_question_text"]),
            "value_type_id": clean_text(raw["datavaluetypeid"]),
            "value_type": clean_text(raw["data_value_type"]),
            "unit": clean_text(raw["data_value_unit"]),
            "value": value,
            "low_ci": to_numeric(raw["low_confidence_limit"]),
            "high_ci": to_numeric(raw["high_confidence_limit"]),
            "footnote_symbol": clean_text(raw["data_value_footnote_symbol"]),
            "footnote": clean_text(raw["data_value_footnote"]),
            "total_population": to_int(raw["totalpopulation"]),
            "total_pop_18plus": to_int(raw["totalpop18plus"]),
            "lat": [p[0] for p in lat_lon],
            "lon": [p[1] for p in lat_lon],
            "data_source": clean_text(raw["datasource"]),
        }
    )

    bad_parse = count_unparseable(raw["data_value"], value)
    if bad_parse:
        report.note(f"{bad_parse} data_value entries were non-numeric and stored as NULL")

    is_national = (df["state_abbr"] == PLACES_NATIONAL_ABBR).fillna(False).astype(bool)
    national = df.loc[is_national, PLACES_NATIONAL_COLUMNS].reset_index(drop=True)
    national = national[national["measure_id"].notna() & national["value_type_id"].notna()]
    national = national.drop_duplicates(subset=["release", "measure_id", "value_type_id"]).reset_index(drop=True)
    if len(national):
        report.note(f"{len(national)} national (United States) estimates stored separately from county rows")
    df = df.loc[~is_national].reset_index(drop=True)

    df = drop_invalid(df, df["county_fips"].isna(), "missing or malformed county FIPS", report)
    state_ok = pd.Series(
        [county_matches_state(f, s) for f, s in zip(df["county_fips"], df["state_abbr"], strict=True)],
        index=df.index,
    )
    df = drop_invalid(df, ~state_ok, "county FIPS prefix does not match state code", report)
    df = drop_invalid(df, df["measure_id"].isna() | df["value_type_id"].isna(), "missing measure or value type", report)
    pct = df["unit"].fillna("%") == "%"
    df = drop_invalid(df, pct & flag_out_of_range(df["value"], 0, 100), "prevalence outside 0-100%", report)

    ci_bad = (
        df["value"].notna()
        & df["low_ci"].notna()
        & df["high_ci"].notna()
        & ((df["low_ci"] > df["value"]) | (df["high_ci"] < df["value"]))
    )
    if int(ci_bad.sum()):
        report.note(f"{int(ci_bad.sum())} rows have a value outside their own confidence interval (kept, flagged)")
    missing = int(df["value"].isna().sum())
    if missing:
        report.note(f"{missing} rows have no published estimate (suppressed or unavailable); kept as NULL")

    df = drop_duplicate_keys(df, ["release", "county_fips", "measure_id", "value_type_id"], report)
    report.rows_out = len(df)
    return df, national, report


def parse_cdi(records: list[dict] | pd.DataFrame) -> tuple[pd.DataFrame, ValidationReport]:
    """Normalize Chronic Disease Indicators rows into ``cdc_cdi_state``."""
    report = ValidationReport("cdc_cdi_state", rows_in=len(records))
    if len(records) == 0:
        return pd.DataFrame(), report
    require_columns(records, CDI_REQUIRED, report.dataset_key)
    raw = as_frame(records).copy(deep=False)
    for col in CDI_SELECT.split(","):
        if col not in raw.columns:
            raw[col] = None

    value = to_numeric(raw["datavalue"])
    df = pd.DataFrame(
        {
            "year_start": to_int(raw["yearstart"]),
            "year_end": to_int(raw["yearend"]),
            "location_abbr": clean_text(raw["locationabbr"]).str.upper(),
            "location_name": clean_text(raw["locationdesc"]),
            "location_fips": clean_text(raw["locationid"]).str.zfill(2),
            "topic_id": clean_text(raw["topicid"]),
            "topic": clean_text(raw["topic"]),
            "question_id": clean_text(raw["questionid"]).str.upper(),
            "question": clean_text(raw["question"]),
            "value_type_id": clean_text(raw["datavaluetypeid"]).str.upper(),
            "value_type": clean_text(raw["datavaluetype"]),
            "unit": clean_text(raw["datavalueunit"]),
            "value": value,
            "low_ci": to_numeric(raw["lowconfidencelimit"]),
            "high_ci": to_numeric(raw["highconfidencelimit"]),
            "footnote_symbol": clean_text(raw["datavaluefootnotesymbol"]),
            "footnote": clean_text(raw["datavaluefootnote"]),
            "stratification_id": clean_text(raw["stratificationid1"]),
            "data_source": clean_text(raw["datasource"]),
        }
    )
    bad_parse = count_unparseable(raw["datavalue"], value)
    if bad_parse:
        report.note(f"{bad_parse} datavalue entries were non-numeric and stored as NULL")

    loc_ok = df["location_abbr"].isin([CDI_NATIONAL_ABBR]) | df["location_abbr"].map(
        lambda a: is_valid_state_abbr(a) if isinstance(a, str) else False
    )
    df = drop_invalid(df, ~loc_ok.astype(bool), "unknown location code", report)
    mismatch = (df["location_abbr"] != CDI_NATIONAL_ABBR) & (
        df["location_fips"].map(abbr_from_fips) != df["location_abbr"]
    )
    df = drop_invalid(df, mismatch, "location FIPS does not match location code", report)
    df = drop_invalid(df, df["year_start"].isna() | df["year_end"].isna(), "missing reporting year", report)
    df = drop_invalid(df, flag_out_of_range(df["value"], 0, 100), "prevalence outside 0-100%", report)

    suppressed = int(df["value"].isna().sum())
    if suppressed:
        report.note(f"{suppressed} rows suppressed or unavailable (value NULL, footnote retained)")

    df = drop_duplicate_keys(
        df, ["question_id", "location_abbr", "year_start", "year_end", "value_type_id", "stratification_id"], report
    )
    report.rows_out = len(df)
    return df, report


def parse_places_dictionary(records: list[dict] | pd.DataFrame) -> tuple[pd.DataFrame, ValidationReport]:
    """PLACES measure definitions (measure id, full name, category, BRFSS frequency)."""
    report = ValidationReport("cdc_places_dictionary", rows_in=len(records))
    if len(records) == 0:
        return pd.DataFrame(), report
    require_columns(records, {"measureid", "measure_full_name"}, report.dataset_key)
    raw = as_frame(records).copy(deep=False)
    for col in ("measure_short_name", "categoryid", "category_name", "frequency_brfss_year"):
        if col not in raw.columns:
            raw[col] = None
    df = pd.DataFrame(
        {
            "measure_id": clean_text(raw["measureid"]).str.upper(),
            "measure_full_name": clean_text(raw["measure_full_name"]),
            "short_name": clean_text(raw["measure_short_name"]),
            "category_id": clean_text(raw["categoryid"]),
            "category": clean_text(raw["category_name"]),
            "brfss_frequency": clean_text(raw["frequency_brfss_year"]),
        }
    )
    df = drop_invalid(df, df["measure_id"].isna(), "missing measure id", report)
    df = drop_duplicate_keys(df, ["measure_id"], report)
    report.rows_out = len(df)
    return df, report
