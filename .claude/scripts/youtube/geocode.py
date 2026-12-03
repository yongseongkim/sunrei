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
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[1])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from _common import http_json, load_google_api_key, workspace, write_json_atomic  # noqa: E402
from common.places import (  # noqa: E402,F401
    BAD_NAME,
    DISTRICT,
    FIELDS,
    NOT_DISTRICT_SUFFIXES,
    PARENS,
    PLACES,
    UNNAMED,
    UNNAMED_WARNING,
    branch_mismatch,
    extra_words,
    looks_like_non_name,
    looks_unnamed,
    name_matches,
    norm,
    venue_warning,
)


def search(key, text):
    status, body = http_json(
        "POST", PLACES,
        headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS},
        body={"textQuery": text, "languageCode": "ko"},
    )
    if status != 200:
        return None, f"HTTP {status}: {str(body)[:200]}"
    places = (body or {}).get("places") or []
    if not places:
        return None, "no result"
    p = places[0]
    loc = p.get("location", {})
    return {
        "displayName": p.get("displayName", {}).get("text"),
        "address": p.get("formattedAddress"),
        "latitude": loc.get("latitude"),
        "longitude": loc.get("longitude"),
        "googleMapsId": p.get("id"),
        "googleMapsUri": p.get("googleMapsUri"),
    }, None


def run_query(key, q, area):
    if looks_like_non_name(q):
        print(f"WARNING: '{q}' looks like hours/phone/address, not a venue name.")
    res, err = search(key, f"{q} {area}".strip())
    if err:
        print(err)
        sys.exit(1)
    print(json.dumps(res, ensure_ascii=False, indent=2))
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
            res, err = search(key, f"{name} {area}".strip())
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
            warning = venue_warning(name, res["displayName"], loc.get("area") or area, res["address"], loc.get("aliases") or ())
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
        run_query(key, q, area)
    elif args:
        run_workspace(key, args[0])
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
