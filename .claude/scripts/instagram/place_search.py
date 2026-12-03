"""Find extracted Instagram places on Google Maps (Places Text Search, stdlib only).

Uses the shared matching guards in ``common.places`` (non-names, unnamed
placeholders, extra words such as '옛집' -> '옛집국수', and Korean district
mismatches). Places without a business name are never searched. A location
tag's coordinates bias the search only when the tag names the venue itself.
"""

import sys
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[1])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from common.admin_api import http_json  # noqa: E402
from common.models import GeocodeStatus, GeocodedPlace  # noqa: E402
# branch_mismatch는 import_workspace와 테스트가 이 모듈에서 가져간다.
from common.places import (  # noqa: E402,F401
    FIELDS,
    PLACES,
    branch_mismatch,
    extra_words,
    looks_like_non_name,
    looks_unnamed,
    name_matches,
    venue_warning,
)

BIAS_RADIUS_METERS = 500.0


def search(key, text, bias=None, cache=None):
    """Return up to three Places results for a query; cached per (text, bias). Raises on HTTP errors."""
    cache_key = f"{text}|{bias}"
    if cache is not None and cache_key in cache:
        return cache[cache_key]
    body = {"textQuery": text, "languageCode": "ko"}
    if bias:
        body["locationBias"] = {"circle": {"center": {"latitude": bias[0], "longitude": bias[1]}, "radius": BIAS_RADIUS_METERS}}
    status, response = http_json("POST", PLACES, headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS}, body=body)
    if status != 200:
        raise RuntimeError(f"Places search failed (HTTP {status}): {str(response)[:200]}")
    places = ((response or {}).get("places") or [])[:3]
    if cache is not None:
        cache[cache_key] = places
    return places


def geocode(key, place, location_tag=None, cache=None):
    """Return the geocoding fields of an InstagramExtractedPlaceInput for one extracted place.

    ``place`` is an item from the extraction output (name, aliases, area, nameFound);
    ``location_tag`` is {"name", "latitude", "longitude"} or None.
    """
    if place.get("nameFound") is False or looks_like_non_name(place["name"]) or looks_unnamed(place["name"]):
        return {"geocodeStatus": str(GeocodeStatus.NOT_SEARCHED)}
    venue_tag = location_tag and location_tag.get("latitude") is not None and name_matches(place["name"], location_tag.get("name", ""))
    bias = (location_tag["latitude"], location_tag["longitude"]) if venue_tag else None
    results = search(key, f"{place['name']} {place.get('area') or ''}".strip(), bias, cache)
    if not results:
        return {"geocodeStatus": str(GeocodeStatus.NOT_FOUND), "geocodeWarning": "No Places result"}
    return from_result(place, results[0])


def from_result(place, result):
    """Judge a Places result for an extracted place: MATCHED, or NAME_MISMATCH with a warning."""
    display = (result.get("displayName") or {}).get("text") or ""
    address = result.get("formattedAddress") or ""
    found = GeocodedPlace(
        name=display or place["name"],
        address=address,
        latitude=result["location"]["latitude"],
        longitude=result["location"]["longitude"],
        google_maps_id=result["id"],
    ).to_api_dict()
    warning = venue_warning(
        place["name"],
        display,
        place.get("area") or "",
        address,
        place.get("aliases") or (),
    )
    if warning:
        return {"geocodeStatus": str(GeocodeStatus.NAME_MISMATCH), "place": found, "geocodeWarning": warning}
    return {"geocodeStatus": str(GeocodeStatus.MATCHED), "place": found}
