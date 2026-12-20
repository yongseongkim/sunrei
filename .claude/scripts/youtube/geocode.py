"""Geocode locations via Google Maps Places API (Text Search), with guards.

Two modes:
    # one-off lookup — prints the best match and a mismatch warning
    uv run python .claude/scripts/youtube/geocode.py --query "토리키조쿠" --area "시부야"

    # workspace backfill — fills missing coords in locations.json, flags mismatches
    uv run python .claude/scripts/youtube/geocode.py <ID>

Shared matching rules and guards live in ``common.places``.
"""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[1])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from _common import http_json, load_google_api_key, workspace, write_json_atomic  # noqa: E402
from common.places import (  # noqa: E402,F401
    BAD_NAME,
    CATEGORY_TYPES,
    CID_QUERY,
    DISTRICT,
    FIELDS,
    HEX_FTID,
    MAPS_3D4D,
    MAPS_AT_COORDS,
    NON_VENUE_TYPES,
    NOT_DISTRICT_SUFFIXES,
    PARENS,
    PLACES,
    UNNAMED,
    UNNAMED_WARNING,
    branch_mismatch,
    extra_words,
    is_non_venue_place,
    looks_like_non_name,
    looks_unnamed,
    name_matches,
    norm,
    normalize_place_category,
    venue_warning,
)


def extract_maps_cid(url):
    """Extract a decimal Google Maps CID from ?cid=... or !1s0x...:0x... URLs."""
    if not url:
        return None
    text = urllib.parse.unquote(str(url))
    match = CID_QUERY.search(text)
    if match:
        return match.group(1)
    match = HEX_FTID.search(text)
    if match:
        return str(int(match.group(1), 16))
    return None


def extract_maps_coords(url):
    """Extract (lat, lng) from a Google Maps URL, preferring exact !3d/!4d pin coords over @lat,lng viewport."""
    if not url:
        return None
    text = urllib.parse.unquote(str(url))
    for pattern in (MAPS_3D4D, MAPS_AT_COORDS):
        match = pattern.search(text)
        if match:
            lat, lng = float(match.group(1)), float(match.group(2))
            if -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0:
                return (lat, lng)
    return None


def resolve_short_map_url(url, timeout=10):
    """Follow redirects on a Google Maps share link and return its final URL, CID, and coordinates."""
    if not url:
        return {"url": None, "cid": None, "coords": None}
    direct_cid = extract_maps_cid(url)
    direct_coords = extract_maps_coords(url)
    if direct_cid:
        return {"url": url, "cid": direct_cid, "coords": direct_coords}
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            final_url = response.geturl()
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        return {"url": url, "cid": None, "coords": direct_coords, "error": str(error)}
    return {
        "url": final_url,
        "cid": extract_maps_cid(final_url),
        "coords": extract_maps_coords(final_url),
    }


def normalize_place(place):
    loc = place.get("location", {})
    types = list(place.get("types") or [])
    return {
        "displayName": (place.get("displayName") or {}).get("text"),
        "address": place.get("formattedAddress"),
        "latitude": loc.get("latitude"),
        "longitude": loc.get("longitude"),
        "googleMapsId": place.get("id"),
        "googleMapsUri": place.get("googleMapsUri"),
        "types": types,
        "businessStatus": place.get("businessStatus"),
    }


def search_candidates(key, text, page_size=5, location_bias=None, bias_radius=500.0):
    body = {"textQuery": text, "languageCode": "ko", "pageSize": page_size}
    if location_bias is not None:
        lat, lng = location_bias
        body["locationBias"] = {
            "circle": {
                "center": {"latitude": float(lat), "longitude": float(lng)},
                "radius": float(bias_radius),
            }
        }
    status, response = http_json(
        "POST", PLACES,
        headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS},
        body=body,
    )
    if status != 200:
        return None, f"HTTP {status}: {str(response)[:200]}"
    places = (response or {}).get("places") or []
    if not places:
        return None, "no result"
    return [normalize_place(p) for p in places[:page_size]], None


def pick_best_candidate(candidates, name="", aliases=(), area="", category="", expected_cid=None):
    """Select the best venue candidate from Places results, preferring CID and clean venue matches."""
    if not candidates:
        return None
    if expected_cid:
        target_cid = str(expected_cid)
        for candidate in candidates:
            if extract_maps_cid(candidate.get("googleMapsUri")) == target_cid:
                return candidate
    venues = [c for c in candidates if not is_non_venue_place(c)]
    pool = venues or candidates
    if not name and not aliases and not category:
        return pool[0]
    expected_types = CATEGORY_TYPES.get((category or "").lower(), set())
    names = [n for n in (name, *aliases) if n]

    def rank(item):
        idx, candidate = item
        display = candidate.get("displayName") or ""
        address = candidate.get("address") or ""
        exact = any(norm(n) == norm(display) for n in names)
        clean = bool(name) and venue_warning(name, display, area, address, aliases) is None
        matched = any(name_matches(n, display) for n in names)
        cat_match = bool(expected_types and set(candidate.get("types") or ()) & expected_types)
        operational = candidate.get("businessStatus") == "OPERATIONAL"
        return (int(exact), int(clean), int(matched), int(cat_match), int(operational), -idx)

    return max(enumerate(pool), key=rank)[1]


