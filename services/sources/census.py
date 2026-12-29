"""U.S. Census Bureau TIGERweb county boundaries (GeoJSON) for choropleth maps.

Boundaries are fetched per state on demand, generalized server-side
(``maxAllowableOffset``) to stay small, and cached under data/reference/.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from services.geography import is_valid_state_fips
from services.http import ApiClient, ApiError

log = logging.getLogger(__name__)


def county_geojson_path(reference_dir: Path, state_fips: str) -> Path:
    return reference_dir / f"counties_{state_fips}.geojson"


def _signed_area(ring: list[list[float]]) -> float:
    """Shoelace area in lon/lat space; positive means counter-clockwise."""
    return sum(x1 * y2 - x2 * y1 for (x1, y1, *_), (x2, y2, *_) in zip(ring, ring[1:] + ring[:1], strict=True)) / 2


def _rewind_polygon(rings: list[list[list[float]]]) -> list[list[list[float]]]:
    out = []
    for i, ring in enumerate(rings):
        clockwise = _signed_area(ring) < 0
        want_clockwise = i == 0  # exterior ring clockwise, holes counter-clockwise
        out.append(ring if clockwise == want_clockwise else ring[::-1])
    return out


def rewind_for_d3(geometry: dict) -> dict:
    """Plotly draws maps with d3-geo, which treats ring winding as the inside of a spherical polygon.

    RFC 7946 GeoJSON (counter-clockwise exteriors) is therefore rendered as the
    whole globe minus the county. Rewinding exteriors clockwise fixes the fill.
    """
    kind, coords = geometry.get("type"), geometry.get("coordinates")
    if kind == "Polygon" and isinstance(coords, list):
        return {"type": kind, "coordinates": _rewind_polygon(coords)}
    if kind == "MultiPolygon" and isinstance(coords, list):
        return {"type": kind, "coordinates": [_rewind_polygon(p) for p in coords]}
    return geometry


def validate_feature_collection(payload: object, state_fips: str) -> dict:
    """Ensure the payload is a FeatureCollection of this state's counties keyed by GEOID."""
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        raise ApiError("TIGERweb did not return a GeoJSON FeatureCollection", url="tigerweb")
    features = payload.get("features") or []
    kept = [
        {**f, "geometry": rewind_for_d3(f["geometry"])}
        for f in features
        if isinstance(f, dict)
        and isinstance(f.get("geometry"), dict)
        and str((f.get("properties") or {}).get("GEOID", "")).startswith(state_fips)
    ]
    if not kept:
        raise ApiError(f"TIGERweb returned no county polygons for state {state_fips}", url="tigerweb")
    return {"type": "FeatureCollection", "features": kept}


def fetch_county_geojson(client: ApiClient, url: str, state_fips: str, tolerance: float = 0.01) -> dict:
    if not is_valid_state_fips(state_fips):
        raise ValueError(f"Invalid state FIPS: {state_fips!r}")
    params = {
        "where": f"STATE='{state_fips}'",
        "outFields": "GEOID,NAME",
        "returnGeometry": "true",
        "outSR": "4326",
        "maxAllowableOffset": str(tolerance),
        "f": "geojson",
    }
    response = client.get_json(url, params=params)
    return validate_feature_collection(response.data, state_fips)


def load_or_fetch_county_geojson(
    client: ApiClient, url: str, reference_dir: Path, state_fips: str, tolerance: float = 0.01
) -> dict:
    """Return cached boundaries when present; otherwise fetch and cache them."""
    if not is_valid_state_fips(state_fips):
        raise ValueError(f"Invalid state FIPS: {state_fips!r}")
    path = county_geojson_path(reference_dir, state_fips)
    if path.exists():
        try:
            return validate_feature_collection(json.loads(path.read_text(encoding="utf-8")), state_fips)
        except (ValueError, ApiError):
            log.warning("Cached boundaries at %s are invalid; refetching", path)
    geojson = fetch_county_geojson(client, url, state_fips, tolerance)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(geojson), encoding="utf-8")
    return geojson


NATIONAL_LAYERS = {"states": 0, "counties": 1}  # TIGERweb State_County MapServer layer ids (current vintage)


def load_or_fetch_national_geojson(
    client: ApiClient, county_layer_url: str, reference_dir: Path, kind: str, tolerance: float = 0.05
) -> dict:
    """All U.S. states or all counties in one generalized FeatureCollection (cached on disk).

    ``county_layer_url`` is the configured counties query URL; the states layer is a
    sibling layer of the same MapServer.
    """
    if kind not in NATIONAL_LAYERS:
        raise ValueError(f"Unknown boundary set: {kind!r}")
    path = reference_dir / f"national_{kind}.geojson"
    if path.exists():
        try:
            return _validate_national(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, ApiError):
            log.warning("Cached national boundaries at %s are invalid; refetching", path)
    base = county_layer_url.rsplit("/MapServer/", 1)[0]
    url = f"{base}/MapServer/{NATIONAL_LAYERS[kind]}/query"
    params = {
        "where": "1=1",
        "outFields": "GEOID,NAME" + (",STUSAB" if kind == "states" else ""),
        "returnGeometry": "true",
        "outSR": "4326",
        "maxAllowableOffset": str(tolerance),
        "resultRecordCount": "5000",
        "f": "geojson",
    }
    geojson = _validate_national(client.get_json(url, params=params).data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(geojson), encoding="utf-8")
    return geojson


def _validate_national(payload: object) -> dict:
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        raise ApiError("TIGERweb did not return a GeoJSON FeatureCollection", url="tigerweb")
    kept = [
        {**f, "geometry": rewind_for_d3(f["geometry"])}
        for f in payload.get("features") or []
        if isinstance(f, dict) and isinstance(f.get("geometry"), dict) and (f.get("properties") or {}).get("GEOID")
    ]
    if not kept:
        raise ApiError("TIGERweb returned no boundaries", url="tigerweb")
    return {"type": "FeatureCollection", "features": kept}
