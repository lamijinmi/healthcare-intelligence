"""Mock API payloads shaped like the real responses captured on 2026-10-16.

Values are test fixtures, not real statistics. They exercise the same field
names, string-typed numbers, footnotes, suppression tokens, national rows and
malformed identifiers the live APIs return.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from urllib.parse import parse_qs, urlsplit

import httpx

PLACES_ID = "swc5-untb"
CDI_ID = "hksd-2xuw"
DICT_ID = "m35w-spkz"
HOSP_ID = "xubh-q36u"
COMP_ID = "ynj2-r877"
UNPLANNED_ID = "632h-zaca"
MSPB_ID = "rrqw-56er"
TIMELY_ID = "yv7e-xc69"
GV_UUID = "6219697b-8f6c-4164-bed4-cd9317c58ebc"
INP_UUID = "ee6fb1a5-39b9-46b3-a980-a7284551a732"

MEASURES = {
    "DIABETES": ("Diagnosed diabetes among adults", "Diagnosed Diabetes", "Health Outcomes", "HLTHOUT"),
    "OBESITY": ("Obesity among adults", "Obesity", "Health Outcomes", "HLTHOUT"),
    "LPA": (
        "No leisure-time physical activity among adults",
        "Physical Inactivity",
        "Health Risk Behaviors",
        "RISKBEH",
    ),
}

# (state, county FIPS, county name, population)
COUNTIES = [("GA", f"13{n:03d}", f"Georgia County {n}", 10_000 + 37 * n) for n in range(1, 140, 2)] + [
    ("AL", f"01{n:03d}", f"Alabama County {n}", 8_000 + 41 * n) for n in range(1, 120, 2)
]


def _places_value(measure: str, fips: str, vt: str) -> float:
    seed = int(fips) % 97
    base = {"DIABETES": 9.0, "OBESITY": 28.0, "LPA": 20.0}[measure]
    slope = {"DIABETES": 0.08, "OBESITY": 0.15, "LPA": 0.12}[measure]
    return round(base + slope * seed + (0.4 if vt == "CrdPrv" else 0.0), 1)


def places_record(state: str, fips: str, county: str, measure: str, vt: str, value: str | float, pop: int) -> dict:
    full, short, cat, cat_id = MEASURES[measure]
    v = float(value) if not isinstance(value, str) or value.replace(".", "", 1).isdigit() else None
    return {
        "year": "2023",
        "stateabbr": state,
        "statedesc": {"GA": "Georgia", "AL": "Alabama", "US": "United States"}[state],
        "locationname": county,
        "datasource": "BRFSS",
        "category": cat,
        "categoryid": cat_id,
        "measure": full,
        "measureid": measure,
        "short_question_text": short,
        "data_value_unit": "%",
        "data_value_type": "Age-adjusted prevalence" if vt == "AgeAdjPrv" else "Crude prevalence",
        "datavaluetypeid": vt,
        "data_value": str(value),
        "low_confidence_limit": str(round(v - 1.5, 1)) if v is not None else "",
        "high_confidence_limit": str(round(v + 1.5, 1)) if v is not None else "",
        "totalpopulation": str(pop),
        "totalpop18plus": str(int(pop * 0.77)),
        "locationid": fips,
        "geolocation": {"type": "Point", "coordinates": [-84.0 - int(fips) % 7 * 0.3, 32.0 + int(fips) % 5 * 0.4]},
    }


def places_records() -> list[dict]:
    rows = []
    for state, fips, county, pop in COUNTIES:
        for measure in MEASURES:
            for vt in ("CrdPrv", "AgeAdjPrv"):
                rows.append(places_record(state, fips, county, measure, vt, _places_value(measure, fips, vt), pop))
    # national rows (stateabbr US, locationid 59) -> stored separately
    for measure in MEASURES:
        for vt in ("CrdPrv", "AgeAdjPrv"):
            rec = places_record("US", "59", "", measure, vt, _places_value(measure, "13001", vt), 334_000_000)
            rec["locationid"] = "59"
            rows.append(rec)
    # malformed / invalid rows the parser must handle
    rows.append(
        places_record("GA", "01003", "Mismatched County", "DIABETES", "CrdPrv", 11.0, 5000)
    )  # FIPS/state mismatch
    rows.append(places_record("GA", "13999", "Impossible County", "OBESITY", "CrdPrv", 120.0, 5000))  # > 100 %
    rows.append(places_record("GA", "13001", "Georgia County 1", "DIABETES", "CrdPrv", 9.5, 10_037))  # duplicate key
    suppressed = places_record("GA", "13200", "Georgia County 200", "LPA", "CrdPrv", "", 10_111)
    suppressed.pop("data_value")  # Socrata omits null fields
    rows.append(suppressed)
    return rows


def cdi_records() -> list[dict]:
    rows = []
    for loc, name, fips in (("GA", "Georgia", "13"), ("AL", "Alabama", "01"), ("US", "United States", "59")):
        for year in range(2019, 2024):
            for vt in ("CRDPREV", "AGEADJPREV"):
                value = (
                    {"GA": 11.0, "AL": 13.0, "US": 10.0}[loc] + 0.2 * (year - 2019) + (0.3 if vt == "CRDPREV" else 0)
                )
                rows.append(
                    {
                        "yearstart": str(year),
                        "yearend": str(year),
                        "locationabbr": loc,
                        "locationdesc": name,
                        "locationid": fips,
                        "datasource": "BRFSS",
                        "topic": "Diabetes",
                        "topicid": "DIA",
                        "question": "Diabetes among adults",
                        "questionid": "DIA01",
                        "datavaluetype": "Age-adjusted Prevalence" if vt == "AGEADJPREV" else "Crude Prevalence",
                        "datavaluetypeid": vt,
                        "datavalueunit": "%",
                        "datavalue": f"{value:.1f}",
                        "lowconfidencelimit": f"{value - 0.8:.1f}",
                        "highconfidencelimit": f"{value + 0.8:.1f}",
                        "stratificationcategoryid1": "OVERALL",
                        "stratificationid1": "OVR",
                        "stratification1": "Overall",
                    }
                )
    rows.append(
        {
            "yearstart": "2023",
            "yearend": "2023",
            "locationabbr": "GU",
            "locationdesc": "Guam",
            "locationid": "66",
            "datasource": "BRFSS",
            "topic": "Diabetes",
            "topicid": "DIA",
            "question": "Diabetes among adults",
            "questionid": "DIA01",
            "datavaluetype": "Crude Prevalence",
            "datavaluetypeid": "CRDPREV",
            "datavalueunit": "%",
            "datavaluefootnotesymbol": "~",
            "datavaluefootnote": "Data not available",
            "stratificationcategoryid1": "OVERALL",
            "stratificationid1": "OVR",
            "stratification1": "Overall",
        }
    )
    return rows


def dictionary_records() -> list[dict]:
    return [
        {
            "measureid": m,
            "measure_full_name": v[0],
            "measure_short_name": v[1],
            "categoryid": v[3],
            "category_name": v[2],
            "frequency_brfss_year": "Every",
        }
        for m, v in MEASURES.items()
    ]


def socrata_view(dataset_id: str, name: str) -> dict:
    return {
        "id": dataset_id,
        "name": name,
        "rowsUpdatedAt": 1764844506,
        "license": {"name": "Public Domain"},
        "description": "Test metadata",
        "columns": [
            {"fieldName": "year", "name": "Year", "dataTypeName": "text", "description": "BRFSS year"},
            {"fieldName": "data_value", "name": "Data_Value", "dataTypeName": "number", "description": "Estimate"},
            {"fieldName": ":@computed_region_x", "name": "computed", "dataTypeName": "number"},
        ],
    }


HOSPITALS = [
    (
        "110001",
        "PEACHTREE GENERAL HOSPITAL",
        "ATLANTA",
        "GA",
        "FULTON",
        "Acute Care Hospitals",
        "Voluntary non-profit - Private",
        "Yes",
        "4",
    ),
    ("110002", "SAVANNAH REGIONAL", "SAVANNAH", "GA", "CHATHAM", "Acute Care Hospitals", "Proprietary", "Yes", "2"),
    (
        "110003",
        "RURAL CRITICAL ACCESS",
        "BLAKELY",
        "GA",
        "EARLY",
        "Critical Access Hospitals",
        "Government - Local",
        "No",
        "Not Available",
    ),
    (
        "010001",
        "SOUTHEAST HEALTH MEDICAL CENTER",
        "DOTHAN",
        "AL",
        "HOUSTON",
        "Acute Care Hospitals",
        "Government - Hospital District or Authority",
        "Yes",
        "4",
    ),
    ("12345", "BAD CCN HOSPITAL", "NOWHERE", "GA", "NONE", "Acute Care Hospitals", "Proprietary", "Yes", "3"),
]


def hospital_records() -> list[dict]:
    rows = []
    for ccn, name, city, state, county, htype, owner, er, rating in HOSPITALS:
        rows.append(
            {
                "facility_id": ccn,
                "facility_name": name,
                "address": "1 MAIN ST",
                "citytown": city,
                "state": state,
                "zip_code": "30301",
                "countyparish": county,
                "telephone_number": "(404) 555-0100",
                "hospital_type": htype,
                "hospital_ownership": owner,
                "emergency_services": er,
                "meets_criteria_for_birthing_friendly_designation": "Y",
                "hospital_overall_rating": rating,
                "hospital_overall_rating_footnote": "" if rating != "Not Available" else "16",
                "count_of_facility_mort_measures": "8",
                "count_of_mort_measures_better": "1",
                "count_of_mort_measures_worse": "0",
                "count_of_facility_safety_measures": "7",
                "count_of_safety_measures_better": "2",
                "count_of_safety_measures_worse": "1",
                "count_of_facility_readm_measures": "11",
                "count_of_readm_measures_better": "1",
                "count_of_readm_measures_worse": "2",
                "count_of_facility_pt_exp_measures": "15",
                "count_of_facility_te_measures": "10",
            }
        )
    return rows


def measure_records(dataset_id: str) -> list[dict]:
    measure = {
        COMP_ID: ("MORT_30_HF", "Death rate for heart failure patients"),
        UNPLANNED_ID: ("READM_30_HF", "Heart failure 30-day readmission rate"),
        MSPB_ID: ("MSPB-1", "Medicare spending per beneficiary"),
        TIMELY_ID: ("OP_18b", "Average (median) time patients spent in the emergency department"),
    }[dataset_id]
    # 110003 is listed without emergency services, yet reports emergency wait times, as real hospitals do.
    scores = ["178", "203", "96", "150"] if dataset_id == TIMELY_ID else ["11.2", "13.9", "Not Available", "12.1"]
    rows = []
    for i, (ccn, _name, _city, state, *_rest) in enumerate(HOSPITALS[:4]):
        score = scores[i]
        rows.append(
            {
                "facility_id": ccn,
                "facility_name": _name,
                "state": state,
                "measure_id": measure[0],
                "measure_name": measure[1],
                "compared_to_national": [
                    "Better Than the National Rate",
                    "No Different Than the National Rate",
                    "Number of Cases Too Small",
                    "No Different Than the National Rate",
                ][i],
                "denominator": ["410", "220", "Not Available", "300"][i],
                "score": score,
                "lower_estimate": "10.1" if score != "Not Available" else "Not Available",
                "higher_estimate": "12.5" if score != "Not Available" else "Not Available",
                "footnote": "" if score != "Not Available" else "1",
                "start_date": "07/01/2021",
                "end_date": "06/30/2024",
            }
        )
    return rows


def pdc_meta(dataset_id: str, modified: str = "2026-07-22") -> dict:
    return {
        "identifier": dataset_id,
        "title": {
            HOSP_ID: "Hospital General Information",
            COMP_ID: "Complications and Deaths - Hospital",
            UNPLANNED_ID: "Unplanned Hospital Visits - Hospital",
            MSPB_ID: "Medicare Spending Per Beneficiary - Hospital",
            TIMELY_ID: "Timely and Effective Care - Hospital",
        }[dataset_id],
        "modified": modified,
        "landingPage": f"https://data.cms.gov/provider-data/dataset/{dataset_id}",
        "description": "Test",
        "distribution": [
            {
                "describedBy": "https://data.cms.gov/provider-data/sites/default/files/data_dictionaries/hospital/HOSPITAL_Data_Dictionary.pdf"
            }
        ],
    }


def gv_record(year: int, level: str, desc: str, code: str, per_capita: str) -> dict:
    return {
        "YEAR": str(year),
        "BENE_GEO_LVL": level,
        "BENE_GEO_DESC": desc,
        "BENE_GEO_CD": code,
        "BENE_AGE_LVL": "All",
        "BENES_TOTAL_CNT": "100000",
        "BENES_OM_CNT": "60000",
        "BENES_MA_CNT": "40000",
        "MA_PRTCPTN_RATE": "0.4",
        "BENE_AVG_AGE": "72",
        "BENE_FEML_PCT": "0.55",
        "BENE_DUAL_PCT": "0.18",
        "TOT_MDCR_PYMT_AMT": "700000000",
        "TOT_MDCR_PYMT_PC": per_capita,
        "TOT_MDCR_STDZD_PYMT_PC": per_capita,
        "IP_MDCR_PYMT_PC": "3000",
        "OP_MDCR_PYMT_PC": "1800",
        "SNF_MDCR_PYMT_PC": "700",
        "HH_MDCR_PYMT_PC": "400",
        "HOSPC_MDCR_PYMT_PC": "350",
        "EM_MDCR_PYMT_PC": "900",
        "PRCDRS_MDCR_PYMT_PC": "500",
        "IMGNG_MDCR_PYMT_PC": "250",
        "TESTS_MDCR_PYMT_PC": "200",
        "DME_MDCR_PYMT_PC": "120",
        "IP_CVRD_STAYS_PER_1000_BENES": "250",
        "ER_VISITS_PER_1000_BENES": "600",
        "ACUTE_HOSP_READMSN_PCT": "0.16",
        "PQI03_DBTS_AGE_65_74": "180",
        "PQI08_CHF_AGE_65_74": "600",
    }


def gv_records() -> list[dict]:
    rows = []
    for year in (2022, 2023):
        rows.append(gv_record(year, "National", "National", "", "11500"))
        rows.append(gv_record(year, "State", "GA", "13", "11800"))
        rows.append(gv_record(year, "State", "AL", "01", "10900"))
        rows.append(gv_record(year, "State", "Territory", "", "9000"))  # non-state aggregate -> dropped
        for _state, fips, county, _pop in COUNTIES[:40]:
            rows.append(gv_record(year, "County", f"GA-{county}", fips, str(9000 + int(fips) % 50 * 60)))
        rows.append(gv_record(year, "County", "GA-Unknown", "", "*"))  # unknown county -> dropped
    return rows


def inpatient_records() -> list[dict]:
    rows = []
    for ccn, name, city, state, *_ in HOSPITALS[:4]:
        rows.append(
            {
                "Rndrng_Prvdr_CCN": ccn,
                "Rndrng_Prvdr_Org_Name": name.title(),
                "Rndrng_Prvdr_City": city.title(),
                "Rndrng_Prvdr_State_Abrvtn": state,
                "Rndrng_Prvdr_State_FIPS": "13" if state == "GA" else "01",
                "Rndrng_Prvdr_Zip5": "30301",
                "Rndrng_Prvdr_RUCA": "1",
                "Rndrng_Prvdr_RUCA_Desc": "Metropolitan area core",
                "Tot_Benes": "3000",
                "Tot_Dschrgs": "4200",
                "Tot_Cvrd_Days": "20000",
                "Tot_Days": "21000",
                "Tot_Submtd_Cvrd_Chrg": "290000000",
                "Tot_Pymt_Amt": "65000000",
                "Tot_Mdcr_Pymt_Amt": "52000000",
                "Bene_Avg_Age": "75.4",
                "Bene_Avg_Risk_Scre": "2.01",
                "Bene_Dual_Cnt": "700",
            }
        )
    return rows


def data_viewer_meta(uuid: str) -> dict:
    name = (
        "mup_inp_ry26_p04_v10_dy24_prv.csv"
        if uuid == INP_UUID
        else "2014-2024 Original Medicare Geographic Variation Public Use File.csv"
    )
    return {
        "meta": {
            "success": True,
            "headers": ["YEAR", "BENE_GEO_LVL"],
            "data_file_name": name,
            "data_file_meta_data": {"csvFileModifiedTime": 1775834058},
            "total_rows": 10,
        }
    }


def ct_study(nct: str, status: str, phases: list[str], state: str = "Georgia", start: str = "2024-03") -> dict:
    return {
        "protocolSection": {
            "identificationModule": {"nctId": nct, "briefTitle": f"Study {nct} of a diabetes intervention"},
            "statusModule": {
                "overallStatus": status,
                "startDateStruct": {"date": start},
                "primaryCompletionDateStruct": {"date": "2027-12-31"},
                "completionDateStruct": {"date": "2028-06"},
                "studyFirstPostDateStruct": {"date": "2024-01-15"},
                "lastUpdatePostDateStruct": {"date": "2026-09-01"},
            },
            "sponsorCollaboratorsModule": {
                "leadSponsor": {
                    "name": "Emory University" if int(nct[-1]) % 2 else "Novo Nordisk A/S",
                    "class": "OTHER" if int(nct[-1]) % 2 else "INDUSTRY",
                }
            },
            "conditionsModule": {"conditions": ["Type 2 Diabetes", "Obesity"]},
            "designModule": {
                "studyType": "INTERVENTIONAL",
                "phases": phases,
                "enrollmentInfo": {"count": 120, "type": "ESTIMATED"},
            },
            "armsInterventionsModule": {"interventions": [{"type": "DRUG", "name": "Semaglutide"}]},
            "contactsLocationsModule": {
                "locations": [
                    {
                        "facility": "Emory University Hospital",
                        "city": "Atlanta",
                        "state": state,
                        "country": "United States",
                        "geoPoint": {"lat": 33.749, "lon": -84.388},
                    },
                    {"facility": "Hospital Tbilisi", "city": "Tbilisi", "country": "Georgia"},
                ]
            },
        }
    }


CT_PAGES = [
    {
        "totalCount": 5,
        "studies": [
            ct_study("NCT00000001", "RECRUITING", ["PHASE3"]),
            ct_study("NCT00000002", "COMPLETED", ["PHASE2", "PHASE3"]),
            ct_study("NCT00000003", "NOT_YET_RECRUITING", []),
        ],
        "nextPageToken": "tok2",
    },
    {
        "studies": [
            ct_study("NCT00000004", "ACTIVE_NOT_RECRUITING", ["PHASE1"]),
            ct_study("NCT00000005", "RECRUITING", ["NA"]),
            {"protocolSection": {"identificationModule": {"nctId": "BADID"}}},
        ]
    },
]


def county_geojson(state_fips: str = "13") -> dict:
    feats = []
    for i, (_s, fips, county, _p) in enumerate([c for c in COUNTIES if c[1].startswith(state_fips)][:40]):
        x, y = -85 + (i % 8) * 0.5, 31 + (i // 8) * 0.5
        feats.append(
            {
                "type": "Feature",
                "properties": {"GEOID": fips, "NAME": county},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[x, y], [x + 0.5, y], [x + 0.5, y + 0.5], [x, y + 0.5], [x, y]]],
                },
            }
        )
    feats.append(
        {
            "type": "Feature",
            "properties": {"GEOID": "01001", "NAME": "Other state"},
            "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]},
        }
    )
    return {"type": "FeatureCollection", "features": feats}


# ----------------------------------------------------------------- mock router


def _page(rows: list[dict], offset: int, limit: int) -> list[dict]:
    return rows[offset : offset + limit]


class MockApi:
    """httpx transport handler emulating each official API's pagination rules."""

    def __init__(self) -> None:
        self.failures: dict[str, int] = {}  # substring of path -> HTTP status to return
        self.calls: list[str] = []
        self.modified: dict[str, str] = {}  # CMS dataset id -> publisher update date
        self.datasets: dict[str, Callable[[], list[dict]]] = {
            PLACES_ID: places_records,
            CDI_ID: cdi_records,
            DICT_ID: dictionary_records,
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append(url)
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        for frag, status in self.failures.items():
            if frag in parts.path:
                return httpx.Response(status, text="Service Unavailable")
        host, path = parts.netloc, parts.path
        if host == "data.cdc.gov":
            ds = path.rsplit("/", 1)[-1].removesuffix(".json")
            if path.startswith("/api/views/"):
                return httpx.Response(
                    200,
                    json=socrata_view(
                        ds,
                        {
                            PLACES_ID: "PLACES: Local Data for Better Health, County Data, 2025 release",
                            CDI_ID: "U.S. Chronic Disease Indicators",
                            DICT_ID: "PLACES and 500 Cities: Data Dictionary",
                        }[ds],
                    ),
                )
            rows = self.datasets[ds]()
            return httpx.Response(200, json=_page(rows, int(q.get("$offset", 0)), int(q.get("$limit", 1000))))
        if host == "data.cms.gov" and "/provider-data/" in path:
            if "/metastore/" in path:
                ds = path.rsplit("/", 1)[-1]
                return httpx.Response(200, json=pdc_meta(ds, self.modified.get(ds, "2026-07-22")))
            ds = path.split("/datastore/query/")[1].split("/")[0]
            rows = hospital_records() if ds == HOSP_ID else measure_records(ds)
            limit = int(q.get("limit", 1500))
            if limit > 1500:
                return httpx.Response(400, json={"message": "limit too large"})
            body = {"results": _page(rows, int(q.get("offset", 0)), limit)}
            if q.get("count") == "true":
                body["count"] = len(rows)
            return httpx.Response(200, json=body)
        if host == "data.cms.gov" and "/data-api/" in path:
            uuid = path.split("/dataset/")[1].split("/")[0]
            if path.endswith("/data-viewer"):
                return httpx.Response(200, json=data_viewer_meta(uuid))
            rows = gv_records() if uuid == GV_UUID else inpatient_records()
            return httpx.Response(200, json=_page(rows, int(q.get("offset", 0)), int(q.get("size", 5000))))
        if host == "clinicaltrials.gov":
            if path.endswith("/version"):
                return httpx.Response(200, json={"apiVersion": "2.0.5", "dataTimestamp": "2026-10-16T09:00:05"})
            page = CT_PAGES[1] if q.get("pageToken") == "tok2" else CT_PAGES[0]
            return httpx.Response(200, content=json.dumps(page).encode(), headers={"content-type": "application/json"})
        if host == "tigerweb.geo.census.gov":
            state = q.get("where", "STATE='13'").split("'")[1]
            return httpx.Response(200, json=county_geojson(state))
        return httpx.Response(404, text="unmocked " + url)
