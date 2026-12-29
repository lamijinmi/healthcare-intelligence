"""CMS adapters.

Two different APIs, deliberately kept separate:

* Provider Data Catalog (DKAN): ``/provider-data/api/1/datastore/query/{id}/0``
  — hospital characteristics and quality measures (``limit`` <= 1500).
* data.cms.gov data API: ``/data-api/v1/dataset/{uuid}/data`` — Medicare
  utilization and spending public use files (``size`` <= 5000).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator, Mapping

import pandas as pd

from services.geography import abbr_from_fips, is_valid_state_abbr, normalize_county_fips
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
    parse_us_date,
    require_columns,
    to_int,
    to_numeric,
)

log = logging.getLogger(__name__)

_PDC_ID_RE = re.compile(r"^[a-z0-9]{4}-[a-z0-9]{4}$")
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_CCN_RE = re.compile(r"^[0-9A-Z]{6}$")
_DATA_YEAR_RE = re.compile(r"_dy(\d{2})_", re.IGNORECASE)

PDC_MAX_LIMIT = 1500
DATA_API_MAX_SIZE = 5000

HOSPITAL_REQUIRED = {"facility_id", "facility_name", "state", "hospital_type", "hospital_overall_rating"}
MEASURE_REQUIRED = {"facility_id", "state", "measure_id", "measure_name", "score"}

GEO_VARIATION_COLUMNS: dict[str, str] = {
    "YEAR": "year",
    "BENE_GEO_LVL": "geo_level",
    "BENE_AGE_LVL": "age_level",
    "BENE_GEO_DESC": "geo_desc",
    "BENE_GEO_CD": "geo_code",
    "BENES_TOTAL_CNT": "benes_total",
    "BENES_OM_CNT": "benes_ffs",
    "BENES_MA_CNT": "benes_ma",
    "MA_PRTCPTN_RATE": "ma_participation_rate",
    "BENE_AVG_AGE": "avg_age",
    "BENE_FEML_PCT": "female_pct",
    "BENE_DUAL_PCT": "dual_pct",
    "TOT_MDCR_PYMT_AMT": "total_payment",
    "TOT_MDCR_PYMT_PC": "payment_per_capita",
    "TOT_MDCR_STDZD_PYMT_PC": "std_payment_per_capita",
    "IP_MDCR_PYMT_PC": "ip_payment_pc",
    "OP_MDCR_PYMT_PC": "op_payment_pc",
    "SNF_MDCR_PYMT_PC": "snf_payment_pc",
    "HH_MDCR_PYMT_PC": "hh_payment_pc",
    "HOSPC_MDCR_PYMT_PC": "hospice_payment_pc",
    "EM_MDCR_PYMT_PC": "em_payment_pc",
    "PRCDRS_MDCR_PYMT_PC": "procedures_payment_pc",
    "IMGNG_MDCR_PYMT_PC": "imaging_payment_pc",
    "TESTS_MDCR_PYMT_PC": "tests_payment_pc",
    "DME_MDCR_PYMT_PC": "dme_payment_pc",
    "IP_CVRD_STAYS_PER_1000_BENES": "ip_stays_per_1000",
    "ER_VISITS_PER_1000_BENES": "er_visits_per_1000",
    "ACUTE_HOSP_READMSN_PCT": "readmission_rate",
    "PQI03_DBTS_AGE_65_74": "pqi03_diabetes_65_74",
    "PQI08_CHF_AGE_65_74": "pqi08_chf_65_74",
}

INPATIENT_COLUMNS: dict[str, str] = {
    "Rndrng_Prvdr_CCN": "ccn",
    "Rndrng_Prvdr_Org_Name": "provider_name",
    "Rndrng_Prvdr_City": "city",
    "Rndrng_Prvdr_State_Abrvtn": "state",
    "Rndrng_Prvdr_State_FIPS": "state_fips",
    "Rndrng_Prvdr_Zip5": "zip5",
    "Rndrng_Prvdr_RUCA": "ruca",
    "Rndrng_Prvdr_RUCA_Desc": "ruca_desc",
    "Tot_Benes": "total_benes",
    "Tot_Dschrgs": "total_discharges",
    "Tot_Cvrd_Days": "total_covered_days",
    "Tot_Days": "total_days",
    "Tot_Submtd_Cvrd_Chrg": "total_submitted_charges",
    "Tot_Pymt_Amt": "total_payment",
    "Tot_Mdcr_Pymt_Amt": "total_medicare_payment",
    "Bene_Avg_Age": "bene_avg_age",
    "Bene_Avg_Risk_Scre": "bene_avg_risk_score",
    "Bene_Dual_Cnt": "bene_dual_count",
}


def _check_pdc_id(dataset_id: str) -> str:
    if not _PDC_ID_RE.fullmatch(dataset_id or ""):
        raise ValueError(f"Not a Provider Data Catalog dataset id: {dataset_id!r}")
    return dataset_id


def _check_uuid(uuid: str) -> str:
    if not _UUID_RE.fullmatch(uuid or ""):
        raise ValueError(f"Not a data.cms.gov dataset uuid: {uuid!r}")
    return uuid


# --------------------------------------------------------------------------- PDC


def fetch_pdc_metadata(client: ApiClient, base_url: str, dataset_id: str) -> SourceMetadata:
    url = f"{base_url}/metastore/schemas/dataset/items/{_check_pdc_id(dataset_id)}"
    meta = client.get_json(url).data
    if not isinstance(meta, dict) or "title" not in meta:
        raise ApiError("Unexpected Provider Data Catalog metadata payload", url=url)
    distribution = (meta.get("distribution") or [{}])[0]
    return SourceMetadata(
        dataset_id=dataset_id,
        title=str(meta["title"]),
        source_updated_at=meta.get("modified"),
        landing_page=meta.get("landingPage"),
        dictionary_url=distribution.get("describedBy"),
        license="U.S. Government work (public domain); see CMS data use terms",
        description=str(meta.get("description", ""))[:2000],
    )


def iter_pdc_pages(
    client: ApiClient,
    base_url: str,
    dataset_id: str,
    *,
    page_size: int = PDC_MAX_LIMIT,
    state: str | None = None,
    measure_id: str | None = None,
    max_rows: int | None = None,
) -> Iterator[tuple[str, list[dict], int | None]]:
    """Yield (url, rows, total_count) for each page of a PDC datastore query."""
    url = f"{base_url}/datastore/query/{_check_pdc_id(dataset_id)}/0"
    guard = PageGuard(url)
    size = min(page_size, PDC_MAX_LIMIT)
    offset = 0
    total: int | None = None
    while True:
        params: dict[str, str | int] = {
            "limit": size,
            "offset": offset,
            "count": "true" if offset == 0 else "false",
            "schema": "false",
            "keys": "true",
        }
        if state and not is_valid_state_abbr(state):
            raise ValueError(f"Invalid state filter: {state!r}")
        filters = {"state": state and state.upper(), "measure_id": measure_id}
        for i, (name, value) in enumerate((k, v) for k, v in filters.items() if v):
            params.update(
                {
                    f"conditions[{i}][property]": name,
                    f"conditions[{i}][value]": value,
                    f"conditions[{i}][operator]": "=",
                }
            )
        response = client.get_json(url, params=params)
        payload = response.data
        if not isinstance(payload, dict) or "results" not in payload:
            raise ApiError("Provider Data Catalog returned an unexpected page", url=response.url)
        if total is None and isinstance(payload.get("count"), int):
            total = payload["count"]
        rows = payload["results"]
        if not rows:
            return
        guard.check(rows)
        yield response.url, rows, total
        offset += len(rows)
        if len(rows) < size or (total is not None and offset >= total) or (max_rows and offset >= max_rows):
            return


def parse_hospitals(records: list[dict] | pd.DataFrame) -> tuple[pd.DataFrame, ValidationReport]:
    """Hospital General Information -> ``cms_hospitals``."""
    report = ValidationReport("cms_hospital_general", rows_in=len(records))
    if len(records) == 0:
        return pd.DataFrame(), report
    require_columns(records, HOSPITAL_REQUIRED, report.dataset_key)
    raw = as_frame(records).copy(deep=False)

    def col(name: str) -> pd.Series:
        return raw[name] if name in raw.columns else pd.Series([None] * len(raw), index=raw.index)

    rating = to_numeric(col("hospital_overall_rating"))
    df = pd.DataFrame(
        {
            "facility_id": clean_text(col("facility_id")).str.upper(),
            "facility_name": clean_text(col("facility_name")),
            "address": clean_text(col("address")),
            "city": clean_text(col("citytown")),
            "state": clean_text(col("state")).str.upper(),
            "zip_code": clean_text(col("zip_code")).str[:5],
            "county_name": clean_text(col("countyparish")),
            "phone": clean_text(col("telephone_number")),
            "hospital_type": clean_text(col("hospital_type")),
            "ownership": clean_text(col("hospital_ownership")),
            "emergency_services": clean_text(col("emergency_services")),
            "birthing_friendly": clean_text(col("meets_criteria_for_birthing_friendly_designation")),
            "overall_rating": rating.round().astype("Int64"),
            "rating_footnote": clean_text(col("hospital_overall_rating_footnote")),
            "mort_measures": to_int(col("count_of_facility_mort_measures")),
            "mort_better": to_int(col("count_of_mort_measures_better")),
            "mort_worse": to_int(col("count_of_mort_measures_worse")),
            "safety_measures": to_int(col("count_of_facility_safety_measures")),
            "safety_better": to_int(col("count_of_safety_measures_better")),
            "safety_worse": to_int(col("count_of_safety_measures_worse")),
            "readm_measures": to_int(col("count_of_facility_readm_measures")),
            "readm_better": to_int(col("count_of_readm_measures_better")),
            "readm_worse": to_int(col("count_of_readm_measures_worse")),
            "pt_exp_measures": to_int(col("count_of_facility_pt_exp_measures")),
            "te_measures": to_int(col("count_of_facility_te_measures")),
        }
    )
    bad_ccn = ~df["facility_id"].fillna("").str.fullmatch(_CCN_RE.pattern)
    df = drop_invalid(df, bad_ccn, "facility id is not a 6-character CMS Certification Number", report)
    bad_state = ~df["state"].map(lambda s: is_valid_state_abbr(s) if isinstance(s, str) else False).astype(bool)
    df = drop_invalid(df, bad_state, "unknown state code", report)
    out_of_range = flag_out_of_range(df["overall_rating"].astype("float64"), 1, 5)
    df.loc[out_of_range, "overall_rating"] = pd.NA
    if int(out_of_range.sum()):
        report.note(f"{int(out_of_range.sum())} star ratings outside 1-5 set to NULL")
    unrated = int(df["overall_rating"].isna().sum())
    report.note(f"{unrated} hospitals have no overall star rating (CMS footnotes explain why)")
    df = drop_duplicate_keys(df, ["facility_id"], report)
    report.rows_out = len(df)
    return df, report


def parse_hospital_measures(
    records: list[dict] | pd.DataFrame, dataset_id: str
) -> tuple[pd.DataFrame, ValidationReport]:
    """Long-format hospital measures (quality, spending, emergency waits) -> ``cms_hospital_measures``."""
    report = ValidationReport(f"cms_measures:{dataset_id}", rows_in=len(records))
    if len(records) == 0:
        return pd.DataFrame(), report
    require_columns(records, MEASURE_REQUIRED, report.dataset_key)
    raw = as_frame(records).copy(deep=False)

    def col(name: str) -> pd.Series:
        return raw[name] if name in raw.columns else pd.Series([None] * len(raw), index=raw.index)

    score = to_numeric(col("score"))
    df = pd.DataFrame(
        {
            "dataset_id": dataset_id,
            "facility_id": clean_text(col("facility_id")).str.upper(),
            "state": clean_text(col("state")).str.upper(),
            "measure_id": clean_text(col("measure_id")),
            "measure_name": clean_text(col("measure_name")),
            "compared_to_national": clean_text(col("compared_to_national")),
            "denominator": to_numeric(col("denominator")),
            "score": score,
            "score_text": clean_text(col("score")),
            "lower_estimate": to_numeric(col("lower_estimate")),
            "higher_estimate": to_numeric(col("higher_estimate")),
            "footnote": clean_text(col("footnote")),
            "start_date": [parse_us_date(v) for v in col("start_date")],
            "end_date": [parse_us_date(v) for v in col("end_date")],
        }
    )
    unparseable = count_unparseable(col("score"), score)
    if unparseable:
        report.note(f"{unparseable} scores were non-numeric text (kept in score_text)")
    bad_ccn = ~df["facility_id"].fillna("").str.fullmatch(_CCN_RE.pattern)
    df = drop_invalid(df, bad_ccn, "facility id is not a 6-character CMS Certification Number", report)
    df = drop_invalid(df, df["measure_id"].isna(), "missing measure id", report)
    unavailable = int(df["score"].isna().sum())
    if unavailable:
        report.note(f"{unavailable} hospital-measure rows have no reportable score ('Not Available'); kept as NULL")
    df = drop_duplicate_keys(df, ["dataset_id", "facility_id", "measure_id"], report)
    report.rows_out = len(df)
    return df, report


# ---------------------------------------------------------------------- data API


def fetch_data_api_metadata(client: ApiClient, base_url: str, uuid: str, title: str) -> SourceMetadata:
    url = f"{base_url}/dataset/{_check_uuid(uuid)}/data-viewer"
    payload = client.get_json(url, params={"size": 0}).data
    meta = payload.get("meta") if isinstance(payload, dict) else None
    if not isinstance(meta, dict):
        raise ApiError("Unexpected data.cms.gov data-viewer payload", url=url)
    file_meta = meta.get("data_file_meta_data") or {}
    columns = tuple(ColumnInfo(field=str(h), label=str(h)) for h in meta.get("headers", []))
    return SourceMetadata(
        dataset_id=uuid,
        title=title,
        source_updated_at=epoch_to_iso(file_meta.get("csvFileModifiedTime")),
        landing_page=f"https://data.cms.gov/data-api/v1/dataset/{uuid}/data-viewer",
        dictionary_url=None,
        license="U.S. Government work (public domain); see CMS data use terms",
        description=str(meta.get("data_file_name", "")),
        columns=columns,
    )


def data_year_from_file_name(file_name: str | None) -> int | None:
    """CMS file names embed the data year, e.g. ``..._dy24_prv.csv`` -> 2024."""
    if not file_name:
        return None
    match = _DATA_YEAR_RE.search(file_name)
    return 2000 + int(match.group(1)) if match else None


def iter_data_api_pages(
    client: ApiClient,
    base_url: str,
    uuid: str,
    *,
    columns: list[str] | None = None,
    filters: Mapping[str, str] | None = None,
    page_size: int = DATA_API_MAX_SIZE,
    max_rows: int | None = None,
) -> Iterator[tuple[str, list[dict]]]:
    url = f"{base_url}/dataset/{_check_uuid(uuid)}/data"
    guard = PageGuard(url)
    size = min(page_size, DATA_API_MAX_SIZE)
    offset = 0
    while True:
        params: dict[str, str | int] = {"size": size, "offset": offset}
        if columns:
            params["column"] = ",".join(columns)
        for key, value in (filters or {}).items():
            params[f"filter[{key}]"] = value
        response = client.get_json(url, params=params)
        rows = response.data
        if not isinstance(rows, list):
            raise ApiError("data.cms.gov returned a non-list page", url=response.url)
        if not rows:
            return
        guard.check(rows)
        yield response.url, rows
        offset += len(rows)
        if len(rows) < size or (max_rows and offset >= max_rows):
            return


def parse_geo_variation(records: list[dict] | pd.DataFrame) -> tuple[pd.DataFrame, ValidationReport]:
    """Medicare Geographic Variation (all ages) -> ``cms_geo_variation``."""
    report = ValidationReport("cms_geo_variation", rows_in=len(records))
    if len(records) == 0:
        return pd.DataFrame(), report
    require_columns(records, {"YEAR", "BENE_GEO_LVL", "BENE_GEO_CD", "TOT_MDCR_PYMT_PC"}, report.dataset_key)
    raw = as_frame(records).copy(deep=False)
    df = pd.DataFrame(index=raw.index)
    for source, target in GEO_VARIATION_COLUMNS.items():
        values = raw[source] if source in raw.columns else pd.Series([None] * len(raw), index=raw.index)
        if target in {"geo_level", "geo_desc", "geo_code", "age_level"}:
            df[target] = clean_text(values)
        elif target == "year":
            df[target] = to_int(values)
        else:
            df[target] = to_numeric(values)

    # The API filter requests all-ages rows only; verify rather than trust it.
    not_all_ages = df["age_level"].notna() & (df["age_level"] != "All")
    df = drop_invalid(df, not_all_ages, "age-stratified row (only BENE_AGE_LVL='All' is used)", report)
    df = df.drop(columns="age_level")

    level = df["geo_level"].fillna("")
    county = level == "County"
    state = level == "State"
    df["county_fips"] = [
        normalize_county_fips(c) if is_c else None for c, is_c in zip(df["geo_code"], county, strict=True)
    ]
    df["state_abbr"] = None
    df.loc[state, "state_abbr"] = df.loc[state, "geo_desc"].str.upper()
    df.loc[county, "state_abbr"] = df.loc[county, "county_fips"].map(abbr_from_fips)
    df["county_name"] = None
    df.loc[county, "county_name"] = df.loc[county, "geo_desc"].str.split("-", n=1).str[-1]

    df = drop_invalid(df, ~level.isin(["National", "State", "County"]), "unknown geographic level", report)
    unknown_county = (df["geo_level"] == "County") & df["county_fips"].isna()
    df = drop_invalid(df, unknown_county, "county row without a valid 5-digit FIPS (e.g. 'unknown county')", report)
    bad_state = (df["geo_level"] == "State") & ~df["state_abbr"].map(
        lambda s: is_valid_state_abbr(s) if isinstance(s, str) else False
    ).astype(bool)
    df = drop_invalid(
        df, bad_state, "state-level aggregate that is not a state (e.g. 'Territory', 'ZZ' unknown)", report
    )
    prefix_bad = (df["geo_level"] == "County") & df["state_abbr"].isna()
    df = drop_invalid(df, prefix_bad, "county FIPS has unknown state prefix", report)
    suppressed = int(df["payment_per_capita"].isna().sum())
    if suppressed:
        report.note(f"{suppressed} rows have suppressed per-capita payment (small cells); kept as NULL")
    df["geo_key"] = df["county_fips"].where(df["geo_level"] == "County", df["state_abbr"])
    df.loc[df["geo_level"] == "National", "geo_key"] = "US"
    df = drop_duplicate_keys(df, ["year", "geo_level", "geo_key"], report)
    report.rows_out = len(df)
    return df, report


def parse_inpatient(records: list[dict] | pd.DataFrame, data_year: int | None) -> tuple[pd.DataFrame, ValidationReport]:
    """Medicare Inpatient Hospitals by Provider -> ``cms_inpatient_provider``."""
    report = ValidationReport("cms_inpatient_provider", rows_in=len(records))
    if len(records) == 0:
        return pd.DataFrame(), report
    require_columns(records, {"Rndrng_Prvdr_CCN", "Tot_Dschrgs", "Rndrng_Prvdr_State_Abrvtn"}, report.dataset_key)
    raw = as_frame(records).copy(deep=False)
    df = pd.DataFrame(index=raw.index)
    text_cols = {"ccn", "provider_name", "city", "state", "state_fips", "zip5", "ruca", "ruca_desc"}
    for source, target in INPATIENT_COLUMNS.items():
        values = raw[source] if source in raw.columns else pd.Series([None] * len(raw), index=raw.index)
        df[target] = clean_text(values) if target in text_cols else to_numeric(values)
    df["ccn"] = df["ccn"].str.upper().str.zfill(6)
    df["state"] = df["state"].str.upper()
    df["data_year"] = data_year
    bad_ccn = ~df["ccn"].fillna("").str.fullmatch(_CCN_RE.pattern)
    df = drop_invalid(df, bad_ccn, "invalid CMS Certification Number", report)
    bad_state = ~df["state"].map(lambda s: is_valid_state_abbr(s) if isinstance(s, str) else False).astype(bool)
    df = drop_invalid(df, bad_state, "unknown state code", report)
    negative = df["total_discharges"].notna() & (df["total_discharges"] < 0)
    df = drop_invalid(df, negative, "negative discharge count", report)
    df = drop_duplicate_keys(df, ["ccn"], report)
    report.rows_out = len(df)
    return df, report