def search(key, text, *, name=None, aliases=(), area="", category="", expected_cid=None, location_bias=None, page_size=5):
    candidates, err = search_candidates(key, text, page_size=page_size, location_bias=location_bias)
    if err:
        return None, err
    chosen = pick_best_candidate(
        candidates, name=name or "", aliases=aliases, area=area,
        category=category, expected_cid=expected_cid,
    )
    return chosen, None


def run_query(key, q, area, map_url=None):
    if looks_like_non_name(q):
        print(f"WARNING: '{q}' looks like hours/phone/address, not a venue name.")
    resolved = resolve_short_map_url(map_url) if map_url else {}
    expected_cid = resolved.get("cid")
    location_bias = resolved.get("coords")
    res, err = search(
        key, f"{q} {area}".strip(), name=q, area=area,
        expected_cid=expected_cid, location_bias=location_bias,
    )
    if err:
        print(err)
        sys.exit(1)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if expected_cid and extract_maps_cid(res.get("googleMapsUri")) != expected_cid:
        print(f"WARNING: map URL CID {expected_cid} did not match returned place CID {extract_maps_cid(res.get('googleMapsUri'))}")
    warning = venue_warning(q, res["displayName"], area, res["address"])
    if warning:
        print(f"WARNING: {warning}")


def run_workspace(key, ws_id):
    ws = workspace(ws_id)
    locfile = ws / "locations.json"
    if not locfile.is_file():
        print(f"{locfile} not found.")
        sys.exit(1)
    with locfile.open(encoding="utf-8") as file:
        data = json.load(file)
    filled = flagged = skipped = 0
    for v in data.get("videos", []):
        area = v.get("concept") or ""
        changed = False
        for loc in v.get("locations", []):
            if loc.get("latitude") is not None and loc.get("longitude") is not None and loc.get("googleMapsId"):
                continue
            name = loc.get("name") or ""
            if looks_like_non_name(name):
                loc["geocodeWarning"] = "name looks like hours/phone/address; needs a real venue name"
                skipped += 1
                changed = True
                continue
            if looks_unnamed(name):
                loc["geocodeWarning"] = UNNAMED_WARNING
                skipped += 1
                changed = True
                continue
            loc_area = loc.get("area") or area
            map_url = (loc.get("provenance") or {}).get("creatorMapUrl")
            resolved = resolve_short_map_url(map_url) if map_url else {}
            expected_cid = resolved.get("cid")
            location_bias = resolved.get("coords")
            res, err = search(
                key,
                f"{name} {loc_area}".strip(),
                name=name,
                aliases=loc.get("aliases") or (),
                area=loc_area,
                category=loc.get("category") or "",
                expected_cid=expected_cid,
                location_bias=location_bias,
            )
            if err:
                loc["geocodeWarning"] = f"geocode failed: {err}"
                flagged += 1
                changed = True
                continue
            loc["address"] = res["address"]
            loc["latitude"] = res["latitude"]
            loc["longitude"] = res["longitude"]
            loc["googleMapsId"] = res["googleMapsId"]
            loc["googleMapsUri"] = res["googleMapsUri"]
            filled += 1
            changed = True
            warning = venue_warning(name, res["displayName"], loc_area, res["address"], loc.get("aliases") or ())
            if expected_cid and extract_maps_cid(res.get("googleMapsUri")) != expected_cid:
                cid_note = f"creator map URL CID {expected_cid} != returned CID {extract_maps_cid(res.get('googleMapsUri'))}"
                warning = f"{warning}; {cid_note}" if warning else cid_note
            if warning:
                loc["geocodeWarning"] = warning
                flagged += 1
        if changed:
            write_json_atomic(locfile, data)
    write_json_atomic(locfile, data)
    print(f"filled {filled}, flagged {flagged}, skipped {skipped} -> {locfile}")
    if flagged or skipped:
        print("Review entries carrying a `geocodeWarning` field.")


def main():
    args = sys.argv[1:]
    key = load_google_api_key()
    if not key:
        print("No Google API key found in application-local.conf.")
        sys.exit(1)
    if "--query" in args:
        q = args[args.index("--query") + 1]
        area = args[args.index("--area") + 1] if "--area" in args else ""
        map_url = args[args.index("--map-url") + 1] if "--map-url" in args else None
        run_query(key, q, area, map_url=map_url)
    elif args:
        run_workspace(key, args[0])
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
