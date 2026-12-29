"""ClinicalTrials.gov API v2 adapter.

Docs: https://clinicaltrials.gov/data-api/api — pagination is token based
(``nextPageToken``); ``/version`` reports the data refresh timestamp.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass

import pandas as pd

from services.geography import abbr_from_name, get_state
from services.http import ApiClient, ApiError
from services.validation import ValidationReport, drop_duplicate_keys, parse_partial_date

log = logging.getLogger(__name__)

API_MAX_PAGE_SIZE = 1000
STUDY_URL = "https://clinicaltrials.gov/study/{nct_id}"
_NCT_RE = re.compile(r"NCT\d{8}")
_SAFE_TEXT_RE = re.compile(r"[^A-Za-z0-9 \-'/,.()+&]")

STATUSES: dict[str, str] = {
    "RECRUITING": "Recruiting",
    "NOT_YET_RECRUITING": "Not yet recruiting",
    "ENROLLING_BY_INVITATION": "Enrolling by invitation",
    "ACTIVE_NOT_RECRUITING": "Active, not recruiting",
    "COMPLETED": "Completed",
    "SUSPENDED": "Suspended",
    "TERMINATED": "Terminated",
    "WITHDRAWN": "Withdrawn",
    "UNKNOWN": "Unknown status",
}
PHASES: dict[str, str] = {
    "EARLY_PHASE1": "Early Phase 1",
    "PHASE1": "Phase 1",
    "PHASE2": "Phase 2",
    "PHASE3": "Phase 3",
    "PHASE4": "Phase 4",
    "NA": "Not Applicable",
}

FIELDS = (
    "NCTId,BriefTitle,OverallStatus,Phase,StudyType,Condition,InterventionName,InterventionType,"
    "LeadSponsorName,LeadSponsorClass,EnrollmentCount,EnrollmentType,StartDate,PrimaryCompletionDate,"
    "CompletionDate,StudyFirstPostDate,LastUpdatePostDate,LocationFacility,LocationCity,LocationState,"
    "LocationCountry,LocationGeoPoint"
)


@dataclass(frozen=True, slots=True)
class TrialSearch:
    """Validated search parameters. Construct via ``TrialSearch.build``."""

    condition: str = ""
    intervention: str = ""
    state: str = ""  # full state name, e.g. "Georgia"
    statuses: tuple[str, ...] = ()
    phases: tuple[str, ...] = ()
    max_records: int = 500

    @classmethod
    def build(
        cls,
        *,
        condition: str = "",
        intervention: str = "",
        state: str = "",
        statuses: Sequence[str] = (),
        phases: Sequence[str] = (),
        max_records: int = 500,
        hard_cap: int = 2000,
    ) -> TrialSearch:
        cond = sanitize_term(condition)
        intr = sanitize_term(intervention)
        if not cond and not intr:
            raise ValueError("Enter a condition or an intervention to search.")
        state_name = ""
        if state:
            st = get_state(state) or get_state(abbr_from_name(state) or "")
            if st is None:
                raise ValueError(f"Unknown U.S. state: {state!r}")
            state_name = st.name
        bad_status = [s for s in statuses if s not in STATUSES]
        bad_phase = [p for p in phases if p not in PHASES]
        if bad_status or bad_phase:
            raise ValueError(f"Unsupported filter values: {bad_status + bad_phase}")
        if not 1 <= int(max_records) <= hard_cap:
            raise ValueError(f"max_records must be between 1 and {hard_cap}")
        return cls(
            condition=cond,
            intervention=intr,
            state=state_name,
            statuses=tuple(sorted(set(statuses))),
            phases=tuple(sorted(set(phases))),
            max_records=int(max_records),
        )

    def cache_key(self) -> str:
        blob = json.dumps(asdict(self), sort_keys=True).lower()
        return hashlib.sha1(blob.encode("utf-8"), usedforsecurity=False).hexdigest()[:16]

    def to_params(self) -> dict[str, str]:
        params: dict[str, str] = {"fields": FIELDS}
        if self.condition:
            params["query.cond"] = self.condition
        if self.intervention:
            params["query.intr"] = self.intervention
        if self.state:
            # Same-location match: the state AND the U.S. country on one site (excludes e.g. Georgia the country).
            params["query.locn"] = (
                f'SEARCH[Location](AREA[LocationState]"{self.state}" AND AREA[LocationCountry]"United States")'
            )
        else:
            params["query.locn"] = 'AREA[LocationCountry]"United States"'
        if self.statuses:
            params["filter.overallStatus"] = ",".join(self.statuses)
        if self.phases:
            params["filter.advanced"] = "AREA[Phase](" + " OR ".join(self.phases) + ")"
        return params

    def describe(self) -> str:
        parts = [
            f"condition='{self.condition}'" if self.condition else "",
            f"intervention='{self.intervention}'" if self.intervention else "",
        ]
        parts.append(f"state={self.state}" if self.state else "location=United States")
        if self.statuses:
            parts.append("status=" + "/".join(STATUSES[s] for s in self.statuses))
        if self.phases:
            parts.append("phase=" + "/".join(PHASES[p] for p in self.phases))
        return ", ".join(p for p in parts if p)


def sanitize_term(text: str | None, max_len: int = 120) -> str:
    """Strip characters outside a conservative whitelist (search syntax, control chars)."""
    cleaned = _SAFE_TEXT_RE.sub(" ", (text or "")).strip()
    return re.sub(r"\s+", " ", cleaned)[:max_len]


def fetch_version(client: ApiClient, base_url: str) -> dict[str, str]:
    data = client.get_json(f"{base_url}/version").data
    if not isinstance(data, dict) or "dataTimestamp" not in data:
        raise ApiError("Unexpected /version payload", url=f"{base_url}/version")
    return {"api_version": str(data.get("apiVersion", "")), "data_timestamp": str(data["dataTimestamp"])}


def iter_study_pages(
    client: ApiClient, base_url: str, search: TrialSearch, page_size: int = 500
) -> Iterator[tuple[str, list[dict], int | None]]:
    """Yield (url, studies, total_count) following nextPageToken up to max_records."""
    url = f"{base_url}/studies"
    fetched = 0
    token: str | None = None
    first = True
    while fetched < search.max_records:
        params = search.to_params()
        params["pageSize"] = str(min(page_size, API_MAX_PAGE_SIZE, search.max_records - fetched))
        if first:
            params["countTotal"] = "true"
        if token:
            params["pageToken"] = token
        response = client.get_json(url, params=params)
        payload = response.data
        if not isinstance(payload, dict) or "studies" not in payload:
            raise ApiError("ClinicalTrials.gov returned an unexpected page", url=response.url)
        studies = payload["studies"]
        total = payload.get("totalCount") if first else None
        first = False
        if not studies:
            return
        yield response.url, studies, total
        fetched += len(studies)
        token = payload.get("nextPageToken")
        if not token:
            return


def phase_label(phases: Sequence[str]) -> str:
    known = [PHASES[p] for p in phases if p in PHASES]
    if not known:
        return "Not specified"
    if known == ["Not Applicable"]:
        return "Not Applicable"
    return "/".join(k for k in known if k != "Not Applicable")


def _get(obj: dict, *path: str) -> object:
    cur: object = obj
    for key in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    return cur


def parse_studies(raw_studies: list[dict]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, ValidationReport]:
    """Return (studies, locations, conditions) frames plus a validation report."""
    report = ValidationReport("ctgov_studies", rows_in=len(raw_studies))
    studies: list[dict] = []
    locations: list[dict] = []
    conditions: list[dict] = []
    for raw in raw_studies:
        ps = raw.get("protocolSection") if isinstance(raw, dict) else None
        if not isinstance(ps, dict):
            report.invalid_dropped += 1
            continue
        nct_id = str(_get(ps, "identificationModule", "nctId") or "")
        if not _NCT_RE.fullmatch(nct_id):
            report.invalid_dropped += 1
            continue
        phases = _get(ps, "designModule", "phases") or []
        conds = [str(c).strip() for c in (_get(ps, "conditionsModule", "conditions") or []) if str(c).strip()]
        interventions = _get(ps, "armsInterventionsModule", "interventions") or []
        locs = _get(ps, "contactsLocationsModule", "locations") or []
        start_text, start_year = parse_partial_date(_get(ps, "statusModule", "startDateStruct", "date"))
        pcd_text, _ = parse_partial_date(_get(ps, "statusModule", "primaryCompletionDateStruct", "date"))
        cd_text, _ = parse_partial_date(_get(ps, "statusModule", "completionDateStruct", "date"))
        first_text, first_year = parse_partial_date(_get(ps, "statusModule", "studyFirstPostDateStruct", "date"))
        upd_text, _ = parse_partial_date(_get(ps, "statusModule", "lastUpdatePostDateStruct", "date"))
        enrollment = _get(ps, "designModule", "enrollmentInfo", "count")
        status = str(_get(ps, "statusModule", "overallStatus") or "UNKNOWN")
        us_locs = [loc for loc in locs if isinstance(loc, dict) and loc.get("country") == "United States"]
        studies.append(
            {
                "nct_id": nct_id,
                "brief_title": _get(ps, "identificationModule", "briefTitle"),
                "overall_status": status,
                "status_label": STATUSES.get(status, status.replace("_", " ").title()),
                "phases": "|".join(str(p) for p in phases),
                "phase_label": phase_label([str(p) for p in phases]),
                "study_type": _get(ps, "designModule", "studyType"),
                "conditions": "|".join(conds),
                "interventions": "|".join(str(i.get("name", "")) for i in interventions if isinstance(i, dict)),
                "intervention_types": "|".join(
                    sorted({str(i.get("type", "")) for i in interventions if isinstance(i, dict) and i.get("type")})
                ),
                "lead_sponsor": _get(ps, "sponsorCollaboratorsModule", "leadSponsor", "name"),
                "sponsor_class": _get(ps, "sponsorCollaboratorsModule", "leadSponsor", "class"),
                "enrollment": int(enrollment) if isinstance(enrollment, (int, float)) and enrollment >= 0 else None,
                "enrollment_type": _get(ps, "designModule", "enrollmentInfo", "type"),
                "start_date": start_text,
                "start_year": start_year,
                "primary_completion_date": pcd_text,
                "completion_date": cd_text,
                "first_posted": first_text,
                "first_posted_year": first_year,
                "last_updated": upd_text,
                "n_locations": len(locs),
                "n_us_locations": len(us_locs),
                "url": STUDY_URL.format(nct_id=nct_id),
            }
        )
        conditions.extend({"nct_id": nct_id, "condition": c} for c in dict.fromkeys(conds))
        for loc in locs:
            if not isinstance(loc, dict):
                continue
            geo = loc.get("geoPoint") or {}
            locations.append(
                {
                    "nct_id": nct_id,
                    "facility": loc.get("facility"),
                    "city": loc.get("city"),
                    "state": loc.get("state"),
                    "state_abbr": abbr_from_name(loc.get("state")) if loc.get("country") == "United States" else None,
                    "country": loc.get("country"),
                    "lat": geo.get("lat"),
                    "lon": geo.get("lon"),
                }
            )
    if report.invalid_dropped:
        report.note(f"{report.invalid_dropped} studies dropped: missing protocol section or invalid NCT id")
    studies_df = pd.DataFrame(studies)
    if not studies_df.empty:
        studies_df = drop_duplicate_keys(studies_df, ["nct_id"], report)
        studies_df["enrollment"] = studies_df["enrollment"].astype("Int64")
        studies_df["start_year"] = studies_df["start_year"].astype("Int64")
        studies_df["first_posted_year"] = studies_df["first_posted_year"].astype("Int64")
        missing_start = int(studies_df["start_date"].isna().sum())
        if missing_start:
            report.note(f"{missing_start} studies have no valid start date")
    locations_df = pd.DataFrame(locations).drop_duplicates() if locations else pd.DataFrame()
    conditions_df = pd.DataFrame(conditions).drop_duplicates() if conditions else pd.DataFrame()
    report.rows_out = len(studies_df)
    return studies_df, locations_df, conditions_df, report
