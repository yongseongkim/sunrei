"""
Reverse-geocode places from anime_info.json into locations.json (stdlib only).

Usage:
    python3 .claude/scripts/animepilgrimage/reverse_geocode.py \\
        --in .claude/workspace/animepilgrimage/{slug}/anime_info.json \\
        --out .claude/workspace/animepilgrimage/{slug}/locations.json

Reads anime_info.json (output of fetch_info.py) and produces locations.json with
formatted_address and googleMapsId for each place.

Cache: .claude/workspace/animepilgrimage/_geocode_cache.json keyed by "{lat:.6f},{lng:.6f}"
(or "{lat:.6f},{lng:.6f}:{language}" for non-Korean lookups).

Requires GOOGLE_MAPS_API_KEY in environment or .claude/.env.
"""

import argparse
import os
import sys
import time
import urllib.parse
from pathlib import Path

from _common import (
    JP_PREFECTURES,
    WS_ROOT,
    http_json,
    is_valid_coordinates,
    load_env,
    read_json,
    write_json_atomic,
)

CACHE_FILE = WS_ROOT / "_geocode_cache.json"
GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"


def load_google_maps_api_key() -> str | None:
    return os.environ.get("GOOGLE_MAPS_API_KEY") or load_env().get("GOOGLE_MAPS_API_KEY")


def load_cache() -> dict:
    return read_json(CACHE_FILE, default={})


def save_cache(cache: dict) -> None:
    write_json_atomic(CACHE_FILE, cache)


def synthesize_address(city_id: str | None) -> str:
    """Fallback address from cityId like 'JP-gifu-gifu' → '기후현 Gifu, 일본'."""
    if not city_id:
        return ""
    parts = city_id.split("-")
    if len(parts) < 2 or parts[0] != "JP":
        return city_id
    pref_entry = JP_PREFECTURES.get(parts[1])
    pref_ko = pref_entry[0] if pref_entry else parts[1].capitalize()
    rest = " ".join(p.capitalize() for p in parts[2:])
    return f"{pref_ko} {rest}, 일본".strip()


def reverse_geocode(lat: float, lng: float, api_key: str, *, language: str = "ko") -> tuple[str | None, str | None]:
    qs = urllib.parse.urlencode({
        "latlng": f"{lat},{lng}",
        "language": language,
        "key": api_key,
    })
    status_code, body = http_json("GET", f"{GEOCODE_URL}?{qs}", timeout=15)
    if not 200 <= status_code < 300 or not isinstance(body, dict):
        raise RuntimeError(f"geocode HTTP error {status_code}: {body}")
    api_status = body.get("status")
    if api_status == "OK" and body.get("results"):
        first = body["results"][0]
        return first.get("formatted_address"), first.get("place_id")
    if api_status == "ZERO_RESULTS":
        return None, None
    if api_status in ("OVER_QUERY_LIMIT", "REQUEST_DENIED", "INVALID_REQUEST", "UNKNOWN_ERROR"):
        raise RuntimeError(f"geocode API error: {api_status} ({body.get('error_message', '')})")
    return None, None


def pick_name(name: dict, prefer: list[str]) -> str:
    for key in prefer:
        v = name.get(key)
        if v:
            return v
    return next((v for v in name.values() if v), "")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--in", dest="in_path", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--language", default="ko")
    parser.add_argument("--rate-limit-ms", type=int, default=50, help="delay between API calls")
    args = parser.parse_args()

    api_key = load_google_maps_api_key()
    if not api_key:
        print("Error: GOOGLE_MAPS_API_KEY not set. Export it or add it to .claude/.env.", file=sys.stderr)
        return 1

    in_path = Path(args.in_path)
    out_path = Path(args.out)
    data = read_json(in_path)
    if not isinstance(data, dict):
        print(f"Error: missing or invalid {in_path}", file=sys.stderr)
        return 1

    cache = load_cache()
    cache_dirty = False
    cache_hits = 0
    api_calls = 0
    fallbacks = 0
    skipped_invalid = 0

    out_places: list[dict] = []
    for place in data.get("places", []):
        geo = place.get("geo", {})
        lat = geo.get("latitude")
        lng = geo.get("longitude")
        if not is_valid_coordinates(lat, lng):
            skipped_invalid += 1
            continue

        cache_key = f"{lat:.6f},{lng:.6f}" if args.language == "ko" else f"{lat:.6f},{lng:.6f}:{args.language}"
        address: str | None = None
        gmap_id: str | None = None

        if cache_key in cache:
            address = cache[cache_key].get("address")
            gmap_id = cache[cache_key].get("googleMapsId")
            cache_hits += 1
        else:
            try:
                address, gmap_id = reverse_geocode(lat, lng, api_key, language=args.language)
                api_calls += 1
                cache[cache_key] = {"address": address, "googleMapsId": gmap_id}
                cache_dirty = True
                if args.rate_limit_ms:
                    time.sleep(args.rate_limit_ms / 1000)
            except Exception as e:
                print(f"  geocode failed for ({lat}, {lng}): {e}", file=sys.stderr)

        if not address:
            address = synthesize_address(place.get("cityId"))
            fallbacks += 1

        name = place.get("name", {}) if isinstance(place.get("name"), dict) else {}
        out_places.append({
            "placeId": place.get("placeId") or place.get("id"),
            "name": pick_name(name, ["kr", "en", "ja"]),
            "nameKr": name.get("kr"),
            "nameEn": name.get("en"),
            "nameJa": name.get("ja"),
            "ep": place.get("ep"),
            "type": place.get("type"),
            "cityId": place.get("cityId"),
            "latitude": lat,
            "longitude": lng,
            "address": address,
            "googleMapsId": gmap_id,
            "streetViewUrl": place.get("streetViewUrl"),
        })

    if cache_dirty:
        save_cache(cache)

    write_json_atomic(out_path, {
        "slug": data.get("anime", {}).get("animeSlug") or data.get("anime", {}).get("slug"),
        "places": out_places,
    })

    print(
        f"wrote {out_path} (places={len(out_places)}, cache_hits={cache_hits}, "
        f"api_calls={api_calls}, cityId_fallbacks={fallbacks}, skipped_invalid={skipped_invalid})",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
