"""U.S. state reference data (USPS code, name, ANSI/FIPS code) and geo validators.

FIPS codes follow the Census Bureau ANSI state codes. Joins across sources use
these identifiers, never free-text place names.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class State:
    abbr: str
    name: str
    fips: str
    is_territory: bool = False


STATES: tuple[State, ...] = (
    State("AL", "Alabama", "01"),
    State("AK", "Alaska", "02"),
    State("AZ", "Arizona", "04"),
    State("AR", "Arkansas", "05"),
    State("CA", "California", "06"),
    State("CO", "Colorado", "08"),
    State("CT", "Connecticut", "09"),
    State("DE", "Delaware", "10"),
    State("DC", "District of Columbia", "11"),
    State("FL", "Florida", "12"),
    State("GA", "Georgia", "13"),
    State("HI", "Hawaii", "15"),
    State("ID", "Idaho", "16"),
    State("IL", "Illinois", "17"),
    State("IN", "Indiana", "18"),
    State("IA", "Iowa", "19"),
    State("KS", "Kansas", "20"),
    State("KY", "Kentucky", "21"),
    State("LA", "Louisiana", "22"),
    State("ME", "Maine", "23"),
    State("MD", "Maryland", "24"),
    State("MA", "Massachusetts", "25"),
    State("MI", "Michigan", "26"),
    State("MN", "Minnesota", "27"),
    State("MS", "Mississippi", "28"),
    State("MO", "Missouri", "29"),
    State("MT", "Montana", "30"),
    State("NE", "Nebraska", "31"),
    State("NV", "Nevada", "32"),
    State("NH", "New Hampshire", "33"),
    State("NJ", "New Jersey", "34"),
    State("NM", "New Mexico", "35"),
    State("NY", "New York", "36"),
    State("NC", "North Carolina", "37"),
    State("ND", "North Dakota", "38"),
    State("OH", "Ohio", "39"),
    State("OK", "Oklahoma", "40"),
    State("OR", "Oregon", "41"),
    State("PA", "Pennsylvania", "42"),
    State("RI", "Rhode Island", "44"),
    State("SC", "South Carolina", "45"),
    State("SD", "South Dakota", "46"),
    State("TN", "Tennessee", "47"),
    State("TX", "Texas", "48"),
    State("UT", "Utah", "49"),
    State("VT", "Vermont", "50"),
    State("VA", "Virginia", "51"),
    State("WA", "Washington", "53"),
    State("WV", "West Virginia", "54"),
    State("WI", "Wisconsin", "55"),
    State("WY", "Wyoming", "56"),
    State("AS", "American Samoa", "60", True),
    State("GU", "Guam", "66", True),
    State("MP", "Northern Mariana Islands", "69", True),
    State("PR", "Puerto Rico", "72", True),
    State("VI", "U.S. Virgin Islands", "78", True),
)

_BY_ABBR = {s.abbr: s for s in STATES}
_BY_FIPS = {s.fips: s for s in STATES}
_BY_NAME = {s.name.lower(): s for s in STATES}
_COUNTY_FIPS_RE = re.compile(r"^\d{5}$")
_STATE_FIPS_RE = re.compile(r"^\d{2}$")

# 50 states + DC: the universe for "national" comparisons.
STATE_ABBRS_50_DC: tuple[str, ...] = tuple(s.abbr for s in STATES if not s.is_territory)


def get_state(abbr: str) -> State | None:
    return _BY_ABBR.get((abbr or "").strip().upper())


def is_valid_state_abbr(abbr: str | None) -> bool:
    return abbr is not None and get_state(abbr) is not None


def state_name(abbr: str) -> str:
    state = get_state(abbr)
    if state is None:
        raise ValueError(f"Unknown state code: {abbr!r}")
    return state.name


def state_fips(abbr: str) -> str:
    state = get_state(abbr)
    if state is None:
        raise ValueError(f"Unknown state code: {abbr!r}")
    return state.fips


def abbr_from_fips(fips: str | None) -> str | None:
    if fips is None:
        return None
    state = _BY_FIPS.get(str(fips).zfill(2)[:2])
    return state.abbr if state else None


def abbr_from_name(name: str | None) -> str | None:
    if not name:
        return None
    state = _BY_NAME.get(name.strip().lower())
    return state.abbr if state else None


def normalize_county_fips(value: object) -> str | None:
    """Return a 5-digit county FIPS string, or None when the value is not a county code."""
    if value is None:
        return None
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    if not text.isdigit() or len(text) > 5:
        return None
    text = text.zfill(5)
    valid = _COUNTY_FIPS_RE.fullmatch(text) and text[2:] != "000" and text[:2] in _BY_FIPS
    return text if valid else None


def county_matches_state(county_fips: str | None, abbr: str | None) -> bool:
    """True when the county code's state prefix agrees with the USPS code."""
    if county_fips is None or abbr is None:
        return False
    state = get_state(abbr)
    return state is not None and county_fips[:2] == state.fips


def is_valid_state_fips(value: str | None) -> bool:
    return value is not None and bool(_STATE_FIPS_RE.fullmatch(value)) and value in _BY_FIPS
